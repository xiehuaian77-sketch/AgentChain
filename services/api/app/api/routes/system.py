import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent.tools import ToolRegistryManager
from app.core.auth import CurrentUser
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.responses import ok
from app.db.models import ChatSession, Task, ToolRegistry, Transaction, TxDraft, UserSettings
from app.db.session import get_db

router = APIRouter(tags=["base"])
DbSession = Annotated[Session, Depends(get_db)]


class CreateSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(default="新对话", min_length=1, max_length=120)


def _parse_uuid(raw_id: str, label: str) -> uuid.UUID:
    try:
        return uuid.UUID(raw_id)
    except ValueError as exc:
        raise AppError(
            code="VALIDATION_ERROR",
            message=f"无效的 {label} 格式。",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc


@router.get("/chain/network")
def chain_network() -> dict[str, Any]:
    settings = get_settings()
    chain = settings.active_chain
    return ok(
        {
            "chain_id": chain.chain_id,
            "name": chain.name,
            "short_name": chain.short_name,
            "native_symbol": chain.native_symbol,
            "explorer_url": chain.explorer_url,
            "is_testnet": chain.is_testnet,
            "rpc_configured": settings.rpc_configured,
            "mode": "single_testnet_locked",
        }
    )


@router.get("/workspace/summary")
def workspace_summary(current_user: CurrentUser, db: DbSession) -> dict[str, Any]:
    settings = get_settings()
    total_tasks = (
        db.scalar(select(func.count(Task.id)).where(Task.user_id == current_user.id)) or 0
    )
    pending_drafts = (
        db.scalar(
            select(func.count(TxDraft.id)).where(
                TxDraft.user_id == current_user.id,
                TxDraft.status == "drafted",
            )
        )
        or 0
    )
    confirmed_txs = (
        db.scalar(
            select(func.count(Transaction.id)).where(
                Transaction.user_id == current_user.id,
                Transaction.status == "confirmed",
            )
        )
        or 0
    )
    total_sessions = (
        db.scalar(
            select(func.count(ChatSession.id)).where(
                ChatSession.user_id == current_user.id,
                ChatSession.status == "active",
            )
        )
        or 0
    )
    enabled_tools = (
        db.scalar(select(func.count(ToolRegistry.id)).where(ToolRegistry.is_enabled.is_(True)))
        or 0
    )
    return ok(
        {
            "user": {
                "user_id": str(current_user.id),
                "wallet_address": current_user.wallet_address,
            },
            "network": {
                "chain_id": settings.active_chain_id,
                "name": settings.active_chain_name,
                "explorer_url": settings.block_explorer_url,
            },
            "metrics": {
                "total_sessions": total_sessions,
                "total_tasks": total_tasks,
                "pending_drafts": pending_drafts,
                "confirmed_transactions": confirmed_txs,
                "enabled_tools": enabled_tools,
            },
            "llm_configured": settings.llm_configured,
        }
    )


@router.get("/tools")
def list_tools(current_user: CurrentUser, db: DbSession) -> dict[str, Any]:
    _ = (current_user, db)
    items = ToolRegistryManager.list_definitions()
    return ok({"items": items, "total": len(items)})


@router.post("/chat/sessions", status_code=status.HTTP_201_CREATED)
def create_chat_session(
    payload: CreateSessionRequest,
    current_user: CurrentUser,
    db: DbSession,
) -> dict[str, Any]:
    session = ChatSession(
        id=uuid.uuid4(),
        user_id=current_user.id,
        title=payload.title.strip(),
        status="active",
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return ok(
        {
            "id": str(session.id),
            "title": session.title,
            "status": session.status,
            "created_at": session.created_at.isoformat(),
            "updated_at": session.updated_at.isoformat(),
        }
    )


@router.get("/chat/sessions")
def list_chat_sessions(
    current_user: CurrentUser,
    db: DbSession,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    base_filter = (
        ChatSession.user_id == current_user.id,
        ChatSession.status == "active",
    )
    total = db.scalar(select(func.count(ChatSession.id)).where(*base_filter)) or 0
    rows = db.scalars(
        select(ChatSession)
        .where(*base_filter)
        .order_by(ChatSession.updated_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [
        {
            "id": str(r.id),
            "title": r.title,
            "status": r.status,
            "created_at": r.created_at.isoformat(),
            "updated_at": r.updated_at.isoformat(),
        }
        for r in rows
    ]
    return ok({"items": items, "total": total, "page": page, "page_size": page_size})


@router.get("/chat/sessions/{session_id}")
def get_chat_session(
    session_id: str,
    current_user: CurrentUser,
    db: DbSession,
) -> dict[str, Any]:
    sid = _parse_uuid(session_id, "session_id")
    row = db.get(ChatSession, sid)
    if row is None:
        raise AppError(
            code="RESOURCE_NOT_FOUND",
            message="对话会话不存在。",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if row.user_id != current_user.id:
        raise AppError(
            code="FORBIDDEN_RESOURCE",
            message="无权访问其他用户的对话会话。",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return ok(
        {
            "id": str(row.id),
            "title": row.title,
            "status": row.status,
            "created_at": row.created_at.isoformat(),
            "updated_at": row.updated_at.isoformat(),
        }
    )


@router.delete("/chat/sessions/{session_id}")
def archive_chat_session(
    session_id: str,
    current_user: CurrentUser,
    db: DbSession,
) -> dict[str, Any]:
    sid = _parse_uuid(session_id, "session_id")
    row = db.get(ChatSession, sid)
    if row is None:
        raise AppError(
            code="RESOURCE_NOT_FOUND",
            message="对话会话不存在。",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if row.user_id != current_user.id:
        raise AppError(
            code="FORBIDDEN_RESOURCE",
            message="无权操作其他用户的对话会话。",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    row.status = "archived"
    db.commit()
    return ok({"id": str(row.id), "status": row.status})


@router.get("/tasks")
def list_tasks(
    current_user: CurrentUser,
    db: DbSession,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    task_status: str | None = Query(default=None, alias="status"),
) -> dict[str, Any]:
    stmt = select(Task).where(Task.user_id == current_user.id)
    count_stmt = select(func.count(Task.id)).where(Task.user_id == current_user.id)
    if task_status:
        stmt = stmt.where(Task.status == task_status)
        count_stmt = count_stmt.where(Task.status == task_status)

    total = db.scalar(count_stmt) or 0
    rows = db.scalars(
        stmt.order_by(Task.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()

    items = [
        {
            "id": str(r.id),
            "task_id": str(r.id),
            "user_id": str(r.user_id),
            "conversation_id": str(r.session_id) if r.session_id else None,
            "user_intent": r.user_intent,
            "intent": r.intent,
            "status": r.status,
            "execution_steps": r.execution_steps or [],
            "tool_calls": r.tool_calls or [],
            "result_summary": r.result_summary,
            "error_message": r.error_message,
            "created_at": r.created_at.isoformat(),
            "updated_at": r.updated_at.isoformat(),
        }
        for r in rows
    ]
    return ok({"items": items, "total": total, "page": page, "page_size": page_size})


@router.get("/tasks/{task_id}")
def get_task(task_id: str, current_user: CurrentUser, db: DbSession) -> dict[str, Any]:
    tid = _parse_uuid(task_id, "task_id")
    row = db.get(Task, tid)
    if row is None:
        raise AppError(
            code="RESOURCE_NOT_FOUND",
            message="任务记录不存在。",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if row.user_id != current_user.id:
        raise AppError(
            code="FORBIDDEN_RESOURCE",
            message="无权访问其他用户的任务记录。",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return ok(
        {
            "id": str(row.id),
            "task_id": str(row.id),
            "user_id": str(row.user_id),
            "session_id": str(row.session_id) if row.session_id else None,
            "conversation_id": str(row.session_id) if row.session_id else None,
            "user_intent": row.user_intent,
            "intent": row.intent,
            "plan_json": row.plan_json,
            "execution_steps": row.execution_steps or [],
            "tool_calls": row.tool_calls or [],
            "result_summary": row.result_summary,
            "status": row.status,
            "error_message": row.error_message,
            "created_at": row.created_at.isoformat(),
            "updated_at": row.updated_at.isoformat(),
        }
    )


@router.get("/transactions")
def list_transactions(
    current_user: CurrentUser,
    db: DbSession,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    tx_status: str | None = Query(default=None, alias="status"),
) -> dict[str, Any]:
    stmt = select(Transaction).where(Transaction.user_id == current_user.id)
    count_stmt = select(func.count(Transaction.id)).where(Transaction.user_id == current_user.id)
    if tx_status:
        stmt = stmt.where(Transaction.status == tx_status)
        count_stmt = count_stmt.where(Transaction.status == tx_status)

    total = db.scalar(count_stmt) or 0
    rows = db.scalars(
        stmt.order_by(Transaction.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()

    explorer_base = get_settings().block_explorer_url.rstrip("/")
    items = [
        {
            "id": str(r.id),
            "draft_id": str(r.draft_id),
            "task_id": str(r.task_id),
            "chain_id": r.chain_id,
            "tx_hash": r.tx_hash,
            "from_address": r.from_address,
            "to_address": r.to_address,
            "value_wei": str(r.value_wei),
            "status": r.status,
            "block_number": r.block_number,
            "gas_used": r.gas_used,
            "revert_reason": r.revert_reason,
            "explorer_url": f"{explorer_base}/tx/{r.tx_hash}",
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]
    return ok({"items": items, "total": total, "page": page, "page_size": page_size})


@router.get("/transactions/{tx_id}")
def get_transaction(tx_id: str, current_user: CurrentUser, db: DbSession) -> dict[str, Any]:
    tid = _parse_uuid(tx_id, "tx_id")
    row = db.get(Transaction, tid)
    if row is None:
        raise AppError(
            code="RESOURCE_NOT_FOUND",
            message="交易记录不存在。",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if row.user_id != current_user.id:
        raise AppError(
            code="FORBIDDEN_RESOURCE",
            message="无权访问其他用户的交易记录。",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    explorer_base = get_settings().block_explorer_url.rstrip("/")
    return ok(
        {
            "id": str(row.id),
            "draft_id": str(row.draft_id),
            "task_id": str(row.task_id),
            "chain_id": row.chain_id,
            "tx_hash": row.tx_hash,
            "from_address": row.from_address,
            "to_address": row.to_address,
            "value_wei": str(row.value_wei),
            "status": row.status,
            "block_number": row.block_number,
            "gas_used": row.gas_used,
            "revert_reason": row.revert_reason,
            "explorer_url": f"{explorer_base}/tx/{row.tx_hash}",
            "created_at": row.created_at.isoformat(),
        }
    )


@router.get("/settings")
def get_system_settings_summary(current_user: CurrentUser, db: DbSession) -> dict[str, Any]:
    settings = get_settings()
    user_pref = db.scalar(select(UserSettings).where(UserSettings.user_id == current_user.id))
    return ok(
        {
            "active_chain_id": settings.active_chain_id,
            "active_chain_name": settings.active_chain_name,
            "rpc_configured": settings.rpc_configured,
            "llm_default_model": settings.llm_default_model,
            "llm_allowed_models": settings.allowed_model_list,
            "llm_configured": settings.llm_configured,
            "system_hard_max_tx_eth": settings.system_hard_max_tx_eth,
            "user_preferences": {
                "preferred_model": (
                    user_pref.preferred_model if user_pref else settings.llm_default_model
                ),
                "max_tx_value_eth": str(user_pref.max_tx_value_eth) if user_pref else "0.1",
                "require_simulation": user_pref.require_simulation if user_pref else True,
                "auto_refresh_tx": user_pref.auto_refresh_tx if user_pref else True,
                "language": user_pref.language if user_pref else "zh-CN",
            },
        }
    )
