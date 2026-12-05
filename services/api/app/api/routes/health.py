from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter

from app.core.config import get_settings
from app.core.responses import ok
from app.db.session import check_database_health

router = APIRouter(tags=["health"])


@router.get("/health")
def health_check() -> dict[str, Any]:
    settings = get_settings()
    db_ok, db_error = check_database_health()
    overall = "ok" if db_ok else "degraded"
    return ok(
        {
            "status": overall,
            "service": settings.app_name,
            "version": settings.app_version,
            "environment": settings.app_env,
            "database": {
                "status": "connected" if db_ok else "disconnected",
                "error": None if db_ok else "database_unavailable",
                "detail_code": None if db_ok else ("db_error" if db_error else None),
            },
            "network": {
                "chain_id": settings.active_chain_id,
                "name": settings.active_chain_name,
                "explorer_url": settings.block_explorer_url,
                "rpc_configured": settings.rpc_configured,
            },
            "llm_configured": settings.llm_configured,
            "timestamp": datetime.now(UTC).isoformat(),
        }
    )
