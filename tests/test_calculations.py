from decimal import Decimal

import pytest

from app.models.invoice import CalculationRequest
from app.services.calculator import calculate_invoice

ITEM = {"description": "Notebook", "quantity": 2, "unit_price": "50.00"}
EXAMPLE = {
    "items": [
        {"description": "Keyboard", "quantity": 2, "unit_price": 1500},
        {"description": "Mouse", "quantity": 3, "unit_price": 800},
        {"description": "Headphones", "quantity": 1, "unit_price": 2500},
    ],
    "discount_percentage": 5,
    "tax_percentage": 13,
}
PREVIEW = {
    "business": {"name": "Example Shop", "phone": "+977 980 123 4567"},
    "customer": {"name": "Example Studio", "email": "buyer@example.org"},
    "invoice_date": "2026-04-15",
    "notes": "Draft only",
}


def test_single_item_without_contacts(client):
    response = client.post("/calculate", json={"items": [ITEM]})
    assert response.status_code == 200
    assert response.json() == {
        "currency": "NPR",
        "items": [{**ITEM, "line_amount": "100.00"}],
        "subtotal": "100.00",
        "discount_percentage": "0",
        "discount_amount": "0.00",
        "taxable_amount": "100.00",
        "tax_percentage": "0",
        "tax_amount": "0.00",
        "grand_total": "100.00",
    }


def test_multiple_items_discount_then_tax(client):
    response = client.post("/calculate", json=EXAMPLE)
    assert response.status_code == 200
    result = response.json()
    assert [item["line_amount"] for item in result["items"]] == ["3000.00", "2400.00", "2500.00"]
    assert result["subtotal"] == "7900.00"
    assert result["discount_percentage"] == "5"
    assert result["discount_amount"] == "395.00"
    assert result["taxable_amount"] == "7505.00"
    assert result["tax_percentage"] == "13"
    assert result["tax_amount"] == "975.65"
    assert result["grand_total"] == "8480.65"


@pytest.mark.parametrize(
    ("discount", "tax", "total"),
    [(0, 0, "100.00"), (20, 0, "80.00"), (0, 13, "113.00"), ("2.5", "10", "107.25"),
     (100, 13, "0.00"), (0, 100, "200.00")],
)
def test_percentage_boundaries_and_order(discount, tax, total):
    request = CalculationRequest(items=[ITEM], discount_percentage=discount, tax_percentage=tax)
    assert calculate_invoice(request).grand_total == Decimal(total)


def test_round_discount_before_tax_and_round_tax_half_up():
    # 10% of 0.05 rounds to 0.01. Then 12.5% of 0.04 rounds to 0.01.
    invoice = CalculationRequest(
        items=[{**ITEM, "quantity": 1, "unit_price": "0.05"}],
        discount_percentage=10,
        tax_percentage="12.5",
    )
    result = calculate_invoice(invoice)
    assert result.discount_amount == Decimal("0.01")
    assert result.taxable_amount == Decimal("0.04")
    assert result.tax_amount == Decimal("0.01")
    assert result.grand_total == Decimal("0.05")


def test_decimal_prices_and_untrusted_totals(client):
    payload = {
        "items": [{**ITEM, "quantity": 3, "unit_price": 0.1, "line_amount": "999.00"}],
        "subtotal": "100.00",
        "tax_amount": "1.00",
        "grand_total": "101.00",
        "currency": "USD",
    }
    result = client.post("/calculate", json=payload).json()
    assert result["currency"] == "NPR"
    assert result["items"][0]["line_amount"] == result["grand_total"] == "0.30"
    assert result["tax_amount"] == "0.00"


def test_large_precise_amount(client):
    item = {**ITEM, "quantity": 999999999, "unit_price": "999999999999.99"}
    response = client.post("/calculate", json={"items": [item], "tax_percentage": 100})
    assert response.json()["grand_total"] == "1999999997999980000000.02"


@pytest.mark.parametrize("quantity", [-1, 0, 1.5, True, "two", None, 10**9])
def test_invalid_quantity(client, quantity):
    response = client.post("/calculate", json={"items": [{**ITEM, "quantity": quantity}]})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "items", 0, "quantity"]


@pytest.mark.parametrize(
    "price", [-1, 0, 0.001, "1.230", "1_2", "1,000", "NaN", "-Infinity", "NPR", True, None, 10**12],
)
def test_invalid_price(client, price):
    response = client.post("/calculate", json={"items": [{**ITEM, "unit_price": price}]})
    assert response.status_code == 422


@pytest.mark.parametrize("field", ["discount_percentage", "tax_percentage"])
@pytest.mark.parametrize("value", [-0.01, "100.01", "NaN", "Infinity", "abc", False, None])
def test_invalid_percentage(client, field, value):
    response = client.post("/calculate", json={"items": [ITEM], field: value})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", field]


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity", "1e999"])
def test_non_finite_numeric_tokens(client, value):
    body = '{"items":[{"description":"A","quantity":1,"unit_price":' + value + '}]}'
    response = client.post("/calculate", content=body, headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    assert "input" not in response.json()["detail"][0]


@pytest.mark.parametrize(
    "items", [[], [{"quantity": 1, "unit_price": 10}], [{**ITEM, "description": "  "}], [ITEM, {}]],
)
def test_missing_or_incomplete_items(client, items):
    assert client.post("/calculate", json={"items": items}).status_code == 422


def test_preview_validates_without_returning_contacts(client):
    response = client.post("/calculate", json={**EXAMPLE, "preview": PREVIEW})
    assert response.status_code == 200
    assert response.json() == client.post("/calculate", json=EXAMPLE).json()
    assert "buyer@example.org" not in response.text


@pytest.mark.parametrize("person", ["business", "customer"])
@pytest.mark.parametrize(
    "contact", [{}, {"name": "  "}, {"name": "A", "email": "a@invalid"},
                {"name": "A", "phone": "1234"}, {"name": "A", "phone": "123abc4567"}],
)
def test_invalid_contact(client, person, contact):
    payload = {**EXAMPLE, "preview": {**PREVIEW, person: contact}}
    response = client.post("/calculate", json=payload)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][:3] == ["body", "preview", person]


@pytest.mark.parametrize("value", ["", "2025-02-29", "2026-13-01", "2026-01-02T00:00:00", 0])
def test_invalid_date(client, value):
    payload = {**EXAMPLE, "preview": {**PREVIEW, "invoice_date": value}}
    assert client.post("/calculate", json=payload).status_code == 422


def test_calculation_openapi_example(client):
    schema = client.get("/openapi.json").json()
    post = schema["paths"]["/calculate"]["post"]
    request = post["requestBody"]["content"]["application/json"]["schema"]
    response = post["responses"]["200"]["content"]["application/json"]["schema"]
    assert request["$ref"].endswith("/CalculationRequest")
    assert response["$ref"].endswith("/CalculationResponse")
    example = schema["components"]["schemas"]["CalculationRequest"]["examples"][0]
    assert client.post("/calculate", json=example).json()["grand_total"] == "8480.65"
    expected = schema["components"]["schemas"]["CalculationResponse"]["examples"][0]
    assert client.post("/calculate", json=example).json() == expected
