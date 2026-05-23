"""
本地模型 HTTP 调用适配器 - 规范第12节

用于本地（内网）模型服务，支持：
- 从 endpoint.invoke_url 或 provider.base_url 获取地址
- 无认证 / Bearer / API Key 三种认证方式
- SSE 流式响应
- 全局 httpx 连接池复用（避免每次 TCP+TLS 握手）
"""

from typing import Any, AsyncGenerator

import httpx

from app.cloud_ai.adapters.base import BaseModelAdapter
from app.cloud_ai.adapters.http_utils import apply_auth, build_request_body, parse_response
from app.cloud_ai.schemas import InvokeResult
from app.core.logger import log

# ---------------------------------------------------------------------------
# 全局 httpx 连接池（进程级复用）
# ---------------------------------------------------------------------------
_local_client: httpx.AsyncClient | None = None


def _get_client() -> httpx.AsyncClient:
    """获取全局共享的 httpx 客户端（延迟初始化）"""
    global _local_client
    if _local_client is None:
        limits = httpx.Limits(
            max_keepalive_connections=20,
            max_connections=100,
            keepalive_expiry=30,
        )
        _local_client = httpx.AsyncClient(
            timeout=httpx.Timeout(None),
            limits=limits,
        )
        log.info("🌐 本地适配器 httpx 连接池已初始化 (pool=100, keepalive=20, ttl=30s)")
    return _local_client


class LocalHttpAdapter(BaseModelAdapter):
    """本地模型 HTTP 调用适配器"""

    async def invoke(
        self,
        endpoint: Any,
        provider: Any,
        payload: dict,
        timeout_seconds: int = 60,
    ) -> InvokeResult:
        invoke_url = endpoint.invoke_url or provider.base_url or ""
        if not invoke_url:
            raise ValueError("未配置调用地址")

        headers = {"Content-Type": "application/json"}
        apply_auth(headers, provider)

        request_body = build_request_body(endpoint, payload)

        client = _get_client()
        try:
            method = (endpoint.http_method or "POST").lower()
            response = await client.request(method, invoke_url, json=request_body, headers=headers, timeout=timeout_seconds)
            response.raise_for_status()
            result_data = response.json()
        except httpx.TimeoutException:
            raise TimeoutError(f"本地模型调用超时 ({timeout_seconds}s)")
        except httpx.HTTPStatusError as e:
            raise RuntimeError(f"模型返回错误: {e.response.status_code}, {e.response.text[:500]}")
        except httpx.RequestError as e:
            raise RuntimeError(f"请求失败: {str(e)[:500]}")

        return parse_response(endpoint, result_data)

    async def invoke_stream(
        self,
        endpoint: Any,
        provider: Any,
        payload: dict,
        timeout_seconds: int = 60,
    ) -> AsyncGenerator[str, None]:
        """
        SSE 流式调用模型，产生原始 SSE data 行。
        """
        invoke_url = endpoint.invoke_url or provider.base_url or ""
        if not invoke_url:
            raise ValueError("未配置调用地址")

        headers = {"Content-Type": "application/json"}
        apply_auth(headers, provider)

        opts = payload.get("options", {})
        opts["stream"] = True
        payload["options"] = opts

        request_body = build_request_body(endpoint, payload)

        client = _get_client()
        try:
            method = (endpoint.http_method or "POST").lower()
            async with client.stream(method, invoke_url, json=request_body, headers=headers, timeout=timeout_seconds) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    line = line.strip()
                    if not line:
                        continue
                    if line.startswith("data: "):
                        data = line[6:]
                        if data == "[DONE]":
                            break
                        yield data
        except httpx.TimeoutException:
            raise TimeoutError(f"本地模型流式调用超时 ({timeout_seconds}s)")
        except httpx.HTTPStatusError as e:
            raise RuntimeError(f"模型返回错误: {e.response.status_code}, {e.response.text[:500]}")
        except httpx.RequestError as e:
            raise RuntimeError(f"请求失败: {str(e)[:500]}")
