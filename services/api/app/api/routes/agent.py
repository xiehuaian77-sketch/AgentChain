import json
import threading
import uuid
from collections.abc import Generator
from datetime import UTC, datetime
from queue import Queue
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.cancellation import cancellation_registry
from app.agent.graph import AgentExecutionHooks, AgentGraphState, build_agent_graph
from app.agent.llm import OpenAICompatibleLLMClient
from app.agent.tools import ToolRegistryManager
from app.api.routes.blockchain import get_blockchain_adapter
from app.blockchain.adapter import BlockchainAdapter
from app.core.auth import CurrentUser
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.responses import ok
from app.db.models import AuditLog, ChatMessage, ChatSession, Task
from app.db.session import get_db

router = APIRouter(tags=["agent"])
DbSession = Annotated[Session, Depends(get_db)]


def get_llm_client() -> OpenAICompatibleLLMClient:
    return OpenAICompatibleLLMClient()


def get_tool_manager(
    adapter: Annotated[BlockchainAdapter, Depends(get_blockchain_adapter)],
) -> ToolRegistryManager:
    return ToolRegistryManager(adapter=adapter)


LLMClientDep = Annotated[OpenAICompatibleLLMClient, Depends(get_llm_client)]
ToolManagerDep = Annotated[ToolRegistryManager, Depends(get_tool_manager)]


class SendMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(..., min_length=1, max_length=2500)


