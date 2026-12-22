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


def test_health_response_schema(client):
    schema = client.get("/openapi.json").json()
    response = schema["paths"]["/health"]["get"]["responses"]["200"]
    assert response["content"]["application/json"]["schema"]["$ref"].endswith("/HealthResponse")
    model = schema["components"]["schemas"]["HealthResponse"]
    assert set(model["properties"]) == set(model["required"]) == {"status", "service", "version"}
    assert "additionalProperties" not in model
