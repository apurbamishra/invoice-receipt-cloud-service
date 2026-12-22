# Storage architecture decision

## Decision and trade-offs

The original proposal used a local SQLite database on the EC2 host. SQLite would support transactions and indexed queries, but the service would need to manage the database volume and its recovery when replacing the host.

The revised plan uses a private Amazon S3 bucket as primary storage. S3 provides managed, durable object storage independent of the EC2 instance. The service can retrieve an invoice by key and keep its printable documents in the same bucket.

S3 has no relational joins or transactions spanning multiple keys. Updating a payment requires replacing the invoice JSON object. History searches may require paginated listings and multiple reads. If search volume or concurrent updates grow, the project should reassess the need for a separate index or transactional database.

## Planned object layout

| Object key | Contents |
| --- | --- |
| `invoices/{invoice_id}.json` | Authoritative invoice details, line items, totals, payment history, status and receipt references |
| `invoice-pdfs/{invoice_id}.pdf` | Printable invoice as issued |
| `receipt-pdfs/{receipt_id}.pdf` | Printable receipt for one accepted payment |

The service will generate unique invoice and receipt IDs and use integer minor units for money. Each payment entry will include its request ID, amount, timestamp, receipt ID and receipt key.

## Payment consistency

1. Create new invoices with `If-None-Match: *` to prevent accidental replacement.
2. Read the invoice and its ETag. Require the same request ID for retries of a payment. If the ID already exists, return the recorded result for matching details or reject conflicting details.
3. Validate the amount against the outstanding balance. Append the payment and receipt reference, recalculate the balance and status, and write the JSON with `If-Match` set to the ETag read earlier.
4. If another writer changed the record, reread it and repeat the duplicate and balance checks before a bounded retry. If the outcome is uncertain, check the request ID before applying another update.
5. Generate the receipt PDF only after the JSON update succeeds. Use a create-only write for the PDF. If generation or upload fails, retry from the stored receipt information without recording another payment.

See [AWS guidance on conditional writes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html).

## Access and monitoring

Keep S3 Block Public Access enabled. Boto3 will obtain temporary credentials through the EC2 instance role. Limit object reads and writes to the three prefixes and restrict bucket listing to the invoice prefix. FastAPI will check user access before returning records or PDFs. CloudWatch will track errors and write conflicts without logging invoice contents.

## Local testing plan

Use Pytest with an in-memory storage substitute and synthetic invoices. Stub Boto3 calls with Botocore Stubber and disable credential discovery through EC2 metadata during tests. Cover duplicate requests, stale ETags, partial payments, overpayments and failed PDF uploads. Use temporary directories for generated files. Tests should require no live AWS resources or real credentials.
