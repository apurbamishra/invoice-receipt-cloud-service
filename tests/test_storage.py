"""Offline S3 contract tests. No live AWS account or bucket is used."""

import json
from decimal import Decimal
from io import BytesIO
from unittest.mock import Mock

import boto3
import pytest
from botocore import UNSIGNED
from botocore.config import Config
from botocore.exceptions import EndpointConnectionError, NoCredentialsError
from botocore.response import StreamingBody
from botocore.stub import ANY, Stubber

from app.models.invoice import CalculationRequest
from app.models.record import new_invoice
from app.storage.errors import (
    AccessDenied, ConfigurationError, DuplicateInvoice, InvalidInvoiceId,
    InvalidRecord, InvoiceConflict, InvoiceNotFound, StorageUnavailable,
)
from app.storage.s3 import S3InvoiceStore, invoice_key

BUCKET = "fictional-invoice-tests"
REGION = "us-east-1"
ETAG = '"original"'
PAYLOAD = {
    "items": [{"description": "Notebook", "quantity": 3, "unit_price": "10.10"}],
    "discount_percentage": "5",
    "tax_percentage": "13",
    "preview": {
        "business": {"name": "Example Shop"},
        "customer": {"name": "Example Studio"},
        "invoice_date": "2026-04-15",
        "notes": "Fictional order",
    },
}


@pytest.fixture
def record():
    return new_invoice(CalculationRequest.model_validate(PAYLOAD))


@pytest.fixture
def storage():
    client = boto3.Session().client("s3", region_name=REGION, config=Config(signature_version=UNSIGNED))
    with Stubber(client) as stub:
        yield S3InvoiceStore(BUCKET, REGION, client=client), stub
        stub.assert_no_pending_responses()


def params(record):
    return {"Bucket": BUCKET, "Key": f"invoices/{record.invoice_id}.json"}


def stub_read(stub, record, payload=None):
    body = payload if payload is not None else record.model_dump_json().encode()
    stream = StreamingBody(BytesIO(body), len(body))
    stub.add_response("get_object", {"Body": stream, "ETag": ETAG}, params(record))


def test_new_record_and_serialisation(record):
    data = json.loads(record.model_dump_json())
    assert data["invoice_date"] == "2026-04-15"
    assert data["created_at"].endswith("Z") and data["updated_at"] == data["created_at"]
    assert data["currency"] == "NPR"
    assert data["items"][0]["unit_price"] == "10.10"
    assert data["items"][0]["line_amount"] == data["subtotal"] == "30.30"
    assert data["discount_amount"] == "1.52"
    assert data["taxable_amount"] == "28.78"
    assert data["tax_amount"] == "3.74"
    assert data["grand_total"] == data["outstanding_balance"] == "32.52"
    assert data["paid_amount"] == "0.00"
    assert data["payment_status"] == "unpaid"
    assert data["payment_history"] == []


def test_unique_ids():
    request = CalculationRequest.model_validate(PAYLOAD)
    ids = {new_invoice(request).invoice_id for _ in range(100)}
    assert len(ids) == 100
    assert all(invoice_key(i) == f"invoices/{i}.json" for i in ids)


def test_details_required_for_storage():
    with pytest.raises(ValueError):
        new_invoice(CalculationRequest(items=PAYLOAD["items"]))


def test_create_and_get(storage, record):
    store, stub = storage
    expected = dict(params(record), Body=record.model_dump_json().encode(),
                    ContentType="application/json", IfNoneMatch="*")
    stub.add_response("put_object", {"ETag": ETAG}, expected)
    created = store.create(record)
    assert created.etag == ETAG
    stub_read(stub, record)
    assert store.get(record.invoice_id) == created


def test_large_precision_round_trip(storage):
    store, stub = storage
    item = {"description": "Sample", "quantity": 999999999, "unit_price": "999999999999.99"}
    record = new_invoice(CalculationRequest(**{**PAYLOAD, "items": [item], "tax_percentage": "0.000000000001"}))
    stub_read(stub, record)
    result = store.get(record.invoice_id).record
    assert result.subtotal == Decimal("999999998999990000000.01")
    assert result == record


