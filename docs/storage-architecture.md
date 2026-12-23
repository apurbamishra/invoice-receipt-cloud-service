# Invoice storage architecture

## Phase 7.1 status

InvoiceCloud uses a Python storage adapter for a **private Amazon S3 bucket**. Phase 6A tested the adapter offline. Phase 6C verified it separately against a live bucket using a local browser-authenticated profile. The web application now saves and reads records through the [invoice API](../README.md#invoice-storage-and-api). Neither startup nor `/health` nor `/calculate` constructs an S3 client.

The original SQLite proposal would have tied storage to a database file on the host. S3 keeps objects independent of the EC2 instance and supports conditional replacement of individual objects. The trade-offs include whole-record rewrites, request latency and cost, and no relational queries or multi-object transactions. Large history searches may eventually require an index.

## Configuration and access

`S3InvoiceStore.from_env()` reads `AWS_REGION` and `S3_BUCKET_NAME` from the process environment. Both must be non-empty. The blank [.env.example](../.env.example) documents the names only. No dotenv loader or access keys are required. The first storage operation creates the Boto3 client using its standard credential chain. Offline tests inject a stubbed client instead.

For EC2 deployment, use a private bucket in the configured region, keep Block Public Access enabled and attach an IAM role to EC2. Scope `s3:ListBucket` to the invoice prefix and `s3:GetObject` and `s3:PutObject` to invoice objects. A HEAD request needs read permission. Without sufficient listing permission a missing key can produce access denied, so the adapter never treats a 403 as proof of absence. Validate permissions, connectivity, conditional writes, error handling and recovery with isolated test objects before enabling a save route.

## Object keys

| Key | Purpose |
| --- | --- |
| `invoices/{invoice_id}.json` | Authoritative UTF-8 invoice record |
| `invoice-pdfs/{invoice_id}.pdf` | Reserved for future invoice PDFs |
| `receipt-pdfs/{receipt_id}.pdf` | Reserved for future receipt PDFs |

The explicit `new_invoice(request)` factory takes a validated calculation request with preview details. It uses a random UUID4 by default or an identifier supplied by the save service. Both use `INV-` followed by 32 lowercase hexadecimal digits. No listing or counter is involved. The factory creates an in-memory record only. The preview endpoint never calls it.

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

The synchronous adapter is independent of FastAPI. Synchronous FastAPI routes run blocking storage operations in worker threads. Typed storage exceptions distinguish configuration, invalid IDs or records, missing invoices, denied access, unavailable storage and conflicts. They omit underlying AWS diagnostics.

See [AWS conditional write guidance](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html).

## Saving and browsing

The browser keeps a UUID4 submission key with the validated draft in page memory and disables both preview actions during a save. The service derives a stable UUID5 from the namespaced key, recalculates amounts and issues a conditional create. On a duplicate it compares the stored contacts, date, notes, calculated items and rates. A matching retry recovers the record even after server restart. A conflicting body returns 409. Reloading the editor loses the draft and key. Check history after an uncertain outcome before starting over.

History walks every S3 listing page. A bounded per-process cache stores up to 1,024 summaries keyed by store, invoice ID and listing ETag. Changed objects require fresh reads. Search and invoice-date filters apply before sorting by creation time and slicing the requested page. Dashboard totals cover all matches. Cold queries require a GET per invoice and each query still lists the prefix. Concurrent changes can shift page boundaries. Larger datasets may require a separate index.

### Display references

The shared `display_reference` formatter combines the stored invoice year and the first eight uppercase hexadecimal characters of the ID. The API adds `reference` to invoice responses and summaries at read time. These fields never enter stored JSON. A search is case-insensitive and accepts either identifier.

References can collide. History counts them across the complete listing before filtering or pagination. Rows marked `ambiguous` show the full IDs alongside the same reference. Links, reads, conditional writes and retries always use the full IDs. The saved document lets users expand the full ID. No data migration, counter or additional S3 requests are required.

### Phase 7 verification

On 23 December 2026 UTC a browser preview and save created one additional synthetic object. The stored JSON matched the API record with NPR 5,898.60 outstanding, zero paid and an empty payment history. After restarting Uvicorn both invoices were retrievable. Combined customer, status and date filters selected the new row. The Phase 6C ETag was unchanged. Pagination and failed-response retries were tested offline.

## Offline verification

Run `python -m pytest tests/test_storage.py -v` in the project environment. Botocore Stubber checks operation parameters and supplies simulated responses and errors. Pytest disables metadata discovery, isolates AWS configuration and blocks outbound socket connections and DNS lookups. The suite exercises the SDK contract and local validation only.

## Live integration check

**Each successful run writes and retains one new synthetic invoice.** Run only with explicit permission. The standalone module is outside Pytest discovery. Importing it or running the default tests does not trigger the live check.

1. From the project root, activate the virtual environment and install the pinned requirements. The `boto3[crt]==1.45.6` extra with Botocore 1.45.6 resolves `awscrt==0.38.3` for browser authentication.
2. Use AWS CLI v2.32.0 or newer and an authorised temporary session. If needed, run `aws login --profile invoicecloud-dev`. The profile needs HeadBucket access via ListBucket, invoice listing and object read/write permissions. A prefix-only list policy may prevent HeadBucket.
3. Outside Git, prepare fictional JSON matching the `POST /calculate` request in Swagger, including the `preview` object with business and customer names and an ISO invoice date. Independently determine the expected NPR total. The tool replaces notes with a synthetic test marker and generates the ID itself.
4. Replace the placeholders below. Confirm the bucket by typing its name twice. These settings apply only to this command.

```sh
AWS_PROFILE=invoicecloud-dev AWS_REGION=ap-southeast-2 \
S3_BUCKET_NAME='<approved-bucket>' AWS_EC2_METADATA_DISABLED=true \
python -m tools.live_s3 --confirm-live-write '<approved-bucket>' \
  --expected-total '<expected-NPR-total>' < /path/outside/repository/fictional.json
```

The check verifies the calculated total and bucket region before conditional creation. It lists IDs without reading other invoice bodies. The only successful update changes the notes and automatic update timestamp. Each successful write creates a version when versioning is enabled. No deletes or policy changes are performed. After an interrupted run, inspect the printed key before deciding whether to repeat it. A new invocation generates a new ID.

### Verified results

On 23 December 2026 UTC the live check passed in `ap-southeast-2`. The initial record and ETag matched on retrieval. HEAD and listing confirmed the object. S3 rejected duplicate creation, accepted the notes update with a new ETag and rejected the old ETag. A final read validated the updated record and unchanged financial fields. The synthetic object was retained. No EC2 role, UI saving, real simultaneous writers or live multi-page listing were tested.

## Phases 8 and 9

Recorded payments extend the original entries with payment ID, date, method, reference, notes and balance. The service reconciles request IDs against history and uses the invoice ETag for conditional updates. A competing write requires a fresh read. Zero balances cannot accept further payments. Receipt totals follow the original recording order.

ReportLab generates derived documents separately from payment writes. The PDF cache checks invoice ownership and a versioned fingerprint of the invoice ETag or historical receipt. Conditional creation and replacement protect existing objects. A failed download can be retried independently of payment recording. Increment the fingerprint version when changing the PDF template.
