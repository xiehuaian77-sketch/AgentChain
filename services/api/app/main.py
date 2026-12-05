import logging
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, request_id_ctx
from app.core.rate_limit import (
    build_rate_limit_response,
    extract_client_ip,
    rate_limiter,
    resolve_rate_limit_rule,
)

logger = logging.getLogger("agentchain.api")


def create_app() -> FastAPI:
    settings = get_settings()
    settings.validate_production_safety()
    configure_logging(settings.log_level)

    is_prod = settings.app_env.strip().lower() == "production"
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        docs_url=None if (is_prod and not settings.app_debug) else "/docs",
        redoc_url=None if (is_prod and not settings.app_debug) else "/redoc",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        req_id = request.headers.get("X-Request-ID") or f"req_{uuid.uuid4().hex[:16]}"
        token = request_id_ctx.set(req_id)
        started = time.perf_counter()
        try:
            current_settings = get_settings()
            if current_settings.rate_limit_enabled:
                rule = resolve_rate_limit_rule(request.url.path, current_settings)
                if rule is not None:
                    client_ip = extract_client_ip(request)
                    allowed, remaining, retry_after = rate_limiter.check(
                        bucket=rule.bucket,
                        client_key=client_ip,
                        max_requests=rule.max_requests,
                        window_seconds=rule.window_seconds,
                    )
                    if not allowed:
                        logger.warning(
                            "http_rate_limited",
                            extra={
                                "extra_fields": {
                                    "method": request.method,
                                    "path": request.url.path,
                                    "bucket": rule.bucket,
                                    "status_code": 429,
                                }
                            },
                        )
                        return build_rate_limit_response(rule.max_requests, retry_after)
                    response = await call_next(request)
                    response.headers["X-RateLimit-Limit"] = str(rule.max_requests)
                    response.headers["X-RateLimit-Remaining"] = str(remaining)
                else:
                    response = await call_next(request)
            else:
                response = await call_next(request)
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            response.headers["X-Request-ID"] = req_id
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            if current_settings.session_cookie_secure:
                response.headers["Strict-Transport-Security"] = (
                    "max-age=31536000; includeSubDomains"
                )
            logger.info(
                "http_request",
                extra={
                    "extra_fields": {
                        "method": request.method,
                        "path": request.url.path,
                        "status_code": response.status_code,
                        "latency_ms": latency_ms,
                    }
                },
            )
            return response
        finally:
            request_id_ctx.reset(token)

    register_exception_handlers(app)
    app.include_router(api_router)
    return app


app = create_app()
