import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from eth_account import Account
from eth_account.messages import encode_defunct
from eth_utils import keccak
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.routes.blockchain import get_blockchain_adapter
from app.api.routes.transactions import get_draft_service
from app.blockchain.adapter import BlockchainAdapter
from app.core.config import Settings, get_settings
from app.db.models import AuditLog, TxDraft
from app.main import app as fastapi_app
from app.tx_drafts.demo_registry import (
    DemoRegistryDraftService,
    encode_register_note_calldata,
)

DEMO_CONTRACT = "0x1111111111111111111111111111111111111111"
OTHER_CONTRACT = "0x2222222222222222222222222222222222222222"


def _siwe_login(client: TestClient) -> tuple[str, dict[str, str]]:
    acct = Account.create()
    nonce_res = client.post(
        "/api/v1/auth/nonce",
        json={"wallet_address": acct.address, "domain": "localhost:3000"},
    )
    assert nonce_res.status_code == 200
    msg = nonce_res.json()["data"]["message"]
    sig = "0x" + acct.sign_message(encode_defunct(text=msg)).signature.hex()
    ver = client.post("/api/v1/auth/verify", json={"message": msg, "signature": sig})
    assert ver.status_code == 200
    token = ver.cookies.get(get_settings().session_cookie_name)
    assert token is not None
    client.cookies.clear()
    return acct.address.lower(), {"Authorization": f"Bearer {token}"}


def _rpc_ok(result: Any) -> httpx.Response:
    return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": result})


def _make_adapter_and_service(
    rpc_handler: Callable[[httpx.Request], httpx.Response],
    *,
    demo_address: str = DEMO_CONTRACT,
) -> tuple[BlockchainAdapter, DemoRegistryDraftService]:
    settings = Settings(
        active_chain_id=84532,
        active_rpc_url="https://rpc.mock.test",
        demo_registry_address=demo_address,
        rpc_timeout_seconds=2.0,
        rpc_max_retries=0,
    )
    adapter = BlockchainAdapter(
        settings=settings,
        http_client=httpx.Client(transport=httpx.MockTransport(rpc_handler)),
    )
    return adapter, DemoRegistryDraftService(settings=settings, adapter=adapter)


def test_draft_generation_12_fields_and_security_boundaries(test_client: TestClient) -> None:
    addr, headers = _siwe_login(test_client)

    def rpc_ok_sim(req: httpx.Request) -> httpx.Response:
        body = req.content.decode("utf-8")
        if "eth_call" in body:
            return _rpc_ok("0x")
        if "eth_estimateGas" in body:
            return _rpc_ok("0xc350")  # 50000
        if "eth_gasPrice" in body:
            return _rpc_ok("0x3b9aca00")  # 1 gwei
        return _rpc_ok("0x0")

    adapter, service = _make_adapter_and_service(rpc_ok_sim)
    fastapi_app.dependency_overrides[get_blockchain_adapter] = lambda: adapter
    fastapi_app.dependency_overrides[get_draft_service] = lambda: service
    try:
        # 1. Valid draft generation from note_text (only keccak256 hash encoded into calldata!)
        resp = test_client.post(
            "/api/v1/tx-drafts/register-note",
            json={"note_text": "AgentChain Phase 6 immutable proof"},
            headers=headers,
        )
        assert resp.status_code == 201
        draft = resp.json()["data"]

        for field in (
            "draft_id",
            "task_id",
            "chain_id",
            "from",
            "to",
            "value",
            "function_name",
            "parameters",
            "calldata",
            "gas_estimate",
            "risk_summary",
            "created_at",
            "expiration_time",
            "draft_hash",
        ):
            assert field in draft, f"Missing required draft field: {field}"

        expected_hash = "0x" + keccak(text="AgentChain Phase 6 immutable proof").hex()
        assert draft["chain_id"] == 84532
        assert draft["from"].lower() == addr
        assert draft["to"].lower() == DEMO_CONTRACT
        assert draft["value"] == "0"
        assert draft["function_name"] == "registerNote"
        assert draft["parameters"]["noteHash"] == expected_hash
        assert draft["calldata"] == encode_register_note_calldata(expected_hash)
        assert draft["gas_estimate"]["gas_limit"] == 60000  # 50000 * 1.2
        assert draft["risk_summary"]["simulation_passed"] is True
        assert draft["status"] == "drafted"

        # 2. Forbidden: arbitrary calldata field rejected by extra="forbid"
        r_calldata = test_client.post(
            "/api/v1/tx-drafts/register-note",
            json={"note_text": "hi", "calldata": "0x095ea7b3"},
            headers=headers,
        )
        assert r_calldata.status_code == 400

        # 3. Forbidden: unlimited ERC-20 approve function blocked
        r_approve = test_client.post(
            "/api/v1/tx-drafts/register-note",
            json={"note_text": "hi", "function_name": "approve"},
            headers=headers,
        )
        assert r_approve.status_code == 403
        assert r_approve.json()["error"]["code"] == "FUNCTION_NOT_ALLOWED"

        # 4. Forbidden: targeting non-DemoRegistry contract blocked
        r_other = test_client.post(
            "/api/v1/tx-drafts/register-note",
            json={"note_text": "hi", "target_contract": OTHER_CONTRACT},
            headers=headers,
        )
        assert r_other.status_code == 403
        assert r_other.json()["error"]["code"] == "CONTRACT_NOT_ALLOWED"

        # 5. Forbidden: passing private_key field rejected
        r_pk = test_client.post(
            "/api/v1/tx-drafts/register-note",
            json={"note_text": "hi", "private_key": "0x" + "9" * 64},
            headers=headers,
        )
        assert r_pk.status_code == 400
    finally:
        fastapi_app.dependency_overrides.pop(get_blockchain_adapter, None)
        fastapi_app.dependency_overrides.pop(get_draft_service, None)


