"""
模型适配器基类 - 规范第12节定义

提供统一的适配器接口：
    async def invoke(endpoint, provider, payload, timeout_seconds) -> InvokeResult
"""

from typing import Any, AsyncGenerator

from app.cloud_ai.schemas import InvokeResult


class BaseModelAdapter:
    """模型适配器基类"""

    async def invoke(
        self,
        endpoint: Any,
        provider: Any,
        payload: dict,
        timeout_seconds: int = 60,
    ) -> InvokeResult:
        """
        调用模型（非流式）

        参数:
            endpoint: AiModelEndpoint 实例
            provider: AiModelProvider 实例
            payload: 调用负载，包含 input 和 options
            timeout_seconds: 超时秒数

        返回:
            InvokeResult
        """
        raise NotImplementedError("子类必须实现 invoke 方法")

    async def invoke_stream(
        self,
        endpoint: Any,
        provider: Any,
        payload: dict,
        timeout_seconds: int = 60,
    ) -> AsyncGenerator[str, None]:
        """
        调用模型（流式SSE），异步产生 SSE data 字符串

        参数:
            endpoint: AiModelEndpoint 实例
            provider: AiModelProvider 实例
            payload: 调用负载，包含 input 和 options
            timeout_seconds: 超时秒数

        抛出:
            TimeoutError / RuntimeError

        产生:
            每 yield 一个 SSE data 行（不含 "data: " 前缀）
        """
        raise NotImplementedError("子类必须实现 invoke_stream 方法")
