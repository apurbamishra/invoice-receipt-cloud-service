# Invoice storage architecture

## Phase 6A status

InvoiceCloud uses a Python storage adapter for a **private Amazon S3 bucket**. The adapter and record format have been tested offline with simulated responses. No bucket has been connected or provisioned. The web application still previews drafts only. Neither startup nor `/health` nor `/calculate` constructs an S3 client.

The original SQLite proposal would have tied storage to a database file on the host. S3 keeps objects independent of the EC2 instance and supports conditional replacement of individual objects. The trade-offs include whole-record rewrites, request latency and cost, and no relational queries or multi-object transactions. Large history searches may eventually require an index.

## Configuration and access

`S3InvoiceStore.from_env()` reads `AWS_REGION` and `S3_BUCKET_NAME` from the process environment. Both must be non-empty. The blank [.env.example](../.env.example) documents the names only. No dotenv loader or access keys are required. The first storage operation creates the Boto3 client using its standard credential chain. Tests inject a stubbed client instead.

For a future authorised integration, provision a private bucket in the configured region, keep Block Public Access enabled and attach an IAM role to EC2. Scope `s3:ListBucket` to the invoice prefix and `s3:GetObject` and `s3:PutObject` to invoice objects. A HEAD request needs read permission. Without sufficient listing permission a missing key can produce access denied, so the adapter never treats a 403 as proof of absence. Validate permissions, connectivity, conditional writes, error handling and recovery with isolated test objects before enabling a save route.

## Object keys

| Key | Purpose |
| --- | --- |
| `invoices/{invoice_id}.json` | Authoritative UTF-8 invoice record |
| `invoice-pdfs/{invoice_id}.pdf` | Reserved for future invoice PDFs |
| `receipt-pdfs/{receipt_id}.pdf` | Reserved for future receipt PDFs |

The explicit `new_invoice(request)` factory takes a validated calculation request with preview details. It generates an `INV-` ID using a random UUID4 in 32 lowercase hexadecimal digits. No listing or counter is involved. The factory creates an in-memory record only. The preview endpoint never calls it.

## Invoice JSON

Example with fictional data, using the same numbers as the offline storage tests.

```json
{
  "invoice_id": "INV-91da3b34a8f64d728b99f8a64d5ac102",
  "created_at": "2026-04-15T10:00:00Z",
  "updated_at": "2026-04-15T10:00:00Z",
  "invoice_date": "2026-04-15",
  "business": {"name": "Example Shop", "email": "", "phone": "", "address": ""},
  "customer": {"name": "Example Studio", "email": "", "phone": "", "address": ""},
  "currency": "NPR",
  "items": [
    {"description": "Notebook", "quantity": 3, "unit_price": "10.10", "line_amount": "30.30"}
  ],
  "subtotal": "30.30",
  "discount_percentage": "5",
  "discount_amount": "1.52",
  "taxable_amount": "28.78",
  "tax_percentage": "13",
  "tax_amount": "3.74",
  "grand_total": "32.52",
  "notes": "Fictional order",
  "paid_amount": "0.00",
  "outstanding_balance": "32.52",
  "payment_status": "unpaid",
  "payment_history": []
}
```

The record uses ISO dates, UTC creation and update timestamps, and two-place decimal strings for money. The calculator rounds half up at the line, discount and tax stages. Reads verify the object ID, canonical JSON fields, calculated amounts, timestamps and payment balance. Writes revalidate after edits. New records start unpaid with the full total outstanding.

Future payment entries reserve `request_id`, `amount`, `paid_at` and `receipt_id`. The receipt ID determines its PDF key. Duplicate request or receipt IDs within an invoice are invalid. Payment handling and document generation are not implemented.

## Reads, writes and conflicts

- `create(record)` sends `IfNoneMatch="*"`. An existing object causes a duplicate error. An existence check alone cannot prevent races.
- `get(invoice_id)` returns a validated record and its quoted ETag. `exists(invoice_id)` uses HEAD without retrieving the body.
- `list_invoice_ids()` follows ListObjectsV2 continuation tokens and filters keys to the expected format. `list_invoices()` also fetches each record. This costs one GET per invoice and is not a snapshot across pages.
- `update(record, etag)` advances the update timestamp and requires the previous ETag in `IfMatch`. Both writes return the record and new ETag. A stale version or competing write raises a conflict. Reload and reconcile before retrying. Never replace a conflict with an unconditional write.
- If a future payment write has an uncertain outcome, reread the record and check the original request ID before applying another update. Store payment and receipt references together. Generate PDFs separately and retry failed uploads without repeating the payment.

The synchronous adapter is independent of FastAPI. Future async routes should run blocking storage operations in a worker thread. Typed storage exceptions distinguish configuration, invalid IDs or records, missing invoices, denied access, unavailable storage and conflicts. They omit underlying AWS diagnostics.

See [AWS conditional write guidance](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html).

## Offline verification

Run `python -m pytest tests/test_storage.py -v` in the project environment. Botocore Stubber checks operation parameters and supplies simulated responses and errors. Pytest disables metadata discovery, isolates AWS configuration and blocks outbound socket connections and DNS lookups. The suite exercises the SDK contract and local validation only. A separate, explicitly authorised live integration test is still required.
