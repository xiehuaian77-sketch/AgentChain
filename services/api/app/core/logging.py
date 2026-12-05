import json
import logging
import re
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")

_SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"sk-[A-Za-z0-9_\-]{12,}"), "[REDACTED]"),
    (re.compile(r"Bearer\s+[A-Za-z0-9._\-]+", re.IGNORECASE), "Bearer [REDACTED]"),
    (
        re.compile(
            r"(?i)\b(private[_-]?key|mnemonic|seed[_-]?phrase|api[_-]?key|session[_-]?secret|"
            r"password|passwd|cookie|set-cookie|signature)\b(\s*[:=]\s*)([^\s,;\"'\}]+)"
        ),
        r"\1\2[REDACTED]",
    ),
    # Redact credentials embedded in database or RPC URLs (e.g. postgresql://user:pass@host)
    (re.compile(r"(://[^:/\s@]+:)([^@/\s]+)(@)"), r"\1[REDACTED]\3"),
    # Redact RPC provider API keys in query strings or /v2/<key> / /v3/<key> paths
    (re.compile(r"(?i)([?&](?:api[_-]?key|key|token)=)([^&\s]+)"), r"\1[REDACTED]"),
    (re.compile(r"(/v[23]/)([A-Za-z0-9_\-]{16,})"), r"\1[REDACTED]"),
]

_SENSITIVE_FIELD_KEYS = {
    "private_key",
    "mnemonic",
    "seed_phrase",
    "api_key",
    "llm_api_key",
    "session_secret",
    "password",
    "cookie",
    "set-cookie",
    "authorization",
    "signature",
}


def redact_log_text(text: str) -> str:
    masked = text
    for pattern, repl in _SECRET_PATTERNS:
        masked = pattern.sub(repl, masked)
    return masked


def _redact_value(value: Any, key_name: str | None = None) -> Any:
    if key_name and key_name.lower() in _SENSITIVE_FIELD_KEYS:
        return "[REDACTED]"
    if isinstance(value, str):
        return redact_log_text(value)
    if isinstance(value, dict):
        return {str(k): _redact_value(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    return value


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": request_id_ctx.get(),
            "message": redact_log_text(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = redact_log_text(self.formatException(record.exc_info))
        extra_fields = getattr(record, "extra_fields", None)
        if isinstance(extra_fields, dict):
            payload.update(_redact_value(extra_fields))
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(level: str = "INFO") -> None:
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())
    root_logger.handlers = [handler]
    # Prevent outbound HTTP clients from logging raw RPC/LLM URLs containing API keys at INFO level
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
