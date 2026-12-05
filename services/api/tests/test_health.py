from unittest.mock import patch

from fastapi.testclient import TestClient


def test_api_health_ok(test_client: TestClient) -> None:
    with patch("app.api.routes.health.check_database_health", return_value=(True, None)):
        resp = test_client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert "request_id" in body
    assert body["data"]["status"] == "ok"
    assert body["data"]["database"]["status"] == "connected"
    assert body["data"]["network"]["chain_id"] == 84532
    assert body["data"]["network"]["name"] == "Base Sepolia"
    assert "llm_api_key" not in str(body).lower()


def test_api_v1_health_alias(test_client: TestClient) -> None:
    with patch("app.api.routes.health.check_database_health", return_value=(True, None)):
        resp = test_client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.json()["data"]["status"] == "ok"


def test_api_health_degraded_when_db_down(test_client: TestClient) -> None:
    with patch("app.api.routes.health.check_database_health", return_value=(False, "conn refused")):
        resp = test_client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["data"]["status"] == "degraded"
    assert body["data"]["database"]["status"] == "disconnected"
