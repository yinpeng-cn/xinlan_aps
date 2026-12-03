import json
from collections import defaultdict, deque
from datetime import datetime, timezone
from decimal import Decimal
import re
from time import perf_counter
from uuid import uuid4

from loguru import logger

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import CustomException
from app.utils.system_param_util import get_json_param

from app.plugin.module_xinlan.schedule.schema import ScheduleConfirmSchema, ScheduleGenerateSchema
from app.plugin.module_xinlan.schedule.service import ScheduleService
from app.plugin.module_xinlan.schedule.model import SchedulePlanModel, ScheduleSnapshotModel

from .schema import (
    ProductionBatchConfirmSchema,
    ProductionBatchPlanSchema,
    ProductionBatchWithdrawSchema,
)
from .quantity_budget import assert_order_budget
from .order_card import ORDER_CARD_SELECT
from .history_projection import project_contexts
from .batch_capacity import apply_batch_capacities
from .production_stage import load_mes_order_facts, load_production_stage_facts


_BATCH_SELECT = text(
    """
    SELECT
        b.id, b.tenant_id, b.tenant_name, b.batch_no, b.source_plan_no,
        b.production_order_id, b.route_id, b.quantity, b.status,
        b.material_ready_at, b.actual_started_at, b.actual_finished_at,
        b.updated_time, b.version,
        po.production_order_no, po.quantity_unit, po.planning_due_date,
        so.sales_order_no,
        c.customer_name,
        p.product_name,
        COALESCE(material.material_shortage_qty, 0) AS material_shortage_qty,
        -- 批次当前存活方案：确认页的链路编号必须跟着最新未作废方案走，
        -- 不能停留在审计快照里那个已被撤销的 plan_id 上。
        (
            SELECT latest.plan_id
            FROM (
                SELECT t.plan_id, pl.generated_at
                FROM public.xinlan_schedule_task t
                JOIN public.xinlan_schedule_plan pl
                  ON pl.tenant_id = :tenant_id AND pl.id = t.plan_id
                WHERE t.batch_id = b.id
                  AND t.status NOT IN ('CANCELLED', 'CANCELED')
                  AND pl.status NOT IN ('CANCELLED', 'CANCELED')
                ORDER BY pl.generated_at DESC NULLS LAST, pl.id DESC
                LIMIT 1
            ) latest
        ) AS live_plan_id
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
        WHERE tenant_id = :tenant_id
        GROUP BY tenant_id, batch_id
    ) material
      ON material.tenant_id = b.tenant_id AND material.batch_id = b.id
    WHERE b.tenant_id = :tenant_id
      -- 已取消订单保留在数据库中作审计，但不属于当前可确认、可排产的批次。
      AND po.status <> 'CANCELLED'
      AND sol.status <> 'CANCELLED'
    """
)


def _withdraw_task_scope(task_rows, linked_batch_ids):
    """Collect all tasks for linked batches, including the other legs of a shared dye run."""
    tasks_by_batch = defaultdict(set)
    batches_by_task = defaultdict(set)
    for row in task_rows:
        if row["batch_id"] is not None:
            tasks_by_batch[row["batch_id"]].add(row["task_id"])
            batches_by_task[row["task_id"]].add(row["batch_id"])
    batches = set(linked_batch_ids)
    tasks = set()
    pending = deque(batches)
    while pending:
        for task_id in tasks_by_batch[pending.popleft()] - tasks:
            tasks.add(task_id)
            new_batches = batches_by_task[task_id] - batches
            batches.update(new_batches)
            pending.extend(new_batches)
    return sorted(tasks), batches


def _withdraw_block_reason(
    *,
    plan_status: str,
    active_plan_ids: set[int],
    plan_id: int,
    task_rows: list[dict],
    report_count: int,
    dispatch_count: int,
    expected_batch_ids: set[int],
    required_batch_ids: set[int],
    latest_audit_is_selected: bool,
) -> str | None:
    """Validate every task and member in the selected chain before restoring batches."""
    if not latest_audit_is_selected:
        return "该链路已有后续确认/撤回记录，不能撤回历史轮次"
    if plan_status not in {"TRIAL", "DRAFT", "CONFIRMED"}:
        return "当前方案状态不支持撤回"
    if active_plan_ids - {plan_id}:
        return "本轮批次在其他有效排产方案中仍有任务，不能撤回"
    active_tasks = task_rows
    if not active_tasks and required_batch_ids:
        return "指定方案没有可撤回的有效排产任务"
    covered_batch_ids: set[int] = set()
    for row in active_tasks:
        status = str(row.get("task_status") or "").upper()
        if status not in {"PLANNED", "PENDING", "SCHEDULED"}:
            return "方案包含已开始、已完成或状态未知的任务，不能撤回"
        if str(row.get("lock_state") or "").upper() not in {"LOCKED", "UNLOCKED"}:
            return "任务锁定状态未知，不能撤回"
        if row.get("batch_id") is None:
            return "方案包含未关联生产批次的任务，不能安全撤回"
        if row.get("production_order_id") is None:
            return "方案包含无法确认所属订单的任务，不能安全撤回"
        if row.get("actual_started_at") is not None or row.get("actual_finished_at") is not None:
            return "批次已有实际开工/完工记录，不能撤回"
        if str(row.get("batch_status") or "").upper() not in {"READY", "MATERIAL_WAIT", "SCHEDULED"}:
            return "批次状态已变化或已完成，不能撤回"
        if int(row["batch_id"]) not in expected_batch_ids:
            return "方案任务批次不属于指定确认快照，不能撤回"
        covered_batch_ids.add(int(row["batch_id"]))
    if not required_batch_ids.issubset(covered_batch_ids):
        return "本轮确认快照中的有效链路任务不完整，不能安全撤回"
    if report_count:
        return "方案已有有效生产报工，不能撤回"
    if dispatch_count:
        return "方案已有有效 MES 派发记录，必须先完成派发撤回/作废"
    return None


def _resolve_withdraw_snapshot_batch_ids(
    snapshot: dict,
    batch_id_by_no: dict[str, set[int]],
    existing_batch_ids: set[int],
) -> tuple[set[int], set[int]] | None:
    """Resolve a confirmation round to its snapshot batches and linked batches."""
    all_batch_ids: set[int] = set()
    linked_batch_ids: set[int] = set()
    linked_statuses = {"已生成链路", "已合缸"}
    for key in ("batches", "tailBatches"):
        for item in snapshot.get(key) or []:
            if not isinstance(item, dict):
                continue
            raw_id = item.get("id")
            batch_id = int(raw_id) if raw_id is not None else None
            if batch_id not in existing_batch_ids:
                matches = batch_id_by_no.get(str(item.get("no") or ""), set())
                if len(matches) != 1:
                    return None
                batch_id = next(iter(matches))
            all_batch_ids.add(batch_id)
            if item.get("chainId") and item.get("status") in linked_statuses:
                linked_batch_ids.add(batch_id)
    return (all_batch_ids, linked_batch_ids) if all_batch_ids else None


def _withdraw_snapshot_quantities(
    snapshot: dict, batch_id_by_no: dict[str, set[int]], existing_batch_ids: set[int],
) -> dict[int, Decimal]:
    """Count every round batch once, including deferred tails listed twice."""
    quantities: dict[int, Decimal] = {}
    for key in ("batches", "tailBatches"):
        for item in snapshot.get(key) or []:
            if not isinstance(item, dict):
                continue
            raw_id = item.get("id")
            batch_id = int(raw_id) if raw_id is not None else None
            if batch_id not in existing_batch_ids:
                matches = batch_id_by_no.get(str(item.get("no") or ""), set())
                batch_id = next(iter(matches)) if len(matches) == 1 else None
            if batch_id is None:
                raise CustomException(msg="确认快照批次无法唯一对应，不能安全撤回", status_code=409)
            quantity = Decimal(str(item.get("qty") or 0))
            if quantities.setdefault(batch_id, quantity) != quantity:
                raise CustomException(msg="同一批次的历史数量不一致，不能安全撤回", status_code=409)
    return quantities

# 合缸兼容窗口默认值：系统设置未配置「最大交期差距」时按 7 天
# （与页面 ze()/Ue() 的判定保持一致）。
_MERGE_DUE_WINDOW_DAYS = 7

# 每个订单最多保留三条合缸候选：整缸全组合，以及各去掉一个来源的组合，
# 按合缸总量从大到小取前三个（数量最多的三个），避免候选列表被小组合淹没。
_MERGE_MAX_CANDIDATES = 3

# 超出固定单批容量的相容来源仍以「超上限备选」展示，供计划员比较后调整容量；
# 这类方案只读展示，确认与排产都不会采用。
_MERGE_MAX_OVER_CAPACITY_CANDIDATES = 3


async def _read_batch_rules(session: AsyncSession, tenant_id: str) -> dict:
    """读取系统设置里的拆并缸规则（xinlan_operational_rules 的 batch 段）。

    未配置或格式异常时返回空字典，调用方各自回退到声明默认值。
    """
    rules = await get_json_param("xinlan_operational_rules", session, tenant_id=tenant_id)
    batch = rules.get("batch") if isinstance(rules, dict) else None
    return batch if isinstance(batch, dict) else {}


def _merge_due_window_days(batch_rules: dict) -> int:
    """最大交期差距：两个订单交期相差超过该值不推荐并缸。"""
    try:
        raw = batch_rules.get("max_due_date_gap_days")
        if isinstance(raw, bool) or str(raw).strip() != str(int(raw)):
            return _MERGE_DUE_WINDOW_DAYS
        value = int(raw)
    except (TypeError, ValueError, OverflowError):
        return _MERGE_DUE_WINDOW_DAYS
    return value if value >= 0 else _MERGE_DUE_WINDOW_DAYS


def _merge_color_strict(batch_rules: dict) -> bool:
    """颜色兼容要求：只有明确选「不限制颜色」才放开同色判定。

    「允许同色系」当前没有颜色族主数据，按必须同色处理——判定更严，不会放开错合缸。
    """
    return str(batch_rules.get("color_rule") or "").strip() != "不限制颜色"


def _merge_process_check(batch_rules: dict) -> bool:
    """工艺一致性校验：关闭后不再要求同首道工艺路线与同染色方式。"""
    return batch_rules.get("process_check") is not False


def _plan_has_selected_merge(groups: list[dict], rows: list) -> bool:
    if not rows:
        return False
    expected = sorted((str(row["production_order_no"]), Decimal(str(row["quantity"])))
                      for row in rows)
    return any(
        group.get("proposal_no") == rows[0]["proposal_no"]
        and sorted((str(member.get("production_order_no")), Decimal(str(member.get("quantity"))))
                   for member in group.get("members", [])) == expected
        for group in groups
    )


# 合缸来源查询。
#
# 来源只认「其他生产订单已确认入池」的尾量批次，即该订单最新一次方案快照里
# tailBatches[].status = 'waiting'（页面选择“进入合缸候选池”）且被选中的那条，
# 并回表校验批次仍然存在、仍是未正式排产状态、数量与快照完全一致；快照里数量
# 与真实批次对不上的旧数据不会进入候选。
# 兼容条件与前端 ze()/Ue() 一致：同规格必选；同颜色、同首道工艺路线与同染色方式
# 由系统设置的「颜色兼容要求」「工艺一致性校验」控制；交期差窗口取「最大交期差距」，
# 未配置时才用 _MERGE_DUE_WINDOW_DAYS。
def _merge_source_select(target_condition: str):
    return text("""
    WITH order_profile AS (
        SELECT po.id AS order_id,
               po.production_order_no,
               sol.sales_order_id,
               p.product_code,
               card.warp_color AS priority_color,
               p.specification,
               COALESCE(sol.color_code, p.default_color) AS color_code,
               route.route_code,
               (
                   SELECT string_agg(op.operation_code, '>' ORDER BY step.seq_no,step.id)
                   FROM public.xinlan_process_operation step
                   JOIN public.xinlan_operation op
                     ON op.tenant_id=step.tenant_id AND op.id=step.operation_id
                   WHERE step.tenant_id=po.tenant_id AND step.route_id=first_batch.route_id
                     AND op.operation_name LIKE '%染%'
               ) AS dye_process,
               param.dye_mode,
               -- 合缸的交期差按各生产订单维护的承诺交期计算。
               po.planning_due_date AS promised_date
        FROM public.xinlan_production_order po
        LEFT JOIN public.xinlan_sales_order_line sol
          ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
        LEFT JOIN public.xinlan_sales_order so
          ON so.tenant_id = sol.tenant_id AND so.id = sol.sales_order_id
        LEFT JOIN public.xinlan_product p
          ON p.tenant_id = sol.tenant_id AND p.id = sol.product_id
        LEFT JOIN LATERAL (
            """ + ORDER_CARD_SELECT + """
        ) card ON TRUE
        LEFT JOIN LATERAL (
            SELECT b.route_id
            FROM public.xinlan_production_batch b
            WHERE b.tenant_id = po.tenant_id AND b.production_order_id = po.id
            ORDER BY b.id
            LIMIT 1
        ) first_batch ON TRUE
        LEFT JOIN public.xinlan_process_route route
          ON route.tenant_id = po.tenant_id AND route.id = first_batch.route_id
        LEFT JOIN LATERAL (
            SELECT psp.dye_mode
            FROM public.xinlan_product_scheduling_parameter psp
            WHERE psp.tenant_id = po.tenant_id
              AND psp.product_id = sol.product_id
              AND psp.route_id = first_batch.route_id
              AND psp.status = 'ACTIVE'
            ORDER BY psp.effective_from DESC, psp.id DESC
            LIMIT 1
        ) param ON TRUE
        WHERE po.tenant_id = :tenant_id
    ),
    latest_scheme AS (
        SELECT DISTINCT ON (a.after_json ->> 'productionOrderNo')
               a.after_json ->> 'productionOrderNo' AS order_no,
               a.after_json AS snapshot
        FROM public.xinlan_schedule_change_audit a
        WHERE a.tenant_id = :tenant_id
          AND a.change_type IN ('BATCH_SCHEME_CONFIRMED', 'BATCH_SCHEME_ROLLED_BACK')
          AND a.after_json IS NOT NULL
        ORDER BY a.after_json ->> 'productionOrderNo', a.operated_at DESC, a.id DESC
    )
    SELECT target.production_order_no AS target_order_no,
           member.order_id AS member_order_id,
           member.production_order_no AS member_order_no,
           tail ->> 'no' AS member_batch_no,
           (tail ->> 'qty')::numeric AS member_batch_qty,
           member.specification AS member_specification,
           member.color_code AS member_color_code,
           member.route_code AS member_route_code,
           member.dye_mode AS member_dye_mode,
           member.promised_date AS member_promised_date,
           target.promised_date AS target_promised_date,
           (member.sales_order_id IS NOT NULL
            AND member.sales_order_id = target.sales_order_id
            AND NULLIF(TRIM(member.product_code), '') IS NOT NULL
            AND member.product_code = target.product_code
            AND NULLIF(TRIM(member.priority_color), '') IS NOT NULL
            AND NULLIF(TRIM(target.priority_color), '') IS NOT NULL
            AND TRIM(member.priority_color) = TRIM(target.priority_color)) AS same_sales_order
    FROM latest_scheme scheme
    JOIN order_profile member
      ON member.production_order_no = scheme.order_no
    JOIN order_profile target
      ON """ + target_condition + """
    CROSS JOIN LATERAL jsonb_array_elements(
        COALESCE(scheme.snapshot -> 'tailBatches', '[]'::jsonb)
    ) AS tail
    JOIN public.xinlan_production_batch batch
      ON batch.tenant_id = :tenant_id
     AND batch.production_order_id = member.order_id
     AND batch.batch_no = tail ->> 'no'
     AND batch.status IN ('MATERIAL_WAIT', 'READY')
     AND batch.quantity > 0
     AND batch.quantity = (tail ->> 'qty')::numeric
    WHERE scheme.snapshot ->> 'status' <> '已撤销'
      AND scheme.snapshot ->> 'selection' = 'pool'
      AND tail ->> 'status' = 'waiting'
      -- An old source-order snapshot can still say waiting after another order
      -- consumed this tail. Task membership is the current source of truth.
      AND NOT EXISTS (
          SELECT 1 FROM public.xinlan_schedule_task t
          JOIN public.xinlan_schedule_plan pl ON pl.tenant_id=t.tenant_id AND pl.id=t.plan_id
          WHERE t.tenant_id=batch.tenant_id
            AND t.status NOT IN ('CANCELLED','CANCELED')
            AND pl.status NOT IN ('CANCELLED','CANCELED')
            AND (t.batch_id=batch.id OR EXISTS (
                SELECT 1 FROM public.xinlan_schedule_task_batch tb
                WHERE tb.tenant_id=t.tenant_id AND tb.task_id=t.id AND tb.batch_id=batch.id))
            AND EXISTS (
                SELECT 1 FROM public.xinlan_schedule_change_audit a
                WHERE a.tenant_id=pl.tenant_id AND a.plan_id=pl.id
                  AND a.change_type='BATCH_SCHEME_CONFIRMED'
                  AND COALESCE(a.after_json->>'status','') <> '已撤销')
      )
      AND member.order_id <> target.order_id
      AND member.specification IS NOT DISTINCT FROM target.specification
      AND (CAST(:color_strict AS BOOLEAN) = FALSE
           OR member.color_code IS NOT DISTINCT FROM target.color_code)
      AND (CAST(:process_check AS BOOLEAN) = FALSE
           OR (member.dye_process IS NOT NULL
               AND member.dye_process = target.dye_process
               AND member.dye_mode IS NOT DISTINCT FROM target.dye_mode))
      AND member.promised_date IS NOT NULL
      AND target.promised_date IS NOT NULL
      AND ABS(member.promised_date - target.promised_date) <= :due_window_days
    ORDER BY same_sales_order DESC NULLS LAST,
             member.promised_date, member.order_id
    """)


_MERGE_SOURCE_SELECT = _merge_source_select("target.production_order_no = :production_order_no")
_MERGE_SOURCES_BY_ORDERS = _merge_source_select("target.production_order_no = ANY(CAST(:order_nos AS VARCHAR[]))")


def _canonical_split_quantities(total_quantity: Decimal, max_batch_qty: Decimal) -> list[Decimal]:
    """按当前产品单批上限生成容量优先的拆批结果。"""
    if total_quantity <= 0 or max_batch_qty <= 0:
        return []
    quantities: list[Decimal] = []
    remaining = total_quantity
    while remaining > 0:
        quantity = min(remaining, max_batch_qty)
        quantities.append(quantity)
        remaining -= quantity
    return quantities


def _as_dict(row) -> dict:
    return dict(row)


