import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from eth_account import Account
from eth_account.messages import encode_defunct
from eth_account.signers.local import LocalAccount
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.auth import build_siwe_message
from app.core.config import get_settings
from app.db.models import Task, Transaction, TxDraft, User


def _login_wallet(client: TestClient) -> tuple[LocalAccount, str, dict[str, str]]:
    acct = Account.create()
    nonce_resp = client.post(
        "/api/v1/auth/nonce",
        json={
            "wallet_address": acct.address,
            "domain": "localhost:3000",
            "uri": "http://localhost:3000",
        },
    )
    assert nonce_resp.status_code == 200
    message = nonce_resp.json()["data"]["message"]
    signed = acct.sign_message(encode_defunct(text=message))
    sig_hex = "0x" + signed.signature.hex()

    verify_resp = client.post(
        "/api/v1/auth/verify",
        json={"message": message, "signature": sig_hex},
    )
    assert verify_resp.status_code == 200
    cookie_name = get_settings().session_cookie_name
    token = verify_resp.cookies.get(cookie_name)
    assert token is not None
    client.cookies.clear()
    return acct, token, {"message": message, "signature": sig_hex}


def test_unauthenticated_requests_are_rejected(test_client: TestClient) -> None:
    protected = [
        ("GET", "/api/v1/auth/me"),
        ("GET", "/api/v1/workspace/summary"),
        ("GET", "/api/v1/chat/sessions"),
        ("GET", "/api/v1/tasks"),
        ("GET", "/api/v1/transactions"),
        ("GET", "/api/v1/tools"),
        ("GET", "/api/v1/settings"),
    ]
    for method, path in protected:
        resp = test_client.request(method, path)
        assert resp.status_code == 401, f"{method} {path} expected 401, got {resp.status_code}"
        assert resp.json()["error"]["code"] == "UNAUTHORIZED"


def test_siwe_replay_protection_and_security_checks(
    test_client: TestClient,
    db_session: Session,
) -> None:
    acct, token, first_payload = _login_wallet(test_client)

    # 1. Exact replay of already-used SIWE signature must fail (single-use nonce)
    replay_resp = test_client.post("/api/v1/auth/verify", json=first_payload)
    assert replay_resp.status_code == 401
    assert replay_resp.json()["error"]["code"] == "UNAUTHORIZED"

    # 2. Verify authenticated /auth/me works and logout revokes session server-side
    me_resp = test_client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["data"]["wallet_address"] == acct.address.lower()
    assert me_resp.json()["data"]["active_chain_id"] == 84532

    logout_resp = test_client.post(
        "/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"}
    )
    assert logout_resp.status_code == 200
    assert logout_resp.json()["data"]["session_revoked"] is True

    # Reusing revoked token after logout must fail
    after_logout = test_client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert after_logout.status_code == 401

    # 3. Disallowed domain rejected
    bad_domain = test_client.post(
        "/api/v1/auth/nonce",
        json={
            "wallet_address": acct.address,
            "domain": "evil.attacker.example",
            "uri": "https://evil.attacker.example",
        },
    )
    assert bad_domain.status_code == 401

    # 4. Unsupported chain ID inside SIWE message rejected
    fresh = test_client.post(
        "/api/v1/auth/nonce",
        json={"wallet_address": acct.address, "domain": "localhost:3000"},
    ).json()["data"]
    now = datetime.now(UTC)
    wrong_chain_msg = build_siwe_message(
        domain="localhost:3000",
        address=acct.address.lower(),
        uri="http://localhost:3000",
        chain_id=1,  # Ethereum Mainnet (unsupported)
        nonce=fresh["nonce"],
        issued_at=now,
        expires_at=now + timedelta(minutes=5),
        chain_name="Ethereum Mainnet",
    )
    wrong_chain_sig = "0x" + acct.sign_message(encode_defunct(text=wrong_chain_msg)).signature.hex()
    wrong_chain_resp = test_client.post(
        "/api/v1/auth/verify",
        json={"message": wrong_chain_msg, "signature": wrong_chain_sig},
    )
    assert wrong_chain_resp.status_code == 400
    assert wrong_chain_resp.json()["error"]["code"] == "UNSUPPORTED_CHAIN"

    # 5. Signer mismatch (Wallet B signs Wallet A's message) rejected
    other_wallet = Account.create()
    forged_sig = (
        "0x" + other_wallet.sign_message(encode_defunct(text=fresh["message"])).signature.hex()
    )
    mismatch_resp = test_client.post(
        "/api/v1/auth/verify",
        json={"message": fresh["message"], "signature": forged_sig},
    )
    assert mismatch_resp.status_code == 401

    # 6. Expired nonce rejected
    user_row = db_session.query(User).filter_by(wallet_address=acct.address.lower()).one()
    user_row.nonce_expires_at = datetime.now(UTC) - timedelta(seconds=10)
    db_session.commit()
    valid_sig_for_expired = (
        "0x" + acct.sign_message(encode_defunct(text=fresh["message"])).signature.hex()
    )
    expired_resp = test_client.post(
        "/api/v1/auth/verify",
        json={"message": fresh["message"], "signature": valid_sig_for_expired},
    )
    assert expired_resp.status_code == 401

    # 7. Backend rejects unexpected sensitive fields such as private_key
    private_key_attempt = test_client.post(
        "/api/v1/auth/nonce",
        json={
            "wallet_address": acct.address,
            "private_key": "0x" + "1" * 64,
        },
    )
    assert private_key_attempt.status_code == 400
    assert private_key_attempt.json()["error"]["code"] == "VALIDATION_ERROR"