def test_get_missing(storage, record):
    store, stub = storage
    stub.add_client_error("get_object", "NoSuchKey", http_status_code=404, expected_params=params(record))
    with pytest.raises(InvoiceNotFound):
        store.get(record.invoice_id)


def test_exists(storage, record):
    store, stub = storage
    stub.add_response("head_object", {}, params(record))
    stub.add_client_error("head_object", "404", http_status_code=404, expected_params=params(record))
    assert store.exists(record.invoice_id)
    assert not store.exists(record.invoice_id)


def test_empty_listing(storage):
    store, stub = storage
    stub.add_response("list_objects_v2", {"IsTruncated": False}, {"Bucket": BUCKET, "Prefix": "invoices/"})
    assert list(store.list_invoices()) == []


def test_paginated_listing(storage, record):
    store, stub = storage
    other = new_invoice(CalculationRequest.model_validate(PAYLOAD))
    listing = {"Bucket": BUCKET, "Prefix": "invoices/"}
    stub.add_response("list_objects_v2", {
        "Contents": [{"Key": key} for key in ["invoices/", "invoices/notes.txt", params(record)["Key"]]],
        "IsTruncated": True, "NextContinuationToken": "page-2",
    }, listing)
    stub_read(stub, record)
    stub.add_response("list_objects_v2", {
        "Contents": [{"Key": params(other)["Key"]}], "IsTruncated": False,
    }, dict(listing, ContinuationToken="page-2"))
    stub_read(stub, other)
    assert [entry.record for entry in store.list_invoices()] == [record, other]


def test_create_duplicate(storage, record):
    store, stub = storage
    stub.add_client_error("put_object", "PreconditionFailed", http_status_code=412)
    with pytest.raises(DuplicateInvoice):
        store.create(record)


def test_update(storage, record):
    store, stub = storage
    expected = dict(params(record), Body=ANY, ContentType="application/json", IfMatch=ETAG)
    stub.add_response("put_object", {"ETag": '"next"'}, expected)
    edited = record.model_copy(update={"notes": "Updated"})
    saved = store.update(edited, ETAG)
    assert saved.etag == '"next"'
    assert saved.record.notes == "Updated"
    assert saved.record.created_at == record.created_at
    assert saved.record.updated_at > record.updated_at


@pytest.mark.parametrize(("code", "status", "error"), [
    ("PreconditionFailed", 412, InvoiceConflict),
    ("ConditionalRequestConflict", 409, InvoiceConflict),
    ("NoSuchKey", 404, InvoiceNotFound),
])
def test_conditional_write_errors(storage, record, code, status, error):
    store, stub = storage
    stub.add_client_error("put_object", code, http_status_code=status)
    with pytest.raises(error):
        store.update(record, ETAG)


@pytest.mark.parametrize("etag", [None, "", "*", '"*"', '"a","b"'])
def test_update_requires_specific_version(storage, record, etag):
    with pytest.raises(InvoiceConflict):
        storage[0].update(record, etag)


@pytest.mark.parametrize("value", ["../bad", "INV-123", "", None, "INV-" + "a" * 32 + "/a"])
def test_invalid_id(storage, value):
    with pytest.raises(InvalidInvoiceId):
        storage[0].get(value)


@pytest.mark.parametrize("body", [b"{", b"{}", b"null", b"\xff"])
def test_invalid_json(storage, record, body):
    store, stub = storage
    stub_read(stub, record, body)
    with pytest.raises(InvalidRecord):
        store.get(record.invoice_id)


@pytest.mark.parametrize(("key", "bad"), [
    ("invoice_id", "INV-" + "a" * 32), ("grand_total", "12.00"), ("currency", "USD"),
    ("payment_status", "paid"), ("outstanding_balance", "0.00"), ("paid_amount", 0),
    ("subtotal", "30.3"), ("items", []), ("created_at", "not a timestamp"),
])
def test_invalid_stored_data(storage, record, key, bad):
    store, stub = storage
    data = record.model_dump(mode="json")
    data[key] = bad
    stub_read(stub, record, json.dumps(data).encode())
    with pytest.raises(InvalidRecord):
        store.get(record.invoice_id)


