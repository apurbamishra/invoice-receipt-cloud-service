"""Synchronous S3 adapter. No client or credentials are resolved on import."""

import json
import os
import re
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cached_property

import boto3
from botocore.exceptions import (
    BotoCoreError, ClientError, NoCredentialsError, PartialCredentialsError,
)

from app.models.record import ID_PATTERN, InvoiceRecord
from app.storage.errors import (
    AccessDenied, ConfigurationError, DuplicateInvoice, InvalidInvoiceId,
    InvalidRecord, InvoiceConflict, InvoiceNotFound, StorageUnavailable,
)

PREFIX = "invoices/"


@dataclass(frozen=True)
class StoredInvoice:
    record: InvoiceRecord
    etag: str


def invoice_key(invoice_id: str) -> str:
    if not isinstance(invoice_id, str) or not re.fullmatch(ID_PATTERN, invoice_id):
        raise InvalidInvoiceId("Invalid invoice ID.")
    return f"{PREFIX}{invoice_id}.json"


def decode_record(body: bytes, invoice_id: str) -> InvoiceRecord:
    try:
        data = json.loads(body)
        record = InvoiceRecord.model_validate(data, extra="forbid")
        # Do not accept coerced types, omitted fields or non-canonical money.
        if record.invoice_id != invoice_id or record.model_dump(mode="json") != data:
            raise ValueError
        return record
    except (ValueError, TypeError, RecursionError):
        raise InvalidRecord("Invalid invoice data.") from None


@contextmanager
def storage_errors(operation: str):
    try:
        yield
    except ClientError as exc:
        code = exc.response["Error"]["Code"]
        status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        if code in {"AccessDenied", "InvalidAccessKeyId", "ExpiredToken"} or status == 403:
            raise AccessDenied("Invoice storage access denied.") from None
        if code == "NoSuchBucket":
            raise ConfigurationError("Invoice storage is not configured correctly.") from None
        if code in {"NoSuchKey", "NotFound", "404"} and operation in {"get", "head", "update"}:
            raise InvoiceNotFound("Invoice not found.") from None
        if code == "PreconditionFailed" or status == 412:
            if operation == "create":
                raise DuplicateInvoice("Invoice already exists.") from None
            raise InvoiceConflict("Invoice changed. Reload before updating.") from None
        if code == "ConditionalRequestConflict" or status == 409:
            raise InvoiceConflict("Concurrent write. Reload the invoice.") from None
        raise StorageUnavailable("Invoice storage is unavailable.") from None
    except (NoCredentialsError, PartialCredentialsError):
        raise AccessDenied("Invoice storage access denied.") from None
    except (BotoCoreError, OSError):
        raise StorageUnavailable("Invoice storage is unavailable.") from None


class S3InvoiceStore:
    def __init__(self, bucket: str, region: str, *, client=None):
        self.bucket = bucket.strip()
        self.region = region.strip()
        if not self.bucket or not self.region:
            raise ConfigurationError("Invoice storage configuration is missing.")
        self._client = client

    @classmethod
    def from_env(cls):
        return cls(os.getenv("S3_BUCKET_NAME", ""), os.getenv("AWS_REGION", ""))

    @cached_property
    def client(self):
        if self._client is not None:
            return self._client
        return boto3.client("s3", region_name=self.region)

    def create(self, record: InvoiceRecord) -> StoredInvoice:
        return self._write(record, None)

    def update(self, record: InvoiceRecord, etag: str) -> StoredInvoice:
        # Only a specific ETag from a prior read is safe. Never allow a wildcard.
        if not isinstance(etag, str) or not re.fullmatch(r'"[^"*,\s]+"', etag):
            raise InvoiceConflict("A specific invoice version is required.")
        updated = record.model_copy(update={"updated_at": datetime.now(UTC)})
        return self._write(updated, etag)

    def _write(self, record: InvoiceRecord, etag: str | None) -> StoredInvoice:
        key = invoice_key(record.invoice_id)
        # Revalidate after edits, including nested models and unchecked model_copy changes.
        try:
            record = InvoiceRecord.model_validate(record.model_dump(), extra="forbid")
        except (TypeError, ValueError):
            raise InvalidRecord("Invalid invoice data.") from None
        condition = {"IfNoneMatch": "*"} if etag is None else {"IfMatch": etag}
        with storage_errors("create" if etag is None else "update"):
            response = self.client.put_object(
                Bucket=self.bucket, Key=key, Body=record.model_dump_json().encode("utf-8"),
                ContentType="application/json", **condition,
            )
        return StoredInvoice(record, response["ETag"])

    def get(self, invoice_id: str) -> StoredInvoice:
        key = invoice_key(invoice_id)
        with storage_errors("get"):
            response = self.client.get_object(Bucket=self.bucket, Key=key)
            with closing(response["Body"]) as stream:
                record = decode_record(stream.read(), invoice_id)
        return StoredInvoice(record, response["ETag"])

    def exists(self, invoice_id: str) -> bool:
        key = invoice_key(invoice_id)
        try:
            with storage_errors("head"):
                self.client.head_object(Bucket=self.bucket, Key=key)
        except InvoiceNotFound:
            return False
        return True

    def list_invoice_ids(self) -> Iterator[str]:
        for invoice_id, _ in self.list_invoice_versions():
            yield invoice_id

    def list_invoice_versions(self) -> Iterator[tuple[str, str]]:
        """List current IDs with their ETags, following every continuation token."""
        with storage_errors("list"):
            paginator = self.client.get_paginator("list_objects_v2")
            for page in paginator.paginate(Bucket=self.bucket, Prefix=PREFIX):
                for obj in page.get("Contents", []):
                    key = obj["Key"]
                    invoice_id = key.removeprefix(PREFIX).removesuffix(".json")
                    if re.fullmatch(ID_PATTERN, invoice_id) and invoice_key(invoice_id) == key:
                        yield invoice_id, obj.get("ETag", "")

    def list_invoices(self) -> Iterator[StoredInvoice]:
        for invoice_id in self.list_invoice_ids():
            yield self.get(invoice_id)
