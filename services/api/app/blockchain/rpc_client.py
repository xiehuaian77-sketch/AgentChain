import time
from typing import Any

import httpx
from fastapi import status

from app.core.errors import AppError

_RETRYABLE_HTTP_STATUS = {429, 502, 503, 504}


class EvmRpcClient:
    """Thin, deterministic JSON-RPC 2.0 client with timeout, backoff retry, and strict parsing."""

    def __init__(
        self,
        rpc_url: str,
        *,
        timeout_seconds: float = 8.0,
        max_retries: int = 2,
        retry_backoff_seconds: float = 0.4,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.rpc_url = rpc_url
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.retry_backoff_seconds = retry_backoff_seconds
        self._external_client = http_client

    def call(self, method: str, params: list[Any] | None = None) -> Any:
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": method,
            "params": params or [],
        }

        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = self._post(payload)
            except httpx.TimeoutException as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(self.retry_backoff_seconds * (2**attempt))
                    continue
                raise AppError(
                    code="RPC_TIMEOUT",
                    message=(
                        f"链上 RPC 请求超时（method={method}，"
                        f"timeout={self.timeout_seconds}s）。"
                    ),
                    status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                    details={"method": method, "attempts": attempt + 1},
                ) from exc
            except httpx.HTTPError as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(self.retry_backoff_seconds * (2**attempt))
                    continue
                raise AppError(
                    code="RPC_NETWORK_ERROR",
                    message=f"链上 RPC 网络请求失败（method={method}）。",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    details={"method": method, "attempts": attempt + 1},
                ) from exc

            if response.status_code in _RETRYABLE_HTTP_STATUS:
                if attempt < self.max_retries:
                    time.sleep(self.retry_backoff_seconds * (2**attempt))
                    continue
                raise AppError(
                    code="RPC_NETWORK_ERROR",
                    message=f"链上 RPC 节点返回暂态 HTTP 错误（status={response.status_code}）。",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    details={"method": method, "http_status": response.status_code},
                )

            if response.status_code >= 400:
                raise AppError(
                    code="RPC_NETWORK_ERROR",
                    message=f"链上 RPC 节点拒绝请求（HTTP {response.status_code}）。",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    details={"method": method, "http_status": response.status_code},
                )

            try:
                body = response.json()
            except ValueError as exc:
                raise AppError(
                    code="RPC_INVALID_RESPONSE",
                    message=f"链上 RPC 返回了非法 JSON（method={method}）。",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    details={"method": method},
                ) from exc

            if not isinstance(body, dict):
                raise AppError(
                    code="RPC_INVALID_RESPONSE",
                    message=f"链上 RPC 响应结构异常（期望 JSON 对象，method={method}）。",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    details={"method": method},
                )

            if "error" in body and body["error"] is not None:
                err_obj = body["error"]
                err_msg = (
                    err_obj.get("message", "RPC error")
                    if isinstance(err_obj, dict)
                    else str(err_obj)
                )
                err_code = err_obj.get("code") if isinstance(err_obj, dict) else None
                raise AppError(
                    code="RPC_EXECUTION_ERROR",
                    message=f"链上 RPC 执行失败（{err_msg}）。",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    details={"method": method, "rpc_code": err_code, "rpc_message": err_msg},
                )

            if "result" not in body:
                raise AppError(
                    code="RPC_INVALID_RESPONSE",
                    message=f"链上 RPC 响应缺少 result 字段（method={method}）。",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    details={"method": method},
                )

            return body["result"]

        raise AppError(
            code="RPC_NETWORK_ERROR",
            message=f"链上 RPC 请求失败（method={method}）。",
            status_code=status.HTTP_502_BAD_GATEWAY,
            details={"method": method, "error": str(last_exc) if last_exc else None},
        )

    def _post(self, payload: dict[str, Any]) -> httpx.Response:
        if self._external_client is not None:
            return self._external_client.post(
                self.rpc_url,
                json=payload,
                timeout=self.timeout_seconds,
            )
        with httpx.Client(timeout=self.timeout_seconds) as client:
            return client.post(self.rpc_url, json=payload)
