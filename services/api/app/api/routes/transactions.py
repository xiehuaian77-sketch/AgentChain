import hmac
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any

from eth_utils import to_checksum_address
from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.routes.blockchain import get_blockchain_adapter
from app.blockchain.adapter import BlockchainAdapter, require_valid_tx_hash
from app.core.auth import CurrentUser
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.responses import ok
from app.db.models import AuditLog, Task, Transaction, TxDraft
from app.db.session import get_db
from app.tx_drafts.demo_registry import (
    DEMO_REGISTRY_ALLOWED_FUNCTIONS,
    DemoRegistryDraftService,
    serialize_draft,
)

router = APIRouter(tags=["tx-drafts-and-transactions"])
DbSession = Annotated[Session, Depends(get_db)]


def get_draft_service(
    adapter: Annotated[BlockchainAdapter, Depends(get_blockchain_adapter)],
) -> DemoRegistryDraftService:
    return DemoRegistryDraftService(settings=get_settings(), adapter=adapter)


DraftServiceDep = Annotated[DemoRegistryDraftService, Depends(get_draft_service)]
AdapterDep = Annotated[BlockchainAdapter, Depends(get_blockchain_adapter)]


class CreateRegisterNoteDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note_text: str | None = Field(default=None, max_length=1000)
    note_hash: str | None = Field(default=None, min_length=66, max_length=66)
    target_contract: str | None = Field(default=None, min_length=42, max_length=42)
    function_name: str = Field(default="registerNote", min_length=1, max_length=64)
    session_id: str | None = Field(default=None, max_length=64)


class RejectDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default="用户拒绝签名", max_length=256)


class SubmitDraftTxRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tx_hash: str = Field(..., min_length=66, max_length=66)
    draft_hash: str = Field(..., min_length=66, max_length=66)


