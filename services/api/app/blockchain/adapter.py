import re
import time
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

import httpx
from eth_abi import decode as abi_decode
from eth_abi import encode as abi_encode
from eth_utils import is_checksum_address, to_checksum_address
from fastapi import status

from app.blockchain.rpc_client import EvmRpcClient
from app.blockchain.schemas import (
    AddressValidationResult,
    BlockchainHealthResult,
    BlockNumberResult,
    Erc20BalanceResult,
    NativeBalanceResult,
    TransactionDetail,
    TransactionLookupResult,
    TransactionReceiptDetail,
)
from app.core.chains import ChainConfig, describe_rpc_source, resolve_rpc_url
from app.core.config import Settings, get_settings
from app.core.errors import AppError

_HEX_ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
_HEX_TX_HASH_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
_HEX_QUANTITY_RE = re.compile(r"^0x[0-9a-fA-F]+$")
_HEX_DATA_RE = re.compile(r"^0x[0-9a-fA-F]*$")

_ZERO_ADDRESS = "0x0000000000000000000000000000000000000000"

# Standard ERC-20 function selectors
_SELECTOR_BALANCE_OF = "0x70a08231"
_SELECTOR_DECIMALS = "0x313ce567"
_SELECTOR_SYMBOL = "0x95d89b41"


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _parse_hex_int(raw: Any, field_name: str) -> int:
    if not isinstance(raw, str) or not _HEX_QUANTITY_RE.match(raw):
        raise AppError(
            code="RPC_INVALID_RESPONSE",
            message=f"链上 RPC 返回的 {field_name} 非合法十六进制数值。",
            status_code=status.HTTP_502_BAD_GATEWAY,
            details={"field": field_name, "received_type": type(raw).__name__},
        )
    return int(raw, 16)


def _parse_optional_hex_int(raw: Any, field_name: str) -> int | None:
    if raw is None:
        return None
    return _parse_hex_int(raw, field_name)


def _format_units(raw_amount: int, decimals: int) -> str:
    if decimals <= 0:
        return str(raw_amount)
    value = Decimal(raw_amount) / (Decimal(10) ** decimals)
    formatted = format(value, "f")
    if "." in formatted:
        formatted = formatted.rstrip("0").rstrip(".")
    return formatted or "0"


def _hex_to_bytes(raw: Any, field_name: str) -> bytes:
    if not isinstance(raw, str) or not _HEX_DATA_RE.match(raw) or len(raw) % 2 != 0:
        raise AppError(
            code="RPC_INVALID_RESPONSE",
            message=f"链上 RPC 返回的 {field_name} 非合法十六进制字节流。",
            status_code=status.HTTP_502_BAD_GATEWAY,
            details={"field": field_name},
        )
    return bytes.fromhex(raw[2:])


def validate_wallet_address(address: str) -> AddressValidationResult:
    """Validate EVM address syntax and EIP-55 checksum when mixed-case."""
    raw = address.strip()
    if not _HEX_ADDRESS_RE.match(raw):
        return AddressValidationResult(
            is_valid=False,
            input_address=address,
            error="无效的 EVM 钱包地址格式（须为 0x 开头的 40 位十六进制字符）。",
        )

    hex_part = raw[2:]
    is_mixed_case = hex_part != hex_part.lower() and hex_part != hex_part.upper()
    if is_mixed_case and not is_checksum_address(raw):
        return AddressValidationResult(
            is_valid=False,
            input_address=address,
            error="混合大小写地址未通过 EIP-55 校验和验证，请核对地址拼写。",
        )

    normalized = raw.lower()
    checksummed = to_checksum_address(normalized)
    return AddressValidationResult(
        is_valid=True,
        input_address=address,
        normalized_address=normalized,
        checksum_address=checksummed,
        is_zero_address=normalized == _ZERO_ADDRESS,
    )


def require_valid_address(address: str, field_label: str = "wallet_address") -> tuple[str, str]:
    res = validate_wallet_address(address)
    if not res.is_valid or not res.normalized_address or not res.checksum_address:
        raise AppError(
            code="INVALID_ADDRESS",
            message=res.error or f"无效的地址参数：{field_label}。",
            status_code=status.HTTP_400_BAD_REQUEST,
            details={"field": field_label, "input": address},
        )
    return res.normalized_address, res.checksum_address


