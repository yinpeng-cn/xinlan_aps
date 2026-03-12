from app.api.v1.module_system.auth.schema import AuthSchema
from app.core.logger import log
from app.plugin.module_process.crud import ProcessProfileCRUD

from .crud import StatsAggCRUD, StatsBatchCRUD
from .schema import (
    EnergyTrendItemSchema,
    EnergyTrendResponseSchema,
    ProcessUsageItemSchema,
    ProcessUsageResponseSchema,
)


class StatisticsService:
    """统计分析服务层"""

    @classmethod
    async def get_process_usage_service(
        cls,
        auth: AuthSchema,
        start_date: str,
        end_date: str,
        spec_height: float | None = None,
    ) -> dict:
        """
        获取工艺使用统计

        参数:
        - auth (AuthSchema): 认证信息
        - start_date (str): 开始日期
        - end_date (str): 结束日期
        - spec_height (float | None): 毛高规格筛选

        返回:
        - dict: 使用统计结果
        """
        batch_list = await StatsBatchCRUD(auth).get_by_date_range(
            start_date=start_date, end_date=end_date, spec_height=spec_height
        )

        # 按工艺编号聚合
        process_usage: dict[str, dict] = {}
        for b in batch_list:
            code = b.process_code
            if not code:
                continue
            if code not in process_usage:
                process_usage[code] = {
                    "total_batches": 0,
                    "qualified_batches": 0,
                    "energy_sum": 0.0,
                    "output_sum": 0.0,
                }
            usage = process_usage[code]
            usage["total_batches"] += 1
            if b.quality_result == "合格":
                usage["qualified_batches"] += 1
            usage["energy_sum"] += float(b.unit_energy_weight or 0)
            usage["output_sum"] += float(b.total_output_weight or 0)

        items = []
        for code, usage in process_usage.items():
            process_obj = await ProcessProfileCRUD(auth).get_by_process_code(process_code=code)
            total = usage["total_batches"]
            qualified = usage["qualified_batches"]
            items.append(ProcessUsageItemSchema(
                process_code=code,
                process_name=process_obj.process_name if process_obj else None,
                total_batches=total,
                qualified_batches=qualified,
                qualified_rate=round(qualified / total * 100, 2) if total > 0 else 0.0,
                avg_unit_energy=round(usage["energy_sum"] / total, 6) if total > 0 else 0.0,
                total_output=round(usage["output_sum"], 6),
            ))

        items.sort(key=lambda x: x.total_batches, reverse=True)
        log.info(f"获取工艺使用统计成功: {start_date} ~ {end_date}")

        return ProcessUsageResponseSchema(
            start_date=start_date,
            end_date=end_date,
            spec_height=spec_height,
            items=items,
        ).model_dump()

    @classmethod
    async def get_energy_trend_service(
        cls,
        auth: AuthSchema,
        spec_height: float,
        granularity: str = "month",
        period: int = 12,
    ) -> dict:
        """
        获取能效趋势分析

        参数:
        - auth (AuthSchema): 认证信息
        - spec_height (float): 毛高规格
        - granularity (str): 统计粒度: day/week/month
        - period (int): 统计周期数

        返回:
        - dict: 趋势分析结果
        """
        stats_list = await StatsAggCRUD(auth).get_by_spec_and_period(
            spec_height=spec_height
        )

        # 限制返回的周期数
        limited_stats = stats_list[-period:] if len(stats_list) > period else stats_list

        items = []
        for s in limited_stats:
            items.append(EnergyTrendItemSchema(
                period=str(s.stat_month),
                avg_unit_energy=round(float(s.avg_unit_energy), 6),
                min_unit_energy=round(float(s.min_unit_energy), 6),
                max_unit_energy=round(float(s.max_unit_energy), 6),
                avg_efficiency=round(float(s.avg_efficiency), 6),
                total_batches=s.total_batches,
                total_output=round(float(s.total_output), 6),
            ))

        log.info(f"获取能效趋势分析成功: spec_height={spec_height}")

        return EnergyTrendResponseSchema(
            spec_height=spec_height,
            granularity=granularity,
            period=period,
            items=items,
        ).model_dump()
