import pytest
from app import security


@pytest.mark.parametrize("url", ["/", "/create-invoice", "/invoice-history", "/docs", "/openapi.json"])
def test_redirect(anonymous, url):
    result = anonymous.get(url, follow_redirects=False)
    assert result.status_code == 303 and result.headers["location"] == "/login"


@pytest.mark.parametrize("url", ["/api/invoices", "/api/invoices/x/pdf",
                                 "/api/invoices/x/receipts/y/pdf", "/api/invoices/x/payments"])
def test_private(anonymous, url):
    assert anonymous.get(url).status_code == 401


def test_throttle(anonymous):
    for name in ("", "unknown", "tester", "tester", "tester"):
        assert anonymous.post("/login", json={"username":name, "password":"wrong"}).status_code == 401
    assert anonymous.post("/login", json={}).status_code == 429
    assert anonymous.get("/health").status_code == 200


def test_revocation(client, admin):
    original = client.cookies.get(security.COOKIE)
    session = client.post("/login", json={"username":"tester", "password":admin[0]})
    assert session.status_code == 200
    header = session.headers["set-cookie"].lower()
    assert all(word in header for word in ("httponly", "secure", "samesite=strict"))
    current = client.cookies.get(security.COOKIE)
    assert original != current and security.digest(original) not in security.sessions
    client.post("/logout")
    client.cookies.set(security.COOKIE, current)
    assert client.get("/api/invoices").status_code == 401


def test_expired(client):
    security.sessions[security.digest(client.cookies.get(security.COOKIE))] = 0
    assert client.post("/calculate", json={}).status_code == 401


def test_origin(client):
    for url in ("/calculate", "/api/invoices", "/login", "/logout"):
        assert client.post(url, headers={"Origin":"https://other.invalid"}).status_code == 403
    del client.headers["Origin"]
    assert client.post("/calculate").status_code == 403


def test_limits(client):
    assert client.post("/calculate", content=b"x"*524289).status_code == 413
    row = dict(description="item", quantity=1, unit_price="1")
    assert client.post("/calculate", json={"items":[row]*201}).status_code == 422


def test_missing_config(client, monkeypatch):
    monkeypatch.delenv("SESSION_SECRET")
    assert client.get("/").status_code == 503
    assert client.get("/health").status_code == 200
