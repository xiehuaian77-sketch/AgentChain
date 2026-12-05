from typing import Any

from pydantic import BaseModel

from app.core.logging import request_id_ctx


class ApiResponse(BaseModel):
    request_id: str
    data: Any


def ok(data: Any) -> dict[str, Any]:
    return {
        "request_id": request_id_ctx.get(),
        "data": data,
    }
