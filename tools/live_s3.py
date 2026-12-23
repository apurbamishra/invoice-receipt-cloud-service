"""Explicitly opt-in S3 integration check. Each run retains one new synthetic record."""

import argparse
import os
import sys
from datetime import UTC, datetime
from decimal import Decimal

import boto3
from botocore.config import Config

from app.models.invoice import CalculationRequest
from app.models.record import InvoiceRecord, new_invoice
from app.storage.errors import DuplicateInvoice, InvoiceConflict
from app.storage.s3 import S3InvoiceStore, invoice_key


def check(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"FAIL  {message}")
    print(f"PASS  {message}", flush=True)


def verify(store: S3InvoiceStore, record: InvoiceRecord) -> None:
    key = record.invoice_id
    print("Object:", invoice_key(key), flush=True)
    # If creation fails (including a collision), never proceed to an update.
    created = store.create(record)
    print("PASS  Conditional create")
    original = store.get(key)
    check(original == created and original.record == record, "Read back identical invoice and ETag")
    check(store.exists(key), "HeadObject confirms existence")
    check(key in store.list_invoice_ids(), "Invoice ID found in invoices/ listing")

    try:
        store.create(record)
    except DuplicateInvoice:
        print("PASS  Duplicate creation rejected")
    else:
        raise SystemExit("FAIL  Duplicate creation accepted")

    edited = record.model_copy(update={"notes": record.notes + " | Conditional update verified"})
    updated = store.update(edited, original.etag)
    check(updated.etag != original.etag and updated.record.updated_at > record.updated_at,
          "Conditional notes update returned a new ETag")
    try:
        store.update(record, original.etag)
    except InvoiceConflict:
        print("PASS  Stale ETag rejected")
    else:
        raise SystemExit("FAIL  Stale update accepted")

    final = store.get(key)
    expected = edited.model_copy(update={"updated_at": updated.record.updated_at})
    check(final == updated and final.record == expected, "Final read valid, financial fields unchanged")
    print(f"Retained synthetic invoice | NPR {final.record.grand_total:,.2f} | {final.record.payment_status}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--confirm-live-write", required=True, metavar="BUCKET")
    parser.add_argument("--expected-total", required=True, type=Decimal)
    args = parser.parse_args()
    bucket = os.getenv("S3_BUCKET_NAME", "")
    region = os.getenv("AWS_REGION", "")
    profile = os.getenv("AWS_PROFILE", "")
    if not (bucket and region and profile and args.confirm_live_write == bucket):
        parser.error("Explicit profile, region and matching bucket confirmation required.")

    request = CalculationRequest.model_validate_json(sys.stdin.buffer.read(), extra="forbid")
    if request.preview is None:
        parser.error("Fictional preview details required.")
    request.preview.notes = "SYNTHETIC TEST DATA | InvoiceCloud Phase 6C | Not for billing"
    record = new_invoice(request)
    print("InvoiceCloud | Phase 6C | Live S3 integration |", datetime.now(UTC).isoformat(timespec="seconds"))
    check(record.grand_total == args.expected_total, f"Calculated NPR {record.grand_total:,.2f}")

    session = boto3.Session(profile_name=profile, region_name=region)
    config = Config(ignore_configured_endpoint_urls=True, retries={"total_max_attempts": 1})
    client = session.client("s3", config=config)
    head = client.head_bucket(Bucket=bucket)
    check(head.get("BucketRegion") == region, "Confirmed target bucket region")
    verify(S3InvoiceStore(bucket, region, client=client), record)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Never print raw AWS diagnostics or invoice input.
        sys.exit(f"Stopped: {type(error).__name__}. Check the last completed step before retrying.")