def _parse_uuid(raw: str, label: str) -> uuid.UUID:
    try:
        return uuid.UUID(raw)
    except ValueError as exc:
        raise AppError(
            code="VALIDATION_ERROR",
            message=f"无效的 {label} 格式。",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc


def _utc_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _serialize_transaction(tx: Transaction, explorer_base: str) -> dict[str, Any]:
    return {
        "id": str(tx.id),
        "draft_id": str(tx.draft_id),
        "task_id": str(tx.task_id),
        "chain_id": tx.chain_id,
        "tx_hash": tx.tx_hash,
        "from_address": to_checksum_address(tx.from_address),
        "to_address": to_checksum_address(tx.to_address),
        "value_wei": str(tx.value_wei),
        "status": tx.status,
        "block_number": tx.block_number,
        "block_hash": tx.block_hash,
        "gas_used": tx.gas_used,
        "effective_gas_price_wei": (
            str(tx.effective_gas_price_wei) if tx.effective_gas_price_wei is not None else None
        ),
        "revert_reason": tx.revert_reason,
        "explorer_url": f"{explorer_base.rstrip('/')}/tx/{tx.tx_hash}",
        "submitted_at": tx.submitted_at.isoformat(),
        "confirmed_at": tx.confirmed_at.isoformat() if tx.confirmed_at else None,
        "created_at": tx.created_at.isoformat(),
        "updated_at": tx.updated_at.isoformat(),
    }


@router.get("/contracts/demo-registry")
def get_demo_registry_info() -> dict[str, Any]:
    settings = get_settings()
    chain = settings.active_chain
    addr = settings.demo_registry_address.strip()
    configured = bool(addr)
    checksummed = to_checksum_address(addr) if configured and len(addr) == 42 else None
    return ok(
        {
            "name": "DemoRegistry",
            "chain_id": chain.chain_id,
            "network_name": chain.name,
            "contract_address": checksummed,
            "configured": configured,
            "allowed_functions": list(DEMO_REGISTRY_ALLOWED_FUNCTIONS),
            "explorer_url": (
                f"{chain.explorer_url}/address/{checksummed}" if checksummed else chain.explorer_url
            ),
            "non_custodial": True,
        }
    )


@router.post("/tx-drafts/register-note", status_code=status.HTTP_201_CREATED)
def create_register_note_draft(
    payload: CreateRegisterNoteDraftRequest,
    current_user: CurrentUser,
    db: DbSession,
    draft_service: DraftServiceDep,
) -> dict[str, Any]:
    sid = _parse_uuid(payload.session_id, "session_id") if payload.session_id else None
    data = draft_service.create_register_note_draft(
        db=db,
        user=current_user,
        note_text=payload.note_text,
        note_hash=payload.note_hash,
        target_contract=payload.target_contract,
        function_name=payload.function_name,
        session_id=sid,
    )
    return ok(data)


@router.get("/tx-drafts")
def list_tx_drafts(
    current_user: CurrentUser,
    db: DbSession,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    settings = get_settings()
    total = (
        db.scalar(select(func.count(TxDraft.id)).where(TxDraft.user_id == current_user.id)) or 0
    )
    rows = db.scalars(
        select(TxDraft)
        .where(TxDraft.user_id == current_user.id)
        .order_by(TxDraft.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [serialize_draft(r, settings.active_chain_name) for r in rows]
    return ok({"items": items, "total": total, "page": page, "page_size": page_size})


@router.get("/tx-drafts/{draft_id}")
def get_tx_draft(draft_id: str, current_user: CurrentUser, db: DbSession) -> dict[str, Any]:
    did = _parse_uuid(draft_id, "draft_id")
    draft = db.get(TxDraft, did)
    if draft is None:
        raise AppError(
            code="RESOURCE_NOT_FOUND",
            message="交易草案不存在。",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if draft.user_id != current_user.id:
        raise AppError(
            code="FORBIDDEN_RESOURCE",
            message="无权访问其他用户的交易草案。",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return ok(serialize_draft(draft, get_settings().active_chain_name))


@router.post("/tx-drafts/{draft_id}/reject")
def reject_tx_draft(
    draft_id: str,
    payload: RejectDraftRequest,
    current_user: CurrentUser,
    db: DbSession,
) -> dict[str, Any]:
    did = _parse_uuid(draft_id, "draft_id")
    draft = db.get(TxDraft, did)
    if draft is None:
        raise AppError(
            code="RESOURCE_NOT_FOUND",
            message="交易草案不存在。",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if draft.user_id != current_user.id:
        raise AppError(
            code="FORBIDDEN_RESOURCE",
            message="无权操作其他用户的交易草案。",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    if draft.status != "drafted":
        raise AppError(
            code="DRAFT_STATE_CONFLICT",
            message=f"当前交易草案状态为 {draft.status}，无法重复拒绝。",
            status_code=status.HTTP_409_CONFLICT,
        )

    now = datetime.now(UTC)
    draft.status = "rejected"
    task = db.get(Task, draft.task_id)
    if task is not None:
        task.status = "rejected"
        task.error_message = payload.reason or "用户拒绝签名"
        task.completed_at = now
        steps = list(task.execution_steps or [])
        steps.append(
            {
                "node": "user_confirmation_gate",
                "status": "rejected",
                "summary": payload.reason or "用户在确认界面或钱包弹窗中拒绝签名。",
                "timestamp": now.isoformat(),
            }
        )
        task.execution_steps = steps

    db.add(
        AuditLog(
            id=uuid.uuid4(),
            user_id=current_user.id,
            action="draft.rejected",
            resource_type="tx_draft",
            resource_id=str(draft.id),
            details={"task_id": str(draft.task_id), "reason": payload.reason},
        )
    )
    db.commit()
    db.refresh(draft)
    return ok(serialize_draft(draft, get_settings().active_chain_name))


@router.post("/tx-drafts/{draft_id}/submit", status_code=status.HTTP_201_CREATED)
def submit_signed_draft_tx(
    draft_id: str,
    payload: SubmitDraftTxRequest,
    current_user: CurrentUser,
    db: DbSession,
) -> dict[str, Any]:
    did = _parse_uuid(draft_id, "draft_id")
    draft = db.get(TxDraft, did)
    if draft is None:
        raise AppError(
            code="RESOURCE_NOT_FOUND",
            message="交易草案不存在。",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if draft.user_id != current_user.id:
        raise AppError(
            code="FORBIDDEN_RESOURCE",
            message="无权提交其他用户的交易草案。",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    if draft.status != "drafted":
        raise AppError(
            code="DRAFT_STATE_CONFLICT",
            message=f"交易草案当前状态为 {draft.status}，禁止重复提交。",
            status_code=status.HTTP_409_CONFLICT,
        )

    now = datetime.now(UTC)
    if _utc_aware(draft.expires_at) <= now:
        draft.status = "expired"
        task = db.get(Task, draft.task_id)
        if task is not None:
            task.status = "cancelled"
            task.completed_at = now
        db.commit()
        raise AppError(
            code="DRAFT_EXPIRED",
            message="交易草案已超过有效期，请重新生成后再确认签名。",
            status_code=status.HTTP_409_CONFLICT,
        )

    if draft.simulation_passed is False:
        raise AppError(
            code="SIMULATION_FAILED",
            message="交易草案预演未通过，已禁止提交执行。",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    if not hmac.compare_digest(draft.draft_hash.lower(), payload.draft_hash.strip().lower()):
        raise AppError(
            code="DRAFT_HASH_MISMATCH",
            message="草案完整性指纹（draft_hash）不匹配，已拦截提交。",
            status_code=status.HTTP_409_CONFLICT,
        )

    tx_hash = require_valid_tx_hash(payload.tx_hash)
    existing_tx = db.scalar(select(Transaction).where(Transaction.tx_hash == tx_hash))
    if existing_tx is not None:
        raise AppError(
            code="TX_HASH_ALREADY_RECORDED",
            message="该交易哈希已被记录，禁止重复绑定至新草案。",
            status_code=status.HTTP_409_CONFLICT,
        )

    # IMPORTANT: Newly submitted transactions are ALWAYS "pending", NEVER prematurely "confirmed"
    tx = Transaction(
        id=uuid.uuid4(),
        draft_id=draft.id,
        task_id=draft.task_id,
        user_id=current_user.id,
        chain_id=draft.chain_id,
        tx_hash=tx_hash,
        from_address=draft.from_address,
        to_address=draft.to_address,
        value_wei=draft.value_wei,
        status="pending",
        submitted_at=now,
    )
    draft.status = "submitted"
    task = db.get(Task, draft.task_id)
    if task is not None:
        task.status = "executing"
        steps = list(task.execution_steps or [])
        steps.append(
            {
                "node": "wallet_broadcast_recorded",
                "status": "pending",
                "summary": f"用户钱包已广播交易 {tx_hash}，等待链上回执确认。",
                "timestamp": now.isoformat(),
            }
        )
        task.execution_steps = steps

    db.add(tx)
    db.add(
        AuditLog(
            id=uuid.uuid4(),
            user_id=current_user.id,
            action="draft.submitted",
            resource_type="transaction",
            resource_id=str(tx.id),
            details={"draft_id": str(draft.id), "tx_hash": tx_hash, "chain_id": draft.chain_id},
        )
    )
    db.commit()
    db.refresh(tx)
    return ok(_serialize_transaction(tx, get_settings().block_explorer_url))


@router.post("/transactions/{tx_id}/sync")
def sync_transaction_receipt(
    tx_id: str,
    current_user: CurrentUser,
    db: DbSession,
    adapter: AdapterDep,
) -> dict[str, Any]:
    tid = _parse_uuid(tx_id, "tx_id")
    tx = db.get(Transaction, tid)
    if tx is None:
        raise AppError(
            code="RESOURCE_NOT_FOUND",
            message="交易记录不存在。",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if tx.user_id != current_user.id:
        raise AppError(
            code="FORBIDDEN_RESOURCE",
            message="无权同步其他用户的交易记录。",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    if tx.status == "reverted" and tx.revert_reason and "安全校验失败" in tx.revert_reason:
        return ok(_serialize_transaction(tx, get_settings().block_explorer_url))

    lookup = adapter.lookup_transaction(tx.tx_hash, tx.chain_id)
    now = datetime.now(UTC)
    draft = db.get(TxDraft, tx.draft_id)

    if lookup.transaction is not None:
        tx.nonce = lookup.transaction.nonce

        # CRITICAL SECURITY CHECK: Verify on-chain tx parameters match the approved TxDraft
        if draft is not None:
            mismatches: list[str] = []
            onchain_from = (lookup.transaction.from_address or "").lower()
            onchain_to = (lookup.transaction.to_address or "").lower()
            onchain_value = str(lookup.transaction.value_wei)
            expected_value = str(int(draft.value_wei))
            onchain_input = (lookup.transaction.input_hex or "0x").lower()

            if onchain_from != draft.from_address.lower():
                mismatches.append("from")
            if onchain_to != draft.to_address.lower():
                mismatches.append("to")
            if onchain_value != expected_value:
                mismatches.append("value")
            if onchain_input != draft.data_hex.lower():
                mismatches.append("calldata")

            if mismatches:
                reason = (
                    f"安全校验失败：链上交易参数（{', '.join(mismatches)}）与原交易草案不一致，已拒绝确认。"
                )
                tx.status = "reverted"
                tx.revert_reason = reason
                if lookup.receipt is not None:
                    tx.block_number = lookup.receipt.block_number
                    tx.block_hash = lookup.receipt.block_hash
                    tx.gas_used = lookup.receipt.gas_used
                    tx.receipt_json = lookup.receipt.model_dump()
                tx.confirmed_at = now

                task = db.get(Task, tx.task_id)
                if task is not None:
                    task.status = "failed"
                    task.error_message = reason
                    task.completed_at = now
                    steps = list(task.execution_steps or [])
                    steps.append(
                        {
                            "node": "tx_integrity_mismatch",
                            "status": "failed",
                            "summary": reason,
                            "timestamp": now.isoformat(),
                        }
                    )
                    task.execution_steps = steps

                db.add(
                    AuditLog(
                        id=uuid.uuid4(),
                        user_id=current_user.id,
                        action="tx.integrity_mismatch",
                        resource_type="transaction",
                        resource_id=str(tx.id),
                        details={
                            "draft_id": str(draft.id),
                            "tx_hash": tx.tx_hash,
                            "mismatches": mismatches,
                        },
                    )
                )
                db.commit()
                db.refresh(tx)
                return ok(_serialize_transaction(tx, get_settings().block_explorer_url))

    if lookup.receipt is None or lookup.transaction is None:
        # Still pending on chain (or RPC did not yet return full tx body) — NEVER confirm blindly
        if tx.status not in ("confirmed", "reverted"):
            tx.status = "pending"
    elif lookup.receipt.status == "confirmed":
        tx.status = "confirmed"
        tx.block_number = lookup.receipt.block_number
        tx.block_hash = lookup.receipt.block_hash
        tx.gas_used = lookup.receipt.gas_used
        if lookup.receipt.effective_gas_price_wei is not None:
            tx.effective_gas_price_wei = Decimal(lookup.receipt.effective_gas_price_wei)
        tx.receipt_json = lookup.receipt.model_dump()
        tx.confirmed_at = now

        task = db.get(Task, tx.task_id)
        if task is not None:
            task.status = "succeeded"
            task.completed_at = now
            steps = list(task.execution_steps or [])
            steps.append(
                {
                    "node": "receipt_confirmed",
                    "status": "succeeded",
                    "summary": (
                        f"链上回执确认成功（区块 #{lookup.receipt.block_number}，"
                        f"gas_used={lookup.receipt.gas_used}）。"
                    ),
                    "timestamp": now.isoformat(),
                }
            )
            task.execution_steps = steps
    elif lookup.receipt.status == "reverted":
        tx.status = "reverted"
        tx.block_number = lookup.receipt.block_number
        tx.block_hash = lookup.receipt.block_hash
        tx.gas_used = lookup.receipt.gas_used
        tx.receipt_json = lookup.receipt.model_dump()
        tx.revert_reason = "链上执行回滚（receipt status = 0）"
        tx.confirmed_at = now

        task = db.get(Task, tx.task_id)
        if task is not None:
            task.status = "failed"
            task.error_message = tx.revert_reason
            task.completed_at = now
            steps = list(task.execution_steps or [])
            steps.append(
                {
                    "node": "receipt_reverted",
                    "status": "failed",
                    "summary": f"链上执行失败回滚（区块 #{lookup.receipt.block_number}）。",
                    "timestamp": now.isoformat(),
                }
            )
            task.execution_steps = steps

    db.commit()
    db.refresh(tx)
    return ok(_serialize_transaction(tx, get_settings().block_explorer_url))
