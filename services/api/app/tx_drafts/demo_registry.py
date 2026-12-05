import re
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from eth_abi import encode as abi_encode
from eth_utils import keccak, to_checksum_address
from fastapi import status
from sqlalchemy.orm import Session

from app.blockchain.adapter import BlockchainAdapter, require_valid_address
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.models import AuditLog, ChatSession, Task, TxDraft, User

_BYTES32_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
_ZERO_BYTES32 = "0x" + "0" * 64

# Fixed canonical ABI for DemoRegistry (read-only + single non-custodial write method)
DEMO_REGISTRY_ABI: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "registerNote",
        "stateMutability": "nonpayable",
        "inputs": [{"name": "noteHash", "type": "bytes32"}],
        "outputs": [],
    },
    {
        "type": "function",
        "name": "getNote",
        "stateMutability": "view",
        "inputs": [{"name": "noteHash", "type": "bytes32"}],
        "outputs": [
            {"name": "creator", "type": "address"},
            {"name": "createdAt", "type": "uint256"},
            {"name": "exists", "type": "bool"},
        ],
    },
    {
        "type": "function",
        "name": "isRegistered",
        "stateMutability": "view",
        "inputs": [{"name": "noteHash", "type": "bytes32"}],
        "outputs": [{"name": "", "type": "bool"}],
    },
]

DEMO_REGISTRY_ALLOWED_FUNCTIONS = ("registerNote",)
_REGISTER_NOTE_SELECTOR: bytes = keccak(text="registerNote(bytes32)")[:4]


