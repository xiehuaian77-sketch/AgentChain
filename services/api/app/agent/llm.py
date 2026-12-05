import json
import re
from collections.abc import Callable
from typing import Any

import httpx
from fastapi import status

from app.core.config import Settings, get_settings
from app.core.errors import AppError

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


class OpenAICompatibleLLMClient:
    """Env-configured DashScope / OpenAI-compatible LLM client with streaming & strict errors."""

    def __init__(
        self,
        settings: Settings | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._settings = settings
        self._external_client = http_client

    @property
    def settings(self) -> Settings:
        return self._settings if self._settings is not None else get_settings()

    def _require_config(self) -> tuple[str, str, str, float]:
        s = self.settings
        if not s.llm_configured:
            raise AppError(
                code="LLM_NOT_CONFIGURED",
                message=(
                    f"模型供应商（{s.llm_provider}）尚未配置有效的 LLM_API_KEY，"
                    "请在服务端环境变量中配置后再试。"
                ),
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                details={"provider": s.llm_provider, "model": s.llm_model},
            )
        base_url = s.llm_base_url.strip().rstrip("/")
        if not base_url:
            raise AppError(
                code="LLM_NOT_CONFIGURED",
                message="尚未配置 LLM_BASE_URL，请检查模型供应商配置。",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return f"{base_url}/chat/completions", s.llm_api_key.strip(), s.llm_model, s.llm_timeout_seconds

    def _headers(self, api_key: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

    def complete_json(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.0,
    ) -> dict[str, Any]:
        text = self.complete_text(messages, temperature=temperature)
        raw = text.strip()
        fenced = _JSON_FENCE_RE.search(raw)
        if fenced:
            raw = fenced.group(1).strip()
        try:
            parsed = json.loads(raw)
        except ValueError as exc:
            raise AppError(
                code="LLM_INVALID_RESPONSE",
                message="模型返回的结构化决策 JSON 无法解析。",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc
        if not isinstance(parsed, dict):
            raise AppError(
                code="LLM_INVALID_RESPONSE",
                message="模型返回的结构化响应不是有效的 JSON 对象。",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )
        return parsed

    def complete_text(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
    ) -> str:
        endpoint, api_key, model, timeout_s = self._require_config()
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "stream": False,
        }
        try:
            if self._external_client is not None:
                resp = self._external_client.post(
                    endpoint, headers=self._headers(api_key), json=payload, timeout=timeout_s
                )
            else:
                with httpx.Client(timeout=timeout_s) as client:
                    resp = client.post(endpoint, headers=self._headers(api_key), json=payload)
        except httpx.TimeoutException as exc:
            raise AppError(
                code="LLM_TIMEOUT",
                message=f"LLM 服务响应超时（>{timeout_s}s），请稍后重试。",
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            ) from exc
        except httpx.HTTPError as exc:
            raise AppError(
                code="LLM_UPSTREAM_ERROR",
                message="无法连接到模型供应商接口，请检查网络或配置。",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc

        if resp.status_code == 401 or resp.status_code == 403:
            raise AppError(
                code="LLM_AUTH_ERROR",
                message="模型供应商鉴权失败，请检查服务端 LLM_API_KEY 是否有效。",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )
        if resp.status_code >= 400:
            raise AppError(
                code="LLM_UPSTREAM_ERROR",
                message=f"模型供应商返回异常状态（HTTP {resp.status_code}）。",
                status_code=status.HTTP_502_BAD_GATEWAY,
                details={"http_status": resp.status_code},
            )

        try:
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise TypeError("content is not str")
            return content
        except Exception as exc:
            raise AppError(
                code="LLM_INVALID_RESPONSE",
                message="模型供应商返回格式异常，缺少有效回复内容。",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc

    def stream_text(
        self,
        messages: list[dict[str, str]],
        *,
        on_token: Callable[[str], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
        temperature: float = 0.2,
    ) -> str:
        endpoint, api_key, model, timeout_s = self._require_config()
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "stream": True,
        }

        chunks: list[str] = []
        try:
            if self._external_client is not None:
                with self._external_client.stream(
                    "POST",
                    endpoint,
                    headers=self._headers(api_key),
                    json=payload,
                    timeout=timeout_s,
                ) as resp:
                    self._consume_stream_response(resp, chunks, on_token, is_cancelled)
            else:
                with httpx.Client(timeout=timeout_s) as client:
                    with client.stream(
                        "POST",
                        endpoint,
                        headers=self._headers(api_key),
                        json=payload,
                    ) as resp:
                        self._consume_stream_response(resp, chunks, on_token, is_cancelled)
        except AppError:
            raise
        except httpx.TimeoutException as exc:
            raise AppError(
                code="LLM_TIMEOUT",
                message=f"LLM 流式响应超时（>{timeout_s}s）。",
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            ) from exc
        except httpx.HTTPError as exc:
            raise AppError(
                code="LLM_UPSTREAM_ERROR",
                message="LLM 流式连接中断或上游不可用。",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc

        return "".join(chunks)

    def _consume_stream_response(
        self,
        resp: httpx.Response,
        chunks: list[str],
        on_token: Callable[[str], None] | None,
        is_cancelled: Callable[[], bool] | None,
    ) -> None:
        if resp.status_code in (401, 403):
            raise AppError(
                code="LLM_AUTH_ERROR",
                message="模型供应商鉴权失败，请检查服务端 LLM_API_KEY。",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )
        if resp.status_code >= 400:
            raise AppError(
                code="LLM_UPSTREAM_ERROR",
                message=f"模型供应商返回异常状态（HTTP {resp.status_code}）。",
                status_code=status.HTTP_502_BAD_GATEWAY,
                details={"http_status": resp.status_code},
            )

        content_type = resp.headers.get("content-type", "").lower()
        # Handle providers/mocks that return non-SSE JSON even when stream=True
        if "application/json" in content_type and "text/event-stream" not in content_type:
            raw_body = resp.read()
            try:
                data = json.loads(raw_body.decode("utf-8"))
                content = data["choices"][0]["message"]["content"]
            except Exception as exc:
                raise AppError(
                    code="LLM_INVALID_RESPONSE",
                    message="模型返回内容格式异常。",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                ) from exc
            if isinstance(content, str) and content:
                chunks.append(content)
                if on_token:
                    on_token(content)
            return

        for line in resp.iter_lines():
            if is_cancelled and is_cancelled():
                break
            if not line or not line.startswith("data:"):
                continue
            payload_str = line[5:].strip()
            if payload_str == "[DONE]":
                break
            try:
                event = json.loads(payload_str)
                delta = event.get("choices", [{}])[0].get("delta", {}).get("content")
            except ValueError:
                continue
            if isinstance(delta, str) and delta:
                chunks.append(delta)
                if on_token:
                    on_token(delta)