def test_user_rejects_draft_updates_task_and_audit(
    test_client: TestClient,
    db_session: Session,
) -> None:
    _, headers = _siwe_login(test_client)
    adapter, service = _make_adapter_and_service(lambda _r: _rpc_ok("0xc350"))
    fastapi_app.dependency_overrides[get_blockchain_adapter] = lambda: adapter
    fastapi_app.dependency_overrides[get_draft_service] = lambda: service
    try:
        draft = test_client.post(
            "/api/v1/tx-drafts/register-note",
            json={"note_text": "reject-me"},
            headers=headers,
        ).json()["data"]

        rej = test_client.post(
            f"/api/v1/tx-drafts/{draft['draft_id']}/reject",
            json={"reason": "用户在钱包弹窗拒绝签名"},
            headers=headers,
        )
        assert rej.status_code == 200
        assert rej.json()["data"]["status"] == "rejected"

        # Linked task reflects rejected status
        task = test_client.get(f"/api/v1/tasks/{draft['task_id']}", headers=headers).json()["data"]
        assert task["status"] == "rejected"

        # Cannot submit a rejected draft
        sub_after_reject = test_client.post(
            f"/api/v1/tx-drafts/{draft['draft_id']}/submit",
            json={"tx_hash": "0x" + "1" * 64, "draft_hash": draft["draft_hash"]},
            headers=headers,
        )
        assert sub_after_reject.status_code == 409
        assert sub_after_reject.json()["error"]["code"] == "DRAFT_STATE_CONFLICT"

        audit = db_session.query(AuditLog).filter_by(action="draft.rejected").first()
        assert audit is not None
    finally:
        fastapi_app.dependency_overrides.pop(get_blockchain_adapter, None)
        fastapi_app.dependency_overrides.pop(get_draft_service, None)