def test_invalid_edit_rejected_before_write(storage, record):
    record.items[0].line_amount = Decimal("1.00")
    with pytest.raises(InvalidRecord):
        storage[0].update(record, ETAG)


@pytest.mark.parametrize("duplicate", ["request_id", "receipt_id"])
def test_duplicate_history_references_rejected(storage, record, duplicate):
    store, stub = storage
    data = record.model_dump(mode="json")
    entry = dict(request_id="req1", amount="1.00", paid_at=data["created_at"], receipt_id="rec1")
    second = dict(entry, request_id="req2", receipt_id="rec2")
    second[duplicate] = entry[duplicate]
    data.update(payment_history=[entry, second], payment_status="partial",
                paid_amount="2.00", outstanding_balance="30.52")
    stub_read(stub, record, json.dumps(data).encode())
    with pytest.raises(InvalidRecord):
        store.get(record.invoice_id)


@pytest.mark.parametrize("missing", ["AWS_REGION", "S3_BUCKET_NAME"])
def test_missing_config(monkeypatch, missing):
    monkeypatch.setenv("AWS_REGION", REGION)
    monkeypatch.setenv("S3_BUCKET_NAME", BUCKET)
    monkeypatch.delenv(missing)
    with pytest.raises(ConfigurationError):
        S3InvoiceStore.from_env()


def test_lazy_client(monkeypatch, record):
    monkeypatch.setenv("AWS_REGION", REGION)
    monkeypatch.setenv("S3_BUCKET_NAME", BUCKET)
    factory = Mock()
    monkeypatch.setattr(boto3, "client", factory)
    store = S3InvoiceStore.from_env()
    factory.assert_not_called()
    assert store.exists(record.invoice_id)
    factory.assert_called_once_with("s3", region_name=REGION)
    factory.return_value.head_object.assert_called_once_with(**params(record))


def test_access_denied_is_not_missing(storage, record):
    store, stub = storage
    stub.add_client_error("head_object", "AccessDenied", "private diagnostic", http_status_code=403)
    with pytest.raises(AccessDenied) as exc:
        store.exists(record.invoice_id)
    assert "private diagnostic" not in str(exc.value)


@pytest.mark.parametrize(("failure", "error"), [
    (EndpointConnectionError(endpoint_url="private-host"), StorageUnavailable),
    (NoCredentialsError(), AccessDenied),
])
def test_client_failures(record, failure, error):
    client = Mock()
    client.get_object.side_effect = failure
    with pytest.raises(error) as exc:
        S3InvoiceStore(BUCKET, REGION, client=client).get(record.invoice_id)
    assert "private-host" not in str(exc.value)


def test_offline_startup_and_calculation(monkeypatch):
    monkeypatch.setattr(boto3, "client", lambda *a, **kw: pytest.fail("Unexpected client"))
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as client:
        assert client.get("/health").json()["status"] == "ok"
        response = client.post("/calculate", json=PAYLOAD)
        assert response.status_code == 200
        assert response.json()["grand_total"] == "32.52"
        assert "invoice_id" not in response.json()


def test_embedded_receipt_reference_round_trip(storage, record):
    store, stub = storage
    data = record.model_dump(mode="json")
    entry = dict(request_id="req-1", amount="2.00", paid_at=data["created_at"], receipt_id="rec-1")
    data.update(payment_history=[entry], payment_status="partial",
                paid_amount="2.00", outstanding_balance="30.52")
    stub_read(stub, record, json.dumps(data).encode())
    assert store.get(record.invoice_id).record.model_dump(mode="json") == data


def test_missing_bucket_is_not_a_missing_invoice(storage, record):
    store, stub = storage
    stub.add_client_error("get_object", "NoSuchBucket", http_status_code=404)
    with pytest.raises(ConfigurationError):
        store.get(record.invoice_id)


def test_list_ids_without_fetching_records(storage, record):
    store, stub = storage
    stub.add_response("list_objects_v2", {"Contents": [{"Key": params(record)["Key"]}]},
                      {"Bucket": BUCKET, "Prefix": "invoices/"})
    assert list(store.list_invoice_ids()) == [record.invoice_id]
