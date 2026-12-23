from uuid import uuid4

import pytest

from app.routes.invoices import get_store
from app.storage.errors import DuplicateInvoice, InvoiceNotFound, StorageUnavailable
from app.storage.s3 import StoredInvoice

API = "/api/invoices"
DRAFT = {
    "items": [{"description": "Notebook", "quantity": 3, "unit_price": "10.10"}],
    "discount_percentage": "5", "tax_percentage": "13",
    "preview": {"business": {"name": "Book Shop"}, "customer": {"name": "Studio"},
                "invoice_date": "2026-04-15"},
}


class MemoryStore:
    def __init__(self):
        self.records = {}
        self.reads = 0

    def create(self, record):
        if record.invoice_id in self.records:
            raise DuplicateInvoice
        self.records[record.invoice_id] = StoredInvoice(record, '"v1"')
        return self.records[record.invoice_id]

    def get(self, identifier):
        self.reads += 1
        if identifier not in self.records:
            raise InvoiceNotFound
        return self.records[identifier]

    def list_invoice_versions(self):
        for identifier, stored in self.records.items():
            yield identifier, stored.etag


@pytest.fixture
def store(client):
    backend = MemoryStore()
    client.app.dependency_overrides[get_store] = lambda: backend
    yield backend
    del client.app.dependency_overrides[get_store]


def submit(client, draft=DRAFT, key=None):
    return client.post(API, json=draft, headers={"Idempotency-Key": key or str(uuid4())})


def test_save_and_read(client, store):
    response = submit(client)
    assert response.status_code == 201
    record = response.json()
    assert record["created_at"] == record["updated_at"]
    assert record["payment_history"] == []
    assert record["paid_amount"] == "0.00"
    assert record["payment_status"] == "unpaid"
    assert record["discount_amount"] == "1.52"
    assert record["tax_amount"] == "3.74"
    assert record["outstanding_balance"] == record["grand_total"] == "32.52"
    assert client.get(response.headers["location"]).json() == record
    assert submit(client).json()["invoice_id"] != record["invoice_id"]


def test_replay_and_conflict(client, store):
    key = str(uuid4())
    first = submit(client, key=key)
    replay = submit(client, key=key)
    assert replay.status_code == 200
    assert first.json() == replay.json()
    assert submit(client, dict(DRAFT, tax_percentage="0"), key).status_code == 409
    assert len(store.records) == 1
    assert client.get(first.headers["location"]).json() == first.json()


@pytest.mark.parametrize("change", [
    {"preview": None}, {"items": []}, {"grand_total": "0"},
    {"preview": dict(DRAFT["preview"], business={"name": " "})},
    {"preview": dict(DRAFT["preview"], customer={"name": "A", "email": "x"})},
])
def test_invalid_draft(client, store, change):
    assert submit(client, DRAFT | change).status_code == 422
    assert not store.records


def test_invalid_keys_and_ids(client, store):
    assert client.post(API, json=DRAFT).status_code == 422
    assert submit(client, key="invalid").status_code == 422
    assert client.get(API + "/bad.json").status_code == 422
    assert store.reads == 0
    assert client.get(API + "/INV-" + uuid4().hex).status_code == 404


def test_history(client, store):
    assert client.get(API).json()["items"] == []
    ids = []
    for day, name in enumerate(["Studio A", "Shop", "Studio B", "Studio C"], 1):
        details = dict(DRAFT["preview"], customer={"name": name}, invoice_date=f"2026-04-0{day}")
        ids.append(submit(client, dict(DRAFT, preview=details)).json()["invoice_id"])
    page = client.get(API + "?page_size=2").json()
    assert page["total"] == 4 and page["invoiced"] == "130.08"
    assert [row["invoice_id"] for row in page["items"]] == ids[::-1][:2]
    assert client.get(API + "?page_size=2&page=2").json()["items"][0]["invoice_id"] == ids[1]
    assert client.get(API + "?page_size=2&page=3").json()["items"] == []
    result = client.get(API + "?q=STUDIO&start=2026-04-01&end=2026-04-03&status=unpaid&page_size=1&page=2").json()
    assert result["total"] == 2 and result["items"][0]["invoice_id"] == ids[0]
    assert client.get(API + "?q=" + ids[2].lower()).json()["total"] == 1
    assert client.get(API + "?status=paid").json()["total"] == 0
    assert store.reads == 4
    store.records[ids[0]] = StoredInvoice(store.records[ids[0]].record, '"v2"')
    client.get(API)
    assert store.reads == 5


@pytest.mark.parametrize("query", ["page=0", "page_size=101", "status=unknown", "start=2026-05-01&end=2026-04-01"])
def test_invalid_filter(client, store, query):
    assert client.get(API + "?" + query).status_code == 422


def test_storage_failure(client, store, monkeypatch):
    def fail(*args):
        raise StorageUnavailable("internal diagnostic")

    for method in ("create", "get", "list_invoice_versions"):
        monkeypatch.setattr(store, method, fail)
    for result in (submit(client), client.get(API), client.get(API + "/INV-" + uuid4().hex)):
        assert result.status_code == 503
        assert "internal diagnostic" not in result.text


def test_retry_after_lost_response(client, store, monkeypatch):
    create = store.create

    def lose_response(record):
        create(record)
        raise StorageUnavailable

    key = str(uuid4())
    monkeypatch.setattr(store, "create", lose_response)
    assert submit(client, key=key).status_code == 503
    monkeypatch.setattr(store, "create", create)
    retry = submit(client, key=key)
    assert retry.status_code == 200
    assert list(store.records) == [retry.json()["invoice_id"]]


def test_synthetic_summary_excludes_contact_details(client, store):
    preview = dict(DRAFT["preview"], notes="SYNTHETIC TEST DATA | Offline",
                   customer={"name": "Studio", "email": "example@example.org"})
    assert submit(client, dict(DRAFT, preview=preview)).status_code == 201
    row = client.get(API).json()["items"][0]
    assert row["synthetic"] is True
    assert "example@example.org" not in str(row)
    assert "notes" not in row


def test_openapi_contract(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert "get" in paths[API + "/{invoice_id}"]
    assert "get" in paths[API]
    create = paths[API]["post"]
    assert create["parameters"][0]["name"].lower() == "idempotency-key"
    assert create["parameters"][0]["required"]
    assert {"200", "201", "409", "422", "503"} <= create["responses"].keys()
