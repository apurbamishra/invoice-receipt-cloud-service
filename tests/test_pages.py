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
    assert response.text.count("NPR") == 3


@pytest.mark.parametrize(
    ("path", "heading"),
    [("/create-invoice", "Create Invoice"), ("/invoice-history", "Invoice History")],
)
def test_upcoming_views(client, path, heading):
    assert path in client.get("/").text
    response = client.get(path)
    assert response.status_code == 200
    assert f"<h1>{heading}</h1>" in response.text
    assert "In development" in response.text
    assert "Back to dashboard" in response.text


@pytest.mark.parametrize(
    ("path", "mime"),
    [("/static/css/style.css", "text/css"), ("/static/js/main.js", "javascript")],
)
def test_static_assets(client, path, mime):
    assert path in client.get("/").text
    response = client.get(path)
    assert response.status_code == 200
    assert mime in response.headers["content-type"]
    assert response.content


def test_unknown_route(client):
    assert client.get("/missing").status_code == 404