def test_confirm_submit_pending_then_receipt_sync_and_history(
    test_client: TestClient,
    db_session: Session,
) -> None:
    addr, headers = _siwe_login(test_client)
    _, headers_b = _siwe_login(test_client)
    tx_hash = "0x" + "d" * 64
    expected_calldata = encode_register_note_calldata(
        "0x" + keccak(text="confirm-and-track").hex()
    )
    receipt_stage = {"mode": "pending"}

    def dynamic_rpc(req: httpx.Request) -> httpx.Response:
        body = req.content.decode("utf-8")
        if "eth_call" in body:
            return _rpc_ok("0x")
        if "eth_estimateGas" in body:
            return _rpc_ok("0xc350")
        if "eth_gasPrice" in body:
            return _rpc_ok("0x3b9aca00")
        if "eth_getTransactionByHash" in body:
            return _rpc_ok(
                {
                    "hash": tx_hash,
                    "from": addr,
                    "to": DEMO_CONTRACT,
                    "value": "0x0",
                    "nonce": "0x1",
                    "gas": "0xea60",
                    "blockNumber": None if receipt_stage["mode"] == "pending" else "0x500",
                    "blockHash": None if receipt_stage["mode"] == "pending" else "0x" + "e" * 64,
                    "transactionIndex": None if receipt_stage["mode"] == "pending" else "0x0",
                    "input": expected_calldata,
                }
            )
        if "eth_getTransactionReceipt" in body:
            if receipt_stage["mode"] == "pending":
                return _rpc_ok(None)
            status_hex = "0x1" if receipt_stage["mode"] == "confirmed" else "0x0"
            return _rpc_ok(
                {
                    "transactionHash": tx_hash,
                    "status": status_hex,
                    "blockNumber": "0x500",
                    "blockHash": "0x" + "e" * 64,
                    "gasUsed": "0xb540",
                    "effectiveGasPrice": "0x3b9aca00",
                    "cumulativeGasUsed": "0xb540",
                    "logs": [{"topics": ["0x1"]}],
                }
            )
        return _rpc_ok("0x0")

    adapter, service = _make_adapter_and_service(dynamic_rpc)
    fastapi_app.dependency_overrides[get_blockchain_adapter] = lambda: adapter
    fastapi_app.dependency_overrides[get_draft_service] = lambda: service
    try:
        draft = test_client.post(
            "/api/v1/tx-drafts/register-note",
            json={"note_text": "confirm-and-track"},
            headers=headers,
        ).json()["data"]

        # Tampered draft_hash must be rejected
        bad_hash = test_client.post(
            f"/api/v1/tx-drafts/{draft['draft_id']}/submit",
            json={"tx_hash": tx_hash, "draft_hash": "0x" + "f" * 64},
            headers=headers,
        )
        assert bad_hash.status_code == 409
        assert bad_hash.json()["error"]["code"] == "DRAFT_HASH_MISMATCH"

        # User B cannot submit User A's draft
        forged_user = test_client.post(
            f"/api/v1/tx-drafts/{draft['draft_id']}/submit",
            json={"tx_hash": tx_hash, "draft_hash": draft["draft_hash"]},
            headers=headers_b,
        )
        assert forged_user.status_code == 403

        # User A submits signed tx_hash -> MUST start as "pending" (NEVER prematurely confirmed!)
        sub = test_client.post(
            f"/api/v1/tx-drafts/{draft['draft_id']}/submit",
            json={"tx_hash": tx_hash, "draft_hash": draft["draft_hash"]},
            headers=headers,
        )
        assert sub.status_code == 201
        tx_data = sub.json()["data"]
        assert tx_data["status"] == "pending"
        assert tx_data["tx_hash"] == tx_hash
        assert "sepolia.basescan.org/tx/" in tx_data["explorer_url"]
        tx_id = tx_data["id"]

        # Sync while receipt is still None -> MUST remain pending!
        sync_pending = test_client.post(f"/api/v1/transactions/{tx_id}/sync", headers=headers)
        assert sync_pending.status_code == 200
        assert sync_pending.json()["data"]["status"] == "pending"
        task_exec = test_client.get(f"/api/v1/tasks/{draft['task_id']}", headers=headers).json()["data"]
        assert task_exec["status"] == "executing"

        # Now chain mines tx with status=0x1 -> sync updates tx=confirmed & task=succeeded!
        receipt_stage["mode"] = "confirmed"
        sync_ok = test_client.post(f"/api/v1/transactions/{tx_id}/sync", headers=headers)
        assert sync_ok.status_code == 200
        confirmed = sync_ok.json()["data"]
        assert confirmed["status"] == "confirmed"
        assert confirmed["block_number"] == 0x500
        assert confirmed["gas_used"] == 0xB540

        task_done = test_client.get(f"/api/v1/tasks/{draft['task_id']}", headers=headers).json()["data"]
        assert task_done["status"] == "succeeded"

        # History endpoint updated and strictly isolated
        hist_a = test_client.get("/api/v1/transactions", headers=headers).json()["data"]
        assert hist_a["total"] == 1
        assert hist_a["items"][0]["status"] == "confirmed"
        hist_b = test_client.get("/api/v1/transactions", headers=headers_b).json()["data"]
        assert hist_b["total"] == 0

        # Expired draft cannot be submitted
        draft2 = test_client.post(
            "/api/v1/tx-drafts/register-note",
            json={"note_text": "will-expire"},
            headers=headers,
        ).json()["data"]
        row2 = db_session.get(TxDraft, uuid.UUID(draft2["draft_id"]))
        assert row2 is not None
        row2.expires_at = datetime.now(UTC) - timedelta(seconds=10)
        db_session.commit()
        exp_resp = test_client.post(
            f"/api/v1/tx-drafts/{draft2['draft_id']}/submit",
            json={"tx_hash": "0x" + "e" * 64, "draft_hash": draft2["draft_hash"]},
            headers=headers,
        )
        assert exp_resp.status_code == 409
        assert exp_resp.json()["error"]["code"] == "DRAFT_EXPIRED"
    finally:
        fastapi_app.dependency_overrides.pop(get_blockchain_adapter, None)
        fastapi_app.dependency_overrides.pop(get_draft_service, None)
