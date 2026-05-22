"""
模型适配器基类 - 规范第12节定义

提供统一的适配器接口：
    async def invoke(endpoint, provider, payload, timeout_seconds) -> InvokeResult
"""

from typing import Any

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
        调用模型

        参数:
            endpoint: AiModelEndpoint 实例
            provider: AiModelProvider 实例
            payload: 调用负载，包含 input 和 options
            timeout_seconds: 超时秒数

        返回:
            InvokeResult
        """
        raise NotImplementedError("子类必须实现 invoke 方法")