def test_user_data_isolation_across_sessions_tasks_and_transactions(
    test_client: TestClient,
    db_session: Session,
) -> None:
    acct_a, token_a, _ = _login_wallet(test_client)
    _, token_b, _ = _login_wallet(test_client)

    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # User A creates a chat session via API
    s_resp = test_client.post(
        "/api/v1/chat/sessions",
        json={"title": "User A Private Session"},
        headers=headers_a,
    )
    assert s_resp.status_code == 201
    session_a_id = s_resp.json()["data"]["id"]

    # Seed User A's task, tx_draft, and transaction in DB
    user_a = db_session.query(User).filter_by(wallet_address=acct_a.address.lower()).one()
    task_a = Task(
        id=uuid.uuid4(),
        user_id=user_a.id,
        session_id=uuid.UUID(session_a_id),
        user_intent="Query my private Base Sepolia balance",
        status="succeeded",
    )
    db_session.add(task_a)
    db_session.flush()

    draft_a = TxDraft(
        id=uuid.uuid4(),
        task_id=task_a.id,
        user_id=user_a.id,
        chain_id=84532,
        from_address=user_a.wallet_address,
        to_address="0x" + "2" * 40,
        value_wei=Decimal("1000000000000000"),
        data_hex="0x",
        human_summary="Transfer 0.001 ETH on Base Sepolia",
        draft_hash="0x" + "a" * 64,
        status="submitted",
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
    )
    db_session.add(draft_a)
    db_session.flush()

    tx_a = Transaction(
        id=uuid.uuid4(),
        draft_id=draft_a.id,
        task_id=task_a.id,
        user_id=user_a.id,
        chain_id=84532,
        tx_hash="0x" + "b" * 64,
        from_address=user_a.wallet_address,
        to_address="0x" + "2" * 40,
        value_wei=Decimal("1000000000000000"),
        status="confirmed",
    )
    db_session.add(tx_a)
    db_session.commit()

    # User A sees own data
    assert test_client.get("/api/v1/chat/sessions", headers=headers_a).json()["data"]["total"] == 1
    assert test_client.get("/api/v1/tasks", headers=headers_a).json()["data"]["total"] == 1
    assert test_client.get("/api/v1/transactions", headers=headers_a).json()["data"]["total"] == 1
    summary_a = test_client.get("/api/v1/workspace/summary", headers=headers_a).json()["data"]
    assert summary_a["metrics"]["total_sessions"] == 1
    assert summary_a["metrics"]["total_tasks"] == 1
    assert summary_a["metrics"]["confirmed_transactions"] == 1

    # User B MUST NOT see User A's data in list or summary endpoints
    assert test_client.get("/api/v1/chat/sessions", headers=headers_b).json()["data"]["total"] == 0
    assert test_client.get("/api/v1/tasks", headers=headers_b).json()["data"]["total"] == 0
    assert test_client.get("/api/v1/transactions", headers=headers_b).json()["data"]["total"] == 0
    summary_b = test_client.get("/api/v1/workspace/summary", headers=headers_b).json()["data"]
    assert summary_b["metrics"]["total_sessions"] == 0
    assert summary_b["metrics"]["total_tasks"] == 0
    assert summary_b["metrics"]["confirmed_transactions"] == 0

    # User B direct ID access to User A's session, task, or transaction MUST return 403
    for path in (
        f"/api/v1/chat/sessions/{session_a_id}",
        f"/api/v1/tasks/{task_a.id}",
        f"/api/v1/transactions/{tx_a.id}",
    ):
        resp = test_client.get(path, headers=headers_b)
        assert resp.status_code == 403, f"Expected 403 on {path}, got {resp.status_code}"
        assert resp.json()["error"]["code"] == "FORBIDDEN_RESOURCE"

    del_resp = test_client.delete(f"/api/v1/chat/sessions/{session_a_id}", headers=headers_b)
    assert del_resp.status_code == 403
    assert del_resp.json()["error"]["code"] == "FORBIDDEN_RESOURCE"
