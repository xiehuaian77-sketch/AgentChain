from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.auth import (
    CurrentUser,
    clear_session_cookie,
    extract_session_token,
    issue_nonce,
    revoke_session_token,
    set_session_cookie,
    verify_siwe_and_create_session,
)
from app.core.config import get_settings
from app.core.responses import ok
from app.db.session import get_db

router = APIRouter(prefix="/auth", tags=["auth"])


class NonceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    wallet_address: str = Field(..., min_length=42, max_length=42)
    domain: str = Field(default="localhost:3000", min_length=1, max_length=128)
    uri: str = Field(default="http://localhost:3000", min_length=1, max_length=256)


class VerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(..., min_length=20, max_length=2048)
    signature: str = Field(..., min_length=132, max_length=132)


@router.post("/nonce")
def create_nonce(
    payload: NonceRequest,
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    settings = get_settings()
    data = issue_nonce(
        db=db,
        wallet_address=payload.wallet_address,
        domain=payload.domain,
        uri=payload.uri,
        settings=settings,
    )
    return ok(data)


@router.post("/verify")
def verify_login(
    payload: VerifyRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    settings = get_settings()
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("User-Agent")

    user, token, expires_at = verify_siwe_and_create_session(
        db=db,
        message=payload.message,
        signature=payload.signature,
        settings=settings,
        ip_address=client_ip,
        user_agent=user_agent,
    )
    set_session_cookie(response, token, settings)
    return ok(
        {
            "user_id": str(user.id),
            "wallet_address": user.wallet_address,
            "active_chain_id": settings.active_chain_id,
            "active_chain_name": settings.active_chain_name,
            "expires_at": expires_at.isoformat(),
        }
    )


@router.get("/me")
def get_me(current_user: CurrentUser) -> dict[str, Any]:
    settings = get_settings()
    return ok(
        {
            "user_id": str(current_user.id),
            "wallet_address": current_user.wallet_address,
            "display_name": current_user.display_name,
            "active_chain_id": settings.active_chain_id,
            "active_chain_name": settings.active_chain_name,
        }
    )


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    settings = get_settings()
    raw_token = extract_session_token(request, settings)
    client_ip = request.client.host if request.client else None
    revoked = revoke_session_token(db=db, raw_token=raw_token, ip_address=client_ip)
    clear_session_cookie(response, settings)
    return ok({"logged_out": True, "session_revoked": revoked})
