import os

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.routes.blockchain import get_blockchain_adapter
from app.blockchain.adapter import BlockchainAdapter
from app.core.config import Settings
from app.main import app as fastapi_app

BASE_SEPOLIA_USDC = "0x036CbD53842c5426634e7929541eC2318f3dCF7e"
BASE_SEPOLIA_WETH = "0x4200000000000000000000000000000000000006"


def _live_rpc_url() -> str:
    return os.environ.get("LIVE_BASE_SEPOLIA_RPC_URL", "").strip()


@pytest.mark.skipif(
    not _live_rpc_url(),
    reason="Set LIVE_BASE_SEPOLIA_RPC_URL to execute real Base Sepolia RPC tests.",
)
def test_live_base_sepolia_real_rpc_end_to_end(test_client: TestClient) -> None:
    rpc_url = _live_rpc_url()
    live_settings = Settings(
        active_chain_id=84532,
        active_rpc_url=rpc_url,
        rpc_timeout_seconds=10.0,
        rpc_max_retries=2,
    )
    adapter = BlockchainAdapter(settings=live_settings)
    fastapi_app.dependency_overrides[get_blockchain_adapter] = lambda: adapter
    try:
        # 1. Real RPC Health Check
        health_resp = test_client.get("/api/blockchain/health")
        assert health_resp.status_code == 200
        health = health_resp.json()["data"]
        assert health["status"] == "ok"
        assert health["chain_id"] == 84532
        assert health["network_name"] == "Base Sepolia"
        assert health["latest_block_number"] > 1_000_000

        # 2. Real Block Number
        block_resp = test_client.get("/api/blockchain/block-number")
        assert block_resp.status_code == 200
        block = block_resp.json()["data"]
        assert block["block_number"] >= health["latest_block_number"]

        # 3. Real Native ETH Balance (WETH contract on Base Sepolia holds real ETH)
        bal_resp = test_client.get(f"/api/blockchain/balance/{BASE_SEPOLIA_WETH}")
        assert bal_resp.status_code == 200
        bal = bal_resp.json()["data"]
        assert bal["network_name"] == "Base Sepolia"
        assert bal["symbol"] == "ETH"
        assert int(bal["balance_wei"]) >= 0
        assert bal["block_number"] > 1_000_000

        # 4. Real ERC-20 Balance (Circle USDC on Base Sepolia)
        erc20_resp = test_client.get(
            f"/api/blockchain/balance/{BASE_SEPOLIA_WETH}?token_address={BASE_SEPOLIA_USDC}"
        )
        assert erc20_resp.status_code == 200
        erc20 = erc20_resp.json()["data"]
        assert erc20["symbol"] == "USDC"
        assert erc20["decimals"] == 6
        assert int(erc20["raw_balance"]) >= 0

        # 5. Fetch a real tx hash from latest Base Sepolia block and query via API
        with httpx.Client(timeout=10.0) as raw_client:
            blk_json = raw_client.post(
                rpc_url,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "eth_getBlockByNumber",
                    "params": ["latest", False],
                },
            ).json()
        tx_list = blk_json["result"]["transactions"]
        assert len(tx_list) > 0
        real_tx_hash = tx_list[0]

        tx_resp = test_client.get(f"/api/blockchain/transaction/{real_tx_hash}")
        assert tx_resp.status_code == 200
        tx_data = tx_resp.json()["data"]
        assert tx_data["found"] is True
        assert tx_data["status"] in ("confirmed", "reverted")
        assert tx_data["transaction"]["tx_hash"] == real_tx_hash.lower()
        assert tx_data["receipt"]["block_number"] > 1_000_000
        assert tx_data["receipt"]["gas_used"] > 0

        # 6. Non-existent tx hash honestly reports not_found
        missing_resp = test_client.get(f"/api/blockchain/transaction/0x{'0' * 63}1")
        assert missing_resp.status_code == 200
        assert missing_resp.json()["data"]["found"] is False
        assert missing_resp.json()["data"]["status"] == "not_found"
    finally:
        fastapi_app.dependency_overrides.pop(get_blockchain_adapter, None)
