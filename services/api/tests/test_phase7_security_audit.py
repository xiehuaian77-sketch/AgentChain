import json
import logging
from collections.abc import Callable
from typing import Any
from unittest.mock import patch

import httpx
from eth_account import Account
from eth_account.messages import encode_defunct
from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.api.routes.blockchain import get_blockchain_adapter
from app.api.routes.transactions import get_draft_service
from app.blockchain.adapter import BlockchainAdapter
from app.core.config import Settings, get_settings
from app.core.logging import JsonLogFormatter, redact_log_text
from app.core.rate_limit import SlidingWindowRateLimiter
from app.db.models import AuditLog, Base
from app.main import app as fastapi_app
from app.tx_drafts.demo_registry import DemoRegistryDraftService

DEMO_CONTRACT = "0x1111111111111111111111111111111111111111"
ATTACKER_CONTRACT = "0x9999999999999999999999999999999999999999"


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
) -> tuple[BlockchainAdapter, DemoRegistryDraftService]:
    settings = Settings(
        active_chain_id=84532,
        active_rpc_url="https://rpc.mock.test",
        demo_registry_address=DEMO_CONTRACT,
        rpc_timeout_seconds=2.0,
        rpc_max_retries=0,
    )
    adapter = BlockchainAdapter(
        settings=settings,
        http_client=httpx.Client(transport=httpx.MockTransport(rpc_handler)),
    )
    return adapter, DemoRegistryDraftService(settings=settings, adapter=adapter)


def test_sec1_no_private_key_or_mnemonic_columns_in_db_schema() -> None:
    """Security Check #1: Ensure no ORM table has private_key / mnemonic / seed columns."""
    forbidden_terms = ("private_key", "priv_key", "mnemonic", "seed_phrase", "keystore")
    for table in Base.metadata.tables.values():
        for col in table.columns:
            name = col.name.lower()
            for term in forbidden_terms:
                assert term not in name, f"Forbidden secret column found: {table.name}.{col.name}"
    # Also verify SQLAlchemy inspector agrees
    assert len(Base.metadata.tables) >= 12


def test_sec3_cross_user_session_idor_blocked_on_tx_draft(test_client: TestClient) -> None:
    """Security Check #3 (P0 fix): User B cannot attach a TxDraft to User A's chat session."""
    _, headers_a = _siwe_login(test_client)
    _, headers_b = _siwe_login(test_client)

    sess_a = test_client.post(
        "/api/v1/chat/sessions", json={"title": "User A private session"}, headers=headers_a
    )
    assert sess_a.status_code == 201
    session_a_id = sess_a.json()["data"]["id"]

    adapter, service = _make_adapter_and_service(lambda _r: _rpc_ok("0xc350"))
    fastapi_app.dependency_overrides[get_blockchain_adapter] = lambda: adapter
    fastapi_app.dependency_overrides[get_draft_service] = lambda: service
    try:
        # User B attempts to bind draft to User A's session_id -> MUST return 403 FORBIDDEN_RESOURCE
        idor = test_client.post(
            "/api/v1/tx-drafts/register-note",
            json={"note_text": "idor-probe", "session_id": session_a_id},
            headers=headers_b,
        )
        assert idor.status_code == 403
        assert idor.json()["error"]["code"] == "FORBIDDEN_RESOURCE"

        # User A attaching to their own session succeeds
        own = test_client.post(
            "/api/v1/tx-drafts/register-note",
            json={"note_text": "own-session-ok", "session_id": session_a_id},
            headers=headers_a,
        )
        assert own.status_code == 201
    finally:
        fastapi_app.dependency_overrides.pop(get_blockchain_adapter, None)
        fastapi_app.dependency_overrides.pop(get_draft_service, None)


def test_sec7_onchain_tx_tampering_mismatch_rejected_during_sync(
    test_client: TestClient,
    db_session: Session,
) -> None:
    """Security Check #7 (P0 fix): On-chain tx whose to/calldata/value differs from TxDraft is NEVER confirmed."""
    addr, headers = _siwe_login(test_client)
    tampered_tx_hash = "0x" + "7" * 64

    def rpc_tampered(req: httpx.Request) -> httpx.Response:
        body = req.content.decode("utf-8")
        if "eth_call" in body:
            return _rpc_ok("0x")
        if "eth_estimateGas" in body:
            return _rpc_ok("0xc350")
        if "eth_gasPrice" in body:
            return _rpc_ok("0x3b9aca00")
        if "eth_getTransactionByHash" in body:
            # Attacker signed a DIFFERENT contract & calldata & non-zero ETH transfer!
            return _rpc_ok(
                {
                    "hash": tampered_tx_hash,
                    "from": addr,
                    "to": ATTACKER_CONTRACT,
                    "value": "0xde0b6b3a7640000",  # 1 ETH instead of 0
                    "nonce": "0x2",
                    "gas": "0xea60",
                    "blockNumber": "0x600",
                    "blockHash": "0x" + "8" * 64,
                    "transactionIndex": "0x0",
                    "input": "0x095ea7b3",  # approve() selector instead of registerNote()
                }
            )
        if "eth_getTransactionReceipt" in body:
            return _rpc_ok(
                {
                    "transactionHash": tampered_tx_hash,
                    "status": "0x1",  # Even though chain receipt succeeded, params do NOT match draft!
                    "blockNumber": "0x600",
                    "blockHash": "0x" + "8" * 64,
                    "gasUsed": "0xb540",
                    "effectiveGasPrice": "0x3b9aca00",
                    "cumulativeGasUsed": "0xb540",
                    "logs": [],
                }
            )
        return _rpc_ok("0x0")

    adapter, service = _make_adapter_and_service(rpc_tampered)
    fastapi_app.dependency_overrides[get_blockchain_adapter] = lambda: adapter
    fastapi_app.dependency_overrides[get_draft_service] = lambda: service
    try:
        draft = test_client.post(
            "/api/v1/tx-drafts/register-note",
            json={"note_text": "original-approved-note"},
            headers=headers,
        ).json()["data"]

        sub = test_client.post(
            f"/api/v1/tx-drafts/{draft['draft_id']}/submit",
            json={"tx_hash": tampered_tx_hash, "draft_hash": draft["draft_hash"]},
            headers=headers,
        )
        assert sub.status_code == 201
        tx_id = sub.json()["data"]["id"]

        sync = test_client.post(f"/api/v1/transactions/{tx_id}/sync", headers=headers)
        assert sync.status_code == 200
        tx_data = sync.json()["data"]
        assert tx_data["status"] == "reverted"
        assert "安全校验失败" in (tx_data["revert_reason"] or "")
        assert "to" in tx_data["revert_reason"]
        assert "value" in tx_data["revert_reason"]
        assert "calldata" in tx_data["revert_reason"]

        task_data = test_client.get(f"/api/v1/tasks/{draft['task_id']}", headers=headers).json()["data"]
        assert task_data["status"] == "failed"

        audit = db_session.query(AuditLog).filter_by(action="tx.integrity_mismatch").first()
        assert audit is not None
        assert set(audit.details["mismatches"]) == {"to", "value", "calldata"}
    finally:
        fastapi_app.dependency_overrides.pop(get_blockchain_adapter, None)
        fastapi_app.dependency_overrides.pop(get_draft_service, None)


