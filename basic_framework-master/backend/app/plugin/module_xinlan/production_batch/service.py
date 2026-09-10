import json
from datetime import datetime, timezone
from decimal import Decimal
import json

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import CustomException

from app.plugin.module_xinlan.schedule.schema import ScheduleGenerateSchema
from app.plugin.module_xinlan.schedule.service import ScheduleService

from .schema import (
    ProductionBatchConfirmSchema,
    ProductionBatchDraftSchema,
    ProductionBatchPlanSchema,
)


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
      -- 已取消订单保留在数据库中作审计，但不属于当前可确认、可排产的批次。
      AND po.status <> 'CANCELLED'
      AND sol.status <> 'CANCELLED'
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

    @staticmethod
    async def get_order_context(
        session: AsyncSession, tenant_id: str, production_order_no: str
    ) -> dict | None:
        """返回生产批次确认页面需要的真实批次、建议和历史数据。"""
        batches_result = await session.execute(
            text(str(_BATCH_SELECT) + " AND po.production_order_no = :production_order_no ORDER BY b.id"),
            {"tenant_id": tenant_id, "production_order_no": production_order_no},
        )
        batches = [_as_dict(row) for row in batches_result.mappings().all()]
        if not batches:
            return None

        order_id = batches[0]["production_order_id"]
        route_id = batches[0]["route_id"]
        split_result = await session.execute(
            text(
                """
                SELECT p.id, p.proposal_no, p.total_quantity, p.split_count,
                       p.score, p.risk_level, p.status, p.confirmed_reason,
                       i.split_seq, i.quantity, i.expected_finish_at, i.status AS item_status
                FROM public.xinlan_split_proposal p
                LEFT JOIN public.xinlan_split_proposal_item i
                  ON i.tenant_id = p.tenant_id AND i.split_proposal_id = p.id
                WHERE p.tenant_id = :tenant_id AND p.production_order_id = :order_id
                ORDER BY p.id, i.split_seq
                """
            ),
            {"tenant_id": tenant_id, "order_id": order_id},
        )
        split_rows = [_as_dict(row) for row in split_result.mappings().all()]

        merge_result = await session.execute(
            text(
                """
                SELECT p.id, p.proposal_no, p.total_quantity, p.score, p.risk_level, p.status,
                       i.production_order_id AS member_production_order_id, i.quantity AS member_quantity,
                       member_order.production_order_no AS member_production_order_no,
                       member_batch.batch_no AS member_batch_no,
                       EXISTS (
                           SELECT 1 FROM public.xinlan_production_batch pending_batch
                           WHERE pending_batch.tenant_id = i.tenant_id
                             AND pending_batch.production_order_id = i.production_order_id
                             AND pending_batch.status = 'MATERIAL_WAIT'
                             AND pending_batch.quantity > 0
                       ) AS member_has_pending_batch
                FROM public.xinlan_merge_proposal p
                JOIN public.xinlan_merge_proposal_item i
                  ON i.tenant_id = p.tenant_id AND i.merge_proposal_id = p.id
                LEFT JOIN public.xinlan_production_order member_order
                  ON member_order.tenant_id = i.tenant_id AND member_order.id = i.production_order_id
                LEFT JOIN LATERAL (
                    SELECT b.batch_no
                    FROM public.xinlan_production_batch b
                    WHERE b.tenant_id = i.tenant_id AND b.production_order_id = i.production_order_id
                    ORDER BY CASE WHEN b.status = 'MATERIAL_WAIT' THEN 0 ELSE 1 END, b.id
                    LIMIT 1
                ) member_batch ON TRUE
                WHERE p.tenant_id = :tenant_id
                  AND p.status IN ('PROPOSED', 'DRAFT', 'ACCEPTED', 'CONFIRMED', 'PRECONFIRMED')
                  AND EXISTS (
                      SELECT 1 FROM public.xinlan_merge_proposal_item current_item
                      WHERE current_item.tenant_id = p.tenant_id
                        AND current_item.merge_proposal_id = p.id
                        AND current_item.production_order_id = :order_id
                  )
                  AND EXISTS (
                      SELECT 1 FROM public.xinlan_production_batch pending_member_batch
                      WHERE pending_member_batch.tenant_id = i.tenant_id
                        AND pending_member_batch.production_order_id = i.production_order_id
                        AND pending_member_batch.status = 'MATERIAL_WAIT'
                        AND pending_member_batch.quantity > 0
                  )
                ORDER BY p.id, i.production_order_id
                """
            ),
            {"tenant_id": tenant_id, "order_id": order_id},
        )
        merge_rows = [_as_dict(row) for row in merge_result.mappings().all()]

        history_result = await session.execute(
            text(
                """
                SELECT 'LOCK_EVENT' AS history_type, event_no AS history_no,
                       action AS action_type, reason_text, operated_by, operated_at
                FROM public.xinlan_schedule_lock_event
                WHERE tenant_id = :tenant_id AND batch_id IN (
                    SELECT id FROM public.xinlan_production_batch
                    WHERE tenant_id = :tenant_id AND production_order_id = :order_id
                )
                UNION ALL
                SELECT 'CHANGE_AUDIT' AS history_type, id::text AS history_no,
                       change_type AS action_type, reason_text, operated_by, operated_at
                FROM public.xinlan_schedule_change_audit
                WHERE tenant_id = :tenant_id AND task_id IN (
                    SELECT t.id FROM public.xinlan_schedule_task t
                    JOIN public.xinlan_production_batch b
                      ON b.tenant_id = t.tenant_id AND b.id = t.batch_id
                    WHERE t.tenant_id = :tenant_id AND b.production_order_id = :order_id
                )
                ORDER BY operated_at DESC
                """
            ),
            {"tenant_id": tenant_id, "order_id": order_id},
        )
        order_result = await session.execute(
            text(
                """
                SELECT po.id, po.production_order_no, po.quantity, po.quantity_unit,
                       po.status, po.confirmed_by, po.confirmed_at,
                       so.sales_order_no, so.order_date, so.promised_date, so.priority_level,
                       so.salesperson_name, so.delivery_mode,
                       sol.id AS sales_order_line_id, sol.line_no, sol.product_id,
                       sol.color_code, sol.quantity AS sales_order_quantity,
                       c.customer_code, c.customer_name,
                       p.product_code, p.product_name, p.specification,
                       p.default_color, p.standard_width, p.width_unit,
                       r.route_code, r.route_version, r.status AS route_status
                FROM public.xinlan_production_order po
                LEFT JOIN public.xinlan_sales_order_line sol
                  ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
                LEFT JOIN public.xinlan_sales_order so
                  ON so.tenant_id = sol.tenant_id AND so.id = sol.sales_order_id
                LEFT JOIN public.xinlan_customer c
                  ON c.tenant_id = so.tenant_id AND c.id = so.customer_id
                LEFT JOIN public.xinlan_product p
                  ON p.tenant_id = sol.tenant_id AND p.id = sol.product_id
                LEFT JOIN public.xinlan_process_route r
                  ON r.tenant_id = po.tenant_id AND r.id = :route_id
                WHERE po.tenant_id = :tenant_id AND po.id = :order_id
                """
            ),
            {"tenant_id": tenant_id, "order_id": order_id, "route_id": batches[0]["route_id"]},
        )
        order_row = order_result.mappings().first()

        # 生产订单绑定的是实际生效路线；没有绑定时，才退回当前批次上的路线信息。
        binding_result = await session.execute(
            text(
                """
                SELECT route_id, route_version, technical_owner_name, bound_at, status, remark
                FROM public.xinlan_production_order_process_binding
                WHERE tenant_id = :tenant_id AND production_order_id = :order_id AND status = 'ACTIVE'
                ORDER BY bound_at DESC, id DESC
                LIMIT 1
                """
            ),
            {"tenant_id": tenant_id, "order_id": order_id},
        )
        process_binding = binding_result.mappings().first()

        # 技术参数保存为产品和路线的组合，避免把某个产品的参数误用于另一条工艺路线。
        parameter_result = await session.execute(
            text(
                """
                SELECT p.warp_density, p.weft_density, p.dye_mode, p.color_standard,
                       p.preferred_loom_type, p.preparation_minutes, p.quality_requirement,
                       warp.material_code AS warp_material_code, warp.material_name AS warp_material_name,
                       weft.material_code AS weft_material_code, weft.material_name AS weft_material_name,
                       beam.beam_code, beam.specification AS beam_specification,
                       comb.comb_code, comb.specification AS comb_specification
                FROM public.xinlan_product_scheduling_parameter p
                LEFT JOIN public.xinlan_material warp
                  ON warp.tenant_id = p.tenant_id AND warp.id = p.warp_material_id
                LEFT JOIN public.xinlan_material weft
                  ON weft.tenant_id = p.tenant_id AND weft.id = p.weft_material_id
                LEFT JOIN public.xinlan_beam beam
                  ON beam.tenant_id = p.tenant_id AND beam.id = p.beam_id
                LEFT JOIN public.xinlan_comb comb
                  ON comb.tenant_id = p.tenant_id AND comb.id = p.comb_id
                WHERE p.tenant_id = :tenant_id AND p.product_id = :product_id
                  AND p.route_id = :route_id AND p.status = 'ACTIVE'
                ORDER BY p.effective_from DESC, p.id DESC
                LIMIT 1
                """
            ),
            {
                "tenant_id": tenant_id,
                "product_id": order_row["product_id"] if order_row else None,
                "route_id": route_id,
            },
        )
        scheduling_parameters = parameter_result.mappings().first()

        # 候选资源来自产品-工序-设备映射，再由设备所属车间反查车间名称。
        resource_result = await session.execute(
            text(
                """
                SELECT m.operation_id, m.resource_type, m.resource_code, m.mapping_type,
                       m.min_batch_qty, m.max_batch_qty, op.operation_code, op.operation_name,
                       machine.id AS machine_id, machine.machine_name, machine.machine_type,
                       machine.machine_model, machine.status AS machine_status,
                       workshop.id AS workshop_id, workshop.workshop_code, workshop.workshop_name
                FROM public.xinlan_product_resource_mapping m
                LEFT JOIN public.xinlan_operation op
                  ON op.tenant_id = m.tenant_id AND op.id = m.operation_id
                LEFT JOIN public.xinlan_machine machine
                  ON machine.tenant_id = m.tenant_id AND machine.machine_code = m.resource_code
                LEFT JOIN public.xinlan_workshop workshop
                  ON workshop.tenant_id = machine.tenant_id AND workshop.id = machine.workshop_id
                WHERE m.tenant_id = :tenant_id AND m.product_id = :product_id AND m.status = 'ACTIVE'
                ORDER BY m.operation_id, m.id
                """
            ),
            {"tenant_id": tenant_id, "product_id": order_row["product_id"] if order_row else None},
        )
        resource_candidates = [_as_dict(row) for row in resource_result.mappings().all()]

        # 一个订单可能同时出现在草稿和已确认计划中，页面优先显示已确认计划汇总。
        task_result = await session.execute(
            text(
                """
                SELECT plan.id AS plan_id, plan.plan_no, plan.plan_name, plan.status AS plan_status,
                       plan.created_id, plan.generated_at,
                       COUNT(task.id) AS task_count,
                       MIN(task.start_at) AS first_start_at, MAX(task.end_at) AS last_end_at,
                       ARRAY_AGG(DISTINCT task.batch_id) AS batch_ids
                FROM public.xinlan_schedule_plan plan
                JOIN public.xinlan_schedule_task task
                  ON task.tenant_id = plan.tenant_id AND task.plan_id = plan.id
                JOIN public.xinlan_production_batch batch
                  ON batch.tenant_id = task.tenant_id AND batch.id = task.batch_id
                WHERE plan.tenant_id = :tenant_id AND batch.production_order_id = :order_id
                GROUP BY plan.id, plan.plan_no, plan.plan_name, plan.status, plan.generated_at
                ORDER BY CASE WHEN plan.status = 'CONFIRMED' THEN 0 ELSE 1 END,
                         plan.generated_at DESC, plan.id DESC
                """
            ),
            {"tenant_id": tenant_id, "order_id": order_id},
        )
        task_plan_summary = [_as_dict(row) for row in task_result.mappings().all()]

        # 工艺卡由当前生产批次使用的路线和工序组成，页面不再依赖原型内置的模拟工艺。
        operation_result = await session.execute(
            text(
                """
                SELECT o.id AS operation_id, o.seq_no, op.operation_code,
                       op.operation_name, o.duration_mode,
                       o.standard_qty, o.quantity_unit, o.standard_minutes,
                       o.setup_minutes, o.changeover_minutes, o.min_transfer_minutes,
                       o.resource_type, o.can_outsource, o.status
                FROM public.xinlan_process_operation o
                -- 工序编码和名称存储在工艺字典表，步骤表只保存 operation_id。
                LEFT JOIN public.xinlan_operation op
                  ON op.tenant_id = o.tenant_id AND op.id = o.operation_id
                WHERE o.tenant_id = :tenant_id AND o.route_id = :route_id
                ORDER BY o.seq_no, o.id
                """
            ),
            {"tenant_id": tenant_id, "route_id": route_id},
        )
        operations = [_as_dict(row) for row in operation_result.mappings().all()]
        capacity_result = await session.execute(
            text(
                """
                SELECT MIN(max_batch_qty) AS max_batch_qty
                FROM public.xinlan_product_resource_mapping
                WHERE tenant_id = :tenant_id AND product_id = :product_id
                  AND status = 'ACTIVE' AND max_batch_qty > 0
                """
            ),
            {"tenant_id": tenant_id, "product_id": order_row["product_id"] if order_row else None},
        )
        max_batch_qty = capacity_result.scalar_one_or_none()
        schedule_chain_history = []
        order_quantity = Decimal(str(order_row["quantity"] or 0)) if order_row else Decimal("0")
        capacity_value = Decimal(str(max_batch_qty)) if max_batch_qty else Decimal("0")
        for round_no, plan_row in enumerate(reversed(task_plan_summary), start=1):
            batch_ids = {int(batch_id) for batch_id in (plan_row.get("batch_ids") or [])}
            plan_batches = [row for row in batches if int(row["id"]) in batch_ids]
            if not plan_batches:
                continue
            generated_quantity = sum(
                (Decimal(str(row["quantity"] or 0)) for row in plan_batches),
                Decimal("0"),
            )
            schedule_chain_history.append(
                {
                    "round": round_no,
                    "id": plan_row["plan_no"],
                    "status": "有效",
                    "confirmedBy": f"用户 #{plan_row['created_id']}" if plan_row.get("created_id") else "系统",
                    "confirmedAt": plan_row["generated_at"],
                    "rawBefore": order_quantity,
                    "requestedQty": generated_quantity,
                    "lockedQty": generated_quantity,
                    "unplannedAfter": max(order_quantity - generated_quantity, Decimal("0")),
                    "poolAdded": Decimal("0"),
                    "capacity": capacity_value,
                    "selection": "split",
                    "batches": [
                        {
                            "no": row["batch_no"],
                            "qty": row["quantity"],
                            "status": "已生成链路",
                            "chainId": plan_row["plan_no"],
                        }
                        for row in plan_batches
                    ],
                    "events": [],
                }
            )

        tail_batches = [
            row for row in batches
            if row["quantity"] is not None and row["quantity"] < Decimal("500")
        ]
        quantity_summary = {
            "order_quantity": order_row["quantity"] if order_row else None,
            "batch_quantity": sum((row["quantity"] for row in batches), Decimal("0")),
            "batch_count": len(batches),
            "material_shortage_qty": sum(
                (row["material_shortage_qty"] for row in batches), Decimal("0")
            ),
            "confirmed_batch_count": sum(row["status"] in ("READY", "SCHEDULED") for row in batches),
            "pending_batch_count": sum(row["status"] == "MATERIAL_WAIT" for row in batches),
        }

        return {
            "production_order_no": production_order_no,
            "production_order_id": order_id,
            "production_order": _as_dict(order_row) if order_row else None,
            "sales_order": {
                key: order_row[key]
                for key in (
                    "sales_order_no", "order_date", "promised_date", "priority_level",
                    "salesperson_name", "delivery_mode",
                )
            } if order_row else None,
            "customer": {
                key: order_row[key] for key in ("customer_code", "customer_name")
            } if order_row else None,
            "product": {
                key: order_row[key]
                for key in ("product_id", "product_code", "product_name", "specification", "default_color", "standard_width", "width_unit")
            } if order_row else None,
            "order_detail": {
                key: order_row[key]
                for key in ("sales_order_line_id", "line_no", "color_code", "sales_order_quantity", "quantity_unit")
            } if order_row else None,
            "process_card": {
                "route_id": route_id,
                "route_code": order_row["route_code"] if order_row else None,
                "route_version": order_row["route_version"] if order_row else None,
                "route_status": order_row["route_status"] if order_row else None,
                "operations": operations,
            },
            "batch_capacity": max_batch_qty,
            "process_binding": _as_dict(process_binding) if process_binding else None,
            "scheduling_parameters": _as_dict(scheduling_parameters) if scheduling_parameters else None,
            "resource_candidates": resource_candidates,
            "task_plan_summary": task_plan_summary,
            "schedule_chain_history": schedule_chain_history,
            "batches": batches,
            "split_proposals": split_rows,
            "merge_proposals": merge_rows,
            "tail_batches": tail_batches,
            "quantity_summary": quantity_summary,
            "history": [_as_dict(row) for row in history_result.mappings().all()],
        }

    @classmethod
    async def generate_split_merge_proposals(
        cls, session: AsyncSession, tenant_id: str, production_order_no: str, user_id: int | None,
    ) -> dict:
        """按产品资源映射的批量上限生成可审阅的拆分建议，重复调用不重复落库。"""
        context = await cls.get_order_context(session, tenant_id, production_order_no)
        if context is None:
            raise CustomException(msg="生产订单不存在", status_code=404)

        order = context["production_order"] or {}
        product = context["product"] or {}
        proposal_no = f"SPLIT-{production_order_no}-AUTO"
        pending_batches = [
            row
            for row in context["batches"]
            if row["status"] in ("MATERIAL_WAIT", "UNPLANNED")
            and Decimal(str(row["quantity"] or 0)) > 0
        ]
        total_quantity = sum(
            (Decimal(str(row["quantity"] or 0)) for row in pending_batches),
            Decimal("0"),
        )
        if total_quantity <= 0:
            raise CustomException(msg="当前生产订单没有待确认数量", status_code=400)

        existing = await session.execute(
            text(
                """
                SELECT id, status FROM public.xinlan_split_proposal
                WHERE tenant_id = :tenant_id AND proposal_no = :proposal_no
                LIMIT 1
                """
            ),
            {"tenant_id": tenant_id, "proposal_no": proposal_no},
        )
        existing_row = existing.mappings().first()

        capacity_result = await session.execute(
            text(
                """
                SELECT MIN(max_batch_qty) AS max_batch_qty
                FROM public.xinlan_product_resource_mapping
                WHERE tenant_id = :tenant_id AND product_id = :product_id
                  AND status = 'ACTIVE' AND max_batch_qty > 0
                """
            ),
            {"tenant_id": tenant_id, "product_id": product.get("product_id")},
        )
        max_batch_qty = capacity_result.scalar_one_or_none()
        if max_batch_qty is None:
            raise CustomException(msg="产品未维护有效的单批上限，不能生成拆分建议", status_code=400)

        # 固定容量拆分采用“前批尽量装满、最后保留尾量”的确定性规则。
        # 不能把数据库中旧批次的偶数量重新当成拆缸建议，否则 1,800 / 1,200 会被错误显示为 900 + 900。
        quantities: list[Decimal] = []
        remaining = total_quantity
        while remaining > 0:
            quantity = min(remaining, Decimal(str(max_batch_qty)))
            quantities.append(quantity)
            remaining -= quantity

        if existing_row is not None and existing_row["status"] not in ("PROPOSED", "DRAFT"):
            return await cls.get_order_context(session, tenant_id, production_order_no)

        if existing_row is None:
            proposal_result = await session.execute(
                text(
                    """
                    INSERT INTO public.xinlan_split_proposal (
                        tenant_id, tenant_name, proposal_no, production_order_id,
                        total_quantity, split_count, score, risk_level, status, created_id
                    ) VALUES (
                        :tenant_id, :tenant_name, :proposal_no, :production_order_id,
                        :total_quantity, :split_count, 100, :risk_level, 'PROPOSED', :created_id
                    )
                    RETURNING id
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "tenant_name": order.get("tenant_name") or "默认租户",
                    "proposal_no": proposal_no,
                    "production_order_id": context["production_order_id"],
                    "total_quantity": total_quantity,
                    "split_count": len(quantities),
                    "risk_level": "LOW" if len(quantities) == 1 else "MEDIUM",
                    "created_id": user_id,
                },
            )
            proposal_id = proposal_result.scalar_one()
        else:
            proposal_id = existing_row["id"]
            await session.execute(
                text(
                    """
                    UPDATE public.xinlan_split_proposal
                    SET total_quantity = :total_quantity,
                        split_count = :split_count,
                        risk_level = :risk_level,
                        status = 'PROPOSED',
                        created_id = COALESCE(created_id, :created_id)
                    WHERE tenant_id = :tenant_id AND id = :proposal_id
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "proposal_id": proposal_id,
                    "total_quantity": total_quantity,
                    "split_count": len(quantities),
                    "risk_level": "LOW" if len(quantities) == 1 else "MEDIUM",
                    "created_id": user_id,
                },
            )
            await session.execute(
                text(
                    """
                    DELETE FROM public.xinlan_split_proposal_item
                    WHERE tenant_id = :tenant_id AND split_proposal_id = :proposal_id
                    """
                ),
                {"tenant_id": tenant_id, "proposal_id": proposal_id},
            )

        for sequence, quantity in enumerate(quantities, start=1):
            await session.execute(
                text(
                    """
                    INSERT INTO public.xinlan_split_proposal_item (
                        tenant_id, tenant_name, split_proposal_id, split_seq, quantity, status, created_id
                    ) VALUES (:tenant_id, :tenant_name, :proposal_id, :split_seq, :quantity, 'PROPOSED', :created_id)
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "tenant_name": order.get("tenant_name") or "默认租户",
                    "proposal_id": proposal_id,
                    "split_seq": sequence,
                    "quantity": quantity,
                    "created_id": user_id,
                },
            )
        await session.flush()
        return await cls.get_order_context(session, tenant_id, production_order_no)

    @classmethod
    async def save_split_merge_draft(
        cls,
        session: AsyncSession,
        tenant_id: str,
        production_order_no: str,
        data: ProductionBatchDraftSchema,
        user_id: int | None,
    ) -> dict:
        """保存当前拆合缸审阅结果，复用现有拆分方案及明细表。"""
        context = await cls.get_order_context(session, tenant_id, production_order_no)
        if context is None:
            raise CustomException(msg="生产订单不存在", status_code=404)

        quantities = [Decimal(str(quantity)) for quantity in data.quantities]
        if any(quantity <= 0 for quantity in quantities):
            raise CustomException(msg="拆缸数量必须全部大于 0", status_code=400)

        order = context["production_order"] or {}
        order_quantity = Decimal(str(order.get("quantity") or 0))
        confirmed_statuses = {"READY", "SCHEDULED", "COMPLETED"}
        confirmed_quantity = sum(
            (
                Decimal(str(row["quantity"] or 0))
                for row in context["batches"]
                if str(row["status"] or "").upper() in confirmed_statuses
            ),
            Decimal("0"),
        )
        available_quantity = max(Decimal("0"), order_quantity - confirmed_quantity)
        total_quantity = sum(quantities, Decimal("0"))
        if total_quantity > available_quantity:
            raise CustomException(
                msg=f"本次拆缸总量不能超过未排数量 {available_quantity.normalize()}",
                status_code=400,
            )
        if data.capacity is not None and any(quantity > data.capacity for quantity in quantities):
            raise CustomException(msg="拆缸数量不能超过当前单批容量", status_code=400)

        draft_meta = {
            "capacity": str(data.capacity) if data.capacity is not None else None,
            "selected_option": data.selected_option,
            "selected_candidate_code": data.selected_candidate_code,
        }
        # 现有表没有独立的草稿 JSON 字段，沿用已有确认说明字段保存草稿元数据；
        # 草稿转确认时该字段会被正式确认原因覆盖。
        draft_reason = f"DRAFT_META:{json.dumps(draft_meta, ensure_ascii=False, separators=(',', ':'))}"

        existing_result = await session.execute(
            text(
                """
                SELECT id
                FROM public.xinlan_split_proposal
                WHERE tenant_id = :tenant_id
                  AND production_order_id = :production_order_id
                  AND status = 'DRAFT'
                ORDER BY id DESC
                LIMIT 1
                """
            ),
            {"tenant_id": tenant_id, "production_order_id": context["production_order_id"]},
        )
        proposal_id = existing_result.scalar_one_or_none()

        if proposal_id is None:
            next_id_result = await session.execute(
                text("SELECT COALESCE(MAX(id), 0) + 1 FROM public.xinlan_split_proposal")
            )
            draft_proposal_no = f"SPLIT-DRAFT-{next_id_result.scalar_one()}"
            proposal_result = await session.execute(
                text(
                    """
                    INSERT INTO public.xinlan_split_proposal (
                        tenant_id, tenant_name, proposal_no, production_order_id,
                        total_quantity, split_count, score, risk_level, status,
                        confirmed_reason, created_id
                    ) VALUES (
                        :tenant_id, :tenant_name, :proposal_no, :production_order_id,
                        :total_quantity, :split_count, 100, :risk_level, 'DRAFT',
                        :confirmed_reason, :created_id
                    )
                    RETURNING id
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "tenant_name": order.get("tenant_name") or "默认租户",
                    "draft_proposal_no": draft_proposal_no,
                    "proposal_no": draft_proposal_no,
                    "production_order_id": context["production_order_id"],
                    "total_quantity": total_quantity,
                    "split_count": len(quantities),
                    "risk_level": "LOW" if len(quantities) == 1 else "MEDIUM",
                    "confirmed_reason": draft_reason,
                    "created_id": user_id,
                },
            )
            proposal_id = proposal_result.scalar_one()
        else:
            await session.execute(
                text(
                    """
                    UPDATE public.xinlan_split_proposal
                    SET total_quantity = :total_quantity,
                        split_count = :split_count,
                        risk_level = :risk_level,
                        status = 'DRAFT',
                        confirmed_reason = :confirmed_reason
                    WHERE tenant_id = :tenant_id AND id = :proposal_id
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "proposal_id": proposal_id,
                    "total_quantity": total_quantity,
                    "split_count": len(quantities),
                    "risk_level": "LOW" if len(quantities) == 1 else "MEDIUM",
                    "confirmed_reason": draft_reason,
                },
            )

        await session.execute(
            text(
                """
                DELETE FROM public.xinlan_split_proposal_item
                WHERE tenant_id = :tenant_id AND split_proposal_id = :proposal_id
                """
            ),
            {"tenant_id": tenant_id, "proposal_id": proposal_id},
        )
        for sequence, quantity in enumerate(quantities, start=1):
            await session.execute(
                text(
                    """
                    INSERT INTO public.xinlan_split_proposal_item (
                        tenant_id, tenant_name, split_proposal_id, split_seq,
                        quantity, status, created_id
                    ) VALUES (
                        :tenant_id, :tenant_name, :proposal_id, :split_seq,
                        :quantity, 'DRAFT', :created_id
                    )
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "tenant_name": order.get("tenant_name") or "默认租户",
                    "proposal_id": proposal_id,
                    "split_seq": sequence,
                    "quantity": quantity,
                    "created_id": user_id,
                },
            )
        await session.flush()
        return await cls.get_order_context(session, tenant_id, production_order_no)

    @staticmethod
    async def sync_orders(session: AsyncSession, tenant_id: str, source_system: str) -> dict:
        """当前没有 ERP/PLM 对接资料，先执行本地订单重载并返回真实数量。"""
        result = await session.execute(
            text(
                """
                SELECT COUNT(DISTINCT po.id) AS order_count, COUNT(b.id) AS batch_count
                FROM public.xinlan_production_order po
                LEFT JOIN public.xinlan_production_batch b
                  ON b.tenant_id = po.tenant_id
                 AND b.production_order_id = po.id
                 AND b.status <> 'CANCELLED'
                JOIN public.xinlan_sales_order_line sol
                  ON sol.tenant_id = po.tenant_id
                 AND sol.id = po.sales_order_line_id
                WHERE po.tenant_id = :tenant_id
                  AND po.status <> 'CANCELLED'
                  AND sol.status <> 'CANCELLED'
                """
            ),
            {"tenant_id": tenant_id},
        )
        row = result.mappings().one()
        return {
            "mode": "LOCAL_DATABASE",
            "source_system": source_system,
            "order_count": row["order_count"],
            "batch_count": row["batch_count"],
            "external_sync_pending": True,
            "message": "当前未配置 ERP/PLM 接口，本次同步为本地数据库重载。",
        }

    @classmethod
    async def confirm_split_merge(
        cls, session: AsyncSession, tenant_id: str, production_order_no: str,
        data: ProductionBatchConfirmSchema, user_id: int | None,
    ) -> dict:
        """确认当前订单关联的拆分/合缸建议，并将无物料缺口批次置为可建链。"""
        context = await cls.get_order_context(session, tenant_id, production_order_no)
        if context is None:
            raise CustomException(msg="生产订单不存在", status_code=404)
        now = datetime.now(timezone.utc)
        await session.execute(
            text(
                """
                UPDATE public.xinlan_split_proposal
                SET status = 'CONFIRMED', confirmed_reason = :reason
                WHERE tenant_id = :tenant_id AND production_order_id = :order_id
                  AND status IN ('PROPOSED', 'DRAFT')
                """
            ),
            {"tenant_id": tenant_id, "order_id": context["production_order_id"], "reason": data.reason},
        )
        await session.execute(
            text(
                """
                UPDATE public.xinlan_merge_proposal
                -- 合缸方案表的状态约束使用 ACCEPTED 表示业务确认。
                SET status = 'ACCEPTED', confirmed_reason = :reason
                WHERE tenant_id = :tenant_id AND id IN (
                    SELECT DISTINCT merge_proposal_id
                    FROM public.xinlan_merge_proposal_item
                    WHERE tenant_id = :tenant_id AND production_order_id = :order_id
                ) AND status IN ('PROPOSED', 'DRAFT')
                """
            ),
            {"tenant_id": tenant_id, "order_id": context["production_order_id"], "reason": data.reason},
        )
        await session.execute(
            text(
                """
                UPDATE public.xinlan_production_order
                SET status = CASE WHEN status = 'DRAFT' THEN 'CONFIRMED' ELSE status END,
                    confirmed_by = :user_id, confirmed_at = :now,
                    updated_id = :user_id, updated_time = :now,
                    version = COALESCE(version, 0) + 1
                WHERE tenant_id = :tenant_id AND id = :order_id
                """
            ),
            {"tenant_id": tenant_id, "order_id": context["production_order_id"], "user_id": user_id, "now": now},
        )
        # 高保真流程中，确认拆合缸后才允许生成链路；READY 仅表示批次已具备建链条件，
        # 不代表已经排产或锁定。存在物料缺口的批次继续保持 MATERIAL_WAIT。
        await session.execute(
            text(
                """
                UPDATE public.xinlan_production_batch AS b
                SET status = 'READY', material_ready_at = COALESCE(b.material_ready_at, :now),
                    updated_id = :user_id, updated_time = :now,
                    version = COALESCE(b.version, 0) + 1
                WHERE b.tenant_id = :tenant_id AND b.production_order_id = :order_id
                  AND b.status = 'MATERIAL_WAIT'
                  AND COALESCE((
                    SELECT SUM(GREATEST(i.shortage_qty - i.received_qty, 0))
                    FROM public.xinlan_purchase_requirement i
                    WHERE i.tenant_id = b.tenant_id AND i.batch_id = b.id
                  ), 0) <= 0
                """
            ),
            {"tenant_id": tenant_id, "order_id": context["production_order_id"], "user_id": user_id, "now": now},
        )
        await session.flush()
        return await cls.get_order_context(session, tenant_id, production_order_no)

    @classmethod
    async def generate_schedule_chain(
        cls, session: AsyncSession, tenant_id: str, production_order_no: str,
        data: ProductionBatchPlanSchema, user_id: int | None,
    ) -> dict:
        """生成并持久化订单排产链路，同时推进批次状态和审计历史。"""
        context = await cls.get_order_context(session, tenant_id, production_order_no)
        if context is None:
            raise CustomException(msg="生产订单不存在", status_code=404)
        pending = [row for row in context["batches"] if row["status"] == "MATERIAL_WAIT"]
        if pending:
            pending_qty = sum((Decimal(str(row["quantity"] or 0)) for row in pending), Decimal("0"))
            raise CustomException(
                msg=f"仍有 {pending_qty:g} 米批次待齐套，不能生成排产链路",
                status_code=400,
            )

        eligible_batches = [
            row for row in context["batches"]
            if row["status"] in ("READY", "SCHEDULED") and Decimal(str(row["quantity"] or 0)) > 0
        ]
        if not eligible_batches:
            raise CustomException(msg="当前生产订单没有可生成链路的批次", status_code=400)

        existing_plan = next(
            (
                row for row in context.get("task_plan_summary", [])
                if row["plan_status"] in ("TRIAL", "CONFIRMED")
                and {
                    int(batch_id) for batch_id in (row.get("batch_ids") or [])
                }.issuperset(int(batch["id"]) for batch in eligible_batches)
            ),
            None,
        )
        if existing_plan:
            existing_plans = await ScheduleService.list_plans(
                session, tenant_id, plan_id=int(existing_plan["plan_id"])
            )
            if existing_plans:
                return {
                    "production_order_no": production_order_no,
                    "plan": existing_plans[0],
                    "context": await cls.get_order_context(session, tenant_id, production_order_no),
                }

        plan = await ScheduleService.generate_plan(
            session,
            tenant_id,
            ScheduleGenerateSchema(plan_name=data.plan_name, production_order_no=production_order_no),
            user_id,
        )
        task_rows = plan.get("tasks") or []
        task_batch_ids = {int(task["batch_id"]) for task in task_rows if task.get("batch_id") is not None}
        eligible_batch_ids = {int(batch["id"]) for batch in eligible_batches}
        missing_batch_ids = eligible_batch_ids - task_batch_ids
        if missing_batch_ids:
            missing_nos = [
                row["batch_no"] for row in eligible_batches if int(row["id"]) in missing_batch_ids
            ]
            raise CustomException(
                msg=f"批次 {', '.join(missing_nos)} 未生成完整工艺任务，排产链路未保存",
                status_code=400,
            )

        now = datetime.now(timezone.utc)
        await session.execute(
            text(
                """
                UPDATE public.xinlan_production_batch
                SET status = CASE WHEN status = 'COMPLETED' THEN status ELSE 'SCHEDULED' END,
                    updated_time = :now,
                    updated_id = :user_id,
                    version = COALESCE(version, 0) + 1
                WHERE tenant_id = :tenant_id
                  AND id = ANY(CAST(:batch_ids AS BIGINT[]))
                """
            ),
            {
                "tenant_id": tenant_id,
                "batch_ids": list(task_batch_ids),
                "user_id": user_id,
                "now": now,
            },
        )

        for task in task_rows:
            await session.execute(
                text(
                    """
                    INSERT INTO public.xinlan_schedule_change_audit (
                        tenant_id, tenant_name, plan_id, task_id, change_type,
                        before_json, after_json, reason_text, operated_by,
                        operated_at, created_time
                    ) VALUES (
                        :tenant_id, :tenant_name, :plan_id, :task_id, 'CHAIN_GENERATED',
                        CAST(:before_json AS JSONB), CAST(:after_json AS JSONB),
                        :reason_text, :operated_by, :operated_at, :created_time
                    )
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "tenant_name": context["batches"][0].get("tenant_name") or "默认租户",
                    "plan_id": int(plan["id"]),
                    "task_id": int(task["id"]),
                    "before_json": json.dumps({"batch_status": "READY"}, ensure_ascii=False),
                    "after_json": json.dumps(
                        {
                            "batch_status": "SCHEDULED",
                            "plan_no": plan["plan_no"],
                            "task_no": task["task_no"],
                            "start_at": task["start_at"].isoformat() if task.get("start_at") else None,
                            "end_at": task["end_at"].isoformat() if task.get("end_at") else None,
                        },
                        ensure_ascii=False,
                    ),
                    "reason_text": data.reason or "生产批次确认后生成排产链路",
                    "operated_by": user_id,
                    "operated_at": now,
                    "created_time": now,
                },
            )
        await session.flush()
        return {
            "production_order_no": production_order_no,
            "plan": plan,
            "context": await cls.get_order_context(session, tenant_id, production_order_no),
        }

    @classmethod
    async def confirm_order(
        cls,
        session: AsyncSession,
        tenant_id: str,
        production_order_no: str,
        data: ProductionBatchConfirmSchema,
        user_id: int | None,
    ) -> dict:
        """一次性确认同一生产订单下所有待备料批次，避免页面只确认一条。"""
        context = await cls.get_order_context(session, tenant_id, production_order_no)
        if context is None:
            raise CustomException(msg="生产订单不存在", status_code=404)
        pending = [row for row in context["batches"] if row["status"] == "MATERIAL_WAIT"]
        if not pending:
            raise CustomException(msg="当前生产订单没有待确认批次", status_code=400)
        blocked = [row for row in pending if row["material_shortage_qty"] > 0]
        if blocked:
            raise CustomException(msg="当前生产订单仍存在物料缺口，备料完成后才能确认", status_code=400)

        result = await session.execute(
            text(
                """
                UPDATE public.xinlan_production_batch
                SET status = 'READY', updated_time = :updated_time,
                    updated_id = :updated_id, version = COALESCE(version, 0) + 1
                WHERE tenant_id = :tenant_id AND production_order_id = :production_order_id
                  AND status = 'MATERIAL_WAIT'
                RETURNING id
                """
            ),
            {
                "tenant_id": tenant_id,
                "production_order_id": context["production_order_id"],
                "updated_time": datetime.now(timezone.utc),
                "updated_id": user_id,
            },
        )
        confirmed_ids = list(result.scalars().all())
        if not confirmed_ids:
            raise CustomException(msg="批次状态已变化，请刷新后重试", status_code=409)
        await session.flush()
        return {
            "production_order_no": production_order_no,
            "confirmed_batch_ids": confirmed_ids,
            "reason": data.reason,
            "context": await cls.get_order_context(session, tenant_id, production_order_no),
        }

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
