from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import CustomException

from .schema import ProductionBatchConfirmSchema


_BATCH_SELECT = text(
    """
    SELECT
        b.id, b.tenant_id, b.tenant_name, b.batch_no,
        b.production_order_id, b.route_id, b.quantity, b.status,
        b.material_ready_at, b.actual_started_at, b.actual_finished_at,
        b.updated_time, b.version,
        po.production_order_no, po.quantity_unit,
        so.sales_order_no,
        c.customer_name,
        p.product_name,
        COALESCE(material.material_shortage_qty, 0) AS material_shortage_qty
    FROM public.xinlan_production_batch b
    LEFT JOIN public.xinlan_production_order po
      ON po.tenant_id = b.tenant_id AND po.id = b.production_order_id
    LEFT JOIN public.xinlan_sales_order_line sol
      ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
    LEFT JOIN public.xinlan_sales_order so
      ON so.tenant_id = sol.tenant_id AND so.id = sol.sales_order_id
    LEFT JOIN public.xinlan_customer c
      ON c.tenant_id = so.tenant_id AND c.id = so.customer_id
    LEFT JOIN public.xinlan_product p
      ON p.tenant_id = sol.tenant_id AND p.id = sol.product_id
    LEFT JOIN (
        SELECT tenant_id, batch_id,
               SUM(GREATEST(shortage_qty - received_qty, 0)) AS material_shortage_qty
        FROM public.xinlan_purchase_requirement
        GROUP BY tenant_id, batch_id
    ) material
      ON material.tenant_id = b.tenant_id AND material.batch_id = b.id
    WHERE b.tenant_id = :tenant_id
    """
)


def _as_dict(row) -> dict:
    return dict(row)


class ProductionBatchService:
    """提供生产批次确认页面所需的查询和状态确认能力。"""

    @staticmethod
    async def list_batches(
        session: AsyncSession,
        tenant_id: str,
        status: str | None = None,
        production_order_no: str | None = None,
    ) -> list[dict]:
        # PostgreSQL 无法从 NULL 参数推断类型；显式转换后，空筛选条件也能稳定执行。
        statement = str(_BATCH_SELECT) + " AND (CAST(:status AS VARCHAR) IS NULL OR b.status = CAST(:status AS VARCHAR))"
        statement += " AND (CAST(:production_order_no AS VARCHAR) IS NULL OR po.production_order_no ILIKE CAST(:production_order_no AS VARCHAR))"
        statement += " ORDER BY b.id"
        result = await session.execute(
            text(statement),
            {
                "tenant_id": tenant_id,
                "status": status,
                "production_order_no": f"%{production_order_no}%" if production_order_no else None,
            },
        )
        return [_as_dict(row) for row in result.mappings().all()]

    @classmethod
    async def get_batch(cls, session: AsyncSession, tenant_id: str, batch_id: int) -> dict | None:
        result = await session.execute(
            text(str(_BATCH_SELECT) + " AND b.id = :batch_id"),
            {"tenant_id": tenant_id, "batch_id": batch_id},
        )
        row = result.mappings().first()
        return _as_dict(row) if row else None

    @classmethod
    async def confirm_batch(
        cls,
        session: AsyncSession,
        tenant_id: str,
        batch_id: int,
        data: ProductionBatchConfirmSchema,
        user_id: int | None,
    ) -> dict:
        batch = await cls.get_batch(session, tenant_id, batch_id)
        if batch is None:
            raise CustomException(msg="生产批次不存在", status_code=404)
        if batch["status"] != "MATERIAL_WAIT":
            raise CustomException(
                msg=f"当前批次状态为 {batch['status']}，只有待备料批次可以确认",
                status_code=400,
            )
        if batch["material_shortage_qty"] > 0:
            raise CustomException(
                msg=f"当前批次仍缺料 {batch['material_shortage_qty']}，备料完成后才能确认",
                status_code=400,
            )

        # 当前表没有 confirmed_at/confirmed_by，使用已有审计字段保存确认结果。
        # READY 是数据库约束允许的“已齐料/可进入排产”状态，确认后由排产模块继续处理。
        result = await session.execute(
            text(
                """
                UPDATE public.xinlan_production_batch
                SET status = 'READY',
                    updated_time = :updated_time,
                    updated_id = :updated_id,
                    version = COALESCE(version, 0) + 1
                WHERE tenant_id = :tenant_id
                  AND id = :batch_id
                  AND status = 'MATERIAL_WAIT'
                RETURNING id
                """
            ),
            {
                "tenant_id": tenant_id,
                "batch_id": batch_id,
                "updated_time": datetime.now(timezone.utc),
                "updated_id": user_id,
            },
        )
        if result.scalar_one_or_none() is None:
            raise CustomException(msg="批次状态已变化，请刷新后重试", status_code=409)
        await session.flush()
        updated = await cls.get_batch(session, tenant_id, batch_id)
        return {"batch": updated, "next_step": "进入计划排产生成正式排产链路"}
