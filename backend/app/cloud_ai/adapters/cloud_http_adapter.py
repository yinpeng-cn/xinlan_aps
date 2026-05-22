"""
云端模型 HTTP 调用适配器 - 规范第12节

用于云端模型服务（OpenAI / 火山引擎 / 阿里云等），支持：
- 从 provider.auth_config 读取复杂的认证配置
- 按 endpoint.request_template 组装请求
- 按 endpoint.response_mapping 解析响应
"""

from typing import Any

import httpx

from app.cloud_ai.adapters.base import BaseModelAdapter
from app.cloud_ai.adapters.http_utils import apply_auth, build_request_body, parse_response
from app.cloud_ai.schemas import InvokeResult


class CloudHttpAdapter(BaseModelAdapter):
    """云端模型 HTTP 调用适配器"""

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

        # 云端适配器使用 request_template 做更复杂的请求组装
        request_body = build_request_body(endpoint, payload)

        try:
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                method = (endpoint.http_method or "POST").lower()
                response = await client.request(method, invoke_url, json=request_body, headers=headers)
                response.raise_for_status()
                result_data = response.json()
        except httpx.TimeoutException:
            raise TimeoutError(f"云端模型调用超时 ({timeout_seconds}s)")
        except httpx.HTTPStatusError as e:
            raise RuntimeError(f"云端模型返回错误: {e.response.status_code}, {e.response.text[:500]}")
        except httpx.RequestError as e:
            raise RuntimeError(f"云端请求失败: {str(e)[:500]}")

        return parse_response(endpoint, result_data)
