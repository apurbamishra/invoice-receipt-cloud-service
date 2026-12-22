# Invoice and Receipt Generation Cloud Service

Cloud Computing Development coursework at Leeds Beckett University.

**InvoiceCloud** is a browser-based FastAPI project for preparing invoices, recording payments and issuing receipts.

## Phase 4 functionality

- The responsive dashboard shows an empty recent invoices table and four summary cards. Amounts are in Nepalese rupees (NPR).
- The sidebar collapses on desktop and opens as a keyboard-accessible drawer on smaller screens. Create Invoice and Invoice History are development placeholders.
- The browser checks the FastAPI service at `/health` on page load and every 30 seconds. The indicator reports API availability only. Local startup and tests require no AWS credentials or storage connection.

## Run locally on macOS

Use Python 3.12. From the project root, run `python3.12 -m venv .venv` only if the virtual environment does not already exist. Then install or update the pinned dependencies.

```sh
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
```

Start the app from the project root. For later sessions, only these commands are needed.

```sh
source .venv/bin/activate
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

| Local page | URL |
| --- | --- |
| Dashboard | [http://127.0.0.1:8000/](http://127.0.0.1:8000/) |
| Swagger UI | [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) |
| Health JSON | [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health) |

Press Control-C in the server terminal to stop Uvicorn.

## Automated tests

Run the following commands from the project root. Pytest uses FastAPI's in-process test client, so a running server is unnecessary.

```sh
source .venv/bin/activate
python -m pytest -q
```

The tests cover startup, dashboard rendering, placeholder pages, static assets, the health response, Swagger UI and 404 handling.

## Objectives

- Calculate invoice totals consistently and make outstanding balances easy to check.
- Keep invoice and payment records together so users can trace each receipt to an invoice.
- Develop a web client and REST API that can run on an Ubuntu instance in Amazon EC2.

## Remaining planned functionality

- **Invoice entry** — Capture business and customer details and add multiple product or service lines.
- **Calculations** — Calculate line totals, discounts, tax and the final amount due automatically.
- **Invoice generation** — Assign each invoice a unique number and support preview, printing and PDF export.
- **Payments and receipts** — Record full or partial payments, update the payment status automatically and generate receipts.
- **History** — Retrieve invoices, payment history and receipts from Amazon S3 for review.
- **Client and API** — Connect invoice and payment forms to REST endpoints, validate inputs and display clear error messages.

## Current and planned technology stack

| Component | Technology |
| --- | --- |
| Backend | Python 3.12, FastAPI and Uvicorn |
| Web client | Jinja2 templates, HTML, CSS and vanilla JavaScript |
| Cloud object storage | Amazon S3, JSON records and Boto3 |
| PDF generation | ReportLab |
| AWS access | IAM role attached to EC2 |
| Monitoring | Amazon CloudWatch |
| Testing | Pytest and FastAPI TestClient with httpx2 |
| Version control | Git and GitHub |
| Hosting | Amazon EC2 running Ubuntu Linux |

## Project structure

```text
app/
    main.py         FastAPI application and static file serving
    routes/         Page and health endpoints
    services/       Planned invoice and payment logic
    storage/        Planned S3 integration
    models/         Planned data models
    static/
        css/
        js/
        images/
    templates/      Shared layout and Jinja2 page templates
tests/              Automated tests
docs/
    storage-architecture.md
    diagrams/
    screenshots/
deployment/         Deployment templates and instructions
data/               Local runtime data excluded from Git
requirements.txt    Direct Python dependencies
pytest.ini          Test discovery and project imports
AGENTS.md           Repository conventions
```

## Planned architecture and deployment

The HTML, CSS and JavaScript client will call the FastAPI REST service through HTTPS. Uvicorn will run the service on an Ubuntu instance in Amazon EC2. Only the backend will access the private S3 bucket, using Boto3 and temporary credentials from the EC2 IAM role. Amazon CloudWatch will collect operational metrics and application logs that exclude customer and payment details.

S3 will provide persistent cloud object storage. Each invoice JSON record will include its payment history and receipt information. ReportLab will generate printable invoice and receipt PDFs for storage and retrieval.

```text
invoices/{invoice_id}.json
invoice-pdfs/{invoice_id}.pdf
receipt-pdfs/{receipt_id}.pdf
```

Unique invoice and receipt IDs will identify documents. A stable request ID will prevent duplicate payments on retries. Conditional writes will protect existing records from accidental replacement and concurrent updates. See the [storage architecture](docs/storage-architecture.md) for the update sequence and local testing plan.
