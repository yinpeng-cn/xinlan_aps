"""
本地模型 HTTP 调用适配器 - 规范第12节

用于本地（内网）模型服务，支持：
- 从 endpoint.invoke_url 或 provider.base_url 获取地址
- 无认证 / Bearer / API Key 三种认证方式
"""

from typing import Any

import httpx

from app.cloud_ai.adapters.base import BaseModelAdapter
from app.cloud_ai.adapters.http_utils import apply_auth, build_request_body, parse_response
from app.cloud_ai.schemas import InvokeResult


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

        try:
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                method = (endpoint.http_method or "POST").lower()
                response = await client.request(method, invoke_url, json=request_body, headers=headers)
                response.raise_for_status()
                result_data = response.json()
        except httpx.TimeoutException:
            raise TimeoutError(f"本地模型调用超时 ({timeout_seconds}s)")
        except httpx.HTTPStatusError as e:
            raise RuntimeError(f"模型返回错误: {e.response.status_code}, {e.response.text[:500]}")
        except httpx.RequestError as e:
            raise RuntimeError(f"请求失败: {str(e)[:500]}")

        return parse_response(endpoint, result_data)
