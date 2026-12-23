# Invoice and Receipt Generation Cloud Service

Cloud Computing Development coursework at Leeds Beckett University.

**InvoiceCloud** is a browser-based FastAPI service for calculating, saving and reviewing invoices. It records payments already received and issues receipts and A4 PDFs. No money is transferred.

## Current functionality

- The dashboard shows totals and the five newest saved invoices. Invoice History supports customer and invoice number search, payment status, inclusive date ranges and pagination. Both views include labelled synthetic records.
- Create Invoice accepts business and customer information, an invoice date (today in the browser's local time), optional notes and editable product or service rows. Add and remove items, then set the discount and tax percentages.
- The browser requests totals from FastAPI after a 300 ms pause in editing. Incomplete rows are excluded from live totals and must be completed or removed before preview. If the request fails, amounts clear and preview requires a successful retry.
- Preview Invoice validates the full draft. Back to Edit preserves the form. Reset Form and Cancel ask before discarding changes. Save Invoice recalculates the draft on the server and opens the saved record with its permanent number, payment status and balance.
- The service indicator checks `GET /health` every 30 seconds. Health, draft calculations, preview and the default tests work offline. Saving and retrieving records require S3 access.

## Administrator access

From the repository root run `.venv/bin/python -m tools.admin` once in an interactive Terminal. Choose a dedicated username and a unique password of 15–128 characters. The ignored mode-0600 .env stores ADMIN_USERNAME, an Argon2id ADMIN_PASSWORD_HASH, SESSION_SECRET and APP_ORIGIN. Never source this file in a shell. The local launcher waits for setup. For rotation stop the service, secure the old file outside the checkout, rerun setup and restart.

Use [Sign in](http://127.0.0.1:8000/login). Sessions expire after 30 minutes or logout. Only static assets, sign-in and health are public. Swagger requires login. API clients must retain the session cookie from POST /login (JSON username and password) and send the exact Origin header on every unsafe method, including login and POST /logout. SameSite Strict cookies and exact origin validation protect against CSRF. Maximum body size is 512 KiB, login 4 KiB, invoice 200 items. See [deployment guidance](deployment/README.md).

## Run locally on macOS

Use Python 3.12. From the project root, run `python3.12 -m venv .venv` only if the virtual environment does not already exist. Then install or update the pinned dependencies.

```sh
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
```

Start Uvicorn on loopback only. Administrator authentication is required. Run the local administrator setup before first use. For cloud access, use an authorised temporary AWS session (see [authentication](docs/storage-architecture.md#live-integration-check)). Replace the profile, region and bucket placeholders below. Omit the environment variables for offline draft work.

```sh
source .venv/bin/activate
AWS_PROFILE='<profile>' AWS_REGION='<region>' S3_BUCKET_NAME='<private-bucket>' \
python -m tools.local
```

| Local page | URL |
| --- | --- |
| Dashboard | [http://127.0.0.1:8000/](http://127.0.0.1:8000/) |
| Create Invoice | [http://127.0.0.1:8000/create-invoice](http://127.0.0.1:8000/create-invoice) |
| Invoice History | [http://127.0.0.1:8000/invoice-history](http://127.0.0.1:8000/invoice-history) |
| Swagger UI | [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) |
| Health JSON | [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health) |

Press Control-C in the server terminal to stop Uvicorn.

## Calculation API

Send JSON to `POST /calculate`. The service calculates the amounts independently and ignores supplied totals. Use decimal strings for exact prices and percentages. Try this example using the local server or use the three-item example in Swagger UI.

```sh
curl -X POST http://127.0.0.1:8000/calculate -H 'Content-Type: application/json' \
  -d '{"items":[{"description":"Keyboard","quantity":2,"unit_price":"1500.00"}],"discount_percentage":"5","tax_percentage":"13"}'
```

The response includes the currency, individual line amounts, subtotal, both rates, discount, taxable amount, tax and grand total. This example returns NPR 3,000.00 less NPR 150.00 plus NPR 370.50 in tax, for **NPR 3,220.50**. The API serialises monetary amounts as decimal strings with two decimal places.

### Rounding and validation

1. Multiply each quantity by its unit price and sum the rounded lines.
2. Multiply the subtotal by the discount percentage divided by 100. Subtract the rounded discount to get the taxable amount.
3. Apply the tax percentage to the taxable amount and add the rounded tax to get the grand total.

The service uses Python `Decimal` and `ROUND_HALF_UP` to the nearest NPR 0.01 for each line, the discount and the tax. For example, NPR 0.005 rounds to NPR 0.01.

- Include at least one item with a non-blank description, an integer quantity from 1 to 999,999,999 and a positive unit price below NPR 1 trillion with at most two decimal places.
- Each rate defaults to zero and accepts 0–100 inclusive with up to 12 decimal places. Use finite numbers without grouping separators.
- For preview, include an additional object such as `"preview": {"business":{"name":"Example Shop"},"customer":{"name":"Example Studio"},"invoice_date":"2026-04-15"}`. Both names and a valid calendar date are required. Each contact may include an address, a valid email and a phone number with 7–15 digits. Notes are optional inside `preview`.
- Invalid requests return HTTP 422 with field locations and messages. Contact details are validated without being returned in the totals.

## Invoice storage and API

Use [Swagger UI](http://127.0.0.1:8000/docs) for schemas and examples. Executing POST creates a permanent object. To check existing data without writing, use GET or open Invoice History and select View.

| Method and path | Behaviour |
| --- | --- |
| `POST /api/invoices` | Send the calculation body with required `preview` and a fresh UUID4 in `Idempotency-Key`. Returns the record and Location (201), or the original record (200) for an unchanged retry. |
| `GET /api/invoices` | Returns summaries newest first, match count and aggregate totals. Optional `q`, `status` (unpaid, partial, paid), `start` and `end` (YYYY-MM-DD), `page` (default 1), `page_size` (1–100, default 10). |
| `GET /api/invoices/{invoice_id}` | Returns one complete invoice. Use `/invoices/{invoice_id}` for the HTML view. |

The dashboard, history and saved document show a reference such as `INV-2026-AB12CD34`. Search by this reference, the full ID or customer name. Open **Full invoice ID** in the saved document to check the exact record. The invoice date determines the year. The full `invoice_id` remains required for API paths.

Invalid inputs return 422, missing invoices 404, conflicting submissions 409 and unavailable storage 503. If a save is uncertain, retry the unchanged preview or check history before editing or reloading. A new draft gets a new submission key.

- The adapter reads `AWS_REGION` and `S3_BUCKET_NAME` from the environment when configured. See [.env.example](.env.example) for the variable names. Local startup and tests need neither. Boto3 resolves credentials on first use.
- Each `invoices/{invoice_id}.json` contains an INV-prefixed UUID, ISO dates and timestamps, both contacts, calculated items, NPR totals, notes, payment status, balance and payment history with receipt references. Monetary values use two-place decimal strings.
- Conditional creation prevents replacement. Updates require the previous ETag. Conflicts require a fresh read and reconciliation. Listing is paginated and full history retrieval requires separate object reads. S3 has no multi-object transactions.
- The [opt-in live check](docs/storage-architecture.md#live-integration-check) writes and retains a new synthetic record. It runs separately from Pytest. The deployed service will need its own scoped EC2 role.

## Automated tests

Run the following commands from the project root. Pytest uses FastAPI's in-process test client, so a running server is unnecessary.

```sh
source .venv/bin/activate
python -m pytest -q
```

Run `python -m pytest tests/test_storage.py -v` for the offline storage suite alone. Botocore Stubber simulates S3 while network connections and instance metadata are disabled.

Pytest also covers page rendering, static assets, health and calculation schemas, arithmetic, validation, preview inputs and error handling. To check the interface manually, try the Swagger example in Create Invoice and confirm that Back to Edit preserves the draft.

## Remaining planned functionality

- **Hosting and monitoring** — Deploy the service on EC2 and monitor it with CloudWatch.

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

See the [development guide](docs/development.md) for architecture, testing and Git conventions.

```text
app/
    main.py         FastAPI application and static file serving
    routes/         Page, health, calculation and invoice endpoints
    services/       Decimal calculations, conditional saves and history queries
    storage/        S3 adapter and storage errors
    models/         Pydantic request and response models
    static/
        css/
        js/
        images/
    templates/      Shared layout and Jinja2 page templates
tests/              Offline automated tests
tools/live_s3.py    Explicit live integration check
docs/
    development.md
    storage-architecture.md
    diagrams/
    screenshots/
deployment/         Deployment templates and instructions
data/               Local runtime data excluded from Git
requirements.txt    Direct Python dependencies
pytest.ini          Test discovery and project imports
```

## Planned architecture and deployment

The HTML, CSS and JavaScript client will call the FastAPI REST service through HTTPS. Uvicorn will run the service on an Ubuntu instance in Amazon EC2. Only the backend will access the private S3 bucket, using Boto3 and temporary credentials from the EC2 IAM role. Amazon CloudWatch will collect operational metrics and application logs that exclude customer and payment details.

S3 stores complete invoice records including payment history. ReportLab generates printable invoices and receipts.

```text
invoices/{invoice_id}.json
invoice-pdfs/{invoice_id}.pdf
receipt-pdfs/{receipt_id}.pdf
```

The storage model reserves unique request and receipt references for payment retries.

## Payments and PDF downloads

Open a saved invoice with a positive balance and select Record Payment. Enter money already received, its date and method. Never enter banking or card details. Each payment produces a receipt in Payment History. Use the download links on either document to obtain an A4 PDF.

Under `/api/invoices/{invoice_id}` the following routes use full identifiers.

- POST `/payments` accepts amount, payment_date (YYYY-MM-DD), method, optional transaction_reference and notes. Use a fresh UUID4 Idempotency-Key per payment. Retry an uncertain result unchanged with the same key. Check history before entering a replacement.
- GET `/payments` returns historical receipts. GET `/receipts/{receipt_id}` returns one receipt.
- GET `/pdf` and GET `/receipts/{receipt_id}/pdf` generate or retrieve private PDFs on demand. These reads can write derived PDF objects.

For future EC2 hosting use the pinned requirements and an instance role with scoped S3 list and object read/write access for invoices and both PDF prefixes. See the [deployment checklist](deployment/README.md).
