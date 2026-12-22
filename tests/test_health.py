def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "InvoiceCloud",
        "version": "0.1.0",
    }


def test_swagger(client):
    response = client.get("/docs")
    assert response.status_code == 200
    assert "swagger-ui" in response.text
    schema = client.get("/openapi.json").json()
    assert "get" in schema["paths"]["/health"]
    assert schema["info"]["version"] == client.get("/health").json()["version"]
