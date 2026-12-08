import hashlib
import hmac
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, cast

import jwt
from eth_account import Account
from eth_account.messages import encode_defunct
from fastapi import Depends, Request, Response, status
from sqlalchemy import CursorResult, select, update
from sqlalchemy.orm import Session

from app.core.chains import assert_supported_chain
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.models import AuditLog, User, UserSession, UserSettings
from app.db.session import get_db

_ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
_HEX_SIG_RE = re.compile(r"^0x[0-9a-fA-F]{130}$")

# Strictly parses canonical EIP-4361 SIWE messages
_SIWE_HEADER_RE = re.compile(
    r"^(?P<domain>[^\s]+) wants you to sign in with your Ethereum account:\n"
    r"(?P<address>0x[0-9a-fA-F]{40})\n"
)


@dataclass(frozen=True)
class ParsedSiweMessage:
    domain: str
    address: str
    uri: str
    version: str
    chain_id: int
    nonce: str
    issued_at: datetime
    expiration_time: datetime


def normalize_address(address: str) -> str:
    cleaned = address.strip()
    if not _ADDRESS_RE.match(cleaned):
        raise AppError(
            code="VALIDATION_ERROR",
            message="无效的 EVM 钱包地址格式。",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    return cleaned.lower()


def build_siwe_message(
    *,
    domain: str,
    address: str,
    uri: str,
    chain_id: int,
    nonce: str,
    issued_at: datetime,
    expires_at: datetime,
    chain_name: str,
) -> str:
    issued_iso = issued_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    exp_iso = expires_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (
        f"{domain} wants you to sign in with your Ethereum account:\n"
        f"{address}\n\n"
        f"Sign in to AgentChain ({chain_name}). This request does not trigger a blockchain "
        f"transaction or cost gas.\n\n"
        f"URI: {uri}\n"
        f"Version: 1\n"
        f"Chain ID: {chain_id}\n"
        f"Nonce: {nonce}\n"
        f"Issued At: {issued_iso}\n"
        f"Expiration Time: {exp_iso}"
    )


def _parse_iso_utc(raw: str, field_name: str) -> datetime:
    try:
        normalized = raw.strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except ValueError as exc:
        raise AppError(
            code="UNAUTHORIZED",
            message=f"SIWE 消息中的 {field_name} 格式无效。",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc


def parse_siwe_message(message: str) -> ParsedSiweMessage:
    normalized = message.replace("\r\n", "\n").strip()
    header = _SIWE_HEADER_RE.match(normalized)
    if not header:
        raise AppError(
            code="UNAUTHORIZED",
            message="无效的 SIWE 登录消息格式。",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    fields: dict[str, str] = {}
    prefixes = (
        "URI: ",
        "Version: ",
        "Chain ID: ",
        "Nonce: ",
        "Issued At: ",
        "Expiration Time: ",
    )
    for line in normalized.split("\n"):
        for prefix in prefixes:
            if line.startswith(prefix):
                fields[prefix[:-2]] = line[len(prefix) :].strip()

    required = ("URI", "Version", "Chain ID", "Nonce", "Issued At", "Expiration Time")
    missing = [k for k in required if k not in fields or not fields[k]]
    if missing:
        raise AppError(
            code="UNAUTHORIZED",
            message=f"SIWE 消息缺少必要字段: {', '.join(missing)}。",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    if fields["Version"] != "1":
        raise AppError(
            code="UNAUTHORIZED",
            message="不支持的 SIWE 消息版本。",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    try:
        chain_id = int(fields["Chain ID"])
    except ValueError as exc:
        raise AppError(
            code="UNAUTHORIZED",
            message="SIWE Chain ID 必须为整数。",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc

    return ParsedSiweMessage(
        domain=header.group("domain").lower(),
        address=normalize_address(header.group("address")),
        uri=fields["URI"],
        version=fields["Version"],
        chain_id=chain_id,
        nonce=fields["Nonce"],
        issued_at=_parse_iso_utc(fields["Issued At"], "Issued At"),
        expiration_time=_parse_iso_utc(fields["Expiration Time"], "Expiration Time"),
    )


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _utc_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def issue_nonce(
    db: Session,
    wallet_address: str,
    domain: str,
    uri: str,
    settings: Settings,
) -> dict[str, object]:
    normalized_addr = normalize_address(wallet_address)
    cleaned_domain = domain.strip().lower()
    if cleaned_domain not in settings.siwe_allowed_domain_set:
        raise AppError(
            code="UNAUTHORIZED",
            message="登录域名不在允许白名单内。",
            status_code=status.HTTP_401_UNAUTHORIZED,
            details={"domain": cleaned_domain},
        )

    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=settings.siwe_nonce_ttl_minutes)
    nonce = secrets.token_hex(16)

    user = db.scalar(select(User).where(User.wallet_address == normalized_addr))
    if user is None:
        user = User(
            id=uuid.uuid4(),
            wallet_address=normalized_addr,
            nonce=nonce,
            nonce_expires_at=expires_at,
        )
        db.add(user)
        db.flush()
        db.add(
            UserSettings(
                id=uuid.uuid4(),
                user_id=user.id,
                preferred_model=settings.llm_default_model,
            )
        )
    else:
        user.nonce = nonce
        user.nonce_expires_at = expires_at

    db.commit()

    active_chain = settings.active_chain
    message = build_siwe_message(
        domain=cleaned_domain,
        address=normalized_addr,
        uri=uri.strip(),
        chain_id=active_chain.chain_id,
        nonce=nonce,
        issued_at=now,
        expires_at=expires_at,
        chain_name=active_chain.name,
    )
    return {
        "nonce": nonce,
        "domain": cleaned_domain,
        "chain_id": active_chain.chain_id,
        "chain_name": active_chain.name,
        "issued_at": now.isoformat(),
        "expires_at": expires_at.isoformat(),
        "message": message,
    }


def verify_siwe_and_create_session(
    *,
    db: Session,
    message: str,
    signature: str,
    settings: Settings,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[User, str, datetime]:
    if not _HEX_SIG_RE.match(signature.strip()):
        raise AppError(
            code="UNAUTHORIZED",
            message="无效的钱包签名格式。",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    parsed = parse_siwe_message(message)

    if parsed.domain not in settings.siwe_allowed_domain_set:
        raise AppError(
            code="UNAUTHORIZED",
            message="SIWE 登录域名校验失败。",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    assert_supported_chain(parsed.chain_id, settings.active_chain_id)

    now = datetime.now(UTC)
    if parsed.expiration_time <= now:
        raise AppError(
            code="UNAUTHORIZED",
            message="登录签名消息已过期，请重新发起签名。",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    if parsed.issued_at > now + timedelta(minutes=2):
        raise AppError(
            code="UNAUTHORIZED",
            message="SIWE 签发时间异常。",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    user = db.scalar(select(User).where(User.wallet_address == parsed.address))
    if (
        user is None
        or not user.nonce
        or user.nonce_expires_at is None
        or _utc_aware(user.nonce_expires_at) <= now
        or not hmac.compare_digest(user.nonce, parsed.nonce)
    ):
        db.add(
            AuditLog(
                id=uuid.uuid4(),
                user_id=user.id if user else None,
                action="auth.login_failed",
                resource_type="user",
                resource_id=str(user.id) if user else parsed.address,
                ip_address=ip_address,
                details={"reason": "invalid_or_replayed_nonce"},
            )
        )
        db.commit()
        raise AppError(
            code="UNAUTHORIZED",
            message="登录 Nonce 无效、已过期或已被使用，请重新获取。",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    # Cryptographic EIP-191 signature verification (never touches private keys)
    try:
        recovered = Account.recover_message(
            encode_defunct(text=message),
            signature=signature.strip(),
        ).lower()
    except Exception as exc:
        raise AppError(
            code="UNAUTHORIZED",
            message="钱包签名验证失败。",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc

    if not hmac.compare_digest(recovered, parsed.address):
        db.add(
            AuditLog(
                id=uuid.uuid4(),
                user_id=user.id,
                action="auth.login_failed",
                resource_type="user",
                resource_id=str(user.id),
                ip_address=ip_address,
                details={"reason": "signer_mismatch"},
            )
        )
        db.commit()
        raise AppError(
            code="UNAUTHORIZED",
            message="签名恢复地址与声明钱包地址不匹配。",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    # Atomic single-use nonce consumption to defeat concurrent replay attacks
    consume_stmt = (
        update(User)
        .where(User.id == user.id, User.nonce == parsed.nonce)
        .values(nonce=None, nonce_expires_at=None)
    )
    result = cast(CursorResult[Any], db.execute(consume_stmt))
    if result.rowcount != 1:
        db.rollback()
        raise AppError(
            code="UNAUTHORIZED",
            message="登录 Nonce 已被消耗（防重放拦截）。",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    expires_at = now + timedelta(hours=settings.session_ttl_hours)
    jti = uuid.uuid4().hex
    raw_token = jwt.encode(
        {
            "sub": str(user.id),
            "addr": user.wallet_address,
            "chain_id": parsed.chain_id,
            "jti": jti,
            "iat": int(now.timestamp()),
            "exp": int(expires_at.timestamp()),
        },
        settings.session_secret,
        algorithm="HS256",
    )

    session_row = UserSession(
        id=uuid.uuid4(),
        user_id=user.id,
        token_hash=_hash_token(raw_token),
        chain_id=parsed.chain_id,
        user_agent=(user_agent or "")[:256] or None,
        ip_address=ip_address,
        expires_at=expires_at,
    )
    db.add(session_row)
    db.add(
        AuditLog(
            id=uuid.uuid4(),
            user_id=user.id,
            action="auth.login",
            resource_type="user_session",
            resource_id=str(session_row.id),
            ip_address=ip_address,
            details={"chain_id": parsed.chain_id, "domain": parsed.domain},
        )
    )
    db.commit()
    return user, raw_token, expires_at


def set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite=settings.session_cookie_samesite,
        max_age=settings.session_ttl_hours * 3600,
        path="/",
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite=settings.session_cookie_samesite,
        path="/",
    )


def extract_session_token(request: Request, settings: Settings) -> str | None:
    cookie_token = request.cookies.get(settings.session_cookie_name)
    if cookie_token:
        return cookie_token
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip() or None
    return None


def revoke_session_token(
    db: Session,
    raw_token: str | None,
    ip_address: str | None = None,
) -> bool:
    if not raw_token:
        return False
    token_hash = _hash_token(raw_token)
    session_row = db.scalar(
        select(UserSession).where(
            UserSession.token_hash == token_hash,
            UserSession.revoked_at.is_(None),
        )
    )
    if session_row is None:
        return False
    session_row.revoked_at = datetime.now(UTC)
    db.add(
        AuditLog(
            id=uuid.uuid4(),
            user_id=session_row.user_id,
            action="auth.logout",
            resource_type="user_session",
            resource_id=str(session_row.id),
            ip_address=ip_address,
            details={},
        )
    )
    db.commit()
    return True


def get_current_user(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> User:
    settings = get_settings()
    raw_token = extract_session_token(request, settings)
    if not raw_token:
        raise AppError(
            code="UNAUTHORIZED",
            message="请先连接钱包并完成身份签名登录。",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    try:
        payload = jwt.decode(raw_token, settings.session_secret, algorithms=["HS256"])
        user_id = uuid.UUID(str(payload["sub"]))
    except Exception as exc:
        raise AppError(
            code="UNAUTHORIZED",
            message="登录会话无效或已过期，请重新登录。",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc

    now = datetime.now(UTC)
    token_hash = _hash_token(raw_token)
    session_row = db.scalar(
        select(UserSession).where(
            UserSession.token_hash == token_hash,
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
        )
    )
    if session_row is None or _utc_aware(session_row.expires_at) <= now:
        raise AppError(
            code="UNAUTHORIZED",
            message="会话已退出或已过期，请重新登录。",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    user = db.get(User, user_id)
    if user is None:
        raise AppError(
            code="UNAUTHORIZED",
            message="用户不存在，请重新登录。",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