def _json_default(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(f"{type(value).__name__} is not JSON serializable")


class ProductionBatchService:
    """提供生产批次确认页面所需的查询和状态确认能力。"""

    @staticmethod
    def _active_batch_rows(context: dict) -> list[dict]:
        return [
            row
            for row in context.get("batches", [])
            if str(row.get("status") or "").upper() != "CANCELLED"
        ]

    @staticmethod
    def _historical_linked_batch_ids(context: dict) -> set[int]:
        """返回已经在有效确认方案中建链的批次。

        试排方案不会把批次状态改成 SCHEDULED；后续轮次不能只看数据库状态，
        否则会把上一轮的 P01 当成未排批次重新拆分、改量和重复建链。
        """
        result: set[int] = set()
        for snapshot in context.get("scheme_history") or context.get("history") or []:
            if not isinstance(snapshot, dict) or snapshot.get("status") == "已撤销":
                continue
            for row in snapshot.get("batches") or []:
                if not isinstance(row, dict) or not row.get("chainId"):
                    continue
                if row.get("status") not in ("已生成链路", "已合缸"):
                    continue
                batch_no = str(row.get("no") or "")
                for current in context.get("batches") or []:
                    if str(current.get("batch_no") or "") == batch_no and current.get("id") is not None:
                        result.add(int(current["id"]))
        return result

    @staticmethod
    def _all_active_batches_locked(context: dict) -> bool:
        active_batches = ProductionBatchService._active_batch_rows(context)
        return bool(active_batches) and all(
            str(row.get("status") or "").upper() in ("SCHEDULED", "COMPLETED")
            for row in active_batches
        )

    @staticmethod
    def _dye_type_context(context: dict) -> str | None:
        dye_mode = str((context.get("scheduling_parameters") or {}).get("dye_mode") or "").strip()
        operation_names = " ".join(
            str(row.get("operation_name") or "")
            for row in (context.get("process_card") or {}).get("operations", [])
        )
        dye_context = f"{dye_mode} {operation_names}"
        if "片染" in dye_context:
            return "片染"
        if "束染" in dye_context:
            return "束染"
        return None

    @classmethod
    async def _validate_dye_workshop_choice(
        cls,
        session: AsyncSession,
        tenant_id: str,
        context: dict,
        workshop_code: str | None,
    ) -> dict | None:
        dye_type = cls._dye_type_context(context)
        code = str(workshop_code or "").strip()
        if dye_type and not code:
            raise CustomException(msg=f"请选择{dye_type}适配车间", status_code=400)
        if not code:
            return None
        if not dye_type:
            raise CustomException(msg="只有片染或束染工序可以选择染色适配车间", status_code=400)
        allowed_workshop_names = {
            "片染": {"片染车间", "片染二车间"},
            "束染": {"束染车间"},
        }[dye_type]
        row = (
            await session.execute(
                text(
                    """
                    SELECT id, workshop_code, workshop_name
                    FROM public.xinlan_workshop
                    WHERE tenant_id = :tenant_id
                      AND workshop_code = :workshop_code
                      AND workshop_name IN ('片染车间', '片染二车间', '束染车间')
                    LIMIT 1
                    """
                ),
                {"tenant_id": tenant_id, "workshop_code": code},
            )
        ).mappings().first()
        if row is None or row["workshop_name"] not in allowed_workshop_names:
            raise CustomException(msg=f"{dye_type}适配车间不存在或不属于当前租户", status_code=400)
        return _as_dict(row)

    @staticmethod
    async def _assert_plan_covers_batches(
        session: AsyncSession,
        tenant_id: str,
        plan_id: int,
        batch_ids: list[int] | set[int],
    ) -> None:
        """确认本轮所有批次都实际落在同一份有效链路方案中。

        方案生成器可能因为资源、工序或合缸候选过滤而只生成部分任务。
        这种结果不能写入“确认成功”历史，否则会出现页面显示已确认、
        但部分批次仍未建链且总览缺链的状态。校验失败会让外层事务回滚。
        """
        expected = {int(batch_id) for batch_id in batch_ids if int(batch_id) > 0}
        if not expected:
            raise CustomException(msg="本轮没有可建链的生产批次", status_code=400)
        result = await session.execute(
            text(
                """
                SELECT DISTINCT tb.batch_id
                FROM public.xinlan_schedule_task_batch AS tb
                JOIN public.xinlan_schedule_task AS task
                  ON task.tenant_id = tb.tenant_id AND task.id = tb.task_id
                JOIN public.xinlan_schedule_plan AS plan
                  ON plan.tenant_id = task.tenant_id AND plan.id = task.plan_id
                WHERE tb.tenant_id = :tenant_id
                  AND task.plan_id = :plan_id
                  AND task.status NOT IN ('CANCELLED', 'CANCELED')
                  AND plan.status NOT IN ('CANCELLED', 'CANCELED')
                  AND tb.batch_id = ANY(:batch_ids)
                """
            ),
            {"tenant_id": tenant_id, "plan_id": int(plan_id), "batch_ids": sorted(expected)},
        )
        covered = {int(batch_id) for (batch_id,) in result.all()}
        missing = sorted(expected - covered)
        if missing:
            raise CustomException(
                msg=f"本轮生产批次未全部生成链路，缺少批次ID：{','.join(map(str, missing))}，本轮确认已回滚",
                status_code=409,
                data={"missing_batch_ids": missing},
            )

    @staticmethod
    async def _reconcile_open_batches(
        session: AsyncSession,
        tenant_id: str,
        context: dict,
        quantities: list[Decimal],
        user_id: int | None,
        now: datetime,
        excluded_batch_ids: set[int] | None = None,
    ) -> None:
        """把页面本轮计算出的容量结果同步到未正式排产的批次。

        SCHEDULED/COMPLETED 批次属于已锁定历史，调用方不会把它们传入；
        MATERIAL_WAIT/READY 批次才允许按新的固定单批容量调整。数量变化
        时保留已有批次号，只有确实需要时才新增或取消未正式排产的批次。
        """
        excluded_batch_ids = {int(batch_id) for batch_id in (excluded_batch_ids or set())}
        open_batches = [
            row for row in ProductionBatchService._active_batch_rows(context)
            if row.get("status") in ("MATERIAL_WAIT", "READY")
            and int(row.get("id") or 0) not in excluded_batch_ids
        ]
        if not quantities:
            return

        common_count = min(len(open_batches), len(quantities))
        for batch, quantity in zip(open_batches[:common_count], quantities[:common_count]):
            if Decimal(str(batch.get("quantity") or 0)) == quantity:
                continue
            await session.execute(
                text(
                    """
                    UPDATE public.xinlan_production_batch
                    SET quantity = :quantity,
                        updated_id = :user_id,
                        updated_time = :now,
                        version = COALESCE(version, 0) + 1
                    WHERE tenant_id = :tenant_id AND id = :batch_id
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "batch_id": batch["id"],
                    "quantity": quantity,
                    "user_id": user_id,
                    "now": now,
                },
            )

        if len(quantities) > len(open_batches):
            template = open_batches[-1] if open_batches else next(
                (
                    row for row in reversed(ProductionBatchService._active_batch_rows(context))
                    if row.get("route_id") is not None
                ),
            )
            if template is None:
                raise CustomException(msg="没有可调整的未排产批次", status_code=400)
            status = (
                "READY"
                if all(row.get("status") == "READY" for row in open_batches)
                else "MATERIAL_WAIT"
            )
            material_ready_at = (
                template.get("material_ready_at")
                or (now if status == "READY" else None)
            )
            # 已进入未排数的拟批次号可以在下一轮复用。只有已经在有效方案
            # 中建链的批次才不能复用，否则 P02 被撤销后会错误跳到 P07。
            historical_linked_ids = ProductionBatchService._historical_linked_batch_ids(context)
            reusable_cancelled = sorted(
                (
                    row for row in context.get("batches", [])
                    if str(row.get("status") or "").upper() == "CANCELLED"
                    and int(row.get("id") or 0) not in excluded_batch_ids
                    and int(row.get("id") or 0) not in historical_linked_ids
                    and row.get("route_id") is not None
                ),
                key=lambda row: (
                    int(match.group(1)) if (match := re.search(r"-P(\d+)$", str(row.get("batch_no") or ""))) else 10**9,
                    int(row.get("id") or 0),
                ),
            )
            extra_quantities = quantities[len(open_batches):]
            reuse_count = min(len(extra_quantities), len(reusable_cancelled))
            for row, quantity in zip(reusable_cancelled[:reuse_count], extra_quantities):
                await session.execute(
                    text(
                        """
                        UPDATE public.xinlan_production_batch
                        SET quantity = :quantity, status = :status,
                            material_ready_at = :material_ready_at,
                            updated_id = :user_id, updated_time = :now,
                            version = COALESCE(version, 0) + 1
                        WHERE tenant_id = :tenant_id AND id = :batch_id
                        """
                    ),
                    {
                        "tenant_id": tenant_id,
                        "batch_id": int(row["id"]),
                        "quantity": quantity,
                        "status": status,
                        "material_ready_at": material_ready_at,
                        "user_id": user_id,
                        "now": now,
                    },
                )
            remaining_new = extra_quantities[reuse_count:]
            if not remaining_new:
                return
            # 批次号在数据库中是租户范围内的永久唯一标识；已取消批次
            # 仍保留在表中用于审计，不能只从当前有效批次中取号，否则
            # 重新确认时会再次生成已使用过的批次号并触发唯一约束。
            # 部分历史演示脚本显式写入了批次 id，但没有同步 identity
            # 序列。新增批次前锁表并按全表最大 id 分配，避免复用旧主键。
            await session.execute(
                text(
                    "LOCK TABLE public.xinlan_production_batch "
                    "IN SHARE ROW EXCLUSIVE MODE"
                )
            )
            # 数据库唯一约束是 (tenant_id, batch_no)，所以必须检查该租户
            # 的全部历史批次号，不能只检查当前订单上下文。
            existing_number_rows = await session.execute(
                text(
                    "SELECT batch_no FROM public.xinlan_production_batch "
                    "WHERE tenant_id = :tenant_id"
                ),
                {"tenant_id": tenant_id},
            )
            existing_numbers = {
                str(row[0])
                for row in existing_number_rows.all()
                if row[0]
            }
            next_id = int(
                (
                    await session.execute(
                        text(
                            "SELECT COALESCE(MAX(id), 0) + 1 "
                            "FROM public.xinlan_production_batch"
                        )
                    )
                ).scalar_one()
            )
            # 没有可复用的未正式建链批次时，新增批次才按租户唯一约束跳过历史编号。
            order_prefix = f"PB-{context['production_order_no']}-P"
            order_sequences = [
                int(match.group(1))
                for number in existing_numbers
                if str(number).startswith(order_prefix)
                and (match := re.search(r"-P(\d+)$", str(number)))
            ]
            sequence = max(order_sequences, default=0) + 1
            for quantity in remaining_new:
                while True:
                    batch_no = (
                        f"PB-{context['production_order_no']}-P{sequence:02d}"
                    )[:64]
                    sequence += 1
                    if batch_no not in existing_numbers:
                        existing_numbers.add(batch_no)
                        break
                await session.execute(
                    text(
                        """
                        INSERT INTO public.xinlan_production_batch (
                            id, tenant_id, tenant_name, batch_no, production_order_id,
                            route_id, quantity, status, material_ready_at,
                            created_time, updated_time, created_id, updated_id, version
                        ) VALUES (
                            :batch_id, :tenant_id, :tenant_name, :batch_no, :production_order_id,
                            :route_id, :quantity, :status, :material_ready_at,
                            :now, :now, :user_id, :user_id, 1
                        )
                        """
                    ),
                    {
                        "batch_id": next_id,
                        "tenant_id": tenant_id,
                        "tenant_name": template.get("tenant_name") or "默认租户",
                        "batch_no": batch_no,
                        "production_order_id": context["production_order_id"],
                        "route_id": template["route_id"],
                        "quantity": quantity,
                        "status": status,
                        "material_ready_at": material_ready_at,
                        "now": now,
                        "user_id": user_id,
                    },
                )
                next_id += 1
            # 让后续普通 INSERT 也能继续使用 identity，避免历史脚本造成
            # 序列落后后，每次新增批次都再次碰到主键冲突。
            await session.execute(
                text(
                    """
                    SELECT CASE
                        WHEN pg_get_serial_sequence(
                            'public.xinlan_production_batch', 'id'
                        ) IS NOT NULL
                        THEN setval(
                            pg_get_serial_sequence(
                                'public.xinlan_production_batch', 'id'
                            ),
                            (SELECT MAX(id) FROM public.xinlan_production_batch),
                            true
                        )
                    END
                    """
                )
            )
        elif len(quantities) < len(open_batches):
            surplus = open_batches[len(quantities):]
            blocked_result = await session.execute(
                text(
                    """
                    SELECT COUNT(*)
                    FROM public.xinlan_schedule_task t
                    WHERE t.tenant_id = :tenant_id
                      AND t.batch_id = ANY(CAST(:batch_ids AS BIGINT[]))
                      AND (
                          t.lock_state = 'LOCKED'
                          OR t.status IN ('RUNNING', 'IN_PROGRESS', 'COMPLETED')
                      )
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "batch_ids": [int(row["id"]) for row in surplus],
                },
            )
            if int(blocked_result.scalar_one() or 0) > 0:
                raise CustomException(
                    msg="固定单批容量调整涉及已锁定或执行中的批次，不能自动减少批次数量",
                    status_code=400,
                )
            surplus_ids = [int(row["id"]) for row in surplus]
            await session.execute(
                text(
                    """
                    UPDATE public.xinlan_schedule_task
                    SET status = 'CANCELLED',
                        updated_id = :user_id,
                        updated_time = :now,
                        version = COALESCE(version, 0) + 1
                    WHERE tenant_id = :tenant_id
                      AND batch_id = ANY(CAST(:batch_ids AS BIGINT[]))
                      AND status NOT IN ('CANCELLED', 'CANCELED')
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "batch_ids": surplus_ids,
                    "user_id": user_id,
                    "now": now,
                },
            )
            await session.execute(
                text(
                    """
                    UPDATE public.xinlan_production_batch
                    SET status = 'CANCELLED',
                        updated_id = :user_id,
                        updated_time = :now,
                        version = COALESCE(version, 0) + 1
                    WHERE tenant_id = :tenant_id
                      AND id = ANY(CAST(:batch_ids AS BIGINT[]))
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "batch_ids": surplus_ids,
                    "user_id": user_id,
                    "now": now,
                },
            )

    @staticmethod
    async def _latest_plan_for_current_batches(
        session: AsyncSession, tenant_id: str, context: dict,
        excluded_batch_ids: set[int] | None = None,
    ) -> dict | None:
        # 方案比较必须覆盖订单的全部有效批次，包括已经
        # SCHEDULED/COMPLETED 的批次。锁定只改变执行状态，不改变拆分方案的
        # 覆盖范围；否则第二轮只剩 1,000 米时会把同一订单错误拆成局部方案。
        excluded_batch_ids = {int(batch_id) for batch_id in (excluded_batch_ids or set())}
        batch_ids = {
            int(row["id"])
            for row in ProductionBatchService._active_batch_rows(context)
            if row.get("id") is not None
            and int(row["id"]) not in excluded_batch_ids
        }
        batch_quantities = {
            int(row["id"]): Decimal(str(row.get("quantity") or 0))
            for row in ProductionBatchService._active_batch_rows(context)
            if row.get("id") is not None
            and int(row["id"]) not in excluded_batch_ids
        }
        locked_batch_ids = ProductionBatchService._historical_linked_batch_ids(context) | {
            int(row["id"])
            for row in ProductionBatchService._active_batch_rows(context)
            if row.get("id") is not None
            and int(row["id"]) not in excluded_batch_ids
            and row.get("status") in ("SCHEDULED", "COMPLETED")
        }
        open_batch_ids = batch_ids - locked_batch_ids
        if not batch_ids:
            return None
        result = await session.execute(
            text(
                """
                SELECT plan.id, plan.generated_at,
                       ARRAY_AGG(DISTINCT tb.batch_id) AS batch_ids,
                       JSONB_OBJECT_AGG(
                           tb.batch_id::text,
                           COALESCE(tb.quantity, batch.quantity)
                       ) AS batch_quantities
                FROM public.xinlan_schedule_plan plan
                JOIN public.xinlan_schedule_task task
                  ON task.tenant_id = plan.tenant_id AND task.plan_id = plan.id
                JOIN public.xinlan_schedule_task_batch tb
                  ON tb.tenant_id = task.tenant_id AND tb.task_id = task.id
                JOIN public.xinlan_production_batch batch
                  ON batch.tenant_id = tb.tenant_id AND batch.id = tb.batch_id
                WHERE plan.tenant_id = :tenant_id
                  AND plan.status IN ('TRIAL', 'CONFIRMED')
                  AND task.status <> 'CANCELLED'
                  AND batch.production_order_id = :order_id
                GROUP BY plan.id, plan.generated_at
                ORDER BY plan.generated_at DESC, plan.id DESC
                """
            ),
            {"tenant_id": tenant_id, "order_id": context["production_order_id"]},
        )
        for row in result.mappings().all():
            plan_quantities = {
                int(batch_id): Decimal(str(quantity or 0))
                for batch_id, quantity in (row["batch_quantities"] or {}).items()
            }
            plan_batch_ids = {int(batch_id) for batch_id in row["batch_ids"] or []}
            if (
                not (plan_batch_ids & excluded_batch_ids)
                and plan_batch_ids <= batch_ids
                # 方案任务只会为 READY 批次重新生成；已锁定批次由已有
                # 正式任务补齐覆盖范围，但仍必须参与方案匹配。
                and plan_batch_ids | locked_batch_ids == batch_ids
                and open_batch_ids <= plan_batch_ids
                and all(plan_quantities.get(batch_id) == batch_quantities[batch_id]
                        for batch_id in open_batch_ids)
            ):
                plans = await ScheduleService.list_plans(session, tenant_id, plan_id=int(row["id"]))
                return plans[0] if plans else None
        return None

    @classmethod
    async def _remove_excluded_trial_tasks(
        cls,
        session: AsyncSession,
        tenant_id: str,
        batch_ids: set[int],
    ) -> None:
        """清理尾量本轮明确不排时遗留的试排任务。

        旧版本可能已经把尾量放进 TRIAL 方案。仅从本轮生成范围中排除尾量还不够，
        页面仍会从旧方案读到染色/织轴/织造任务。因此必须在同一事务中释放预占、
        取消相关试排任务和方案；CONFIRMED/正式排产数据绝不触碰。
        """
        ids = sorted({int(batch_id) for batch_id in batch_ids if batch_id})
        if not ids:
            return
        task_ids = [
            int(task_id)
            for task_id in (
                await session.execute(
                    text(
                        """
                        SELECT DISTINCT t.id
                        FROM public.xinlan_schedule_task t
                        JOIN public.xinlan_schedule_plan p
                          ON p.tenant_id = t.tenant_id AND p.id = t.plan_id
                        JOIN public.xinlan_schedule_task_batch tb
                          ON tb.tenant_id = t.tenant_id AND tb.task_id = t.id
                        WHERE t.tenant_id = :tenant_id
                          AND p.status = 'TRIAL'
                          AND t.lock_state = 'UNLOCKED'
                          AND t.status IN ('PLANNED', 'PENDING')
                          AND tb.batch_id = ANY(:batch_ids)
                        """
                    ),
                    {"tenant_id": tenant_id, "batch_ids": ids},
                )
            ).scalars().all()
        ]
        if not task_ids:
            return
        await ScheduleService._release_task_resources(
            session, tenant_id, task_ids, datetime.now(timezone.utc)
        )
        await session.execute(
            text(
                """
                DELETE FROM public.xinlan_schedule_task_batch
                WHERE tenant_id = :tenant_id AND task_id = ANY(:task_ids)
                """
            ),
            {"tenant_id": tenant_id, "task_ids": task_ids},
        )
        await session.execute(
            text(
                """
                UPDATE public.xinlan_schedule_task
                SET status = 'CANCELLED', lock_state = 'UNLOCKED',
                    updated_time = CURRENT_TIMESTAMP
                WHERE tenant_id = :tenant_id AND id = ANY(:task_ids)
                """
            ),
            {"tenant_id": tenant_id, "task_ids": task_ids},
        )
        await session.execute(
            text(
                """
                UPDATE public.xinlan_schedule_plan p
                SET status = 'CANCELLED'
                WHERE p.tenant_id = :tenant_id
                  AND p.status = 'TRIAL'
                  AND p.id IN (
                      SELECT DISTINCT t.plan_id
                      FROM public.xinlan_schedule_task t
                      WHERE t.tenant_id = p.tenant_id AND t.id = ANY(:task_ids)
                  )
                  AND NOT EXISTS (
                      SELECT 1 FROM public.xinlan_schedule_task t2
                      WHERE t2.tenant_id = p.tenant_id
                        AND t2.plan_id = p.id AND t2.status <> 'CANCELLED'
                  )
                """
            ),
            {"tenant_id": tenant_id, "task_ids": task_ids},
        )

    @classmethod
    def _pending_tail_hold_and_release(
        cls,
        before_context: dict,
        after_context: dict,
        tail_option: str | None,
        batch_capacity_override: Decimal | None,
    ) -> tuple[set[int], set[int]]:
        """本轮拆合缸确认的尾量处置，返回（要按住, 本单批次范围）。

        确认流程是**先建链路、后写审计**，`schedule/service.py::_unconfirmed_tail_batch_ids`
        只能看到上一条快照，于是两头都会错：
        * 第一次选「进入合缸候选池 / 进入未排数」时读不到本轮决策 → 尾量照样成链，
          还和整缸待在同一个方案里被整单正式排产锁死；
        * 反过来把已入池的尾量改回「保持独立生产」时，上一条 pool 快照仍在 → 本轮被误按住。
        所以本单的全部批次都交给生成端作为**覆盖范围**：范围内的批次只认本轮决策，
        范围外（联合排产里的其他订单）仍按各自最新快照判。
        判定尾量用与 `_build_scheme_snapshot` 相同的条件（本轮新批次中数量小于固定单批容量的那批），
        两处一份口径，页面的未锁数与实际生成的链路才不会互相矛盾。
        """
        scope_ids = {
            int(row["id"])
            for row in cls._active_batch_rows(after_context)
            if row.get("id") is not None
        }
        capacity = Decimal(str(
            batch_capacity_override
            if batch_capacity_override is not None
            else after_context.get("batch_capacity") or 0
        ))
        if capacity <= 0:
            return set(), scope_ids
        previously_linked_ids = cls._historical_linked_batch_ids(before_context) | {
            int(row["id"])
            for row in cls._active_batch_rows(before_context)
            if row.get("id") is not None and row.get("status") in ("SCHEDULED", "COMPLETED")
        }
        tail_ids = {
            int(row["id"])
            for row in cls._active_batch_rows(after_context)
            if row.get("id") is not None
            and int(row["id"]) not in previously_linked_ids
            and row.get("quantity") is not None
            and Decimal(str(row["quantity"])) < capacity
        }
        option = str(tail_option or "").strip().lower() or (
            # 与 _build_scheme_snapshot 的默认值一致：页面没传时按尾量是否存在回落。
            "independent" if tail_ids else "none"
        )
        # split 是旧前端“按当前批次生产”的显示值，不代表尾量处置。
        # 统一归一为 none，避免未知枚举进入审计快照和尾量判断。
        if option == "split":
            option = "none"
        if option in ("pool", "unplanned", "merge"):
            # pool=进候选池等配缸、unplanned=进未排数、merge=与候选尾量合缸，
            # 三者都不是「本轮独立生产」；merge 若真被已 ACCEPTED 的提案认领，
            # generate_plan 会用合缸组成员名单把它从按住集合里豁免，照常排进共享缸。
            return tail_ids, scope_ids
        return set(), scope_ids

    @staticmethod
    def _build_scheme_snapshot(
        before_context: dict,
        after_context: dict,
        plan: dict,
        tail_option: str | None,
        reason: str | None,
        operated_at: datetime,
        user_id: int | None,
        batch_capacity_override: Decimal | None = None,
    ) -> dict:
        order_no = str(after_context["production_order_no"])
        batch_capacity = Decimal(str(
            batch_capacity_override
            if batch_capacity_override is not None
            else after_context.get("batch_capacity")
            or 0
        ))
        after_batches = ProductionBatchService._active_batch_rows(after_context)
        before_batches = ProductionBatchService._active_batch_rows(before_context)
        prior_rounds = [
            int(snapshot.get("round") or 0)
            for snapshot in (before_context.get("scheme_history_all") or before_context.get("scheme_history") or [])
            if isinstance(snapshot, dict)
        ]
        current_round = max(prior_rounds, default=0) + 1
        previously_linked_ids = ProductionBatchService._historical_linked_batch_ids(before_context) | {
            int(row["id"])
            for row in before_batches
            if row.get("id") is not None and row.get("status") in ("SCHEDULED", "COMPLETED")
        }
        previously_linked = sum(
            (Decimal(str(row.get("quantity") or 0)) for row in before_batches if int(row.get("id") or 0) in previously_linked_ids),
            Decimal("0"),
        )
        previously_linked_ids |= ProductionBatchService._historical_linked_batch_ids(after_context) | {
            int(row["id"])
            for row in before_batches
            if row.get("status") in ("SCHEDULED", "COMPLETED")
            and row.get("id") is not None
        }
        order_quantity = Decimal(str((after_context.get("production_order") or {}).get("quantity") or 0))
        linked_quantity = sum(
            (Decimal(str(row.get("quantity") or 0)) for row in after_batches),
            Decimal("0"),
        )
        raw_before = max(Decimal("0"), order_quantity - previously_linked)
        current_quantity = max(Decimal("0"), linked_quantity - previously_linked)
        current_batches = [
            row for row in after_batches
            if row.get("id") not in previously_linked_ids
        ]
        tail_rows = [
            row for row in current_batches
            if row.get("quantity") is not None
            and Decimal(str(row["quantity"])) < batch_capacity
        ]
        # 必须与 `_pending_tail_hold_and_release` 同一口径做小写归一：快照 selection 会被
        # `schedule/service.py::_unconfirmed_tail_batch_ids` 按 'pool'/'unplanned' 精确匹配，
        # 大小写不一致会让已入池的尾量漏检、重新生成链路。
        option = str(tail_option or "").strip().lower() or ("independent" if tail_rows else "none")
        if option == "split":
            option = "none"
        option_text = {
            "merge": "与候选尾量合缸",
            "independent": "保持尾量独立生产",
            "pool": "进入合缸候选池",
            "unplanned": "进入未排数",
            "none": "无尾量",
        }.get(option, option)
        # pool/unplanned 尾量只是本轮明确暂缓的数量，历史试排方案即使曾经
        # 包含它，也不能继续在快照里显示为“已生成链路”。
        excluded_tail_ids = {
            int(row["id"])
            for row in tail_rows
            if option in ("pool", "unplanned") and row.get("id") is not None
        }
        linked_batch_ids = ProductionBatchService._historical_linked_batch_ids(after_context) | {
            int(task["batch_id"])
            for task in plan.get("tasks", [])
            if task.get("batch_id") is not None
            and int(task["batch_id"]) not in excluded_tail_ids
        }
        # 合缸共享任务的成员关系必须进入当前订单的审计快照，供尾量页和订单
        # 链路历史展示关联订单、合缸单和合缸总量。
        merge_by_batch: dict[tuple[str, str], dict] = {}
        for group in ((plan.get("summary") or {}).get("merge_groups") or []):
            members = [member for member in (group.get("members") or []) if isinstance(member, dict)]
            for member in members:
                key = (
                    str(member.get("production_order_no") or "").strip(),
                    str(member.get("batch_no") or "").strip(),
                )
                if not key[0] or not key[1]:
                    continue
                merge_by_batch[key] = {
                    "mergeId": group.get("proposal_no") or group.get("task_no"),
                    "mergeTotal": group.get("total_quantity"),
                    "mergedWith": [
                        {
                            "order": str(other.get("production_order_no") or "").strip(),
                            "batch": str(other.get("batch_no") or "").strip(),
                            "qty": other.get("quantity"),
                        }
                        for other in members
                        if (
                            str(other.get("production_order_no") or "").strip(),
                            str(other.get("batch_no") or "").strip(),
                        ) != key
                    ],
                }
        # 历史快照只记录本轮确认的批次。已在前序轮次建链的批次继续
        # 留在前序快照和总览中，但不能被复制到本轮，否则第 2 轮会看起来
        # 又重新确认了 P01，并把旧批次误算进当前轮次。
        batch_rows = []
        for row in current_batches:
            quantity = Decimal(str(row.get("quantity") or 0))
            is_tail = bool(batch_capacity and quantity < batch_capacity)
            chain_id = f"DB-LINK-{plan.get('id')}-{row.get('id') or row.get('batch_no')}"
            merge_info = merge_by_batch.get((
                str(order_no).strip(),
                str(row.get("batch_no") or "").strip(),
            ))
            batch_rows.append({
                "id": int(row["id"]) if row.get("id") is not None else None,
                "no": row.get("batch_no"),
                "qty": float(quantity),
                "kind": "tail" if is_tail else "normal",
                "status": (
                    "进入未排数" if option == "unplanned" and int(row["id"]) in excluded_tail_ids
                    else "待合缸" if option == "pool" and int(row["id"]) in excluded_tail_ids
                    else "已合缸" if merge_info
                    else "已生成链路" if int(row["id"]) in linked_batch_ids
                    else "待生成链路"
                ),
                "chainId": "" if int(row["id"]) in excluded_tail_ids else chain_id,
                **(merge_info or {}),
            })
        tail_batches = [] if option == "unplanned" else [
            {
                "id": int(row["id"]) if row.get("id") is not None else None,
                "no": row.get("batch_no"),
                "qty": float(Decimal(str(row.get("quantity") or 0))),
                "status": (
                    "waiting" if option == "pool" else
                    "merged" if merge_by_batch.get((
                        str(order_no).strip(), str(row.get("batch_no") or "").strip()
                    )) else "independent"
                ),
                "round": current_round,
                "enteredAt": operated_at.isoformat(),
                "confirmedAt": operated_at.isoformat(),
                "source": "确认方案并生成排产链路",
                "chainId": "" if option in ("pool", "unplanned") else f"DB-LINK-{plan.get('id')}-{row.get('id') or row.get('batch_no')}",
                **(merge_by_batch.get((
                    str(order_no).strip(), str(row.get("batch_no") or "").strip()
                )) or {}),
            }
            for row in tail_rows
        ]
        tail_quantity = sum(
            (Decimal(str(row.get("quantity") or 0)) for row in tail_rows),
            Decimal("0"),
        )
        normal_quantity = max(Decimal("0"), current_quantity - tail_quantity)
        pool_added = tail_quantity if option == "pool" else Decimal("0")
        current_locked = (
            normal_quantity
            if option in ("pool", "unplanned")
            else current_quantity
        )
        unplanned_after = max(
            Decimal("0"),
            raw_before - current_locked - pool_added,
        )
        return {
            "id": f"SCH-{order_no}-{plan.get('id')}",
            "round": current_round,
            "productionOrderNo": order_no,
            # 始终写入字段（包括缺失值），避免后来修改主数据后误认成当时的规格。
            "productId": (after_context.get("product") or {}).get("product_id"),
            "productSpec": (after_context.get("order_process_card") or {}).get("product_spec"),
            "planId": plan.get("id"),
            "planNo": plan.get("plan_no"),
            "planStatus": plan.get("status"),
            "confirmedBy": str(user_id or "system"),
            "confirmedAt": operated_at.isoformat(),
            "status": "有效",
            "rawBefore": float(raw_before),
            "requestedQty": float(current_quantity),
            "lockedQty": float(current_locked),
            "unplannedAfter": float(unplanned_after),
            "selection": option,
            "selectionText": option_text,
            "poolAdded": float(pool_added),
            "capacity": float(batch_capacity),
            "batches": batch_rows,
            "tailBatches": tail_batches,
            "events": [
                {
                    "at": operated_at.isoformat(),
                    "text": reason or "确认拆合缸方案并生成联动排产链路",
                }
            ],
        }

    @staticmethod
    async def _record_chain_generation(
        session: AsyncSession,
        tenant_id: str,
        before_context: dict,
        after_context: dict,
        plan: dict,
        data: ProductionBatchPlanSchema,
        user_id: int | None,
    ) -> dict:
        now = datetime.now(timezone.utc)
        snapshot = ProductionBatchService._build_scheme_snapshot(
            before_context,
            after_context,
            plan,
            data.tail_option,
            data.reason,
            now,
            user_id,
            data.batch_capacity,
        )
        if data.dye_workshop_code:
            snapshot["dyeWorkshopCode"] = data.dye_workshop_code
        before_payload = {
            "production_order_no": before_context["production_order_no"],
            "order_status": (before_context.get("production_order") or {}).get("status"),
            "batches": [
                {
                    "id": row.get("id"),
                    "batch_no": row.get("batch_no"),
                    "quantity": float(Decimal(str(row.get("quantity") or 0))),
                    "status": row.get("status"),
                }
                for row in ProductionBatchService._active_batch_rows(before_context)
            ],
            "split_proposals": [
                {"id": row.get("id"), "status": row.get("status")}
                for row in before_context.get("split_proposals", [])
                if row.get("id") is not None
            ],
            "merge_proposals": [
                {"id": row.get("id"), "status": row.get("status")}
                for row in before_context.get("merge_proposals", [])
                if row.get("id") is not None
            ],
        }
        # 一轮确认对应一条不可覆盖的历史快照。不能按 plan_id 去重：
        # 同一个试排方案可能承载同一订单的第 1、2、3 轮批次，plan_id
        # 相同不代表业务轮次相同。重复点击由订单级 advisory lock、当前
        # 未建链批次集合和 _all_active_batches_locked 拦截，不能用丢历史
        # 的方式实现幂等。
        await session.execute(
            text(
                """
                INSERT INTO public.xinlan_schedule_change_audit (
                    tenant_id, tenant_name, plan_id, task_id, change_type,
                    before_json, after_json, reason_text, operated_by, operated_at
                ) VALUES (
                    CAST(:tenant_id AS VARCHAR(32)), CAST(:tenant_name AS VARCHAR(64)),
                    CAST(:plan_id AS BIGINT), NULL, 'BATCH_SCHEME_CONFIRMED',
                    CAST(:before_json AS JSONB), CAST(:after_json AS JSONB),
                    CAST(:reason AS TEXT), CAST(:user_id AS BIGINT),
                    CAST(:operated_at AS TIMESTAMPTZ)
                )
                """
            ),
            {
                "tenant_id": tenant_id,
                "tenant_name": (after_context["batches"][0].get("tenant_name") if after_context.get("batches") else None),
                "plan_id": int(plan["id"]),
                "before_json": json.dumps(before_payload, ensure_ascii=False, default=_json_default),
                "after_json": json.dumps(snapshot, ensure_ascii=False, default=_json_default),
                "reason": data.reason or "确认拆合缸方案并生成联动排产链路",
                "user_id": user_id,
                "operated_at": now,
            },
        )
        await session.execute(
            text(
                """
                INSERT INTO public.xinlan_schedule_lock_event (
                    tenant_id, tenant_name, event_no, batch_id, plan_id,
                    action, reason_code, reason_text, operated_by, operated_at
                )
                SELECT b.tenant_id, b.tenant_name,
                       'CHAIN-' || :plan_id_text || '-' || CAST(b.id AS TEXT),
                       b.id, CAST(:plan_id AS BIGINT), 'CHAIN', 'SCHEME_CONFIRM',
                       CAST(:reason AS TEXT), CAST(:user_id AS BIGINT),
                       CAST(:operated_at AS TIMESTAMPTZ)
                FROM public.xinlan_production_batch b
                WHERE b.tenant_id = CAST(:tenant_id AS VARCHAR(32))
                  AND b.production_order_id = CAST(:order_id AS BIGINT)
                  AND b.status IN ('READY', 'SCHEDULED', 'COMPLETED')
                  AND EXISTS (
                      SELECT 1 FROM public.xinlan_schedule_task t
                      WHERE t.tenant_id = b.tenant_id
                        AND t.plan_id = CAST(:plan_id AS BIGINT)
                        AND t.batch_id = b.id
                  )
                  AND NOT EXISTS (
                      SELECT 1 FROM public.xinlan_schedule_lock_event e
                      WHERE e.tenant_id = b.tenant_id
                        AND e.plan_id = CAST(:plan_id AS BIGINT)
                        AND e.batch_id = b.id
                        AND e.action = 'CHAIN'
                  )
                """
            ),
            {
                "tenant_id": tenant_id,
                "order_id": after_context["production_order_id"],
                "plan_id": int(plan["id"]),
                "plan_id_text": str(plan["id"]),
                "reason": data.reason or "确认拆合缸方案并生成联动排产链路",
                "user_id": user_id,
                "operated_at": now,
            },
        )
        await session.flush()
        return snapshot

    @classmethod
    async def recalculate_split_merge(
        cls,
        session: AsyncSession,
        tenant_id: str,
        production_order_no: str,
        data: ProductionBatchConfirmSchema,
        user_id: int | None,
    ) -> dict:
        """撤销尚未进入正式排产的本轮确认，恢复订单后重新计算方案。

        生产批次确认后生成的是可撤销的试排链路。只要方案仍为 TRIAL、
        任务没有锁定/执行，就允许计划员重新计算；正式排产或已锁定任务
        必须走正式排产调整流程，不能由本按钮回滚。
        """
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
            {"lock_key": f"xinlan:production-batch-recalculate:{tenant_id}:{production_order_no}"},
        )
        context = await cls.get_order_context(session, tenant_id, production_order_no)
        if context is None:
            raise CustomException(msg="生产订单不存在", status_code=404)

        audit_result = await session.execute(
            text(
                """
                SELECT audit.id, audit.plan_id, audit.before_json, audit.after_json,
                       plan.status AS plan_status
                FROM public.xinlan_schedule_change_audit audit
                JOIN public.xinlan_schedule_plan plan
                  ON plan.tenant_id = audit.tenant_id AND plan.id = audit.plan_id
                WHERE audit.tenant_id = :tenant_id
                  AND audit.change_type = 'BATCH_SCHEME_CONFIRMED'
                  AND audit.plan_id IN (
                      SELECT DISTINCT task.plan_id
                      FROM public.xinlan_schedule_task task
                      JOIN public.xinlan_production_batch batch
                        ON batch.tenant_id = task.tenant_id AND batch.id = task.batch_id
                      WHERE task.tenant_id = :tenant_id
                        AND batch.production_order_id = :order_id
                  )
                ORDER BY audit.operated_at DESC, audit.id DESC
                LIMIT 1
                """
            ),
            {"tenant_id": tenant_id, "order_id": context["production_order_id"]},
        )
        audit = audit_result.mappings().first()
        if audit is None:
            return context
        if audit["plan_status"] not in ("TRIAL", "DRAFT"):
            raise CustomException(msg="当前方案已进入正式排产，不能通过重新计算回滚", status_code=400)

        locked_result = await session.execute(
            text(
                """
                SELECT COUNT(*)
                FROM public.xinlan_schedule_task
                WHERE tenant_id = :tenant_id
                  AND plan_id = :plan_id
                  AND (
                      lock_state = 'LOCKED'
                      OR status IN ('RUNNING', 'IN_PROGRESS', 'COMPLETED', 'DONE')
                  )
                """
            ),
            {"tenant_id": tenant_id, "plan_id": int(audit["plan_id"])},
        )
        if int(locked_result.scalar_one() or 0) > 0:
            raise CustomException(msg="当前方案已有锁定或执行中的任务，不能重新计算", status_code=400)

        before_payload = audit["before_json"] if isinstance(audit["before_json"], dict) else {}
        now = datetime.now(timezone.utc)
        task_id_result = await session.execute(
            text(
                """
                SELECT id
                FROM public.xinlan_schedule_task
                WHERE tenant_id = :tenant_id
                  AND plan_id = :plan_id
                """
            ),
            {"tenant_id": tenant_id, "plan_id": int(audit["plan_id"])},
        )
        rollback_task_ids = [int(task_id) for (task_id,) in task_id_result.all()]
        await session.execute(
            text(
                """
                UPDATE public.xinlan_schedule_task
                SET status = 'CANCELLED', lock_state = 'UNLOCKED',
                    updated_time = :now, updated_id = :user_id,
                    version = COALESCE(version, 0) + 1
                WHERE tenant_id = :tenant_id AND plan_id = :plan_id
                """
            ),
            {
                "tenant_id": tenant_id,
                "plan_id": int(audit["plan_id"]),
                "now": now,
                "user_id": user_id,
            },
        )
        # 回滚试排链路必须释放设备、织轴、钢筘和物料预占。
        # 旧流程只取消 task/plan，留下 HELD 资源，会继续阻断其他链路。
        await ScheduleService._release_task_resources(
            session, tenant_id, rollback_task_ids, now
        )
        await session.execute(
            text(
                """
                UPDATE public.xinlan_schedule_plan
                SET status = 'CANCELLED', updated_time = :now, updated_id = :user_id
                WHERE tenant_id = :tenant_id AND id = :plan_id
                """
            ),
            {
                "tenant_id": tenant_id,
                "plan_id": int(audit["plan_id"]),
                "now": now,
                "user_id": user_id,
            },
        )
        await session.execute(
            text(
                """
                DELETE FROM public.xinlan_schedule_lock_event
                WHERE tenant_id = :tenant_id AND plan_id = :plan_id AND action = 'CHAIN'
                """
            ),
            {"tenant_id": tenant_id, "plan_id": int(audit["plan_id"])},
        )

        for batch in before_payload.get("batches", []):
            if batch.get("id") is None or batch.get("status") is None:
                continue
            await session.execute(
                text(
                    """
                    UPDATE public.xinlan_production_batch
                    SET quantity = :quantity, status = :status,
                        updated_time = :now, updated_id = :user_id,
                        version = COALESCE(version, 0) + 1
                    WHERE tenant_id = :tenant_id AND id = :batch_id
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "batch_id": int(batch["id"]),
                    "quantity": Decimal(str(batch.get("quantity") or 0)),
                    "status": batch["status"],
                    "now": now,
                    "user_id": user_id,
                },
            )

        before_order_status = before_payload.get("order_status")
        if before_order_status:
            await session.execute(
                text(
                    """
                    UPDATE public.xinlan_production_order
                    SET status = CAST(:status AS VARCHAR(32)),
                        confirmed_by = CASE
                            WHEN CAST(:status AS VARCHAR(32)) = 'DRAFT' THEN NULL
                            ELSE confirmed_by
                        END,
                        confirmed_at = CASE
                            WHEN CAST(:status AS VARCHAR(32)) = 'DRAFT' THEN NULL
                            ELSE confirmed_at
                        END,
                        updated_time = :now, updated_id = :user_id,
                        version = COALESCE(version, 0) + 1
                    WHERE tenant_id = CAST(:tenant_id AS VARCHAR(32))
                      AND id = CAST(:order_id AS BIGINT)
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "order_id": context["production_order_id"],
                    "status": before_order_status,
                    "now": now,
                    "user_id": user_id,
                },
            )

        for proposal_group, table_name in (
            (before_payload.get("split_proposals", []), "xinlan_split_proposal"),
            (before_payload.get("merge_proposals", []), "xinlan_merge_proposal"),
        ):
            for proposal in proposal_group:
                if proposal.get("id") is None or proposal.get("status") is None:
                    continue
                await session.execute(
                    text(
                        f"""
                        UPDATE public.{table_name}
                        SET status = :status
                        WHERE tenant_id = :tenant_id AND id = :proposal_id
                        """
                    ),
                    {
                        "tenant_id": tenant_id,
                        "proposal_id": int(proposal["id"]),
                        "status": proposal["status"],
                    },
                )

        # 旧版本审计记录没有保存方案前状态，回滚时至少恢复为可重新确认的
        # 建议状态；新版本已有快照时必须完全尊重快照，不能覆盖此前已经
        # 确认的其他建议。
        if "split_proposals" not in before_payload:
            await session.execute(
                text(
                    """
                    UPDATE public.xinlan_split_proposal
                    SET status = 'PROPOSED'
                    WHERE tenant_id = :tenant_id
                      AND production_order_id = :order_id
                      AND status = 'CONFIRMED'
                    """
                ),
                {"tenant_id": tenant_id, "order_id": context["production_order_id"]},
            )
        if "merge_proposals" not in before_payload:
            await session.execute(
                text(
                    """
                    UPDATE public.xinlan_merge_proposal
                    SET status = 'PROPOSED'
                    WHERE tenant_id = :tenant_id
                      AND id IN (
                          SELECT DISTINCT merge_proposal_id
                          FROM public.xinlan_merge_proposal_item
                          WHERE tenant_id = :tenant_id AND production_order_id = :order_id
                      )
                      AND status = 'ACCEPTED'
                    """
                ),
                {"tenant_id": tenant_id, "order_id": context["production_order_id"]},
            )

        rolled_back_snapshot = dict(audit["after_json"] or {})
        rolled_back_snapshot["status"] = "已撤销"
        rolled_back_snapshot["tailBatches"] = []
        rolled_back_snapshot["events"] = list(rolled_back_snapshot.get("events") or []) + [{
            "at": now.isoformat(),
            "text": data.reason or "重新计算拆合缸方案，撤销上一轮未正式排产链路",
        }]
        await session.execute(
            text(
                """
                UPDATE public.xinlan_schedule_change_audit
                SET change_type = 'BATCH_SCHEME_ROLLED_BACK',
                    after_json = CAST(:after_json AS JSONB),
                    reason_text = :reason,
                    operated_by = :user_id, operated_at = :now
                WHERE tenant_id = :tenant_id AND id = :audit_id
                """
            ),
            {
                "tenant_id": tenant_id,
                "audit_id": int(audit["id"]),
                "after_json": json.dumps(rolled_back_snapshot, ensure_ascii=False, default=_json_default),
                "reason": data.reason or "重新计算拆合缸方案，撤销上一轮未正式排产链路",
                "user_id": user_id,
                "now": now,
            },
        )
        await session.flush()
        return await cls.get_order_context(session, tenant_id, production_order_no)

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
        # 批次序号以 APS 批次号末尾的 -P<n> 为准，不能按数据库自增 id 排序。
        # 旧数据可能先写入 P02、后补写 P01，因此 b.id 并不代表批次顺序。
        statement += """
            ORDER BY po.production_order_no,
                     CASE
                       WHEN b.batch_no ~ '-P[0-9]+$'
                         THEN substring(b.batch_no FROM '-P([0-9]+)$')::integer
                       ELSE 2147483647
                     END,
                     b.id
        """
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
    async def withdraw_schedule_chain(
        cls,
        session: AsyncSession,
        tenant_id: str,
        production_order_no: str,
        data: ProductionBatchWithdrawSchema,
        user_id: int | None,
    ) -> dict:
        """Withdraw one confirmation round together with its shared production tasks."""
        plan_id = int(data.plan_id)
        requested_order_no = production_order_no
        requested_ids = set(data.batch_ids or [])
        # A pool member can open the shared chain from its own order card. The
        # confirmation audit belongs to the order that accepted the merge.
        if requested_ids:
            owners = (await session.execute(text("""
                SELECT a.after_json->>'productionOrderNo' AS owner,
                       array_agg(DISTINCT owner_batch.id) AS owner_batches
                FROM public.xinlan_schedule_change_audit a
                CROSS JOIN LATERAL jsonb_array_elements(a.after_json->'batches') item
                CROSS JOIN LATERAL jsonb_array_elements(item->'mergedWith') peer
                JOIN public.xinlan_production_batch b ON b.batch_no=peer->>'batch'
                    OR b.source_plan_no=peer->>'batch'
                JOIN public.xinlan_production_order po ON po.tenant_id=b.tenant_id
                    AND po.id=b.production_order_id
                JOIN public.xinlan_production_batch owner_batch ON owner_batch.tenant_id=b.tenant_id
                    AND (owner_batch.batch_no=item->>'no' OR owner_batch.source_plan_no=item->>'no')
                WHERE a.tenant_id=:tenant_id AND b.tenant_id=a.tenant_id AND a.plan_id=:plan_id
                  AND a.change_type='BATCH_SCHEME_CONFIRMED'
                  AND po.production_order_no=:order_no AND peer->>'order'=:order_no
                  AND a.after_json->>'productionOrderNo'<>:order_no AND b.id=ANY(:batch_ids)
                GROUP BY a.id, a.after_json->>'productionOrderNo'
                HAVING count(DISTINCT b.id)=:batch_count
            """), {"tenant_id": tenant_id, "plan_id": plan_id, "order_no": production_order_no,
                   "batch_ids": sorted(requested_ids), "batch_count": len(requested_ids)})).mappings().all()
            if len(owners) == 1:
                production_order_no = owners[0]["owner"]
                requested_ids = set(owners[0]["owner_batches"])
        # Match chain generation and formal scheduling locks so a concurrent plan,
        # confirmation, adjustment, or unlock cannot race the preflight.
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
            {"key": f"xinlan:production-batch-chain:{tenant_id}:{production_order_no}"},
        )
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
            {"key": f"formal-schedule:{tenant_id}"},
        )
        context = await cls.get_order_context(session, tenant_id, production_order_no)
        if context is None:
            raise CustomException(msg="生产订单不存在", status_code=404)
        order_id = int(context["production_order_id"])
        current_batches_by_no: dict[str, set[int]] = {}
        current_batches_by_id: dict[int, dict] = {}
        for batch in context.get("batches", []):
            if batch.get("id") is None:
                continue
            batch_id = int(batch["id"])
            current_batches_by_id[batch_id] = batch
            for name in (batch.get("batch_no"), batch.get("source_plan_no")):
                if name:
                    current_batches_by_no.setdefault(str(name), set()).add(batch_id)

        audit_rows = (
            await session.execute(
                text(
                    """
                    SELECT a.id, a.tenant_name, a.plan_id, a.before_json, a.after_json,
                           p.status AS plan_status
                    FROM public.xinlan_schedule_change_audit a
                    JOIN public.xinlan_schedule_plan p
                      ON p.tenant_id = a.tenant_id AND p.id = a.plan_id
                    WHERE a.tenant_id = :tenant_id AND a.plan_id = :plan_id
                      AND a.change_type = 'BATCH_SCHEME_CONFIRMED'
                      AND a.after_json ->> 'productionOrderNo' = :production_order_no
                    ORDER BY a.id DESC
                    FOR UPDATE OF a, p
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "plan_id": plan_id,
                    "production_order_no": production_order_no,
                },
            )
        ).mappings().all()
        if not audit_rows:
            raise CustomException(msg="指定方案没有该订单的有效链路确认快照", status_code=404)
        candidates = []
        for candidate in audit_rows:
            candidate_snapshot = candidate["after_json"] if isinstance(candidate["after_json"], dict) else {}
            scope = _resolve_withdraw_snapshot_batch_ids(
                candidate_snapshot,
                current_batches_by_no,
                set(current_batches_by_id),
            )
            if scope is None:
                continue
            candidate_all_ids, candidate_linked_ids = scope
            if requested_ids:
                if requested_ids.issubset(candidate_linked_ids or candidate_all_ids):
                    candidates.append((candidate, candidate_snapshot, candidate_all_ids, candidate_linked_ids))
            elif len(audit_rows) == 1:
                candidates.append((candidate, candidate_snapshot, candidate_all_ids, candidate_linked_ids))
        if len(candidates) != 1:
            if data.batch_ids:
                raise CustomException(
                    msg="所选批次不能唯一对应此方案中的确认轮次，请刷新链路后重试",
                    status_code=409,
                )
            raise CustomException(
                msg="指定方案包含多个确认轮次，请提供 batch_ids 明确撤回范围",
                status_code=409,
            )
        audit, after_snapshot, expected_batch_ids, required_batch_ids = candidates[0]
        if not required_batch_ids and after_snapshot.get("selection") not in {"pool", "unplanned"}:
            raise CustomException(msg="确认快照没有有效链路批次，不能撤回", status_code=409)

        latest_event = (
            await session.execute(
                text(
                    """
                    SELECT id, plan_id, change_type
                    FROM public.xinlan_schedule_change_audit
                    WHERE tenant_id = :tenant_id
                      AND change_type IN ('BATCH_SCHEME_CONFIRMED', 'BATCH_SCHEME_ROLLED_BACK')
                      AND after_json ->> 'productionOrderNo' = :production_order_no
                      AND after_json ->> 'round' = :round
                    ORDER BY id DESC
                    LIMIT 1
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "production_order_no": production_order_no,
                    "round": str(after_snapshot.get("round")),
                },
            )
        ).mappings().first()
        if (latest_event and latest_event["plan_id"] == plan_id
                and latest_event["change_type"] == "BATCH_SCHEME_ROLLED_BACK"):
            return await cls.get_order_context(session, tenant_id, requested_order_no)
        latest_audit_is_selected = bool(
            latest_event
            and int(latest_event["id"]) == int(audit["id"])
            and int(latest_event["plan_id"]) == plan_id
            and latest_event["change_type"] == "BATCH_SCHEME_CONFIRMED"
        )

        task_rows = (
            await session.execute(
                text(
                    """
                    WITH active_tasks AS (
                        SELECT t.id, t.status AS task_status, t.lock_state, t.batch_id,
                               t.task_no, m.machine_type
                        FROM public.xinlan_schedule_task t
                        LEFT JOIN public.xinlan_machine m
                          ON m.tenant_id=t.tenant_id AND m.id=t.machine_id
                        WHERE t.tenant_id = :tenant_id AND t.plan_id = :plan_id
                          AND t.status NOT IN ('CANCELLED', 'CANCELED')
                        FOR UPDATE OF t
                    ), task_batches AS (
                        SELECT id AS task_id, batch_id FROM active_tasks WHERE batch_id IS NOT NULL
                        UNION
                        SELECT t.id, tb.batch_id
                        FROM active_tasks t
                        JOIN public.xinlan_schedule_task_batch tb
                          ON tb.tenant_id = :tenant_id AND tb.task_id = t.id
                        WHERE t.batch_id IS NULL OR upper(t.machine_type) LIKE '%DYE%'
                           OR t.machine_type LIKE '%染%'
                    )
                    SELECT t.id AS task_id, t.task_no, t.task_status, t.lock_state,
                           tb.batch_id, b.production_order_id, b.status AS batch_status,
                           b.actual_started_at, b.actual_finished_at
                    FROM active_tasks t
                    LEFT JOIN task_batches tb ON tb.task_id = t.id
                    LEFT JOIN public.xinlan_production_batch b
                      ON b.tenant_id = :tenant_id AND b.id = tb.batch_id
                    ORDER BY t.id, tb.batch_id
                    """
                ),
                {"tenant_id": tenant_id, "plan_id": plan_id},
            )
        ).mappings().all()
        selected_task_ids, linked_ids = _withdraw_task_scope(task_rows, required_batch_ids)
        selected_ids = set(selected_task_ids)
        normalized_task_rows = [row for row in task_rows if row["task_id"] in selected_ids]
        peer_ids = linked_ids - expected_batch_ids
        if requested_order_no != production_order_no and not set(data.batch_ids).issubset(peer_ids):
            raise CustomException(msg="所选批次的合缸成员关系已变化，请刷新后重试", status_code=409)

        scope_params = {"tenant_id": tenant_id, "batch_ids": sorted(expected_batch_ids | peer_ids)}
        scope_batches = (await session.execute(text("""
            SELECT id, batch_no, quantity, production_order_id, status, actual_started_at, actual_finished_at
            FROM public.xinlan_production_batch
            WHERE tenant_id=:tenant_id AND id=ANY(:batch_ids) ORDER BY id FOR UPDATE
        """), scope_params)).mappings().all()
        if len(scope_batches) != len(scope_params["batch_ids"]):
            raise CustomException(msg="本轮批次或合缸成员已变化，请刷新后重试", status_code=409)
        if any(row["actual_started_at"] or row["actual_finished_at"]
               or row["status"] in {"RUNNING", "COMPLETED", "CLOSED"} for row in scope_batches):
            raise CustomException(msg="本轮批次或合缸成员已执行，不能撤回", status_code=409)
        batch_nos = [row["batch_no"] for row in scope_batches]
        mes_params = {"tenant_id": tenant_id, "batch_nos": batch_nos}
        affected_order_ids = {order_id, *(int(row["production_order_id"]) for row in scope_batches)}
        mes_facts = await load_mes_order_facts(session, tenant_id, sorted(affected_order_ids))
        if any(facts["mes_withdraw_blocked"] for facts in mes_facts.values()):
            raise CustomException(msg="订单或合缸关联订单已下发或正在下发 MES，不能撤回", status_code=409)

        active_plan_ids = {
            int(row[0])
            for row in (
                await session.execute(
                    text("""
                        WITH task_batches AS (
                            SELECT t.tenant_id,t.id AS task_id,t.plan_id,t.batch_id
                            FROM public.xinlan_schedule_task t
                            WHERE t.tenant_id=:tenant_id AND t.status NOT IN ('CANCELLED','CANCELED')
                              AND t.batch_id = ANY(:batch_ids)
                            UNION
                            SELECT t.tenant_id,t.id,t.plan_id,tb.batch_id
                            FROM public.xinlan_schedule_task t
                            JOIN public.xinlan_schedule_task_batch tb
                              ON tb.tenant_id=t.tenant_id AND tb.task_id=t.id
                            WHERE t.tenant_id=:tenant_id AND t.status NOT IN ('CANCELLED','CANCELED')
                              AND tb.batch_id = ANY(:batch_ids)
                        )
                        SELECT DISTINCT p.id
                        FROM task_batches t
                        JOIN public.xinlan_schedule_plan p
                          ON p.tenant_id=t.tenant_id AND p.id=t.plan_id
                        WHERE p.status NOT IN ('CANCELLED','CANCELED')
                    """),
                    {"tenant_id": tenant_id, "batch_ids": sorted(expected_batch_ids | peer_ids)},
                )
            ).all()
        }

        task_ids = sorted(selected_task_ids)
        report_count = 0
        dispatch_count = 0
        if scope_batches:
            report_count = int(
                await session.scalar(
                    text(
                        """
                        SELECT COUNT(*) FROM public.xinlan_production_report
                        WHERE tenant_id = :tenant_id AND (task_id = ANY(:task_ids) OR batch_id = ANY(:batch_ids))
                          AND is_valid = TRUE
                        """
                    ),
                    {**scope_params, "task_ids": task_ids},
                )
                or 0
            )
        if await session.scalar(text("SELECT to_regclass('public.xinlan_mes_csv_dispatch') IS NOT NULL")):
            dispatch_count = int(
                await session.scalar(
                    text(
                        """
                        SELECT COUNT(*) FROM public.xinlan_mes_csv_dispatch d
                        WHERE d.tenant_id = :tenant_id
                          AND d.status NOT IN ('INVALIDATED', 'EXPORTED')
                          AND (d.batch_no = ANY(:batch_nos) OR EXISTS (
                              SELECT 1
                              FROM jsonb_array_elements(d.payload) item,
                                   jsonb_array_elements_text(item -> 'task_ids') task_id
                              WHERE task_id::BIGINT = ANY(:task_ids)
                          ))
                        """
                    ),
                    {**mes_params, "task_ids": task_ids},
                )
                or 0
            )

        reason = _withdraw_block_reason(
            plan_status=str(audit["plan_status"] or "").upper(),
            active_plan_ids=active_plan_ids,
            plan_id=plan_id,
            task_rows=normalized_task_rows,
            report_count=report_count,
            dispatch_count=dispatch_count,
            expected_batch_ids=expected_batch_ids | peer_ids,
            required_batch_ids=required_batch_ids,
            latest_audit_is_selected=latest_audit_is_selected,
        )
        if reason:
            raise CustomException(msg=reason, status_code=409)
        before_payload = audit["before_json"] if isinstance(audit["before_json"], dict) else {}
        # A chain may split one pre-confirmation batch into new batch rows. Match
        # by immutable IDs and restore only pre-round READY/MATERIAL_WAIT rows;
        # newly-created child rows remain as CANCELLED history when the original
        # quantities can be restored without overwriting another round.
        try:
            current_round = int(after_snapshot["round"])
        except (KeyError, TypeError, ValueError):
            raise CustomException(msg="确认快照缺少轮次，不能安全恢复", status_code=409)
        before_candidates = [
            item for item in (before_payload.get("batches") or [])
            if item.get("id") is not None
            and str(item.get("status") or "").upper() in {"READY", "MATERIAL_WAIT"}
        ]
        round_quantities = _withdraw_snapshot_quantities(
            after_snapshot, current_batches_by_no, set(current_batches_by_id),
        )
        if set(round_quantities) != expected_batch_ids:
            raise CustomException(msg="确认快照批次不完整，不能安全撤回", status_code=409)
        # Deferred tails belong to this confirmation even though they have no
        # schedule task. Lock and verify every round batch before restoring it.
        locked_batches = [row for row in scope_batches
                          if row["id"] in expected_batch_ids and row["production_order_id"] == order_id]
        if len(locked_batches) != len(expected_batch_ids):
            raise CustomException(msg="确认批次已变化或不存在，不能安全撤回", status_code=409)
        deferred_ids = expected_batch_ids - required_batch_ids
        deferred_statuses = {"pool": {"READY", "MATERIAL_WAIT"}, "unplanned": {"CANCELLED"}}
        selection = str(after_snapshot.get("selection") or "").lower()
        allowed_deferred = deferred_statuses.get(selection, set())
        if deferred_ids:
            deferred_items = [
                item for item in (after_snapshot.get("tailBatches" if selection == "pool" else "batches") or [])
                if isinstance(item, dict) and not item.get("chainId")
                and item.get("status") == ("waiting" if selection == "pool" else "进入未排数")
            ]
            deferred_quantities = _withdraw_snapshot_quantities(
                {"batches": deferred_items}, current_batches_by_no, set(current_batches_by_id),
            )
            if not allowed_deferred or set(deferred_quantities) != deferred_ids:
                raise CustomException(msg="本轮未建链批次来源不明确，不能安全撤回", status_code=409)
        for batch in locked_batches:
            batch_id = int(batch["id"])
            if Decimal(str(batch["quantity"])) != round_quantities[batch_id]:
                raise CustomException(msg="确认后的批次数量已变化，不能安全撤回", status_code=409)
            if batch_id in deferred_ids and (
                str(batch["status"] or "").upper() not in allowed_deferred
                or batch["actual_started_at"] is not None or batch["actual_finished_at"] is not None
            ):
                raise CustomException(msg="本轮尾批状态已变化，不能安全撤回", status_code=409)
        if deferred_ids:
            active_deferred_tasks = int(await session.scalar(text("""
                SELECT COUNT(DISTINCT t.id) FROM public.xinlan_schedule_task t
                JOIN public.xinlan_schedule_plan p ON p.tenant_id=t.tenant_id AND p.id=t.plan_id
                WHERE t.tenant_id=:tenant_id AND t.status NOT IN ('CANCELLED','CANCELED')
                  AND p.status NOT IN ('CANCELLED','CANCELED')
                  AND (t.batch_id = ANY(:batch_ids) OR EXISTS (
                      SELECT 1 FROM public.xinlan_schedule_task_batch tb
                      WHERE tb.tenant_id=t.tenant_id AND tb.task_id=t.id AND tb.batch_id = ANY(:batch_ids)))
            """), {"tenant_id": tenant_id, "batch_ids": sorted(deferred_ids)}) or 0)
            if active_deferred_tasks:
                raise CustomException(msg="本轮尾批已用于其他有效任务，不能安全撤回", status_code=409)
        snapshot_quantity = sum(round_quantities.values(), Decimal("0"))
        # Prefer exact pre/post batch IDs. The before snapshot can include prior
        # rounds that remain READY, so treating every READY row as this round's
        # source would accidentally restore those earlier batches.
        source_batches = [item for item in before_candidates if int(item["id"]) in expected_batch_ids]
        source_quantity = sum((Decimal(str(item.get("quantity") or 0)) for item in source_batches), Decimal("0"))
        audit_history_rows = (
            await session.execute(
                text("""
                    SELECT id, change_type, after_json
                    FROM public.xinlan_schedule_change_audit
                    WHERE tenant_id = :tenant_id
                      AND change_type IN ('BATCH_SCHEME_CONFIRMED','BATCH_SCHEME_ROLLED_BACK')
                      AND after_json ->> 'productionOrderNo' = :production_order_no
                    ORDER BY id
                """),
                {"tenant_id": tenant_id, "production_order_no": production_order_no},
            )
        ).mappings().all()
        latest_round_events: dict[int, dict] = {}
        for history_row in audit_history_rows:
            history_snapshot = history_row["after_json"] if isinstance(history_row["after_json"], dict) else {}
            try:
                history_round = int(history_snapshot.get("round"))
            except (TypeError, ValueError):
                continue
            latest_round_events[history_round] = history_snapshot
        for round_no, snapshot in latest_round_events.items():
            if not deferred_ids or round_no <= current_round or snapshot.get("status") == "已撤销":
                continue
            later_scope = _resolve_withdraw_snapshot_batch_ids(
                snapshot, current_batches_by_no, set(current_batches_by_id),
            )
            if later_scope is None or deferred_ids.intersection(later_scope[0]):
                raise CustomException(msg="本轮尾批已有后续确认记录，不能安全撤回", status_code=409)
        if not source_batches or source_quantity != snapshot_quantity:
            prior_linked_batch_ids: set[int] = set()
            for history_row in audit_history_rows:
                history_snapshot = history_row["after_json"] if isinstance(history_row["after_json"], dict) else {}
                try:
                    history_round = int(history_snapshot.get("round"))
                except (TypeError, ValueError):
                    continue
                if history_round >= current_round:
                    continue
                scope = _resolve_withdraw_snapshot_batch_ids(
                    history_snapshot,
                    current_batches_by_no,
                    set(current_batches_by_id),
                )
                if scope:
                    prior_linked_batch_ids.update(scope[1])
            source_batches = [
                item for item in before_candidates
                if int(item["id"]) not in prior_linked_batch_ids
            ]
            source_quantity = sum(
                (Decimal(str(item.get("quantity") or 0)) for item in source_batches),
                Decimal("0"),
            )
        if not source_batches or source_quantity != snapshot_quantity:
            # Partial confirmations can allocate less than the pre-round open quantity.
            # Reopen the verified allocated quantities; the balance stays unallocated.
            source_batches = [
                {"id": row["id"], "quantity": row["quantity"],
                 "status": "MATERIAL_WAIT" if current_batches_by_id[row["id"]].get("material_shortage_qty") else "READY"}
                for row in locked_batches
            ]
        source_batch_ids = {int(item["id"]) for item in source_batches}
        if not source_batch_ids.issubset(current_batches_by_id):
            raise CustomException(msg="确认前源批次已不存在，不能安全恢复", status_code=409)
        # Only this round's linked batches belong to the withdrawal operation;
        # the snapshot may also contain unrelated batches from earlier rounds.
        affected_batch_ids = source_batch_ids | expected_batch_ids

        has_later_live_round = any(
            round_no > current_round and snapshot.get("status") != "已撤销"
            for round_no, snapshot in latest_round_events.items()
        )
        other_order_task_count = int(
            await session.scalar(
                text("""
                    WITH task_batches AS (
                        SELECT t.tenant_id,t.id AS task_id,t.batch_id
                        FROM public.xinlan_schedule_task t
                        WHERE t.tenant_id=:tenant_id AND t.status NOT IN ('CANCELLED','CANCELED')
                          AND t.batch_id IS NOT NULL
                        UNION
                        SELECT t.tenant_id,t.id,tb.batch_id
                        FROM public.xinlan_schedule_task t
                        JOIN public.xinlan_schedule_task_batch tb
                          ON tb.tenant_id=t.tenant_id AND tb.task_id=t.id
                        WHERE t.tenant_id=:tenant_id AND t.status NOT IN ('CANCELLED','CANCELED')
                    )
                    SELECT COUNT(DISTINCT t.task_id)
                    FROM task_batches t
                    JOIN public.xinlan_production_batch b
                      ON b.tenant_id=t.tenant_id AND b.id=t.batch_id
                    WHERE t.tenant_id=:tenant_id AND b.production_order_id=:order_id
                      AND NOT (t.task_id = ANY(:task_ids))
                """),
                {"tenant_id": tenant_id, "order_id": order_id, "task_ids": selected_task_ids},
            ) or 0
        )
        restore_order_state = other_order_task_count == 0 and not has_later_live_round
        cancel_plan = all(row["task_id"] in selected_ids for row in task_rows)

        proposal_restores: list[tuple[str, int, str]] = []
        for proposal in (before_payload.get("split_proposals") or []) if restore_order_state else []:
            if proposal.get("id") is not None and proposal.get("status") is not None:
                proposal_restores.append(("xinlan_split_proposal", int(proposal["id"]), proposal["status"]))
        # Only the proposal used by a withdrawn shared task belongs to this operation.
        merge_nos = {
            item["mergeId"] for item in after_snapshot.get("batches") or []
            if item.get("mergeId")
        }
        selected_task_nos = sorted({row["task_no"] for row in normalized_task_rows})
        used_proposals = (await session.execute(text("""
            SELECT p.id FROM public.xinlan_merge_proposal p
            WHERE p.tenant_id=:tenant_id AND p.status='ACCEPTED' AND (
                p.proposal_no=ANY(CAST(:merge_nos AS varchar[])) OR EXISTS (
                    SELECT 1 FROM public.xinlan_schedule_plan pl,
                         jsonb_array_elements(pl.summary->'merge_groups') g
                    WHERE pl.tenant_id=p.tenant_id AND pl.id=:plan_id
                      AND g->>'proposal_no'=p.proposal_no
                      AND g->>'task_no'=ANY(CAST(:task_nos AS varchar[]))))
            FOR UPDATE
        """), {"tenant_id": tenant_id, "plan_id": plan_id, "merge_nos": sorted(merge_nos),
               "task_nos": selected_task_nos})).scalars().all()
        prior_proposals = {p["id"]: p["status"] for p in before_payload.get("merge_proposals") or []}
        for proposal_id in used_proposals:
            proposal_restores.append(("xinlan_merge_proposal", proposal_id,
                                      prior_proposals.get(proposal_id, "PROPOSED")))

        now = datetime.now(timezone.utc)
        async with session.begin_nested():
            await session.execute(
                text(
                    """
                    UPDATE public.xinlan_schedule_task
                    SET status = 'CANCELLED', lock_state = 'UNLOCKED',
                        updated_time = :now, updated_id = :user_id,
                        version = COALESCE(version, 0) + 1
                    WHERE tenant_id = :tenant_id AND id = ANY(:task_ids)
                    """
                ),
                {"tenant_id": tenant_id, "task_ids": task_ids, "now": now, "user_id": user_id},
            )
            await ScheduleService._release_task_resources(session, tenant_id, task_ids, now)
            if cancel_plan:
                await session.execute(
                    text(
                    """
                    UPDATE public.xinlan_schedule_plan
                    SET status = 'CANCELLED', updated_time = :now, updated_id = :user_id,
                        summary = COALESCE(summary, '{}'::jsonb) || CAST(:withdraw_meta AS jsonb)
                    WHERE tenant_id = :tenant_id AND id = :plan_id
                    """
                    ),
                    {
                        "tenant_id": tenant_id,
                        "plan_id": plan_id,
                        "now": now,
                        "user_id": user_id,
                        "withdraw_meta": json.dumps({
                            "withdrawn_at": now.isoformat(),
                            "withdrawn_by": user_id,
                            "withdraw_reason": data.reason,
                        }),
                    },
                )

            # Restore only the batch numbers recorded by this round. Older rounds
            # can share a production order, so restoring every before_json batch
            # would overwrite their later status changes.
            if peer_ids:
                # Source-order tails came from the candidate pool. Keep quantities and
                # return each to its current material state after releasing its tasks.
                await session.execute(text("""
                    UPDATE public.xinlan_production_batch b
                    SET status = CASE WHEN EXISTS (
                        SELECT 1 FROM public.xinlan_purchase_requirement r
                        WHERE r.tenant_id=b.tenant_id AND r.batch_id=b.id
                          AND r.shortage_qty > r.received_qty
                    ) THEN 'MATERIAL_WAIT' ELSE 'READY' END,
                        updated_time=:now, updated_id=:user_id, version=COALESCE(b.version,0)+1
                    WHERE b.tenant_id=:tenant_id AND b.id=ANY(:peer_ids)
                """), {"tenant_id": tenant_id, "peer_ids": sorted(peer_ids), "now": now, "user_id": user_id})
            for before in source_batches:
                await session.execute(
                    text(
                        """
                        UPDATE public.xinlan_production_batch
                        SET quantity = :quantity, status = :status,
                            updated_time = :now, updated_id = :user_id,
                            version = COALESCE(version, 0) + 1
                        WHERE tenant_id = :tenant_id AND id = :batch_id
                        """
                    ),
                    {
                        "tenant_id": tenant_id,
                        "batch_id": int(before["id"]),
                        "quantity": Decimal(str(before.get("quantity") or 0)),
                        "status": before["status"],
                        "now": now,
                        "user_id": user_id,
                    },
                )
            generated_batch_ids = expected_batch_ids - source_batch_ids
            if generated_batch_ids:
                await session.execute(
                    text(
                        """
                        UPDATE public.xinlan_production_batch
                        SET status = 'CANCELLED', updated_time = :now,
                            updated_id = :user_id,
                            version = COALESCE(version, 0) + 1
                        WHERE tenant_id = :tenant_id AND id = ANY(:batch_ids)
                        """
                    ),
                    {
                        "tenant_id": tenant_id,
                        "batch_ids": sorted(generated_batch_ids),
                        "now": now,
                        "user_id": user_id,
                    },
                )

            before_order_status = before_payload.get("order_status")
            if before_order_status and restore_order_state:
                await session.execute(
                    text(
                        """
                        UPDATE public.xinlan_production_order
                        SET status = CAST(:status AS VARCHAR(32)),
                            confirmed_by = CASE WHEN :status = 'DRAFT' THEN NULL ELSE confirmed_by END,
                            confirmed_at = CASE WHEN :status = 'DRAFT' THEN NULL ELSE confirmed_at END,
                            updated_time = :now, updated_id = :user_id,
                            version = COALESCE(version, 0) + 1
                        WHERE tenant_id = :tenant_id AND id = :order_id
                        """
                    ),
                    {
                        "tenant_id": tenant_id,
                        "order_id": order_id,
                        "status": before_order_status,
                        "now": now,
                        "user_id": user_id,
                    },
                )

            for table_name, proposal_id, proposal_status in proposal_restores:
                await session.execute(
                    text(
                        f"""
                        UPDATE public.{table_name}
                        SET status = :status
                        WHERE tenant_id = :tenant_id AND id = :proposal_id
                        """
                    ),
                    {
                        "tenant_id": tenant_id,
                        "proposal_id": proposal_id,
                        "status": proposal_status,
                    },
                )

            # Keep original CHAIN events and append explicit withdrawal events.
            for batch_id in sorted(affected_batch_ids | peer_ids):
                batch = current_batches_by_id.get(batch_id, {})
                await session.execute(
                    text(
                        """
                        INSERT INTO public.xinlan_schedule_lock_event (
                            tenant_id, tenant_name, event_no, batch_id, plan_id,
                            action, reason_code, reason_text, operated_by, operated_at
                        ) VALUES (
                            :tenant_id, :tenant_name, :event_no, :batch_id, :plan_id,
                            'WITHDRAW', 'CHAIN_WITHDRAWN', :reason, :user_id, :now
                        )
                        """
                    ),
                    {
                        "tenant_id": tenant_id,
                        "tenant_name": batch.get("tenant_name") or audit["tenant_name"],
                        "event_no": f"WITHDRAW-{plan_id}-{batch_id}-{uuid4().hex[:8]}",
                        "batch_id": batch_id,
                        "plan_id": plan_id,
                        "reason": data.reason,
                        "user_id": user_id,
                        "now": now,
                    },
                )

            withdrawn_snapshot = dict(after_snapshot)
            withdrawn_snapshot["status"] = "已撤销"
            withdrawn_snapshot["withdrawnPlanId"] = plan_id
            withdrawn_snapshot["withdrawnAt"] = now.isoformat()
            withdrawn_snapshot["withdrawnBy"] = str(user_id or "system")
            withdrawn_snapshot["events"] = list(withdrawn_snapshot.get("events") or []) + [{
                "at": now.isoformat(),
                "text": data.reason,
            }]
            await session.execute(
                text(
                    """
                    INSERT INTO public.xinlan_schedule_change_audit (
                        tenant_id, tenant_name, plan_id, task_id, change_type,
                        before_json, after_json, reason_text, operated_by, operated_at, created_time
                    ) VALUES (
                        :tenant_id, :tenant_name, :plan_id, NULL, 'BATCH_SCHEME_ROLLED_BACK',
                        CAST(:before_json AS jsonb), CAST(:after_json AS jsonb),
                        :reason, :user_id, :now, :now
                    )
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "tenant_name": audit["tenant_name"],
                    "plan_id": plan_id,
                    "before_json": json.dumps(after_snapshot, ensure_ascii=False, default=_json_default),
                    "after_json": json.dumps(withdrawn_snapshot, ensure_ascii=False, default=_json_default),
                    "reason": data.reason,
                    "user_id": user_id,
                    "now": now,
                },
            )
            await assert_order_budget(session, tenant_id, {order_id} | {row["production_order_id"] for row in normalized_task_rows})
            await session.flush()

        return await cls.get_order_context(session, tenant_id, requested_order_no)

    @staticmethod
    async def get_order_context(
        session: AsyncSession, tenant_id: str, production_order_no: str
    ) -> dict | None:
        """返回生产批次确认页面需要的真实批次、建议和历史数据。"""
        batches_result = await session.execute(
            text(
                str(_BATCH_SELECT)
                + """
                  AND po.production_order_no = :production_order_no
                  ORDER BY CASE
                             WHEN b.batch_no ~ '-P[0-9]+$'
                               THEN substring(b.batch_no FROM '-P([0-9]+)$')::integer
                             ELSE 2147483647
                           END,
                           b.id
                """
            ),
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
                  -- 只有当前仍存在待备料批次，且建议总量与当前待备料数量
                  -- 完全一致时，拆分建议才是当前方案；已确认、已排产或
                  -- 数量已经变化的记录只保留在数据库中作历史，不能再次参与页面计算。
                  AND p.status IN ('PROPOSED', 'DRAFT')
                  AND EXISTS (
                      SELECT 1
                      FROM public.xinlan_production_batch current_batch
                      WHERE current_batch.tenant_id = p.tenant_id
                        AND current_batch.production_order_id = p.production_order_id
                        AND current_batch.status = 'MATERIAL_WAIT'
                        AND current_batch.quantity > 0
                  )
                  AND p.total_quantity = COALESCE((
                      SELECT SUM(current_batch.quantity)
                      FROM public.xinlan_production_batch current_batch
                      WHERE current_batch.tenant_id = p.tenant_id
                        AND current_batch.production_order_id = p.production_order_id
                        AND current_batch.status = 'MATERIAL_WAIT'
                  ), 0)
                ORDER BY p.id, i.split_seq
                """
            ),
            {"tenant_id": tenant_id, "order_id": order_id},
        )
        split_rows = [_as_dict(row) for row in split_result.mappings().all()]

        merge_result = await session.execute(
            text(
                """
                WITH candidate AS (
                    SELECT p.id, p.proposal_no, p.total_quantity, p.score, p.risk_level, p.status,
                           CASE WHEN p.risk_level = 'HIGH' THEN 1 ELSE 0 END AS risk_class,
                           row_number() OVER (
                               -- 有效候选与超上限备选分别排名、分别限量，保证容量内的
                               -- 候选先占满展示位；同组内已确认方案优先，其余按合缸
                               -- 总量从大到小。
                               PARTITION BY CASE WHEN p.risk_level = 'HIGH' THEN 1 ELSE 0 END
                               ORDER BY CASE WHEN p.status IN
                                   ('ACCEPTED', 'CONFIRMED', 'PRECONFIRMED') THEN 0 ELSE 1 END,
                                   CASE WHEN EXISTS (
                                       SELECT 1
                                       FROM public.xinlan_production_order target_order
                                       JOIN public.xinlan_sales_order_line target_line
                                         ON target_line.tenant_id = target_order.tenant_id
                                        AND target_line.id = target_order.sales_order_line_id
                                       JOIN public.xinlan_merge_proposal_item other_item
                                         ON other_item.tenant_id = p.tenant_id
                                        AND other_item.merge_proposal_id = p.id
                                        AND other_item.production_order_id <> target_order.id
                                       JOIN public.xinlan_production_order other_order
                                         ON other_order.tenant_id = other_item.tenant_id
                                        AND other_order.id = other_item.production_order_id
                                       JOIN public.xinlan_sales_order_line other_line
                                         ON other_line.tenant_id = other_order.tenant_id
                                        AND other_line.id = other_order.sales_order_line_id
                                       LEFT JOIN public.xinlan_sales_order so ON so.tenant_id = target_line.tenant_id AND so.id = target_line.sales_order_id
                                       LEFT JOIN public.xinlan_product ptarget ON ptarget.tenant_id = target_line.tenant_id AND ptarget.id = target_line.product_id
                                       LEFT JOIN public.xinlan_sales_order oso ON oso.tenant_id = other_line.tenant_id AND oso.id = other_line.sales_order_id
                                       LEFT JOIN public.xinlan_product pother ON pother.tenant_id = other_line.tenant_id AND pother.id = other_line.product_id
                                       LEFT JOIN LATERAL (
                                           """ + ORDER_CARD_SELECT.replace("po.", "target_order.").replace("sol.", "target_line.").replace("p.", "ptarget.") + """
                                       ) target_card ON TRUE
                                       LEFT JOIN LATERAL (
                                           """ + ORDER_CARD_SELECT.replace("po.", "other_order.").replace("sol.", "other_line.").replace("so.", "oso.").replace("p.", "pother.") + """
                                       ) other_card ON TRUE
                                       WHERE target_order.tenant_id = p.tenant_id
                                         AND target_order.id = :order_id
                                         AND target_line.sales_order_id IS NOT NULL
                                         AND other_line.sales_order_id = target_line.sales_order_id
                                         AND NULLIF(TRIM(ptarget.product_code), '') IS NOT NULL
                                         AND ptarget.product_code = pother.product_code
                                         AND NULLIF(TRIM(target_card.warp_color), '') IS NOT NULL
                                         AND NULLIF(TRIM(other_card.warp_color), '') IS NOT NULL
                                         AND TRIM(target_card.warp_color) = TRIM(other_card.warp_color)
                                   ) THEN 0 ELSE 1 END,
                                   p.total_quantity DESC NULLS LAST, p.id
                           ) AS rank_no
                    FROM public.xinlan_merge_proposal p
                    WHERE p.tenant_id = :tenant_id
                      AND p.status IN ('PROPOSED', 'DRAFT', 'ACCEPTED', 'CONFIRMED', 'PRECONFIRMED')
                      AND EXISTS (
                          SELECT 1 FROM public.xinlan_merge_proposal_item current_item
                          WHERE current_item.tenant_id = p.tenant_id
                            AND current_item.merge_proposal_id = p.id
                            AND current_item.production_order_id = :order_id
                      )
                )
                SELECT p.id, p.proposal_no, p.total_quantity, p.score, p.risk_level, p.status,
                       i.production_order_id AS member_production_order_id,
                       pending_member_batch.quantity AS member_quantity,
                       i.quantity AS proposal_member_quantity,
                       member_order.production_order_no AS member_production_order_no,
                       pending_member_batch.batch_no AS member_batch_no,
                       (pending_member_batch.id IS NOT NULL) AS member_has_pending_batch,
                       -- 来源是否仍然是“已确认入池”的尾量：页面据此判断候选能否
                       -- 直接确认建链（未确认来源只能算预选方案）。
                       COALESCE(
                           member_scheme.selection = 'pool'
                           AND member_scheme.scheme_status <> '已撤销'
                           AND EXISTS (
                               SELECT 1
                               FROM jsonb_array_elements(
                                   COALESCE(member_scheme.tails, '[]'::jsonb)
                               ) AS tail
                               WHERE tail ->> 'no' = pending_member_batch.batch_no
                                 AND tail ->> 'status' = 'waiting'
                           ),
                           FALSE
                       ) AS member_confirmed
                FROM candidate p
                JOIN public.xinlan_merge_proposal_item i
                  ON i.tenant_id = :tenant_id AND i.merge_proposal_id = p.id
                LEFT JOIN public.xinlan_production_order member_order
                  ON member_order.tenant_id = i.tenant_id AND member_order.id = i.production_order_id
                LEFT JOIN LATERAL (
                    -- 提案明细表没有批次号字段，只能按「该订单当前未排产批次中数量
                    -- 完全一致的那一个」回表定位。原实现取 ORDER BY b.id LIMIT 1，
                    -- 会把尾量明细匹配到该订单的整缸批次上，导致合法候选被误判失配。
                    SELECT b.id, b.batch_no, b.quantity
                    FROM public.xinlan_production_batch b
                    WHERE b.tenant_id = i.tenant_id
                      AND b.production_order_id = i.production_order_id
                      AND NOT EXISTS (
                          SELECT 1 FROM public.xinlan_schedule_task t
                          JOIN public.xinlan_schedule_plan pl
                            ON pl.tenant_id=t.tenant_id AND pl.id=t.plan_id
                          WHERE t.tenant_id=b.tenant_id
                            AND t.status NOT IN ('CANCELLED','CANCELED')
                            AND pl.status NOT IN ('CANCELLED','CANCELED')
                            AND (t.batch_id=b.id OR EXISTS (
                                SELECT 1 FROM public.xinlan_schedule_task_batch tb
                                WHERE tb.tenant_id=t.tenant_id AND tb.task_id=t.id AND tb.batch_id=b.id))
                            AND EXISTS (
                                SELECT 1 FROM public.xinlan_schedule_change_audit a
                                WHERE a.tenant_id=pl.tenant_id AND a.plan_id=pl.id
                                  AND a.change_type='BATCH_SCHEME_CONFIRMED'
                                  AND COALESCE(a.after_json->>'status','') <> '已撤销')
                      )
                      AND b.status IN ('MATERIAL_WAIT', 'READY')
                      AND b.quantity > 0
                      AND b.quantity = i.quantity
                    ORDER BY b.id
                    LIMIT 1
                ) pending_member_batch ON TRUE
                LEFT JOIN LATERAL (
                    -- 取该来源订单最新一次方案快照，用于判断它的尾量是否仍在
                    -- 合缸候选池里等待（member_confirmed）。
                    SELECT a.after_json ->> 'selection' AS selection,
                           a.after_json ->> 'status' AS scheme_status,
                           a.after_json -> 'tailBatches' AS tails
                    FROM public.xinlan_schedule_change_audit a
                    WHERE a.tenant_id = i.tenant_id
                      AND a.change_type IN ('BATCH_SCHEME_CONFIRMED', 'BATCH_SCHEME_ROLLED_BACK')
                      AND a.after_json IS NOT NULL
                      AND a.after_json ->> 'productionOrderNo' = member_order.production_order_no
                    ORDER BY a.operated_at DESC, a.id DESC
                    LIMIT 1
                ) member_scheme ON TRUE
                -- 一个订单最多展示合缸总量最大的前几条有效方案，以及额外几条
                -- 超上限备选，避免作为来源被反复引用时堆出一长串候选。
                WHERE (
                    (p.risk_class = 0 AND p.rank_no <= :max_candidates)
                    OR (p.risk_class = 1 AND p.rank_no <= :max_over_capacity_candidates)
                  )
                  AND pending_member_batch.id IS NOT NULL
                  AND i.production_order_id <> :order_id
                ORDER BY p.risk_class, p.rank_no, i.production_order_id
                """
            ),
            {
                "tenant_id": tenant_id,
                "order_id": order_id,
                "max_candidates": _MERGE_MAX_CANDIDATES,
                "max_over_capacity_candidates": _MERGE_MAX_OVER_CAPACITY_CANDIDATES,
            },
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
                WHERE tenant_id = :tenant_id AND (
                    task_id IN (
                        SELECT t.id FROM public.xinlan_schedule_task t
                        JOIN public.xinlan_production_batch b
                          ON b.tenant_id = t.tenant_id AND b.id = t.batch_id
                        WHERE t.tenant_id = :tenant_id AND b.production_order_id = :order_id
                    )
                    OR (
                        change_type IN ('BATCH_SCHEME_CONFIRMED', 'BATCH_SCHEME_ROLLED_BACK')
                        AND plan_id IN (
                            SELECT DISTINCT t.plan_id
                            FROM public.xinlan_schedule_task t
                            JOIN public.xinlan_production_batch b
                              ON b.tenant_id = t.tenant_id AND b.id = t.batch_id
                            WHERE t.tenant_id = :tenant_id AND b.production_order_id = :order_id
                        )
                    )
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
                       po.planning_due_date,
                       po.status, po.confirmed_by, po.confirmed_at,
                       so.sales_order_no, so.contract_no, so.order_date, so.promised_date, so.promised_at, so.priority_level,
                       so.color_number,
                       so.salesperson_name, so.delivery_mode,
                       sol.id AS sales_order_line_id, sol.line_no, sol.product_id,
                       sol.color_code, sol.quantity AS sales_order_quantity,
                       c.customer_code, c.customer_name,
                       p.product_code, p.product_name, p.product_category, p.specification,
                       p.default_color, p.standard_width, p.width_unit,
                       r.route_code, r.route_version, r.version AS route_revision, r.status AS route_status,
                       card.product_spec, card.ends_per_dent, card.warp_color,
                       card.warp_yarns, card.weft_yarns, card.reed_spec, card.loom_width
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
                -- 订单工艺卡（ERP 订单明细口径）：卡片上「钢筘 … 入」用的穿入数与成品规格，
                -- 以及「指定纱线」用的经/纬纱线明细（每位含纱支与类型）。
                -- 优先按 Oracle 明细 IDKEY 取卡；旧数据只允许同订单同产品唯一匹配。
                LEFT JOIN LATERAL (
"""
                + ORDER_CARD_SELECT
                + """
                ) card ON true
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
                SELECT b.route_id, b.route_version,
                       CASE
                         WHEN b.technical_owner_name IN ('待技术部登记', '模拟数据（待技术部登记）')
                           THEN COALESCE(NULLIF(TRIM(u.name), ''), b.technical_owner_name)
                         ELSE b.technical_owner_name
                       END AS technical_owner_name,
                       b.bound_at, b.status, b.remark
                FROM public.xinlan_production_order_process_binding b
                LEFT JOIN public.sys_user u
                  ON u.tenant_id = b.tenant_id
                 AND u.id = COALESCE(b.created_id, b.updated_id)
                WHERE b.tenant_id = :tenant_id AND b.production_order_id = :order_id AND b.status = 'ACTIVE'
                ORDER BY b.bound_at DESC, b.id DESC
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
                       warp.specification AS warp_material_specification,
                       p.preferred_loom_type, p.preparation_minutes, p.quality_requirement,
                       warp.material_code AS warp_material_code, warp.material_name AS warp_material_name,
                       weft.material_code AS weft_material_code, weft.material_name AS weft_material_name,
                       beam.beam_code,
                       coalesce(tech_beam.beam_specification, beam.specification) AS beam_specification,
                       coalesce(tech_beam.beam_type, beam.beam_type, p.beam_type) AS beam_type,
                       beam.width AS beam_width,
                       comb.comb_code, comb.specification AS comb_specification,
                       comb.comb_no, comb.width AS comb_width
                FROM public.xinlan_product_scheduling_parameter p
                LEFT JOIN public.xinlan_material warp
                  ON warp.tenant_id = p.tenant_id AND warp.id = p.warp_material_id
                LEFT JOIN public.xinlan_material weft
                  ON weft.tenant_id = p.tenant_id AND weft.id = p.weft_material_id
                LEFT JOIN public.xinlan_beam beam
                  ON beam.tenant_id = p.tenant_id AND beam.id = p.beam_id
                LEFT JOIN LATERAL (
                    SELECT NULLIF(trim(k.zhizhoulei), '') AS beam_type,
                           NULLIF(trim(k.guige), '') AS beam_specification
                    FROM stg.stg_raw_x_zhizaozhizhougongyika k
                    WHERE NULLIF(trim(:item_c_spec), '') IS NOT NULL
                      AND NULLIF(trim(k.guige), '') IS NOT NULL
                      AND upper(trim(k.guige)) = upper(trim(:item_c_spec))
                      AND NULLIF(trim(k.zhizhoulei), '') IS NOT NULL
                    ORDER BY CASE WHEN upper(coalesce(k.status, '')) IN ('已上机', 'ACTIVE', '有效') THEN 0 ELSE 1 END,
                             k.etl_ts DESC NULLS LAST, k.id DESC NULLS LAST
                    LIMIT 1
                ) tech_beam ON TRUE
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
                "item_c_spec": order_row.get("product_spec") if order_row else None,
            },
        )
        scheduling_parameters = parameter_result.mappings().first()

        # 工艺卡由当前生产批次使用的路线和工序组成，页面不再依赖原型内置的模拟工艺。
        operation_result = await session.execute(
            text(
                """
                SELECT o.id AS operation_id, o.operation_id AS operation_ref_id, o.seq_no,
                       op.operation_code,
                       op.operation_name, o.duration_mode,
                       o.standard_qty, o.quantity_unit, o.standard_minutes,
                       o.setup_minutes, o.changeover_minutes, o.min_transfer_minutes,
                       o.rate_m_per_min, o.rate_source,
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

        # 候选资源来自产品-工序-设备映射，再由设备所属车间反查车间名称。
        # 设备能力在系统设置里是按面料类别维护的，新开发色号自身往往没有历史
        # 映射；页面必须和排产用同一口径（本产品 + 同面料类别产品）才能显示
        # 正式排产真正会用的候选设备。工序只取当前路线上的，与排产按工序取候选
        # 一致；同一工序同一设备只保留一行，本产品自己的映射优先。
        product_id = order_row["product_id"] if order_row else None
        scope_ids = {int(product_id)} if product_id is not None else set()
        product_category = str(order_row["product_category"] or "").strip() if order_row else ""
        if product_category:
            scope_ids.update(
                int(value)
                for value in (
                    await session.execute(
                        text(
                            """
                            SELECT id FROM public.xinlan_product
                            WHERE tenant_id = :tenant_id
                              AND NULLIF(btrim(product_category), '') = :category
                            """
                        ),
                        {"tenant_id": tenant_id, "category": product_category},
                    )
                ).scalars().all()
            )
        route_operation_ids = sorted({
            int(row["operation_ref_id"]) for row in operations
            if row.get("operation_ref_id") is not None
        })
        resource_result = await session.execute(
            text(
                """
                SELECT DISTINCT ON (m.operation_id, m.resource_type, m.resource_code)
                       m.operation_id, m.resource_type, m.resource_code, m.mapping_type,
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
                WHERE m.tenant_id = :tenant_id AND m.status = 'ACTIVE'
                  AND m.product_id = ANY(CAST(:scope_ids AS BIGINT[]))
                  AND m.operation_id = ANY(CAST(:operation_ids AS BIGINT[]))
                ORDER BY m.operation_id, m.resource_type, m.resource_code,
                         CASE WHEN m.product_id = :product_id THEN 0 ELSE 1 END, m.id
                """
            ),
            {
                "tenant_id": tenant_id,
                "product_id": product_id,
                "scope_ids": sorted(scope_ids),
                "operation_ids": route_operation_ids,
            },
        )
        resource_candidates = [_as_dict(row) for row in resource_result.mappings().all()]

        # 一个订单可能同时出现在草稿和已确认计划中，页面优先显示已确认计划汇总。
        task_result = await session.execute(
            text(
                """
                SELECT plan.plan_no, plan.plan_name, plan.status AS plan_status,
                       COUNT(task.id) AS task_count,
                       MIN(task.start_at) AS first_start_at, MAX(task.end_at) AS last_end_at
                FROM public.xinlan_schedule_plan plan
                JOIN public.xinlan_schedule_task task
                  ON task.tenant_id = plan.tenant_id AND task.plan_id = plan.id
                JOIN public.xinlan_production_batch batch
                  ON batch.tenant_id = task.tenant_id AND batch.id = task.batch_id
                WHERE plan.tenant_id = :tenant_id
                  AND plan.status NOT IN ('CANCELLED', 'CANCELED')
                  AND batch.production_order_id = :order_id
                GROUP BY plan.id, plan.plan_no, plan.plan_name, plan.status, plan.generated_at
                ORDER BY CASE WHEN plan.status = 'CONFIRMED' THEN 0 ELSE 1 END,
                         plan.generated_at DESC, plan.id DESC
                """
            ),
            {"tenant_id": tenant_id, "order_id": order_id},
        )
        task_plan_summary = [_as_dict(row) for row in task_result.mappings().all()]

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

        scheme_history_result = await session.execute(
            text(
                """
                SELECT id, plan_id, change_type, before_json, after_json,
                       reason_text, operated_by, operated_at
                FROM (
                    SELECT DISTINCT ON (
                        after_json ->> 'productionOrderNo',
                        after_json ->> 'round'
                    )
                           id, plan_id, change_type, before_json, after_json,
                           reason_text, operated_by, operated_at
                    FROM public.xinlan_schedule_change_audit
                    WHERE tenant_id = :tenant_id
                      AND change_type IN ('BATCH_SCHEME_CONFIRMED', 'BATCH_SCHEME_ROLLED_BACK')
                      -- 同一轮可能因旧方案被替换而产生 carry audit；carry
                      -- 不是新业务轮次，只保留该轮最新快照，避免历史重复。
                      AND after_json ->> 'productionOrderNo' = :production_order_no
                    ORDER BY after_json ->> 'productionOrderNo',
                             after_json ->> 'round', operated_at DESC, id DESC
                ) latest_round
                ORDER BY operated_at, id
                """
            ),
            {"tenant_id": tenant_id, "order_id": order_id, "production_order_no": production_order_no},
        )
        scheme_history_rows = [_as_dict(row) for row in scheme_history_result.mappings().all()]
        scheme_history = [
            row["after_json"]
            for row in scheme_history_rows
            if (
                isinstance(row.get("after_json"), dict)
                and row["after_json"].get("status") != "已撤销"
            )
        ]

        latest_scheme_history = scheme_history[-1] if scheme_history else {}
        persisted_tail_batches = [
            tail
            for tail in latest_scheme_history.get("tailBatches", [])
            if isinstance(tail, dict)
        ]
        # 数据库中数量小于固定容量的批次只是拆合缸方案输入，不能直接当作
        # 正式尾量批次。只有确认快照里的 tailBatches 才能进入“尾量批次”页。
        # 这样订单尚未确认方案时不会提前出现尾量记录；历史旧数据没有快照
        # 时也不会把演示批次误报为正式尾量。
        tail_batches = persisted_tail_batches
        active_batches = ProductionBatchService._active_batch_rows({"batches": batches})
        quantity_summary = {
            "order_quantity": order_row["quantity"] if order_row else None,
            "batch_quantity": sum((row["quantity"] for row in active_batches), Decimal("0")),
            "batch_count": len(active_batches),
            "material_shortage_qty": sum(
                (row["material_shortage_qty"] for row in active_batches), Decimal("0")
            ),
            "confirmed_batch_count": sum(row["status"] in ("READY", "SCHEDULED") for row in active_batches),
            "pending_batch_count": sum(row["status"] == "MATERIAL_WAIT" for row in active_batches),
        }

        context = {
            "production_order_no": production_order_no,
            "production_order_id": order_id,
            "production_order": _as_dict(order_row) if order_row else None,
            "sales_order": {
                key: order_row[key]
                for key in (
                    "sales_order_no", "contract_no", "order_date", "promised_date", "promised_at", "priority_level",
                    "salesperson_name", "delivery_mode", "color_number",
                )
            } if order_row else None,
            "customer": {
                key: order_row[key] for key in ("customer_code", "customer_name")
            } if order_row else None,
            "product": {
                key: order_row[key]
                for key in ("product_id", "product_code", "product_name", "product_category", "specification", "default_color", "standard_width", "width_unit")
            } if order_row else None,
            "order_detail": {
                key: order_row[key]
                for key in ("sales_order_line_id", "line_no", "color_code", "sales_order_quantity", "quantity_unit")
            } if order_row else None,
            # 订单工艺卡原值：成品规格、钢筘要求（筘号 KOHAO / 穿入数 RUKO / 筘幅 KOFU）与经/纬纱线明细
            "order_process_card": {
                key: order_row[key]
                for key in ("product_spec", "ends_per_dent", "warp_color", "warp_yarns", "weft_yarns",
                            "reed_spec", "loom_width")
            } if order_row else None,
            "process_card": {
                "route_id": route_id,
                "route_code": order_row["route_code"] if order_row else None,
                "route_version": order_row["route_version"] if order_row else None,
                "route_revision": order_row["route_revision"] if order_row else None,
                "route_status": order_row["route_status"] if order_row else None,
                "operations": operations,
            },
            "batch_capacity": max_batch_qty,
            "process_binding": _as_dict(process_binding) if process_binding else None,
            "scheduling_parameters": _as_dict(scheduling_parameters) if scheduling_parameters else None,
            "resource_candidates": resource_candidates,
            "task_plan_summary": task_plan_summary,
            "batches": batches,
            "split_proposals": split_rows,
            "merge_proposals": merge_rows,
            "tail_batches": tail_batches,
            "scheme_history": scheme_history,
            "scheme_history_all": [row["after_json"] for row in scheme_history_rows
                                   if isinstance(row.get("after_json"), dict)],
            "quantity_summary": quantity_summary,
            "history": [_as_dict(row) for row in history_result.mappings().all()],
        }
        stage_facts = await load_production_stage_facts(session, tenant_id, [order_id])
        context["production_stage_facts"] = stage_facts.get(order_id)
        context["production_stage"] = (
            stage_facts[order_id]["production_stage"] if order_id in stage_facts else "待确认"
        )
        await apply_batch_capacities(session, tenant_id, [context])
        return (await project_contexts(session, tenant_id, [context]))[0]

    @staticmethod
    def _effective_batch_capacity(context: dict, override: Decimal | None = None) -> Decimal:
        """单批容量：计划员在页面上设定的值优先，其次才是产品资源映射的参考值。"""
        if override is not None and Decimal(str(override)) > 0:
            return Decimal(str(override))
        return Decimal(str(context.get("batch_capacity") or 0))

    @staticmethod
    def _open_quantity(context: dict) -> Decimal:
        """未锁定数量 = 订单数量 - 已正式排产/已完工数量。"""
        order_quantity = Decimal(str((context.get("production_order") or {}).get("quantity") or 0))
        locked = sum(
            (
                Decimal(str(row.get("quantity") or 0))
                for row in context.get("batches", [])
                if row.get("status") in ("SCHEDULED", "COMPLETED")
            ),
            Decimal("0"),
        )
        return max(Decimal("0"), order_quantity - locked)

    @classmethod
    def _tail_quantity(cls, context: dict, capacity: Decimal) -> Decimal:
        """本轮尾量：按容量优先拆分后不足一整缸的那一批；无尾量返回 0。"""
        if capacity <= 0:
            return Decimal("0")
        quantities = _canonical_split_quantities(cls._open_quantity(context), capacity)
        if not quantities:
            return Decimal("0")
        last = quantities[-1]
        return last if last < capacity else Decimal("0")

    @classmethod
    async def refresh_merge_proposals(
        cls,
        session: AsyncSession,
        tenant_id: str,
        production_order_no: str,
        user_id: int | None,
        batch_capacity: Decimal | None = None,
        batch_rules: dict | None = None,
        source_rows: list | None = None,
    ) -> int:
        """按已入池的相容尾量，为该生产订单重建合缸候选，返回生成的提案数。

        容量内的组合是有效候选；装不下的单来源组合也落库，作为页面只读的
        「超上限备选」，便于计划员比较后调整单批容量。

        幂等：同一 (本单, 来源单) 组合只保留一条 PROPOSED 提案；不再成立的旧
        草案转为 REJECTED 作审计，已 ACCEPTED/CONFIRMED 的提案不会被改写。
        单批容量以页面传入值为准，未传时才回退到产品资源映射的参考值。
        合缸兼容条件（颜色 / 工艺 / 交期差窗口）取系统设置的并缸推荐规则；
        批量重算的调用方可以把已读到的 batch_rules 传进来，避免逐单重复读参数。
        """
        context = await cls.get_order_context(session, tenant_id, production_order_no)
        if context is None:
            return 0
        order_id = int(context["production_order_id"])
        order = context.get("production_order") or {}
        capacity = cls._effective_batch_capacity(context, batch_capacity)
        tail_quantity = cls._tail_quantity(context, capacity)

        # 先按销售订单及交期把能装进一缸的来源挑出来：一条方案就是「一缸」，装不下的
        # 跳过它继续尝试更小的来源，尽量把这一缸填满。
        compatible: list[dict] = []
        if tail_quantity > 0:
            rules = (
                batch_rules
                if batch_rules is not None
                else await _read_batch_rules(session, tenant_id)
            )
            if source_rows is None:
                source_result = await session.execute(
                    _MERGE_SOURCE_SELECT,
                    {
                        "tenant_id": tenant_id,
                        "production_order_no": production_order_no,
                        "due_window_days": _merge_due_window_days(rules),
                        "color_strict": _merge_color_strict(rules),
                        "process_check": _merge_process_check(rules),
                    },
                )
                source_rows = source_result.mappings().all()
            for row in source_rows:
                member_quantity = Decimal(str(row["member_batch_qty"] or 0))
                if member_quantity <= 0:
                    continue
                compatible.append({
                    "member_order_id": int(row["member_order_id"]),
                    "member_batch_qty": member_quantity,
                    "same_sales_order": bool(row.get("same_sales_order")),
                    "member_promised_date": row["member_promised_date"],
                    "target_promised_date": row["target_promised_date"],
                })

        full_group: list[dict] = []
        running_total = tail_quantity
        group_dates = []
        for source in compatible:
            if running_total + source["member_batch_qty"] > capacity:
                continue
            dates = group_dates + [source["target_promised_date"], source["member_promised_date"]]
            if (max(dates) - min(dates)).days > _merge_due_window_days(rules):
                continue
            group_dates = dates
            full_group.append(source)
            running_total += source["member_batch_qty"]

        # 多方案：整缸全组合 + 各去掉一个来源的组合；优先包含同销售单来源，
        # 再按合缸总量降序去重，最多保留 _MERGE_MAX_CANDIDATES 条。
        variants: list[list[dict]] = []
        if full_group:
            variants.append(list(full_group))
            for index in range(len(full_group)):
                subset = [item for position, item in enumerate(full_group) if position != index]
                if subset:
                    variants.append(subset)
        ranked: list[list[dict]] = []
        seen_groups: set[tuple[int, ...]] = set()
        for group in sorted(
            variants,
            key=lambda items: (
                any(item["same_sales_order"] for item in items),
                sum((item["member_batch_qty"] for item in items), Decimal("0")),
            ),
            reverse=True,
        ):
            group_key = tuple(sorted(item["member_order_id"] for item in group))
            if group_key in seen_groups:
                continue
            seen_groups.add(group_key)
            ranked.append(group)
            if len(ranked) >= _MERGE_MAX_CANDIDATES:
                break
        planned: dict[str, dict] = {
            f"MERGE-{production_order_no}-G{index}": {
                "group": group,
                "risk_level": "LOW",
            }
            for index, group in enumerate(ranked, start=1)
        }
        # 装不下整缸的相容来源仍按高保真口径生成一条单来源方案，页面以
        # 「超上限备选」只读展示，让计划员看到差多少米后自行调整单批容量。
        # 与有效方案一样按 proposal_no 锚定并走 PROPOSED，但 risk_level 标 HIGH，
        # 确认时按容量排除，不会被排产合缸逻辑采用。
        covered_order_ids = {
            item["member_order_id"] for group in ranked for item in group
        }
        over_capacity_sources = [
            source
            for source in compatible
            if source["member_order_id"] not in covered_order_ids
            and tail_quantity + source["member_batch_qty"] > capacity
        ]
        next_index = len(planned) + 1
        for source in over_capacity_sources[:_MERGE_MAX_OVER_CAPACITY_CANDIDATES]:
            planned[f"MERGE-{production_order_no}-G{next_index}"] = {
                "group": [source],
                "risk_level": "HIGH",
            }
            next_index += 1

        # 方案按 proposal_no 前缀锚定：只有 MERGE-{本单}- 开头的记录才是“本单的
        # 合缸方案”。别的订单锚定的方案里虽然也包含本单（本单是它的来源），但那
        # 是别人的方案，本单重算时绝不能改动——否则两侧会互相判废、候选来回翻转。
        # 用 left(...) 而不是 LIKE，避免订单号里的 _ / % 被当成通配符。
        anchor = f"MERGE-{production_order_no}-"
        existing_result = await session.execute(
            text(
                """
                SELECT p.id, p.proposal_no, p.status
                FROM public.xinlan_merge_proposal p
                WHERE p.tenant_id = :tenant_id
                  AND left(p.proposal_no, length(:anchor)) = :anchor
                  AND EXISTS (
                      SELECT 1 FROM public.xinlan_merge_proposal_item i
                      WHERE i.tenant_id = p.tenant_id
                        AND i.merge_proposal_id = p.id
                        AND i.production_order_id = :order_id
                  )
                ORDER BY CASE WHEN p.status IN ('PROPOSED', 'DRAFT') THEN 0 ELSE 1 END, p.id
                """
            ),
            {"tenant_id": tenant_id, "anchor": anchor, "order_id": order_id},
        )
        # 已确认/已接受的提案是业务结果，重算不得改写、回收或覆盖。
        locked_statuses = {"ACCEPTED", "CONFIRMED", "PRECONFIRMED"}
        existing_ids: dict[str, int] = {}
        locked_nos: set[str] = set()
        stale_ids: list[int] = []
        for row in existing_result.mappings().all():
            row_no = str(row["proposal_no"])
            if row_no in planned:
                existing_ids[row_no] = int(row["id"])
                if str(row["status"]) in locked_statuses:
                    locked_nos.add(row_no)
            elif str(row["status"]) not in locked_statuses:
                # 同一订单的历史方案（含早期按来源单命名的两两配对编号）不再作候选。
                # 已被接受/确认的提案不能因为本轮没再算出同一组合就判废：它不是候选，
                # 而是计划员已经拍板的业务结果。判废会让重排时合缸静默失效，链路
                # 只剩单个批次，总览再报“缺少织造任务”。
                stale_ids.append(int(row["id"]))
        if stale_ids:
            await session.execute(
                text(
                    """
                    UPDATE public.xinlan_merge_proposal
                    SET status = 'REJECTED',
                        confirmed_reason = COALESCE(
                            confirmed_reason,
                            '合缸候选已按最新单批容量与候选池重新计算，旧草案失效'
                        )
                    WHERE tenant_id = :tenant_id AND id = ANY(:ids)
                    """
                ),
                {"tenant_id": tenant_id, "ids": stale_ids},
            )

        # 既没有装得下的来源、也没有超上限相容来源时本单不成缸；
        # 上面已把不再成立的旧方案判废。
        if not planned:
            await session.flush()
            return 0

        # 合缸共享的是染色工序。提案表里的 operation_id 必须写工艺字典的操作 ID
        # （xinlan_operation.id），排产服务 _resolve_merge_groups 就是拿它去和
        # xinlan_process_operation.operation_id 比对的；写成工序步骤行自身的 id
        # 会让整组校验失败、合缸静默失效。
        dye_operation_id = next(
            (
                operation.get("operation_ref_id")
                for operation in (context.get("process_card") or {}).get("operations", [])
                if "染" in str(operation.get("operation_name") or "")
            ),
            None,
        )
        tenant_name = order.get("tenant_name") or "默认租户"
        # 工艺指纹即兼容判定的那组键：规格 / 颜色 / 首道工艺路线 / 染色方式。
        product = context.get("product") or {}
        order_detail = context.get("order_detail") or {}
        process_fingerprint = "|".join(
            str(part or "")
            for part in (
                product.get("specification"),
                order_detail.get("color_code") or product.get("default_color"),
                (context.get("process_card") or {}).get("route_code"),
                (context.get("scheduling_parameters") or {}).get("dye_mode"),
            )
        )[:128]
        # 表结构要求 operation_id 与 process_fingerprint 非空；工艺信息不完整时
        # 不落库，避免生成一条运行期必然失败的提案。
        if dye_operation_id is None or not process_fingerprint.strip("|"):
            await session.flush()
            return 0
        for proposal_no, plan in planned.items():
            if proposal_no in locked_nos:
                # 已确认的方案保持原状，仍算作本单的有效候选。
                continue
            group = plan["group"]
            risk_level = plan["risk_level"]
            # 本单是锚点，其余是一起装进这一缸的来源单。
            member_rows = [(order_id, tail_quantity)] + [
                (item["member_order_id"], item["member_batch_qty"]) for item in group
            ]
            group_total = tail_quantity + sum(
                (item["member_batch_qty"] for item in group), Decimal("0")
            )
            proposal_id = existing_ids.get(proposal_no)
            if proposal_id is not None:
                await session.execute(
                    text(
                        """
                        UPDATE public.xinlan_merge_proposal
                        SET status = 'PROPOSED',
                            total_quantity = :total_quantity,
                            risk_level = :risk_level,
                            operation_id = :operation_id,
                            process_fingerprint = :process_fingerprint,
                            confirmed_reason = NULL
                        WHERE tenant_id = :tenant_id AND id = :proposal_id
                        """
                    ),
                    {
                        "tenant_id": tenant_id,
                        "proposal_id": proposal_id,
                        "total_quantity": group_total,
                        "risk_level": risk_level,
                        "operation_id": dye_operation_id,
                        "process_fingerprint": process_fingerprint,
                    },
                )
                # 缸内成员可能变化，明细整体重写，避免残留上一轮的成员。
                await session.execute(
                    text(
                        """
                        DELETE FROM public.xinlan_merge_proposal_item
                        WHERE tenant_id = :tenant_id AND merge_proposal_id = :proposal_id
                        """
                    ),
                    {"tenant_id": tenant_id, "proposal_id": proposal_id},
                )
            else:
                proposal_result = await session.execute(
                    text(
                        """
                        INSERT INTO public.xinlan_merge_proposal (
                            tenant_id, tenant_name, proposal_no, operation_id, process_fingerprint,
                            color_match_type, total_quantity, score, risk_level, status, created_id
                        ) VALUES (
                            :tenant_id, :tenant_name, :proposal_no, :operation_id, :process_fingerprint,
                            'SAME', :total_quantity, 100, :risk_level, 'PROPOSED', :created_id
                        )
                        RETURNING id
                        """
                    ),
                    {
                        "tenant_id": tenant_id,
                        "tenant_name": tenant_name,
                        "proposal_no": proposal_no,
                        "operation_id": dye_operation_id,
                        "process_fingerprint": process_fingerprint,
                        "total_quantity": group_total,
                        "risk_level": risk_level,
                        "created_id": user_id,
                    },
                )
                proposal_id = proposal_result.scalar_one()

            for member_order_id, member_quantity in member_rows:
                await session.execute(
                    text(
                        """
                        INSERT INTO public.xinlan_merge_proposal_item (
                            tenant_id, tenant_name, merge_proposal_id, production_order_id,
                            quantity, created_id
                        ) VALUES (
                            :tenant_id, :tenant_name, :proposal_id, :member_order_id,
                            :member_quantity, :created_id
                        )
                        """
                    ),
                    {
                        "tenant_id": tenant_id,
                        "tenant_name": tenant_name,
                        "proposal_id": proposal_id,
                        "member_order_id": member_order_id,
                        "member_quantity": member_quantity,
                        "created_id": user_id,
                    },
                )
        await session.flush()
        return len(planned)

    @classmethod
    async def refresh_merge_proposals_for_pending_orders(
        cls,
        session: AsyncSession,
        tenant_id: str,
        user_id: int | None,
        exclude_order_no: str | None = None,
    ) -> int:
        """某单确认入池后，为其余仍待确认拆合缸的订单重算合缸候选。"""
        pending_result = await session.execute(
            text(
                """
                SELECT DISTINCT po.production_order_no, EXISTS (
                    SELECT 1 FROM public.xinlan_merge_proposal_item i
                    JOIN public.xinlan_merge_proposal p
                      ON p.tenant_id = i.tenant_id AND p.id = i.merge_proposal_id
                    WHERE i.tenant_id = po.tenant_id AND i.production_order_id = po.id
                      AND left(p.proposal_no, length('MERGE-' || po.production_order_no || '-'))
                          = 'MERGE-' || po.production_order_no || '-'
                ) AS has_existing_proposal
                FROM public.xinlan_production_order po
                JOIN public.xinlan_production_batch b
                  ON b.tenant_id = po.tenant_id AND b.production_order_id = po.id
                WHERE po.tenant_id = :tenant_id
                  AND po.status <> 'CANCELLED'
                  AND b.status IN ('MATERIAL_WAIT', 'READY')
                  AND (CAST(:exclude_order_no AS VARCHAR) IS NULL
                       OR po.production_order_no <> CAST(:exclude_order_no AS VARCHAR))
                ORDER BY po.production_order_no
                """
            ),
            {"tenant_id": tenant_id, "exclude_order_no": exclude_order_no},
        )
        pending = pending_result.mappings().all()
        if not pending:
            return 0
        batch_rules = await _read_batch_rules(session, tenant_id)
        refreshed = 0
        # 查询只依赖入池快照、批次与任务。刷新提案不会改变这些数据，可以分批共用一次查询。
        for start in range(0, len(pending), 100):
            orders = pending[start:start + 100]
            sources = await session.execute(_MERGE_SOURCES_BY_ORDERS, {
                "tenant_id": tenant_id,
                "order_nos": [order["production_order_no"] for order in orders],
                "due_window_days": _merge_due_window_days(batch_rules),
                "color_strict": _merge_color_strict(batch_rules),
                "process_check": _merge_process_check(batch_rules),
            })
            by_order = {}
            for source in sources.mappings():
                by_order.setdefault(source["target_order_no"], []).append(source)
            for order in orders:
                order_no = order["production_order_no"]
                rows = by_order.get(order_no, [])
                # 即使已无来源，有旧提案的订单仍需走原逻辑处理失效草案。
                if rows or order["has_existing_proposal"]:
                    refreshed += await cls.refresh_merge_proposals(
                        session, tenant_id, order_no, user_id, batch_rules=batch_rules,
                        source_rows=rows,
                    )
        return refreshed

    @classmethod
    async def generate_split_merge_proposals(
        cls,
        session: AsyncSession,
        tenant_id: str,
        production_order_no: str,
        user_id: int | None,
        batch_capacity: Decimal | None = None,
    ) -> dict:
        """按单批上限生成可审阅的拆分建议，并同步重算合缸候选；重复调用不重复落库。"""
        context = await cls.get_order_context(session, tenant_id, production_order_no)
        if context is None:
            raise CustomException(msg="生产订单不存在", status_code=404)
        # 系统设置提供合缸兼容条件；容量默认值由订单上下文统一解析。
        batch_rules = await _read_batch_rules(session, tenant_id)

        order = context["production_order"] or {}
        pending_quantity = sum(
            (
                Decimal(str(row.get("quantity") or 0))
                for row in context.get("batches", [])
                if row.get("status") == "MATERIAL_WAIT"
                and Decimal(str(row.get("quantity") or 0)) > 0
            ),
            Decimal("0"),
        )
        if pending_quantity <= 0:
            # 批次处于 READY（已备料待确认方案）时不再需要拆分建议，但合缸候选
            # 与拆缸前提无关：必须照常重算，否则确认过一轮方案的订单永远看不到
            # 合缸候选。这里不能抛异常，异常会连同合缸候选一起回滚。
            await cls.refresh_merge_proposals(
                session, tenant_id, production_order_no, user_id,
                batch_capacity=batch_capacity, batch_rules=batch_rules,
            )
            return await cls.get_order_context(session, tenant_id, production_order_no)
        # 手动值优先，未指定时使用上下文解析的历史容量及其回退值。
        max_batch_qty = cls._effective_batch_capacity(context, batch_capacity)
        if max_batch_qty is None or Decimal(str(max_batch_qty)) <= 0:
            # 没有可用容量就无法拆分；合缸候选仍按上下文容量重算一次。
            await cls.refresh_merge_proposals(
                session, tenant_id, production_order_no, user_id,
                batch_capacity=batch_capacity, batch_rules=batch_rules,
            )
            return await cls.get_order_context(session, tenant_id, production_order_no)

        # 只复用与当前待备料批次数量完全一致的有效建议。固定方案号
        # 不能作为有效性的依据，否则订单数量或批次状态变化后仍会复用
        # 旧演示建议。
        existing_current = await session.execute(
            text(
                """
                SELECT id
                FROM public.xinlan_split_proposal
                WHERE tenant_id = :tenant_id
                  AND production_order_id = :order_id
                  AND status IN ('PROPOSED', 'DRAFT')
                  AND total_quantity = :pending_quantity
                LIMIT 1
                """
            ),
            {
                "tenant_id": tenant_id,
                "order_id": context["production_order_id"],
                "pending_quantity": pending_quantity,
            },
        )
        if existing_current.scalar_one_or_none() is not None:
            # 拆分建议已是最新，但合缸候选仍要按当前候选池重算。
            await cls.refresh_merge_proposals(
                session, tenant_id, production_order_no, user_id,
                batch_capacity=max_batch_qty, batch_rules=batch_rules,
            )
            return await cls.get_order_context(session, tenant_id, production_order_no)

        # 当前订单已有但已失配的草案不再参与计算；记录保留为数据审计。
        await session.execute(
            text(
                """
                UPDATE public.xinlan_split_proposal
                SET status = 'REJECTED',
                    confirmed_reason = COALESCE(
                        confirmed_reason,
                        '当前待备料数量或批次状态已变化，旧拆分建议失效'
                    )
                WHERE tenant_id = :tenant_id
                  AND production_order_id = :order_id
                  AND status IN ('PROPOSED', 'DRAFT')
                """
            ),
            {
                "tenant_id": tenant_id,
                "order_id": context["production_order_id"],
            },
        )

        proposal_no = f"SPLIT-{production_order_no}-AUTO"
        existing_no = await session.execute(
            text(
                """
                SELECT id
                FROM public.xinlan_split_proposal
                WHERE tenant_id = :tenant_id AND proposal_no = :proposal_no
                LIMIT 1
                """
            ),
            {"tenant_id": tenant_id, "proposal_no": proposal_no},
        )
        if existing_no.scalar_one_or_none() is not None:
            proposal_no = (
                f"SPLIT-{production_order_no}-R"
                f"{datetime.now(timezone.utc):%Y%m%d%H%M%S%f}"
            )

        total_quantity = pending_quantity
        if total_quantity <= 0:
            raise CustomException(msg="生产订单数量无效，不能生成拆分建议", status_code=400)

        # 已有批次可能来自旧的默认拆分（例如 900+900）；生成新建议时必须
        # 以当前订单量和产品单批上限重新计算，不能把旧批次数量当成算法结果。
        quantities = _canonical_split_quantities(total_quantity, Decimal(str(max_batch_qty)))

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
        # 拆分建议落库后同步重算合缸候选，页面刷新即可看到候选池里相容的尾量。
        await cls.refresh_merge_proposals(
            session, tenant_id, production_order_no, user_id,
            batch_capacity=max_batch_qty, batch_rules=batch_rules,
        )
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
        batch_capacity: Decimal | None = None,
        schedule_qty: Decimal | None = None,
        tail_option: str | None = None,
        merge_proposal_id: int | None = None,
    ) -> dict:
        """确认当前订单关联的拆分/合缸建议，并将无物料缺口批次置为可建链。"""
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
            {"lock_key": f"xinlan:production-batch-chain:{tenant_id}:{production_order_no}"},
        )
        await ScheduleService.try_acquire_formal_schedule_lock(session, tenant_id)
        context = await cls.get_order_context(session, tenant_id, production_order_no)
        if context is None:
            raise CustomException(msg="生产订单不存在", status_code=404)
        await assert_order_budget(session, tenant_id, [context['production_order_id']])
        if cls._all_active_batches_locked(context):
            raise CustomException(
                msg="该生产订单已全部建链并锁定，不能重复确认方案",
                status_code=400,
            )
        now = datetime.now(timezone.utc)
        # 确认前重新校正尚未正式排产的批次，避免旧演示拆分在固定单批
        # 容量变化后继续被当作有效结果。已排产/已完成批次不参与调整。
        historical_linked_ids = cls._historical_linked_batch_ids(context)
        locked_ids = historical_linked_ids | {
            int(row["id"])
            for row in context["batches"]
            if row.get("id") is not None and row["status"] in ("SCHEDULED", "COMPLETED")
        }
        locked_quantity = sum(
            (Decimal(str(row["quantity"] or 0)) for row in context["batches"] if int(row.get("id") or 0) in locked_ids),
            Decimal("0"),
        )
        order_quantity = Decimal(str((context["production_order"] or {}).get("quantity") or 0))
        effective_capacity = Decimal(str(
            batch_capacity
            if batch_capacity is not None
            else context.get("batch_capacity")
            or 0
        ))
        if effective_capacity <= 0:
            raise CustomException(msg="固定单批容量必须大于 0", status_code=400)
        open_quantity = max(Decimal("0"), order_quantity - locked_quantity)
        requested_quantity = (
            open_quantity
            if schedule_qty is None
            else Decimal(str(schedule_qty))
        )
        if requested_quantity != open_quantity:
            raise CustomException(
                msg="当前确认接口只允许对未锁定数量整单拆合缸，请先将本次排单数量恢复为未锁定数量",
                status_code=400,
            )
        canonical_quantities = _canonical_split_quantities(
            requested_quantity,
            effective_capacity,
        )
        if str(tail_option or "").strip().lower() == "merge":
            if not merge_proposal_id:
                raise CustomException(msg="请选择有效的合缸方案", status_code=400)
            proposal_rows = (await session.execute(
                text("""
                    SELECT p.id, p.total_quantity, i.production_order_id, i.quantity
                    FROM public.xinlan_merge_proposal p
                    JOIN public.xinlan_merge_proposal_item i
                      ON i.tenant_id = p.tenant_id AND i.merge_proposal_id = p.id
                    WHERE p.tenant_id = :tenant_id AND p.id = :proposal_id
                      AND p.status IN ('PROPOSED', 'DRAFT')
                      AND left(p.proposal_no, length(:anchor)) = :anchor
                    FOR UPDATE OF p
                """),
                {"tenant_id": tenant_id, "proposal_id": merge_proposal_id,
                 "anchor": f"MERGE-{production_order_no}-"},
            )).mappings().all()
            tail_qty = (canonical_quantities[-1] if canonical_quantities
                        and canonical_quantities[-1] < effective_capacity else Decimal("0"))
            members = [(int(row["production_order_id"]), Decimal(str(row["quantity"])))
                       for row in proposal_rows]
            order_id = int(context["production_order_id"])
            total = sum((qty for _, qty in members), Decimal("0"))
            if (len(members) < 2 or len({member_id for member_id, _ in members}) != len(members)
                    or (order_id, tail_qty) not in members or tail_qty <= 0
                    or any(qty <= 0 for _, qty in members)
                    or total > effective_capacity
                    or any(Decimal(str(row["total_quantity"])) != total for row in proposal_rows)):
                raise CustomException(msg="合缸方案已失效，请重新计算并选择", status_code=400)
            source_ids = sorted(member_id for member_id, _ in members if member_id != order_id)
            # 与其他确认事务按同一顺序锁住来源订单及活动批次，再重新读取来源快照。
            await session.execute(text("""
                SELECT id FROM public.xinlan_production_order
                WHERE tenant_id = :tenant_id AND id = ANY(:order_ids)
                ORDER BY id FOR UPDATE
            """), {"tenant_id": tenant_id, "order_ids": source_ids})
            await session.execute(text("""
                SELECT id FROM public.xinlan_production_batch
                WHERE tenant_id = :tenant_id AND production_order_id = ANY(:order_ids)
                  AND status IN ('READY', 'MATERIAL_WAIT')
                ORDER BY id FOR UPDATE
            """), {"tenant_id": tenant_id, "order_ids": source_ids})
            rules = await _read_batch_rules(session, tenant_id)
            source_rows = (await session.execute(_MERGE_SOURCE_SELECT, {
                "tenant_id": tenant_id, "production_order_no": production_order_no,
                "due_window_days": _merge_due_window_days(rules),
                "color_strict": _merge_color_strict(rules),
                "process_check": _merge_process_check(rules),
            })).mappings().all()
            available = {(int(row["member_order_id"]), Decimal(str(row["member_batch_qty"])))
                         for row in source_rows}
            if any(member not in available for member in members if member[0] != order_id):
                raise CustomException(msg="合缸来源已变化，请重新计算并选择", status_code=400)
            selected_sources = [row for row in source_rows
                                if (int(row["member_order_id"]), Decimal(str(row["member_batch_qty"])))
                                in members and int(row["member_order_id"]) != order_id]
            dates = [row["member_promised_date"] for row in selected_sources]
            dates.extend(row["target_promised_date"] for row in selected_sources)
            if (not dates or any(value is None for value in dates)
                    or (max(dates) - min(dates)).days > _merge_due_window_days(rules)):
                raise CustomException(msg="合缸成员交期差已超出限制，请重新计算并选择", status_code=400)
        elif merge_proposal_id is not None:
            raise CustomException(msg="未选择合缸时不能指定合缸方案", status_code=400)
        await cls._reconcile_open_batches(
            session,
            tenant_id,
            context,
            canonical_quantities,
            user_id,
            now,
            excluded_batch_ids=locked_ids,
        )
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
        if str(tail_option or "").strip().lower() == "merge":
            await session.execute(text("""
                UPDATE public.xinlan_merge_proposal
                SET status = 'ACCEPTED', confirmed_reason = :reason
                WHERE tenant_id = :tenant_id AND id = :proposal_id
                  AND status IN ('PROPOSED', 'DRAFT')
            """), {"tenant_id": tenant_id, "proposal_id": merge_proposal_id,
                    "reason": data.reason})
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
        await assert_order_budget(session, tenant_id, [context['production_order_id']])
        return await cls.get_order_context(session, tenant_id, production_order_no)

    @classmethod
    async def confirm_and_generate_schedule_chain(
        cls, session: AsyncSession, tenant_id: str, production_order_no: str,
        data: ProductionBatchPlanSchema, user_id: int | None,
    ) -> dict:
        """确认拆合缸并自动排产，随正式方案返回资源到位风险。"""
        started = perf_counter()
        before_context = await cls.get_order_context(session, tenant_id, production_order_no)
        if before_context is None:
            raise CustomException(msg="生产订单不存在", status_code=404)
        await cls._validate_dye_workshop_choice(
            session, tenant_id, before_context, data.dye_workshop_code,
        )
        if cls._all_active_batches_locked(before_context):
            raise CustomException(
                msg="该生产订单已全部建链并锁定，不能重复确认方案",
                status_code=400,
            )
        current_context = await cls.confirm_split_merge(
            session,
            tenant_id,
            production_order_no,
            ProductionBatchConfirmSchema(reason=data.reason),
            user_id,
            batch_capacity=data.batch_capacity,
            schedule_qty=data.schedule_qty,
            tail_option=data.tail_option,
            merge_proposal_id=data.merge_proposal_id,
        )
        # 第二轮只对上一轮确认后仍未排的批次建链。不能按生产订单号把
        # 已经在历史方案中建链的 P01 一并重新送入排产，否则总览会出现
        # “旧批次 + 新批次”而确认页只记录一轮的分裂状态。
        historical_linked_ids = cls._historical_linked_batch_ids(current_context or {})
        current_batch_ids = [
            int(row["id"])
            for row in (current_context or {}).get("batches", [])
            if str(row.get("status") or "").upper() in ("READY", "MATERIAL_WAIT")
            and int(row.get("id") or 0) not in historical_linked_ids
        ]
        if not current_batch_ids:
            raise CustomException(msg="没有上一轮确认后仍未排的生产批次", status_code=400)
        material_wait_ids = {
            int(row["id"]) for row in (current_context or {}).get("batches", [])
            if row.get("status") == "MATERIAL_WAIT" and row.get("id") in current_batch_ids
        }

        async def generate_checked(assume_recovery: bool = False) -> dict:
            async with session.begin_nested():
                result = await cls.generate_schedule_chain(
                    session, tenant_id, production_order_no, data, user_id,
                    before_context=before_context, context=current_context,
                    allow_material_wait_batch_ids=material_wait_ids,
                    assume_machine_recovery=assume_recovery,
                    require_complete_resource_steps=True,
                    include_overview_chains=True,
                )
                if not result.get("deferred_only"):
                    await cls._assert_plan_covers_batches(
                        session, tenant_id, int(result["plan"]["id"]),
                        result.get("generated_batch_ids") or current_batch_ids,
                    )
                return result

        split_finished = perf_counter()
        try:
            result = await generate_checked()
        except CustomException as exc:
            # 有产能和工艺映射的设备可按恢复后试算，沿用设备日历与任务互斥。
            missing_coverage = (
                exc.status_code == 409 and isinstance(exc.data, dict) and exc.data.get("missing_batch_ids")
            )
            resource_failure = exc.status_code == 400 and re.search(
                r"设备|时窗|没有生成任务|未生成有效|没有落在任何可生产班次", exc.msg,
            )
            if not (missing_coverage or resource_failure):
                raise
            result = await generate_checked(assume_recovery=True)
        if result.get("deferred_only"):
            return {**result, "formal_schedule_status": "deferred"}
        # 生成阶段会按本轮尾量决策排除“进入合缸候选池/进入未排数”的批次，
        # 因此确认校验必须使用实际参与建链的 resolved_batch_ids。
        # 不能继续使用 current_batch_ids，否则候选池尾量会被错误判定为缺失批次。
        plan_id = int(result["plan"]["id"])
        batch_ids = result.get("generated_batch_ids") or current_batch_ids
        generation_finished = perf_counter()
        plan = await ScheduleService.confirm_plan(
            session, tenant_id, plan_id,
            ScheduleConfirmSchema(reason=data.reason, batch_ids=batch_ids), user_id,
            fresh_generation=not result.get("reused", False),
        )
        confirmation_finished = perf_counter()
        final_context = await cls.get_order_context(session, tenant_id, production_order_no)
        finished = perf_counter()
        logger.info(
            "排产确认耗时 order={} 拆合缸={:.2f}s 生成链路={:.2f}s 正式确认={:.2f}s 返回详情={:.2f}s 总计={:.2f}s",
            production_order_no, split_finished - started, generation_finished - split_finished,
            confirmation_finished - generation_finished, finished - confirmation_finished, finished - started,
        )
        return {
            **result, "plan": plan, "formal_schedule_status": "confirmed",
            "risks": (plan.get("summary") or {}).get("resource_risks", []),
            "context": final_context,
        }

    @staticmethod
    async def _create_deferred_scheme_plan(
        session: AsyncSession, tenant_id: str, context: dict,
        data: ProductionBatchPlanSchema, batch_ids: set[int], user_id: int | None,
    ) -> dict:
        """保存暂缓生产的真实方案，供确认审计关联；不求解、不创建任务或预占。"""
        now = datetime.now(timezone.utc)
        tenant_name = (context.get("batches") or [{}])[0].get("tenant_name")
        summary = {
            "deferred_only": True,
            "production_order_no": context["production_order_no"],
            "tail_option": str(data.tail_option).strip().lower(),
            "deferred_batch_ids": sorted(batch_ids),
            "task_count": 0,
        }
        snapshot = ScheduleSnapshotModel(
            tenant_id=tenant_id, tenant_name=tenant_name,
            snapshot_no=f"SNAP-{now:%Y%m%d%H%M%S}-{uuid4().hex[:6]}",
            snapshot_at=now, status="READY", source_summary=summary,
            created_time=now, created_id=user_id,
        )
        session.add(snapshot)
        await session.flush()
        plan = SchedulePlanModel(
            tenant_id=tenant_id, tenant_name=tenant_name,
            plan_no=f"DEFER-{now:%Y%m%d%H%M%S}-{uuid4().hex[:6]}",
            plan_name=data.plan_name, snapshot_id=snapshot.id,
            status="DRAFT", version=1, solver_status="NOT_RUN",
            generated_at=now, summary=summary, created_time=now, updated_time=now,
            created_id=user_id, updated_id=user_id,
        )
        session.add(plan)
        await session.flush()
        return (await ScheduleService.list_plans(session, tenant_id, plan_id=plan.id))[0]

    @classmethod
    async def generate_schedule_chain(
        cls, session: AsyncSession, tenant_id: str, production_order_no: str,
        data: ProductionBatchPlanSchema, user_id: int | None,
        before_context: dict | None = None,
        context: dict | None = None,
        allow_material_wait_batch_ids: set[int] | None = None,
        assume_machine_recovery: bool = False,
        require_complete_resource_steps: bool = False,
        include_overview_chains: bool = False,
    ) -> dict:
        """复用现有排产服务生成可追溯试排方案，并返回该订单最新上下文。"""
        # 同一订单的重复点击/并发请求必须共享一把事务级锁，避免两个事务
        # 同时查不到已有方案后各自生成重复的 TRIAL 方案。
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
            {"lock_key": f"xinlan:production-batch-chain:{tenant_id}:{production_order_no}"},
        )
        await ScheduleService.try_acquire_formal_schedule_lock(session, tenant_id)
        context = context or await cls.get_order_context(session, tenant_id, production_order_no)
        if context is None:
            raise CustomException(msg="生产订单不存在", status_code=404)
        await cls._validate_dye_workshop_choice(
            session, tenant_id, context, data.dye_workshop_code,
        )
        await assert_order_budget(session, tenant_id, [context['production_order_id']])
        if cls._all_active_batches_locked(context):
            raise CustomException(
                msg="该生产订单已全部建链并锁定，不能重复生成排产链路",
                status_code=400,
            )
        historical_linked_ids = cls._historical_linked_batch_ids(context)
        pending_ready_ids = {
            int(row["id"])
            for row in cls._active_batch_rows(context)
            if row.get("id") is not None
            and (row.get("status") == "READY" or
                (row.get("status") == "MATERIAL_WAIT" and int(row["id"]) in (allow_material_wait_batch_ids or set())))
            and int(row["id"]) not in historical_linked_ids
        }
        if not pending_ready_ids:
            raise CustomException(
                msg="当前订单没有上一轮确认后仍未建链的 READY 批次，已防止重复生成链路",
                status_code=409,
            )
        tail_hold_ids, tail_decision_scope_ids = cls._pending_tail_hold_and_release(
            before_context or context, context, data.tail_option, data.batch_capacity,
        )
        option = str(data.tail_option or "").strip().lower()
        # 合缸尾批也必须送入生成器参与成员匹配。生成器仍会按 tail_hold_ids
        # 按住未被合缸组认领的尾批，只有入池、转未排的尾批才从输入中排除。
        deferred_batch_ids = tail_hold_ids if option in ("pool", "unplanned") else set()
        resolved_batch_ids = pending_ready_ids - deferred_batch_ids
        deferred_only = not resolved_batch_ids and option in ("pool", "unplanned")
        overview_workshops = {}
        frozen_batch_ids = set()
        if include_overview_chains and not deferred_only:
            from ..schedule.automatic_scope import load_automatic_replan_scope

            overview_workshops, frozen_batch_ids = await load_automatic_replan_scope(session, tenant_id)
            if resolved_batch_ids & frozen_batch_ids:
                raise CustomException(msg="本轮批次已有下发或执行记录，不能自动重排", status_code=409)
        schedule_batch_ids = resolved_batch_ids | (overview_workshops.keys() - tail_hold_ids)
        if deferred_only:
            for history in (context.get("scheme_history") or [])[-1:]:
                if history.get("selection") != str(data.tail_option).strip().lower():
                    continue
                if not history.get("planId") or history.get("status") == "已撤销":
                    continue
                if Decimal(str(history.get("capacity") or 0)) != Decimal(str(
                    data.batch_capacity if data.batch_capacity is not None else context.get("batch_capacity") or 0
                )):
                    continue
                plans = await ScheduleService.list_plans(session, tenant_id, plan_id=int(history["planId"]))
                if plans and plans[0].get("status") == "DRAFT" and plans[0].get("summary") == {
                    "deferred_only": True,
                    "production_order_no": production_order_no,
                    "tail_option": str(data.tail_option).strip().lower(),
                    "deferred_batch_ids": sorted(deferred_batch_ids),
                    "task_count": 0,
                }:
                    return {
                        "production_order_no": production_order_no, "plan": plans[0],
                        "reused": True, "deferred_only": True, "generated_batch_ids": [],
                        "scheme_history": history, "context": context,
                    }
                break
        # 进入未排数/候选池的尾量不能继续沿用旧 TRIAL 方案中的任务；否则
        # 旧染色、织轴和织造任务会在确认页与总览中“复活”。清理后再做方案复用。
        await cls._remove_excluded_trial_tasks(session, tenant_id, deferred_batch_ids)
        plan = None if deferred_only or assume_machine_recovery or include_overview_chains else await cls._latest_plan_for_current_batches(
            session,
            tenant_id,
            context,
            excluded_batch_ids=deferred_batch_ids,
        )
        if plan and plan.get("status") == "TRIAL" and not (plan.get("summary") or {}).get("schedule_from_due"):
            plan = None
        if (
            plan is not None
            and data.dye_workshop_code
            and (plan.get("summary") or {}).get("dye_workshop_code") != data.dye_workshop_code
        ):
            plan = None
        selected_rows = []
        if option == "merge":
            proposal_result = await session.execute(text("""
                SELECT p.proposal_no, po.production_order_no, i.quantity
                FROM public.xinlan_merge_proposal p
                JOIN public.xinlan_merge_proposal_item i
                  ON i.tenant_id = p.tenant_id AND i.merge_proposal_id = p.id
                JOIN public.xinlan_production_order po
                  ON po.tenant_id = i.tenant_id AND po.id = i.production_order_id
                WHERE p.tenant_id = :tenant_id AND p.id = :proposal_id
            """), {"tenant_id": tenant_id, "proposal_id": data.merge_proposal_id})
            selected_rows = proposal_result.mappings().all()
            if plan is not None and not _plan_has_selected_merge(
                (plan.get("summary") or {}).get("merge_groups") or [], selected_rows,
            ):
                plan = None
        reused = plan is not None
        if deferred_only:
            plan = await cls._create_deferred_scheme_plan(
                session, tenant_id, context, data, deferred_batch_ids, user_id,
            )
        elif plan is None:
            plan = await ScheduleService.generate_plan(
                session,
                tenant_id,
                ScheduleGenerateSchema(
                    plan_name=data.plan_name,
                    production_order_no=production_order_no,
                    dye_workshop_code=data.dye_workshop_code,
                    batch_ids=sorted(schedule_batch_ids),
                ),
                user_id,
                pending_unconfirmed_tail_ids=tail_hold_ids,
                pending_tail_decision_scope_ids=tail_decision_scope_ids,
                allow_material_wait_batch_ids=allow_material_wait_batch_ids,
                assume_machine_recovery=assume_machine_recovery,
                schedule_from_due=True,
                **({
                    "automatic_replan_workshops": {
                        batch_id: workshop for batch_id, workshop in overview_workshops.items()
                        if batch_id in schedule_batch_ids and batch_id not in resolved_batch_ids
                    },
                    "automatic_replan_frozen_ids": frozen_batch_ids,
                } if include_overview_chains else {}),
            )
        # 排产引擎可能复用旧试排，或因历史已接受提案/工艺不符而采用其他分组。
        # 在写确认快照前核对实际生成的分组；不改写历史提案，失配则回滚本轮。
        summary = plan.get("summary") or {}
        missing_steps = summary.get("unscheduled_resource_steps") or []
        if require_complete_resource_steps and missing_steps:
            raise CustomException(
                msg="；".join(dict.fromkeys(missing_steps)), status_code=400,
                data={
                    "reason_code": "SCHEDULING_RESOURCE_FAILURE",
                    "diagnostics": summary.get("resource_diagnostics") or [],
                },
            )
        groups = summary.get("merge_groups") or []
        if option == "merge":
            if not _plan_has_selected_merge(groups, selected_rows):
                raise CustomException(msg="选中的合缸方案未能生成共享染色任务，请检查历史方案及成员工艺后重新计算", status_code=409)
        elif any(
            member.get("production_order_no") == production_order_no
            and (not include_overview_chains or member.get("batch_id") in resolved_batch_ids)
            for group in groups for member in group.get("members", [])
        ):
            raise CustomException(msg="当前方案与历史合缸任务冲突，请重新计算后再确认", status_code=409)
        after_context = await cls.get_order_context(session, tenant_id, production_order_no)
        snapshot = await cls._record_chain_generation(
            session,
            tenant_id,
            before_context or context,
            after_context,
            plan,
            data,
            user_id,
        )
        # “进入未排数”会撤销本轮尾量的拟批次号。快照已经保留审计记录，
        # 数据库活动批次则回到无批次号未排，下一轮会按最大历史批次号新增。
        final_context = (
            await cls.get_order_context(session, tenant_id, production_order_no)
            if deferred_only else after_context
        )
        if str(data.tail_option or "").strip().lower() == "unplanned" and tail_hold_ids:
            await session.execute(
                text(
                    """
                    UPDATE public.xinlan_production_batch
                    SET status = 'CANCELLED',
                        updated_id = :user_id,
                        updated_time = CURRENT_TIMESTAMP,
                        version = COALESCE(version, 0) + 1
                    WHERE tenant_id = :tenant_id
                      AND id = ANY(:batch_ids)
                      AND status IN ('READY', 'MATERIAL_WAIT')
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "batch_ids": sorted(int(batch_id) for batch_id in tail_hold_ids),
                    "user_id": user_id,
                },
            )
            final_context = await cls.get_order_context(session, tenant_id, production_order_no)
        # 本单确认时可能刚把尾量放进合缸候选池，其他待确认订单的候选要跟着更新。
        await cls.refresh_merge_proposals_for_pending_orders(
            session, tenant_id, user_id, exclude_order_no=production_order_no
        )
        generated_batch_ids = resolved_batch_ids
        if include_overview_chains and not deferred_only:
            generated_batch_ids = schedule_batch_ids | {
                int(batch_id)
                for task in plan.get("tasks", [])
                for batch_id in (task.get("batch_ids") or [task.get("batch_id")])
                if batch_id is not None
            }
        return {
            "production_order_no": production_order_no,
            "plan": plan,
            "reused": reused,
            "deferred_only": deferred_only,
            "generated_batch_ids": sorted(generated_batch_ids),
            "scheme_history": snapshot,
            "context": final_context,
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
        pending_ids = [int(row['id']) for row in pending]
        await assert_order_budget(session, tenant_id, [context['production_order_id']], pending_ids)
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
                  AND status = 'MATERIAL_WAIT' AND id=ANY(CAST(:pending_ids AS bigint[]))
                RETURNING id
                """
            ),
            {
                "tenant_id": tenant_id,
                "production_order_id": context["production_order_id"],
                "pending_ids": pending_ids,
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
        await assert_order_budget(session, tenant_id, [batch['production_order_id']], [batch_id])
        batch = await cls.get_batch(session, tenant_id, batch_id)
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
