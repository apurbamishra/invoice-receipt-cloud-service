# InvoiceCloud — Invoice and Receipt Generation Cloud Service

InvoiceCloud lets one administrator prepare invoices in Nepalese rupees (NPR), record payments already received and download invoices and receipts as PDFs. It does not transfer money. The project was developed for the Cloud Computing Development module at Leeds Beckett University.

## How it works

1. **Prepare an invoice.** Enter the business and customer details, then add products or services, quantities and unit prices. The editor updates the totals as you type. The server applies the discount before tax and uses Python `Decimal` to round amounts half up to two decimal places.
2. **Preview and save.** Review the draft and make any corrections. When you save, the server recalculates the total, assigns an invoice reference and stores the record in a private Amazon S3 bucket.
3. **Record payments.** Open a saved invoice and enter the amount received, payment date and method. Each partial or full payment generates a receipt and updates the outstanding balance.

The dashboard shows how much has been invoiced, how much has been paid and what customers still owe. Use Invoice History to find a record by reference or customer, or filter by date and payment status.

## Run locally

Use Python 3.12 with `venv` and pip. From the repository root on macOS or Linux, create the environment once and install the [pinned dependencies](requirements.txt).

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
```

On first use, run `python -m tools.admin` interactively. Choose a username and a unique password of 15–128 characters. The tool creates a private `.env` with a password hash, a session secret and the local origin. It refuses to overwrite an existing file. Keep this file out of Git.

Start the server with `python -m tools.local` and [sign in](http://127.0.0.1:8000/login). Use the exact loopback address shown here. Draft calculations, previews and [health checks](http://127.0.0.1:8000/health) work without AWS.

### Enable storage

Dashboard data, history, saved invoices, payments and PDFs require an authorised AWS session and a private S3 bucket. Set the storage variables in the launching shell. Replace the example values with your profile, region and bucket.

```sh
AWS_PROFILE=your-profile AWS_REGION=ap-southeast-2 S3_BUCKET_NAME=your-private-bucket \
  python -m tools.local
```

See the [configuration keys](.env.example) and [S3 permissions and record format](docs/storage-architecture.md). Saving an invoice or recording a payment writes to the configured bucket. PDF requests can also write cached documents.

## Automated tests

With the environment active, run `python -m pytest` from the repository root. The suite uses FastAPI's test client, isolated fixtures and simulated S3 responses. It blocks outbound connections and requires no server or AWS credentials.

## API

[Swagger UI](http://127.0.0.1:8000/docs) provides request schemas and examples after sign-in. API clients retain the session cookie from `POST /login` and send the exact configured `Origin` on all POST requests, including login and logout.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Check the application without querying S3 |
| POST | `/calculate` | Validate and calculate a draft without saving |
| GET, POST | `/api/invoices` | Search invoices and totals, or save a draft |
| GET | `/api/invoices/{invoice_id}` | Retrieve one invoice |
| GET, POST | `/api/invoices/{invoice_id}/payments` | List receipts or record a payment |
| GET | `/api/invoices/{invoice_id}/receipts/{receipt_id}` | Retrieve a receipt |

Append `/pdf` to the invoice or receipt detail path for a PDF. Use full IDs in paths. For each new invoice or payment, send a fresh UUID4 as `Idempotency-Key`. Retry an uncertain submission with the same key and unchanged body.

## Deployment

The AWS deployment uses one Ubuntu 24.04 LTS EC2 instance in Sydney. Nginx terminates HTTPS and forwards requests to FastAPI through Uvicorn on `127.0.0.1:8000`. A single worker keeps in-memory sessions and login throttling consistent. The instance role gives Boto3 access to private S3 storage. Basic CloudWatch metrics cover CPU, credits and network activity.

The [deployment guide](deployment/README.md) covers systemd, the Let's Encrypt IP certificate, renewal, service checks and recovery after a public IP change.

| Directory | Contents |
| --- | --- |
| [app/](app/) | FastAPI routes, Pydantic models, services, S3 adapters, ReportLab PDFs and the Jinja2, HTML, CSS and JavaScript client |
| [tools/](tools/) | Administrator setup, local launcher and separate opt-in live S3 check |
| [tests/](tests/) | Offline Pytest suite |
| [deployment/](deployment/) | Ubuntu setup, systemd unit and Nginx template |
| [docs/](docs/) | Storage design, diagrams and screenshots |

## Report figures

The examples use fictional transactions. The invoice and receipt PDFs are shown in a local viewer after download.

- **Design** — [Use cases](docs/diagrams/01-uml-use-case.png), [invoice save sequence](docs/diagrams/02-uml-sequence.png) and [cloud architecture](docs/diagrams/03-aws-cloud-architecture.png).
- **Client and testing** — [Invoice form](docs/screenshots/01-client-invoice-form.png), [local API response](docs/screenshots/03-local-api-testing.png) and [automated tests](docs/screenshots/04-automated-test-results.png).
- **Deployment** — [EC2 instance](docs/screenshots/05-ec2-running-instance.png), [S3 storage](docs/screenshots/06-s3-cloud-storage.png), [deployed API response](docs/screenshots/12-deployed-api-response.png) and [CloudWatch](docs/screenshots/13-cloudwatch-monitoring.png).
- **Invoice lifecycle** — [Saved invoice](docs/screenshots/08-deployed-saved-invoice.png), [invoice PDF](docs/screenshots/09-deployed-invoice-pdf.png), [fully paid invoice](docs/screenshots/10-deployed-fully-paid-invoice.png) and [receipt PDF](docs/screenshots/11-deployed-receipt-pdf.png).