def require_valid_tx_hash(tx_hash: str) -> str:
    cleaned = tx_hash.strip()
    if not _HEX_TX_HASH_RE.match(cleaned):
        raise AppError(
            code="INVALID_TX_HASH",
            message="无效的交易哈希格式（须为 0x 开头的 64 位十六进制字符）。",
            status_code=status.HTTP_400_BAD_REQUEST,
            details={"input": tx_hash},
        )
    return cleaned.lower()


class BlockchainAdapter:
    """Independent, read-only EVM Blockchain Adapter with centralized chain & RPC management."""

    def __init__(
        self,
        settings: Settings | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._settings = settings
        self._http_client = http_client

    @property
    def settings(self) -> Settings:
        return self._settings if self._settings is not None else get_settings()

    def _build_client(self, chain_id: int | None) -> tuple[ChainConfig, str, EvmRpcClient]:
        s = self.settings
        chain, rpc_url = resolve_rpc_url(chain_id, s.active_chain_id, s.active_rpc_url)
        client = EvmRpcClient(
            rpc_url=rpc_url,
            timeout_seconds=s.rpc_timeout_seconds,
            max_retries=s.rpc_max_retries,
            retry_backoff_seconds=s.rpc_retry_backoff_seconds,
            http_client=self._http_client,
        )
        return chain, rpc_url, client

    def _verify_rpc_chain_id(self, client: EvmRpcClient, expected: ChainConfig) -> None:
        raw_chain = client.call("eth_chainId")
        actual_chain_id = _parse_hex_int(raw_chain, "eth_chainId")
        if actual_chain_id != expected.chain_id:
            raise AppError(
                code="RPC_CHAIN_MISMATCH",
                message=(
                    f"RPC 节点返回链 ID（{actual_chain_id}）与配置的 "
                    f"{expected.name}（{expected.chain_id}）不匹配。"
                ),
                status_code=status.HTTP_502_BAD_GATEWAY,
                details={
                    "expected_chain_id": expected.chain_id,
                    "actual_chain_id": actual_chain_id,
                },
            )

    def check_health(self, chain_id: int | None = None) -> BlockchainHealthResult:
        chain, rpc_url, client = self._build_client(chain_id)
        started = time.perf_counter()
        self._verify_rpc_chain_id(client, chain)
        raw_block = client.call("eth_blockNumber")
        block_num = _parse_hex_int(raw_block, "eth_blockNumber")
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        return BlockchainHealthResult(
            status="ok",
            chain_id=chain.chain_id,
            network_name=chain.name,
            latest_block_number=block_num,
            latency_ms=latency_ms,
            source=describe_rpc_source(chain, rpc_url, "eth_chainId+eth_blockNumber"),
            queried_at=_now_iso(),
        )

    def get_block_number(self, chain_id: int | None = None) -> BlockNumberResult:
        chain, rpc_url, client = self._build_client(chain_id)
        raw_block = client.call("eth_blockNumber")
        block_num = _parse_hex_int(raw_block, "eth_blockNumber")
        return BlockNumberResult(
            chain_id=chain.chain_id,
            network_name=chain.name,
            block_number=block_num,
            block_number_hex=raw_block,
            source=describe_rpc_source(chain, rpc_url, "eth_blockNumber"),
            queried_at=_now_iso(),
        )

    def get_native_balance(
        self,
        address: str,
        chain_id: int | None = None,
    ) -> NativeBalanceResult:
        normalized_addr, checksum_addr = require_valid_address(address, "address")
        chain, rpc_url, client = self._build_client(chain_id)

        raw_block = client.call("eth_blockNumber")
        block_num = _parse_hex_int(raw_block, "eth_blockNumber")
        raw_balance = client.call("eth_getBalance", [checksum_addr, raw_block])
        balance_wei = _parse_hex_int(raw_balance, "eth_getBalance")

        return NativeBalanceResult(
            chain_id=chain.chain_id,
            network_name=chain.name,
            address=normalized_addr,
            checksum_address=checksum_addr,
            symbol=chain.native_symbol,
            decimals=18,
            balance_wei=str(balance_wei),
            balance_eth=_format_units(balance_wei, 18),
            block_number=block_num,
            source=describe_rpc_source(chain, rpc_url, "eth_getBalance"),
            queried_at=_now_iso(),
        )

    def get_erc20_balance(
        self,
        address: str,
        token_address: str,
        chain_id: int | None = None,
    ) -> Erc20BalanceResult:
        normalized_addr, checksum_addr = require_valid_address(address, "address")
        normalized_token, checksum_token = require_valid_address(token_address, "token_address")
        if normalized_token == _ZERO_ADDRESS:
            raise AppError(
                code="INVALID_TOKEN_CONTRACT",
                message="代币合约地址不能为零地址。",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        chain, rpc_url, client = self._build_client(chain_id)
        raw_block = client.call("eth_blockNumber")
        block_num = _parse_hex_int(raw_block, "eth_blockNumber")

        # Confirm token_address is an actual deployed smart contract (never return fake 0 for EOA)
        code = client.call("eth_getCode", [checksum_token, raw_block])
        code_bytes = _hex_to_bytes(code, "eth_getCode")
        if len(code_bytes) == 0:
            raise AppError(
                code="INVALID_TOKEN_CONTRACT",
                message=f"地址 {checksum_token} 在 {chain.name} 上不是已部署的合约地址。",
                status_code=status.HTTP_400_BAD_REQUEST,
                details={"token_address": checksum_token, "chain_id": chain.chain_id},
            )

        encoded_arg = abi_encode(["address"], [checksum_addr]).hex()
        balance_calldata = f"{_SELECTOR_BALANCE_OF}{encoded_arg}"
        raw_bal_hex = client.call(
            "eth_call",
            [{"to": checksum_token, "data": balance_calldata}, raw_block],
        )
        bal_bytes = _hex_to_bytes(raw_bal_hex, "erc20.balanceOf")
        if len(bal_bytes) < 32:
            raise AppError(
                code="RPC_INVALID_RESPONSE",
                message="ERC-20 balanceOf 返回数据为空或格式异常（目标可能非标准 ERC-20 合约）。",
                status_code=status.HTTP_502_BAD_GATEWAY,
                details={"token_address": checksum_token},
            )
        (raw_balance,) = abi_decode(["uint256"], bal_bytes[:32])

        # Query decimals()
        raw_dec_hex = client.call(
            "eth_call",
            [{"to": checksum_token, "data": _SELECTOR_DECIMALS}, raw_block],
        )
        dec_bytes = _hex_to_bytes(raw_dec_hex, "erc20.decimals")
        if len(dec_bytes) < 32:
            raise AppError(
                code="RPC_INVALID_RESPONSE",
                message="ERC-20 decimals() 返回数据异常。",
                status_code=status.HTTP_502_BAD_GATEWAY,
                details={"token_address": checksum_token},
            )
        (decimals_val,) = abi_decode(["uint8"], dec_bytes[:32])
        decimals = int(decimals_val)

        # Query symbol() — supports both standard dynamic string and legacy bytes32
        symbol = self._read_erc20_symbol(client, checksum_token, raw_block)

        return Erc20BalanceResult(
            chain_id=chain.chain_id,
            network_name=chain.name,
            address=normalized_addr,
            checksum_address=checksum_addr,
            token_address=normalized_token,
            token_checksum_address=checksum_token,
            symbol=symbol,
            decimals=decimals,
            raw_balance=str(raw_balance),
            formatted_balance=_format_units(int(raw_balance), decimals),
            block_number=block_num,
            source=describe_rpc_source(chain, rpc_url, "eth_call:balanceOf"),
            queried_at=_now_iso(),
        )

    def _read_erc20_symbol(
        self,
        client: EvmRpcClient,
        checksum_token: str,
        block_tag: str,
    ) -> str:
        try:
            raw_sym_hex = client.call(
                "eth_call",
                [{"to": checksum_token, "data": _SELECTOR_SYMBOL}, block_tag],
            )
            sym_bytes = _hex_to_bytes(raw_sym_hex, "erc20.symbol")
            if len(sym_bytes) == 32:
                decoded_b32 = sym_bytes.rstrip(b"\x00").decode("utf-8", errors="replace").strip()
                return decoded_b32 or "ERC20"
            if len(sym_bytes) >= 64:
                (decoded_str,) = abi_decode(["string"], sym_bytes)
                return str(decoded_str).strip() or "ERC20"
        except AppError:
            # Some non-standard ERC-20 contracts omit optional symbol(); keep query honest
            return "UNKNOWN"
        except Exception:
            return "UNKNOWN"
        return "UNKNOWN"

    def get_transaction(
        self,
        tx_hash: str,
        chain_id: int | None = None,
    ) -> TransactionDetail | None:
        normalized_hash = require_valid_tx_hash(tx_hash)
        _chain, _rpc_url, client = self._build_client(chain_id)
        raw_tx = client.call("eth_getTransactionByHash", [normalized_hash])
        if raw_tx is None:
            return None
        if not isinstance(raw_tx, dict):
            raise AppError(
                code="RPC_INVALID_RESPONSE",
                message="eth_getTransactionByHash 返回结构异常。",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )

        value_wei = _parse_hex_int(raw_tx.get("value"), "transaction.value")
        nonce = _parse_hex_int(raw_tx.get("nonce"), "transaction.nonce")
        gas = _parse_hex_int(raw_tx.get("gas"), "transaction.gas")
        gas_price = _parse_optional_hex_int(raw_tx.get("gasPrice"), "transaction.gasPrice")
        max_fee = _parse_optional_hex_int(raw_tx.get("maxFeePerGas"), "transaction.maxFeePerGas")
        max_priority = _parse_optional_hex_int(
            raw_tx.get("maxPriorityFeePerGas"), "transaction.maxPriorityFeePerGas"
        )
        block_number = _parse_optional_hex_int(raw_tx.get("blockNumber"), "transaction.blockNumber")
        tx_index = _parse_optional_hex_int(
            raw_tx.get("transactionIndex"), "transaction.transactionIndex"
        )
        input_hex_raw = raw_tx.get("input", "0x")
        input_bytes = len(_hex_to_bytes(input_hex_raw, "transaction.input"))
        normalized_input_hex = input_hex_raw.lower() if isinstance(input_hex_raw, str) else "0x"

        from_addr = raw_tx.get("from")
        to_addr = raw_tx.get("to")
        return TransactionDetail(
            tx_hash=normalized_hash,
            from_address=to_checksum_address(from_addr) if isinstance(from_addr, str) else None,
            to_address=to_checksum_address(to_addr) if isinstance(to_addr, str) else None,
            value_wei=str(value_wei),
            value_eth=_format_units(value_wei, 18),
            nonce=nonce,
            gas=gas,
            gas_price_wei=str(gas_price) if gas_price is not None else None,
            max_fee_per_gas_wei=str(max_fee) if max_fee is not None else None,
            max_priority_fee_per_gas_wei=str(max_priority) if max_priority is not None else None,
            block_number=block_number,
            block_hash=(
                raw_tx.get("blockHash") if isinstance(raw_tx.get("blockHash"), str) else None
            ),
            transaction_index=tx_index,
            input_hex=normalized_input_hex,
            input_data_bytes=input_bytes,
        )

    def get_transaction_receipt(
        self,
        tx_hash: str,
        chain_id: int | None = None,
    ) -> TransactionReceiptDetail | None:
        normalized_hash = require_valid_tx_hash(tx_hash)
        _chain, _rpc_url, client = self._build_client(chain_id)
        raw_rcpt = client.call("eth_getTransactionReceipt", [normalized_hash])
        if raw_rcpt is None:
            return None
        if not isinstance(raw_rcpt, dict):
            raise AppError(
                code="RPC_INVALID_RESPONSE",
                message="eth_getTransactionReceipt 返回结构异常。",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )

        status_code = _parse_optional_hex_int(raw_rcpt.get("status"), "receipt.status")
        rcpt_status: Literal["confirmed", "reverted", "unknown"]
        if status_code == 1:
            rcpt_status = "confirmed"
        elif status_code == 0:
            rcpt_status = "reverted"
        else:
            rcpt_status = "unknown"

        block_number = _parse_hex_int(raw_rcpt.get("blockNumber"), "receipt.blockNumber")
        block_hash = raw_rcpt.get("blockHash")
        if not isinstance(block_hash, str):
            raise AppError(
                code="RPC_INVALID_RESPONSE",
                message="eth_getTransactionReceipt 缺少合法 blockHash。",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )
        gas_used = _parse_hex_int(raw_rcpt.get("gasUsed"), "receipt.gasUsed")
        eff_gas_price = _parse_optional_hex_int(
            raw_rcpt.get("effectiveGasPrice"), "receipt.effectiveGasPrice"
        )
        cum_gas = _parse_optional_hex_int(
            raw_rcpt.get("cumulativeGasUsed"), "receipt.cumulativeGasUsed"
        )
        logs = raw_rcpt.get("logs")
        if not isinstance(logs, list):
            raise AppError(
                code="RPC_INVALID_RESPONSE",
                message="eth_getTransactionReceipt logs 字段结构异常。",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )
        contract_addr = raw_rcpt.get("contractAddress")
        return TransactionReceiptDetail(
            tx_hash=normalized_hash,
            status=rcpt_status,
            status_code=status_code,
            block_number=block_number,
            block_hash=block_hash,
            gas_used=gas_used,
            effective_gas_price_wei=str(eff_gas_price) if eff_gas_price is not None else None,
            cumulative_gas_used=cum_gas,
            contract_address=(
                to_checksum_address(contract_addr) if isinstance(contract_addr, str) else None
            ),
            logs_count=len(logs),
        )

    def lookup_transaction(
        self,
        tx_hash: str,
        chain_id: int | None = None,
    ) -> TransactionLookupResult:
        normalized_hash = require_valid_tx_hash(tx_hash)
        chain, rpc_url, _client = self._build_client(chain_id)
        tx = self.get_transaction(normalized_hash, chain.chain_id)
        receipt = self.get_transaction_receipt(normalized_hash, chain.chain_id)

        combined_status: Literal["confirmed", "reverted", "pending", "not_found"]
        if tx is None and receipt is None:
            combined_status = "not_found"
            found = False
        elif receipt is not None:
            combined_status = "confirmed" if receipt.status == "confirmed" else "reverted"
            found = True
        else:
            combined_status = "pending"
            found = True

        return TransactionLookupResult(
            chain_id=chain.chain_id,
            network_name=chain.name,
            tx_hash=normalized_hash,
            found=found,
            status=combined_status,
            explorer_url=f"{chain.explorer_url}/tx/{normalized_hash}",
            transaction=tx,
            receipt=receipt,
            source=describe_rpc_source(
                chain, rpc_url, "eth_getTransactionByHash+eth_getTransactionReceipt"
            ),
            queried_at=_now_iso(),
        )


# Module-level tool functions matching Phase 4 specification
def get_native_balance(address: str, chain_id: int | None = None) -> NativeBalanceResult:
    return BlockchainAdapter().get_native_balance(address, chain_id)


def get_erc20_balance(
    address: str,
    token_address: str,
    chain_id: int | None = None,
) -> Erc20BalanceResult:
    return BlockchainAdapter().get_erc20_balance(address, token_address, chain_id)


def get_block_number(chain_id: int | None = None) -> BlockNumberResult:
    return BlockchainAdapter().get_block_number(chain_id)


def get_transaction(tx_hash: str, chain_id: int | None = None) -> TransactionDetail | None:
    return BlockchainAdapter().get_transaction(tx_hash, chain_id)


def get_transaction_receipt(
    tx_hash: str,
    chain_id: int | None = None,
) -> TransactionReceiptDetail | None:
    return BlockchainAdapter().get_transaction_receipt(tx_hash, chain_id)
