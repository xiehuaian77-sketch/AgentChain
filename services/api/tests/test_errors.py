import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings


def test_not_found_returns_unified_error_envelope(test_client: TestClient) -> None:
    resp = test_client.get("/api/v1/does-not-exist")
    assert resp.status_code == 404
    body = resp.json()
    assert "request_id" in body
    assert body["error"]["code"] == "RESOURCE_NOT_FOUND"


def test_mainnet_chain_id_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(active_chain_id=1)


def test_base_mainnet_chain_id_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(active_chain_id=8453)


def test_public_network_endpoint_returns_base_sepolia(test_client: TestClient) -> None:
    resp = test_client.get("/api/v1/chain/network")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["chain_id"] == 84532
    assert data["name"] == "Base Sepolia"
    assert data["is_testnet"] is True
    assert "rpc_url" not in data