def resolve_note_hash(
    *,
    note_text: str | None = None,
    note_hash: str | None = None,
) -> tuple[str, str]:
    """Return (note_hash_hex, source_mode). Only the hash goes on-chain; raw text is never stored on-chain."""
    if note_hash and note_hash.strip():
        cleaned = note_hash.strip().lower()
        if not _BYTES32_RE.match(cleaned) or cleaned == _ZERO_BYTES32:
            raise AppError(
                code="INVALID_NOTE_HASH",
                message="无效的 bytes32 哈希（须为 0x 开头的 64 位非零十六进制字符串）。",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        return cleaned, "direct_hash"

    if note_text and note_text.strip():
        digest = keccak(text=note_text.strip()).hex()
        return f"0x{digest}", "keccak256_of_text"

    raise AppError(
        code="VALIDATION_ERROR",
        message="请提供需要哈希存证的文本内容（note_text）或有效的 bytes32 哈希（note_hash）。",
        status_code=status.HTTP_400_BAD_REQUEST,
    )


def encode_register_note_calldata(note_hash_hex: str) -> str:
    """Deterministically encode DemoRegistry.registerNote(bytes32) calldata from fixed ABI."""
    if not _BYTES32_RE.match(note_hash_hex) or note_hash_hex.lower() == _ZERO_BYTES32:
        raise AppError(
            code="INVALID_NOTE_HASH",
            message="noteHash 必须为非零 bytes32。",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    encoded_arg = abi_encode(["bytes32"], [bytes.fromhex(note_hash_hex[2:])])
    return "0x" + (_REGISTER_NOTE_SELECTOR + encoded_arg).hex()


def compute_draft_hash(
    *,
    chain_id: int,
    from_address: str,
    to_address: str,
    value_wei: str,
    calldata: str,
    expiration_time_iso: str,
) -> str:
    canonical = "|".join(
        [
            str(chain_id),
            from_address.lower(),
            to_address.lower(),
            str(value_wei),
            calldata.lower(),
            expiration_time_iso,
        ]
    )
    return "0x" + keccak(text=canonical).hex()


def serialize_draft(draft: TxDraft, network_name: str) -> dict[str, Any]:
    sim_res = draft.simulation_result if isinstance(draft.simulation_result, dict) else {}
    return {
        "draft_id": str(draft.id),
        "id": str(draft.id),
        "task_id": str(draft.task_id),
        "chain_id": draft.chain_id,
        "network_name": network_name,
        "from": to_checksum_address(draft.from_address),
        "to": to_checksum_address(draft.to_address),
        "value": str(draft.value_wei),
        "function_name": draft.function_name,
        "parameters": draft.decoded_args or {},
        "calldata": draft.data_hex,
        "gas_estimate": {
            "gas_limit": draft.gas_limit,
            "max_fee_per_gas_wei": (
                str(draft.max_fee_per_gas_wei) if draft.max_fee_per_gas_wei is not None else None
            ),
            "max_priority_fee_per_gas_wei": (
                str(draft.max_priority_fee_per_gas_wei)
                if draft.max_priority_fee_per_gas_wei is not None
                else None
            ),
        },
        "risk_summary": {
            "level": draft.risk_level,
            "warnings": draft.risk_warnings or [],
            "summary": draft.human_summary,
            "simulation_passed": draft.simulation_passed,
            "simulation_detail": sim_res,
        },
        "draft_hash": draft.draft_hash,
        "status": draft.status,
        "created_at": draft.created_at.isoformat(),
        "expiration_time": draft.expires_at.isoformat(),
    }


class DemoRegistryDraftService:
    """Controlled, non-custodial transaction draft builder strictly locked to DemoRegistry."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        adapter: BlockchainAdapter | None = None,
    ) -> None:
        self._settings = settings
        self._adapter = adapter

    @property
    def settings(self) -> Settings:
        return self._settings if self._settings is not None else get_settings()

    @property
    def adapter(self) -> BlockchainAdapter:
        return self._adapter if self._adapter is not None else BlockchainAdapter(settings=self.settings)

    def get_configured_contract(self) -> tuple[str, str]:
        raw = self.settings.demo_registry_address.strip()
        if not raw:
            raise AppError(
                code="DEMO_CONTRACT_NOT_CONFIGURED",
                message="尚未在环境变量中配置 DEMO_REGISTRY_ADDRESS，请先部署 DemoRegistry 合约并配置地址。",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return require_valid_address(raw, "demo_registry_address")

    def create_register_note_draft(
        self,
        *,
        db: Session,
        user: User,
        note_text: str | None = None,
        note_hash: str | None = None,
        target_contract: str | None = None,
        function_name: str = "registerNote",
        session_id: uuid.UUID | None = None,
    ) -> dict[str, Any]:
        # Strictly allow ONLY registerNote on the pre-configured DemoRegistry contract
        if function_name not in DEMO_REGISTRY_ALLOWED_FUNCTIONS:
            raise AppError(
                code="FUNCTION_NOT_ALLOWED",
                message=f"安全拦截：禁止调用未授权函数 '{function_name}'（如无限授权或任意写入）。",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        # Enforce strict session ownership if a session_id is attached (prevents cross-user IDOR)
        if session_id is not None:
            session_row = db.get(ChatSession, session_id)
            if session_row is None:
                raise AppError(
                    code="RESOURCE_NOT_FOUND",
                    message="关联的对话会话不存在。",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            if session_row.user_id != user.id:
                raise AppError(
                    code="FORBIDDEN_RESOURCE",
                    message="无权向其他用户的对话会话关联交易草案。",
                    status_code=status.HTTP_403_FORBIDDEN,
                )

        configured_lower, configured_checksum = self.get_configured_contract()
        if target_contract and target_contract.strip():
            req_lower, _ = require_valid_address(target_contract, "target_contract")
            if req_lower != configured_lower:
                raise AppError(
                    code="CONTRACT_NOT_ALLOWED",
                    message="安全拦截：仅允许向预先配置的 DemoRegistry 合约生成交易草案。",
                    status_code=status.HTTP_403_FORBIDDEN,
                    details={"allowed_contract": configured_checksum},
                )

        resolved_hash, hash_source = resolve_note_hash(note_text=note_text, note_hash=note_hash)
        calldata = encode_register_note_calldata(resolved_hash)

        chain = self.settings.active_chain
        from_checksum = to_checksum_address(user.wallet_address)

        # Simulate eth_call + estimateGas via read-only RPC (NEVER signs or broadcasts!)
        simulation_passed = False
        simulation_detail: dict[str, Any] = {}
        gas_limit: int | None = None
        max_fee_wei: int | None = None
        max_priority_wei: int | None = None
        warnings: list[str] = [
            "此操作仅将内容哈希（bytes32）写入链上，不会上链原始文本，且不涉及 ETH 转账（value=0）。",
            "请务必在您的浏览器钱包弹窗中核对目标网络、合约地址与方法参数后再决定是否签名。",
        ]
        risk_level = "low"

        try:
            _chain_cfg, _rpc_url, rpc = self.adapter._build_client(chain.chain_id)
            call_obj = {
                "from": from_checksum,
                "to": configured_checksum,
                "value": "0x0",
                "data": calldata,
            }
            rpc.call("eth_call", [call_obj, "latest"])
            simulation_passed = True
            simulation_detail = {"status": "simulated_ok"}

            raw_gas = rpc.call("eth_estimateGas", [call_obj])
            if isinstance(raw_gas, str) and raw_gas.startswith("0x"):
                estimated = int(raw_gas, 16)
                gas_limit = int(estimated * 1.2)

            try:
                raw_gas_price = rpc.call("eth_gasPrice")
                if isinstance(raw_gas_price, str) and raw_gas_price.startswith("0x"):
                    base_gp = int(raw_gas_price, 16)
                    max_fee_wei = int(base_gp * 1.5)
                    max_priority_wei = max(1_000_000, int(base_gp * 0.1))
            except AppError:
                pass
        except AppError as exc:
            simulation_passed = False
            risk_level = "high"
            simulation_detail = {
                "status": "simulation_failed",
                "error_code": exc.code,
                "error_message": exc.message,
            }
            warnings.append(f"交易预演未通过（{exc.code}）：{exc.message}。已禁止直接确认执行。")

        now = datetime.now(UTC)
        expires_at = now + timedelta(minutes=self.settings.tx_draft_ttl_minutes)
        expires_iso = expires_at.isoformat()

        draft_hash = compute_draft_hash(
            chain_id=chain.chain_id,
            from_address=user.wallet_address,
            to_address=configured_lower,
            value_wei="0",
            calldata=calldata,
            expiration_time_iso=expires_iso,
        )

        human_summary = (
            f"在 {chain.name}（Chain ID: {chain.chain_id}）调用 DemoRegistry.registerNote "
            f"登记不可篡改的内容哈希 {resolved_hash[:14]}...（value = 0 ETH，非托管，须钱包签名确认）。"
        )

        task = Task(
            id=uuid.uuid4(),
            user_id=user.id,
            session_id=session_id,
            user_intent=f"DemoRegistry.registerNote({resolved_hash})",
            intent="register_note_draft",
            status="awaiting_confirmation" if simulation_passed else "failed",
            execution_steps=[
                {
                    "node": "demo_registry_draft_builder",
                    "status": "succeeded" if simulation_passed else "failed",
                    "summary": "已按固定 ABI 编码交易草案并完成链上预演。",
                    "timestamp": now.isoformat(),
                }
            ],
            tool_calls=[],
            result_summary=human_summary,
            started_at=now,
        )
        db.add(task)
        db.flush()

        draft = TxDraft(
            id=uuid.uuid4(),
            task_id=task.id,
            user_id=user.id,
            chain_id=chain.chain_id,
            from_address=user.wallet_address.lower(),
            to_address=configured_lower,
            value_wei=Decimal("0"),
            data_hex=calldata,
            gas_limit=gas_limit,
            max_fee_per_gas_wei=Decimal(max_fee_wei) if max_fee_wei is not None else None,
            max_priority_fee_per_gas_wei=(
                Decimal(max_priority_wei) if max_priority_wei is not None else None
            ),
            function_name="registerNote",
            decoded_args={"noteHash": resolved_hash, "hashSource": hash_source},
            human_summary=human_summary,
            risk_level=risk_level,
            risk_warnings=warnings,
            simulation_passed=simulation_passed,
            simulation_result=simulation_detail,
            draft_hash=draft_hash,
            status="drafted",
            expires_at=expires_at,
        )
        db.add(draft)
        db.add(
            AuditLog(
                id=uuid.uuid4(),
                user_id=user.id,
                action="draft.created",
                resource_type="tx_draft",
                resource_id=str(draft.id),
                details={
                    "task_id": str(task.id),
                    "chain_id": chain.chain_id,
                    "to": configured_lower,
                    "function_name": "registerNote",
                    "simulation_passed": simulation_passed,
                },
            )
        )
        db.commit()
        db.refresh(draft)
        return serialize_draft(draft, chain.name)
