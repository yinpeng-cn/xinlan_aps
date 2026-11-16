"""营销智能推荐系统 HTTP 客户端，支持 mock 兜底 + 重试。

mock 模式触发条件：settings.MARKETING_MOCK=true 或 MARKETING_BASE_URL 为空。
拿到真实 swagger 后，只需调整：
  1. MarketingSplitResultSchema 字段 alias（在 schema.py 加 Field(alias="...")）
  2. _fetch_live 的 URL 路径拼接
  3. 必要时增加响应字段转换层
"""

import httpx
from urllib.parse import quote

from app.config.setting import settings
from app.core.exceptions import CustomException
from app.core.logger import log

from .mock_data import MOCK_SPLIT_RESULTS
from .schema import MarketingSplitResultSchema


class MarketingClient:
    """营销智能推荐系统 HTTP 客户端，支持 mock 兜底。"""

    @staticmethod
    def _is_mock_mode() -> bool:
        """mock 触发条件：MARKETING_MOCK=true 或 MARKETING_BASE_URL 为空。"""
        return bool(settings.MARKETING_MOCK) or not settings.MARKETING_BASE_URL

    @classmethod
    async def fetch_split_result(
        cls,
        sales_order_no: str,
    ) -> MarketingSplitResultSchema:
        """按订单号拉取拆单结果。mock 优先，否则走 live HTTP。"""
        if cls._is_mock_mode():
            return cls._fetch_mock(sales_order_no)
        return await cls._fetch_live(sales_order_no)

    @staticmethod
    def _fetch_mock(sales_order_no: str) -> MarketingSplitResultSchema:
        """从 mock_data.py 取示例拆单结果。"""
        raw = MOCK_SPLIT_RESULTS.get(sales_order_no)
        if not raw:
            raise CustomException(
                msg=f"mock 数据中找不到订单号 {sales_order_no}",
                status_code=404,
            )
        return MarketingSplitResultSchema.model_validate(raw)

    @classmethod
    async def _fetch_live(cls, sales_order_no: str) -> MarketingSplitResultSchema:
        """调用真实营销系统接口拉取拆单结果。

        URL 模板：{base}/sales-orders/{order_no}/split-result
        重试策略：3 次，仅对 httpx.HTTPError 重试；404 不重试直接抛业务异常。
        """
        url = (
            f"{settings.MARKETING_BASE_URL.rstrip('/')}"
            f"/sales-orders/{quote(sales_order_no)}/split-result"
        )
        headers = {"Accept": "application/json"}
        if settings.MARKETING_API_KEY:
            headers["Authorization"] = f"Bearer {settings.MARKETING_API_KEY}"

        max_retries = 3
        last_exc: Exception | None = None
        async with httpx.AsyncClient(timeout=settings.MARKETING_TIMEOUT) as client:
            for attempt in range(max_retries):
                try:
                    resp = await client.get(
                        url,
                        headers=headers,
                        timeout=settings.MARKETING_TIMEOUT,
                    )
                    if resp.status_code == 404:
                        raise CustomException(
                            msg=f"营销系统找不到订单号 {sales_order_no}",
                            status_code=404,
                        )
                    resp.raise_for_status()
                    try:
                        return MarketingSplitResultSchema.model_validate(resp.json())
                    except Exception as ve:
                        raise CustomException(
                            msg=f"营销系统响应格式异常: {ve}",
                            status_code=502,
                        )
                except CustomException:
                    # 业务异常不重试，直接抛
                    raise
                except httpx.HTTPError as e:
                    last_exc = e
                    if attempt < max_retries - 1:
                        log.warning(
                            f"[MarketingClient] 拉取 {sales_order_no} 失败"
                            f"（第 {attempt + 1}/{max_retries} 次）: {e}"
                        )
                        continue
                    log.error(
                        f"[MarketingClient] 拉取 {sales_order_no} 重试 "
                        f"{max_retries} 次后仍失败: {e}"
                    )

        raise CustomException(
            msg=(
                f"营销系统拉取失败（重试 {max_retries} 次后仍失败）"
                f": {last_exc}"
            ),
            status_code=502,
        )
