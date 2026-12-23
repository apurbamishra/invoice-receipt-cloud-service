import pytest


def test_dashboard(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "<h1>Dashboard</h1>" in response.text
    assert "No invoices yet" in response.text
    assert 'data-url="/health"' in response.text
    for label in (
        "Total Invoices",
        "Total Invoiced Amount",
        "Total Payments Received",
        "Outstanding Balance",
        "Recent Invoices",
        "Payment Status",
    ):
        assert label in response.text
    assert response.text.count("<dd>—</dd>") == 4


def test_create_invoice(client):
    assert "/create-invoice" in client.get("/").text
    response = client.get("/create-invoice")
    assert response.status_code == 200
    assert "<h1>Create Invoice</h1>" in response.text
    assert "In development" not in response.text
    assert 'action="/calculate"' in response.text
    for label in (
        "Business Information", "Customer Information", "Invoice Details", "Products and Services",
        "Calculation Summary", "Add Item", "Reset Form", "Cancel", "Preview Invoice",
        "Unsaved draft", "Back to Edit",
    ):
        assert label in response.text
    assert 'name="quantity" inputmode="numeric" required value="1"' in response.text
    assert 'value="NPR" readonly' in response.text


def test_invoice_history(client):
    path = "/invoice-history"
    heading = "Invoice History"
    assert path in client.get("/").text
    response = client.get(path)
    assert response.status_code == 200
    assert f"<h1>{heading}</h1>" in response.text
    assert "In development" not in response.text
    for label in ("Search invoices", "From date", "To date", "Clear filters", "Balance",
                  "Amount Paid", "Payment Status", "Previous", "Next", "Loading invoices"):
        assert label in response.text


@pytest.mark.parametrize(
    ("page", "path", "mime"),
    [
        ("/", "/static/css/style.css", "text/css"),
        ("/", "/static/js/main.js", "javascript"),
        ("/create-invoice", "/static/css/create_invoice.css", "text/css"),
        ("/create-invoice", "/static/js/create_invoice.js", "javascript"),
    ],
)
def test_static_assets(client, page, path, mime):
    assert path in client.get(page).text
    response = client.get(path)
    assert response.status_code == 200
    assert mime in response.headers["content-type"]
    assert response.content


def test_unknown_route(client):
    assert client.get("/missing").status_code == 404


def test_saved_invoice_page(client):
    assert "Save Invoice" in client.get("/create-invoice").text
    number = "INV-" + "1" * 32
    page = client.get("/invoices/" + number)
    assert page.status_code == 200
    for label in (number, "Amount paid", "Outstanding balance", "Back to History"):
        assert label in page.text
    assert "Unsaved draft" not in page.text
    assert client.get("/invoices/invalid").status_code == 422


@pytest.mark.parametrize("path", ["/", "/invoice-history"])
def test_recent_and_history_share_reference_table(client, path):
    page = client.get(path).text
    assert '/static/js/history.js' in page and '/static/css/history.css' in page
    assert 'class="records"' in page
    assert "Invoice Number" in page and "Payment Status" in page


def test_shared_responsive_document(client):
    preview = client.get("/create-invoice").text
    saved = client.get("/invoices/INV-" + "a" * 32).text
    for page in (preview, saved):
        assert 'name="viewport"' in page
        assert "/static/css/create_invoice.css" in page
        parties = page.split('<div class="parties">')[1].split("</div>")[0]
        assert parties.count("<section>") == 2
        assert parties.index("From") < parties.index("Bill to")
        for field in ("name", "address", "email", "phone"):
            assert f'data-field="customer_{field}"' in parties
    assert "Full invoice ID" in saved and "Full invoice ID" not in preview
    assert 'class="number"' in saved and 'class="number"' not in preview
