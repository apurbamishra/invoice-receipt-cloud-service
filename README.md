# Invoice and Receipt Generation Cloud Service

Cloud Computing Development coursework at Leeds Beckett University.

This project will provide a browser-based service for preparing invoices, recording payments and issuing receipts. A FastAPI backend will manage calculations and store records in SQLite.

## Current status

The project structure and Python dependency definitions are in place. All application features below are planned. Implementation, application testing and cloud deployment have yet to begin.

## Objectives

- Calculate invoice totals consistently and make outstanding balances easy to check.
- Keep invoice and payment records together so users can trace each receipt to an invoice.
- Develop a web client and REST API that can run on an Ubuntu instance in Amazon EC2.

## Planned functionality

- **Invoice entry** — Capture business and customer details and add multiple product or service lines.
- **Calculations** — Calculate line totals, discounts, tax and the final amount due automatically.
- **Invoice generation** — Assign each invoice a unique number and support preview, printing and PDF export.
- **Payments and receipts** — Record full or partial payments, update the payment status automatically and generate receipts.
- **History** — Store invoices and payments in SQLite and let users review previous invoices.
- **Client and API** — Connect a responsive web interface to the REST API, validate inputs and display clear error messages.

## Proposed technology stack

| Component | Technology |
| --- | --- |
| Backend | Python 3.12, FastAPI and Uvicorn |
| Web client | HTML, CSS and JavaScript |
| Storage | SQLite |
| Testing | Pytest |
| Version control | Git and GitHub |
| Hosting | Amazon EC2 running Ubuntu Linux |

## Project structure

```text
app/
    __init__.py
    routes/         REST endpoints
    services/       Invoice and payment logic
    models/         Data models
    static/
        css/
        js/
        images/
    templates/      HTML templates
tests/              Automated tests
docs/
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

## Intended deployment

The service will run on an Ubuntu Linux instance in Amazon EC2. The deployment will use a separate Python virtual environment built from the pinned dependencies. Uvicorn will serve the FastAPI application. SQLite records will reside on persistent storage, with credentials and runtime data kept outside version control.
