from collections.abc import Callable
from typing import Any

import httpx
from eth_abi import encode as abi_encode
from fastapi.testclient import TestClient

from app.api.routes.blockchain import get_blockchain_adapter
from app.blockchain.adapter import BlockchainAdapter, validate_wallet_address
from app.core.config import Settings
from app.main import app as fastapi_app

VALID_ADDR = "0x4200000000000000000000000000000000000006"
VALID_TOKEN = "0x036CbD53842c5426634e7929541eC2318f3dCF7e"
VALID_TX_HASH = "0x" + "ab" * 32


def _make_mock_adapter(
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    rpc_url: str = "https://rpc.mock.test",
    max_retries: int = 2,
) -> BlockchainAdapter:
    settings = Settings(
        active_chain_id=84532,
        active_rpc_url=rpc_url,
        rpc_timeout_seconds=1.0,
        rpc_max_retries=max_retries,
        rpc_retry_backoff_seconds=0.05,
    )
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return BlockchainAdapter(settings=settings, http_client=client)


def _rpc_ok(result: Any) -> httpx.Response:
    return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": result})


def test_validate_wallet_address_cases() -> None:
    ok_lower = validate_wallet_address(VALID_ADDR.lower())
    assert ok_lower.is_valid is True
    assert ok_lower.checksum_address == VALID_ADDR

    ok_checksum = validate_wallet_address(VALID_TOKEN)
    assert ok_checksum.is_valid is True
    assert ok_checksum.is_zero_address is False

    zero = validate_wallet_address("0x" + "0" * 40)
    assert zero.is_valid is True
    assert zero.is_zero_address is True

    bad_short = validate_wallet_address("0x1234")
    assert bad_short.is_valid is False

    bad_chars = validate_wallet_address("0x" + "z" * 40)
    assert bad_chars.is_valid is False

    # Flip one letter's case in checksummed address -> invalid EIP-55 checksum
    broken_checksum = VALID_TOKEN[:-1] + VALID_TOKEN[-1].upper()
    assert validate_wallet_address(broken_checksum).is_valid is False


def test_invalid_address_tx_hash_and_chain_id_via_api(test_client: TestClient) -> None:
    adapter = _make_mock_adapter(lambda _req: _rpc_ok("0x1"))
    fastapi_app.dependency_overrides[get_blockchain_adapter] = lambda: adapter
    try:
        r_addr = test_client.get("/api/blockchain/balance/not-an-address")
        assert r_addr.status_code == 400
        assert r_addr.json()["error"]["code"] == "INVALID_ADDRESS"

        r_token = test_client.get(
            f"/api/blockchain/balance/{VALID_ADDR}?token_address=0xdeadbeef"
        )
        assert r_token.status_code == 400
        assert r_token.json()["error"]["code"] == "INVALID_ADDRESS"

        r_tx = test_client.get("/api/blockchain/transaction/0x123456")
        assert r_tx.status_code == 400
        assert r_tx.json()["error"]["code"] == "INVALID_TX_HASH"

        r_chain = test_client.get("/api/blockchain/block-number?chain_id=1")
        assert r_chain.status_code == 400
        assert r_chain.json()["error"]["code"] == "UNSUPPORTED_CHAIN"
    finally:
        fastapi_app.dependency_overrides.pop(get_blockchain_adapter, None)


def test_rpc_timeout_retries_and_never_returns_zero_balance(test_client: TestClient) -> None:
    call_count = 0

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        raise httpx.ReadTimeout("simulated RPC timeout", request=request)

    adapter = _make_mock_adapter(timeout_handler, max_retries=2)
    fastapi_app.dependency_overrides[get_blockchain_adapter] = lambda: adapter
    try:
        resp = test_client.get(f"/api/blockchain/balance/{VALID_ADDR}")
        assert resp.status_code == 504
        body = resp.json()
        assert body["error"]["code"] == "RPC_TIMEOUT"
        assert call_count == 3  # 1 initial + 2 retries
    finally:
        fastapi_app.dependency_overrides.pop(get_blockchain_adapter, None)


