from app.api.v1.module_system.auth.schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.logger import log
from app.plugin.module_process.crud import ProcessProfileCRUD

from .crud import DashboardBatchCRUD, DashboardStatsCRUD
from .schema import (
    EfficiencyDashboardSchema,
    EfficiencySummarySchema,
    RadarDataSchema,
    RadarDimensionSchema,
    TopProcessSchema,
    TrendItemSchema,
)


class DashboardService:
    """可视化看板服务层"""

    ENERGY_WEIGHT = 0.6
    EFFICIENCY_WEIGHT = 0.4

    @classmethod
    async def get_efficiency_dashboard_service(
        cls,
        auth: AuthSchema,
        spec_height: float | None = None,
        date_range: str = "30d",
    ) -> dict:
        """
        获取能效看板数据

        参数:
        - auth (AuthSchema): 认证信息
        - spec_height (float | None): 毛高规格筛选
        - date_range (str): 日期范围: 7d/30d/90d

        返回:
        - dict: 看板数据
        """
        # 1. 获取批次能效数据
        batch_list = await DashboardBatchCRUD(auth).get_by_spec(spec_height=spec_height)

        # 2. 计算汇总数据
        total_batches = len(batch_list)
        qualified_batches = sum(1 for b in batch_list if b.quality_result == "合格")
        avg_energy = (
            sum(float(b.unit_energy_weight or 0) for b in batch_list) / total_batches
            if total_batches > 0
            else 0.0
        )
        avg_eff = (
            sum(float(b.production_efficiency or 0) for b in batch_list) / total_batches
            if total_batches > 0
            else 0.0
        )
        qualified_rate = (
            qualified_batches / total_batches * 100 if total_batches > 0 else 0.0
        )

        summary = EfficiencySummarySchema(
            total_batches=total_batches,
            qualified_batches=qualified_batches,
            avg_unit_energy=round(avg_energy, 6),
            avg_efficiency=round(avg_eff, 6),
            qualified_rate=round(qualified_rate, 2),
        )

        # 3. 按工艺编号聚合，计算Top工艺
        process_agg: dict[str, dict] = {}
        for b in batch_list:
            code = b.process_code
            if not code:
                continue
            if code not in process_agg:
                process_agg[code] = {
                    "energy_sum": 0.0,
                    "eff_sum": 0.0,
                    "count": 0,
                    "e_scores": [],
                    "eff_scores": [],
                }
            agg = process_agg[code]
            agg["energy_sum"] += float(b.unit_energy_weight or 0)
            agg["eff_sum"] += float(b.production_efficiency or 0)
            agg["count"] += 1
            if b.energy_score:
                agg["e_scores"].append(float(b.energy_score))
            if b.efficiency_score:
                agg["eff_scores"].append(float(b.efficiency_score))

        top_processes = []
        for code, agg in process_agg.items():
            count = agg["count"]
            avg_e = agg["energy_sum"] / count
            avg_ef = agg["eff_sum"] / count
            e_score = sum(agg["e_scores"]) / len(agg["e_scores"]) if agg["e_scores"] else 50.0
            eff_score = (
                sum(agg["eff_scores"]) / len(agg["eff_scores"]) if agg["eff_scores"] else 50.0
            )
            total_score = e_score * cls.ENERGY_WEIGHT + eff_score * cls.EFFICIENCY_WEIGHT

            process_obj = await ProcessProfileCRUD(auth).get_by_process_code(process_code=code)
            top_processes.append(TopProcessSchema(
                rank=0,
                process_code=code,
                process_name=process_obj.process_name if process_obj else None,
                avg_unit_energy=round(avg_e, 6),
                avg_efficiency=round(avg_ef, 6),
                total_score=round(total_score, 4),
                batch_count=count,
            ))

        top_processes.sort(key=lambda x: x.total_score, reverse=True)
        for i, p in enumerate(top_processes[:10], 1):
            p.rank = i

        # 4. 获取趋势数据(从聚合表)
        stats_list = await DashboardStatsCRUD(auth).get_stats_by_spec(spec_height=spec_height)
        trend = []
        for s in stats_list:
            trend.append(TrendItemSchema(
                date=str(s.stat_month),
                avg_unit_energy=round(float(s.avg_unit_energy), 6),
                avg_efficiency=round(float(s.avg_efficiency), 6),
                batch_count=s.total_batches,
            ))

        result = EfficiencyDashboardSchema(
            summary=summary,
            top_processes=top_processes[:10],
            trend=trend,
        )
        log.info("获取能效看板数据成功")
        return result.model_dump()

    @classmethod
    async def get_radar_data_service(
        cls, auth: AuthSchema, process_code: str
    ) -> dict:
        """
        获取雷达图数据

        参数:
        - auth (AuthSchema): 认证信息
        - process_code (str): 工艺编号

        返回:
        - dict: 雷达图数据
        """
        process_obj = await ProcessProfileCRUD(auth).get_by_process_code(
            process_code=process_code
        )
        if not process_obj:
            raise CustomException(msg=f"工艺编号 {process_code} 不存在")

        # 获取该工艺的能效数据
        from app.plugin.module_recommend.crud import BatchEfficiencyCRUD

        efficiency_list = await BatchEfficiencyCRUD(auth).get_by_process_code(
            process_code=process_code
        )

        if efficiency_list:
            count = len(efficiency_list)
            qualified_count = sum(1 for e in efficiency_list if e.quality_result == "合格")
            qualified_rate = qualified_count / count * 100 if count > 0 else 0.0

            energy_scores = [float(e.energy_score) for e in efficiency_list if e.energy_score]
            eff_scores = [float(e.efficiency_score) for e in efficiency_list if e.efficiency_score]
            e_score = sum(energy_scores) / len(energy_scores) if energy_scores else 50.0
            eff_score = sum(eff_scores) / len(eff_scores) if eff_scores else 50.0
        else:
            e_score = 50.0
            eff_score = 50.0
            qualified_rate = 0.0

        # 行业基准(可从配置表读取)
        benchmark_energy = 60.0
        benchmark_efficiency = 60.0
        benchmark_quality = 70.0
        benchmark_stability = 65.0
        benchmark_cost = 55.0

        # 稳定性得分: 基于批次数量和得分方差
        stability_score = min(100, len(efficiency_list) * 5) if efficiency_list else 0.0

        dimensions = [
            RadarDimensionSchema(dimension="能耗", value=round(e_score, 2), benchmark=benchmark_energy),
            RadarDimensionSchema(dimension="效率", value=round(eff_score, 2), benchmark=benchmark_efficiency),
            RadarDimensionSchema(dimension="质量", value=round(qualified_rate, 2), benchmark=benchmark_quality),
            RadarDimensionSchema(dimension="稳定性", value=round(stability_score, 2), benchmark=benchmark_stability),
            RadarDimensionSchema(
                dimension="成本",
                value=round(e_score * 0.7 + eff_score * 0.3, 2),
                benchmark=benchmark_cost,
            ),
        ]

        result = RadarDataSchema(
            process_code=process_code,
            process_name=process_obj.process_name,
            dimensions=dimensions,
        )
        log.info(f"获取雷达图数据成功: {process_code}")
        return result.model_dump()