def _parse_uuid(raw: str, name: str) -> uuid.UUID:
    try:
        return uuid.UUID(raw)
    except ValueError as exc:
        raise AppError(
            code="VALIDATION_ERROR",
            message=f"无效的 {name} 格式。",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc


def _require_owned_session(db: Session, session_id: str, user_id: uuid.UUID) -> ChatSession:
    sid = _parse_uuid(session_id, "session_id")
    row = db.get(ChatSession, sid)
    if row is None:
        raise AppError(
            code="RESOURCE_NOT_FOUND",
            message="对话会话不存在。",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if row.user_id != user_id:
        raise AppError(
            code="FORBIDDEN_RESOURCE",
            message="无权访问其他用户的对话会话。",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return row


def _format_sse(event_name: str, payload: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.get("/chat/sessions/{session_id}/messages")
def list_session_messages(
    session_id: str,
    current_user: CurrentUser,
    db: DbSession,
) -> dict[str, Any]:
    session_row = _require_owned_session(db, session_id, current_user.id)
    rows = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.session_id == session_row.id)
        .order_by(ChatMessage.created_at.asc())
    ).all()
    items = [
        {
            "id": str(r.id),
            "conversation_id": str(r.session_id),
            "task_id": str(r.task_id) if r.task_id else None,
            "role": r.role,
            "content": r.content,
            "metadata": r.metadata_json,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]
    return ok({"items": items, "total": len(items)})


@router.post("/chat/sessions/{session_id}/messages")
def send_chat_message(
    session_id: str,
    payload: SendMessageRequest,
    current_user: CurrentUser,
    db: DbSession,
    llm_client: LLMClientDep,
    tool_manager: ToolManagerDep,
    stream: bool = Query(default=True),
) -> Any:
    settings = get_settings()
    session_row = _require_owned_session(db, session_id, current_user.id)

    # Load recent conversation history for context
    history_rows = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.session_id == session_row.id)
        .order_by(ChatMessage.created_at.desc())
        .limit(8)
    ).all()
    chat_history = [
        {"role": r.role, "content": r.content}
        for r in reversed(history_rows)
        if r.role in ("user", "assistant")
    ]

    now = datetime.now(UTC)
    task = Task(
        id=uuid.uuid4(),
        user_id=current_user.id,
        session_id=session_row.id,
        user_intent=payload.content.strip(),
        status="running",
        execution_steps=[],
        tool_calls=[],
        started_at=now,
    )
    db.add(task)
    db.add(
        ChatMessage(
            id=uuid.uuid4(),
            session_id=session_row.id,
            task_id=task.id,
            role="user",
            content=payload.content.strip(),
            metadata_json={},
        )
    )
    if session_row.title == "新对话" or session_row.title.startswith("会话 "):
        session_row.title = payload.content.strip()[:36]
    session_row.updated_at = now
    db.commit()

    task_id_str = str(task.id)
    initial_state: AgentGraphState = {
        "task_id": task_id_str,
        "user_id": str(current_user.id),
        "conversation_id": str(session_row.id),
        "wallet_address": current_user.wallet_address,
        "active_chain_id": settings.active_chain_id,
        "active_chain_name": settings.active_chain_name,
        "user_message": payload.content.strip(),
        "chat_history": chat_history,
        "guard_blocked": False,
        "guard_reason": None,
        "guard_message": None,
        "intent": "unknown",
        "plan_steps": [],
        "plan_requires_tools": False,
        "selected_tool_calls": [],
        "unauthorized_tool_blocked": False,
        "execution_steps": [],
        "tool_calls": [],
        "final_response": "",
        "final_status": "running",
        "error_code": None,
        "error_message": None,
    }

    if not stream:
        cancel_ev = cancellation_registry.register(task_id_str)
        try:
            graph = build_agent_graph(
                db=db,
                llm_client=llm_client,
                tool_manager=tool_manager,
                settings=settings,
                hooks=AgentExecutionHooks(is_cancelled=cancel_ev.is_set),
            )
            final_state = graph.invoke(initial_state)
        finally:
            cancellation_registry.unregister(task_id_str)

        return ok(
            {
                "task_id": task_id_str,
                "user_id": str(current_user.id),
                "conversation_id": str(session_row.id),
                "intent": final_state["intent"],
                "status": final_state["final_status"],
                "execution_steps": final_state["execution_steps"],
                "tool_calls": final_state["tool_calls"],
                "result_summary": final_state["final_response"],
                "error_code": final_state["error_code"],
                "error_message": final_state["error_message"],
            }
        )

    event_queue: Queue[tuple[str, dict[str, Any]] | None] = Queue()
    cancel_ev = cancellation_registry.register(task_id_str)

    def _run_graph() -> None:
        try:
            event_queue.put(
                (
                    "task_started",
                    {
                        "task_id": task_id_str,
                        "conversation_id": str(session_row.id),
                        "status": "running",
                    },
                )
            )
            hooks = AgentExecutionHooks(
                on_step=lambda step: event_queue.put(("step", step)),
                on_tool_call=lambda tc: event_queue.put(("tool_call", tc)),
                on_token=lambda delta: event_queue.put(("token", {"delta": delta})),
                is_cancelled=cancel_ev.is_set,
            )
            graph = build_agent_graph(
                db=db,
                llm_client=llm_client,
                tool_manager=tool_manager,
                settings=settings,
                hooks=hooks,
            )
            final_state = graph.invoke(initial_state)
            if final_state["error_code"]:
                event_queue.put(
                    (
                        "error",
                        {
                            "code": final_state["error_code"],
                            "message": final_state["error_message"] or "执行失败。",
                        },
                    )
                )
            event_queue.put(
                (
                    "done",
                    {
                        "task_id": task_id_str,
                        "conversation_id": str(session_row.id),
                        "intent": final_state["intent"],
                        "status": final_state["final_status"],
                        "execution_steps": final_state["execution_steps"],
                        "tool_calls": final_state["tool_calls"],
                        "result_summary": final_state["final_response"],
                        "error_code": final_state["error_code"],
                        "error_message": final_state["error_message"],
                    },
                )
            )
        except Exception as exc:
            event_queue.put(
                ("error", {"code": "AGENT_EXECUTION_ERROR", "message": f"任务执行异常：{type(exc).__name__}"})
            )
        finally:
            cancellation_registry.unregister(task_id_str)
            event_queue.put(None)

    worker = threading.Thread(target=_run_graph, daemon=True)
    worker.start()

    def _event_generator() -> Generator[str, None, None]:
        while True:
            item = event_queue.get()
            if item is None:
                break
            event_name, data = item
            yield _format_sse(event_name, data)

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/tasks/{task_id}/cancel")
def cancel_task(
    task_id: str,
    current_user: CurrentUser,
    db: DbSession,
) -> dict[str, Any]:
    tid = _parse_uuid(task_id, "task_id")
    task_row = db.get(Task, tid)
    if task_row is None:
        raise AppError(
            code="RESOURCE_NOT_FOUND",
            message="任务记录不存在。",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if task_row.user_id != current_user.id:
        raise AppError(
            code="FORBIDDEN_RESOURCE",
            message="无权停止其他用户的任务。",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    signaled = cancellation_registry.cancel(str(task_row.id))
    if task_row.status in ("pending", "running", "planning", "running_tools"):
        task_row.status = "cancelled"
        task_row.completed_at = datetime.now(UTC)
        task_row.error_message = "任务已由用户手动停止。"
        db.add(
            AuditLog(
                id=uuid.uuid4(),
                user_id=current_user.id,
                action="agent.task_cancelled",
                resource_type="task",
                resource_id=str(task_row.id),
                details={"signaled_active_worker": signaled},
            )
        )
        db.commit()

    return ok(
        {
            "task_id": str(task_row.id),
            "status": task_row.status,
            "cancelled": True,
            "signaled_active_worker": signaled,
        }
    )