def test_rpc_network_error_retries_and_recovers_or_fails_cleanly(
    test_client: TestClient,
) -> None:
    attempts = 0

    def transient_then_ok(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise httpx.ConnectError("transient network drop", request=request)
        payload = request.read().decode("utf-8")
        if "eth_blockNumber" in payload:
            return _rpc_ok("0x100")
        return _rpc_ok("0xde0b6b3a7640000")  # 1 ETH

    adapter_recover = _make_mock_adapter(transient_then_ok, max_retries=2)
    fastapi_app.dependency_overrides[get_blockchain_adapter] = lambda: adapter_recover
    try:
        ok_resp = test_client.get(f"/api/blockchain/balance/{VALID_ADDR}")
        assert ok_resp.status_code == 200
        assert ok_resp.json()["data"]["balance_eth"] == "1"
        assert attempts >= 2
    finally:
        fastapi_app.dependency_overrides.pop(get_blockchain_adapter, None)

    def always_503(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="Service Unavailable")

    adapter_fail = _make_mock_adapter(always_503, max_retries=1)
    fastapi_app.dependency_overrides[get_blockchain_adapter] = lambda: adapter_fail
    try:
        err_resp = test_client.get(f"/api/blockchain/balance/{VALID_ADDR}")
        assert err_resp.status_code == 502
        assert err_resp.json()["error"]["code"] == "RPC_NETWORK_ERROR"
    finally:
        fastapi_app.dependency_overrides.pop(get_blockchain_adapter, None)


def test_abnormal_rpc_payloads_are_rejected(test_client: TestClient) -> None:
    # 1. Invalid JSON body
    adapter_bad_json = _make_mock_adapter(
        lambda _req: httpx.Response(200, text="<html>broken gateway</html>"),
        max_retries=0,
    )
    fastapi_app.dependency_overrides[get_blockchain_adapter] = lambda: adapter_bad_json
    try:
        r = test_client.get("/api/blockchain/block-number")
        assert r.status_code == 502
        assert r.json()["error"]["code"] == "RPC_INVALID_RESPONSE"
    finally:
        fastapi_app.dependency_overrides.pop(get_blockchain_adapter, None)

    # 2. JSON-RPC error object
    adapter_rpc_err = _make_mock_adapter(
        lambda _req: httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "error": {"code": -32000, "message": "execution reverted"},
            },
        ),
        max_retries=0,
    )
    fastapi_app.dependency_overrides[get_blockchain_adapter] = lambda: adapter_rpc_err
    try:
        r = test_client.get(f"/api/blockchain/balance/{VALID_ADDR}")
        assert r.status_code == 502
        assert r.json()["error"]["code"] == "RPC_EXECUTION_ERROR"
    finally:
        fastapi_app.dependency_overrides.pop(get_blockchain_adapter, None)

    # 3. Non-hex balance string -> MUST NOT coerce to 0
    def malformed_balance(req: httpx.Request) -> httpx.Response:
        if b"eth_blockNumber" in req.content:
            return _rpc_ok("0x10")
        return _rpc_ok("not_a_hex_value")

    adapter_bad_hex = _make_mock_adapter(malformed_balance, max_retries=0)
    fastapi_app.dependency_overrides[get_blockchain_adapter] = lambda: adapter_bad_hex
    try:
        r = test_client.get(f"/api/blockchain/balance/{VALID_ADDR}")
        assert r.status_code == 502
        assert r.json()["error"]["code"] == "RPC_INVALID_RESPONSE"
    finally:
        fastapi_app.dependency_overrides.pop(get_blockchain_adapter, None)

    # 4. RPC eth_chainId mismatch (returns mainnet 0x1 when Base Sepolia 84532 expected)
    adapter_wrong_chain = _make_mock_adapter(
        lambda _req: _rpc_ok("0x1"),
        max_retries=0,
    )
    fastapi_app.dependency_overrides[get_blockchain_adapter] = lambda: adapter_wrong_chain
    try:
        r = test_client.get("/api/blockchain/health")
        assert r.status_code == 502
        assert r.json()["error"]["code"] == "RPC_CHAIN_MISMATCH"
    finally:
        fastapi_app.dependency_overrides.pop(get_blockchain_adapter, None)

    # 5. Unconfigured RPC URL -> 503 RPC_NOT_CONFIGURED
    adapter_unconfigured = _make_mock_adapter(lambda _req: _rpc_ok("0x1"), rpc_url="")
    fastapi_app.dependency_overrides[get_blockchain_adapter] = lambda: adapter_unconfigured
    try:
        r = test_client.get("/api/blockchain/block-number")
        assert r.status_code == 503
        assert r.json()["error"]["code"] == "RPC_NOT_CONFIGURED"
    finally:
        fastapi_app.dependency_overrides.pop(get_blockchain_adapter, None)


