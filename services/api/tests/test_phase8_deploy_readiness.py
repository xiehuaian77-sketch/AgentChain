from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings


def test_production_safety_rejects_default_secret_insecure_cookie_wildcard_and_mainnet() -> None:
    # 1. Default/weak session secret rejected in production
    with pytest.raises(ValueError, match="SESSION_SECRET"):
        Settings(
            app_env="production",
            session_secret="dev-session-secret-change-in-production-min-32-chars",
            session_cookie_secure=True,
            cors_origins="https://app.agentchain.example.com",
        ).validate_production_safety()

    # 2. Insecure cookie rejected in production
    with pytest.raises(ValueError, match="SESSION_COOKIE_SECURE"):
        Settings(
            app_env="production",
            session_secret="a" * 48,
            session_cookie_secure=False,
            cors_origins="https://app.agentchain.example.com",
        ).validate_production_safety()

    # 3. Wildcard CORS rejected in production
    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        Settings(
            app_env="production",
            session_secret="a" * 48,
            session_cookie_secure=True,
            cors_origins="*",
        ).validate_production_safety()

    # 4. Mainnet write flag always rejected in MVP
    with pytest.raises(ValueError, match="MAINNET_WRITE_ENABLED"):
        Settings(
            app_env="development",
            mainnet_write_enabled=True,
        ).validate_production_safety()

    # 5. SameSite=none without Secure=true is always rejected (even outside production)
    with pytest.raises(ValueError, match="SESSION_COOKIE_SAMESITE=none"):
        Settings(
            app_env="staging",
            session_cookie_samesite="none",
            session_cookie_secure=False,
        ).validate_production_safety()

    # 6. Wildcard SIWE_ALLOWED_DOMAINS rejected in production
    with pytest.raises(ValueError, match="SIWE_ALLOWED_DOMAINS"):
        Settings(
            app_env="production",
            session_secret="a" * 48,
            session_cookie_secure=True,
            cors_origins="https://app.agentchain.example.com",
            siwe_allowed_domains="*",
        ).validate_production_safety()

    # 7. Properly configured production settings pass validation (including cross-site SameSite=none)
    valid_prod = Settings(
        app_env="production",
        session_secret="9f8e7d6c5b4a32109f8e7d6c5b4a32109f8e7d6c5b4a3210",
        session_cookie_secure=True,
        session_cookie_samesite="none",
        cors_origins="https://app.agentchain.example.com",
        mainnet_write_enabled=False,
    )
    valid_prod.validate_production_safety()


def test_http_security_headers_attached_to_responses(test_client: TestClient) -> None:
    with patch("app.api.routes.health.check_database_health", return_value=(True, None)):
        resp = test_client.get("/api/health")
    assert resp.status_code == 200
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "DENY"
    assert resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert resp.headers.get("X-Request-ID")
