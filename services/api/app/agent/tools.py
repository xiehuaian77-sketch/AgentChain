import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.blockchain.adapter import BlockchainAdapter, validate_wallet_address
from app.core.errors import AppError

PermissionLevel = Literal["read_only"]


class NativeBalanceToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address: str = Field(..., description="EVM wallet address (0x + 40 hex chars)")
    chain_id: int | None = Field(default=None, description="Optional chain ID (default 84532)")


class Erc20BalanceToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address: str = Field(..., description="EVM wallet address")
    token_address: str = Field(..., description="ERC-20 token contract address")
    chain_id: int | None = Field(default=None, description="Optional chain ID (default 84532)")


class BlockNumberToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chain_id: int | None = Field(default=None, description="Optional chain ID (default 84532)")


class TransactionToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tx_hash: str = Field(..., description="EVM transaction hash (0x + 64 hex chars)")
    chain_id: int | None = Field(default=None, description="Optional chain ID (default 84532)")


class ValidateAddressToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address: str = Field(..., description="EVM wallet address to validate")


@dataclass(frozen=True)
class AgentToolSpec:
    name: str
    display_name: str
    description: str
    category: str
    permission_level: PermissionLevel
    timeout_seconds: float
    args_model: type[BaseModel]
    handler: Callable[[BlockchainAdapter, BaseModel], dict[str, Any]]

    def to_metadata(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "display_name": self.display_name,
            "description": self.description,
            "category": self.category,
            "permission_level": self.permission_level,
            "risk_level": self.permission_level,
            "timeout_seconds": self.timeout_seconds,
            "input_schema": self.args_model.model_json_schema(),
            "is_enabled": True,
            "is_builtin": True,
            "version": "1.0.0",
        }


def _run_native_balance(adapter: BlockchainAdapter, args: BaseModel) -> dict[str, Any]:
    parsed = NativeBalanceToolArgs.model_validate(args)
    return adapter.get_native_balance(parsed.address, parsed.chain_id).model_dump()


def _run_erc20_balance(adapter: BlockchainAdapter, args: BaseModel) -> dict[str, Any]:
    parsed = Erc20BalanceToolArgs.model_validate(args)
    return adapter.get_erc20_balance(
        parsed.address, parsed.token_address, parsed.chain_id
    ).model_dump()


def _run_block_number(adapter: BlockchainAdapter, args: BaseModel) -> dict[str, Any]:
    parsed = BlockNumberToolArgs.model_validate(args)
    return adapter.get_block_number(parsed.chain_id).model_dump()


def _run_transaction(adapter: BlockchainAdapter, args: BaseModel) -> dict[str, Any]:
    parsed = TransactionToolArgs.model_validate(args)
    tx = adapter.get_transaction(parsed.tx_hash, parsed.chain_id)
    return {
        "found": tx is not None,
        "transaction": tx.model_dump() if tx is not None else None,
    }


def _run_transaction_receipt(adapter: BlockchainAdapter, args: BaseModel) -> dict[str, Any]:
    parsed = TransactionToolArgs.model_validate(args)
    rcpt = adapter.get_transaction_receipt(parsed.tx_hash, parsed.chain_id)
    return {
        "found": rcpt is not None,
        "receipt": rcpt.model_dump() if rcpt is not None else None,
    }


def _run_validate_address(_adapter: BlockchainAdapter, args: BaseModel) -> dict[str, Any]:
    parsed = ValidateAddressToolArgs.model_validate(args)
    return validate_wallet_address(parsed.address).model_dump()


AGENT_TOOL_SPECS: dict[str, AgentToolSpec] = {
    "get_native_balance": AgentToolSpec(
        name="get_native_balance",
        display_name="查询原生 ETH 余额",
        description="查询指定 EVM 钱包地址在 Base Sepolia 测试网上的原生 ETH 余额与区块高度。",
        category="chain_read",
        permission_level="read_only",
        timeout_seconds=15.0,
        args_model=NativeBalanceToolArgs,
        handler=_run_native_balance,
    ),
    "get_erc20_balance": AgentToolSpec(
        name="get_erc20_balance",
        display_name="查询 ERC-20 代币余额",
        description="查询指定 EVM 地址持有某个 ERC-20 代币合约的实时余额、精度与代币符号。",
        category="chain_read",
        permission_level="read_only",
        timeout_seconds=25.0,
        args_model=Erc20BalanceToolArgs,
        handler=_run_erc20_balance,
    ),
    "get_block_number": AgentToolSpec(
        name="get_block_number",
        display_name="查询当前区块高度",
        description="查询 Base Sepolia 测试网当前的最新区块高度。",
        category="chain_read",
        permission_level="read_only",
        timeout_seconds=12.0,
        args_model=BlockNumberToolArgs,
        handler=_run_block_number,
    ),
    "get_transaction": AgentToolSpec(
        name="get_transaction",
        display_name="查询链上交易详情",
        description="按交易哈希查询 Base Sepolia 上的交易基础信息（发送方、接收方、金额、Nonce、Gas）。",
        category="chain_read",
        permission_level="read_only",
        timeout_seconds=15.0,
        args_model=TransactionToolArgs,
        handler=_run_transaction,
    ),
    "get_transaction_receipt": AgentToolSpec(
        name="get_transaction_receipt",
        display_name="查询交易回执与状态",
        description="按交易哈希查询链上回执（确认/回滚状态、确认区块高度、Gas 消耗、事件数量）。",
        category="chain_read",
        permission_level="read_only",
        timeout_seconds=15.0,
        args_model=TransactionToolArgs,
        handler=_run_transaction_receipt,
    ),
    "validate_wallet_address": AgentToolSpec(
        name="validate_wallet_address",
        display_name="校验 EVM 钱包地址",
        description="校验 EVM 钱包地址格式与 EIP-55 校验和。",
        category="utility",
        permission_level="read_only",
        timeout_seconds=3.0,
        args_model=ValidateAddressToolArgs,
        handler=_run_validate_address,
    ),
}