def test_erc20_balance_and_non_contract_rejection(test_client: TestClient) -> None:
    # EOA passed as token contract -> 400 INVALID_TOKEN_CONTRACT (never fake 0!)
    def eoa_handler(req: httpx.Request) -> httpx.Response:
        if b"eth_blockNumber" in req.content:
            return _rpc_ok("0x200")
        if b"eth_getCode" in req.content:
            return _rpc_ok("0x")
        return _rpc_ok("0x0")

    adapter_eoa = _make_mock_adapter(eoa_handler)
    fastapi_app.dependency_overrides[get_blockchain_adapter] = lambda: adapter_eoa
    try:
        r = test_client.get(f"/api/blockchain/balance/{VALID_ADDR}?token_address={VALID_TOKEN}")
        assert r.status_code == 400
        assert r.json()["error"]["code"] == "INVALID_TOKEN_CONTRACT"
    finally:
        fastapi_app.dependency_overrides.pop(get_blockchain_adapter, None)

    # Valid ERC-20 mock (12.5 USDC with decimals=6)
    def erc20_ok_handler(req: httpx.Request) -> httpx.Response:
        body = req.content.decode("utf-8")
        if "eth_blockNumber" in body:
            return _rpc_ok("0x200")
        if "eth_getCode" in body:
            return _rpc_ok("0x60806040")
        if "0x70a08231" in body:
            return _rpc_ok("0x" + abi_encode(["uint256"], [12_500_000]).hex())
        if "0x313ce567" in body:
            return _rpc_ok("0x" + abi_encode(["uint8"], [6]).hex())
        if "0x95d89b41" in body:
            return _rpc_ok("0x" + abi_encode(["string"], ["USDC"]).hex())
        return _rpc_ok("0x0")

    adapter_erc20 = _make_mock_adapter(erc20_ok_handler)
    fastapi_app.dependency_overrides[get_blockchain_adapter] = lambda: adapter_erc20
    try:
        r = test_client.get(f"/api/blockchain/balance/{VALID_ADDR}?token_address={VALID_TOKEN}")
        assert r.status_code == 200
        data = r.json()["data"]
        assert data["asset_type"] == "erc20"
        assert data["symbol"] == "USDC"
        assert data["decimals"] == 6
        assert data["raw_balance"] == "12500000"
        assert data["formatted_balance"] == "12.5"
    finally:
        fastapi_app.dependency_overrides.pop(get_blockchain_adapter, None)


def test_transaction_and_receipt_states_mocked(test_client: TestClient) -> None:
    def tx_confirmed_handler(req: httpx.Request) -> httpx.Response:
        body = req.content.decode("utf-8")
        if "eth_getTransactionByHash" in body:
            return _rpc_ok(
                {
                    "hash": VALID_TX_HASH,
                    "from": VALID_ADDR,
                    "to": VALID_TOKEN,
                    "value": "0x2386f26fc10000",  # 0.01 ETH
                    "nonce": "0x5",
                    "gas": "0x5208",
                    "gasPrice": "0x3b9aca00",
                    "blockNumber": "0x100",
                    "blockHash": "0x" + "cc" * 32,
                    "transactionIndex": "0x1",
                    "input": "0x",
                }
            )
        if "eth_getTransactionReceipt" in body:
            return _rpc_ok(
                {
                    "transactionHash": VALID_TX_HASH,
                    "status": "0x1",
                    "blockNumber": "0x100",
                    "blockHash": "0x" + "cc" * 32,
                    "gasUsed": "0x5208",
                    "effectiveGasPrice": "0x3b9aca00",
                    "cumulativeGasUsed": "0x5208",
                    "logs": [],
                }
            )
        return _rpc_ok(None)

    adapter = _make_mock_adapter(tx_confirmed_handler)
    fastapi_app.dependency_overrides[get_blockchain_adapter] = lambda: adapter
    try:
        r = test_client.get(f"/api/blockchain/transaction/{VALID_TX_HASH}")
        assert r.status_code == 200
        data = r.json()["data"]
        assert data["found"] is True
        assert data["status"] == "confirmed"
        assert data["transaction"]["value_eth"] == "0.01"
        assert data["receipt"]["gas_used"] == 21000
    finally:
        fastapi_app.dependency_overrides.pop(get_blockchain_adapter, None)
