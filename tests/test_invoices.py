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


def test_reference_uses_invoice_year_and_preserves_record(client, store):
    from app.storage.s3 import decode_record, invoice_key

    draft = dict(DRAFT, preview=dict(DRAFT["preview"], invoice_date="2021-01-03"))
    key = str(uuid4())
    response = submit(client, draft, key)
    data = response.json()
    identifier = data["invoice_id"]
    expected = "INV-2021-" + identifier[4:12].upper()
    assert data["reference"] == expected
    assert response.headers["location"] == f"{API}/{identifier}"
    assert submit(client, draft, key).json() == data
    assert client.get(response.headers["location"]).json() == data
    record = store.records[identifier].record
    raw = record.model_dump_json().encode()
    assert b'"reference"' not in raw
    assert decode_record(raw, identifier) == record
    assert invoice_key(identifier) == f"invoices/{identifier}.json"
    assert data["grand_total"] == data["outstanding_balance"] == "32.52"
    assert data["payment_status"] == "unpaid" and data["paid_amount"] == "0.00"
    for query in (expected.lower(), identifier.upper()):
        row = client.get(API, params={"q": query}).json()["items"][0]
        assert row["reference"] == expected and row["invoice_id"] == identifier
        assert not row["ambiguous"]


def test_collisions_across_filters_and_pages(client, store):
    from app.models.record import new_invoice
    from app.services.invoices import InvoiceRequest

    ids = ["INV-abc01234" + "0" * 23 + suffix for suffix in ("1", "2")]
    for identifier in ids:
        record = new_invoice(InvoiceRequest.model_validate(DRAFT))
        store.create(record.model_copy(update={"invoice_id": identifier}))
    ref = "INV-2026-ABC01234"
    assert client.get(f"{API}/{ref}").status_code == 422
    seen = set()
    for page in (1, 2):
        data = client.get(API, params={"q": ref, "page_size": 1, "page": page}).json()
        assert data["total"] == 2
        row = data["items"][0]
        assert row["reference"] == ref and row["ambiguous"]
        identifier = row["invoice_id"]
        assert client.get(f"{API}/{identifier}").json()["invoice_id"] == identifier
        assert client.get(API, params={"q": identifier}).json()["items"][0]["ambiguous"]
        seen.add(identifier)
    assert seen == set(ids)


def test_long_contact_is_preserved(client, store):
    customer = {"name": "A" * 150, "address": "B" * 500, "email": "c" * 60 + "@example.org"}
    draft = dict(DRAFT, preview=dict(DRAFT["preview"], customer=customer))
    record = submit(client, draft).json()
    assert record["customer"].items() >= customer.items()
    assert client.get(API).json()["items"][0]["customer_name"] == customer["name"]


@pytest.fixture
def payments(client, store):
    def update(record, etag):
        assert etag == store.records[record.invoice_id].etag
        store.records[record.invoice_id] = StoredInvoice(record, str(uuid4()))
        return store.records[record.invoice_id]
    store.update = update
    return submit(client).headers["location"] + "/payments"


def pay(client, url, amount, key=None, **kwargs):
    body = dict(amount=amount, payment_date="2026-04-16", method="Cash")
    return client.post(url, json=body | kwargs, headers={"Idempotency-Key": key or str(uuid4())})


@pytest.mark.parametrize("amount", ["0", "-1", "1.001", "33"])
def test_invalid_payment(client, payments, amount):
    assert pay(client, payments, amount).status_code == 422


def test_receipts(client, payments):
    key = str(uuid4())
    first = pay(client, payments, "10", key).json()
    assert first["balance"] == "22.52"
    assert client.get(API + "?status=partial").json()["paid"] == "10.00"
    assert pay(client, payments, "22.52").json()["balance"] == "0.00"
    assert pay(client, payments, "10", key).json() == first
    assert pay(client, payments, "12", key).status_code == 409
    assert pay(client, payments, "1").status_code == 422
    assert len(client.get(payments).json()) == 2
    assert client.get(API + "?status=paid").json()["outstanding"] == "0.00"
    path = payments.replace("/payments", "/receipts/") + first["receipt_id"]
    assert client.get(path).json() == first
    assert client.get(path[4:]).status_code == 200


def test_payment_errors(client, payments, store):
    from app.storage.errors import InvoiceConflict
    assert pay(client, payments, "1", method="Wire").status_code == 422
    assert pay(client, payments, "1", payment_date="2026-02-31").status_code == 422
    for failure, code in [(InvoiceConflict, 409), (StorageUnavailable, 503)]:
        def fail(*args):
            raise failure
        store.update = fail
        assert pay(client, payments, "1").status_code == code


def test_pdf_workflow(client, payments, store):
    from io import BytesIO
    from botocore.exceptions import ClientError

    class Files:
        objects = {}
        writes = 0

        def get_object(self, Key, **params):
            if Key not in self.objects:
                raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
            meta, data = self.objects[Key]
            return dict(Metadata=meta, Body=BytesIO(data), ETag='"pdf"')

        def put_object(self, Key, Metadata, Body, ContentType, **params):
            assert ContentType == "application/pdf"
            assert ("IfMatch" if Key in self.objects else "IfNoneMatch") in params
            self.objects[Key] = Metadata, Body
            self.writes += 1

    store.client = Files()
    store.bucket = "offline"
    url = payments.replace("payments", "pdf")
    before = client.get(url)
    assert before.content.startswith(b"%PDF")
    assert ".pdf" in before.headers["Content-Disposition"]
    assert client.get(url).content == before.content
    assert store.client.writes == 1
    first = pay(client, payments, "10").json()
    path = payments.replace("payments", "receipts/") + first["receipt_id"] + "/pdf"
    original = client.get(path)
    assert original.content.startswith(b"%PDF")
    pay(client, payments, "22.52")
    assert client.get(path).content == original.content
    assert client.get(url).content != before.content
    assert store.client.writes == 3
    assert client.get(payments.replace("payments", "receipts/no/pdf")).status_code == 404


def test_long_pdf():
    from app.models.record import new_invoice
    from app.services.invoices import InvoiceRequest
    from app.services.pdf import render
    record = new_invoice(InvoiceRequest.model_validate(dict(DRAFT, items=[
        dict(description="<&>" * 99, quantity=1, unit_price="1")] * 60)))
    assert render(record).count(b"/Type /Page") > 3


def test_payment_lost_response(client, payments, store):
    update = store.update
    key = str(uuid4())

    def lost(record, etag):
        update(record, etag)
        raise StorageUnavailable

    store.update = lost
    assert pay(client, payments, "32.52", key).status_code == 503
    retry = pay(client, payments, "32.52", key)
    assert retry.status_code == 200
    assert client.get(payments).json() == [retry.json()]


def test_pdf_upload_failure(client, payments, store):
    from unittest.mock import Mock
    from botocore.exceptions import ClientError

    pay(client, payments, "10")
    store.bucket = "offline"
    store.client = Mock()
    store.client.get_object.side_effect = ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
    store.client.put_object.side_effect = [OSError(), {}]
    url = payments.replace("payments", "pdf")
    assert client.get(url).status_code == 503
    assert client.get(url).content.startswith(b"%PDF")
    assert len(client.get(payments).json()) == 1
    assert client.get(API + "/bad/pdf").status_code == 422
    assert client.get(API + "/INV-" + uuid4().hex + "/pdf").status_code == 404