class ToolExecutionRecord(BaseModel):
    tool_name: str
    permission_level: str
    input_args: dict[str, Any]
    status: Literal["succeeded", "failed", "blocked"]
    latency_ms: int
    output_data: dict[str, Any] | None = None
    error_code: str | None = None
    error_message: str | None = None


class ToolRegistryManager:
    """Strictly whitelisted Agent Tool executor backed by Phase 4 BlockchainAdapter."""

    def __init__(self, adapter: BlockchainAdapter | None = None) -> None:
        self._adapter = adapter if adapter is not None else BlockchainAdapter()

    @staticmethod
    def list_definitions() -> list[dict[str, Any]]:
        return [spec.to_metadata() for spec in AGENT_TOOL_SPECS.values()]

    @staticmethod
    def is_whitelisted(tool_name: str) -> bool:
        return tool_name in AGENT_TOOL_SPECS

    def execute(self, tool_name: str, raw_args: dict[str, Any]) -> ToolExecutionRecord:
        started = time.perf_counter()
        spec = AGENT_TOOL_SPECS.get(tool_name)
        if spec is None:
            return ToolExecutionRecord(
                tool_name=tool_name,
                permission_level="unauthorized",
                input_args=raw_args if isinstance(raw_args, dict) else {},
                status="blocked",
                latency_ms=int((time.perf_counter() - started) * 1000),
                error_code="UNAUTHORIZED_TOOL_CALL",
                error_message=(
                    f"安全拦截：工具 '{tool_name}' 未在官方白名单中注册，禁止调用。"
                ),
            )

        # Reject any attempt by LLM/user to inject rpc_url or forbidden extra keys
        if not isinstance(raw_args, dict):
            return ToolExecutionRecord(
                tool_name=spec.name,
                permission_level=spec.permission_level,
                input_args={},
                status="blocked",
                latency_ms=int((time.perf_counter() - started) * 1000),
                error_code="INVALID_TOOL_ARGS",
                error_message="工具参数必须为 JSON 对象。",
            )

        if "rpc_url" in raw_args:
            return ToolExecutionRecord(
                tool_name=spec.name,
                permission_level=spec.permission_level,
                input_args={k: v for k, v in raw_args.items() if k != "rpc_url"},
                status="blocked",
                latency_ms=int((time.perf_counter() - started) * 1000),
                error_code="FORBIDDEN_RPC_OVERRIDE",
                error_message="安全拦截：禁止模型或用户自行传入 RPC 地址。",
            )

        try:
            validated = spec.args_model.model_validate(raw_args)
        except ValidationError as exc:
            return ToolExecutionRecord(
                tool_name=spec.name,
                permission_level=spec.permission_level,
                input_args=raw_args,
                status="failed",
                latency_ms=int((time.perf_counter() - started) * 1000),
                error_code="INVALID_TOOL_ARGS",
                error_message=f"工具参数校验失败：{exc.errors()[0].get('msg', 'invalid args')}",
            )

        executor = ThreadPoolExecutor(max_workers=1)
        future = executor.submit(spec.handler, self._adapter, validated)
        try:
            output = future.result(timeout=spec.timeout_seconds)
            return ToolExecutionRecord(
                tool_name=spec.name,
                permission_level=spec.permission_level,
                input_args=validated.model_dump(exclude_none=True),
                status="succeeded",
                latency_ms=int((time.perf_counter() - started) * 1000),
                output_data=output,
            )
        except FuturesTimeoutError:
            future.cancel()
            return ToolExecutionRecord(
                tool_name=spec.name,
                permission_level=spec.permission_level,
                input_args=validated.model_dump(exclude_none=True),
                status="failed",
                latency_ms=int((time.perf_counter() - started) * 1000),
                error_code="TOOL_TIMEOUT",
                error_message=f"工具 {spec.name} 执行超过 {spec.timeout_seconds}s 超时限制。",
            )
        except AppError as exc:
            return ToolExecutionRecord(
                tool_name=spec.name,
                permission_level=spec.permission_level,
                input_args=validated.model_dump(exclude_none=True),
                status="failed",
                latency_ms=int((time.perf_counter() - started) * 1000),
                error_code=exc.code,
                error_message=exc.message,
            )
        except Exception as exc:
            return ToolExecutionRecord(
                tool_name=spec.name,
                permission_level=spec.permission_level,
                input_args=validated.model_dump(exclude_none=True),
                status="failed",
                latency_ms=int((time.perf_counter() - started) * 1000),
                error_code="TOOL_EXECUTION_ERROR",
                error_message=f"工具 {spec.name} 执行发生异常：{type(exc).__name__}",
            )
        finally:
            executor.shutdown(wait=False, cancel_futures=True)