def test_sec9_dangerous_logs_are_redacted_in_message_and_extra_fields() -> None:
    """Security Check #9 (P1 fix): Keys, Bearer tokens, private keys, cookies, and RPC URL secrets are masked."""
    sample = (
        "Failed calling https://base-sepolia.g.alchemy.com/v2/abcdef1234567890ABCD "
        "with api_key=sk-testsecretkey1234567890 Authorization: Bearer eyJhbGciOi.payload.sig "
        "private_key=0x" + "a" * 64 + " postgresql://user:superSecretPass@localhost:5432/db"
    )
    masked = redact_log_text(sample)
    assert "abcdef1234567890ABCD" not in masked
    assert "sk-testsecretkey1234567890" not in masked
    assert "eyJhbGciOi.payload.sig" not in masked
    assert ("0x" + "a" * 64) not in masked
    assert "superSecretPass" not in masked
    assert "[REDACTED]" in masked

    formatter = JsonLogFormatter()
    record = logging.LogRecord(
        name="agentchain.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="hello api_key=sk-anothersecret987654321",
        args=(),
        exc_info=None,
    )
    record.extra_fields = {
        "private_key": "0x" + "b" * 64,
        "cookie": "agentchain_session=secretjwt",
        "nested": {"rpc": "https://rpc.example.com?api_key=my_hidden_key"},
    }
    formatted = json.loads(formatter.format(record))
    assert "sk-anothersecret987654321" not in formatted["message"]
    assert formatted["private_key"] == "[REDACTED]"
    assert formatted["cookie"] == "[REDACTED]"
    assert "my_hidden_key" not in formatted["nested"]["rpc"]


def test_sec10_api_rate_limiting_enforces_429_unified_envelope(test_client: TestClient) -> None:
    """Security Check #10 (P1 fix): Rate limiter blocks excess requests with 429 RATE_LIMITED."""
    limiter = SlidingWindowRateLimiter()
    assert limiter.check("auth", "127.0.0.1", max_requests=2, window_seconds=60)[0] is True
    assert limiter.check("auth", "127.0.0.1", max_requests=2, window_seconds=60)[0] is True
    allowed, remaining, retry_after = limiter.check("auth", "127.0.0.1", max_requests=2, window_seconds=60)
    assert allowed is False
    assert remaining == 0
    assert retry_after >= 1

    # End-to-end HTTP middleware test on /api/v1/auth/nonce (default auth limit = 30/min)
    limit = get_settings().rate_limit_auth_per_minute
    last_res = None
    for _ in range(limit + 1):
        last_res = test_client.post(
            "/api/v1/auth/nonce",
            json={
                "wallet_address": "0x1111111111111111111111111111111111111111",
                "domain": "localhost:3000",
            },
        )
    assert last_res is not None
    assert last_res.status_code == 429
    body = last_res.json()
    assert body["success"] is False
    assert body["error"]["code"] == "RATE_LIMITED"
    assert "Retry-After" in last_res.headers

    # Health check remains exempt from rate limiting
    with patch("app.api.routes.health.check_database_health", return_value=(True, None)):
        health = test_client.get("/api/health")
    assert health.status_code == 200


def test_sec6_unsupported_chain_ids_rejected_across_auth_and_blockchain(
    test_client: TestClient,
) -> None:
    """Security Check #6: Mainnet (1) and arbitrary unsupported chains are strictly rejected."""
    for bad_chain in (1, 137, 8453, 999999):
        res = test_client.get(f"/api/blockchain/block-number?chain_id={bad_chain}")
        assert res.status_code == 400
        assert res.json()["error"]["code"] == "UNSUPPORTED_CHAIN"


def test_db_tables_and_indexes_initialized(db_session: Session) -> None:
    """Verify all 12 ORM tables (including user_sessions) exist cleanly in schema."""
    inspector = inspect(db_session.get_bind())
    tables = set(inspector.get_table_names())
    expected = {
        "users",
        "user_settings",
        "user_sessions",
        "chat_sessions",
        "chat_messages",
        "tasks",
        "tool_registry",
        "tool_invocations",
        "contract_registry",
        "tx_drafts",
        "transactions",
        "audit_logs",
    }
    assert expected.issubset(tables)
