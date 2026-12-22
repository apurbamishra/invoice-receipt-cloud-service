# Invoice and Receipt Generation Cloud Service

Cloud Computing Development coursework at Leeds Beckett University.

This project will provide a browser-based service for preparing invoices, recording payments and issuing receipts. A FastAPI backend will manage calculations and store records and documents in a private Amazon S3 bucket.

## Current status

The project structure, storage design and Python dependency definitions are in place. All application features below are planned. Implementation, application testing and cloud deployment have yet to begin.

## Objectives

- Calculate invoice totals consistently and make outstanding balances easy to check.
- Keep invoice and payment records together so users can trace each receipt to an invoice.
- Develop a web client and REST API that can run on an Ubuntu instance in Amazon EC2.

## Planned functionality

- **Invoice entry** — Capture business and customer details and add multiple product or service lines.
- **Calculations** — Calculate line totals, discounts, tax and the final amount due automatically.
- **Invoice generation** — Assign each invoice a unique number and support preview, printing and PDF export.
- **Payments and receipts** — Record full or partial payments, update the payment status automatically and generate receipts.
- **History** — Retrieve invoices, payment history and receipts from Amazon S3 for review.
- **Client and API** — Connect a professional, responsive web interface to the REST API, validate inputs and display clear error messages.

## Proposed technology stack

| Component | Technology |
| --- | --- |
| Backend | Python 3.12, FastAPI and Uvicorn |
| Web client | HTML, CSS and JavaScript |
| Cloud object storage | Amazon S3, JSON records and Boto3 |
| PDF generation | ReportLab |
| AWS access | IAM role attached to EC2 |
| Monitoring | Amazon CloudWatch |
| Testing | Pytest |
| Version control | Git and GitHub |
| Hosting | Amazon EC2 running Ubuntu Linux |

## Project structure

```text
app/
    __init__.py
    routes/         REST endpoints
    services/       Invoice and payment logic
    storage/        Planned S3 integration
    models/         Data models
    static/
        css/
        js/
        images/
    templates/      HTML templates
tests/              Automated tests
docs/
    storage-architecture.md
    diagrams/
    screenshots/
deployment/         Deployment templates and instructions
data/               Local runtime data excluded from Git
requirements.txt    Direct Python dependencies
```

The directories indicate planned responsibilities. Empty directories use placeholder files so Git preserves them.

## Development environment

Local development uses macOS on Apple Silicon, VS Code and Homebrew Python 3.12.
From the project root, create the virtual environment once and install the pinned dependencies.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
```

For later sessions, activate the existing environment with `source .venv/bin/activate`.

## Planned architecture and deployment

The HTML, CSS and JavaScript client will call the FastAPI REST service through HTTPS. Uvicorn will run the service on an Ubuntu instance in Amazon EC2. Only the backend will access the private S3 bucket, using Boto3 and temporary credentials from the EC2 IAM role. Amazon CloudWatch will collect operational metrics and application logs that exclude customer and payment details.

S3 will provide persistent cloud object storage. Each invoice JSON record will include its payment history and receipt information. ReportLab will generate printable invoice and receipt PDFs for storage and retrieval.

```text
invoices/{invoice_id}.json
invoice-pdfs/{invoice_id}.pdf
receipt-pdfs/{receipt_id}.pdf
```

Unique invoice and receipt IDs will identify documents. A stable request ID will prevent duplicate payments on retries. Conditional writes will protect existing records from accidental replacement and concurrent updates. See the [storage architecture](docs/storage-architecture.md) for the update sequence and local testing plan.
