from datetime import datetime, timedelta

from app.api.v1.module_system.auth.schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.logger import log
from app.plugin.module_process.crud import ProcessProfileCRUD

from .crud import BatchEfficiencyCRUD, RecommendCRUD
from .schema import (
    CompareItemSchema,
    CompareRequestSchema,
    CompareResponseSchema,
    RecommendItemSchema,
    RecommendMetricsSchema,
    RecommendParamsSchema,
    RecommendResponseSchema,
    RecommendScoresSchema,
)


class RecommendService:
    """工艺推荐服务层"""

    # 评分权重(可从cfg_system_param表读取)
    ENERGY_WEIGHT = 0.6
    EFFICIENCY_WEIGHT = 0.4

    @classmethod
    async def get_optimal_recommendation_service(
        cls,
        auth: AuthSchema,
        spec_height: float,
        spec_weight: float | None = None,
        top_n: int = 3,
    ) -> dict:
        """
        获取最优工艺推荐

        参数:
        - auth (AuthSchema): 认证信息
        - spec_height (float): 毛高规格(mm)
        - spec_weight (float | None): 克重规格
        - top_n (int): 返回数量

        返回:
        - dict: 推荐结果
        """
        # 1. 获取该规格的合格批次能效数据
        efficiency_list = await BatchEfficiencyCRUD(auth).get_qualified_by_spec(
            spec_height=spec_height, spec_weight=spec_weight
        )

        if not efficiency_list:
            return RecommendResponseSchema(
                spec_height=spec_height,
                spec_weight=spec_weight,
                recommendations=[],
            ).model_dump()

        # 2. 按工艺编号聚合统计
        process_stats: dict[str, dict] = {}
        for item in efficiency_list:
            code = item.process_code
            if not code:
                continue
            if code not in process_stats:
                process_stats[code] = {
                    "total_energy_sum": 0.0,
                    "total_efficiency_sum": 0.0,
                    "count": 0,
                    "energy_scores": [],
                    "efficiency_scores": [],
                }
            stats = process_stats[code]
            stats["total_energy_sum"] += float(item.unit_energy_weight or 0)
            stats["total_efficiency_sum"] += float(item.production_efficiency or 0)
            stats["count"] += 1
            if item.energy_score is not None:
                stats["energy_scores"].append(float(item.energy_score))
            if item.efficiency_score is not None:
                stats["efficiency_scores"].append(float(item.efficiency_score))

        # 3. 计算各工艺平均指标和综合得分
        scored_processes = []
        for code, stats in process_stats.items():
            count = stats["count"]
            avg_energy = stats["total_energy_sum"] / count
            avg_efficiency = stats["total_efficiency_sum"] / count

            avg_energy_score = (
                sum(stats["energy_scores"]) / len(stats["energy_scores"])
                if stats["energy_scores"]
                else 50.0
            )
            avg_efficiency_score = (
                sum(stats["efficiency_scores"]) / len(stats["efficiency_scores"])
                if stats["efficiency_scores"]
                else 50.0
            )
            total_score = (
                avg_energy_score * cls.ENERGY_WEIGHT
                + avg_efficiency_score * cls.EFFICIENCY_WEIGHT
            )

            scored_processes.append({
                "process_code": code,
                "avg_unit_energy": round(avg_energy, 6),
                "avg_efficiency": round(avg_efficiency, 6),
                "qualified_batches": count,
                "energy_score": round(avg_energy_score, 4),
                "efficiency_score": round(avg_efficiency_score, 4),
                "total_score": round(total_score, 4),
            })

        # 4. 按综合得分排序，取Top N
        scored_processes.sort(key=lambda x: x["total_score"], reverse=True)
        top_processes = scored_processes[:top_n]

        # 5. 获取工艺详细参数
        recommendations = []
        for rank, proc in enumerate(top_processes, 1):
            process_obj = await ProcessProfileCRUD(auth).get_by_process_code(
                process_code=proc["process_code"]
            )
            params = RecommendParamsSchema(
                ironing_temp=float(process_obj.ironing_temp) if process_obj and process_obj.ironing_temp else None,
                ironing_speed=float(process_obj.ironing_speed) if process_obj and process_obj.ironing_speed else None,
                brushing_temp=float(process_obj.brushing_temp) if process_obj and process_obj.brushing_temp else None,
                brushing_speed=float(process_obj.brushing_speed) if process_obj and process_obj.brushing_speed else None,
                brush_count=process_obj.brush_count if process_obj else None,
            )

            qualified_rate = 100.0  # 已筛选合格数据

            recommendations.append(RecommendItemSchema(
                rank=rank,
                process_code=proc["process_code"],
                process_name=process_obj.process_name if process_obj else None,
                params=params,
                metrics=RecommendMetricsSchema(
                    avg_unit_energy=proc["avg_unit_energy"],
                    avg_efficiency=proc["avg_efficiency"],
                    qualified_rate=qualified_rate,
                    qualified_batches=proc["qualified_batches"],
                ),
                scores=RecommendScoresSchema(
                    energy_score=proc["energy_score"],
                    efficiency_score=proc["efficiency_score"],
                    total_score=proc["total_score"],
                ),
            ))

            # 6. 保存推荐记录
            await RecommendCRUD(auth).create_recommendation(data={
                "spec_height": spec_height,
                "spec_weight": spec_weight,
                "recommend_rank": rank,
                "process_code": proc["process_code"],
                "avg_unit_energy": proc["avg_unit_energy"],
                "avg_efficiency": proc["avg_efficiency"],
                "qualified_batches": proc["qualified_batches"],
                "total_score": proc["total_score"],
                "recommend_time": datetime.now(),
                "valid_until": datetime.now() + timedelta(days=7),
            })

        log.info(f"获取最优工艺推荐成功: spec_height={spec_height}, 推荐{len(recommendations)}条")

        return RecommendResponseSchema(
            spec_height=spec_height,
            spec_weight=spec_weight,
            recommendations=recommendations,
        ).model_dump()

    @classmethod
    async def compare_processes_service(
        cls,
        auth: AuthSchema,
        data: CompareRequestSchema,
    ) -> dict:
        """
        工艺对比

        参数:
        - auth (AuthSchema): 认证信息
        - data (CompareRequestSchema): 对比请求

        返回:
        - dict: 对比结果
        """
        compare_items = []
        best_score = -1.0
        optimal_code = None

        for code in data.process_codes:
            process_obj = await ProcessProfileCRUD(auth).get_by_process_code(process_code=code)
            if not process_obj:
                raise CustomException(msg=f"工艺编号 {code} 不存在")

            params = RecommendParamsSchema(
                ironing_temp=float(process_obj.ironing_temp) if process_obj.ironing_temp else None,
                ironing_speed=float(process_obj.ironing_speed) if process_obj.ironing_speed else None,
                brushing_temp=float(process_obj.brushing_temp) if process_obj.brushing_temp else None,
                brushing_speed=float(process_obj.brushing_speed) if process_obj.brushing_speed else None,
                brush_count=process_obj.brush_count,
            )

            # 获取该工艺的能效数据
            efficiency_list = await BatchEfficiencyCRUD(auth).get_by_process_code(
                process_code=code
            )

            metrics = None
            scores = None
            if efficiency_list:
                count = len(efficiency_list)
                avg_energy = sum(float(e.unit_energy_weight or 0) for e in efficiency_list) / count
                avg_eff = sum(float(e.production_efficiency or 0) for e in efficiency_list) / count
                qualified_count = sum(1 for e in efficiency_list if e.quality_result == "合格")
                qualified_rate = (qualified_count / count * 100) if count > 0 else 0.0

                energy_scores = [float(e.energy_score) for e in efficiency_list if e.energy_score]
                eff_scores = [float(e.efficiency_score) for e in efficiency_list if e.efficiency_score]
                avg_e_score = sum(energy_scores) / len(energy_scores) if energy_scores else 50.0
                avg_eff_score = sum(eff_scores) / len(eff_scores) if eff_scores else 50.0
                total_score = avg_e_score * cls.ENERGY_WEIGHT + avg_eff_score * cls.EFFICIENCY_WEIGHT

                metrics = RecommendMetricsSchema(
                    avg_unit_energy=round(avg_energy, 6),
                    avg_efficiency=round(avg_eff, 6),
                    qualified_rate=round(qualified_rate, 2),
                    qualified_batches=qualified_count,
                )
                scores = RecommendScoresSchema(
                    energy_score=round(avg_e_score, 4),
                    efficiency_score=round(avg_eff_score, 4),
                    total_score=round(total_score, 4),
                )

                if total_score > best_score:
                    best_score = total_score
                    optimal_code = code

            compare_items.append(CompareItemSchema(
                process_code=code,
                process_name=process_obj.process_name,
                params=params,
                metrics=metrics,
                scores=scores,
                is_optimal=False,
            ))

        # 标记最优工艺
        for item in compare_items:
            if item.process_code == optimal_code:
                item.is_optimal = True

        log.info(f"工艺对比成功: {data.process_codes}")

        return CompareResponseSchema(
            compare_items=compare_items,
            optimal_process_code=optimal_code,
        ).model_dump()
