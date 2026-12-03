import asyncio
import json
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from math import ceil
from types import SimpleNamespace
from uuid import uuid4

from fastapi.encoders import jsonable_encoder
from sqlalchemy import and_, case, delete, func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

try:
    from ortools.sat.python import cp_model
except ImportError:  # pragma: no cover - optional runtime fallback
    cp_model = None

from app.core.exceptions import CustomException
from app.core.read_cache import READ_CACHE
from app.plugin.module_xinlan.equipment.crud import EquipmentFaultCRUD
from app.plugin.module_xinlan.equipment.model import (
    EquipmentFaultModel,
    MachineModel,
    ResourceCalendarModel,
    ScheduleTaskBatchModel,
    ScheduleTaskModel,
    ScheduleTaskSegmentModel,
    ShiftTemplateModel,
    WorkshopModel,
)
from app.plugin.module_xinlan.process_route.model import (
    OperationModel,
    ProcessOperationModel,
    ProcessOperationPrecedenceModel,
    ProductResourceMappingModel,
)
from app.plugin.module_xinlan.production_batch.dye_capacity import DyeSpeedMigrationRequired, load_dye_rates
from app.plugin.module_xinlan.production_batch.order_card import ORDER_CARD_SELECT
from app.plugin.module_xinlan.production_batch.workshop_efficiency import load_workshop_efficiencies
from app.plugin.module_xinlan.resource.beam_history import (
    beam_demand_quantity,
    ledger_mean_fallback,
)
from app.plugin.module_xinlan.resource.model import BeamModel, CombModel
from app.plugin.module_xinlan.resource.service import (
    beam_available_in_window,
    beam_machine_compatible,
    beam_meters_statistics,
    beam_turnover_buffer_minutes,
    beam_type_compatible,
    pick_beam_meters,
    rule_flag,
)
from app.plugin.module_xinlan.yarn.crud import YarnCRUD
from app.utils.system_param_util import as_bool, get_json_param, get_param_value

from .backward import due_end, place_backward, planning_calendar_range, working_blocks
from .dependency_validation import assert_dependency_windows
from .forward import place_forward
from .model import (
    ScheduleChangeAuditModel,
    ScheduleLockEventModel,
    SchedulePlanMetricModel,
    SchedulePlanModel,
    ScheduleResourceReservationModel,
    ScheduleSnapshotModel,
)
from .policy import device_cost_penalties, solve_policy_stages
from .preparation_windows import dye_changeover_minutes, preparation_rules, preparation_windows, schedule_timing_rules
from .quantity_validation import assert_plan_quantities
from .production_rates import ProductionRates
from .weaving_rates import (
    allocate_beam_meters,
    load_weaving_rate_context,
    normalize_beam_type,
    normalize_workshop_name,
)
from .schema import (
    ScheduleAdjustSchema,
    ScheduleConfirmSchema,
    ScheduleGenerateSchema,
    ScheduleLockSchema,
    ScheduleManualAdjustBatchSchema,
    ScheduleUnlockBatchSchema,
)

# 折单耗按 6 位小数四舍五入、库存按计量单位取整，会让「需求 − 可用」出现极小残差
# （如 0.531663 × 8000 = 4253.304 对现货 4253.3）。这类取整残差不构成缺料，
# 否则 0.004KG 就会把整单正式排产判定为阻断。绝对 0.5KG 与需求 0.1% 取大值。
SHORTAGE_TOLERANCE_ABS = Decimal("0.5")
SHORTAGE_TOLERANCE_RATIO = Decimal("0.001")

_DYE_BATCH_COLOR_JOINS = """
    LEFT JOIN public.xinlan_production_order po
      ON po.tenant_id = batch.tenant_id AND po.id = batch.production_order_id
    LEFT JOIN public.xinlan_sales_order_line sol
      ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
    LEFT JOIN public.xinlan_sales_order so
      ON so.tenant_id = sol.tenant_id AND so.id = sol.sales_order_id
    LEFT JOIN public.xinlan_product p
      ON p.tenant_id = sol.tenant_id AND p.id = sol.product_id
    LEFT JOIN LATERAL (
""" + ORDER_CARD_SELECT + """
    ) card ON TRUE
"""


def shortage_tolerance(required_qty: Decimal | None) -> Decimal:
    """需求量的允许残差：绝对 0.5 与需求量的 0.1% 取其大。"""
    if required_qty is None or required_qty <= 0:
        return SHORTAGE_TOLERANCE_ABS
    return max(SHORTAGE_TOLERANCE_ABS, required_qty * SHORTAGE_TOLERANCE_RATIO)


def is_effective_shortage(shortage_qty: Decimal | None, required_qty: Decimal | None) -> bool:
    """缺口是否算真缺口；低于容差的取整残差不计入。"""
    if shortage_qty is None:
        return False
    return Decimal(str(shortage_qty)) > shortage_tolerance(required_qty)


def _merge_due_anchor(rules: dict) -> str:
    """已发布拆并缸规则中的交期锚点；旧配置固定沿用最早交期。"""
    batch_rules = rules.get("batch") if isinstance(rules, dict) else None
    configured = batch_rules.get("merge_due_anchor") if isinstance(batch_rules, dict) else None
    return configured if configured in {"earliest", "latest"} else "earliest"


def _json_default(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(f"{type(value).__name__} is not JSON serializable")


from .machine_execution import load_execution


class MissingWeavingRate(CustomException):
    """试排轴型缺少计时依据时，正式确认可用实选织轴重新计算。"""


def _resource_failure_diagnostics(
    *, label: str, product_id: int, route_id: int, operation_id: int,
    has_mapping: bool, has_mapped_machine: bool, missing_rate: bool,
    missing_calendar_machine_codes: list[str], rate_code: str, rate_detail: str,
    rate_machine_codes: list[str],
) -> list[dict]:
    """Build actionable, evidence-based configuration diagnostics for a failed step."""
    if not has_mapping:
        return [{
            "code": "MISSING_PRODUCT_OPERATION_DEVICE_MAPPING",
            "detail": "未找到该产品或同面料类别产品的有效工序设备映射",
            "entity": {"type": "product_operation_resource_mapping", "product_id": product_id, "operation_id": operation_id},
            "action": "EDIT_PRODUCT_OPERATION_DEVICE_MAPPING",
        }]
    if not has_mapped_machine:
        return [{
            "code": "NO_ACTIVE_MAPPED_MACHINE",
            "detail": "映射设备中没有符合工序资源类型且可用的设备",
            "entity": {"type": "machine_mapping", "product_id": product_id, "operation_id": operation_id},
            "action": "REVIEW_PRODUCT_OPERATION_DEVICE_MAPPING",
        }]
    reasons = []
    if missing_rate:
        is_weaving_speed = rate_code == "MISSING_WEAVING_SPEED"
        is_dye_speed = label in {"片染", "束染"}
        entity_type = (
            "workshop_weaving_speed" if is_weaving_speed
            else "dye_workshop_speed" if is_dye_speed
            else "product_route_process_parameters"
        )
        reasons.append({
            "code": rate_code,
            "detail": rate_detail,
            "entity": {
                "type": entity_type,
                "product_id": product_id, "route_id": route_id,
                "operation_id": operation_id, "machine_codes": rate_machine_codes,
            },
            "action": (
                "EDIT_WORKSHOP_WEAVING_SPEED" if is_weaving_speed
                else "EDIT_DYE_WORKSHOP_SPEED" if is_dye_speed
                else "EDIT_PRODUCT_ROUTE_PROCESS_PARAMETERS"
            ),
        })
    if missing_calendar_machine_codes:
        reasons.append({
            "code": "MISSING_MACHINE_WORK_CALENDAR",
            "detail": "部分映射设备在当前排产视界内没有有效工作日历",
            "entity": {"type": "machine_work_calendar", "machine_codes": missing_calendar_machine_codes},
            "action": "EDIT_MACHINE_WORK_CALENDAR",
        })
    return reasons or [{
        "code": "NO_ELIGIBLE_MACHINE",
        "detail": "映射设备未通过工序能力与排产日历校验",
        "entity": {"type": "product_operation_resource_mapping", "product_id": product_id, "operation_id": operation_id},
        "action": "REVIEW_SCHEDULING_CONFIGURATION",
    }]


def _work_calendar_machine_codes(calendars, epoch: datetime, horizon: int) -> set[str]:
    """Return the machine codes passing the scheduling WORK-calendar window gate."""
    window_end = epoch + timedelta(minutes=horizon)
    return {
        row.resource_code for row in calendars
        if str(row.calendar_type or "").upper() == "WORK"
        and (row.end_at is None or row.end_at > epoch)
        and row.start_at < window_end
        and str(row.status or "ACTIVE").upper() not in {"INACTIVE", "DISABLED", "CANCELLED"}
    }


def _weaving_rate_edit_options(machines, batch_id, production_rates):
    """Expose only known workshop/beam dimensions to the speed editor."""
    by_workshop = {}
    for machine in machines:
        workshop_name = production_rates.workshop_names.get(machine.workshop_id)
        workshop = normalize_workshop_name(workshop_name or "")
        if workshop:
            by_workshop.setdefault(workshop, {"workshop": workshop_name, "machine_codes": []})[
                "machine_codes"
            ].append(machine.machine_code)
    required_beam = production_rates.weaving_beam_types.get(batch_id)
    options = []
    for workshop, item in sorted(by_workshop.items()):
        beams = [required_beam] if required_beam else [
            beam for plant, beam in production_rates.weaving_speeds
            if plant == workshop
        ]
        options.append({
            "workshop": item["workshop"],
            "machine_codes": sorted(item["machine_codes"]),
            "beam_type": required_beam,
            "beam_types": sorted(set(beams)),
        })
    return options


async def _dye_workshop_options_for_machines(session, tenant_id, machines, operation_label):
    workshop_ids = sorted({int(machine.workshop_id) for machine in machines if machine.workshop_id})
    if not workshop_ids or operation_label not in {"片染", "束染"}:
        return []
    allowed_names = ("片染车间", "片染二车间") if operation_label == "片染" else ("束染车间",)
    rows = (await session.execute(select(
        WorkshopModel.id, WorkshopModel.workshop_code, WorkshopModel.workshop_name,
    ).where(
        WorkshopModel.tenant_id == tenant_id,
        WorkshopModel.id.in_(workshop_ids),
        WorkshopModel.workshop_name.in_(allowed_names),
    ))).all()
    return [{
        "workshop_code": code,
        "workshop_name": name,
        "machine_codes": sorted(
            machine.machine_code for machine in machines
            if int(machine.workshop_id or 0) == int(workshop_id)
        ),
    } for workshop_id, code, name in rows]


class ScheduleService:
    """计划排产服务：读取已持久化方案，并管理确认、锁定和调整状态。"""

    # 浆纱沿用原有不单独排程规则。其余无编号设备工序仍须校验
    # 路线、加工数量、逻辑窗口和交接，只是不分配编号机台。
    UNSCHEDULED_OPERATION_CODES = frozenset({"OP-108"})
    MACHINELESS_OPERATION_CODES = frozenset({"OP-105", "OP-106", "OP-109", "OP-110"})
    # 已开工任务占用的资源可能同时计入台账「在机数量」，核算时两边取大值防重复。
    EXECUTING_TASK_STATUS = frozenset({"RUNNING", "IN_PROGRESS", "STARTED", "COMPLETED", "DONE"})

    @staticmethod
    async def _release_expired_machine_plan_reservations(
        session: AsyncSession, tenant_id: str
    ) -> int:
        """按计划结束时间释放机台计划占用。

        机台的 APS 计划占用只覆盖 start_at～end_at。到达 end_at 后，
        后续批次可以从该时刻开始排产；现场实际超时属于执行异常，不能让
        计划占用无限期阻塞排产。实际执行字段仍由执行反馈链路另行记录。
        """
        result = await session.execute(
            text(
                """
                UPDATE public.xinlan_resource_reservation AS r
                   SET status = 'RELEASED'
                  FROM public.xinlan_schedule_task AS t
                  JOIN public.xinlan_schedule_plan AS p
                    ON p.tenant_id = t.tenant_id AND p.id = t.plan_id
                 WHERE r.tenant_id = :tenant_id
                   AND r.task_id = t.id
                   AND r.resource_type = 'MACHINE'
                   AND r.status = 'HELD'
                   AND r.reserved_to <= CURRENT_TIMESTAMP
                   AND t.status NOT IN ('CANCELLED', 'CANCELED')
                   AND p.status NOT IN ('CANCELLED', 'CANCELED')
                """
            ),
            {"tenant_id": tenant_id},
        )
        return int(result.rowcount or 0)

    @staticmethod
    def _active_held_reservations(tenant_id: str):
        """只返回仍属于未取消任务/方案的 HELD 资源预占。

        历史上撤销方案时可能留下 HELD 预占或 MOUNTING 台账状态。
        这些残留记录不能继续阻断新的正式排产；试排方案本身仍属于有效
        方案，因此保留 TRIAL、CONFIRMED 等未取消方案的预占。
        """
        reservation = ScheduleResourceReservationModel
        task = ScheduleTaskModel
        plan = SchedulePlanModel
        return (
            select(reservation)
            .join(
                task,
                and_(
                    task.tenant_id == reservation.tenant_id,
                    task.id == reservation.task_id,
                ),
            )
            .join(
                plan,
                and_(
                    plan.tenant_id == task.tenant_id,
                    plan.id == task.plan_id,
                ),
            )
            .where(
                reservation.tenant_id == tenant_id,
                reservation.status == "HELD",
                task.status.not_in(("CANCELLED", "CANCELED")),
                plan.status.not_in(("CANCELLED", "CANCELED")),
            )
        )

    @staticmethod
    def _task_out(task: ScheduleTaskModel, machine_code: str | None = None, plan_status: str | None = None) -> dict:
        return {
            "id": task.id,
            "task_no": task.task_no,
            "plan_id": task.plan_id,
            "plan_status": plan_status,
            "batch_id": task.batch_id,
            "process_operation_id": task.process_operation_id,
            "machine_id": task.machine_id,
            "machine_code": machine_code,
            "beam_id": task.beam_id,
            "beam_ids": list(task.beam_ids or []),
            "beam_demand_qty": task.beam_demand_qty,
            "reed_specification": getattr(task, "reed_specification", None),
            "reed_required_qty": getattr(task, "reed_required_qty", 1),
            "start_at": task.start_at,
            "end_at": task.end_at,
            "status": task.status,
            "lock_state": task.lock_state,
            "sequence_no": task.sequence_no,
            "version": task.version or 0,
            "warning_text": task.warning_text,
        }

    @staticmethod
    async def _attach_beam_details(
        session: AsyncSession, task_rows: list[dict], tenant_id: str
    ) -> None:
        """把多织轴任务展开成页面可直接展示的编号和绑定车间。"""
        beam_ids = sorted(
            {
                int(beam_id)
                for row in task_rows
                for beam_id in (row.get("beam_ids") or ([row.get("beam_id")] if row.get("beam_id") else []))
                if beam_id is not None
            }
        )
        by_id: dict[int, dict] = {}
        if beam_ids:
            by_id = {
                int(item["id"]): dict(item)
                for item in (
                    await session.execute(
                        text(
                            """
                            SELECT b.id, b.beam_code, b.workshop_id, b.is_universal,
                                   w.workshop_code, w.workshop_name
                            FROM public.xinlan_beam b
                            LEFT JOIN public.xinlan_workshop w
                              ON w.tenant_id = b.tenant_id AND w.id = b.workshop_id
                            WHERE b.tenant_id = :tenant_id AND b.id = ANY(:beam_ids)
                            """
                        ),
                        {"tenant_id": tenant_id, "beam_ids": beam_ids},
                    )
                ).mappings().all()
            }
        for row in task_rows:
            ids = [int(value) for value in (row.get("beam_ids") or []) if value is not None]
            if not ids and row.get("beam_id") is not None:
                ids = [int(row["beam_id"])]
            details = [by_id[beam_id] for beam_id in ids if beam_id in by_id]
            row["beam_codes"] = [str(item["beam_code"]) for item in details if item.get("beam_code")]
            row["beam_workshops"] = [
                {
                    "beam_code": item.get("beam_code"),
                    "workshop_id": item.get("workshop_id"),
                    "workshop_code": item.get("workshop_code"),
                    "workshop_name": item.get("workshop_name"),
                    "is_universal": bool(item.get("is_universal")),
                }
                for item in details
            ]
            row["beam_count"] = len(row["beam_codes"])

    @classmethod
    async def _attach_task_links(
        cls,
        session: AsyncSession,
        task_rows: list[dict],
        tenant_id: str,
    ) -> list[dict]:
        """为任务输出补充任务-批次 M:N 信息。

        * batch_ids：该任务服务的全部批次（普通任务 1 个，合缸共享染色任务多个）；
        * merge_members：多批次时返回各成员批次/订单明细，供前端做链路扇出与合缸展示；
        * merge_proposal_no：合缸共享任务回填真实合缸提案单号，前端「合缸共享执行关系」
          卡片据此显示，不能用批次号拼一个假编号。
        """
        task_ids = [int(row["id"]) for row in task_rows if row.get("id") is not None]
        links_by_task: dict[int, list[dict]] = {}
        if task_ids:
            link_rows = (
                await session.execute(
                    text(
                        """
                        SELECT tb.task_id, tb.batch_id, tb.quantity AS share_quantity,
                               pb.batch_no, pb.quantity AS batch_quantity,
                               pord.id AS production_order_id,
                               pord.production_order_no,
                               so.sales_order_no, so.promised_date, so.promised_at,
                               pord.planning_due_date,
                               c.customer_name,
                               sol.color_code,
                               p.product_code, p.product_name, p.specification,
                               route.route_code, route.route_version
                        FROM public.xinlan_schedule_task_batch tb
                        JOIN public.xinlan_production_batch pb
                          ON pb.id = tb.batch_id AND pb.tenant_id = tb.tenant_id
                        JOIN public.xinlan_production_order pord
                          ON pord.id = pb.production_order_id AND pord.tenant_id = pb.tenant_id
                        LEFT JOIN public.xinlan_sales_order_line sol
                          ON sol.id = pord.sales_order_line_id AND sol.tenant_id = pord.tenant_id
                        LEFT JOIN public.xinlan_sales_order so
                          ON so.id = sol.sales_order_id AND so.tenant_id = sol.tenant_id
                        LEFT JOIN public.xinlan_customer c
                          ON c.id = so.customer_id AND c.tenant_id = so.tenant_id
                        LEFT JOIN public.xinlan_product p
                          ON p.id = sol.product_id AND p.tenant_id = sol.tenant_id
                        LEFT JOIN public.xinlan_process_route route
                          ON route.id = pb.route_id AND route.tenant_id = pb.tenant_id
                        WHERE tb.tenant_id = :tenant_id AND tb.task_id = ANY(:task_ids)
                        ORDER BY tb.task_id, tb.id
                        """
                    ),
                    {"tenant_id": tenant_id, "task_ids": task_ids},
                )
            ).mappings().all()
            for link in link_rows:
                links_by_task.setdefault(int(link["task_id"]), []).append({
                    "batch_id": int(link["batch_id"]),
                    "batch_no": link["batch_no"],
                    "share_quantity": float(link["share_quantity"] or 0),
                    "batch_quantity": float(link["batch_quantity"] or 0),
                    "production_order_id": int(link["production_order_id"]),
                    "production_order_no": link["production_order_no"],
                    "sales_order_no": link["sales_order_no"],
                    "promised_date": link["promised_date"].isoformat() if link["promised_date"] else None,
                    "planning_due_date": link["planning_due_date"].isoformat() if link["planning_due_date"] else None,
                    "customer_name": link["customer_name"],
                    "color_code": link["color_code"],
                    "product_code": link["product_code"],
                    "product_name": link["product_name"],
                    "specification": link["specification"],
                    "route_code": link["route_code"],
                    "route_version": link["route_version"],
                })
        # 合缸提案单号：按「同一工序 + 成员订单集合完全一致」匹配已确认提案，与
        # _resolve_merge_groups 的选组口径一致；多条命中时取最早创建的提案。
        proposal_no_by_task: dict[int, str] = {}
        merged_rows = [
            row
            for row in task_rows
            if row.get("id") is not None
            and len(links_by_task.get(int(row["id"]), [])) > 1
        ]
        if merged_rows:
            process_ids = sorted({
                int(row["process_operation_id"])
                for row in merged_rows
                if row.get("process_operation_id") is not None
            })
            operation_id_by_process: dict[int, int] = {}
            if process_ids:
                for record in (
                    await session.execute(
                        text(
                            """
                            SELECT id, operation_id
                            FROM public.xinlan_process_operation
                            WHERE id = ANY(:ids) AND tenant_id = :tenant_id
                            """
                        ),
                        {"ids": process_ids, "tenant_id": tenant_id},
                    )
                ).mappings().all():
                    if record["operation_id"] is not None:
                        operation_id_by_process[int(record["id"])] = int(record["operation_id"])
            proposals: dict[int, list] = {}
            for record in (
                await session.execute(
                    text(
                        """
                        SELECT p.id AS proposal_id, p.proposal_no, p.operation_id,
                               i.production_order_id
                        FROM public.xinlan_merge_proposal p
                        JOIN public.xinlan_merge_proposal_item i
                          ON i.merge_proposal_id = p.id AND i.tenant_id = p.tenant_id
                        WHERE p.tenant_id = :tenant_id
                          AND p.status IN ('ACCEPTED', 'CONFIRMED')
                        ORDER BY p.id, i.id
                        """
                    ),
                    {"tenant_id": tenant_id},
                )
            ).mappings().all():
                entry = proposals.setdefault(
                    int(record["proposal_id"]),
                    [str(record["proposal_no"]), int(record["operation_id"]), set()],
                )
                entry[2].add(int(record["production_order_id"]))
            proposals_by_operation: dict[int, list[tuple]] = {}
            for proposal_id, (proposal_no, operation_id, order_ids) in proposals.items():
                proposals_by_operation.setdefault(operation_id, []).append(
                    (proposal_id, proposal_no, frozenset(order_ids))
                )
            for row in merged_rows:
                operation_id = operation_id_by_process.get(
                    int(row.get("process_operation_id") or 0)
                )
                if not operation_id:
                    continue
                member_orders = frozenset(
                    int(link["production_order_id"])
                    for link in links_by_task[int(row["id"])]
                )
                matched = [
                    item
                    for item in proposals_by_operation.get(operation_id, [])
                    if item[2] == member_orders
                ]
                if matched:
                    proposal_no_by_task[int(row["id"])] = min(matched)[1]
        for row in task_rows:
            members = links_by_task.get(int(row["id"])) if row.get("id") is not None else None
            if members:
                # 普通任务也必须回填其唯一批次的订单元数据。此前只有合缸任务
                # 设置 merge_members，前端读取普通任务的 product/due/color 等
                # 字段时只能显示“待同步”。
                primary = next((member for member in members if member["batch_id"] == row.get("batch_id")), members[0])
                for key in (
                    "production_order_no", "sales_order_no", "customer_name",
                    "color_code", "product_code", "product_name", "specification",
                    "promised_date", "planning_due_date", "batch_no", "batch_quantity", "route_code", "route_version",
                ):
                    row[key] = primary.get(key)
                row["batch_ids"] = [member["batch_id"] for member in members]
                row["merge_members"] = members if len(members) > 1 else None
                row["merge_proposal_no"] = proposal_no_by_task.get(int(row["id"])) if len(members) > 1 else None
            else:
                row["batch_ids"] = [int(row["batch_id"])] if row.get("batch_id") is not None else []
                row["merge_members"] = None
                row["merge_proposal_no"] = None
        plan_ids = sorted({int(row["plan_id"]) for row in task_rows if row.get("plan_id") is not None})
        if plan_ids:
            plans = (await session.scalars(select(SchedulePlanModel).where(
                SchedulePlanModel.tenant_id == tenant_id,
                SchedulePlanModel.id.in_(plan_ids),
            ))).all()
            merge_due_by_task_no = {}
            for plan in plans:
                summary = plan.summary if isinstance(plan.summary, dict) else {}
                for group in summary.get("merge_groups", []):
                    if group.get("task_no") and group.get("effective_due_at"):
                        merge_due_by_task_no[group["task_no"]] = {
                            "merge_effective_due_at": group["effective_due_at"],
                            "merge_due_anchor": group.get("due_anchor") or summary.get("merge_due_anchor") or "earliest",
                        }
            for row in task_rows:
                effective = merge_due_by_task_no.get(row.get("task_no"))
                if effective:
                    row.update(effective)
        return task_rows

    @classmethod
    async def _attach_task_segments(cls, session: AsyncSession, task_rows: list[dict], tenant_id: str) -> None:
        task_ids = [int(row["id"]) for row in task_rows if row.get("id") is not None]
        if not task_ids:
            return
        held = (await session.scalars(
            cls._active_held_reservations(tenant_id).where(
                ScheduleResourceReservationModel.task_id.in_(task_ids),
                ScheduleResourceReservationModel.resource_type == "MACHINE",
            )
        )).all()
        held_task_ids = {int(item.task_id) for item in held}
        for row in task_rows:
            row["machine_reservation_held"] = int(row["id"]) in held_task_ids
        rows = (await session.scalars(
            select(ScheduleTaskSegmentModel)
            .where(ScheduleTaskSegmentModel.tenant_id == tenant_id, ScheduleTaskSegmentModel.task_id.in_(task_ids))
            .order_by(ScheduleTaskSegmentModel.task_id, ScheduleTaskSegmentModel.segment_no)
        )).all()
        by_task: dict[int, list[dict]] = {}
        for item in rows:
            by_task.setdefault(int(item.task_id), []).append({
                "segment_no": item.segment_no,
                "machine_id": item.machine_id,
                "start_at": item.start_at,
                "end_at": item.end_at,
                "processing_minutes": item.processing_minutes,
                "shift_template_id": item.shift_template_id,
            })
        for row in task_rows:
            row["segments"] = by_task.get(int(row["id"]), [])

    @staticmethod
    def _task_audit_value(task: ScheduleTaskModel) -> dict:
        """递归规范化审计快照；Decimal 用字符串保留精度，日期使用 ISO 格式。"""
        return jsonable_encoder(
            ScheduleService._task_out(task), custom_encoder={Decimal: str}
        )

    @staticmethod
    def _overlaps(start_at: datetime, end_at: datetime, other_start: datetime, other_end: datetime) -> bool:
        """两个时间窗只要交叉，就不能同时占用同一台设备。"""
        return start_at < other_end and end_at > other_start

    @staticmethod
    def _operation_minutes(operation: ProcessOperationModel, quantity: Decimal) -> int:
        """把工艺卡的准备、换型和单位工时合成一个任务时长。"""
        overhead = (getattr(operation, "setup_minutes", 0) or 0) + (getattr(operation, "changeover_minutes", 0) or 0)
        # 节拍优先：ERP 车速能折算成「米/分钟」的工序按 加工量 ÷ 节拍 取时长，
        # 于是同一道工序在不同订单上得出不同工时，而不是统一一个默认值。
        rate = getattr(operation, "rate_m_per_min", None)
        quantity_unit = (getattr(operation, "quantity_unit", "") or "").strip().upper()
        if rate is not None and rate > 0 and quantity_unit in ("M", "米"):
            return max(1, overhead + ceil(quantity / Decimal(str(rate))))
        # FIXED 工序的 standard_qty 记的是「1 批 / 1 缸」而非计量单位，
        # 若按数量相乘会把一缸染色、一轴织造的固定时长放大成上百天。
        if (getattr(operation, "duration_mode", "") or "").upper() == "FIXED":
            return max(1, overhead + (getattr(operation, "standard_minutes", 0) or 0))
        standard_qty = Decimal(str(getattr(operation, "standard_qty", 1) or 1))
        work_count = max(1, ceil(quantity / standard_qty))
        return max(1, overhead + work_count * (getattr(operation, "standard_minutes", 0) or 0))

    @classmethod
    async def _load_production_rates(cls, session, tenant_id, operation_names, product_ids,
                                    batch_rows=None):
        operation_labels = {}
        for operation_id, (code, name) in operation_names.items():
            code = (code or "").strip().upper()
            name = name or ""
            if code == "OP-101" or "片染" in name:
                operation_labels[operation_id] = "片染"
            elif code == "OP-102" or "束染" in name:
                operation_labels[operation_id] = "束染"
            elif cls._operation_role(code, name) == "WEAVE":
                operation_labels[operation_id] = "织造"
        if not operation_labels:
            return None
        labels = set(operation_labels.values())
        try:
            dye_rates = await load_dye_rates(session, tenant_id, labels - {"织造"})
        except DyeSpeedMigrationRequired as exc:
            raise CustomException(msg=str(exc), status_code=503) from exc
        weaving_speeds, weaving_densities, weaving_beam_types = ({}, {}, {})
        workshop_names = {}
        if "织造" in labels:
            weaving_speeds, weaving_densities, weaving_beam_types = await load_weaving_rate_context(
                session, tenant_id, batch_rows or [],
            )
            workshop_rows = await session.execute(select(
                WorkshopModel.id, WorkshopModel.workshop_name,
            ).where(WorkshopModel.tenant_id == tenant_id))
            workshop_names = {
                int(row.id): str(row.workshop_name or "") for row in workshop_rows.all()
            }
        return ProductionRates(
            operation_labels,
            {operation_id: {} for operation_id, label in operation_labels.items() if label == "织造"},
            {operation_id: dye_rates.get(label, {}) for operation_id, label in operation_labels.items() if label != "织造"},
            await load_workshop_efficiencies(session, tenant_id),
            weaving_speeds=weaving_speeds,
            weaving_densities=weaving_densities,
            weaving_beam_types=weaving_beam_types,
            workshop_names=workshop_names,
        )

    @classmethod
    def _machine_minutes(
        cls,
        operation: ProcessOperationModel,
        machine: MachineModel,
        quantity: Decimal,
        operation_mappings: list[ProductResourceMappingModel],
        capacity_basis: str,
        owner_product_id: int | None = None,
        production_rates: ProductionRates | None = None,
        owner_batch_id: int | None = None,
        beam_type: str | None = None,
        beam_allocations: list[tuple[str, Decimal] | tuple[str, Decimal, str | None]] | None = None,
    ) -> int:
        """片染、束染和织造按机台速度及其所属车间效率计时。

        其他米制任务的最小连续量在页面以米/批维护，它代表设备连续运行
        24 小时可完成的米数，因此按「数量 ÷ 最小连续量 × 1440」折算分钟。
        产能矩阵的实际/标准产能只用于显示和候选排序，不能把没有实际产能
        的已分配设备排除在外。

        单位或最小连续量缺失必须维护基础数据，不能退回默认 60 分钟掩盖缺口。
        非米制的明确计量工序仍使用其工艺周期。
        """
        quantity_unit = (getattr(operation, "quantity_unit", "") or "").strip().upper()
        if production_rates is not None and operation.operation_id in production_rates.operation_labels:
            if quantity_unit not in ("M", "米"):
                label = production_rates.operation_labels[operation.operation_id]
                raise CustomException(msg=f"{label}工序的加工计量单位必须为米", status_code=400)
            overhead = (getattr(operation, "setup_minutes", 0) or 0) + (
                getattr(operation, "changeover_minutes", 0) or 0
            )
            if production_rates.operation_labels[operation.operation_id] == "织造" and beam_allocations is not None:
                try:
                    if beam_allocations and all(len(item) == 3 for item in beam_allocations):
                        types = [normalize_beam_type(item[0]) for item in beam_allocations]
                        workshop = normalize_workshop_name(
                            production_rates.workshop_names.get(getattr(machine, "workshop_id", None))
                        )
                        speeds = [production_rates.weaving_speeds.get((workshop, kind)) for kind in types]
                        if speeds and all(speed is not None and speed == speeds[0] for speed in speeds):
                            allocations = [(types[0], Decimal(str(quantity)))]
                        else:
                            allocations = allocate_beam_meters(
                                quantity, types, [item[1] for item in beam_allocations],
                                [item[2] for item in beam_allocations],
                            )
                    else:
                        if any(len(item) != 2 for item in beam_allocations):
                            raise ValueError("织轴工时分配格式无效")
                        allocations = [(str(item[0]), Decimal(str(item[1]))) for item in beam_allocations]
                        if sum((meters for _, meters in allocations), Decimal(0)) != Decimal(str(quantity)):
                            raise ValueError("逐轴分配米数与任务加工米数不一致")
                except (ValueError, TypeError, InvalidOperation) as exc:
                    raise CustomException(msg=str(exc), status_code=400) from exc
                minutes = production_rates.weaving_minutes_for_allocations(
                    batch_id=owner_batch_id,
                    workshop_name=production_rates.workshop_names.get(
                        getattr(machine, "workshop_id", None),
                    ) or "",
                    allocations=allocations,
                    workshop_id=getattr(machine, "workshop_id", None),
                ) if owner_batch_id is not None else None
                if minutes is None:
                    raise CustomException(
                        msg=f"设备 {machine.machine_code} 缺少所选织轴类型的有效车速或纬密",
                        status_code=400,
                    )
                return max(1, overhead + ceil(minutes))
            rate = production_rates.for_machine(
                operation.operation_id, owner_product_id, machine.machine_code,
                batch_id=owner_batch_id,
                workshop_name=production_rates.workshop_names.get(getattr(machine, "workshop_id", None)),
                beam_type=beam_type,
            )
            if rate is None:
                error = MissingWeavingRate if production_rates.operation_labels[operation.operation_id] == "织造" else CustomException
                raise error(
                    msg=f"设备 {machine.machine_code} {production_rates.missing_reason(operation.operation_id)}",
                    status_code=400,
                )
            efficiency = production_rates.efficiency_factor(getattr(machine, "workshop_id", None))
            return max(1, overhead + ceil(quantity / (rate * efficiency)))
        if not quantity_unit:
            raise CustomException(msg=f"工序 {getattr(operation, 'id', '')} 缺少加工计量单位，不能计算设备工时", status_code=400)
        if quantity_unit in ("M", "米"):
            capacity = cls._minimum_continuous_capacity(
                machine, operation_mappings, owner_product_id,
            )
            if capacity > 0:
                overhead = (getattr(operation, "setup_minutes", 0) or 0) + (
                    getattr(operation, "changeover_minutes", 0) or 0
                )
                return max(1, overhead + ceil(quantity * 1440 / Decimal(str(capacity))))
            raise CustomException(msg=f"设备 {getattr(machine, 'machine_code', '')} 缺少有效日产能，不能使用默认工时排产，请维护产能矩阵", status_code=400)
        return cls._operation_minutes(operation, quantity)

    @staticmethod
    def _minimum_continuous_capacity(
        machine: MachineModel,
        operation_mappings: list[ProductResourceMappingModel],
        owner_product_id: int | None = None,
    ) -> float:
        """返回该产品在设备上的最小连续量，单位为米/日（按 24 小时）。

        产品×设备映射有最小连续量时优先使用它；没有维护时，使用机台
        实际日产能，再没有实际日产能时回落到标准日产能。以上数值统一
        按米/日解释，映射里的 min_batch_qty 在排产工时中就是最小连续量。
        """
        values: list[float] = []
        for mapping in operation_mappings:
            if str(getattr(mapping, "resource_code", "")).strip() != str(getattr(machine, "machine_code", "")).strip():
                continue
            if owner_product_id is not None and getattr(mapping, "product_id", None) != owner_product_id:
                continue
            try:
                value = float(getattr(mapping, "min_batch_qty", None) or 0)
            except (TypeError, ValueError):
                value = 0.0
            if value > 0:
                values.append(value)
        if values:
            return max(values)
        for value in (
            getattr(machine, "actual_capacity", None),
            getattr(machine, "batch_capacity", None),
        ):
            try:
                capacity = float(value or 0)
            except (TypeError, ValueError):
                capacity = 0.0
            if capacity > 0:
                return capacity
        return 0.0

    @staticmethod
    def _machine_matches_operation(
        machine: MachineModel,
        operation: ProcessOperationModel,
        mappings: list[ProductResourceMappingModel],
        owner_product_id: int | None = None,
    ) -> bool:
        """按产品-工序资源映射筛选设备，避免工序被排到错误类型的设备。

        mappings 已按面料类别并入同类产品的映射；FIXED 是产品级硬约束，只在
        本产品自己的映射里生效，不能因为同类别的其他产品锁死机台而窄化整类。
        """
        if mappings:
            fixed_codes = {
                item.resource_code for item in mappings
                if getattr(item, "mapping_type", "") == "FIXED"
                and item.status == "ACTIVE" and item.resource_type == operation.resource_type
                and (
                    owner_product_id is None
                    or getattr(item, "product_id", None) == owner_product_id
                )
            }
            if fixed_codes and machine.machine_code not in fixed_codes:
                return False
            return any(
                mapping.resource_type == operation.resource_type
                and mapping.resource_code == machine.machine_code
                and mapping.status == "ACTIVE"
                for mapping in mappings
            )
        # 没有映射时不猜测设备能力；调用方会把它作为数据维护告警返回。
        return False

    @staticmethod
    def _preferred_machine_ids(
        operation_mappings: list[ProductResourceMappingModel],
        eligible_machines: list[MachineModel],
        owner_product_id: int | None = None,
    ) -> set[int]:
        """该产品这道工序标了 PREFERRED 的机台集合。

        mapping_type 此前没有任何代码读取，PREFERRED 与 ALLOWED 完全等价，
        于是优先机台空着、活派到别的台上（MW262000 片染标 PREFERRED=P6、实排 P7）。
        接法见 PREFERRED_MACHINE_DEVIATION_MINUTES。
        """
        codes = {
            str(mapping.resource_code or "").strip().upper()
            for mapping in operation_mappings
            if str(mapping.mapping_type or "").strip().upper() == "PREFERRED"
            and str(mapping.status or "ACTIVE").upper() == "ACTIVE"
            and (
                owner_product_id is None
                or getattr(mapping, "product_id", None) == owner_product_id
            )
        }
        if not codes:
            return set()
        return {
            int(machine.id)
            for machine in eligible_machines
            if str(machine.machine_code or "").strip().upper() in codes
        }

    @staticmethod
    def _effective_capacity(
        machine: MachineModel,
        operation_mappings: list[ProductResourceMappingModel],
        basis: str,
        owner_product_id: int | None = None,
    ) -> float:
        """该产品在这台设备上的有效产能（与产能矩阵页「有效产能」同口径）。

        日产能基准：优先取设备实绩 xinlan_machine.actual_capacity，无实绩时回落到设备
        台账标准产能 batch_capacity；再乘该产品在本设备上的效率系数。「设备额定产能」
        口径只用标准产能、不乘产品级效率系数；「产品类别 × 设备平均产能」口径取同类
        产品在这台设备上有效产能的平均值，与产能矩阵页的类别均值一致。没有产能数据的
        设备返回 0，调用方按「不计罚分」处理，不用假数据填充。
        """
        basis_is_rated = basis == "设备额定产能"
        basis_is_category_avg = basis == "产品类别 × 设备平均产能"

        def _positive(value) -> float:
            try:
                number = float(value) if value is not None else 0.0
            except (TypeError, ValueError):
                return 0.0
            return number if number > 0 else 0.0

        def _factor(row) -> float:
            try:
                value = float(getattr(row, "efficiency_factor", None))
            except (TypeError, ValueError):
                return 1.0
            return value if value > 0 else 1.0

        capacity = 0.0 if basis_is_rated else _positive(
            getattr(machine, "actual_capacity", None)
        )
        if capacity <= 0:
            capacity = _positive(getattr(machine, "batch_capacity", None))
        if capacity <= 0:
            return 0.0
        if basis_is_rated:
            return capacity
        matching = [
            item for item in operation_mappings
            if item.resource_code == machine.machine_code
        ]
        if basis_is_category_avg:
            # 同一产品可能有多条历史映射，按产品去重后取均值，避免行数多的产品被加权。
            per_product: dict[object, float] = {}
            for item in matching:
                key = getattr(item, "product_id", None)
                if key in per_product:
                    continue
                per_product[key] = capacity * _factor(item)
            if per_product:
                return sum(per_product.values()) / len(per_product)
        # 「产品 × 设备实际产能」：只认本产品自己的效率系数；本产品没维护映射时
        # 按设备实绩原值计算，不借用同类产品的系数。
        row = next(
            (
                item for item in matching
                if owner_product_id is None
                or getattr(item, "product_id", None) == owner_product_id
            ),
            None,
        )
        return capacity * (_factor(row) if row is not None else 1.0)

    @staticmethod
    def _has_machine_capability(
        operation: ProcessOperationModel,
        product_id: int,
        mappings: list[ProductResourceMappingModel],
        scope_product_ids: set[int] | None = None,
    ) -> bool:
        """该产品的这道工序是否维护过设备能力映射。

        ERP 里有些工序不落在编号机台上（整经、球经在车间按单组织，穿综在穿综架
        完成，只登记车间和筘号），因此不会有产品-工序设备映射。这类工序按「不占
        用设备」跳过，不参与设备分配也不阻断后续工序；与「有映射但当前无可用
        设备」区分开，后者仍按数据/产能问题处理。设备能力按面料类别组织，同类别
        其他产品维护过的设备同样算本产品具备能力。
        """
        allowed = scope_product_ids or {product_id}
        return any(
            mapping.product_id in allowed
            and mapping.operation_id == operation.operation_id
            and mapping.resource_type == operation.resource_type
            and mapping.status == "ACTIVE"
            for mapping in mappings
        )

    @classmethod
    async def _load_mapping_scope(
        cls,
        session: AsyncSession,
        tenant_id: str,
        product_ids,
    ) -> dict[int, set[int]]:
        """按面料类别把订单产品映射到候选产品集合（含自身）。

        设备能力在系统设置里是按面料类别维护的，订单产品常常是新开发的颜色或
        规格，自身没有历史映射；这时同类产品的设备能力就是它的候选设备来源。
        面料类别为空的产品只保留自身，不跨类借用。
        """
        ids = {int(value) for value in product_ids if value is not None}
        if not ids:
            return {}
        rows = (
            await session.execute(
                text(
                    """
                    SELECT id, NULLIF(btrim(product_category), '') AS category
                    FROM public.xinlan_product
                    WHERE tenant_id = :tenant_id
                      AND id = ANY(CAST(:ids AS BIGINT[]))
                    """
                ),
                {"tenant_id": tenant_id, "ids": sorted(ids)},
            )
        ).mappings().all()
        category_of = {int(row["id"]): row["category"] for row in rows}
        categories = {value for value in category_of.values() if value}
        siblings: dict[str, set[int]] = {}
        if categories:
            rows = (
                await session.execute(
                    text(
                        """
                        SELECT id, NULLIF(btrim(product_category), '') AS category
                        FROM public.xinlan_product
                        WHERE tenant_id = :tenant_id
                          AND NULLIF(btrim(product_category), '') = ANY(CAST(:categories AS TEXT[]))
                        """
                    ),
                    {"tenant_id": tenant_id, "categories": sorted(categories)},
                )
            ).mappings().all()
            for row in rows:
                siblings.setdefault(row["category"], set()).add(int(row["id"]))
        return {
            product_id: (siblings.get(category_of.get(product_id)) or {product_id})
            for product_id in ids
        }

    @staticmethod
    def _scoped_mappings(
        mappings: list[ProductResourceMappingModel],
        product_id: int,
        operation_id: int,
        scope_product_ids: set[int] | None = None,
    ) -> list[ProductResourceMappingModel]:
        """本产品映射在前、同面料类别其他产品的映射在后。

        顺序有业务含义：有效产能按顺序取到本产品自己的效率系数，同类产品的映射
        只提供候选设备与类别均值，不覆盖本产品维护过的数据。
        """
        scope = scope_product_ids or {product_id}
        own: list = []
        siblings: list = []
        for mapping in mappings:
            if mapping.operation_id != operation_id or mapping.product_id not in scope:
                continue
            if mapping.product_id == product_id:
                own.append(mapping)
            else:
                siblings.append(mapping)
        return own + siblings

    @classmethod
    async def _drop_unscheduled_operations(
        cls,
        session: AsyncSession,
        tenant_id: str,
        operations_by_route: dict[int, list[ProcessOperationModel]],
    ) -> dict[int, list[ProcessOperationModel]]:
        """筛选需要分配编号机台的工序，不删除完整路线中的车间工序校验。

        求解器与顺序回退都是按工序顺序逐道往下推的，剔除后紧邻的前后工序自动
        非机台工序的标准工时由正式倒排和完整路线终检另行处理，不能当作零工时。
        """
        operation_ids = {
            int(operation.operation_id)
            for operations in operations_by_route.values()
            for operation in operations
        }
        if not operation_ids:
            return operations_by_route
        excluded = set(
            (
                await session.scalars(
                    select(OperationModel.id).where(
                        OperationModel.tenant_id == tenant_id,
                        OperationModel.id.in_(operation_ids),
                        OperationModel.operation_code.in_(
                            cls.UNSCHEDULED_OPERATION_CODES | cls.MACHINELESS_OPERATION_CODES
                        ),
                    )
                )
            ).all()
        )
        return {
            route_id: [
                operation
                for operation in operations
                if int(operation.operation_id) not in excluded
            ]
            for route_id, operations in operations_by_route.items()
        }

    @staticmethod
    def _has_reservation_conflict(
        resource_type: str,
        resource_code: str,
        start_at: datetime,
        end_at: datetime,
        reservations: list[ScheduleResourceReservationModel],
        exclude_task_id: int | None = None,
    ) -> bool:
        """检查织轴、钢筘和物料等非设备资源的时间占用。"""
        # 物料是按数量供给，不是编号级互斥资源；同一纱线编码可以被多个
        # 任务同时引用，数量/缺口由库存与采购保障校验负责，不能把编码本身
        # 当成织轴一样的独占锁，否则同一批库存会导致整张方案无法确认。
        if resource_type == "MATERIAL":
            return False
        # 机器时窗冲突不在这里按整段任务窗判定：生成器已经按生产片段把任务
        # 绕开同设备其他任务的时窗（xinlan_schedule_task_segment 可见），
        # confirm_plan 的 _has_resource_conflict 与就绪性 machine_window 都是
        # 片段级口径。这里继续用整段窗比对，会把「片段已绕开、仅整段窗重叠」
        # 的正常方案误报成资源占用（J2 跨日任务被相邻任务包围的典型场景）。
        if resource_type == "MACHINE":
            return False
        if resource_type == "COMB":
            # 钢筘是规格数量资源，容量由 _comb_spec_capacity 统一校验。
            return False
        return any(
            reservation.resource_type == resource_type
            and reservation.resource_code == resource_code
            and reservation.task_id != exclude_task_id
            and ScheduleService._overlaps(
                start_at,
                end_at,
                reservation.reserved_from,
                reservation.reserved_to,
            )
            for reservation in reservations
        )

    @staticmethod
    def _reservation_specs(
        machine: MachineModel,
        support_resources: list[tuple[str, str]],
    ) -> list[tuple[str, str]]:
        """返回任务应占用的全部资源，并消除同一任务内的重复资源。"""
        specs: list[tuple[str, str]] = [("MACHINE", machine.machine_code)]
        specs.extend(support_resources)
        return list(dict.fromkeys(specs))

    @staticmethod
    async def _lock_reservation_resources(
        session: AsyncSession,
        tenant_id: str,
        specs: list[tuple[str, str]],
    ) -> None:
        """对资源键取得事务级锁，避免并发确认抢占同一资源时间窗。"""
        for resource_type, resource_code in sorted(set(specs)):
            await session.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
                {"lock_key": f"xinlan-reservation:{tenant_id}:{resource_type}:{resource_code}"},
            )

    @classmethod
    async def _mark_beams_in_use(
        cls, session: AsyncSession, tenant_id: str, task_ids: list[int], now: datetime
    ) -> None:
        """计划占用由 HELD 预占表达；实际状态只由真实生命周期事件推进。"""
        return

    @classmethod
    async def _release_task_beams(
        cls, session: AsyncSession, tenant_id: str, task_ids: list[int], now: datetime
    ) -> None:
        """取消计划仅释放预占，不把实际上机中的轴伪造为空轴。"""
        return

    @classmethod
    async def _mark_combs_in_use(
        cls, session: AsyncSession, tenant_id: str, task_ids: list[int], now: datetime
    ) -> None:
        """钢筘是规格数量资源，正式排产只增加规格级 HELD 数量预占。

        不再把台账行批量改成 MOUNTING；否则会把规格库存误降成编号状态，
        也会破坏协议要求的「库存总量 − 在机数量 − 时窗预占数量」口径。
        """
        return

    @classmethod
    async def _release_task_combs(
        cls, session: AsyncSession, tenant_id: str, task_ids: list[int], now: datetime
    ) -> None:
        """释放钢筘只释放规格级 HELD 预占，不改钢筘台账状态。"""
        return

    @classmethod
    async def _release_task_resources(
        cls, session: AsyncSession, tenant_id: str, task_ids: list[int], now: datetime
    ) -> None:
        """撤销/重排清扫任务时一并释放织轴与钢筘，先退预占再判空闲，避免台账留下死占用。"""

        if not task_ids:
            return
        await session.execute(
            text(
                """
                UPDATE public.xinlan_resource_reservation
                SET status = 'RELEASED'
                WHERE tenant_id = :tenant_id AND task_id = ANY(:task_ids) AND status = 'HELD'
                """
            ),
            {"tenant_id": tenant_id, "task_ids": task_ids, "now": now},
        )
        await cls._release_task_beams(session, tenant_id, task_ids, now)
        await cls._release_task_combs(session, tenant_id, task_ids, now)
        # 钢筘台账状态是 ERP/人工维护的事实，不因规格级预占改写。

    @staticmethod
    def _sync_task_reservations(
        session: AsyncSession,
        tenant_id: str,
        task: ScheduleTaskModel,
        specs: list[tuple[str, str]],
        reservations: list[ScheduleResourceReservationModel],
    ) -> None:
        """使任务的 HELD 预占与当前资源和时间窗一致，避免重复写入。"""
        desired = set(specs)
        existing = [
            reservation
            for reservation in reservations
            if reservation.task_id == task.id and reservation.status == "HELD"
        ]
        by_spec: dict[tuple[str, str], ScheduleResourceReservationModel] = {}
        for reservation in existing:
            key = (reservation.resource_type, reservation.resource_code)
            if key in by_spec:
                reservation.status = "RELEASED"
                continue
            by_spec[key] = reservation

        for resource_type, resource_code in desired:
            reservation = by_spec.pop((resource_type, resource_code), None)
            reserved_qty = (
                Decimal(str(getattr(task, "reed_required_qty", 1) or 1))
                if resource_type == "COMB"
                else Decimal("1")
            )
            if reservation is None:
                session.add(
                    ScheduleResourceReservationModel(
                        tenant_id=tenant_id,
                        task_id=task.id,
                        resource_type=resource_type,
                        resource_code=resource_code,
                        resource_specification=resource_code if resource_type == "COMB" else None,
                        reserved_qty=reserved_qty,
                        reserved_from=(
                            getattr(task, "_beam_reserved_from", task.start_at)
                            if resource_type == "BEAM"
                            else getattr(task, "_reed_reserved_from", task.start_at)
                            if resource_type == "COMB"
                            else task.start_at
                        ),
                        reserved_to=(
                            getattr(task, "_reed_reserved_to", task.end_at)
                            if resource_type == "COMB" else task.end_at
                        ),
                        status="HELD",
                    )
                )
            else:
                reservation.reserved_from = (
                    getattr(task, "_beam_reserved_from", task.start_at)
                    if resource_type == "BEAM"
                    else getattr(task, "_reed_reserved_from", task.start_at)
                    if resource_type == "COMB"
                    else task.start_at
                )
                reservation.reserved_to = (
                    getattr(task, "_reed_reserved_to", task.end_at)
                    if resource_type == "COMB" else task.end_at
                )
                if resource_type == "COMB":
                    reservation.resource_specification = resource_code
                    reservation.reserved_qty = reserved_qty

        for obsolete in by_spec.values():
            obsolete.status = "RELEASED"

    @classmethod
    async def _reusable_own_beams(
        cls, session: AsyncSession, tenant_id: str, task: ScheduleTaskModel
    ) -> list[tuple[int, str]]:
        """本任务仍在持有的织轴 (id, beam_code)，按原锁定顺序返回。

        只有「任务处于锁定态」或「本任务当前仍有 HELD 预占」才算真正持有：解锁会把预占
        置 RELEASED 并放开台账状态，此时任务上残留的 beam_ids 不能再当作既有占用复用，
        否则排产会把已经放回空闲池的旧轴重新占上。
        """
        own_ids = [int(value) for value in (task.beam_ids or []) if value is not None]
        if not own_ids and task.beam_id is not None:
            own_ids = [int(task.beam_id)]
        if not own_ids:
            return []
        held_codes = set(
            (
                await session.scalars(
                    select(ScheduleResourceReservationModel.resource_code).where(
                        ScheduleResourceReservationModel.tenant_id == tenant_id,
                        ScheduleResourceReservationModel.task_id == task.id,
                        ScheduleResourceReservationModel.resource_type == "BEAM",
                        ScheduleResourceReservationModel.status == "HELD",
                    )
                )
            ).all()
        )
        if not held_codes and str(task.lock_state or "").upper() != "LOCKED":
            return []
        by_id = {
            int(beam.id): beam.beam_code
            for beam in (
                await session.scalars(
                    select(BeamModel).where(
                        BeamModel.tenant_id == tenant_id,
                        BeamModel.id.in_(own_ids),
                    )
                )
            ).all()
        }
        return [
            (beam_id, by_id[beam_id])
            for beam_id in own_ids
            if by_id.get(beam_id) and (not held_codes or by_id[beam_id] in held_codes)
        ]

    @classmethod
    async def _task_support_resources(
        cls,
        session: AsyncSession,
        tenant_id: str,
        task: ScheduleTaskModel,
        machine: MachineModel,
        blocked_resource_codes: set[str] | None = None,
        soft: bool = False,
        extra_reservations: list | None = None,
        active_held_reservations: list[ScheduleResourceReservationModel] | None = None,
        allow_shortage: bool = False,
    ) -> list[tuple[str, str]]:
        """读取任务对应的织轴、钢筘和纱线资源，并校验主数据和库存。

        确认/锁定/调整阶段以硬校验读取（soft=False）：缺参数、缺编号或纱线
        缺口直接抛错阻断。试排生成即预占时以 soft=True 柔性读取：只挑当时可用、
        无 HELD 冲突的织轴与钢筘编号，选不满也不阻断，缺口留给就绪面板提示；
        纱线按数量供给，不在此阶段预占。当前本地模型以织造设备作为织轴、钢筘
        和纱线的使用边界，染色等非织造设备不强行关联织造专用资源。
        """
        machine_text = " ".join(
            str(value or "") for value in (machine.machine_code, machine.machine_type, machine.machine_name)
        ).upper()
        # 只由织造设备承担织轴/钢筘需求：分经机台的 machine_type 是 WARPING，但它上的织轴
        # 就是织造要用的同一套（分完直接上机），把它算进来会让一条链各占一套、翻倍吃掉空闲池。
        if not any(marker in machine_text for marker in ("WEAVE", "织", "LOOM")):
            if soft:
                # 试排预占只覆盖设备、织轴与钢筘；纱线按数量供给，确认时才建预占。
                return []
            if any(marker in machine_text for marker in ("DYE", "染", "DYEING")):
                # 染色任务不消耗织造专用钢筘，但锁定时仍必须校验本批次 BOM
                # 计算出的实际纱线需求，不能只因存在少量库存就允许锁定。
                if allow_shortage:
                    contexts, _ = await cls.get_dye_resources_batch(session, tenant_id, [task.id])
                    dye_context = contexts.get(task.id, {"yarns": []})
                else:
                    dye_context = await cls.get_dye_resources(session, tenant_id, task.id)
                dye_resources: list[tuple[str, str]] = []
                for yarn in dye_context["yarns"]:
                    if not yarn["material_code"]:
                        if allow_shortage:
                            continue
                        raise CustomException(msg=f"任务 {task.task_no} 缺少染色纱线物料，不能锁定", status_code=400)
                    if not yarn["requirement_known"]:
                        if allow_shortage:
                            continue
                        raise CustomException(
                            msg=f"任务 {task.task_no} 的纱线 {yarn['material_code']} 缺少有效 BOM 定额，不能锁定",
                            status_code=400,
                        )
                    if not yarn.get("inventory_data_synced", False):
                        if allow_shortage:
                            continue
                        raise CustomException(
                            msg=(
                                f"任务 {task.task_no} 的纱线 {yarn['material_code']} "
                                "原纱供给数据未同步，不能锁定"
                            ),
                            status_code=400,
                        )
                    # 已知数量缺口属于最晚备齐风险，不是锁定前的硬阻断。
                    dye_resources.append(("MATERIAL", yarn["material_code"]))
                if not dye_resources and not allow_shortage:
                    raise CustomException(msg=f"任务 {task.task_no} 未配置染色纱线物料，不能锁定", status_code=400)
                return dye_resources
            return []

        # 空轴必须在本链路染色开始前到位；编号预占覆盖染色至织造结束。
        dye_start = await session.scalar(text("""
            SELECT min(d.start_at) FROM public.xinlan_schedule_task d
            JOIN public.xinlan_machine m ON m.tenant_id=d.tenant_id AND m.id=d.machine_id
            WHERE d.tenant_id=:tenant AND d.plan_id=:plan AND d.status NOT IN ('CANCELLED','CANCELED')
              AND (upper(m.machine_type) LIKE '%DYE%' OR m.machine_type LIKE '%染%')
              AND (d.batch_id=:batch OR EXISTS (SELECT 1 FROM public.xinlan_schedule_task_batch tb
                  WHERE tb.tenant_id=d.tenant_id AND tb.task_id=d.id AND tb.batch_id=:batch))
        """), {"tenant": tenant_id, "plan": task.plan_id, "batch": task.batch_id})
        task._beam_reserved_from = min(task.start_at, dye_start) if dye_start else task.start_at

        row = (
            await session.execute(
                text(
                    """
                    SELECT p.beam_id, p.comb_id, p.beam_type,
                           product.product_category, warp.specification AS yarn_spec,
                           p.reed_specification, p.required_reed_qty,
                           p.warp_material_id, p.weft_material_id,
                           beam.beam_code, beam.status AS beam_status,
                           tech_beam.beam_code AS tech_card_beam_code,
                           tech_beam.beam_specification AS tech_card_beam_specification,
                           tech_beam.beam_type AS tech_card_beam_type,
                           tech_beam.machine_model AS tech_card_machine_model,
                           COALESCE(NULLIF(trim(tech_beam.beam_code), ''), beam.beam_code)
                               AS preferred_beam_code,
                           COALESCE(NULLIF(trim(tech_beam.beam_specification), ''), beam.specification,
                                    NULLIF(trim(order_card.item_c_spec), '')) AS preferred_beam_specification,
                           batch.quantity AS batch_quantity,
                           comb.comb_code, comb.status AS comb_status,
                           warp.material_code AS warp_code,
                           weft.material_code AS weft_code,
                           COALESCE((
                               SELECT SUM(i.on_hand_qty)
                               FROM public.xinlan_inventory_lot i
                               WHERE i.tenant_id = p.tenant_id
                                 AND i.material_id = p.warp_material_id
                                 AND COALESCE(i.quality_status, 'QUALIFIED') NOT IN ('UNQUALIFIED', '不合格')
                                 AND COALESCE(i.status, 'AVAILABLE') IN ('AVAILABLE', 'ACTIVE', '可用', '在库')
                                 AND COALESCE(i.source_system, 'WMS') <> 'WMS-PICKED'
                           ), 0) AS warp_available_qty,
                           COALESCE((
                               SELECT COUNT(*)
                               FROM public.xinlan_inventory_lot i
                               WHERE i.tenant_id = p.tenant_id
                                 AND i.material_id = p.warp_material_id
                           ), 0) AS warp_inventory_row_count,
                           COALESCE((
                               SELECT SUM(i.on_hand_qty)
                               FROM public.xinlan_inventory_lot i
                               WHERE i.tenant_id = p.tenant_id
                                 AND i.material_id = p.weft_material_id
                                 AND COALESCE(i.quality_status, 'QUALIFIED') NOT IN ('UNQUALIFIED', '不合格')
                                 AND COALESCE(i.status, 'AVAILABLE') IN ('AVAILABLE', 'ACTIVE', '可用', '在库')
                                 AND COALESCE(i.source_system, 'WMS') <> 'WMS-PICKED'
                           ), 0) AS weft_available_qty,
                           COALESCE((
                               SELECT COUNT(*)
                               FROM public.xinlan_inventory_lot i
                               WHERE i.tenant_id = p.tenant_id
                                 AND i.material_id = p.weft_material_id
                           ), 0) AS weft_inventory_row_count
                    FROM public.xinlan_schedule_task task
                    JOIN public.xinlan_production_batch batch
                      ON batch.tenant_id = task.tenant_id AND batch.id = task.batch_id
                    JOIN public.xinlan_production_order production_order
                      ON production_order.tenant_id = batch.tenant_id
                     AND production_order.id = batch.production_order_id
                    JOIN public.xinlan_sales_order_line line
                      ON line.tenant_id = production_order.tenant_id
                     AND line.id = production_order.sales_order_line_id
                    JOIN public.xinlan_sales_order sales_order
                      ON sales_order.tenant_id = line.tenant_id
                     AND sales_order.id = line.sales_order_id
                    JOIN public.xinlan_product product
                      ON product.tenant_id = line.tenant_id
                     AND product.id = line.product_id
                    LEFT JOIN LATERAL (
                        SELECT NULLIF(trim(oo.product_spec), '') AS item_c_spec
                        FROM public.xinlan_original_order oo
                        WHERE oo.tenant_id = line.tenant_id
                          AND oo.order_no = sales_order.sales_order_no
                          AND (
                              (NULLIF(trim(line.source_detail_key), '') IS NOT NULL
                               AND oo.source_detail_key = line.source_detail_key)
                              OR
                              (NULLIF(trim(line.source_detail_key), '') IS NULL
                               AND upper(trim(oo.order_product_no)) = upper(trim(product.product_code)))
                          )
                        ORDER BY oo.seq_no NULLS LAST, oo.id
                        LIMIT 1
                    ) order_card ON TRUE
                    LEFT JOIN public.xinlan_product_scheduling_parameter p
                      ON p.tenant_id = batch.tenant_id
                     AND p.product_id = line.product_id
                     AND p.route_id = batch.route_id
                     AND p.status = 'ACTIVE'
                    LEFT JOIN public.xinlan_beam beam
                      ON beam.tenant_id = p.tenant_id AND beam.id = p.beam_id
                    LEFT JOIN LATERAL (
                        SELECT NULLIF(trim(k.zhizhoutiaomao), '') AS beam_code,
                               NULLIF(trim(k.guige), '') AS beam_specification,
                               NULLIF(trim(k.zhizhoulei), '') AS beam_type,
                               NULLIF(trim(k.jixing), '') AS machine_model
                        FROM stg.stg_raw_x_zhizaozhizhougongyika k
                        -- 织轴选择只按订单产品规格找到轴型；不按产品编码、生产订单或路线绑定织轴。
                        WHERE NULLIF(trim(order_card.item_c_spec), '') IS NOT NULL
                          AND NULLIF(trim(k.guige), '') IS NOT NULL
                          AND upper(trim(k.guige)) = upper(trim(order_card.item_c_spec))
                          AND NULLIF(trim(k.zhizhoulei), '') IS NOT NULL
                        ORDER BY
                            CASE WHEN upper(coalesce(k.status, '')) IN ('已上机', 'ACTIVE', '有效') THEN 0 ELSE 1 END,
                            k.etl_ts DESC NULLS LAST,
                            k.id DESC NULLS LAST
                        LIMIT 1
                    ) tech_beam ON TRUE
                    LEFT JOIN public.xinlan_comb comb
                      ON comb.tenant_id = p.tenant_id AND comb.id = p.comb_id
                    LEFT JOIN public.xinlan_material warp
                      ON warp.tenant_id = p.tenant_id AND warp.id = p.warp_material_id
                    LEFT JOIN public.xinlan_material weft
                      ON weft.tenant_id = p.tenant_id AND weft.id = p.weft_material_id
                    WHERE task.tenant_id = :tenant_id AND task.id = :task_id
                    ORDER BY p.effective_from DESC NULLS LAST, p.id DESC NULLS LAST
                    LIMIT 1
                    """
                ),
                {"tenant_id": tenant_id, "task_id": task.id},
            )
        ).mappings().first()
        if row is None:
            if soft or allow_shortage:
                return []
            raise CustomException(msg=f"任务 {task.task_no} 缺少织轴或钢筘排产参数，不能锁定", status_code=400)
        row = dict(row)
        row["beam_type"] = str(row.get("beam_type") or row.get("tech_card_beam_type") or "").strip() or None
        row["preferred_machine_model"] = row.get("tech_card_machine_model")
        # 订单工艺卡指定织轴优先于普通排产参数；指定轴不存在、不可用或被占用时，
        # 按业务口径回退到其他候选织轴，并在 readiness/预占结果中保留实际编号。

        # 原型数据通常只有一条“推荐织轴/钢筘”参数，但一个方案可能包含多个
        # 同时段织造任务。确认模拟方案时，从可用台账中选择未被本次方案占用的
        # 具体编号，形成真正可落库的编号级资源闭环；首选参数仍保持最高优先级。
        blocked = blocked_resource_codes or set()
        # 协议 §10.5 的「了机后还要经过周转缓冲」取系统设置全局值（资源与预警 → 织轴了机
        # 周转缓冲，单位小时）；台账行的 turnover_buffer_minutes 没有写入者，只在全局缺失时兜底。
        # 同一份 JSON 里的 resource.beam_type_strict_check 就是页面「轴型与机型强校验」开关。
        resource_rules = (
            await get_json_param("xinlan_operational_rules", session, tenant_id=tenant_id)
        ).get("resource", {})
        beam_buffer_hours = resource_rules.get("beam_turnaround_hours")

        # 优先同分类同原纱历史逐批均值；无历史用经授权的台账均值兼容，不能默认一根。
        demand = await cls._beam_demand_from_history(
            session,
            tenant_id,
            row["beam_type"],
            row["preferred_beam_specification"],
            Decimal(str(row["batch_quantity"] or 0)),
            product_category=row["product_category"], yarn_spec=row["yarn_spec"],
        )
        if demand["status"] != "OK" and not allow_shortage:
            raise CustomException(msg=f"任务 {task.task_no} 缺少有效匹配用轴历史及有效台账均值依据，不能正式占用织轴", status_code=400)
        beam_need = int(demand["qty"]) if demand["status"] == "OK" else 0

        async def choose_resources(
            resource_type: str, preferred_code: str | None, need: int = 1
        ) -> list[tuple[int, str]]:
            model = BeamModel if resource_type == "BEAM" else CombModel
            code_column = model.beam_code if resource_type == "BEAM" else model.comb_code
            query = select(model).where(model.tenant_id == tenant_id)
            if resource_type == "BEAM":
                # 实际了机/返厂可覆盖预计时间；统一由周期感知的可用性规则判定。
                query = query.where(~model.status.in_(["MAINTENANCE", "SCRAPPED"]))
                query = query.with_for_update()
                # 织轴按订单规格映射出的轴型做全局资源选择，不按产品、路线、车间或目标织机筛选。
            else:
                # 钢筘不再按具体编号选择；规格库存和时窗数量在下方统一核算。
                pass
            if resource_type == "BEAM":
                # Prefer physical empty beams over forecast releases; compatibility
                # and complete reservation-window checks still filter every row.
                query = query.order_by(case((model.status.in_(("AVAILABLE", "READY", "空闲", "可用")), 0), else_=1))
            if preferred_code:
                query = query.order_by(
                    case((code_column == preferred_code, 0), else_=1), model.id
                )
            else:
                query = query.order_by(model.id)

            # 预占冲突表通常远小于织轴台账；保留一次批量读取，候选织轴本身改为
            # 流式消费，一旦找到本任务所需根数就立即停止数据库游标。
            if active_held_reservations is None:
                held = list(
                    (
                        await session.scalars(
                            cls._active_held_reservations(tenant_id).where(
                                ScheduleResourceReservationModel.resource_type == resource_type,
                            )
                        )
                    ).all()
                )
            else:
                # 生成一条方案时，数据库中的既有 HELD 预占在本轮循环内不变；
                # 由调用方一次性读取，避免每个任务重复扫描任务、方案和预占表。
                # 本轮新选资源仍通过 blocked_resource_codes / extra_reservations
                # 逐任务校验，因此不会把动态冲突缓存掉。
                held = [
                    reservation
                    for reservation in active_held_reservations
                    if reservation.resource_type == resource_type
                ]

            def beam_usable(item: BeamModel) -> bool:
                # 空轴或有效释放时间加周转缓冲满足任务窗口才可选。
                # 实际仍占用且预计释放已过期时必须核实，不能按历史预计时间放行。
                if not beam_available_in_window(
                    item.status,
                    item.expected_off_machine_at,
                    beam_turnover_buffer_minutes(beam_buffer_hours, item.turnover_buffer_minutes),
                    task._beam_reserved_from,
                    **cls._beam_cycle_facts(item),
                ):
                    return False
                # 显式配置的 beam_type 是业务硬约束，不能因为全局强校验开关关闭
                # 就混选其它轴型；空值才进入自动推导。机型适配仍服从系统开关，
                # 这样兼容机型尚未维护的旧台账不会被误判为不可用。
                required_type = str(row["beam_type"] or "").strip()
                type_ok = not required_type or (
                    bool(str(item.beam_type or "").strip())
                    and beam_type_compatible(item.beam_type, required_type)
                )
                # 业务口径只按轴型和占用状态选织轴；工艺卡 JIXING、车间和机型适配不参与硬筛选。
                return type_ok

            # 空 beam_type 时先收集所有真正可用的候选，再优先选择“同一轴型
            # 能满足本次需求”的候选组。这样历史无法唯一推导轴型时，结果仍然
            # 可追溯且稳定；只有单一轴型数量不足时才跨轴型补足。
            available: list[BeamModel] = []
            candidates = await session.stream_scalars(query.execution_options(yield_per=256))
            try:
                async for candidate in candidates:
                    if resource_type == "BEAM" and not beam_usable(candidate):
                        continue
                    code = getattr(candidate, code_column.key)
                    if not code or code in blocked:
                        continue
                    if not cls._has_reservation_conflict(
                        resource_type,
                        code,
                        task._beam_reserved_from if resource_type == "BEAM" else task.start_at,
                        task.end_at,
                        held,
                        task.id,
                    ):
                        available.append(candidate)
            finally:
                await candidates.close()
            preferred_specification = str(row["preferred_beam_specification"] or "").strip()
            if resource_type == "BEAM" and preferred_specification:
                available.sort(
                    key=lambda item: (
                        0 if str(item.specification or "").strip() == preferred_specification else 1,
                        item.id,
                    )
                )
            if resource_type != "BEAM" or str(row["beam_type"] or "").strip():
                selected = available[: max(1, need)]
            else:
                groups: dict[str, list[BeamModel]] = {}
                for candidate in available:
                    key = str(candidate.beam_type or "").strip() or "未维护轴型"
                    groups.setdefault(key, []).append(candidate)
                # 同一轴型优先；并列时沿用台账排序，避免每次生成结果漂移。
                ranked_groups = sorted(
                    groups.values(),
                    key=lambda group: (
                        -sum(
                            1 for item in group
                            if preferred_specification
                            and str(item.specification or "").strip() == preferred_specification
                        ),
                        -len(group),
                        group[0].id,
                    ),
                )
                selected = next(
                    (group[: max(1, need)] for group in ranked_groups if len(group) >= max(1, need)),
                    [candidate for group in ranked_groups for candidate in group][: max(1, need)],
                )
            picked = [(candidate.id, getattr(candidate, code_column.key)) for candidate in selected]
            return picked

        # 已锁定/已预占过的织轴必须复用：重复确认或试排生成即预占后，这些轴已被本任务
        # HELD 预占、台账也已是上织机中/使用中，不会再出现在空闲候选池里。如果每次确认
        # 都从空闲池重挑，就会在不解锁的情况下把方案原有织轴换成别的编号（页面编号、
        # 预占记录都会无痕跳变）。
        own_beam_picks = await cls._reusable_own_beams(session, tenant_id, task)
        if own_beam_picks:
            owned_beams = (await session.scalars(select(BeamModel).where(
                BeamModel.tenant_id == tenant_id, BeamModel.id.in_([bid for bid, _ in own_beam_picks])
            ))).all()
            for beam in owned_beams:
                same_batch = bool(beam.current_batch_id and beam.current_batch_id == task.batch_id)
                if not same_batch and not beam_available_in_window(
                    beam.status, beam.expected_off_machine_at,
                    beam_turnover_buffer_minutes(beam_buffer_hours, beam.turnover_buffer_minutes),
                    task._beam_reserved_from, **cls._beam_cycle_facts(beam)):
                    raise CustomException(msg=f"已预占织轴 {beam.beam_code} 仍被其他批次占用或释放待核实，请按解锁审批重新排产", status_code=400)
        # 重新生成/调整时，任务上可能还留有上一轮较大需求量的 beam_ids。
        # 只计算 beam_need_more 不够：如果旧任务持有 3 根而当前需求降为 2 根，
        # 原实现会把 3 根全部带入 beam_picks，_sync_task_reservations 也就继续
        # 保留第 3 根 HELD 预占。按当前需求裁剪，后面的同步逻辑会释放多余编号。
        # 保持原顺序，第一根仍是 beam_id，便于页面和审计稳定显示。
        if len(own_beam_picks) > beam_need:
            own_beam_picks = own_beam_picks[:beam_need]
        beam_need_more = max(0, beam_need - len(own_beam_picks))
        # §10.5 放宽后，本任务已持有的轴（台账已是上织机中/使用中）也可能通过「预计了机
        # + 周转缓冲」的空闲判定，必须显式占住，否则会在 own_beam_picks 之外重复选到同一根。
        blocked = blocked | {code for _, code in own_beam_picks}
        new_beam_picks = (
            await choose_resources("BEAM", row["preferred_beam_code"], beam_need_more)
            if beam_need_more
            else []
        )
        beam_picks = own_beam_picks + new_beam_picks
        # 混型轴需要按每根真实米数计时；历史均值估计的根数可能不足，
        # 此时继续按原顺序挑选可用轴，而不是把未覆盖的米数分配给已有轴。
        while beam_picks:
            picked_beams = (await session.scalars(select(BeamModel).where(
                BeamModel.tenant_id == tenant_id,
                BeamModel.id.in_([beam_id for beam_id, _ in beam_picks])))).all()
            by_id = {int(beam.id): beam for beam in picked_beams}
            ordered = [by_id[int(beam_id)] for beam_id, _ in beam_picks if int(beam_id) in by_id]
            types = {str(beam.beam_type or "").strip() for beam in ordered}
            if len(types) <= 1:
                break
            if len(ordered) != len(beam_picks) or any(
                not beam.beam_type or beam.capacity is None or Decimal(str(beam.capacity)) <= 0
                or str(beam.capacity_unit or "").strip().upper() not in ("", "M", "METER", "METERS", "米")
                for beam in ordered
            ):
                if allow_shortage:
                    beam_picks = []
                    break
                raise CustomException(msg=f"任务 {task.task_no} 的混型织轴缺少有效米数", status_code=400)
            if sum((Decimal(str(beam.capacity)) for beam in ordered), Decimal(0)) >= Decimal(str(row["batch_quantity"] or 0)):
                break
            blocked = blocked | {code for _, code in beam_picks}
            more = await choose_resources("BEAM", row["preferred_beam_code"], 1)
            if not more:
                if allow_shortage:
                    beam_picks = []
                    break
                raise CustomException(msg=f"任务 {task.task_no} 的可用织轴米数不足", status_code=400)
            new_beam_picks.extend(more)
            beam_picks.extend(more)
        # 钢筘同理：本任务已持有的筘不在空闲池里，确认/重复调整必须原号复用，
        # 否则会在不解锁的情况下把筘换成别的编号。
        specification = cls._normalize_spec(row["reed_specification"])
        timing_rules = schedule_timing_rules(
            await get_json_param("xinlan_operational_rules", session, tenant_id=tenant_id)
        )
        reed_reserved_from = task.start_at - timedelta(
            hours=timing_rules["reed_threading_lead_hours"]
        )
        reed_reserved_to = task.end_at + timedelta(
            hours=timing_rules["reed_turnaround_hours"]
        )
        task._reed_reserved_from = reed_reserved_from
        task._reed_reserved_to = reed_reserved_to
        try:
            required_reed_qty = Decimal(str(row["required_reed_qty"] or 1))
        except (TypeError, ValueError):
            required_reed_qty = Decimal("1")
        required_reed_qty = max(Decimal("1"), required_reed_qty)
        task.reed_specification = specification or None
        task.reed_required_qty = required_reed_qty
        comb_capacity = (
            await cls._comb_spec_capacity(
                session,
                tenant_id,
                specification,
                reed_reserved_from,
                reed_reserved_to,
                exclude_task_id=task.id,
                extra_reservations=extra_reservations,
            )
            if specification
            else {"available_qty": Decimal("0")}
        )
        # resource_code 保留规范化规格供旧接口显示；数量互斥使用规格与 reserved_qty。
        comb_code: str | None = specification if specification and (
            (soft and not allow_shortage) or comb_capacity["available_qty"] >= required_reed_qty
        ) else None
        if not soft and not allow_shortage:
            if not beam_picks:
                raise CustomException(msg=f"任务 {task.task_no} 的织轴在当前时窗无可用编号", status_code=400)
            if len(beam_picks) < beam_need:
                owned_note = f"，其中复用本任务已持有 {len(own_beam_picks)} 根" if own_beam_picks else ""
                raise CustomException(
                    msg=(
                        f"任务 {task.task_no} 的织轴在当前时窗不足：按台账口径需要 {beam_need} 根"
                        f"（本次 {row['batch_quantity']} 米 ÷ 单轴米数 {demand['meters_per_beam']} 米"
                        f"），时窗内只剩 {len(new_beam_picks)} 根可用{owned_note}"
                    ),
                    status_code=400,
                )
            if not comb_code:
                raise CustomException(
                    msg=(
                        f"任务 {task.task_no} 的钢筘规格 {specification or '未配置'} "
                        f"在当前时窗不足：需求 {required_reed_qty} 把，"
                        f"可用 {comb_capacity.get('available_qty', 0)} 把"
                    ),
                    status_code=400,
                )
        task.beam_id = beam_picks[0][0] if beam_picks else None
        task.beam_ids = [picked_id for picked_id, _ in beam_picks]
        task.beam_demand_qty = beam_need
        task._beam_demand_basis = demand
        resources = [("BEAM", code) for _, code in beam_picks]
        if comb_code:
            resources.append(("COMB", comb_code))
        if soft:
            # 试排预占只到设备/织轴/钢筘；纱线按数量供给，MATERIAL 预占留到确认阶段。
            return resources
        # Weaving must validate the same fixed batch yarn selection as dyeing,
        # not unrelated legacy product-level parameter material IDs.
        from .yarn_contract import assess_yarn_supply
        if allow_shortage:
            contexts, _ = await cls.get_dye_resources_batch(session, tenant_id, [task.id])
            yarn_context = contexts.get(task.id, {"yarns": []})
        else:
            yarn_context = await cls.get_dye_resources(session, tenant_id, task.id)
        verdict = assess_yarn_supply(yarn_context.get("yarns") or [])
        if verdict["state"] == "bad" and not allow_shortage:
            raise CustomException(msg=f"任务 {task.task_no}：{verdict['detail']}", status_code=400)
        resources.extend(("MATERIAL", y["material_code"]) for y in yarn_context["yarns"]
                         if not allow_shortage or (
                             y.get("material_code") and y.get("requirement_known")
                             and y.get("inventory_data_synced")
                         ))
        return resources

    @staticmethod
    def _dependency_earliest(
        operation: ProcessOperationModel,
        operation_tasks: dict[int, ScheduleTaskModel],
        precedences: list[ProcessOperationPrecedenceModel],
        fallback: datetime,
        duration_minutes: int,
        handover_minutes: int | None = None,
    ) -> datetime:
        """把工序前后置关系转换为当前工序的最早开始时间。

        目前排产按工序依次生成，因此 FS 是主路径；同时支持数据库中定义的
        SS、FF、SF 最小滞后，避免只按 seq_no 排序而忽略显式约束。
        交接缓冲（``min_transfer_minutes``）与 CP-SAT 同口径挂在**后继工序**那一行上
        （求解器用的是 ``start >= previous_end + 后继.min_transfer_minutes``，service.py:1718），
        所以这里加的是当前工序自己的值；此前由调用方加「前道工序」的值，
        织造的 120 分钟在顺序回退路径上会整条丢失。

        ``handover_minutes`` 由调用方按织造口径预计算（回轴质检 + 交接缓冲），
        非织造工序传 None 时沿用原来的 ``min_transfer_minutes``。
        """
        earliest = fallback
        for relation in precedences:
            if relation.successor_operation_id != operation.operation_id:
                continue
            predecessor = operation_tasks.get(relation.predecessor_operation_id)
            if predecessor is None:
                continue
            lag = timedelta(minutes=relation.min_lag_minutes or 0)
            if relation.precedence_type == "SS":
                candidate = predecessor.start_at + lag
            elif relation.precedence_type == "FF":
                candidate = predecessor.end_at + lag - timedelta(minutes=duration_minutes)
            elif relation.precedence_type == "SF":
                candidate = predecessor.start_at + lag - timedelta(minutes=duration_minutes)
            else:
                candidate = predecessor.end_at + lag
            earliest = max(earliest, candidate)
        if handover_minutes is None:
            handover_minutes = int(getattr(operation, "min_transfer_minutes", 0) or 0)
        return earliest + timedelta(minutes=handover_minutes)

    @classmethod
    async def _preparation_context(cls, session, tenant_id, batches, rules, now, *, due_anchored=False,
                                   production_anchored=False):
        """Candidate-only bounds. Never change production batches or locked tasks."""
        from .logical_operations import logical_leads
        routes = sorted({b["route_id"] for b in batches})
        if not routes:
            return
        operations = (await session.execute(text("""SELECT po.*,o.operation_code
            FROM public.xinlan_process_operation po JOIN public.xinlan_operation o
              ON o.tenant_id=po.tenant_id AND o.id=po.operation_id
            WHERE po.tenant_id=:tenant AND po.route_id=ANY(:routes) AND po.status='ACTIVE'
        """), {"tenant": tenant_id, "routes": routes})).mappings().all()
        lead = timedelta(days=rules["yarn_prep_lead_days"] + rules["warping_lead_days"])
        for index, batch in enumerate(batches):
            # generate_plan 传进来的是 SQLAlchemy RowMapping（只读），这里要回写
            # _logical_leads / earliest_by_*，必须先转成普通 dict 并替换回原列表，
            # 否则调用方拿到的批次行没有这些派生字段，赋值也会直接抛 TypeError。
            if not isinstance(batch, dict):
                batch = dict(batch)
                batches[index] = batch
            route = [r for r in operations if r["route_id"] == batch["route_id"]]
            gaps = logical_leads(route, batch["quantity"], cls._operation_minutes)
            batch["_logical_leads"] = gaps
            base = now if due_anchored else max(now, batch.get("material_ready_at") or now)
            dye_steps = [r for r in route if r["operation_code"] in {"OP-101", "OP-102"}]
            # Zero configured lead never removes the physical route prefix.
            # 指定生产起始日时，准备窗口由实际染色开工时间倒算，不能再把
            # 领纱/整经提前量加到生产起点上；后续工序的真实衔接仍由 gaps 校验。
            bounds = {r["id"]: base if production_anchored else
                      base + max(lead, timedelta(minutes=gaps.get(r["id"], 0)))
                      for r in dye_steps}
            batch["earliest_by_step"] = bounds
            batch["earliest_by_operation"] = {r["operation_id"]: bounds[r["id"]] for r in dye_steps}

    @classmethod
    async def _scheduled_resource_steps(cls, session, tenant_id, plan_id, batch_ids):
        return (await session.execute(text("""
            WITH members AS (
              SELECT id task_id,batch_id FROM public.xinlan_schedule_task
              WHERE tenant_id=:tenant AND plan_id=:plan
              UNION SELECT tb.task_id,tb.batch_id FROM public.xinlan_schedule_task_batch tb
              JOIN public.xinlan_schedule_task t ON t.tenant_id=tb.tenant_id AND t.id=tb.task_id
              WHERE t.tenant_id=:tenant AND t.plan_id=:plan
            )
            SELECT mb.batch_id,t.id task_id,t.start_at,t.end_at,o.operation_code,b.material_ready_at,
                   m.machine_code,m.machine_type,m.machine_name,m.status AS machine_status
            FROM members mb JOIN public.xinlan_schedule_task t ON t.id=mb.task_id AND t.tenant_id=:tenant
            JOIN public.xinlan_production_batch b ON b.id=mb.batch_id AND b.tenant_id=t.tenant_id
            JOIN public.xinlan_process_operation po ON po.id=t.process_operation_id AND po.tenant_id=t.tenant_id
            JOIN public.xinlan_operation o ON o.id=po.operation_id AND o.tenant_id=t.tenant_id
            LEFT JOIN public.xinlan_machine m ON m.id=t.machine_id AND m.tenant_id=t.tenant_id
            WHERE mb.batch_id=ANY(:bids) AND t.status NOT IN ('CANCELLED','CANCELED')
            ORDER BY mb.batch_id,t.start_at,t.id
        """), {"tenant": tenant_id, "plan": plan_id, "bids": sorted(batch_ids)})).mappings().all()

    @classmethod
    async def _preparation_snapshot(cls, session, tenant_id, plan_id, batch_ids, rules):
        steps = await cls._scheduled_resource_steps(session, tenant_id, plan_id, batch_ids)
        return preparation_windows(steps, rules)

    @classmethod
    def _resource_deadlines(cls, steps, prepared, timing_rules):
        windows = {}
        dye_starts = {}

        def add(batch_id, kind, at, code=None):
            key = (batch_id, kind, code)
            if key not in windows or at < windows[key]:
                windows[key] = at

        for item in prepared:
            batch_id = item["batch_id"]
            add(batch_id, "YARN", datetime.fromisoformat(item["yarn_latest_at"]))
            dye_start = datetime.fromisoformat(item["dye_start_at"])
            dye_starts[batch_id] = min(dye_starts.get(batch_id, dye_start), dye_start)
        for step in steps:
            batch_id, start = step["batch_id"], step["start_at"]
            if step["machine_code"]:
                add(batch_id, "MACHINE", start, step["machine_code"])
            machine = " ".join(str(step[field] or "") for field in (
                "machine_code", "machine_type", "machine_name",
            )).upper()
            if any(marker in machine for marker in ("WEAVE", "织", "LOOM")):
                add(batch_id, "BEAM", min(dye_starts.get(batch_id, start), start))
                add(batch_id, "COMB", start - timedelta(hours=timing_rules["reed_threading_lead_hours"]))
                if batch_id not in dye_starts:
                    add(batch_id, "YARN", start)
        return [
            {"batch_id": batch_id, "resource_type": kind, "latest_ready_at": at.isoformat(),
             **({"threading_lead_hours": timing_rules["reed_threading_lead_hours"]} if kind == "COMB" else {}),
             **({"resource_code": code} if code else {})}
            for (batch_id, kind, code), at in windows.items()
        ]

    @classmethod
    def _schedule_resource_risks(cls, steps, deadlines):
        forecasts = {step["batch_id"]: step["material_ready_at"] for step in steps}
        risks = []
        seen = set()
        for step in steps:
            key = (step["batch_id"], step["machine_code"])
            if not step["machine_code"] or step["machine_status"] == "AVAILABLE" or key in seen:
                continue
            seen.add(key)
            risks.append({"batch_id": step["batch_id"], "label": "设备恢复假设",
                          "detail": f"设备 {step['machine_code']} 当前为 {step['machine_status'] or '未知'}，需在计划开工前恢复。"})
        for deadline in deadlines:
            if deadline["resource_type"] != "YARN":
                continue
            ready_at = forecasts.get(deadline["batch_id"])
            latest = datetime.fromisoformat(deadline["latest_ready_at"])
            if ready_at and ready_at > latest:
                forecast = ready_at.astimezone(cls.CALENDAR_TIMEZONE)
                required = latest.astimezone(cls.CALENDAR_TIMEZONE)
                risks.append({
                    "batch_id": deadline["batch_id"],
                    "label": "物料预计晚到",
                    "detail": f"预计物料于 {forecast:%Y-%m-%d %H:%M} 就绪，晚于最晚到位时间 {required:%Y-%m-%d %H:%M}。",
                })
        return risks

    @classmethod
    def _record_preparation_risks(cls, plan, tasks, now):
        """生产起点之前的准备窗口只形成风险，不补造准备执行事实。"""
        summary = plan.summary or {}
        if summary.get("schedule_start_basis") != "PRODUCTION":
            return
        previous = {r["message"] for r in summary.get("preparation_risks", [])}
        risks = []
        for window in summary.get("preparation_windows", []):
            overdue = [label for field, label in (("preparation_start_at", "备纱"),
                                                  ("warping_start_at", "整经"))
                       if datetime.fromisoformat(window[field]) < now]
            if overdue:
                risks.append({"batch_id": window["batch_id"], "dye_task_id": window["dye_task_id"],
                              "message": f"批次 {window['batch_id']} 的{'、'.join(overdue)}倒算开始时间早于当前时间，请核实准备完成情况，未完成需调整生产日期"})
        warnings = list(dict.fromkeys(
            [w for w in summary.get("warnings", []) if w not in previous] +
            [r["message"] for r in risks]))
        plan.summary = {**summary, "preparation_risks": risks,
                        "warnings": warnings, "warning_count": len(warnings)}
        for task in tasks:
            own = [r["message"] for r in risks if r["dye_task_id"] == task.id]
            prior = [w for w in str(task.warning_text or "").split("；") if w and w not in previous]
            task.warning_text = "；".join(dict.fromkeys(prior + own)) or None

    @classmethod
    async def _refresh_preparation_after_adjustment(cls, session, tenant_id, tasks):
        for plan_id in sorted({t.plan_id for t in tasks}):
            plan = await cls._get_plan(session, tenant_id, plan_id)
            if plan.status != "CONFIRMED" and not (plan.summary or {}).get("resource_deadlines"):
                continue
            ids = [t.id for t in tasks if t.plan_id == plan_id]
            links = (await session.execute(text("""SELECT batch_id FROM public.xinlan_schedule_task_batch
                WHERE tenant_id=:tenant AND task_id=ANY(:ids)"""),
                {"tenant": tenant_id, "ids": ids})).scalars().all()
            bids = set(links) | {t.batch_id for t in tasks if t.plan_id == plan_id and t.batch_id}
            old = (plan.summary or {}).get("preparation_windows", [])
            # Adjustments preserve the confirmed rule version. Publishing new rules
            # must not silently rewrite an existing plan, including weave-only edits.
            # Historical plans without a snapshot remain pending until replanned.
            current = await cls._preparation_snapshot(session, tenant_id, plan_id, bids, preparation_rules({}))
            anchors = {(w["batch_id"], w["dye_task_id"]): w for w in current}
            windows = []
            for prior in old:
                if prior.get("batch_id") not in bids:
                    continue
                anchor = anchors.get((prior.get("batch_id"), prior.get("dye_task_id")))
                stored = prior.get("rules")
                if not anchor or not isinstance(stored, dict) or not all(
                    key in stored for key in ("yarn_prep_lead_days", "warping_lead_days")
                ):
                    continue
                rules = preparation_rules({"schedule": stored})
                windows.extend(preparation_windows([dict(
                    batch_id=anchor["batch_id"], task_id=anchor["dye_task_id"],
                    operation_code="OP-102", start_at=anchor["dye_start_at"], end_at=anchor["dye_end_at"],
                )], rules))
            plan.summary = {**(plan.summary or {}), "preparation_windows":
                [w for w in old if w.get("batch_id") not in bids] + windows}
            saved_deadlines = plan.summary.get("resource_deadlines") or []
            if saved_deadlines:
                steps = await cls._scheduled_resource_steps(session, tenant_id, plan_id, bids)
                threading = {d["batch_id"]: d["threading_lead_hours"] for d in saved_deadlines
                             if "threading_lead_hours" in d}
                deadlines = [d for d in saved_deadlines if d["batch_id"] not in bids]
                for bid in bids:
                    deadlines.extend(cls._resource_deadlines(
                        [step for step in steps if step["batch_id"] == bid],
                        [w for w in windows if w["batch_id"] == bid],
                        {"reed_threading_lead_hours": threading.get(bid, 0)},
                    ))
                risks = [r for r in plan.summary.get("resource_risks", [])
                         if r["batch_id"] not in bids or r["label"] not in {"物料预计晚到", "设备恢复假设"}]
                plan.summary = {**plan.summary, "resource_deadlines": deadlines,
                                "resource_risks": risks + cls._schedule_resource_risks(
                                    steps, [d for d in deadlines if d["batch_id"] in bids])}

    @classmethod
    def _weaving_handover_minutes(
        cls,
        batch: dict,
        operation: ProcessOperationModel,
        eligible_machines: list[MachineModel],
        preparation_by_product_route: dict[tuple[int, int], int] | None,
    ) -> int | None:
        """织造开工前的交接总缓冲；非织造工序返回 None。

        只有候选设备全部是织机时才按织造处理。回轴质检准备时间取
        产品排程参数的 preparation_minutes，未配置时用系统默认 8 小时；
        交接缓冲取织造工序自己的 min_transfer_minutes，未配置时用 4 小时。
        这与 readiness 倒算 beam_need_at 的口径一致，求解器不能再把
        「染色完工 → 织造开工」压到只要 120 分钟。
        """
        if not eligible_machines or not all(
            "WEAV" in str(getattr(machine, "machine_type", "") or "").upper()
            or "织造" in str(getattr(machine, "machine_type", "") or "")
            for machine in eligible_machines
        ):
            return (batch.get("_logical_leads") or {}).get(operation.id)
        raw_preparation = None
        if preparation_by_product_route:
            raw_preparation = preparation_by_product_route.get(
                (int(batch["product_id"]), int(batch["route_id"]))
            )
        from .fallback_rules import configured_minutes
        preparation, _ = configured_minutes(raw_preparation, cls.DEFAULT_BEAM_PREPARATION_MINUTES, "备纱准备时间")
        transfer, _ = configured_minutes(getattr(operation, "min_transfer_minutes", None), cls.DEFAULT_WEAVING_TRANSFER_MINUTES, "工序交接缓冲")
        return max(preparation + transfer, (batch.get("_logical_leads") or {}).get(operation.id, 0))

    @staticmethod
    async def _load_preparation_minutes(
        session: AsyncSession,
        tenant_id: str,
        batch_rows: list,
    ) -> dict[tuple[int, int], int]:
        """读取批次对应的产品排程参数 preparation_minutes（按 product + route）。"""
        product_ids = sorted(
            {int(row["product_id"]) for row in batch_rows if row["product_id"] is not None}
        )
        route_ids = sorted(
            {int(row["route_id"]) for row in batch_rows if row["route_id"] is not None}
        )
        if not product_ids or not route_ids:
            return {}
        rows = (
            await session.execute(
                text(
                    """
                    SELECT DISTINCT ON (param.product_id, param.route_id)
                           param.product_id, param.route_id, param.preparation_minutes
                    FROM public.xinlan_product_scheduling_parameter AS param
                    WHERE param.tenant_id = :tenant_id
                      AND param.status = 'ACTIVE'
                      AND param.product_id = ANY(:product_ids)
                      AND param.route_id = ANY(:route_ids)
                    ORDER BY param.product_id, param.route_id,
                             param.effective_from DESC NULLS LAST, param.id DESC
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "product_ids": product_ids,
                    "route_ids": route_ids,
                },
            )
        ).mappings().all()
        return {
            (int(row["product_id"]), int(row["route_id"])): row["preparation_minutes"]
            for row in rows
        }

    @classmethod
    def _has_resource_conflict(
        cls,
        machine: MachineModel,
        start_at: datetime,
        end_at: datetime,
        task_windows: list[ScheduleTaskModel],
        reservations: list[ScheduleResourceReservationModel],
        calendars: list[ResourceCalendarModel],
        exclude_task_id: int | None = None,
    ) -> bool:
        """统一检查设备时间窗和设备停机日历。"""
        for task in task_windows:
            # 试排过程中，新任务尚未 flush 到数据库，id 为 None。只有调用方
            # 明确传入真实任务 id 时，才可以跳过该任务本身的占用窗口。
            is_current_task = exclude_task_id is not None and task.id == exclude_task_id
            task_segments = getattr(task, "_calendar_segments", None) or [(task.start_at, task.end_at)]
            if not is_current_task and task.machine_id == machine.id and any(
                cls._overlaps(start_at, end_at, segment_start, segment_end)
                for segment_start, segment_end in task_segments
            ):
                return True
        for reservation in reservations:
            if (
                reservation.task_id != exclude_task_id
                and reservation.resource_code == machine.machine_code
                and cls._overlaps(start_at, end_at, reservation.reserved_from, reservation.reserved_to)
            ):
                return True
        for calendar in calendars:
            if calendar.resource_code == machine.machine_code and cls._overlaps(start_at, end_at, calendar.start_at, calendar.end_at or datetime.max.replace(tzinfo=timezone.utc)):
                return True
        return False

    @classmethod
    def _find_available_window(
        cls,
        machine: MachineModel,
        earliest: datetime,
        minutes: int,
        task_windows: list[ScheduleTaskModel],
        reservations: list[ScheduleResourceReservationModel],
        calendars: list[ResourceCalendarModel],
        availability: list[tuple[datetime, datetime]] | None = None,
    ) -> tuple[datetime, datetime] | None:
        """从最早允许时间开始向后找一个没有冲突的连续时间窗。

        availability 是该设备由班次日历展开出的可生产区间（None 表示未维护
        日历、全天可用）。传入后窗口起点会被吸附进可生产区间，否则任务会落在
        班次间隙里，落库时无法展开出任何生产片段。
        """

        def _snap_to_producible(moment: datetime) -> datetime | None:
            for segment_start, segment_end in availability or []:
                if segment_start <= moment < segment_end:
                    return moment
                if moment < segment_start:
                    return segment_start
            return None

        start_at = earliest
        for _ in range(365):
            if availability is not None:
                snapped = _snap_to_producible(start_at)
                if snapped is None:
                    return None
                start_at = snapped
            end_at = start_at + timedelta(minutes=minutes)
            if not cls._has_resource_conflict(machine, start_at, end_at, task_windows, reservations, calendars):
                return start_at, end_at
            blockers = [
                task.end_at for task in task_windows if task.machine_id == machine.id and cls._overlaps(start_at, end_at, task.start_at, task.end_at)
            ] + [
                reservation.reserved_to for reservation in reservations if reservation.resource_code == machine.machine_code and cls._overlaps(start_at, end_at, reservation.reserved_from, reservation.reserved_to)
            ] + [
                calendar.end_at for calendar in calendars if calendar.resource_code == machine.machine_code and calendar.end_at and cls._overlaps(start_at, end_at, calendar.start_at, calendar.end_at)
            ]
            start_at = max(blockers) if blockers else start_at + timedelta(days=1)
        return None

    @classmethod
    def _resource_blockers(
        cls,
        machine: MachineModel,
        task_windows: list[ScheduleTaskModel],
        reservations: list[ScheduleResourceReservationModel],
        calendars: list[ResourceCalendarModel],
        exclude_task_id: int | None = None,
    ) -> list[tuple[datetime, datetime]]:
        """设备上不可用的时间区间：任务片段、资源预占与停机例外。"""
        spans: list[tuple[datetime, datetime]] = []
        for task in task_windows:
            if exclude_task_id is not None and task.id == exclude_task_id:
                continue
            if task.machine_id != machine.id:
                continue
            spans.extend(
                getattr(task, "_calendar_segments", None) or [(task.start_at, task.end_at)]
            )
        for reservation in reservations:
            if reservation.task_id != exclude_task_id and reservation.resource_code == machine.machine_code:
                spans.append((reservation.reserved_from, reservation.reserved_to))
        for calendar in calendars:
            if calendar.resource_code == machine.machine_code:
                spans.append((
                    calendar.start_at,
                    calendar.end_at or datetime.max.replace(tzinfo=timezone.utc),
                ))
        return spans

    @staticmethod
    def _subtract_spans(
        free: list[tuple[datetime, datetime]],
        blockers: list[tuple[datetime, datetime]],
    ) -> list[tuple[datetime, datetime]]:
        """从可用区间中扣除阻断区间，返回剩余的空闲子区间。"""
        result: list[tuple[datetime, datetime]] = []
        for free_start, free_end in free:
            current = [(free_start, free_end)]
            for block_start, block_end in blockers:
                next_spans: list[tuple[datetime, datetime]] = []
                for start_at, end_at in current:
                    if end_at <= block_start or start_at >= block_end:
                        next_spans.append((start_at, end_at))
                        continue
                    if start_at < block_start:
                        next_spans.append((start_at, block_start))
                    if block_end < end_at:
                        next_spans.append((block_end, end_at))
                current = next_spans
                if not current:
                    break
            result.extend(current)
        return result

    @classmethod
    def _calendar_coverage(
        cls,
        machine: MachineModel,
        calendars: list[ResourceCalendarModel],
        window_end: datetime,
    ) -> datetime | None:
        """设备工作日历已被维护到的最晚时刻；None 表示从未维护工作日历。"""
        work_rows = [
            row for row in calendars
            if row.resource_code == machine.machine_code
            and str(row.calendar_type or "").upper() == "WORK"
            and str(row.status or "ACTIVE").upper() == "ACTIVE"
        ]
        if not work_rows:
            return None
        if any(row.end_at is None for row in work_rows):
            return window_end
        return max(row.end_at for row in work_rows)

    @classmethod
    def _find_available_segments(
        cls,
        machine: MachineModel,
        earliest: datetime,
        minutes: int,
        task_windows: list[ScheduleTaskModel],
        reservations: list[ScheduleResourceReservationModel],
        calendars: list[ResourceCalendarModel],
        availability: list[tuple[datetime, datetime]] | None = None,
        dye_colors: frozenset[str | None] | None = None,
        dye_gap_minutes: int = 0,
    ) -> tuple[datetime, datetime, list[tuple[datetime, datetime]]] | None:
        """在班次可用区间内按有效生产分钟找窗口，跨班次时返回多个片段。

        任务只消耗班次内的生产分钟，班次间隙不计入工时；视界内可用班次分钟
        不足时返回 None，由调用方阻断当前链路并提示计划员补维护日历。
        """
        gap_blockers = cls._dye_gap_blockers(machine, task_windows, dye_colors, dye_gap_minutes)
        task_windows = list(task_windows) + [
            SimpleNamespace(id=None, machine_id=machine.id, start_at=start, end_at=end)
            for start, end in gap_blockers
        ]
        if availability is None:
            window = cls._find_available_window(
                machine, earliest, minutes, task_windows, reservations, calendars,
            )
            if window is None:
                return None
            return window[0], window[1], [window]
        blockers = cls._resource_blockers(machine, task_windows, reservations, calendars)
        if gap_blockers:
            free = cls._subtract_spans(
                [(max(start, earliest), end) for start, end in availability if end > max(start, earliest)],
                blockers,
            )
            blocks = working_blocks(free, availability + gap_blockers)
            eligible = next((pieces for _, _, pieces in blocks
                             if sum((end - start).total_seconds() for start, end in pieces) >= minutes * 60), None)
            if not eligible:
                return None
            remaining = minutes * 60
            chunks = []
            for start, end in eligible:
                seconds = min(remaining, (end - start).total_seconds())
                chunks.append((start, start + timedelta(seconds=seconds)))
                remaining -= seconds
                if remaining <= 0:
                    return chunks[0][0], chunks[-1][1], chunks
            return None
        remaining = float(minutes)
        chunks: list[tuple[datetime, datetime]] = []
        for segment_start, segment_end in availability:
            if segment_end <= earliest:
                continue
            free = cls._subtract_spans(
                [(max(segment_start, earliest), segment_end)], blockers,
            )
            for free_start, free_end in free:
                if remaining <= 0:
                    break
                free_minutes = (free_end - free_start).total_seconds() / 60
                if free_minutes <= 0:
                    continue
                take = min(remaining, free_minutes)
                chunks.append((free_start, free_start + timedelta(minutes=take)))
                remaining -= take
            if remaining <= 0:
                return chunks[0][0], chunks[-1][1], chunks
        return None

    @staticmethod
    def _normalize_dye_color(color: str | None) -> str | None:
        return (color or "").strip().upper() or None

    @staticmethod
    def _same_dye_colors(first: frozenset[str | None] | None, second: frozenset[str | None] | None) -> bool:
        """两侧须各自确定为同一个 ERP 经色色号。"""
        return first is not None and len(first) == 1 and None not in first and first == second

    @classmethod
    def _dye_gap_blockers(cls, machine, tasks, colors, minutes):
        """按自然时间预留换色间隔，包括跨班次的时间。"""
        if not minutes or not cls._is_dye_machine(machine):
            return []
        delta = timedelta(minutes=minutes)
        return [(task.start_at - delta, task.end_at + delta) for task in tasks
                if task.machine_id == machine.id and task.start_at and task.end_at
                and not cls._same_dye_colors(colors, getattr(task, "_dye_colors", None))]

    @classmethod
    def _requested_start_floor(cls, selected_date: date | None, now: datetime) -> datetime:
        if selected_date is None:
            return now
        local_now = now.astimezone(cls.CALENDAR_TIMEZONE)
        if selected_date < local_now.date():
            raise CustomException(msg="排产起始日期不能早于今天，请重新选择", status_code=400)
        midnight = datetime.combine(selected_date, datetime.min.time(), tzinfo=cls.CALENDAR_TIMEZONE)
        return max(now, midnight.astimezone(timezone.utc))

    @classmethod
    def _schedule_calendar_start(cls, machines, availability, floor: datetime) -> datetime:
        # 从候选染色设备的首个工作时段起排；具体设备占用由放置任务时校验，
        # 不写死早班为 08:00。无染色设备的路线沿用实际候选设备日历。
        dye_machines = [m for m in machines if any(
            token in str(m.machine_type or "").upper() for token in ("DYE", "染")
        )]
        starts = [max(start, floor) for machine in (dye_machines or machines)
                  for start, end in (availability.get(machine.id) or []) if end > floor]
        if not starts:
            raise CustomException(msg="所选起始日期之后没有可用工作时段，请维护车间日历", status_code=400)
        return min(starts)

    @classmethod
    def _calendar_availability(
        cls,
        machines: list[MachineModel],
        calendars: list[ResourceCalendarModel],
        shift_templates: dict[int, dict],
        epoch: datetime,
        horizon_minutes: int,
    ) -> dict[int, list[tuple[datetime, datetime]] | None]:
        """把每日班次日历展开为 CP-SAT 可用的连续生产区间。

        从未维护过工作日历的设备返回覆盖整个视界的连续区间（等同全天可用）；
        只要维护过工作日历（无论是否已过期），就严格只按已维护日期和班次排产，
        空列表表示当前 horizon 内没有合法班次。例外日历从工作区间中扣除。
        """
        window_end = epoch + timedelta(minutes=horizon_minutes)
        result: dict[int, list[tuple[datetime, datetime]] | None] = {}
        for machine in machines:
            rows = [
                row for row in calendars
                if row.resource_code == machine.machine_code and str(row.status or "ACTIVE").upper() == "ACTIVE"
            ]
            work_rows = [row for row in rows if str(row.calendar_type or "").upper() == "WORK"]
            exception_rows = [
                row for row in rows
                if str(row.calendar_type or "").upper() in {"MAINTENANCE", "STOP", "HOLIDAY"}
            ]
            # 「维护过就严格」：只要设备有工作日历，就只排已维护日期 + 班次。
            # 视界内未维护的日期不自动按全天可用处理，由排产结果明确阻断并提示
            # 计划员补维护；从未维护过工作日历的设备（如织造车间）仍按全天兼容。
            if not work_rows:
                # 没有工作日历配置时保持兼容：设备默认全天可用，再扣除停机例外。
                segments = [(epoch, window_end)]
            else:
                segments: list[tuple[datetime, datetime]] = []
                # 班次模板里写的是北京时间墙钟（如 "08:00"），车间日历行也按北京
                # 当天 00:00 存储（如 2026-08-31 16:00+00）。日边界必须锚在本地
                # 零点，直接用 epoch 的 UTC 零点会把整段窗口偏移 8 小时。
                day = (
                    epoch.astimezone(cls.CALENDAR_TIMEZONE)
                    .replace(hour=0, minute=0, second=0, microsecond=0)
                    .astimezone(timezone.utc)
                )
                while day < window_end:
                    day_end = day + timedelta(days=1)
                    day_rows = [
                        row for row in work_rows
                        if row.start_at < day_end and (row.end_at is None or row.end_at >= day)
                    ]
                    for row in day_rows:
                        template = shift_templates.get(int(row.shift_template_id or 0))
                        shifts = (template or {}).get("shifts") or []
                        if not shifts:
                            start_at = max(day, row.start_at, epoch)
                            end_at = min(day_end, row.end_at or day_end, window_end)
                            if start_at < end_at:
                                segments.append((start_at, end_at))
                            continue
                        for shift in shifts:
                            start_text = str(shift.get("start") or "00:00")
                            end_text = str(shift.get("end") or "24:00")
                            start_hour, start_minute = (int(x) for x in start_text.split(":")[:2])
                            end_hour, end_minute = (int(x) for x in end_text.split(":")[:2])
                            start_at = day + timedelta(hours=start_hour, minutes=start_minute)
                            end_at = day + timedelta(hours=end_hour, minutes=end_minute)
                            crosses_midnight = end_at <= start_at
                            if crosses_midnight:
                                end_at += timedelta(days=1)
                            start_at = max(start_at, row.start_at, epoch)
                            # 跨零点夜班归属开始日：车间日历行按 T23:59:59 存储，
                            # 若用当日 23:59:59 截断会把 00:00–06:00 整段丢掉。
                            if crosses_midnight:
                                end_at = min(end_at, window_end)
                            else:
                                end_at = min(end_at, row.end_at or day_end, day_end, window_end)
                            if start_at < end_at:
                                segments.append((start_at, end_at))
                    day = day_end
            # 合并重叠工作班次后，扣除维修/停产/节假日例外区间。
            segments.sort(key=lambda item: item[0])
            merged: list[tuple[datetime, datetime]] = []
            for start_at, end_at in segments:
                if merged and start_at <= merged[-1][1]:
                    merged[-1] = (merged[-1][0], max(merged[-1][1], end_at))
                else:
                    merged.append((start_at, end_at))
            for blocker in exception_rows:
                block_start = max(blocker.start_at, epoch)
                block_end = min(blocker.end_at or window_end, window_end)
                if block_start >= block_end:
                    continue
                next_segments: list[tuple[datetime, datetime]] = []
                for start_at, end_at in merged:
                    if end_at <= block_start or start_at >= block_end:
                        next_segments.append((start_at, end_at))
                        continue
                    if start_at < block_start:
                        next_segments.append((start_at, block_start))
                    if block_end < end_at:
                        next_segments.append((block_end, end_at))
                merged = next_segments
            # 日历行按「当日 23:59:59」存储，连续可用日之间会留下 1 秒缝隙。
            # 这 1 秒放不下任何 ≥1 分钟的生产片段，却会把 24 小时连续可用的
            # 设备切成一天一个窗口：82 天视界 = 82 段/（任务×设备），实测 6 个
            # 普通任务就要 19,900 个变量、60 秒还拿不到可行解。小于 1 分钟的
            # 缝隙按连续处理，可行解集合不变。
            contiguous: list[tuple[datetime, datetime]] = []
            for start_at, end_at in merged:
                if contiguous and (start_at - contiguous[-1][1]).total_seconds() < 60:
                    contiguous[-1] = (contiguous[-1][0], max(contiguous[-1][1], end_at))
                else:
                    contiguous.append((start_at, end_at))
            result[machine.id] = contiguous
        return result

    # 车间作息时区。班次模板存的是北京时间墙钟，车间日历行按北京当天 00:00 落库，
    # 两边都以北京时间为准，展开可生产区间时按它锚定日边界。
    CALENDAR_TIMEZONE = timezone(timedelta(hours=8))

    # 页面「排产策略」两张权重卡的默认口径，与前端 aps-policy.js 的 defaults 对齐，
    # 数值取技术协议 §5.4（交期50/同色20/客户15/衔接15）与 §5.5（最早完成35/产能30/
    # 换型20/负荷10/能耗5）。机台预留比例和候选设备强制校验不属于正式排产目标。
    # 注意：一旦页面「发布规则」写过 policy，库里那份就覆盖这里的默认值。
    PLANNING_POLICY_DEFAULTS: dict = {
        "weights": {"due": 50, "color": 20, "customer": 15, "continuity": 15},
        "deviceWeights": {"completion": 35, "capacity": 30, "setup": 20, "load": 10, "energy": 5},
        "customerFactors": {"S": 1.5, "A": 1.25, "B": 1.1, "C": 1.0},
        "dueSegments": [
            {"maxDays": 10, "factor": 1.8},
            {"maxDays": 30, "factor": 1.35},
            {"maxDays": 60, "factor": 1.1},
            {"maxDays": 9999, "factor": 1.0},
        ],
    }
    # 换一次色/换一次型的当量加工分钟。工艺路线的 setup/changeover_minutes 当前全为 0，
    # 没有可读的真实值，这里用一个声明的当量常数，不做成假数据。
    CHANGEOVER_EQUIVALENT_MINUTES = 720
    # 偏离优先机台（产品-工序映射 mapping_type=PREFERRED）一次的当量代价：
    # 按「比备选机台晚 1 天开工」计入 CP-SAT 目标与顺序回退排序，两处同一口径。
    # 这不是硬约束——优先台排不下、或别的台能明显更早开工时仍会派到别的台，
    # 避免为了偏好把交期顶爆。
    PREFERRED_MACHINE_DEVIATION_MINUTES = 1440
    # 总工期在目标里的基础权重。没有它，交期宽松的订单会被一路推到交期前一天，
    # 排出来的计划不具可执行性。
    MAKESPAN_BASE_WEIGHT = 10
    # 贴交期锚点下「开工尽量靠后」的权重。它并进订单侧第一段，必须压过订单侧
    # 任意一分钟的加权（客户等级、跨工序等待等系数最大只有几十到几百），
    # 才等价于把倒排放在单独一段求最优——实测单独一段要多花 10 秒，经常把预算
    # 吃光、拿不到解。
    DUE_SLACK_WEIGHT = 10_000
    # 客户等级 → 允许延期天数，与页面「客户等级」面板的默认档一致。
    # 有效交期 = 订单承诺交期 + 该等级的延期天数，只用于排产目标（交期紧迫度分段
    # 与延误惩罚）；页面展示交期与交期基础预检仍用原始承诺交期。
    GRADE_DELAY_DEFAULTS: dict = {"S": 0, "A": 1, "B": 2, "C": 3}
    # 织造开工前必须留出的「回轴 + 质检」准备时间。必须与 readiness 倒算
    # beam_need_at 的默认值同源，否则求解器排出的计划在生成当刻就会被判成
    # 「预计交轴晚于最晚到位时间」。
    DEFAULT_BEAM_PREPARATION_MINUTES = 8 * 60
    # 织造工序未维护 min_transfer_minutes 时的兜底交接缓冲，与 readiness 同源。
    DEFAULT_WEAVING_TRANSFER_MINUTES = 4 * 60

    @classmethod
    def _customer_delay_days(cls, operational_rules: dict | None) -> dict[str, int]:
        """读取「等级 → 允许延期天数」映射；等级未维护/为空时不修正（0 天）。"""
        result = dict(cls.GRADE_DELAY_DEFAULTS)
        rules = operational_rules or {}
        rows = rules.get("customer_levels")
        if not isinstance(rows, list):
            # 没有独立等级键时使用页面默认档。
            return result
        for item in rows:
            if not isinstance(item, dict):
                continue
            grade = str(item.get("grade") or "").strip().upper()
            if grade not in cls.GRADE_DELAY_DEFAULTS:
                continue
            try:
                result[grade] = max(0, int(float(item.get("delay_days"))))
            except (TypeError, ValueError):
                continue
        return result

    @classmethod
    def _planning_objective_params(cls, policy: dict) -> dict:
        """把页面下发的权重翻译成目标函数系数（系数单位：每 1 分钟）。

        页面权重是百分比，直接乘不同量纲的项（分钟/次数）没有意义，因此先把每一项
        折算成分钟口径，再让百分比决定各项之间的相对轻重。
        """
        defaults = cls.PLANNING_POLICY_DEFAULTS
        weights = policy.get("weights") or {}
        device_weights = policy.get("deviceWeights") or {}
        general = policy.get("general") or {}

        def percent(source: dict, key: str, fallback: int) -> int:
            try:
                return max(0, int(round(float(source.get(key, fallback)))))
            except (TypeError, ValueError):
                return fallback

        segments: list[tuple[int, int]] = []
        raw_segments = policy.get("dueSegments") or defaults["dueSegments"]
        for index, row in enumerate(list(raw_segments)[:4]):
            if not isinstance(row, dict):
                continue
            fallback = defaults["dueSegments"][index] if index < len(defaults["dueSegments"]) else None
            if fallback is None:
                continue
            try:
                max_days = max(0, int(float(row.get("maxDays", fallback["maxDays"]))))
                factor_percent = max(0, int(round(float(row.get("factor", fallback["factor"])) * 100)))
            except (TypeError, ValueError):
                continue
            segments.append((max_days, factor_percent))
        if not segments:
            segments = [
                (row["maxDays"], int(round(row["factor"] * 100)))
                for row in defaults["dueSegments"]
            ]
        # 页面上的「同色连续生产」开关同时管同色连续与减少换色换型两项。
        same_color = general.get("sameColor", True) is not False
        # 「高产能设备优先」开关关掉后，产能这一项不再计入优化目标（与页面说明一致）。
        device_config = policy.get("device") or {}
        high_capacity = device_config.get("highCapacity", True) is not False
        raw_factors = policy.get("customerFactors") or defaults["customerFactors"]
        grade_factors: dict[str, int] = {}
        for grade, fallback in defaults["customerFactors"].items():
            try:
                value = float(raw_factors.get(grade, fallback))
            except (TypeError, ValueError):
                value = fallback
            grade_factors[grade] = max(0, int(round(value * 100)))
        default_weights = defaults["weights"]
        default_device_weights = defaults["deviceWeights"]
        try:
            early_days = max(0, min(60, int(round(float(general.get("earlyDays", 10))))))
        except (TypeError, ValueError):
            early_days = 10
        tie_break = str(device_config.get("tieBreak") or "五项目标综合评分")
        # 开工锚点：asap=齐套（且不早于当前时间）即尽早开工，交期只作上限并记交期风险；
        # due=贴着交期往回倒排。贴交期时 CP-SAT 直接按「完工 <= 交期 + 开工尽量靠后」
        # 建模定时，place_backward 只负责复核和兜底；尽早开工仍由 place_forward 定时。
        anchor = str(general.get("placementAnchor") or "asap").strip().lower()
        return {
            "placement_anchor": anchor if anchor in {"asap", "due"} else "asap",
            "due_weight": percent(weights, "due", default_weights["due"]),
            "completion_weight": percent(device_weights, "completion", default_device_weights["completion"]),
            "color_weight": percent(weights, "color", default_weights["color"]) if same_color else 0,
            "setup_weight": percent(device_weights, "setup", default_device_weights["setup"]) if same_color else 0,
            "continuity_weight": percent(weights, "continuity", default_weights["continuity"]) if general.get("continuity", True) is not False else 0,
            "load_weight": percent(device_weights, "load", default_device_weights["load"]),
            "customer_weight": percent(weights, "customer", default_weights["customer"]),
            "capacity_weight": percent(device_weights, "capacity", default_device_weights["capacity"]) if high_capacity else 0,
            "high_capacity": high_capacity,
            "capacity_basis": str(device_config.get("capacityBasis") or "产品 × 设备实际产能"),
            "early_days": early_days,
            "tie_break": tie_break,
            "grade_factors": grade_factors,
            "due_segments": segments,
        }

    @classmethod
    async def _machine_current_colors(cls, session: AsyncSession, tenant_id: str) -> dict[int, str]:
        """各设备当前在产颜色，取该设备最近一条排产任务所属订单行的颜色。

        换色代价需要一个“设备现在是什么颜色”的基准；没有历史任务的设备颜色未知，
        不参与换色代价计算。
        """
        rows = (
            await session.execute(
                text(
                    """
                    SELECT DISTINCT ON (t.machine_id) t.machine_id, sol.color_code
                    FROM public.xinlan_schedule_task AS t
                    JOIN public.xinlan_schedule_task_batch AS tb
                      ON tb.task_id = t.id AND tb.tenant_id = t.tenant_id
                    JOIN public.xinlan_production_batch AS pb
                      ON pb.id = tb.batch_id AND pb.tenant_id = t.tenant_id
                    JOIN public.xinlan_production_order AS po
                      ON po.id = pb.production_order_id AND po.tenant_id = t.tenant_id
                    JOIN public.xinlan_sales_order_line AS sol
                      ON sol.id = po.sales_order_line_id AND sol.tenant_id = t.tenant_id
                    WHERE t.tenant_id = :tenant_id
                      AND t.machine_id IS NOT NULL
                      AND sol.color_code IS NOT NULL
                    ORDER BY t.machine_id, t.end_at DESC NULLS LAST, t.id DESC
                    """
                ),
                {"tenant_id": tenant_id},
            )
        ).mappings().all()
        return {
            int(row["machine_id"]): str(row["color_code"]).strip().upper()
            for row in rows
            if row["color_code"]
        }

    @classmethod
    def _solve_cp_sat(
        cls,
        batch_rows: list,
        operations_by_route: dict[int, list[ProcessOperationModel]],
        machines: list[MachineModel],
        mappings: list[ProductResourceMappingModel],
        task_windows: list[ScheduleTaskModel],
        reservations: list[ScheduleResourceReservationModel],
        calendars: list[ResourceCalendarModel],
        now: datetime,
        precedence_rows: list[ProcessOperationPrecedenceModel] | None = None,
        shift_templates: dict[int, dict] | None = None,
        policy: dict | None = None,
        machine_colors: dict[int, str] | None = None,
        customer_delay_days: dict[str, int] | None = None,
        preparation_by_product_route: dict[tuple[int, int], int] | None = None,
        horizon_minutes: int | None = None,
        initial_solution: dict[tuple[int, int], tuple[MachineModel, datetime, datetime, list[tuple[datetime, datetime]] | None]] | None = None,
        mapping_scope: dict[int, set[int]] | None = None,
        start_floor: datetime | None = None,
        production_rates: ProductionRates | None = None,
        dye_operation_ids: set[int] | None = None,
        time_limit_seconds: float = 60,
    ) -> dict[tuple[int, int], tuple[MachineModel, datetime, datetime, list[tuple[datetime, datetime]] | None]] | None:
        """用 CP-SAT 做全局设备分配；返回 None 时由调用方使用顺序启发式。

        目标函数按页面「排产策略」下发的权重构造：交期紧迫度（含交期分段系数）、
        客户等级（等级越高越早完成）、最早可完成时间、同色连续与减少换色换型、
        跨工序等待、设备负荷均衡、候选设备产能高低、总工期。

        每个工序的赋值是 (设备, 开始, 结束, 实际加工片段)；片段为 None 表示该
        设备没有班次日历限制（或只有一个覆盖全周期的窗口），此时整段都是加工时间。
        """
        if cp_model is None or not batch_rows:
            print(f"[CP-SAT] 跳过: cp_model={'OK' if cp_model else 'None'}, batch_rows={len(batch_rows)}")
            return None
        epoch = now.replace(second=0, microsecond=0)
        print("[CP-SAT] === V3 policy-driven objective ===", flush=True)
        horizon = horizon_minutes or 365 * 24 * 60
        earliest_minute = max(0, ceil(((start_floor or now) - epoch).total_seconds() / 60))
        if earliest_minute >= horizon:
            return None
        model = cp_model.CpModel()
        machine_intervals: dict[int, list] = {machine.id: [] for machine in machines}
        machine_assignments: dict[int, list] = {machine.id: [] for machine in machines}
        variables: dict[tuple[int, int], dict] = {}
        operation_vars: dict[int, dict[int, dict]] = {}
        objective_terms = []
        order_terms = []
        capacity_terms = []
        tie_break_terms = []
        due_alap_terms = []
        params = cls._planning_objective_params(policy or {})
        due_weight = params["due_weight"]
        completion_weight = params["completion_weight"]
        continuity_weight = params["continuity_weight"]
        load_weight = params["load_weight"]
        customer_weight = params["customer_weight"]
        capacity_weight = params["capacity_weight"]
        high_capacity = params["high_capacity"]
        capacity_basis = params["capacity_basis"]
        early_days = params["early_days"]
        tie_break = params["tie_break"]
        placement_anchor = params["placement_anchor"]
        grade_factors = params["grade_factors"]
        changeover_weight = params["setup_weight"]
        changeover_cost = cls.CHANGEOVER_EQUIVALENT_MINUTES * changeover_weight // 100
        order_color_cost = cls.CHANGEOVER_EQUIVALENT_MINUTES * params["color_weight"] // 100
        due_segments: list[tuple[int, int]] = params["due_segments"]

        def due_factor_percent(days_to_due: float) -> int:
            for max_days, factor_percent in due_segments:
                if days_to_due <= max_days:
                    return factor_percent
            return due_segments[-1][1]

        def minute(value: datetime) -> int:
            return max(0, int((value - epoch).total_seconds() // 60))

        for task in task_windows:
            if task.machine_id not in machine_intervals or not task.start_at or not task.end_at:
                continue
            end_minute = minute(task.end_at)
            if end_minute <= 0:
                # 该锁定任务已在「现在」（epoch）之前结束，设备此刻是空的，不该再注入占用。
                # minute() 把过去时刻截到 0，照旧注入会把同一台设备上两条都已结束的锁定
                # 任务截成两个都从 0 起的固定区间 → NoOverlap 直接 INFEASIBLE
                # （实测 S2/3597 的 task 1112+1118、J2/3599、F7/3606 都命中，10 次重排
                # 全落在顺序启发式上，CP-SAT 形同死代码）。
                continue
            start = minute(task.start_at)
            duration = max(1, end_minute - start)
            fixed = model.NewIntervalVar(start, duration, start + duration, f"locked_{task.id}")
            machine_intervals[task.machine_id].append(fixed)
        # MACHINE 类型预占已通过 task_windows 注入（已锁定任务的固定区间），
        # 再注入一次会产生重叠固定区间 → NoOverlap INFEASIBLE。
        # 这里只注入 NON-MACHINE 类型（BEAM/COMB/MATERIAL）——但它们是离散资源，
        # 用 Cumulative 表达更合适，暂不在 CP-SAT 中处理，交给顺序启发式。
        print("[CP-SAT] >>> 预占不注入 CP-SAT（机器锁定已由 task_windows 表达）", flush=True)
        # 将班次/工作日历解析成每台设备的可生产区间。CP-SAT 只允许候选工序
        # 落在这些区间内；停机、节假日和维修区间会从可生产区间中扣除。
        due_dates = {
            batch["id"]: due_end(batch.get("schedule_due_at") or batch["due_at"]) + timedelta(
                days=(customer_delay_days or {}).get(str(batch.get("customer_level") or "").strip().upper(), 0)
            )
            for batch in batch_rows if batch.get("due_at")
        }
        # In due-date mode the final operation has a hard deadline. Every earlier
        # operation on a sequential route with nonnegative transfer must finish
        # by the same date, so later work shifts cannot contribute to a solution.
        batch_end_limits = {}
        if placement_anchor == "due":
            batch_end_limits = {
                batch["id"]: min(horizon, minute(due_dates[batch["id"]]))
                for batch in batch_rows if batch["id"] in due_dates and all(
                    int(operation.min_transfer_minutes or 0) >= 0
                    for operation in operations_by_route.get(batch["route_id"], [])
                )
            }
        calendar_horizon = max(
            (batch_end_limits.get(batch["id"], horizon) for batch in batch_rows), default=horizon,
        )
        if calendar_horizon <= earliest_minute:
            return None
        availability = cls._calendar_availability(
            machines, calendars, shift_templates or {}, epoch, calendar_horizon,
        )
        print(f"[CP-SAT] >>> 注入班次日历约束: machines={len(availability)}", flush=True)
        # 「最早可完成时间」和「设备负荷均衡」都要一个设备侧的基准量：已锁定任务到
        # 什么时候结束、已经占了多少分钟。班次日历把最早可开工时间再往后压。
        machine_free_minute: dict[int, int] = {machine.id: 0 for machine in machines}
        machine_locked_minutes: dict[int, int] = {machine.id: 0 for machine in machines}
        for task in task_windows:
            if task.machine_id not in machine_intervals or not task.start_at or not task.end_at:
                continue
            if minute(task.end_at) <= 0:
                # 与上面的固定区间注入同口径：已结束的任务不占设备，也不计负荷。
                continue
            machine_free_minute[task.machine_id] = max(
                machine_free_minute[task.machine_id], minute(task.end_at)
            )
            machine_locked_minutes[task.machine_id] += max(
                1, minute(task.end_at) - minute(task.start_at)
            )
        for machine in machines:
            segments = availability.get(machine.id)
            if segments:
                machine_free_minute[machine.id] = max(
                    machine_free_minute[machine.id], minute(segments[0][0])
                )

        for batch in batch_rows:
            operations = operations_by_route.get(batch["route_id"], [])
            batch_end_limit = batch_end_limits.get(batch["id"], horizon)
            previous_end = None
            operation_vars[batch["id"]] = {}
            for operation in operations:
                scope_product_ids = (mapping_scope or {}).get(batch["product_id"])
                operation_mappings = cls._scoped_mappings(
                    mappings, batch["product_id"], operation.operation_id, scope_product_ids,
                )
                eligible = [
                    machine for machine in machines
                    if cls._machine_matches_operation(
                        machine, operation, operation_mappings,
                        owner_product_id=batch["product_id"],
                    )
                    and (
                        operation.operation_id not in (dye_operation_ids or ())
                        or not batch.get("dye_workshop_id_for_schedule")
                        or machine.workshop_id == batch["dye_workshop_id_for_schedule"]
                    )
                    and (production_rates is None or production_rates.allows(
                        operation.operation_id, batch["product_id"], machine.machine_code,
                        batch_id=int(batch["id"]),
                        workshop_name=(production_rates.workshop_names.get(getattr(machine, "workshop_id", None))
                            if production_rates else None),
                    ))
                ]
                if not eligible:
                    if production_rates is not None and operation.operation_id in production_rates.operation_labels:
                        return None
                    if not cls._has_machine_capability(
                        operation, batch["product_id"], mappings, scope_product_ids,
                    ):
                        # 未维护设备能力的工序不占设备，CP-SAT 直接跳过该工序；
                        # 整条路线已有无设备工序时不应放弃建模退回顺序启发式。
                        print(f"[CP-SAT] 跳过无设备能力工序: 批次 {batch['batch_no']}({batch['id']}) "
                              f"route={batch['route_id']} 工序 op_id={operation.operation_id} "
                              f"seq={operation.seq_no} (product_id={batch['product_id']})", flush=True)
                        continue
                    print(f"[CP-SAT] 跳过: 批次 {batch['batch_no']}({batch['id']}) route={batch['route_id']} "
                          f"工序 op_id={operation.operation_id} seq={operation.seq_no} "
                          f"无可用设备 (product_id={batch['product_id']}, mappings={len(operation_mappings)})", flush=True)
                    return None
                # 优先机台偏好：本工序有 PREFERRED 映射时才罚分，一道工序都没标的
                # 产品不凭空造偏好。量纲与「设备最早可完成时间」一致，所以关掉该
                # 权重时退回 1，至少不让偏好凭空消失。
                preferred_ids = cls._preferred_machine_ids(
                    operation_mappings, eligible, owner_product_id=batch["product_id"],
                )
                preference_cost = (
                    cls.PREFERRED_MACHINE_DEVIATION_MINUTES * max(1, completion_weight)
                    if preferred_ids
                    else 0
                )
                # 每台候选设备按产品×设备有效产能各自折算时长，模型按实际
                # 分配到的设备计算工期与负荷。
                quantity = Decimal(str(batch["quantity"]))
                durations = {
                    machine.id: cls._machine_minutes(
                        operation, machine, quantity, operation_mappings, capacity_basis,
                        owner_product_id=batch["product_id"],
                        production_rates=production_rates,
                        owner_batch_id=batch.get("id"),
                    )
                    for machine in eligible
                }
                costs = device_cost_penalties(eligible, durations, policy)
                if batch_end_limit <= earliest_minute:
                    return None
                start = model.NewIntVar(earliest_minute, batch_end_limit, f"start_{batch['id']}_{operation.id}")
                end = model.NewIntVar(0, batch_end_limit, f"end_{batch['id']}_{operation.id}")
                choices = []
                segment_vars: dict[int, list] = {}
                for machine in eligible:
                    allowed_segments = availability.get(machine.id)
                    if allowed_segments == []:
                        continue
                    selected = model.NewBoolVar(f"machine_{batch['id']}_{operation.id}_{machine.id}")
                    # 无日历限制或只有一个完整连续窗口时使用普通区间；
                    # 分段片段模型只用于跨班次/停产窗口，避免多个批次在同一
                    # 全天窗口下引入不必要的可选片段约束。
                    full_window = bool(
                        allowed_segments
                        and len(allowed_segments) == 1
                        and allowed_segments[0][0] <= epoch
                        and allowed_segments[0][1] >= epoch + timedelta(minutes=batch_end_limit)
                    )
                    if allowed_segments is None or full_window:
                        interval = model.NewOptionalIntervalVar(
                            start, durations[machine.id], end, selected,
                            f"interval_{batch['id']}_{operation.id}_{machine.id}",
                        )
                        machine_intervals[machine.id].append(interval)
                    else:
                        # 可中断工序：每个班次窗口对应一个可选片段，片段加工分钟
                        # 总和等于工序需求；片段之间允许跨休息/停产时间继续。
                        segment_flags = []
                        local_starts, local_ends, sizes = [], [], []
                        for segment_index, (segment_start, segment_end) in enumerate(allowed_segments):
                            seg_start = max(earliest_minute, minute(segment_start))
                            seg_end = min(batch_end_limit, minute(segment_end))
                            if seg_end - seg_start <= 0:
                                continue
                            flag = model.NewBoolVar(
                                f"calendar_{batch['id']}_{operation.id}_{machine.id}_{segment_index}"
                            )
                            # 变量域按片段本身收缩：选中时片段必然落在 [seg_start, seg_end]
                            # 且不超过本工序的总需求；未选中时分别取 horizon / 0 占位。
                            # 只是把下面几条 OnlyEnforceIf 已经蕴含的范围写进定义域，
                            # 可行解集合不变，但能显著减少求解器在段内拆分上的搜索。
                            chunk_start = model.NewIntVar(
                                seg_start, horizon,
                                f"chunk_start_{batch['id']}_{operation.id}_{machine.id}_{segment_index}",
                            )
                            chunk_end = model.NewIntVar(
                                0, seg_end,
                                f"chunk_end_{batch['id']}_{operation.id}_{machine.id}_{segment_index}",
                            )
                            chunk_size = model.NewIntVar(
                                0, min(seg_end - seg_start, durations[machine.id]),
                                f"chunk_size_{batch['id']}_{operation.id}_{machine.id}_{segment_index}",
                            )
                            # 这条等式必须跟着 flag 走：若无条件成立，flag 为假时
                            # chunk_start=horizon、chunk_end=0、chunk_size=0 会直接矛盾，
                            # 从而把所有片段逼成"必选"，与"未选中设备的 total 必须为 0"冲突，
                            # 整模型恒 INFEASIBLE（多设备候选时必现）。
                            model.Add(chunk_end == chunk_start + chunk_size).OnlyEnforceIf(flag)
                            model.Add(chunk_size >= 1).OnlyEnforceIf(flag)
                            model.Add(chunk_start == horizon).OnlyEnforceIf(flag.Not())
                            model.Add(chunk_end == 0).OnlyEnforceIf(flag.Not())
                            model.Add(chunk_size == 0).OnlyEnforceIf(flag.Not())
                            interval = model.NewOptionalIntervalVar(
                                chunk_start, chunk_size, chunk_end, flag,
                                f"interval_{batch['id']}_{operation.id}_{machine.id}_{segment_index}",
                            )
                            machine_intervals[machine.id].append(interval)
                            segment_flags.append(flag)
                            local_starts.append(chunk_start)
                            local_ends.append(chunk_end)
                            sizes.append(chunk_size)
                        if not segment_flags:
                            continue
                        model.Add(sum(segment_flags) >= selected)
                        model.Add(sum(segment_flags) <= len(segment_flags) * selected)
                        # 片段不要求从最早窗口起连续启用：工序从真正排得下的那个
                        # 班次开始，中间被别的批次占用的窗口允许空着，start/end
                        # 取实际选中片段的下界/上界。加回"从头连续"的约束会让
                        # 开工时间虚钉在最早窗口，且实测求解更慢。
                        model.Add(sum(sizes) == durations[machine.id] * selected)
                        local_start = model.NewIntVar(0, horizon, f"local_start_{batch['id']}_{operation.id}_{machine.id}")
                        local_end = model.NewIntVar(0, horizon, f"local_end_{batch['id']}_{operation.id}_{machine.id}")
                        model.AddMinEquality(local_start, local_starts)
                        model.AddMaxEquality(local_end, local_ends)
                        model.Add(start == local_start).OnlyEnforceIf(selected)
                        model.Add(end == local_end).OnlyEnforceIf(selected)
                        segment_vars[machine.id] = list(zip(local_starts, local_ends, segment_flags, strict=True))
                    choices.append((selected, machine))
                    machine_assignments[machine.id].append((selected, durations[machine.id]))
                    # 设备侧「最早可完成时间」：设备越早空出来越优，这一项是静态量，
                    # 落在候选设备的选择变量上。
                    if completion_weight:
                        # 允许提前完成天数与设备侧最早完成时间统一：
                        # 在允许提前边界之前的完成时间不再继续获得“越早越好”的收益。
                        completion_reference = machine_free_minute.get(machine.id, 0) + durations[machine.id]
                        # 只有贴交期口径才把"提前太多完成"截平。尽早开工下完成越早越优，
                        # 截平会让每台空机同分，选择永远落到台账顺序号最小的那台，把织造
                        # 全压在单台设备上，其余织机空转。
                        if batch.get("due_at") and placement_anchor != "asap":
                            effective_due = due_end(batch.get("schedule_due_at") or batch["due_at"])
                            delay_days = (customer_delay_days or {}).get(
                                str(batch.get("customer_level") or "").strip().upper(), 0,
                            )
                            if delay_days:
                                effective_due += timedelta(days=delay_days)
                            earliest_allowed = minute(effective_due - timedelta(days=early_days))
                            completion_reference = max(completion_reference, earliest_allowed)
                        objective_terms.append(
                            selected * completion_reference * completion_weight
                        )
                        if tie_break == "最早可完成时间优先":
                            tie_break_terms.append(selected * completion_reference)
                    if tie_break == "当前负荷低的设备优先":
                        tie_break_terms.append(selected * machine_locked_minutes.get(machine.id, 0))
                    # 设备侧「高产能设备优先」：同一工序分配到的设备产能越高、折算时长越短，
                    # 单独作为一个决策阶段，先于其他设备目标求最小，不受权重稀释。
                    if high_capacity:
                        capacity_terms.append(selected * durations[machine.id])
                    # 设备侧「优先机台尽量先用」：本工序标了 PREFERRED 时，派到非优先台
                    # 按偏离当量罚分（相当于让它晚一天开工）。
                    if preference_cost and machine.id not in preferred_ids:
                        objective_terms.append(selected * preference_cost)
                    # 设备侧「减少换色、换型和改机」：设备当前颜色与批次颜色不一致时
                    # 计入一次换色当量。颜色未知（无历史任务）不计，不臆造损耗。
                    if costs.get(machine.id):
                        objective_terms.append(selected * costs[machine.id])
                    if changeover_cost or order_color_cost:
                        batch_color = str(batch.get("color_code") or "").strip().upper()
                        machine_color = str((machine_colors or {}).get(machine.id) or "").strip().upper()
                        if batch_color and machine_color and batch_color != machine_color:
                            if changeover_cost:
                                objective_terms.append(selected * changeover_cost)
                            if order_color_cost:
                                order_terms.append(selected * order_color_cost)
                if not choices:
                    return None
                model.AddExactlyOne(selected for selected, _ in choices)
                if previous_end is not None:
                    # 织造开工前要先回轴、质检再上轴，这段准备时间过去只写在
                    # readiness 的倒算里，求解器只约束 120 分钟交接，导致生成
                    # 出来的计划立刻被判成「风险齐套」。这里用与 readiness
                    # 完全同源的 preparation + transfer 作为最小间隔。
                    weaving_handover = cls._weaving_handover_minutes(
                        batch, operation, eligible, preparation_by_product_route,
                    )
                    transfer_minutes = (
                        weaving_handover
                        if weaving_handover is not None
                        else int(operation.min_transfer_minutes or 0)
                    )
                    model.Add(start >= previous_end + transfer_minutes)
                    # 订单侧「跨工序等待时间优化」：工序之间除必须的交接时间之外多等
                    # 出来的空档要罚分，减少染色与织造之间的断档。
                    if continuity_weight:
                        wait = model.NewIntVar(0, horizon, f"wait_{batch['id']}_{operation.id}")
                        model.Add(wait >= start - previous_end - transfer_minutes)
                        order_terms.append(wait * continuity_weight)
                ready_at = batch["material_ready_at"]
                step_ready = (batch.get("earliest_by_step") or {}).get(operation.id)
                if step_ready:
                    ready_at = max(ready_at, step_ready) if ready_at else step_ready
                if ready_at:
                    model.Add(start >= max(0, ceil((ready_at - epoch).total_seconds() / 60)))
                variables[(batch["id"], operation.id)] = {
                    "start": start, "end": end, "choices": choices, "segment_vars": segment_vars,
                }
                operation_vars[batch["id"]][operation.operation_id] = variables[(batch["id"], operation.id)]
                previous_end = end

            for relation in precedence_rows or []:
                if relation.route_id != batch["route_id"]:
                    continue
                predecessor = operation_vars[batch["id"]].get(relation.predecessor_operation_id)
                successor = operation_vars[batch["id"]].get(relation.successor_operation_id)
                if predecessor is None or successor is None:
                    continue
                lag = int(relation.min_lag_minutes or 0)
                if relation.precedence_type == "SS":
                    model.Add(successor["start"] >= predecessor["start"] + lag)
                elif relation.precedence_type == "FF":
                    model.Add(successor["end"] >= predecessor["end"] + lag)
                elif relation.precedence_type == "SF":
                    model.Add(successor["end"] >= predecessor["start"] + lag)
                else:
                    model.Add(successor["start"] >= predecessor["end"] + lag)

            if batch["id"] in due_dates:
                # 有效交期 = 承诺交期 + 该客户等级的允许延期天数（等级未维护则不修正）。
                # 只改目标函数里的交期口径，不动页面展示与预检用的原始交期。
                objective_due = due_dates[batch["id"]]
                objective_due_minute = minute(objective_due)
                batch_ends = [
                    operation_vars[batch["id"]][operation.operation_id]["end"]
                    for operation in operations
                    if operation.operation_id in operation_vars[batch["id"]]
                ]
                if batch_ends and placement_anchor == "due":
                    # 贴交期锚点：交期是硬约束，倒排时间直接由求解器给出。
                    # 「完工 <= 交期」保证不违约；「开工尽量靠后」是经典 ALAP 口径。
                    # 不能按「完工尽量靠后」写：那样慢机台反而更贴交期，求解器会
                    # 故意派最慢的设备（实测同一批货派到日产能 1/8 的织机）。
                    model.Add(batch_ends[-1] <= objective_due_minute)
                    due_alap_terms.extend(
                        -operation_vars[batch["id"]][operation.operation_id]["start"]
                        for operation in operations
                        if operation.operation_id in operation_vars[batch["id"]]
                    )
                elif batch_ends:
                    late = model.NewIntVar(0, horizon, f"late_{batch['id']}")
                    model.Add(late >= batch_ends[-1] - objective_due_minute)
                    # 「交期紧迫度」叠加「交期分段权重」：命中哪一段，就用哪一段的
                    # 系数放大交期权重，越接近交期每迟到一分钟罚得越重。
                    days_to_due = max(0.0, (objective_due - epoch).total_seconds() / 86400.0)
                    due_coefficient = max(0, due_weight * due_factor_percent(days_to_due) // 100)
                    if due_coefficient:
                        order_terms.append(late * due_coefficient)

            # 订单侧「客户等级」：等级越高的客户订单越早完成。以 C 级（系数 1.0）为基准，
            # B/A/S 按高出基准的幅度对末道工序完成时刻计罚；等级未维护与 C 级相同，
            # 不额外加权——与「未维护不做交期修正」保持同一口径。
            if customer_weight:
                factor_percent = grade_factors.get(
                    str(batch.get("customer_level") or "").strip().upper(), 100,
                )
                grade_coefficient = max(0, factor_percent - 100) * customer_weight // 100
                batch_end_vars = [
                    operation_vars[batch["id"]][operation.operation_id]["end"]
                    for operation in operations
                    if operation.operation_id in operation_vars[batch["id"]]
                ]
                if batch_end_vars and grade_coefficient:
                    order_terms.append(batch_end_vars[-1] * grade_coefficient)

        if due_alap_terms:
            # 贴交期锚点：交期已是硬约束，「开工尽量靠后」压在订单侧第一段里求最优。
            # 权重压过订单侧任何一分钟的加权，所以它等价于独立的第一段，但不额外
            # 占用一段求解预算（实测独立成段要多花 10 秒，常把预算吃光拿不到解）。
            order_terms.append(sum(due_alap_terms) * cls.DUE_SLACK_WEIGHT)

        # 「设备负荷均衡」：让最忙的那台设备尽量不忙。已锁定任务占用作为常量计入，
        # 否则刚排过活的设备会显得很空闲而被重复塞单。
        if load_weight:
            machine_load_vars = []
            for machine in machines:
                assignments = machine_assignments.get(machine.id) or []
                if not assignments:
                    continue
                load = model.NewIntVar(0, horizon, f"load_{machine.id}")
                model.Add(
                    load
                    == machine_locked_minutes.get(machine.id, 0)
                    + sum(selected * duration for selected, duration in assignments)
                )
                machine_load_vars.append(load)
            if machine_load_vars:
                peak_load = model.NewIntVar(0, horizon, "peak_load")
                model.AddMaxEquality(peak_load, machine_load_vars)
                objective_terms.append(peak_load * load_weight)

        for intervals in machine_intervals.values():
            if intervals:
                model.AddNoOverlap(intervals)
        ends = [item["end"] for item in variables.values()]
        if not ends:
            print("[CP-SAT] 跳过: 没有构建出任何变量")
            return None
        makespan = model.NewIntVar(0, horizon, "makespan")
        model.AddMaxEquality(makespan, ends)
        device_objective = makespan * cls.MAKESPAN_BASE_WEIGHT + sum(objective_terms)
        model.Minimize(device_objective)
        if initial_solution:
            for key, hint in initial_solution.items():
                item = variables.get(key)
                if not item or not hint:
                    continue
                hint_machine, hint_start, hint_end, _hint_chunks = hint
                for selected, machine in item["choices"]:
                    model.AddHint(selected, 1 if machine.id == hint_machine.id else 0)
                model.AddHint(item["start"], max(0, minute(hint_start)))
                model.AddHint(item["end"], max(0, minute(hint_end)))
        solver = cp_model.CpSolver()
        # CP-SAT 负责选机台、排序和（贴交期锚点）定时，预算必须够它把第一段
        # 目标解到最优：实测 12 秒连第一段都解不出、直接退回顺序启发式。
        # 可通过 xinlan_operational_rules.policy.cp_sat_time_limit_seconds 调整，
        # 默认 60 秒（solve_policy_stages 按占比切给各段：尽早开工第一段占一半，
        # 贴交期倒排第一段占 0.75，其余各段均分）；
        # 资源硬约束仍由 confirm_plan 复核，FEASIBLE 解可以安全确认。
        try:
            configured_limit = float((policy or {}).get("cp_sat_time_limit_seconds", 60))
        except (TypeError, ValueError):
            configured_limit = 60.0
        solver.parameters.max_time_in_seconds = min(time_limit_seconds, max(5.0, configured_limit))
        solver.parameters.num_search_workers = 8
        print(
            f"[CP-SAT] 目标系数: 交期={due_weight}(分段={due_segments}) 客户等级={customer_weight}(系数={grade_factors}) "
            f"最早完成={completion_weight} 产能={capacity_weight}(口径={capacity_basis}) "
            f"跨工序等待={continuity_weight} 换色换型={changeover_weight}(单次{changeover_cost}分钟) "
            f"负荷均衡={load_weight} 总工期={cls.MAKESPAN_BASE_WEIGHT} "
            f"定位={'贴交期倒排(交期硬约束+开工尽量靠后)' if due_alap_terms else '尽早开工'}",
            flush=True,
        )
        print(
            f"[CP-SAT] 开始求解: batches={len(batch_rows)}, variables={len(variables)}, "
            f"时间上限={solver.parameters.max_time_in_seconds:.0f}s"
        )
        t0 = datetime.now()
        solver, status = solve_policy_stages(
            model, order_terms, device_objective,
            solver.parameters.max_time_in_seconds,
            tie_break_objective=sum(tie_break_terms) if tie_break_terms else None,
            capacity_objective=sum(capacity_terms) if capacity_terms else None,
            # 贴交期倒排的第一段同时定时间，实测要 35~45 秒才出最优解；
            # 它定完以后设备侧各段总共只要 2 秒左右，所以把时间给它。
            first_share=0.75 if due_alap_terms else 0.5,
        )
        elapsed = (datetime.now() - t0).total_seconds()
        print(f"[CP-SAT] 求解完成: status={status} (OPTIMAL={cp_model.OPTIMAL}, FEASIBLE={cp_model.FEASIBLE}), 耗时={elapsed:.1f}s, objective={solver.ObjectiveValue() if status in (cp_model.OPTIMAL, cp_model.FEASIBLE) else 'N/A'}")
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            print("[CP-SAT] 放弃: 未找到可行解, 回退顺序启发式")
            return None
        result = {}
        for key, item in variables.items():
            machine = next(machine for selected, machine in item["choices"] if solver.BooleanValue(selected))
            start = epoch + timedelta(minutes=solver.Value(item["start"]))
            end = epoch + timedelta(minutes=solver.Value(item["end"]))
            chunk_vars = (item.get("segment_vars") or {}).get(machine.id)
            chunks = None
            if chunk_vars:
                chunks = sorted(
                    (
                        epoch + timedelta(minutes=solver.Value(chunk_start)),
                        epoch + timedelta(minutes=solver.Value(chunk_end)),
                    )
                    for chunk_start, chunk_end, flag in chunk_vars
                    if solver.BooleanValue(flag)
                )
            result[key] = (machine, start, end, chunks)
        return result

    @classmethod
    async def _plans_out(cls, session: AsyncSession, plans: list[SchedulePlanModel]) -> list[dict]:
        """批量组装方案输出。

        任务、设备编码、指标和任务-批次链接对整批方案各查一次，避免方案
        数量增长后逐方案查询数据库；每个方案的输出字段与原先逐个组装一致。
        """
        if not plans:
            return []
        tenant_id = plans[0].tenant_id
        plan_ids = [plan.id for plan in plans]
        tasks = (
            await session.scalars(
                select(ScheduleTaskModel)
                .where(
                    ScheduleTaskModel.tenant_id == tenant_id,
                    ScheduleTaskModel.plan_id.in_(plan_ids),
                    ScheduleTaskModel.status.not_in(("CANCELLED", "CANCELED")),
                )
                .order_by(ScheduleTaskModel.start_at, ScheduleTaskModel.sequence_no)
            )
        ).all()
        machine_ids = {task.machine_id for task in tasks if task.machine_id}
        machines = (
            await session.scalars(
                select(MachineModel).where(MachineModel.id.in_(machine_ids))
            )
        ).all() if machine_ids else []
        machine_code_by_id = {machine.id: machine.machine_code for machine in machines}
        metrics = (
            await session.scalars(
                select(SchedulePlanMetricModel)
                .where(
                    SchedulePlanMetricModel.tenant_id == tenant_id,
                    SchedulePlanMetricModel.plan_id.in_(plan_ids),
                )
                .order_by(SchedulePlanMetricModel.id)
            )
        ).all()
        tasks_by_plan: dict[int, list[ScheduleTaskModel]] = {}
        for task in tasks:
            tasks_by_plan.setdefault(task.plan_id, []).append(task)
        metrics_by_plan: dict[int, list[SchedulePlanMetricModel]] = {}
        for metric in metrics:
            metrics_by_plan.setdefault(metric.plan_id, []).append(metric)
        task_rows_by_plan: dict[int, list[dict]] = {}
        all_task_rows: list[dict] = []
        for plan in plans:
            rows = [
                cls._task_out(task, machine_code_by_id.get(task.machine_id), plan.status)
                for task in tasks_by_plan.get(plan.id, [])
            ]
            task_rows_by_plan[plan.id] = rows
            all_task_rows.extend(rows)
        await cls._attach_beam_details(session, all_task_rows, tenant_id)
        await cls._attach_task_links(session, all_task_rows, tenant_id)
        await cls._attach_task_segments(session, all_task_rows, tenant_id)
        return [
            {
                "id": plan.id,
                "plan_no": plan.plan_no,
                "plan_name": plan.plan_name,
                "snapshot_id": plan.snapshot_id,
                "status": plan.status,
                "version": plan.version,
                "objective_value": plan.objective_value,
                "solver_status": plan.solver_status,
                "generated_at": plan.generated_at,
                "confirmed_at": plan.confirmed_at,
                "summary": plan.summary or {},
                "metrics": [
                    {
                        "code": metric.metric_code,
                        "name": metric.metric_name,
                        "value": metric.metric_value,
                        "unit": metric.metric_unit,
                    }
                    for metric in metrics_by_plan.get(plan.id, [])
                ],
                "tasks": task_rows_by_plan[plan.id],
            }
            for plan in plans
        ]

    @classmethod
    async def list_plans(
        cls,
        session: AsyncSession,
        tenant_id: str,
        plan_id: int | None = None,
        status: str | None = None,
    ) -> list[dict]:
        statement = select(SchedulePlanModel).where(SchedulePlanModel.tenant_id == tenant_id)
        if plan_id is not None:
            statement = statement.where(SchedulePlanModel.id == plan_id)
        if status:
            statement = statement.where(SchedulePlanModel.status == status)
        else:
            statement = statement.where(SchedulePlanModel.status.not_in(("CANCELLED", "CANCELED")))
        plans = (
            await session.scalars(
                statement.order_by(SchedulePlanModel.generated_at.desc(), SchedulePlanModel.id.desc())
            )
        ).all()
        return await cls._plans_out(session, list(plans))

    @classmethod
    async def list_tasks(
        cls,
        session: AsyncSession,
        tenant_id: str,
        plan_id: int | None = None,
        status: str | None = None,
        workshop: str | None = None,
        include: str | None = None,
        plan_ids: list[int] | None = None,
    ) -> list[dict]:
        # plan_ids 供联动总览的"多方案汇总视图"使用；两者同时传入时以 plan_ids 为准。
        selected_plan_ids = [int(value) for value in (plan_ids or []) if int(value) > 0] or None
        workshop_kind = cls._workshop_kind(workshop)
        if workshop_kind is None:
            statement = select(ScheduleTaskModel).where(ScheduleTaskModel.tenant_id == tenant_id)
            if selected_plan_ids:
                statement = statement.where(ScheduleTaskModel.plan_id.in_(selected_plan_ids))
            elif plan_id is not None:
                statement = statement.where(ScheduleTaskModel.plan_id == plan_id)
            if status:
                statement = statement.where(ScheduleTaskModel.status == status)
            else:
                statement = statement.where(ScheduleTaskModel.status.not_in(("CANCELLED", "CANCELED")))
            tasks = (
                await session.scalars(
                    statement.order_by(ScheduleTaskModel.start_at, ScheduleTaskModel.sequence_no)
                )
            ).all()
            machine_ids = {task.machine_id for task in tasks if task.machine_id}
            machines = (
                await session.scalars(
                    select(MachineModel).where(MachineModel.id.in_(machine_ids))
                )
            ).all() if machine_ids else []
            machine_code_by_id = {machine.id: machine.machine_code for machine in machines}
            plan_ids = {task.plan_id for task in tasks if task.plan_id}
            plan_status_by_id = {
                plan_id: status
                for plan_id, status in (
                    await session.execute(
                        select(SchedulePlanModel.id, SchedulePlanModel.status).where(
                            SchedulePlanModel.id.in_(plan_ids)
                        )
                    )
                ).all()
            } if plan_ids else {}
            task_rows = [
                cls._task_out(
                    task,
                    machine_code_by_id.get(task.machine_id),
                    plan_status_by_id.get(task.plan_id),
                )
                for task in tasks
            ]
            await cls._attach_task_links(session, task_rows, tenant_id)
            await cls._attach_task_segments(session, task_rows, tenant_id)
            return task_rows

        # 车间执行页以任务实际分配的设备为准：machine_type 与 WS-WV/WS-DY 车间编码
        # 是权威口径；ERP 机台编码多为数字短码，不能只按 WEAVE/DYE 前缀匹配。
        # 设备信息缺失时再按工序名称兜底。
        # PostgreSQL cannot infer the type of a NULL bind parameter used only
        # in ``:param IS NULL``. Build optional filters only when requested.
        filters = ["st.tenant_id = :tenant_id"]
        params: dict[str, object] = {"tenant_id": tenant_id}
        if selected_plan_ids:
            placeholders = []
            for index, selected_plan_id in enumerate(selected_plan_ids):
                key = f"selected_plan_id_{index}"
                placeholders.append(f":{key}")
                params[key] = selected_plan_id
            filters.append(f"st.plan_id IN ({', '.join(placeholders)})")
        elif plan_id is not None:
            filters.append("st.plan_id = :plan_id")
            params["plan_id"] = plan_id
        if status:
            filters.append("st.status = :status")
            params["status"] = status
        else:
            filters.append("st.status NOT IN ('CANCELLED', 'CANCELED')")

        rows = (
            await session.execute(
                text(
                    f"""
                    SELECT
                        st.id, st.task_no, st.plan_id, st.batch_id,
                        sp.status AS plan_status,
                        sp.summary->'logical_operation_windows' AS logical_operation_windows,
                        sp.summary->'preparation_windows' AS preparation_windows,
                        (SELECT coalesce(json_agg(json_build_object(
                            'beam_code', rr.resource_code, 'reserved_from', rr.reserved_from,
                            'reserved_to', rr.reserved_to, 'status', rr.status)), '[]'::json)
                         FROM public.xinlan_resource_reservation rr
                         WHERE rr.tenant_id=st.tenant_id AND rr.task_id=st.id AND rr.resource_type='BEAM'
                           AND (rr.status='HELD' OR (st.status IN ('COMPLETED','DONE') AND rr.status='RELEASED'))
                        ) AS beam_reservation_windows,
                        st.process_operation_id, st.machine_id, st.beam_id,
                        st.beam_ids, st.beam_demand_qty,
                        st.start_at, st.end_at, st.status, st.lock_state,
                        st.sequence_no, st.warning_text, st.version,
                        pb.batch_no, pb.quantity AS batch_quantity,
                        pord.production_order_no, pord.quantity AS production_quantity,
                        so.sales_order_no, so.promised_date, so.promised_at,
                        pord.planning_due_date,
                        so.salesperson_name,
                        c.customer_name,
                        sol.line_no, sol.color_code,
                        p.default_color AS product_default_color,
                        p.product_code, p.product_name, p.specification,
                        route.route_code, route.route_version,
                        param.preparation_minutes AS beam_preparation_minutes,
                        process_operation.min_transfer_minutes AS operation_transfer_minutes,
                        param.beam_id AS parameter_beam_id,
                        beam.beam_code AS parameter_beam_code,
                        COALESCE(NULLIF(trim(tech_beam.beam_type), ''),
                                 NULLIF(trim(param.beam_type), '')) AS beam_type,
                        tech_beam.beam_type AS tech_card_beam_type,
                        param.comb_id AS parameter_comb_id,
                        comb.comb_code AS parameter_comb_code,
                        comb.specification AS parameter_comb_specification,
                        op.operation_code, op.operation_name, op.operation_category,
                        machine.machine_code, machine.machine_name,
                        machine.machine_type, machine.machine_model,
                        machine.status AS machine_status, machine.batch_capacity,
                        workshop.workshop_code, workshop.workshop_name,
                        -- 后端正式排产门槛要求订单存在 ACTIVE 工艺卡绑定，页面必须拿到同一口径，
                        -- 否则只能按批次路线判断，会出现"界面通过、后端拒绝"。
                        EXISTS (
                            SELECT 1
                            FROM public.xinlan_production_order_process_binding binding
                            WHERE binding.tenant_id = pord.tenant_id
                              AND binding.production_order_id = pord.id
                              AND binding.status = 'ACTIVE'
                        ) AS tech_card_bound,
                        CASE
                            WHEN upper(COALESCE(machine.machine_type, '')) LIKE '%%WEAV%%'
                              OR machine.machine_code ILIKE 'WEAVE%%'
                              OR workshop.workshop_code ILIKE 'WEAVE%%'
                              OR workshop.workshop_code ILIKE 'WS-WV%%'
                              OR workshop.workshop_name ILIKE '%%织%%'
                              OR machine.machine_name ILIKE '%%织%%'
                              OR op.operation_name ILIKE '%%织造%%'
                              OR op.operation_category ILIKE '%%织%%'
                              OR upper(COALESCE(op.operation_category, '')) LIKE '%%WEAV%%' THEN 'weaving'
                            WHEN upper(COALESCE(machine.machine_type, '')) LIKE '%%DYE%%'
                              OR machine.machine_code ILIKE 'DYE%%'
                              OR workshop.workshop_code ILIKE 'DYE%%'
                              OR workshop.workshop_code ILIKE 'WS-DY%%'
                              OR workshop.workshop_name ILIKE '%%染%%'
                              OR machine.machine_name ILIKE '%%染%%'
                              OR op.operation_name ILIKE '%%染色%%'
                              OR op.operation_name ILIKE '%%片染%%'
                              OR op.operation_name ILIKE '%%束染%%'
                              OR op.operation_category ILIKE '%%染%%'
                              OR upper(COALESCE(op.operation_category, '')) LIKE '%%DYE%%' THEN 'dye'
                            ELSE 'other'
                        END AS workshop_kind
                    FROM public.xinlan_schedule_task AS st
                    LEFT JOIN public.xinlan_schedule_plan AS sp
                      ON sp.id = st.plan_id
                    LEFT JOIN public.xinlan_process_operation AS process_operation
                      ON process_operation.id = st.process_operation_id
                    LEFT JOIN public.xinlan_operation AS op
                      ON op.id = process_operation.operation_id
                    LEFT JOIN public.xinlan_machine AS machine
                      ON machine.id = st.machine_id
                    LEFT JOIN public.xinlan_workshop AS workshop
                      ON workshop.id = machine.workshop_id
                    LEFT JOIN public.xinlan_production_batch AS pb
                      ON pb.id = st.batch_id
                    LEFT JOIN public.xinlan_production_order AS pord
                      ON pord.id = pb.production_order_id
                    LEFT JOIN public.xinlan_sales_order_line AS sol
                      ON sol.tenant_id = pord.tenant_id AND sol.id = pord.sales_order_line_id
                    LEFT JOIN public.xinlan_sales_order AS so
                      ON so.tenant_id = sol.tenant_id AND so.id = sol.sales_order_id
                    LEFT JOIN public.xinlan_customer AS c
                      ON c.tenant_id = so.tenant_id AND c.id = so.customer_id
                    LEFT JOIN public.xinlan_product AS p
                      ON p.tenant_id = sol.tenant_id AND p.id = sol.product_id
                    LEFT JOIN LATERAL (
                        SELECT NULLIF(trim(oo.product_spec), '') AS item_c_spec
                        FROM public.xinlan_original_order oo
                        WHERE oo.tenant_id = sol.tenant_id
                          AND oo.order_no = so.sales_order_no
                          AND (
                              (NULLIF(trim(sol.source_detail_key), '') IS NOT NULL
                               AND oo.source_detail_key = sol.source_detail_key)
                              OR
                              (NULLIF(trim(sol.source_detail_key), '') IS NULL
                               AND upper(trim(oo.order_product_no)) = upper(trim(p.product_code)))
                          )
                        ORDER BY oo.seq_no NULLS LAST, oo.id
                        LIMIT 1
                    ) order_card ON TRUE
                    LEFT JOIN LATERAL (
                        SELECT NULLIF(trim(k.zhizhoulei), '') AS beam_type
                        FROM stg.stg_raw_x_zhizaozhizhougongyika k
                        WHERE NULLIF(trim(order_card.item_c_spec), '') IS NOT NULL
                          AND NULLIF(trim(k.guige), '') IS NOT NULL
                          AND upper(trim(k.guige)) = upper(trim(order_card.item_c_spec))
                          AND NULLIF(trim(k.zhizhoulei), '') IS NOT NULL
                        ORDER BY
                            CASE WHEN upper(coalesce(k.status, '')) IN ('已上机', 'ACTIVE', '有效') THEN 0 ELSE 1 END,
                            k.etl_ts DESC NULLS LAST,
                            k.id DESC NULLS LAST
                        LIMIT 1
                    ) tech_beam ON TRUE
                    LEFT JOIN public.xinlan_process_route AS route
                      ON route.tenant_id = pb.tenant_id AND route.id = pb.route_id
                    LEFT JOIN public.xinlan_product_scheduling_parameter AS param
                      ON param.tenant_id = sol.tenant_id
                     AND param.product_id = sol.product_id
                     AND param.route_id = pb.route_id
                     AND param.status = 'ACTIVE'
                    LEFT JOIN public.xinlan_beam AS beam
                      ON beam.tenant_id = param.tenant_id AND beam.id = param.beam_id
                    LEFT JOIN public.xinlan_comb AS comb
                      ON comb.tenant_id = param.tenant_id AND comb.id = param.comb_id
                    WHERE {' AND '.join(filters)}
                    ORDER BY st.start_at, st.sequence_no, st.id
                    """
                ),
                params,
            )
        ).mappings().all()
        workshop_rows = [dict(row) for row in rows if row["workshop_kind"] == workshop_kind]
        # jsonb 列经驱动返回可能是字符串，统一成 id 数组，前端才能直接数根数/还原编号。
        for row in workshop_rows:
            beam_ids = row.get("beam_ids")
            if isinstance(beam_ids, str):
                try:
                    beam_ids = json.loads(beam_ids)
                except (TypeError, ValueError):
                    beam_ids = []
            row["beam_ids"] = (
                [int(value) for value in beam_ids] if isinstance(beam_ids, list) else []
            )
        await cls._attach_beam_details(session, workshop_rows, tenant_id)
        await cls._attach_task_links(session, workshop_rows, tenant_id)
        # Read all output operations in one query, including tasks omitted by
        # the selected workshop/status filter. Dye completion is not beam output.
        output_rows = (await session.execute(text("""
            WITH members AS (
              SELECT id task_id, plan_id, batch_id FROM public.xinlan_schedule_task
              WHERE tenant_id=:tenant AND plan_id=ANY(:plans)
              UNION
              SELECT t.id,t.plan_id,tb.batch_id FROM public.xinlan_schedule_task_batch tb
              JOIN public.xinlan_schedule_task t ON t.id=tb.task_id AND t.tenant_id=tb.tenant_id
              WHERE t.tenant_id=:tenant AND t.plan_id=ANY(:plans)
            )
            SELECT mb.plan_id,mb.batch_id,t.id task_id,o.operation_code,t.start_at,t.end_at
            FROM members mb JOIN public.xinlan_schedule_task t ON t.id=mb.task_id AND t.tenant_id=:tenant
            JOIN public.xinlan_process_operation po ON po.id=t.process_operation_id AND po.tenant_id=t.tenant_id
            JOIN public.xinlan_operation o ON o.id=po.operation_id AND o.tenant_id=t.tenant_id
            WHERE o.operation_code IN ('OP-107','OP-108')
              AND t.status NOT IN ('CANCELLED','CANCELED')
            ORDER BY mb.plan_id,mb.batch_id,t.end_at,t.id
        """), {"tenant": tenant_id, "plans": sorted({r["plan_id"] for r in workshop_rows})})).mappings().all() if workshop_rows else []
        output_by_member = {}
        for output in output_rows:
            output_by_member.setdefault((output["plan_id"], output["batch_id"]), []).append(dict(output))
        # Expose only this task's member batches; these windows are plans, not feedback.
        for row in workshop_rows:
            windows = row.get("logical_operation_windows") or []
            if isinstance(windows, str):
                windows = json.loads(windows)
            batch_ids = {int(value) for value in row.get("batch_ids", [])}
            row["logical_operation_windows"] = [
                window for window in windows
                if isinstance(window, dict) and window.get("batch_id") in batch_ids
            ] if row.get("plan_status") == "CONFIRMED" else []
        for row in workshop_rows:
            windows = row.get("preparation_windows") or []
            if isinstance(windows, str):
                windows = json.loads(windows)
            own = {int(value) for value in row.get("batch_ids", [])}
            if row.get("batch_id") is not None:
                own.add(int(row["batch_id"]))
            row["beam_production_windows"] = [
                output for bid in sorted(own)
                for output in output_by_member.get((row["plan_id"], bid), [])
            ]
            row["preparation_windows"] = [w for w in windows if isinstance(w, dict)
                and w.get("batch_id") in own] if row.get("plan_status") == "CONFIRMED" else []
        # 车间页的甘特图要按生产片段绘制才能看出跨假期的空档，这条查询路径同样要挂 segments。
        await cls._attach_task_segments(session, workshop_rows, tenant_id)
        if include in {"dye_resources", "dye_summary"} and workshop_rows:
            # 物料齐套率是批次级口径（批次 BOM × 合格库存），织造与染色的同一批次
            # 得到同一个值；完整 dye_resources 负载仍只挂在染色行，避免织造页因为
            # 多出的织轴/下游字段改变既有展示。
            resources, errors = await cls.get_dye_resources_batch(
                session, tenant_id, [int(row["id"]) for row in workshop_rows]
            )
            for row in workshop_rows:
                task_id = int(row["id"])
                if task_id in resources:
                    row["material_coverage_rate"] = (resources[task_id].get("totals") or {}).get(
                        "coverage_rate"
                    )
                    if workshop_kind == "dye":
                        resource = resources[task_id]
                        if include == "dye_summary":
                            # 总览保留纱线需求、齐套结论、织轴数量和交接时间，
                            # 不返回逐项下游任务和完整资源明细。
                            downstream = resource.get("downstream") or {}
                            row["dye_resources"] = {
                                "source": resource.get("source"),
                                "task_id": resource.get("task_id"),
                                "task_no": resource.get("task_no"),
                                "batch_no": resource.get("batch_no"),
                                "yarns": resource.get("yarns", []),
                                "totals": resource.get("totals", {}),
                                "beam_output": resource.get("beam_output", {}),
                                "downstream": {
                                    key: value
                                    for key, value in downstream.items()
                                    if key != "tasks"
                                },
                            }
                        else:
                            row["dye_resources"] = resource
                elif workshop_kind == "dye":
                    row["dye_resources_error"] = errors.get(task_id, "未找到染色排产任务")
        return workshop_rows

    @classmethod
    async def get_dye_resources(
        cls,
        session: AsyncSession,
        tenant_id: str,
        task_id: int,
    ) -> dict:
        """读取单个染色任务的真实资源上下文（内部复用批量实现）。"""
        resources, errors = await cls.get_dye_resources_batch(session, tenant_id, [task_id])
        if task_id in resources:
            return resources[task_id]
        if task_id in errors:
            raise CustomException(msg=errors[task_id], status_code=500)
        raise CustomException(msg="未找到染色排产任务", status_code=404)

    @staticmethod
    def _order_root_key(order_no: object) -> str:
        """拆单号（MW261994-01）归回 ERP 主单号（MW261994）；备纱预占登记在主单号上。"""
        value = str(order_no or "").strip().casefold()
        head, _, tail = value.rpartition("-")
        return head if head and tail.isdigit() else value

    @classmethod
    def _own_reservation_keys(cls, order_no: object) -> set[str]:
        value = str(order_no or "").strip().casefold()
        return {value, cls._order_root_key(value)}

    @classmethod
    def _pledge_purchase_inbound(
        cls,
        inbound_rows_by_material: dict[int, list[dict]],
        reserved_rows_by_material: dict[int, list[dict]],
        stock_by_material: dict[int, object],
        leftover_by_material: dict[int, object],
    ) -> dict[tuple[int, str], Decimal]:
        """协议 §7.2：对采购待到形成内部「提前预支」，防止同一批未来采购量被多个订单重复承诺。

        同一物料的采购待到按顺位分配：正式排产方案优先，其次计划用料时间早的订单；
        每个订单只能取「到货时间不晚于本订单计划用料时间」且前面订单未用完的量。
        预支只是计划占用，不代表已到货，也不回写 ERP/WMS。
        """
        pledges: dict[tuple[int, str], Decimal] = {}
        for material_id, transit_rows in inbound_rows_by_material.items():
            claims: dict[str, dict] = {}
            for row in reserved_rows_by_material.get(material_id, []):
                planned = row.get("planned_use_at")
                if planned is None:
                    continue
                root = cls._order_root_key(row.get("production_order_no"))
                claim = claims.setdefault(
                    root,
                    {"need": Decimal(0), "cutoff": planned, "formal": False},
                )
                claim["need"] += Decimal(
                    str(
                        row.get("open_reserved_qty", row.get("reserved_qty")) or 0
                    )
                )
                claim["cutoff"] = min(claim["cutoff"], planned)
                claim["formal"] = claim["formal"] or str(row.get("plan_status") or "") == "CONFIRMED"
            if not claims:
                continue
            pool = sorted(
                (
                    {
                        "eta": row["expected_arrival_at"],
                        "remaining": Decimal(str(row["pending_qty"] or 0)),
                        "orders": {cls._order_root_key(v) for v in str(row.get('order_no') or '').split('|') if v.strip()},
                    }
                    for row in transit_rows
                    if row["expected_arrival_at"] is not None
                    and Decimal(str(row["pending_qty"] or 0)) > 0
                ),
                key=lambda item: item["eta"],
            )
            remaining_spot = Decimal(str(stock_by_material.get(material_id, 0) or 0)) + Decimal(
                str(leftover_by_material.get(material_id, 0) or 0)
            )
            ordered = sorted(
                claims.items(),
                key=lambda entry: (not entry[1]["formal"], entry[1]["cutoff"], entry[0]),
            )
            # 依次分配：顺位靠前的链路先吃现货，不够再取采购待到，后面的链路只能用剩下的量，
            # 因此同一批未来采购量不会重复承诺给两个订单。
            for root, claim in ordered:
                from_spot = min(max(remaining_spot, Decimal(0)), claim["need"])
                remaining_spot -= from_spot
                shortage = claim["need"] - from_spot
                taken = Decimal(0)
                for item in pool:
                    if item['orders'] and root not in item['orders']:
                        continue
                    if shortage - taken <= 0 or item["eta"] > claim["cutoff"] or item["remaining"] <= 0:
                        continue
                    use = min(item["remaining"], shortage - taken)
                    item["remaining"] -= use
                    taken += use
                pledges[(material_id, root)] = taken
        return pledges

    @classmethod
    async def _material_ids_by_yarn_code(
        cls,
        session: AsyncSession,
        tenant_id: str,
        order_yarns: list[dict],
    ) -> dict[str, int]:
        """把订单工艺卡里的纱线编码解析成物料 ID（编码大小写与空格不敏感）。"""
        codes = sorted({code for row in order_yarns for code in (cls._yarn_material_code(row),) if code})
        if not codes:
            return {}
        return {
            str(row["material_code"]).strip().casefold(): int(row["id"])
            for row in (
                await session.execute(
                    text(
                        """
                        SELECT id, material_code
                        FROM public.xinlan_material
                        WHERE tenant_id = :tenant_id
                          AND lower(trim(material_code)) = ANY(CAST(:material_codes AS text[]))
                        """
                    ),
                    {"tenant_id": tenant_id, "material_codes": [code.casefold() for code in codes]},
                )
            ).mappings().all()
        }

    @classmethod
    async def _bom_items_by_product(
        cls,
        session: AsyncSession,
        tenant_id: str,
        product_ids: list[int],
    ) -> dict[int, list[dict]]:
        """取产品的纱线 BOM 定额行；订单工艺卡缺失用纱时的兼容回退。"""
        bom_items_by_product: dict[int, list[dict]] = {}
        if not product_ids:
            return bom_items_by_product
        for row in (
            await session.execute(
                text(
                    """
                    SELECT bom.product_id, bom.material_id, bom.base_quantity,
                           bom.quantity_per, bom.loss_rate
                    FROM public.xinlan_bom_item bom
                    JOIN public.xinlan_material material
                      ON material.tenant_id = bom.tenant_id AND material.id = bom.material_id
                    WHERE bom.tenant_id = :tenant_id
                      AND bom.product_id = ANY(:product_ids)
                      AND COALESCE(bom.status, 'ACTIVE') = 'ACTIVE'
                      AND (UPPER(COALESCE(material.material_type, '')) = 'YARN' OR material.material_type = '纱线')
                    ORDER BY bom.product_id, bom.material_id, bom.id
                    """
                ),
                {"tenant_id": tenant_id, "product_ids": sorted(set(product_ids))},
            )
        ).mappings().all():
            bom_items_by_product.setdefault(int(row["product_id"]), []).append(dict(row))
        return bom_items_by_product

    @classmethod
    async def _load_yarn_supply(
        cls,
        session: AsyncSession,
        tenant_id: str,
        material_ids: list[int],
        *,
        leftover_usable: bool,
        purchase_inbound_usable: bool,
    ) -> dict:
        """按物料一次性取回纱线供给口径的全部输入。

        染色资源批量接口与插单试算共用这一段实现，避免两处口径漂移：
        现货排除 WMS-PICKED，筒脚料与采购待到受系统设置开关控制，
        预占取「已拆合缸建链的批次（含试排/未排）」的毛需求折算量。
        """
        material_by_id: dict[int, dict] = {}
        stock_by_material: dict[int, Decimal] = {}
        inventory_rows_by_material: dict[int, int] = {}
        leftover_by_material: dict[int, Decimal] = {}
        inbound_rows_by_material: dict[int, list[dict]] = {}
        reserved_rows_by_material: dict[int, list[dict]] = {}
        if material_ids:
            material_params = {"tenant_id": tenant_id, "material_ids": sorted(set(material_ids))}
            material_by_id = {
                int(row["id"]): dict(row)
                for row in (
                    await session.execute(
                        text(
                            """
                            SELECT id, material_code, material_name, specification,
                                   quantity_unit, material_type, status
                            FROM public.xinlan_material
                            WHERE tenant_id = :tenant_id AND id = ANY(:material_ids)
                            """
                        ),
                        material_params,
                    )
                ).mappings().all()
            }
            stock_by_material = {
                int(row["material_id"]): row["quantity"]
                for row in (
                    await session.execute(
                        text(
                            """
                            SELECT material_id,
                                   COALESCE(SUM(
                                       CASE WHEN COALESCE(quality_status, 'QUALIFIED') NOT IN ('UNQUALIFIED', '不合格')
                                               AND COALESCE(status, 'AVAILABLE') IN ('AVAILABLE', 'ACTIVE', '可用', '在库')
                                               AND COALESCE(source_system, 'WMS') NOT IN ('WMS-PICKED', 'WMS-RETURN')
                                            THEN on_hand_qty ELSE 0 END
                                   ), 0) AS quantity
                            FROM public.xinlan_inventory_lot
                            WHERE tenant_id = :tenant_id AND material_id = ANY(:material_ids)
                            GROUP BY material_id
                            """
                        ),
                        material_params,
                    )
                ).mappings().all()
            }
            inventory_rows_by_material = {
                int(row["material_id"]): int(row["row_count"] or 0)
                for row in (
                    await session.execute(
                        text(
                            """
                            SELECT material_id, COUNT(*) AS row_count
                            FROM public.xinlan_inventory_lot
                            WHERE tenant_id = :tenant_id AND material_id = ANY(:material_ids)
                            GROUP BY material_id
                            """
                        ),
                        material_params,
                    )
                ).mappings().all()
            }
            leftover_by_material = {
                int(row["material_id"]): row["quantity"]
                for row in (
                    await session.execute(
                        text(
                            """
                            SELECT material_id, COALESCE(SUM(quantity), 0) AS quantity
                            FROM public.xinlan_leftover_yarn_lot
                            WHERE tenant_id = :tenant_id AND material_id = ANY(:material_ids)
                              AND quality_level IN ('QUALIFIED', '合格', 'A')
                              AND COALESCE(source_system, '') <> 'WMS_BALANCE'
                              AND COALESCE(status, 'AVAILABLE') IN ('AVAILABLE', 'ACTIVE', '可用', '在库')
                            GROUP BY material_id
                            """
                        ),
                        material_params,
                    )
                ).mappings().all()
            }
            if not leftover_usable:
                leftover_by_material = {}
            for row in (
                await session.execute(
                    text(
                        """
                        SELECT material_id, expected_arrival_at,pending_qty,order_no
                        FROM public.xinlan_purchase_supply
                        WHERE tenant_id = :tenant_id AND material_id = ANY(:material_ids)
                          AND COALESCE(status, 'IN_TRANSIT') NOT IN
                              ('CANCELLED', 'CANCELED', '已取消', 'COMPLETED', '已完成')
                        """
                    ),
                    material_params,
                )
            ).mappings().all():
                if purchase_inbound_usable:
                    inbound_rows_by_material.setdefault(int(row["material_id"]), []).append(dict(row))
            # 预占口径与总览链路一致：已拆合缸建链的批次（含试排/未排）都占住现货，
            # 历史演示台账和采购需求不属于预占。
            reserved_rows_by_material = await YarnCRUD.scheme_reservations_by_material(
                session, tenant_id
            )
        return {
            "material_by_id": material_by_id,
            "stock_by_material": stock_by_material,
            "inventory_rows_by_material": inventory_rows_by_material,
            "leftover_by_material": leftover_by_material,
            "inbound_rows_by_material": inbound_rows_by_material,
            "reserved_rows_by_material": reserved_rows_by_material,
        }

    @classmethod
    async def get_dye_resources_batch(
        cls,
        session: AsyncSession,
        tenant_id: str,
        task_ids: list[int],
    ) -> tuple[dict[int, dict], dict[int, str]]:
        """批量读取染色任务的真实资源上下文。

        染色详情页需要同时展示纱线、织轴和下游织造关系。纱线需求优先由
        订单号 + 订单明细序号 + 产品号对应的订单工艺卡和 JINGCHANGAMOUNT
        计算；产品级 BOM 仅作为历史订单缺少工艺卡时的回退。库存、在途和
        预占量均截止到本任务开工时间，避免前端自行计算而出现不同口径。

        共享数据按批一次取回，不再逐任务逐物料往返数据库；单个任务缺失
        上下文或组装失败只记录在该任务上，不影响同批其他任务。
        """
        unique_ids = sorted({int(task_id) for task_id in task_ids})
        if not unique_ids:
            return {}, {}

        # readiness 与正式确认在同一事务内会先后读取同一批染色资源。
        # 资源结果由当前事务的数据快照决定，期间不会被本流程修改，因此可以
        # 按租户和任务复用，保持原有业务口径并消除重复的多表查询。
        session_info = getattr(session, "info", None)
        resource_cache = (
            session_info.setdefault("xinlan_dye_resources", {})
            if isinstance(session_info, dict)
            else {}
        )
        cached_resources: dict[int, dict] = {}
        cached_errors: dict[int, str] = {}
        pending_ids: list[int] = []
        for task_id in unique_ids:
            cache_key = (str(tenant_id), task_id)
            cached = resource_cache.get(cache_key)
            if cached is None:
                pending_ids.append(task_id)
            elif cached[0] == "resource":
                cached_resources[task_id] = cached[1]
            else:
                cached_errors[task_id] = cached[1]
        if not pending_ids:
            return cached_resources, cached_errors
        unique_ids = pending_ids

        context_rows = (
            await session.execute(
                text(
                    """
                    SELECT DISTINCT ON (st.id, pb.id)
                           st.id AS task_id, st.task_no, pb.id AS batch_id, st.plan_id,
                           st.batch_id AS primary_batch_id,
                           st.start_at, st.end_at,
                           pb.batch_no, COALESCE(member.quantity, pb.quantity) AS batch_quantity,
                           pb.selected_yarns, pb.yarn_selection_fixed_at,
                           pb.production_order_id, pb.route_id,
                           po.production_order_no,
                           sol.product_id, sol.line_no,
                           sol.quantity AS sales_order_line_quantity,
                           so.sales_order_no,
                           card.production_quantity AS order_card_quantity,
                           card.warp_yarns, card.weft_yarns,
                           p.product_code, p.product_name, p.specification,
                           route.route_code, route.route_version,
                           op.operation_code, op.operation_name,
                           param.dye_mode,
                           param.warp_material_id, param.weft_material_id,
                           param.beam_id,
                           param.preparation_minutes,
                           param.quality_requirement
                    FROM public.xinlan_schedule_task st
                    LEFT JOIN public.xinlan_schedule_task_batch member
                      ON member.tenant_id = st.tenant_id AND member.task_id = st.id
                    JOIN public.xinlan_production_batch pb
                      ON pb.tenant_id = st.tenant_id AND pb.id = COALESCE(member.batch_id, st.batch_id)
                    JOIN public.xinlan_production_order po
                      ON po.tenant_id = pb.tenant_id AND po.id = pb.production_order_id
                    LEFT JOIN public.xinlan_sales_order_line sol
                      ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
                    LEFT JOIN public.xinlan_sales_order so
                      ON so.tenant_id = sol.tenant_id AND so.id = sol.sales_order_id
                    LEFT JOIN public.xinlan_product p
                      ON p.tenant_id = sol.tenant_id AND p.id = sol.product_id
                    LEFT JOIN LATERAL (
                        SELECT oo.production_quantity, oo.order_product_no,
                               oo.production_product_no, oo.warp_yarns, oo.weft_yarns
                        FROM public.xinlan_original_order oo
                        WHERE oo.tenant_id = po.tenant_id
                          AND oo.order_no = so.sales_order_no
                          AND oo.source_detail_key = sol.source_detail_key
                          AND (
                              upper(trim(COALESCE(oo.production_product_no,
                                                      oo.order_product_no)))
                                 = upper(trim(p.product_code))
                          )
                        ORDER BY (oo.seq_no = sol.line_no) DESC NULLS LAST,
                                 oo.seq_no NULLS LAST, oo.id
                        LIMIT 1
                    ) card ON TRUE
                    LEFT JOIN public.xinlan_process_route route
                      ON route.tenant_id = pb.tenant_id AND route.id = pb.route_id
                    LEFT JOIN public.xinlan_process_operation process_operation
                      ON process_operation.tenant_id = pb.tenant_id
                     AND process_operation.id = st.process_operation_id
                    LEFT JOIN public.xinlan_operation op
                      ON op.tenant_id = process_operation.tenant_id
                     AND op.id = process_operation.operation_id
                    LEFT JOIN public.xinlan_product_scheduling_parameter param
                      ON param.tenant_id = pb.tenant_id
                     AND param.product_id = sol.product_id
                     AND param.route_id = pb.route_id
                     AND param.status = 'ACTIVE'
                    WHERE st.tenant_id = :tenant_id AND st.id = ANY(:task_ids)
                    ORDER BY st.id, pb.id, param.effective_from DESC NULLS LAST, param.id DESC
                    """
                ),
                {"tenant_id": tenant_id, "task_ids": unique_ids},
            )
        ).mappings().all()
        context_by_member = {
            (int(row["task_id"]), int(row["batch_id"])): dict(row) for row in context_rows
        }
        context_by_task: dict[int, dict] = {}
        for (task_id, batch_id), context in context_by_member.items():
            if task_id not in context_by_task or batch_id == int(context["primary_batch_id"]):
                context_by_task[task_id] = dict(context)
        if not context_by_task:
            for task_id in unique_ids:
                resource_cache[(str(tenant_id), task_id)] = ("error", "未找到染色排产任务")
                cached_errors[task_id] = "未找到染色排产任务"
            return cached_resources, cached_errors

        product_ids = sorted(
            {
                int(context["product_id"])
                for context in context_by_member.values()
                if context["product_id"] is not None
            }
        )
        bom_items_by_product = await cls._bom_items_by_product(session, tenant_id, product_ids)

        # 订单工艺卡是原纱的业务来源。它已经由 Oracle 订单明细迁入
        # xinlan_original_order；产品 BOM 只作为历史订单没有工艺卡用纱时的兼容回退。
        order_yarns_by_member: dict[tuple[int, int], list[dict]] = {
            member_key: cls._order_yarn_rows(context)
            for member_key, context in context_by_member.items()
        }
        material_by_code = await cls._material_ids_by_yarn_code(
            session, tenant_id, [row for rows in order_yarns_by_member.values() for row in rows]
        )

        # 某些历史订单工艺卡曾被测试数据写入 MOCK 物料。它们不能覆盖
        # 当前产品已经同步的 ERP BOM，否则会把真实链路误判成“原纱未同步”。
        # 只剔除明确标记为 MOCK/DEMO/SIMULATION 的物料；真实订单工艺卡仍优先。
        resolved_material_ids = {
            int(row["material_id"])
            for rows in order_yarns_by_member.values()
            for row in rows
            if row.get("material_id") is not None
        }
        resolved_material_ids.update(
            int(material_id)
            for rows in order_yarns_by_member.values()
            for row in rows
            for material_id in [material_by_code.get(cls._yarn_material_code(row).casefold())]
            if material_id is not None
        )
        demo_material_ids: set[int] = set()
        if resolved_material_ids:
            material_sources = (
                await session.execute(
                    text(
                        """
                        SELECT id, source_system, material_name, remark
                        FROM public.xinlan_material
                        WHERE tenant_id = :tenant_id AND id = ANY(:material_ids)
                        """
                    ),
                    {"tenant_id": tenant_id, "material_ids": sorted(resolved_material_ids)},
                )
            ).mappings().all()
            for material in material_sources:
                marker = " ".join(
                    str(material.get(key) or "") for key in ("source_system", "material_name", "remark")
                ).upper()
                if any(token in marker for token in ("MOCK", "DEMO", "SIMULATION", "演示", "模拟")):
                    demo_material_ids.add(int(material["id"]))
        for member_key, rows in order_yarns_by_member.items():
            cleaned: list[dict] = []
            for row in rows:
                material_id = row.get("material_id")
                if material_id is None:
                    material_id = material_by_code.get(cls._yarn_material_code(row).casefold())
                    if material_id is not None:
                        row["material_id"] = material_id
                if material_id is not None and int(material_id) in demo_material_ids:
                    continue
                cleaned.append(row)
            order_yarns_by_member[member_key] = cleaned
            # 让后续角色展示与需求计算也使用清理后的订单工艺卡；为空时自然回退产品 BOM。
            context = context_by_member[member_key]
            context["selected_yarns"] = cleaned
            context["warp_yarns"] = [row for row in cleaned if str(row.get("role") or "").upper() == "WARP"]
            context["weft_yarns"] = [row for row in cleaned if str(row.get("role") or "").upper() == "WEFT"]

        # 没有有效纱线 BOM 时保留原有排产参数物料，以便页面明确提示缺少定额。
        required_by_task: dict[int, dict[int, Decimal]] = {}
        material_ids_by_task: dict[int, list[int]] = {}
        needed_material_ids: set[int] = set()
        for member_key, context in context_by_member.items():
            task_id = member_key[0]
            order_yarns = order_yarns_by_member[member_key]
            for yarn in order_yarns:
                if yarn.get("material_id") is None:
                    material_id = material_by_code.get(cls._yarn_material_code(yarn).casefold())
                    if material_id is not None:
                        yarn["material_id"] = material_id
            selected_ids = {
                int(row["material_id"])
                for row in order_yarns
                if row.get("material_id") is not None
            }
            required_by_material = cls._order_card_required_by_material(
                context, order_yarns, material_by_code
            )
            if not required_by_material:
                required_by_material = cls._yarn_required_by_material(
                    context,
                    bom_items_by_product.get(int(context["product_id"] or 0), []),
                    allowed_material_ids=selected_ids or None,
                )
            # 订单工艺卡中的编码即使暂时没有定额，也必须显示在方案原纱明细中，
            # 不能因为 BOM 没有该编码就被页面静默丢掉。
            material_ids = sorted(
                set(required_by_material)
                | selected_ids
                | (
                    {
                        int(material_id)
                        for material_id in (context["warp_material_id"], context["weft_material_id"])
                        if material_id is not None
                    }
                    if not order_yarns
                    else set()
                )
            )
            total_required = required_by_task.setdefault(task_id, {})
            for material_id, quantity in required_by_material.items():
                total_required[material_id] = total_required.get(material_id, Decimal(0)) + quantity
            material_ids_by_task[task_id] = sorted(set(material_ids_by_task.get(task_id, [])) | set(material_ids))
            needed_material_ids.update(material_ids)

        # 共享染色按成员各自的用纱快照/定额先核算，再按物料汇总；不能用主批次
        # 的 1244 米替代整缸 6756 米，也不能将不同订单的定额混成同一份。
        for task_id, context in context_by_task.items():
            members = [row for (tid, _), row in context_by_member.items() if tid == task_id]
            context["batch_quantity"] = sum((Decimal(str(row["batch_quantity"] or 0)) for row in members), Decimal(0))
            context["member_order_nos"] = sorted({row["production_order_no"] for row in members})
            context["selected_yarns"] = [
                yarn for key, rows in order_yarns_by_member.items() if key[0] == task_id for yarn in rows
            ]

        # 在途和预占保留明细行，按每个任务各自的开工时间截断后再求和；
        # 其余库存口径与单任务实现完全一致。
        resource_rules = (
            await get_json_param("xinlan_operational_rules", session, tenant_id=tenant_id)
        ).get("resource") or {}
        operational_rules = await get_json_param(
            "xinlan_operational_rules", session, tenant_id=tenant_id
        )
        timing_rules = schedule_timing_rules(operational_rules)
        preparation_rule_values = preparation_rules(operational_rules)
        supply = await cls._load_yarn_supply(
            session,
            tenant_id,
            sorted(needed_material_ids),
            leftover_usable=rule_flag(resource_rules.get("leftover_usable", True)),
            purchase_inbound_usable=rule_flag(resource_rules.get("purchase_inbound_usable", True)),
        )
        material_by_id = supply["material_by_id"]
        stock_by_material = supply["stock_by_material"]
        inventory_rows_by_material = supply["inventory_rows_by_material"]
        leftover_by_material = supply["leftover_by_material"]
        inbound_rows_by_material = supply["inbound_rows_by_material"]
        reserved_rows_by_material = supply["reserved_rows_by_material"]

        # 采购待到按订单顺位分配成「提前预支」（协议 §7.2），后面每条链路只取自己那份，
        # 不再把同一批未来采购量重复承诺给多个订单。
        inbound_pledges = cls._pledge_purchase_inbound(
            inbound_rows_by_material=inbound_rows_by_material,
            reserved_rows_by_material=reserved_rows_by_material,
            stock_by_material=stock_by_material,
            leftover_by_material=leftover_by_material,
        )

        beam_by_id: dict[int, dict] = {}
        needed_beam_ids = sorted(
            {
                int(context["beam_id"])
                for context in context_by_task.values()
                if context["beam_id"] is not None
            }
        )
        if needed_beam_ids:
            beam_by_id = {
                int(row["id"]): dict(row)
                for row in (
                    await session.execute(
                        text(
                            """
                            SELECT id, beam_code, beam_type, specification, capacity,
                                   capacity_unit, status, location_code
                            FROM public.xinlan_beam
                            WHERE tenant_id = :tenant_id AND id = ANY(:beam_ids)
                            """
                        ),
                        {"tenant_id": tenant_id, "beam_ids": needed_beam_ids},
                    )
                ).mappings().all()
            }

        # 下游织造必须限定在同一方案内：同一批次历史上被多个（多已作废）方案排过，
        # 不按 plan_id 收窄会把已作废方案遗留的织轴编号算成当前方案的占用。
        needed_pairs = sorted(
            {
                (int(context["plan_id"]), int(context["batch_id"]))
                for context in context_by_member.values()
                if context["batch_id"] is not None and context["plan_id"] is not None
            }
        )
        downstream_by_batch: dict[tuple[int, int], list[dict]] = {}
        if needed_pairs:
            for row in (
                await session.execute(
                    text(
                        """
                        SELECT st.id, st.task_no, st.batch_id, st.plan_id,
                               st.start_at, st.end_at,
                               st.status, st.lock_state, machine.machine_code,
                               machine.machine_name, op.operation_name,
                               process_operation.min_transfer_minutes,
                               st.beam_id, st.beam_demand_qty,
                               wbeam.beam_code AS locked_beam_code,
                               wbeam.beam_type AS locked_beam_type,
                               (
                                   SELECT array_agg(b2.beam_code ORDER BY elem.ord)
                                   FROM jsonb_array_elements_text(COALESCE(st.beam_ids, '[]'::jsonb))
                                        WITH ORDINALITY AS elem(value, ord)
                                   JOIN public.xinlan_beam b2
                                     ON b2.tenant_id = st.tenant_id AND b2.id = elem.value::bigint
                               ) AS locked_beam_codes,
                               (
                                   SELECT array_agg(b2.beam_type ORDER BY elem.ord)
                                   FROM jsonb_array_elements_text(COALESCE(st.beam_ids, '[]'::jsonb))
                                        WITH ORDINALITY AS elem(value, ord)
                                   JOIN public.xinlan_beam b2
                                     ON b2.tenant_id = st.tenant_id AND b2.id = elem.value::bigint
                                   WHERE NULLIF(trim(b2.beam_type), '') IS NOT NULL
                               ) AS locked_beam_types,
                               (
                                   SELECT array_agg(b2.specification ORDER BY elem.ord)
                                   FROM jsonb_array_elements_text(COALESCE(st.beam_ids, '[]'::jsonb))
                                        WITH ORDINALITY AS elem(value, ord)
                                   JOIN public.xinlan_beam b2
                                     ON b2.tenant_id = st.tenant_id AND b2.id = elem.value::bigint
                                   WHERE NULLIF(trim(b2.specification), '') IS NOT NULL
                               ) AS locked_beam_specifications,
                               EXISTS (
                                   SELECT 1 FROM public.xinlan_resource_reservation r
                                   WHERE r.tenant_id = st.tenant_id
                                     AND r.task_id = st.id
                                     AND r.resource_type = 'BEAM'
                                     AND r.status = 'HELD'
                               ) AS holds_beam_reservation
                        FROM public.xinlan_schedule_task st
                        LEFT JOIN public.xinlan_process_operation process_operation
                          ON process_operation.tenant_id = st.tenant_id
                         AND process_operation.id = st.process_operation_id
                        LEFT JOIN public.xinlan_operation op
                          ON op.tenant_id = process_operation.tenant_id
                         AND op.id = process_operation.operation_id
                        LEFT JOIN public.xinlan_machine machine
                          ON machine.tenant_id = st.tenant_id AND machine.id = st.machine_id
                        LEFT JOIN public.xinlan_beam wbeam
                          ON wbeam.tenant_id = st.tenant_id AND wbeam.id = st.beam_id
                        WHERE st.tenant_id = :tenant_id
                          AND (st.plan_id, st.batch_id) IN (
                              SELECT plan_id, batch_id FROM unnest(
                                  CAST(:plan_ids AS bigint[]), CAST(:batch_ids AS bigint[])
                              ) AS pair(plan_id, batch_id)
                          )
                          AND (
                              machine.machine_code ILIKE 'WEAVE%%'
                              OR op.operation_name ILIKE '%%织造%%'
                          )
                        ORDER BY st.start_at, st.sequence_no, st.id
                        """
                    ),
                    {
                        "tenant_id": tenant_id,
                        "plan_ids": [pair[0] for pair in needed_pairs],
                        "batch_ids": [pair[1] for pair in needed_pairs],
                    },
                )
            ).mappings().all():
                key = (int(row["plan_id"]), int(row["batch_id"]))
                downstream_by_batch.setdefault(key, []).append(dict(row))

        resources: dict[int, dict] = {}
        errors: dict[int, str] = {}
        now = datetime.now(timezone.utc)
        for task_id, context in context_by_task.items():
            try:
                resources[task_id] = cls._build_dye_resources(
                    context=context,
                    required_by_material=required_by_task[task_id],
                    material_ids=material_ids_by_task[task_id],
                    material_by_id=material_by_id,
                    stock_by_material=stock_by_material,
                    inventory_rows_by_material=inventory_rows_by_material,
                    leftover_by_material=leftover_by_material,
                    inbound_rows_by_material=inbound_rows_by_material,
                    inbound_pledges=inbound_pledges,
                    reserved_rows_by_material=reserved_rows_by_material,
                    timing_rules=timing_rules,
                    preparation_rule_values=preparation_rule_values,
                    beam_by_id=beam_by_id,
                    downstream_rows=list({
                        int(row["id"]): row
                        for (tid, batch_id), member in context_by_member.items() if tid == task_id
                        for row in downstream_by_batch.get((int(member["plan_id"] or 0), batch_id), [])
                    }.values()),
                    now=now,
                )
            except Exception as exc:  # noqa: BLE001 - 单任务数据异常不应影响同批其他任务
                errors[task_id] = str(exc) or "染色资源组装失败"
        for task_id in unique_ids:
            cache_key = (str(tenant_id), task_id)
            if task_id in resources:
                resource_cache[cache_key] = ("resource", resources[task_id])
            else:
                error = errors.get(task_id, "未找到染色排产任务")
                resource_cache[cache_key] = ("error", error)
                errors[task_id] = error
        return {**cached_resources, **resources}, {**cached_errors, **errors}

    @staticmethod
    def _json_array(value: object) -> list[dict]:
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except (TypeError, ValueError):
                return []
        return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []

    @classmethod
    def _order_yarn_rows(cls, context: dict) -> list[dict]:
        """读取 ERP 订单工艺卡中的全部经纬纱位，不从产品 BOM 猜测原纱。"""
        fixed = cls._json_array(context.get("selected_yarns"))
        if fixed:
            return fixed
        rows: list[dict] = []
        for role, value in (("WARP", context.get("warp_yarns")), ("WEFT", context.get("weft_yarns"))):
            for index, item in enumerate(cls._json_array(value), start=1):
                rows.append({"role": role, "position": index, **item})
        return rows

    @staticmethod
    def _yarn_display_fields(material: dict, yarn: dict | None) -> dict[str, str]:
        """为排产页面整理可读的纱线名称、规格和厂家。

        ``xinlan_material`` 是库存/物料主数据，历史迁移中有些记录的
        ``material_name`` 只保存了物料编码、``specification`` 只保存了数字纱支。
        订单工艺卡已经带有纤维、纱支、颜色和品牌，这些字段用于展示补全，
        不改变库存物料的主键和库存计算口径。
        """
        material = material or {}
        yarn = yarn or {}
        code = str(material.get("material_code") or "").strip()
        raw_name = str(material.get("material_name") or "").strip()
        raw_spec = str(material.get("specification") or "").strip()

        fiber = str(yarn.get("fiber") or yarn.get("material_name") or "").strip()
        if fiber and not fiber.endswith("纱"):
            fiber = f"{fiber}纱"
        # 只有在主数据为空或等于编码时才使用工艺卡名称，避免覆盖已经维护好的名称。
        name = raw_name if raw_name and raw_name.casefold() != code.casefold() else fiber
        name = name or raw_name or code

        count = str(yarn.get("yarn_count") or yarn.get("count") or "").strip()
        color = str(yarn.get("color") or yarn.get("yarn_color") or "").strip()
        card_spec = " ".join(part for part in (count, color) if part)
        # 迁移后的纯数字 specification 只是纱支，工艺卡规格更完整时优先使用。
        specification = card_spec if card_spec and (not raw_spec or raw_spec.isdigit()) else (raw_spec or card_spec)
        brand = str(
            yarn.get("brand")
            or yarn.get("supplier")
            or yarn.get("manufacturer")
            or yarn.get("gongyingshang")
            or ""
        ).strip()
        return {
            "display_name": name,
            "display_specification": specification,
            "supplier": brand,
            "brand": brand,
            "fiber": str(yarn.get("fiber") or "").strip(),
            "color": color,
            "yarn_count": count,
            "yarn_type": str(yarn.get("yarn_type") or "").strip(),
            "yarn_code": str(yarn.get("yarn_code") or "").strip(),
        }

    @staticmethod
    def _yarn_material_code(row: dict) -> str:
        # yarn_material_code = Oracle JINSHAMEMO/WEISHAMEMO，
        # yarn_code = Oracle JGUIGE/WGUIGE，兼容早期只迁入代号的记录。
        for key in ("material_code", "yarn_material_code", "yarn_code"):
            value = str(row.get(key) or "").strip()
            if value:
                return value
        return ""

    @classmethod
    def _order_card_required_by_material(
        cls,
        context: dict,
        order_yarns: list[dict],
        material_by_code: dict[str, int],
    ) -> dict[int, Decimal]:
        """按订单工艺卡用量折算当前生产批次需求。"""
        source_quantity = Decimal(str(next(
            (row.get("source_quantity") for row in order_yarns if row.get("source_quantity") not in (None, "")),
            context.get("order_card_quantity")
            or context.get("sales_order_line_quantity")
            or context.get("batch_quantity")
            or 0,
        )))
        batch_quantity = Decimal(str(context.get("batch_quantity") or 0))
        if source_quantity <= 0 or batch_quantity <= 0:
            return {}
        result: dict[int, Decimal] = {}
        for row in order_yarns:
            material_id = row.get("material_id")
            if material_id is None:
                material_id = material_by_code.get(cls._yarn_material_code(row).casefold())
            usage = row.get("usage_kg")
            try:
                usage_qty = Decimal(str(usage)) if usage not in (None, "") else Decimal(0)
            except (TypeError, ValueError):
                usage_qty = Decimal(0)
            if material_id is None or usage_qty <= 0:
                continue
            result[int(material_id)] = result.get(int(material_id), Decimal(0)) + (
                batch_quantity / source_quantity * usage_qty
            )
        return result

    @staticmethod
    def _yarn_required_by_material(
        context: dict,
        bom_items: list[dict],
        allowed_material_ids: set[int] | None = None,
    ) -> dict[int, Decimal]:
        """按任务批次数量汇总纱线 BOM 定额。

        与原逐任务 SQL 的 SUM(batch_quantity / base_quantity * quantity_per *
        (1 + loss_rate)) 等价：base_quantity 为空或为 0、quantity_per 为空的
        条目按 SUM 规则跳过，键顺序保持 material_id 升序。
        """
        quantity = Decimal(str(context["batch_quantity"] or 0))
        required_by_material: dict[int, Decimal] = {}
        for item in bom_items:
            base_quantity = item["base_quantity"]
            if base_quantity is None or item["quantity_per"] is None:
                continue
            base_quantity = Decimal(str(base_quantity))
            if base_quantity == 0:
                continue
            contribution = (
                quantity
                / base_quantity
                * Decimal(str(item["quantity_per"]))
                * (Decimal(1) + Decimal(str(item["loss_rate"] or 0)))
            )
            material_id = int(item["material_id"])
            if allowed_material_ids is not None and material_id not in allowed_material_ids:
                continue
            required_by_material[material_id] = (
                required_by_material.get(material_id, Decimal(0)) + contribution
            )
        return required_by_material

    @classmethod
    def _build_dye_resources(
        cls,
        *,
        context: dict,
        required_by_material: dict[int, Decimal],
        material_ids: list[int],
        material_by_id: dict[int, dict],
        stock_by_material: dict[int, Decimal],
        inventory_rows_by_material: dict[int, int],
        leftover_by_material: dict[int, Decimal],
        inbound_rows_by_material: dict[int, list[dict]],
        inbound_pledges: dict[tuple[int, str], Decimal],
        reserved_rows_by_material: dict[int, list[dict]],
        timing_rules: dict[str, float],
        preparation_rule_values: dict[str, float],
        beam_by_id: dict[int, dict],
        downstream_rows: list[dict],
        now: datetime,
    ) -> dict:
        """把批量取回的数据组装成单个染色任务的资源上下文。"""
        cutoff = context["start_at"] or now
        # 采购到货安全缓冲只改变风险结论，不改变可用量和采购待到数量。
        # 物料必须在领纱准备开始前到仓；准备窗口由染色开工倒算。
        arrival_deadline = cutoff - timedelta(
            days=float(preparation_rule_values["yarn_prep_lead_days"])
            + float(preparation_rule_values["warping_lead_days"])
        )
        safety_deadline = arrival_deadline - timedelta(
            days=float(timing_rules["purchase_arrival_buffer_days"])
        )
        # ERP 的订单备纱既登记成预占、又体现为该订单的车间已领料批次，
        # 算本订单可用量时再扣一次会让库存与预占相互抵消成 0；其他订单的预占照常扣减。
        # 备纱预占登记在 ERP 主单号（MW261994），本订单可能是拆单号（MW261994-01），
        # 只比全等会让本单备纱被当成他人占用扣成净可用 0，所以主单号也要认。
        own_orders = context.get("member_order_nos") or [context["production_order_no"]]
        own_reservation_keys = set().union(*(cls._own_reservation_keys(order) for order in own_orders))
        own_roots = {cls._order_root_key(order) for order in own_orders}
        # 同一物料可能同时承担经纱和纬纱角色，详情中只展示一次并合并角色。
        material_roles: dict[int, list[str]] = {}
        material_code_to_id = {
            str(row.get("material_code") or "").strip().casefold(): int(row_id)
            for row_id, row in material_by_id.items()
        }
        for yarn in ScheduleService._order_yarn_rows(context):
            material_id = yarn.get("material_id")
            if material_id is None:
                material_id = material_code_to_id.get(
                    ScheduleService._yarn_material_code(yarn).casefold()
                )
            if material_id is not None:
                role = "经纱" if str(yarn.get("role") or "").upper() == "WARP" else "纬纱"
                material_roles.setdefault(int(material_id), []).append(role)
        # 同一物料可能在经纬纱位重复出现；首条工艺卡记录作为展示元数据，
        # 需求、库存和预占仍按 material_id 汇总。
        yarn_display_by_material: dict[int, dict[str, str]] = {}
        for yarn in ScheduleService._order_yarn_rows(context):
            material_id = yarn.get("material_id")
            if material_id is None:
                material_id = material_code_to_id.get(
                    ScheduleService._yarn_material_code(yarn).casefold()
                )
            if material_id is None or int(material_id) in yarn_display_by_material:
                continue
            material = material_by_id.get(int(material_id))
            if material is not None:
                yarn_display_by_material[int(material_id)] = cls._yarn_display_fields(material, yarn)
        if context["warp_material_id"] is not None:
            material_roles.setdefault(int(context["warp_material_id"]), []).append("经纱")
        if context["weft_material_id"] is not None:
            material_roles.setdefault(int(context["weft_material_id"]), []).append("纬纱")

        batch_quantity = Decimal(str(context["batch_quantity"] or 0))
        yarns: list[dict] = []
        for material_id in material_ids:
            material = material_by_id.get(material_id)
            if material is None:
                continue
            stock = stock_by_material.get(material_id, 0)
            leftover = leftover_by_material.get(material_id, 0)
            # 采购待到总量（截止本任务开工）；本链路只能按 §7.2 的顺位取到自己那份预支，
            # 同一批未来采购量不再被多个订单重复当成自己的保障。
            inbound_pool = sum(
                (
                    row["pending_qty"]
                    for row in inbound_rows_by_material.get(material_id, [])
                    if row["expected_arrival_at"] is not None and row["expected_arrival_at"] <= cutoff
                ),
                Decimal(0),
            )
            inbound = sum((inbound_pledges.get((material_id, root), Decimal(0)) for root in own_roots), Decimal(0))
            allocated_inbound = Decimal("0")
            inbound_latest_arrival = None
            pending_arrivals = [
                row.get("expected_arrival_at")
                for row in inbound_rows_by_material.get(material_id, [])
                if row.get("expected_arrival_at") is not None
                and Decimal(str(row.get("pending_qty") or 0)) > 0
            ]
            for inbound_row in sorted(
                inbound_rows_by_material.get(material_id, []),
                key=lambda item: item.get("expected_arrival_at") or cutoff,
            ):
                eta = inbound_row.get("expected_arrival_at")
                if eta is None or eta > cutoff:
                    continue
                remaining = max(Decimal("0"), Decimal(str(inbound_row.get("pending_qty") or 0)))
                take = min(remaining, max(Decimal("0"), inbound - allocated_inbound))
                if take <= 0:
                    continue
                allocated_inbound += take
                inbound_latest_arrival = eta
                if allocated_inbound >= inbound:
                    break
            reserved = sum(
                (
                    row.get("open_reserved_qty", row.get("reserved_qty")) or Decimal(0)
                    for row in reserved_rows_by_material.get(material_id, [])
                    if row["planned_use_at"] is not None
                    and row["planned_use_at"] <= cutoff
                    and str(row["production_order_no"] or "").strip().casefold()
                    not in own_reservation_keys
                ),
                Decimal(0),
            )
            # 账面库存排除了 WMS-PICKED，本单已领到车间的纱必须加回本单供应，
            # 否则领料后本单可用量会凭空减少同样一笔。
            own_picked = sum(
                (
                    row.get("picked_offset_qty") or Decimal(0)
                    for row in reserved_rows_by_material.get(material_id, [])
                    if str(row["production_order_no"] or "").strip().casefold()
                    in own_reservation_keys
                    and str(row.get("batch_no") or "").strip().casefold()
                    == str(context.get("batch_no") or "").strip().casefold()
                    and str(row.get("product_code") or "").strip().casefold()
                    == str(context.get("product_code") or "").strip().casefold()
                ),
                Decimal(0),
            )
            net = (
                Decimal(str(stock or 0))
                + Decimal(str(leftover or 0))
                + Decimal(str(inbound or 0))
                + own_picked
                - Decimal(str(reserved or 0))
            )
            required_qty = required_by_material.get(material_id)
            net = max(net, Decimal(0))
            spot = max(
                Decimal(0),
                Decimal(str(stock or 0))
                + Decimal(str(leftover or 0))
                + own_picked
                - Decimal(str(reserved or 0)),
            )
            spot_shortage = max(Decimal(0), required_qty - spot) if required_qty is not None else None
            shortage_qty = max(Decimal(0), required_qty - net) if required_qty is not None else None
            has_shortage = is_effective_shortage(shortage_qty, required_qty)
            purchase_arrival_risk = None
            risk_arrival = inbound_latest_arrival or (min(pending_arrivals) if pending_arrivals else None)
            if risk_arrival is not None and (inbound > 0 or has_shortage):
                if risk_arrival > arrival_deadline:
                    purchase_arrival_risk = "LATE"
                elif risk_arrival > safety_deadline:
                    purchase_arrival_risk = "BUFFER_RISK"
                else:
                    purchase_arrival_risk = "OK"
            elif has_shortage and required_qty is not None:
                purchase_arrival_risk = "NO_GUARANTEE"
            coverage_rate = (
                min(Decimal(100), (net / required_qty) * Decimal(100))
                if required_qty is not None and required_qty > 0
                else None
            )
            # 折单耗 = 需求定额 ÷ 批次数量（BOM 展开后的综合单耗）。仅供页面按两位小数展示，
            # 需求计算与缺料判定仍用全精度，不受展示精度影响。
            quantity_per = (
                (required_qty / batch_quantity).quantize(Decimal("0.000001"))
                if required_qty is not None and batch_quantity > 0
                else None
            )
            yarns.append(
                {
                    "material_id": material_id,
                    "material_code": material["material_code"],
                    "material_name": material["material_name"],
                    "specification": material["specification"],
                    **yarn_display_by_material.get(
                        material_id,
                        cls._yarn_display_fields(material, None),
                    ),
                    # 保留主数据原值，便于接口调试和后续数据治理，不供页面默认展示。
                    "master_material_name": material["material_name"],
                    "master_specification": material["specification"],
                    "quantity_unit": material["quantity_unit"] or "kg",
                    "quantity_per": quantity_per,
                    "roles": material_roles.get(material_id, []),
                    "required_qty": required_qty,
                    "requirement_known": required_qty is not None,
                    "stock_qty": stock or 0,
                    "inventory_data_synced": inventory_rows_by_material.get(material_id, 0) > 0,
                    "leftover_qty": leftover or 0,
                    "picked_qty": own_picked,
                    "inbound_qty": inbound or 0,
                    "inbound_pool_qty": inbound_pool or 0,
                    "inbound_latest_arrival_at": inbound_latest_arrival,
                    "purchase_arrival_deadline_at": arrival_deadline,
                    "purchase_arrival_safety_deadline_at": safety_deadline,
                    "purchase_arrival_risk": purchase_arrival_risk,
                    "reserved_qty": reserved or 0,
                    "net_available_qty": net,
                    "spot_available_qty": spot,
                    "spot_shortage_qty": spot_shortage,
                    "has_spot_shortage": is_effective_shortage(spot_shortage, required_qty),
                    "shortage_qty": shortage_qty,
                    "has_shortage": has_shortage,
                    "coverage_rate": coverage_rate,
                    "data_status": (
                        "订单工艺卡已计算"
                        if required_qty is not None
                        and (context.get("selected_yarns") or context.get("warp_yarns") is not None or context.get("weft_yarns") is not None)
                        else "BOM 已计算" if required_qty is not None else "需求定额未提供"
                    ),
                }
            )

        beam = beam_by_id.get(int(context["beam_id"])) if context["beam_id"] is not None else None
        downstream = [
            {key: value for key, value in row.items() if key != "batch_id"} for row in downstream_rows
        ]
        # 下游织造任务实际占用的织轴编号（task.beam_id + task.beam_ids），按开工顺序去重；
        # 已锁定任务与试排生成即预占（持 HELD 织轴预占）的任务都算实际占用；
        # 没有任何占用记录（旧排产）时退回单轴口径，避免染色侧凭空多出织轴。
        locked_beam_codes: list[str] = []
        locked_beam_types: list[str] = []
        locked_beam_specifications: list[str] = []
        for row in downstream_rows:
            if str(row.get("lock_state") or "") != "LOCKED" and not row.get("holds_beam_reservation"):
                continue
            candidates = [row.get("locked_beam_code")]
            candidates.extend(row.get("locked_beam_codes") or [])
            for candidate in candidates:
                code = str(candidate).strip() if candidate is not None else ""
                if code and code not in locked_beam_codes:
                    locked_beam_codes.append(code)
            type_candidates = [row.get("locked_beam_type")]
            type_candidates.extend(row.get("locked_beam_types") or [])
            for beam_type in type_candidates:
                value = str(beam_type or "").strip()
                if value and value not in locked_beam_types:
                    locked_beam_types.append(value)
            for specification in row.get("locked_beam_specifications") or []:
                value = str(specification or "").strip()
                if value and value not in locked_beam_specifications:
                    locked_beam_specifications.append(value)
        total_available = sum((Decimal(str(item["net_available_qty"] or 0)) for item in yarns), Decimal(0))
        requirements_known = bool(yarns) and all(item["requirement_known"] for item in yarns)
        total_required = sum(
            (Decimal(str(item["required_qty"] or 0)) for item in yarns if item["requirement_known"]),
            Decimal(0),
        )
        total_shortage = sum(
            (Decimal(str(item["shortage_qty"] or 0)) for item in yarns if item["requirement_known"]),
            Decimal(0),
        )
        covered_qty = total_required - total_shortage
        coverage_rate = (
            min(Decimal(100), (covered_qty / total_required) * Decimal(100))
            if requirements_known and total_required > 0
            else None
        )
        weave_rows = [row for row in downstream if row["start_at"] is not None]
        earliest_weave = min(weave_rows, key=lambda row: row["start_at"], default=None)
        weave_start_at = earliest_weave["start_at"] if earliest_weave else None
        # 交接时间必须区分“明确配置为 0”和“没有配置”。没有配置时使用
        # 系统默认值，避免把缺失参数静默当成 0 而提前织造。前端同时展示
        # 参数来源，便于计划员区分数据库配置与系统默认值。
        default_preparation_minutes = cls.DEFAULT_BEAM_PREPARATION_MINUTES
        default_transfer_minutes = cls.DEFAULT_WEAVING_TRANSFER_MINUTES

        from .fallback_rules import configured_minutes as _configured_minutes

        preparation_minutes, preparation_source = _configured_minutes(
            context.get("preparation_minutes"), default_preparation_minutes
        )
        # 交接缓冲与求解器、前端闸门同源：取织造这一步的 min_transfer_minutes。
        # 求解器用它约束「染色完工 → 织造开工」的最小间隔（service.py:1509
        # start >= previous_end + min_transfer_minutes），前端闸门读的也是同一字段
        # （process-data.js 映射成 waitAfterHours）。原先这里硬编码 60 分钟，比求解器
        # 多扣一小时，会把求解器自己排出的合法零缓冲时窗判成「风险齐套 / 不允许锁定」。
        handover_buffer_minutes, handover_source = _configured_minutes(
            earliest_weave.get("min_transfer_minutes") if earliest_weave else None,
            default_transfer_minutes,
        )
        if handover_source == "配置值（产品排程参数）":
            handover_source = "配置值（织造工序参数）"
        beam_need_at = (
            weave_start_at - timedelta(minutes=preparation_minutes + handover_buffer_minutes)
            if weave_start_at is not None
            else None
        )
        return {
            "source": "DATABASE",
            "task_id": context["task_id"],
            "task_no": context["task_no"],
            "batch_no": context["batch_no"],
            "process": {
                "operation_code": context["operation_code"],
                "operation_name": context["operation_name"],
                "route_code": context["route_code"],
                "route_version": context["route_version"],
                "dye_mode": context["dye_mode"],
                "preparation_minutes": context["preparation_minutes"],
                "preparation_effective_minutes": preparation_minutes,
                "preparation_source": preparation_source,
                "quality_requirement": context["quality_requirement"],
            },
            "yarns": yarns,
            "totals": {
                "required_qty": total_required if requirements_known else None,
                "stock_qty": sum((Decimal(str(item["stock_qty"] or 0)) for item in yarns), Decimal(0)),
                "leftover_qty": sum((Decimal(str(item["leftover_qty"] or 0)) for item in yarns), Decimal(0)),
                "picked_qty": sum((Decimal(str(item["picked_qty"] or 0)) for item in yarns), Decimal(0)),
                "inbound_qty": sum((Decimal(str(item["inbound_qty"] or 0)) for item in yarns), Decimal(0)),
                "reserved_qty": sum((Decimal(str(item["reserved_qty"] or 0)) for item in yarns), Decimal(0)),
                "net_available_qty": total_available,
                "shortage_qty": total_shortage if requirements_known else None,
                "has_shortage": any(item["has_shortage"] for item in yarns),
                "coverage_rate": coverage_rate,
                "requirement_known": requirements_known,
            },
            "beam_output": {
                "required_qty": len(locked_beam_codes) or (1 if beam else 0),
                "beam_codes": locked_beam_codes or ([beam["beam_code"]] if beam else []),
                "beam_code": locked_beam_codes[0] if locked_beam_codes else (beam["beam_code"] if beam else None),
                "beam_type": ("、".join(locked_beam_types) if locked_beam_types
                              else (beam["beam_type"] if beam else None)),
                "specification": ("、".join(locked_beam_specifications)
                                  if locked_beam_specifications
                                  else (beam["specification"] if beam else None)),
                "status": beam["status"] if beam else "数据库未提供织轴",
                "capacity": beam["capacity"] if beam else None,
                "capacity_unit": beam["capacity_unit"] if beam else None,
                "location_code": beam["location_code"] if beam else None,
            },
            "downstream": {
                "tasks": downstream,
                "count": len(downstream),
                "weave_start_at": weave_start_at,
                "preparation_minutes": preparation_minutes,
                "preparation_source": preparation_source,
                "handover_buffer_minutes": handover_buffer_minutes,
                "handover_buffer_source": handover_source,
                "beam_need_at": beam_need_at,
                "data_status": "已按下游织造开工时间倒算" if beam_need_at else "待织造时窗确认",
            },
        }

    @staticmethod
    def _workshop_kind(workshop: str | None) -> str | None:
        """把接口中文参数规范为内部的稳定车间分类。"""
        if not workshop:
            return None
        normalized = workshop.strip().lower()
        aliases = {
            "织造": "weaving",
            "weaving": "weaving",
            "染色": "dye",
            "dye": "dye",
        }
        if normalized not in aliases:
            raise CustomException(msg="workshop 仅支持：织造、染色", status_code=422)
        return aliases[normalized]

    @classmethod
    async def overview(cls, session: AsyncSession, tenant_id: str) -> dict:
        await cls._release_expired_machine_plan_reservations(session, tenant_id)
        # 联动总览需要同时展示：
        #   * 已确认（正式排产）的方案 —— 刷新后仍应显示“已排产”；
        #   * 其他订单刚生成、尚未确认的 TRIAL 方案。
        # 旧逻辑“只要存在 CONFIRMED 就只返回 CONFIRMED”会把其他订单的试排方案
        # 全部藏掉（拆合缸建链后总览看不到新链路就是这个原因）。
        # 这里先按“生产批次确认并生成链路”的审计标记圈定方案，再按
        # “覆盖的生产批次”去重：同一批次数只保留最新方案，CONFIRMED 优先于
        # 同批的旧 TRIAL。通用试排接口和历史残留方案没有这个业务审计标记，
        # 不能把它们当成已经完成拆合缸建链的数据返回给前端。
        chain_plan_ids = set(
            (
                await session.execute(
                    text(
                        """
                        SELECT DISTINCT plan_id
                        FROM public.xinlan_schedule_change_audit
                        WHERE tenant_id = :tenant_id
                          AND plan_id IS NOT NULL
                          AND change_type = 'BATCH_SCHEME_CONFIRMED'
                        """
                    ),
                    {"tenant_id": tenant_id},
                )
            ).scalars().all()
        )
        # 正式排产后可能产生新的 CONFIRMED 方案（例如只正式排产单个批次），
        # 该方案不一定携带生产批次确认页的审计记录。正式方案本身就是已建链
        # 的权威事实，必须纳入总览，否则该批次会在生产批次页显示“已排产”，
        # 却从联动排产总览消失。
        confirmed_plan_ids = set(
            (
                await session.execute(
                    text(
                        """
                        SELECT DISTINCT p.id
                        FROM public.xinlan_schedule_plan AS p
                        JOIN public.xinlan_schedule_task AS t
                          ON t.tenant_id = p.tenant_id AND t.plan_id = p.id
                         AND t.status NOT IN ('CANCELLED', 'CANCELED')
                        WHERE p.tenant_id = :tenant_id
                          AND p.status = 'CONFIRMED'
                        """
                    ),
                    {"tenant_id": tenant_id},
                )
            ).scalars().all()
        )
        chain_plan_ids.update(confirmed_plan_ids)
        # 申请解锁后，方案会回退为 TRIAL 并标记 reschedule_required=true。
        # 这类方案仍是已经生成过生产链路、等待重新排产的有效方案，不能因为
        # 当前不是 CONFIRMED 且历史审计缺失而从联动排产总览消失。
        reschedule_plan_ids = set(
            (
                await session.execute(
                    text(
                        """
                        SELECT DISTINCT p.id
                        FROM public.xinlan_schedule_plan AS p
                        JOIN public.xinlan_schedule_task AS t
                          ON t.tenant_id = p.tenant_id
                         AND t.plan_id = p.id
                         AND t.status NOT IN ('CANCELLED', 'CANCELED')
                        WHERE p.tenant_id = :tenant_id
                          AND p.summary ->> 'reschedule_required' = 'true'
                        """
                    ),
                    {"tenant_id": tenant_id},
                )
            ).scalars().all()
        )
        chain_plan_ids.update(reschedule_plan_ids)
        # 正式排产允许只确认本轮范围内的一部分批次：这种方案会保持 TRIAL，
        # 但任务已经是 SCHEDULED+LOCKED，并在 summary 里留下 partial_confirm 与
        # confirmed_batch_ids。总览若只认 CONFIRMED 状态，部分确认过的整条链路
        # 会全部消失（只剩更早的确认方案），页面看起来就像“只排了两个批次”。
        partial_confirm_plan_ids = set(
            (
                await session.execute(
                    text(
                        """
                        SELECT DISTINCT p.id
                        FROM public.xinlan_schedule_plan AS p
                        JOIN public.xinlan_schedule_task AS t
                          ON t.tenant_id = p.tenant_id
                         AND t.plan_id = p.id
                         AND t.status NOT IN ('CANCELLED', 'CANCELED')
                        WHERE p.tenant_id = :tenant_id
                          AND p.summary ->> 'partial_confirm' = 'true'
                        """
                    ),
                    {"tenant_id": tenant_id},
                )
            ).scalars().all()
        )
        chain_plan_ids.update(partial_confirm_plan_ids)
        # 先过滤再批量水合：历史方案越攒越多时，不再为每个未取消方案
        # 各查一轮任务、设备和指标。
        live_plans = await cls._plans_out(
            session,
            list(
                (
                    await session.scalars(
                        select(SchedulePlanModel)
                        .where(
                            SchedulePlanModel.tenant_id == tenant_id,
                            SchedulePlanModel.id.in_(sorted(int(plan_id) for plan_id in chain_plan_ids)),
                            SchedulePlanModel.status.not_in(("CANCELLED", "CANCELED")),
                        )
                        .order_by(
                            SchedulePlanModel.generated_at.desc(), SchedulePlanModel.id.desc()
                        )
                    )
                ).all()
            ),
        )

        def _rank(plan: dict) -> tuple[int, int]:
            return (0 if plan.get("status") == "CONFIRMED" else 1, -int(plan.get("id") or 0))

        selected: list[dict] = []
        covered_batch_ids: set[int] = set()
        for plan in sorted(live_plans, key=_rank):
            # 按任务/批次去重，而不是按方案整体去重。一个旧方案可能覆盖
            # P01-P05，新一轮方案只覆盖 P02；整体跳过旧方案或整体保留旧方案
            # 都会让新旧链路串状态。优先级顺序下，每个批次只保留最新有效任务。
            kept_tasks: list[dict] = []
            for task in plan.get("tasks", []):
                task_batch_ids: set[int] = set()
                if isinstance(task.get("batch_ids"), list) and task["batch_ids"]:
                    task_batch_ids.update(int(bid) for bid in task["batch_ids"])
                elif task.get("batch_id") is not None:
                    task_batch_ids.add(int(task["batch_id"]))
                if not task_batch_ids:
                    continue
                new_batch_ids = task_batch_ids - covered_batch_ids
                if not new_batch_ids:
                    continue
                # 合缸共享任务必须整体保留，不能拆掉共享染色任务；普通任务
                # 只要主批次尚未被覆盖即可保留。
                kept_tasks.append(task)
                covered_batch_ids.update(task_batch_ids)
            if kept_tasks:
                selected.append({**plan, "tasks": kept_tasks})
        # 总览是“全部已建链批次”的汇总视图：同一批次只保留一个最新任务，
        # 不会再让最后一次生成方案覆盖订单的全部历史批次。
        # current_plan 只作为"最新的那一个方案"保留（供单方案操作使用），不能再让
        # 旧的 CONFIRMED 方案长期占据视图——否则后建的接口链路永远被挡在后面。
        plans = sorted(selected, key=lambda plan: -int(plan.get("id") or 0))
        merged_tasks = [task for plan in plans for task in plan.get("tasks", [])]
        current = plans[0] if plans else None
        return {
            "current_plan": current,
            "plan_ids": [int(plan["id"]) for plan in plans],
            "tasks": merged_tasks,
            "plan_count": len(plans),
            "task_count": len(merged_tasks),
            "devices": await EquipmentFaultCRUD.get_device_rows(session, tenant_id),
            "plans": plans,
            "mode": "LOCAL_DATABASE",
        }

    @staticmethod
    async def _get_plan(session: AsyncSession, tenant_id: str, plan_id: int) -> SchedulePlanModel:
        plan = await session.scalar(
            select(SchedulePlanModel).where(
                SchedulePlanModel.id == plan_id,
                SchedulePlanModel.tenant_id == tenant_id,
            )
        )
        if plan is None:
            raise CustomException(msg="排产方案不存在", status_code=404)
        return plan

    @staticmethod
    async def _get_task(session: AsyncSession, tenant_id: str, task_id: int) -> ScheduleTaskModel:
        task = await session.scalar(
            select(ScheduleTaskModel).where(
                ScheduleTaskModel.id == task_id,
                ScheduleTaskModel.tenant_id == tenant_id,
            )
        )
        if task is None:
            raise CustomException(msg="排产任务不存在", status_code=404)
        return task

    @classmethod
    async def _find_reusable_plan(
        cls,
        session: AsyncSession,
        tenant_id: str,
        batch_ids: set[int],
    ) -> dict | None:
        """是否已有未取消方案恰好覆盖给定批次集合（按任务-批次 M:N 判定）。

        合缸成员订单可能在上一轮请求中已经把整组批次排进同一方案，
        此时直接复用而不取消重建，保证一条合缸方案稳定。
        """
        if not batch_ids:
            return None
        rows = (
            await session.execute(
                text(
                    """
                    SELECT p.id,
                           ARRAY(
                               SELECT tb.batch_id
                               FROM public.xinlan_schedule_task_batch tb
                               JOIN public.xinlan_schedule_task t2 ON t2.id = tb.task_id
                               WHERE t2.plan_id = p.id AND t2.status <> 'CANCELLED'
                           ) AS linked_batch_ids,
                           (
                               SELECT MAX(b.updated_time)
                               FROM public.xinlan_production_batch b
                               WHERE b.id = ANY(ARRAY(
                                   SELECT tb2.batch_id
                                   FROM public.xinlan_schedule_task_batch tb2
                                   JOIN public.xinlan_schedule_task t3 ON t3.id = tb2.task_id
                                   WHERE t3.plan_id = p.id AND t3.status <> 'CANCELLED'
                               ))
                           ) AS latest_batch_updated_at,
                           (
                               SELECT COUNT(*)
                               FROM public.xinlan_schedule_task t5
                               WHERE t5.plan_id = p.id
                                 AND t5.status <> 'CANCELLED'
                                 AND NOT EXISTS (
                                     SELECT 1 FROM public.xinlan_process_operation po5
                                     WHERE po5.id = t5.process_operation_id
                                 )
                           ) AS dangling_operation_count
                    FROM public.xinlan_schedule_plan p
                    WHERE p.tenant_id = :tenant_id
                      AND p.status IN ('TRIAL', 'CONFIRMED')
                      AND EXISTS (
                          SELECT 1
                          FROM public.xinlan_schedule_task t4
                          JOIN public.xinlan_schedule_task_batch tb4 ON tb4.task_id = t4.id
                          WHERE t4.plan_id = p.id
                            AND t4.status <> 'CANCELLED'
                            AND tb4.batch_id = ANY(:batch_ids)
                      )
                      -- 旧方案可能只留下单车间任务，不能作为新一轮完整方案复用。
                      -- 每个目标批次必须同时覆盖非取消的染色和织造任务。
                      AND NOT EXISTS (
                          SELECT 1
                          FROM unnest(CAST(:batch_ids AS BIGINT[])) AS wanted(batch_id)
                          WHERE NOT EXISTS (
                              SELECT 1
                              FROM public.xinlan_schedule_task t_dye
                              JOIN public.xinlan_schedule_task_batch tb_dye
                                ON tb_dye.task_id = t_dye.id
                              JOIN public.xinlan_process_operation po_dye
                                ON po_dye.id = t_dye.process_operation_id
                              JOIN public.xinlan_operation op_dye
                                ON op_dye.id = po_dye.operation_id
                              WHERE t_dye.plan_id = p.id
                                AND t_dye.status <> 'CANCELLED'
                                AND tb_dye.batch_id = wanted.batch_id
                                AND op_dye.operation_name LIKE '%染%'
                          )
                          OR NOT EXISTS (
                              SELECT 1
                              FROM public.xinlan_schedule_task t_weave
                              JOIN public.xinlan_schedule_task_batch tb_weave
                                ON tb_weave.task_id = t_weave.id
                              JOIN public.xinlan_process_operation po_weave
                                ON po_weave.id = t_weave.process_operation_id
                              JOIN public.xinlan_operation op_weave
                                ON op_weave.id = po_weave.operation_id
                              WHERE t_weave.plan_id = p.id
                                AND t_weave.status <> 'CANCELLED'
                                AND tb_weave.batch_id = wanted.batch_id
                                AND op_weave.operation_name LIKE '%织%'
                          )
                      )
                    ORDER BY
                        CASE p.status WHEN 'CONFIRMED' THEN 0 ELSE 1 END,
                        p.generated_at DESC, p.id DESC
                    """
                ),
                {"tenant_id": tenant_id, "batch_ids": list(batch_ids)},
            )
        ).mappings().all()
        for row in rows:
            linked = {int(bid) for bid in (row["linked_batch_ids"] or [])}
            if linked != batch_ids:
                continue
            plan = await session.scalar(
                select(SchedulePlanModel).where(
                    SchedulePlanModel.id == int(row["id"]),
                    SchedulePlanModel.tenant_id == tenant_id,
                )
            )
            if plan is None:
                continue
            latest_updated = row["latest_batch_updated_at"]
            if latest_updated is not None and plan.generated_at < latest_updated:
                continue
            # 迁移 22 段会删掉清洗层已不存在的路线工序行，任务身上的 process_operation_id
            # 随之悬空。这种方案不能复用：页面会显示没有工序的任务，readiness 也会报
            # "缺少织造任务"，看起来像资源不足，其实是引用断了。让它重新算一轮。
            if int(row["dangling_operation_count"] or 0) > 0:
                continue
            plans = await cls.list_plans(session, tenant_id, plan_id=plan.id)
            return plans[0] if plans else None
        return None

    @classmethod
    async def _unconfirmed_tail_batch_ids(
        cls,
        session: AsyncSession,
        tenant_id: str,
        batch_ids: set[int],
    ) -> set[int]:
        """找出「拆/合缸确认时未选定本轮生产」的尾量批次 id（协议 §4.1）。

        协议 §4.1：已确认的独立生产批次和有效合缸数量计入**已锁数**，未确认部分计入
        **未锁数**；不满足进入联动排产条件的链路不得进入“待排产”可选状态。
        页面把尾量选成「进入合缸候选池」(pool) 或「进入未排数」(unplanned) 时，
        确认快照会记下这个选择，而批次本身仍是 READY——所以生成链路必须显式把它按住，
        否则每轮排产都会让未确认的尾量单独占一条链路、一份染色时窗和一整套织轴钢筘。
        `production_batch/service.py:_build_scheme_snapshot` 计算已锁数时同样按
        `option in ("pool", "unplanned")` 只锁整缸量，这里必须与它同一口径。
        selection='independent'（保持尾量独立生产）是已确认的独立生产批次，照常建链。
        数量对不上的旧快照不算——那是页面重拆后的残留，不能继续扣住现有批次。
        """
        if not batch_ids:
            return set()
        rows = (
            await session.execute(
                text(
                    """
                    WITH latest_scheme AS (
                        SELECT DISTINCT ON (a.after_json ->> 'productionOrderNo')
                               a.after_json ->> 'productionOrderNo' AS order_no,
                               a.after_json AS snapshot
                        FROM public.xinlan_schedule_change_audit AS a
                        WHERE a.tenant_id = :tenant_id
                          AND a.change_type IN ('BATCH_SCHEME_CONFIRMED', 'BATCH_SCHEME_ROLLED_BACK')
                          AND a.after_json IS NOT NULL
                        ORDER BY a.after_json ->> 'productionOrderNo', a.operated_at DESC, a.id DESC
                    )
                    SELECT b.id
                    FROM latest_scheme scheme
                    CROSS JOIN LATERAL jsonb_array_elements(
                        COALESCE(scheme.snapshot -> 'tailBatches', '[]'::jsonb)
                    ) AS tail
                    JOIN public.xinlan_production_batch AS b
                      ON b.tenant_id = :tenant_id
                     AND b.batch_no = tail ->> 'no'
                    JOIN public.xinlan_production_order AS po
                      ON po.tenant_id = b.tenant_id AND po.id = b.production_order_id
                     AND po.production_order_no = scheme.order_no
                    WHERE scheme.snapshot ->> 'status' <> '已撤销'
                      AND scheme.snapshot ->> 'selection' IN ('pool', 'unplanned')
                      AND b.id = ANY(:batch_ids)
                      AND b.quantity = (tail ->> 'qty')::numeric
                    """
                ),
                {"tenant_id": tenant_id, "batch_ids": sorted(int(batch_id) for batch_id in batch_ids)},
            )
        ).scalars().all()
        return {int(batch_id) for batch_id in rows}

    @classmethod
    async def _resolve_merge_groups(
        cls,
        session: AsyncSession,
        tenant_id: str,
        batch_rows: list[dict],
        *,
        frozen_batch_ids: set[int] | None = None,
    ) -> tuple[list[dict], list[dict], dict[int, dict]]:
        """读取已确认合缸提案，解析成员尾量批次，返回(扩展后批次行, 合缸组, 批次->组映射)。

        规则：
        * 只处理 ACCEPTED/CONFIRMED 提案；
        * 每个成员按提案尾量精确匹配该订单最小批次号的就绪/待料/已排批次；
        * 成员必须同产品、各自路线都含有提案工序（染色），否则该组降级独立排产；
        * 一个批次只能属于一个合缸组，提案重叠时优先先创建的提案。
        """
        proposal_rows = (
            await session.execute(
                text(
                    """
                    SELECT p.id AS proposal_id, p.proposal_no, p.operation_id,
                           p.total_quantity,
                           i.production_order_id, i.quantity AS member_quantity
                    FROM public.xinlan_merge_proposal p
                    JOIN public.xinlan_merge_proposal_item i
                      ON i.merge_proposal_id = p.id AND i.tenant_id = p.tenant_id
                    WHERE p.tenant_id = :tenant_id
                      AND p.status IN ('ACCEPTED', 'CONFIRMED')
                    ORDER BY p.id, i.id
                    """
                ),
                {"tenant_id": tenant_id},
            )
        ).mappings().all()
        if not proposal_rows:
            return batch_rows, [], {}

        rows_by_order: dict[int, list[dict]] = {}
        for row in batch_rows:
            rows_by_order.setdefault(int(row["production_order_id"]), []).append(row)

        # 只让「与本轮排产范围有交集」的合缸方案参与本次生成。判断交集时必须
        # 保留整条提案的全部成员：当前订单只是触发本轮排产的入口，另一个订单
        # 的成员仍需要参与合缸匹配；不能先按成员订单过滤，否则 2 个成员的提案
        # 会被截成 1 个成员，随后被错误判定为无有效合缸组。
        scope_order_ids = set(rows_by_order.keys())
        scope_proposal_ids = {
            int(row["proposal_id"])
            for row in proposal_rows
            if int(row["production_order_id"]) in scope_order_ids
        }
        proposal_rows = [
            row for row in proposal_rows
            if int(row["proposal_id"]) in scope_proposal_ids
        ]
        if not proposal_rows:
            return batch_rows, [], {}

        # 补载尚未进入本次排产范围的合缸成员订单批次。
        # 注意：成员订单可能还有自己的整缸批次（如 600/1200），
        # 这些不属于合缸方案，不能被卷入本次生成；先载入候选，
        # 最终只把被合缸组选中的尾量批次加入 expanded_rows。
        known_order_ids = set(rows_by_order.keys())
        member_order_ids = {int(row["production_order_id"]) for row in proposal_rows}
        missing_order_ids = member_order_ids if frozen_batch_ids is not None else member_order_ids - known_order_ids
        extra_rows: list[dict] = []
        if missing_order_ids:
            member_batch_rows = (
                await session.execute(
                    text(
                        """
                        SELECT b.id, b.tenant_id, b.tenant_name, b.batch_no, b.route_id,
                               b.quantity, b.material_ready_at, b.status,
                               b.production_order_id,
                               sol.product_id, sol.color_code,
                               po.production_order_no,
                               po.planning_due_date::timestamp AT TIME ZONE 'Asia/Shanghai' AS due_at,
                               c.customer_level, COALESCE(so.priority_level, 0) AS priority_level,
                               COALESCE((
                                   SELECT SUM(GREATEST(req.shortage_qty - req.received_qty, 0))
                                   FROM public.xinlan_purchase_requirement AS req
                                   WHERE req.tenant_id = b.tenant_id
                                     AND req.batch_id = b.id
                               ), 0) AS material_shortage_qty
                        FROM public.xinlan_production_batch b
                        JOIN public.xinlan_production_order po
                          ON po.id = b.production_order_id AND po.tenant_id = b.tenant_id
                        JOIN public.xinlan_sales_order_line sol
                          ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
                        JOIN public.xinlan_sales_order so
                          ON so.tenant_id = sol.tenant_id AND so.id = sol.sales_order_id
                        LEFT JOIN public.xinlan_customer c
                          ON c.tenant_id = so.tenant_id AND c.id = so.customer_id
                        WHERE b.tenant_id = :tenant_id
                          AND b.production_order_id = ANY(:order_ids)
                          AND b.status = 'READY'
                        ORDER BY b.material_ready_at, b.id
                        """
                    ),
                    {"tenant_id": tenant_id, "order_ids": list(missing_order_ids)},
                )
            ).mappings().all()
            known_batch_ids = {row["id"] for row in batch_rows} | (frozen_batch_ids or set())
            for row in member_batch_rows:
                if row["id"] in known_batch_ids:
                    continue
                row = dict(row)
                rows_by_order.setdefault(int(row["production_order_id"]), []).append(row)
                extra_rows.append(row)

        # 校验成员工艺：各自路线必须都包含提案工序，且产品一致。
        proposals: dict[int, dict] = {}
        for row in proposal_rows:
            proposals.setdefault(int(row["proposal_id"]), {
                "proposal_no": row["proposal_no"],
                "operation_id": int(row["operation_id"]),
                "total_qty": Decimal(str(row["total_quantity"])),
                "items": [],
            })["items"].append(row)

        groups: list[dict] = []
        claimed_batch_ids: set[int] = set()
        for proposal_id, proposal in proposals.items():
            members = []
            valid = True
            product_id = None
            for item in proposal["items"]:
                order_id = int(item["production_order_id"])
                want_qty = Decimal(str(item["member_quantity"]))
                candidates = [
                    row for row in rows_by_order.get(order_id, [])
                    if Decimal(str(row["quantity"])) == want_qty
                ]
                if not candidates:
                    valid = False
                    break
                chosen = min(candidates, key=lambda r: int(r["id"]))
                if chosen["id"] in claimed_batch_ids:
                    valid = False
                    break
                if product_id is None:
                    product_id = int(chosen["product_id"])
                elif int(chosen["product_id"]) != product_id:
                    valid = False
                    break
                members.append(chosen)
            if not valid or not members:
                continue
            route_ids = {int(member["route_id"]) for member in members}
            operation_rows = (
                await session.execute(
                    select(ProcessOperationModel).where(
                        ProcessOperationModel.tenant_id == tenant_id,
                        ProcessOperationModel.route_id.in_(route_ids),
                        ProcessOperationModel.status == "ACTIVE",
                    )
                )
            ).scalars().all()
            ops_by_route: dict[int, set[int]] = {}
            for operation in operation_rows:
                ops_by_route.setdefault(int(operation.route_id), set()).add(int(operation.operation_id))
            if any(proposal["operation_id"] not in ops_by_route.get(int(member["route_id"]), set()) for member in members):
                continue
            matched_total = sum((Decimal(str(member["quantity"])) for member in members), Decimal("0"))
            if matched_total != proposal["total_qty"]:
                continue
            group = {
                "proposal_id": proposal_id,
                "proposal_no": proposal["proposal_no"],
                "operation_id": proposal["operation_id"],
                "total_qty": proposal["total_qty"],
                "members": [{"batch": member} for member in members],
            }
            groups.append(group)
            claimed_batch_ids.update(int(member["id"]) for member in members)

        group_by_batch: dict[int, dict] = {}
        for group in groups:
            for member in group["members"]:
                group_by_batch[int(member["batch"]["id"])] = group

        # 仅把合缸组选中的成员尾量批次并入排产范围；
        # 成员订单的其他整缸批次保留在各自订单方案中，不受影响。
        chosen_extra_ids = {
            int(member["batch"]["id"])
            for group in groups
            for member in group["members"]
        } - {int(row["id"]) for row in batch_rows}
        expanded_rows = list(batch_rows) + [
            row for row in extra_rows if int(row["id"]) in chosen_extra_ids
        ]
        return expanded_rows, groups, group_by_batch

    @classmethod
    async def _fix_batch_yarns(
        cls,
        session: AsyncSession,
        tenant_id: str,
        batch_ids: set[int],
        now: datetime,
        operator_id: int | None,
    ) -> None:
        """首次生成链路时保存订单工艺卡原纱快照，已有快照永不被当前 BOM 覆盖。"""
        if not batch_ids:
            return
        rows = (
            await session.execute(
                text(
                    """
                    SELECT b.id, b.selected_yarns,
                           sol.line_no, sol.quantity AS sales_order_line_quantity,
                           so.sales_order_no,
                           card.production_quantity, card.warp_yarns, card.weft_yarns
                    FROM public.xinlan_production_batch b
                    JOIN public.xinlan_production_order po
                      ON po.tenant_id = b.tenant_id AND po.id = b.production_order_id
                    JOIN public.xinlan_sales_order_line sol
                      ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
                    JOIN public.xinlan_sales_order so
                      ON so.tenant_id = sol.tenant_id AND so.id = sol.sales_order_id
                    LEFT JOIN public.xinlan_product p
                      ON p.tenant_id = sol.tenant_id AND p.id = sol.product_id
                    LEFT JOIN LATERAL (
                        SELECT oo.production_quantity, oo.order_product_no,
                               oo.production_product_no, oo.warp_yarns, oo.weft_yarns
                        FROM public.xinlan_original_order oo
                        WHERE oo.tenant_id = po.tenant_id
                          AND oo.order_no = so.sales_order_no
                          AND oo.source_detail_key = sol.source_detail_key
                          AND (
                              upper(trim(COALESCE(oo.production_product_no,
                                                      oo.order_product_no)))
                                 = upper(trim(p.product_code))
                          )
                        ORDER BY (oo.seq_no = sol.line_no) DESC NULLS LAST,
                                 oo.seq_no NULLS LAST, oo.id
                        LIMIT 1
                    ) card ON TRUE
                    WHERE b.tenant_id = :tenant_id AND b.id = ANY(:batch_ids)
                    """
                ),
                {"tenant_id": tenant_id, "batch_ids": sorted(batch_ids)},
            )
        ).mappings().all()
        codes = sorted(
            {
                cls._yarn_material_code(item)
                for row in rows
                for value in (row.get("warp_yarns"), row.get("weft_yarns"))
                for item in cls._json_array(value)
                if cls._yarn_material_code(item)
            }
        )
        material_by_code: dict[str, int] = {}
        if codes:
            material_by_code = {
                str(row["material_code"]).strip().casefold(): int(row["id"])
                for row in (
                    await session.execute(
                        text(
                            """
                            SELECT id, material_code
                            FROM public.xinlan_material
                            WHERE tenant_id = :tenant_id
                              AND lower(trim(material_code)) = ANY(CAST(:codes AS text[]))
                            """
                        ),
                        {"tenant_id": tenant_id, "codes": [code.casefold() for code in codes]},
                    )
                ).mappings().all()
            }
        for row in rows:
            if row.get("selected_yarns"):
                continue
            source_quantity = row.get("production_quantity") or row.get("sales_order_line_quantity")
            selected: list[dict] = []
            for role, value in (("WARP", row.get("warp_yarns")), ("WEFT", row.get("weft_yarns"))):
                for position, item in enumerate(cls._json_array(value), start=1):
                    snapshot = {"role": role, "position": position, **item}
                    code = cls._yarn_material_code(snapshot)
                    if code:
                        snapshot["material_id"] = material_by_code.get(code.casefold())
                    snapshot["source_quantity"] = source_quantity
                    selected.append(snapshot)
            if not selected:
                continue
            await session.execute(
                text(
                    """
                    UPDATE public.xinlan_production_batch
                    SET selected_yarns = CAST(:selected_yarns AS jsonb),
                        yarn_selection_fixed_at = COALESCE(yarn_selection_fixed_at, :now),
                        updated_time = :now,
                        updated_id = :operator_id,
                        version = COALESCE(version, 0) + 1
                    WHERE tenant_id = :tenant_id AND id = :batch_id
                      AND selected_yarns IS NULL
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "batch_id": int(row["id"]),
                    "selected_yarns": json.dumps(selected, ensure_ascii=False, default=_json_default),
                    "now": now,
                    "operator_id": operator_id,
                },
            )

    @staticmethod
    async def try_acquire_formal_schedule_lock(session: AsyncSession, tenant_id: str) -> None:
        if not await session.scalar(
            text("SELECT pg_try_advisory_xact_lock(hashtext(:key))"),
            {"key": f"formal-schedule:{tenant_id}"},
        ):
            raise CustomException(msg="当前有排产操作正在处理，请刷新后重试", status_code=409)

    @classmethod
    async def generate_plan(
        cls,
        session: AsyncSession,
        tenant_id: str,
        data: ScheduleGenerateSchema,
        operator_id: int | None,
        pending_unconfirmed_tail_ids: set[int] | None = None,
        pending_tail_decision_scope_ids: set[int] | None = None,
        allow_material_wait_batch_ids: set[int] | None = None,
        assume_machine_recovery: bool = False,
        schedule_from_due: bool = False,
        automatic_replan_workshops: dict[int, str | None] | None = None,
        automatic_replan_frozen_ids: set[int] | None = None,
    ) -> dict:
        """按批次顺序生成最小可用试排；生成即按台账口径预占设备、织轴与钢筘。

        pending_unconfirmed_tail_ids / pending_tail_decision_scope_ids 由拆合缸确认流程传入：
        本轮被确认订单的批次只认本轮尾量决策（协议 §4.1 未确认部分计入未锁数、不得生成链路），
        按住名单里的批次即使状态仍是 READY 也不建链，除非已被本轮合缸组认领。
        """
        automatic_replan = automatic_replan_workshops is not None
        requested_date = data.schedule_start_date
        selected_dye_workshop = None
        if data.dye_workshop_code:
            selected_dye_workshop = await session.scalar(
                select(WorkshopModel).where(
                    WorkshopModel.tenant_id == tenant_id,
                    WorkshopModel.workshop_code == data.dye_workshop_code,
                    WorkshopModel.workshop_name.in_(("片染车间", "片染二车间", "束染车间")),
                )
            )
            if selected_dye_workshop is None:
                raise CustomException(msg="染色适配车间不存在或不属于当前租户", status_code=400)
        # 在回收旧试排、固定原纱等写入之前校验日期，错误请求不能影响原方案。
        cls._requested_start_floor(requested_date, datetime.now(timezone.utc))
        # 拆合缸组合入口可能已持有批次行锁，避免等待正式排产锁形成反向等待。
        await cls.try_acquire_formal_schedule_lock(session, tenant_id)
        await cls._release_expired_machine_plan_reservations(session, tenant_id)
        # 多订单联合排产：一次请求覆盖全部选中订单，合缸成员扩展只做一次，
        # 避免按订单循环生成时共享批次（如合缸尾量）被排进多个方案。
        scope_order_nos = [no for no in (data.production_order_nos or []) if no]
        if not scope_order_nos and data.production_order_no:
            scope_order_nos = [data.production_order_no]
        scope_batch_ids = [int(batch_id) for batch_id in (data.batch_ids or []) if int(batch_id) > 0]
        material_wait_ids = sorted(set(scope_batch_ids) & (
            (allow_material_wait_batch_ids or set()) | set(automatic_replan_workshops or {})
        ))
        # 历史解锁只把任务改成 UNLOCKED，没有回收方案/批次状态（自动回收是 2026-10-27
        # 才补进 unlock_tasks 的）。这类方案仍是 CONFIRMED、批次停在 SCHEDULED，
        # 重新正式排产连 READY 批次都选不到，页面也会一直显示“已排产”。这里在选批次
        # 之前按解锁口径回收一次；已经没有任何锁定或执行任务，不影响真正在执行的方案。
        if not automatic_replan:
            await cls._release_unlocked_formal_state(session, tenant_id, scope_batch_ids, scope_order_nos)
        batch_rows = (
            await session.execute(
                text(
                    """
                    SELECT b.id, b.tenant_name, b.batch_no, b.route_id, b.quantity,
                           b.material_ready_at, b.status,
                           b.production_order_id,
                           po.production_order_no,
                           COALESCE((
                               SELECT SUM(GREATEST(req.shortage_qty - req.received_qty, 0))
                               FROM public.xinlan_purchase_requirement AS req
                               WHERE req.tenant_id = b.tenant_id
                                 AND req.batch_id = b.id
                           ), 0) AS material_shortage_qty,
                           sol.product_id,
                           sol.color_code,
                           po.planning_due_date::timestamp AT TIME ZONE 'Asia/Shanghai' AS due_at,
                           c.customer_level AS customer_level,
                           COALESCE(so.priority_level, 0) AS priority_level
                    FROM public.xinlan_production_batch AS b
                    JOIN public.xinlan_production_order AS po
                      ON po.tenant_id = b.tenant_id AND po.id = b.production_order_id
                    JOIN public.xinlan_sales_order_line AS sol
                      ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
                    JOIN public.xinlan_sales_order AS so
                      ON so.tenant_id = sol.tenant_id AND so.id = sol.sales_order_id
                    LEFT JOIN public.xinlan_customer AS c
                      ON c.tenant_id = so.tenant_id AND c.id = so.customer_id
                    WHERE b.tenant_id = :tenant_id
                      AND (b.status = 'READY' OR
                           (b.status = 'SCHEDULED' AND b.id = ANY(CAST(:replan_ids AS BIGINT[]))) OR
                           (b.status = 'MATERIAL_WAIT' AND b.id = ANY(CAST(:material_wait_ids AS BIGINT[]))))
                       AND (
                            (cardinality(CAST(:batch_ids AS BIGINT[])) > 0
                             AND b.id = ANY(CAST(:batch_ids AS BIGINT[])))
                            OR
                            (cardinality(CAST(:batch_ids AS BIGINT[])) = 0
                             AND (cardinality(CAST(:order_nos AS VARCHAR[])) = 0
                                  OR po.production_order_no = ANY(CAST(:order_nos AS VARCHAR[]))))
                       )
                    ORDER BY b.material_ready_at, b.id
                    """
                ),
                {"tenant_id": tenant_id, "order_nos": scope_order_nos, "batch_ids": scope_batch_ids,
                 "material_wait_ids": material_wait_ids, "replan_ids": sorted(automatic_replan_workshops or {})},
            )
        ).mappings().all()
        if not batch_rows:
            raise CustomException(msg="没有可生成链路的生产批次", status_code=400)
        # SQLAlchemy mapping rows are read-only. The scheduler adds workshop and
        # effective due-date fields to the same batch objects used by merge groups.
        batch_rows = [dict(row) for row in batch_rows]

        # 已确认合缸方案要求把多个订单的尾量批次排进同一条染色任务。
        # 这里把合缸成员订单的批次一并纳入本次排产范围，并构建合缸分组。
        batch_rows, merge_groups, merge_group_by_batch = await cls._resolve_merge_groups(
            session, tenant_id, batch_rows,
            **({"frozen_batch_ids": automatic_replan_frozen_ids or set()} if automatic_replan else {}),
        )
        workshop_codes_by_batch = {}
        workshops_by_code = {}
        if automatic_replan:
            from ..production_batch.production_stage import load_mes_order_facts

            added_order_ids = [
                int(row["production_order_id"]) for row in batch_rows if int(row["id"]) not in scope_batch_ids
            ]
            mes_facts = await load_mes_order_facts(session, tenant_id, added_order_ids)
            if any(facts["mes_withdraw_blocked"] for facts in mes_facts.values()):
                raise CustomException(msg="合缸关联订单已下发或正在下发 MES，不能自动重排", status_code=409)
            # A workshop selected in the confirmation form applies to that order.
            # Keep the saved choice for the other orders in the same solver run.
            old_choices = automatic_replan_workshops or {}
            for batch in batch_rows:
                choice = old_choices.get(batch["id"])
                if batch["id"] not in old_choices and batch["production_order_no"] == data.production_order_no:
                    choice = data.dye_workshop_code
                if choice:
                    workshop_codes_by_batch[batch["id"]] = choice
            for group in merge_groups:
                ids = [member["batch"]["id"] for member in group["members"]]
                choices = {workshop_codes_by_batch[batch_id] for batch_id in ids if batch_id in workshop_codes_by_batch}
                if len(choices) > 1:
                    raise CustomException(msg=f"合缸方案 {group['proposal_no']} 的成员指定了不同染色车间", status_code=409)
                if choices:
                    workshop_codes_by_batch.update(dict.fromkeys(ids, next(iter(choices))))
            codes = set(workshop_codes_by_batch.values())
            if codes:
                workshops = (await session.scalars(select(WorkshopModel).where(
                    WorkshopModel.tenant_id == tenant_id,
                    WorkshopModel.workshop_code.in_(codes),
                ))).all()
                workshops_by_code = {row.workshop_code: row for row in workshops}
                if codes - workshops_by_code.keys():
                    raise CustomException(msg="联合排产包含已经失效的染色车间选择", status_code=409)
            for batch in batch_rows:
                workshop = workshops_by_code.get(workshop_codes_by_batch.get(batch["id"]))
                if workshop:
                    batch["dye_workshop_id_for_schedule"] = workshop.id
        operational_rules = await get_json_param(
            "xinlan_operational_rules", session, tenant_id=tenant_id,
        )
        merge_due_anchor = _merge_due_anchor(operational_rules)
        merge_effective_due_by_batch: dict[int, datetime] = {}
        for group in merge_groups:
            member_dues = [
                member["batch"].get("due_at")
                for member in group["members"]
                if member["batch"].get("due_at")
            ]
            if len(member_dues) != len(group["members"]):
                continue
            effective_due = (max if merge_due_anchor == "latest" else min)(member_dues)
            for member in group["members"]:
                batch = member["batch"]
                batch["schedule_due_at"] = effective_due
                merge_effective_due_by_batch[int(batch["id"])] = effective_due
        # 协议 §4.1：拆/合缸确认里选了「进入合缸候选池」或「进入未排数」的尾量属未确认部分，
        # 计入未锁数，不得生成排产链路（口径见 _unconfirmed_tail_batch_ids）。
        # 已被本轮合缸组认领的尾量必须留下，否则「确认合缸」会静默失效、缸内成员各排一缸。
        unconfirmed_tail_ids = await cls._unconfirmed_tail_batch_ids(
            session, tenant_id, {int(row["id"]) for row in batch_rows},
        )
        # 确认快照是「先建链路、后写审计」，只读上一条快照两头都会错：第一次入池照样成链、
        # 改回独立生产又被上一条 pool 快照误按住。所以本轮被确认订单的全部批次只认本轮决策，
        # 这些批次的快照判定作废；范围外批次（联合排产里的其他订单）仍按各自快照判。
        unconfirmed_tail_ids -= {
            int(batch_id) for batch_id in (pending_tail_decision_scope_ids or set())
        }
        unconfirmed_tail_ids |= {
            int(batch_id) for batch_id in (pending_unconfirmed_tail_ids or set())
        }
        if unconfirmed_tail_ids:
            batch_rows = [
                row for row in batch_rows
                if int(row["id"]) not in unconfirmed_tail_ids
                or int(row["id"]) in merge_group_by_batch
            ]
            if not batch_rows:
                raise CustomException(
                    msg="本次排产范围内没有已确认进入本轮生产的批次："
                    "尾量都选择了「进入合缸候选池 / 进入未排数」，正在等待合缸配缸。"
                    "请先完成合缸配对，或把尾量改选「保持尾量独立生产」后再生成链路",
                    status_code=400,
                )
        invalid_batch_nos = [
            row["batch_no"] for row in batch_rows
            if row["quantity"] is None
            or not Decimal(str(row["quantity"])).is_finite()
            or row["quantity"] <= 0
        ]
        if invalid_batch_nos:
            raise CustomException(
                msg=f"批次数量必须为正数，请核对生产批次：{'、'.join(invalid_batch_nos)}", status_code=400,
            )
        resolved_batch_ids = {int(row["id"]) for row in batch_rows}
        if automatic_replan:
            from .automatic_scope import lock_automatic_replan_scope

            if resolved_batch_ids & (automatic_replan_frozen_ids or set()):
                raise CustomException(msg="联合排产范围包含已下发或执行的批次", status_code=409)
            await lock_automatic_replan_scope(
                session, tenant_id, resolved_batch_ids, {
                    frozenset(int(member["batch"]["id"]) for member in group["members"])
                    for group in merge_groups
                },
            )
        await cls._fix_batch_yarns(session, tenant_id, resolved_batch_ids, datetime.now(timezone.utc), operator_id)
        # 重排会作废旧方案；这些旧方案身上的"已确认建链"审计必须转到新方案，
        # 否则总览（只认该审计）会突然丢掉这条链路，页面表现为"链路又没了"。
        superseded_plan_ids: list[int] = []

        # 清扫「与本次排产范围有交集」的游离 TRIAL 方案，再检查复用——否则脏 TRIAL
        # 会永远被复用短路，后续 generate/CP-SAT 永远跑不到。CONFIRMED 方案锁了资源，
        # 绝不动。
        # 注意：这里**不能**按租户无条件清扫所有 TRIAL。原来的全租户清扫会让
        # “先生成多条链路、再逐条正式排产”变得不可能——每生成一条都会把上一条
        # 还没确认的方案作废掉。只有覆盖到本次批次的旧 TRIAL 才该被替换。
        stale_trial_ids = (
            await session.execute(
                text(
                    """
                    SELECT DISTINCT p.id
                    FROM public.xinlan_schedule_plan AS p
                    JOIN public.xinlan_schedule_task AS t
                      ON t.tenant_id = p.tenant_id AND t.plan_id = p.id
                    WHERE p.tenant_id = :tenant_id
                      AND p.status = 'TRIAL'
                      AND t.status NOT IN ('CANCELLED', 'CANCELED')
                      AND (t.batch_id = ANY(:resolved_batch_ids) OR EXISTS (
                          SELECT 1 FROM public.xinlan_schedule_task_batch tb
                          WHERE tb.tenant_id = t.tenant_id AND tb.task_id = t.id
                            AND tb.batch_id = ANY(:resolved_batch_ids)
                      ))
                      /* 只有方案全部属于本轮范围时才能整案清扫。
                       * 混有 P02/P03 等未选批次时，必须保留这些批次的链路。 */
                      AND NOT EXISTS (
                          SELECT 1
                          FROM public.xinlan_schedule_task AS keep_t
                          WHERE keep_t.tenant_id = p.tenant_id
                            AND keep_t.plan_id = p.id
                            AND keep_t.status NOT IN ('CANCELLED', 'CANCELED')
                            AND (NOT (keep_t.batch_id = ANY(:resolved_batch_ids)) OR EXISTS (
                                SELECT 1 FROM public.xinlan_schedule_task_batch keep_tb
                                WHERE keep_tb.tenant_id = keep_t.tenant_id AND keep_tb.task_id = keep_t.id
                                  AND NOT (keep_tb.batch_id = ANY(:resolved_batch_ids))
                            ))
                      )
                    """
                ),
                {"tenant_id": tenant_id, "resolved_batch_ids": sorted(resolved_batch_ids)},
            )
        ).scalars().all()
        superseded_plan_ids.extend(int(plan_id) for plan_id in stale_trial_ids)
        stale_task_ids: list[int] = []
        if stale_trial_ids:
            stale_task_ids = [
                int(task_id)
                for task_id in (
                    await session.execute(
                        text(
                            "SELECT id FROM public.xinlan_schedule_task "
                            "WHERE tenant_id = :tenant_id AND plan_id = ANY(:plan_ids)"
                        ),
                        {"tenant_id": tenant_id, "plan_ids": stale_trial_ids},
                    )
                ).scalars().all()
            ]
            await session.execute(
                text(
                    "UPDATE public.xinlan_resource_reservation "
                    "SET status = 'RELEASED' "
                    "WHERE tenant_id = :tenant_id AND status = 'HELD' AND task_id IN ("
                    "  SELECT id FROM public.xinlan_schedule_task WHERE plan_id = ANY(:plan_ids)"
                    ")"
                ),
                {"tenant_id": tenant_id, "plan_ids": stale_trial_ids},
            )
            await session.execute(
                text(
                    "DELETE FROM public.xinlan_schedule_task_batch "
                    "WHERE tenant_id = :tenant_id AND task_id IN ("
                    "  SELECT id FROM public.xinlan_schedule_task WHERE plan_id = ANY(:plan_ids)"
                    ")"
                ),
                {"tenant_id": tenant_id, "plan_ids": stale_trial_ids},
            )
            await session.execute(
                text(
                    "UPDATE public.xinlan_schedule_task "
                    "SET status = 'CANCELLED', lock_state = 'UNLOCKED', updated_time = CURRENT_TIMESTAMP "
                    "WHERE tenant_id = :tenant_id AND plan_id = ANY(:plan_ids)"
                ),
                {"tenant_id": tenant_id, "plan_ids": stale_trial_ids},
            )
            await cls._release_task_resources(
                session, tenant_id, stale_task_ids, datetime.now(timezone.utc)
            )
            await session.execute(
                text(
                    "UPDATE public.xinlan_schedule_plan "
                    "SET status = 'CANCELLED', updated_time = CURRENT_TIMESTAMP "
                    "WHERE tenant_id = :tenant_id AND id = ANY(:plan_ids)"
                ),
                {"tenant_id": tenant_id, "plan_ids": stale_trial_ids},
            )
            print(f"[schedule] 清扫 {len(stale_trial_ids)} 个游离 TRIAL 方案")

        # 清扫后再检查复用——此时游离 TRIAL 已清除，只有真正覆盖且有价值的
        # CONFIRMED 方案才可能命中复用。
        reusable_plan = None if automatic_replan else await cls._find_reusable_plan(session, tenant_id, resolved_batch_ids)
        if reusable_plan is not None and requested_date is not None:
            reused_summary = reusable_plan.get("summary") or {}
            if (reused_summary.get("schedule_start_date") != requested_date.isoformat()
                    or reused_summary.get("schedule_start_basis") != "PRODUCTION"):
                reusable_plan = None
        if reusable_plan is not None:
            print(f"[schedule] 复用已有方案 {reusable_plan.get('plan_no')} (id={reusable_plan.get('id')}), "
                  f"批次={sorted(resolved_batch_ids)}, 跳过 CP-SAT")
            return reusable_plan

        # 重新排产前先释放相关订单（含合缸成员订单）已有方案的资源预占并撤销旧方案，
        # 避免旧方案的设备预占导致新排产候选产线全部不可用。
        if resolved_batch_ids:
            existing_plan_ids = (
                await session.execute(
                    text(
                        """
                        SELECT DISTINCT p.id
                        FROM public.xinlan_schedule_plan AS p
                        JOIN public.xinlan_schedule_task AS t ON t.tenant_id = p.tenant_id AND t.plan_id = p.id
                        WHERE p.tenant_id = :tenant_id
                          AND p.status IN ('TRIAL', 'CONFIRMED')
                          AND t.status NOT IN ('CANCELLED', 'CANCELED')
                          AND (t.batch_id = ANY(:resolved_batch_ids) OR EXISTS (
                              SELECT 1 FROM public.xinlan_schedule_task_batch tb
                              WHERE tb.tenant_id = t.tenant_id AND tb.task_id = t.id
                                AND tb.batch_id = ANY(:resolved_batch_ids)
                          ))
                        """
                    ),
                    {"tenant_id": tenant_id, "resolved_batch_ids": sorted(resolved_batch_ids)},
                )
            ).scalars().all()
            if existing_plan_ids:
                # 按 M:N 覆盖的批次集合把旧方案分两类：
                # 1) 覆盖批次全部在本次重排范围内 → 整方案作废；
                # 2) 还含范围外批次（如合缸成员订单自己的 600/1200 整缸批次）
                #    → 只摘除落在范围内的任务，保留其余任务与方案，避免误删。
                coverage_rows = (
                    await session.execute(
                        text(
                            """
                            SELECT t.plan_id, ARRAY_AGG(DISTINCT tb.batch_id) AS batch_ids
                            FROM public.xinlan_schedule_task AS t
                            JOIN LATERAL (
                                SELECT t.batch_id WHERE t.batch_id IS NOT NULL
                                UNION
                                SELECT link.batch_id FROM public.xinlan_schedule_task_batch link
                                WHERE link.tenant_id = t.tenant_id AND link.task_id = t.id
                            ) tb ON true
                            WHERE t.tenant_id = :tenant_id
                              AND t.plan_id = ANY(:plan_ids)
                              AND t.status NOT IN ('CANCELLED', 'CANCELED')
                            GROUP BY t.plan_id
                            """
                        ),
                        {"tenant_id": tenant_id, "plan_ids": existing_plan_ids},
                    )
                ).mappings().all()
                full_cancel_plan_ids: list[int] = []
                partial_cancel_plan_ids: list[int] = []
                partial_cancel_task_ids: list[int] = []
                for coverage in coverage_rows:
                    linked = {int(batch_id) for batch_id in (coverage["batch_ids"] or [])}
                    plan_id = int(coverage["plan_id"])
                    if linked <= resolved_batch_ids:
                        full_cancel_plan_ids.append(plan_id)
                        continue
                    in_scope_task_ids = (
                        await session.execute(
                            text(
                                """
                                SELECT t.id
                                FROM public.xinlan_schedule_task AS t
                                WHERE t.tenant_id = :tenant_id
                                  AND t.plan_id = :plan_id
                                  AND t.status NOT IN ('CANCELLED', 'CANCELED')
                                  AND (t.batch_id = ANY(:resolved) OR EXISTS (
                                      SELECT 1 FROM public.xinlan_schedule_task_batch tb
                                      WHERE tb.tenant_id = t.tenant_id AND tb.task_id = t.id
                                        AND tb.batch_id = ANY(:resolved)
                                  ))
                                  AND (t.batch_id IS NULL OR t.batch_id = ANY(:resolved))
                                  AND NOT EXISTS (
                                      SELECT 1 FROM public.xinlan_schedule_task_batch tb
                                      WHERE tb.tenant_id = t.tenant_id AND tb.task_id = t.id
                                        AND NOT (tb.batch_id = ANY(:resolved))
                                  )
                                """
                            ),
                            {
                                "tenant_id": tenant_id,
                                "plan_id": plan_id,
                                "resolved": list(resolved_batch_ids),
                            },
                        )
                    ).scalars().all()
                    if in_scope_task_ids:
                        partial_cancel_plan_ids.append(plan_id)
                    partial_cancel_task_ids.extend(int(task_id) for task_id in in_scope_task_ids)
                # 部分取消的方案虽然还留着范围外任务，但它原本的"已确认建链"审计
                # 描述的方案已被本次重排拆开；不把审计跟到新方案，新方案不会出现在
                # 总览里，被拆出去的那部分批次在页面上就凭空消失。
                superseded_plan_ids.extend(full_cancel_plan_ids)
                superseded_plan_ids.extend(partial_cancel_plan_ids)
                full_cancel_task_ids = (
                    await session.execute(
                        select(ScheduleTaskModel.id).where(
                            ScheduleTaskModel.tenant_id == tenant_id,
                            ScheduleTaskModel.plan_id.in_(full_cancel_plan_ids),
                        )
                    )
                ).scalars().all() if full_cancel_plan_ids else []
                obsolete_task_ids = [
                    int(task_id) for task_id in (*full_cancel_task_ids, *partial_cancel_task_ids)
                ]
                if obsolete_task_ids:
                    # 取消任务会删除 task_batch 关联，批次号必须在删除前取好；
                    # 否则后面按关联反查为空，批次永远退不回 READY。
                    obsolete_batch_ids = [
                        int(batch_id)
                        for batch_id in (
                            await session.execute(
                                text(
                                    """
                                    SELECT DISTINCT batch_id
                                    FROM public.xinlan_schedule_task_batch
                                    WHERE tenant_id = :tenant_id AND task_id = ANY(:task_ids)
                                    UNION
                                    SELECT DISTINCT batch_id
                                    FROM public.xinlan_schedule_task
                                    WHERE tenant_id = :tenant_id
                                      AND id = ANY(:task_ids)
                                      AND batch_id IS NOT NULL
                                    """
                                ),
                                {"tenant_id": tenant_id, "task_ids": obsolete_task_ids},
                            )
                        ).scalars().all()
                        if batch_id is not None
                    ]
                    await session.execute(
                        delete(ScheduleResourceReservationModel).where(
                            ScheduleResourceReservationModel.tenant_id == tenant_id,
                            ScheduleResourceReservationModel.task_id.in_(obsolete_task_ids),
                        )
                    )
                    await session.execute(
                        delete(ScheduleTaskBatchModel).where(
                            ScheduleTaskBatchModel.tenant_id == tenant_id,
                            ScheduleTaskBatchModel.task_id.in_(obsolete_task_ids),
                        )
                    )
                    await session.execute(
                        update(ScheduleTaskModel)
                        .where(
                            ScheduleTaskModel.tenant_id == tenant_id,
                            ScheduleTaskModel.id.in_(obsolete_task_ids),
                        )
                        .values(status="CANCELLED", lock_state="UNLOCKED", updated_time=datetime.now(timezone.utc))
                    )
                    await cls._release_task_resources(
                        session, tenant_id, [int(task_id) for task_id in obsolete_task_ids],
                        datetime.now(timezone.utc),
                    )
                    # 任务已全部取消，按“是否还有存活任务”回退批次；
                    # 仍在别的方案里有锁定/执行任务的批次不会被退回。
                    await cls._revert_batches_without_live_tasks(
                        session, tenant_id, obsolete_batch_ids,
                    )
                if full_cancel_plan_ids:
                    await session.execute(
                        update(SchedulePlanModel)
                        .where(
                            SchedulePlanModel.tenant_id == tenant_id,
                            SchedulePlanModel.id.in_(full_cancel_plan_ids),
                        )
                        .values(status="CANCELLED", updated_time=datetime.now(timezone.utc))
                    )

        machine_statuses = ("AVAILABLE",)
        if assume_machine_recovery:
            machine_statuses += ("FAULT", "STOPPED", "STOP", "MAINTENANCE")
        machines = (
            await session.scalars(
                select(MachineModel)
                .where(MachineModel.tenant_id == tenant_id, MachineModel.status.in_(machine_statuses))
                .order_by(MachineModel.priority_no, MachineModel.id)
            )
        ).all()
        if not machines:
            raise CustomException(msg="没有可用设备，无法生成试排方案", status_code=400)

        task_windows = (
            await session.scalars(
                select(ScheduleTaskModel).where(
                    ScheduleTaskModel.tenant_id == tenant_id,
                    or_(ScheduleTaskModel.lock_state == "LOCKED",
                        ScheduleTaskModel.status.in_(("RUNNING", "IN_PROGRESS")),
                        and_(ScheduleTaskModel.machine_id.in_([m.id for m in machines if cls._is_dye_machine(m)]),
                             cls._active_dye_occupancy(tenant_id))),
                    ScheduleTaskModel.status.notin_(("CANCELLED", "CANCELED")),
                    ScheduleTaskModel.plan_id.in_(select(SchedulePlanModel.id).where(
                        SchedulePlanModel.tenant_id == tenant_id,
                        SchedulePlanModel.status.notin_(("CANCELLED", "CANCELED")))),
                )
            )
        ).all()
        dye_gap_minutes = dye_changeover_minutes(operational_rules)
        dye_machine_ids = {machine.id for machine in machines if cls._is_dye_machine(machine)}
        fixed_colors = await cls._dye_colors_by_task(
            session, tenant_id, [task for task in task_windows if task.machine_id in dye_machine_ids],
        ) if dye_gap_minutes else {}
        batch_colors = await cls._dye_colors_by_batch(
            session, tenant_id, [batch["id"] for batch in batch_rows],
        ) if dye_gap_minutes and dye_machine_ids else {}
        for task in task_windows:
            task._dye_colors = fixed_colors.get(task.id, frozenset())
        reservations = (
            await session.scalars(cls._active_held_reservations(tenant_id))
        ).all()
        calendars = (
            await session.scalars(
                select(ResourceCalendarModel).where(
                    ResourceCalendarModel.tenant_id == tenant_id,
                    ResourceCalendarModel.resource_type == "MACHINE",
                )
            )
        ).all()
        shift_template_rows = (await session.scalars(
            select(ShiftTemplateModel).where(
                ShiftTemplateModel.tenant_id == tenant_id,
                ShiftTemplateModel.active.is_(True),
            )
        )).all()
        shift_templates = {
            int(row.id): {"shifts": row.shifts or [], "template_code": row.template_code}
            for row in shift_template_rows
        }
        # 顺序回退和冲突检查只把例外日历当作阻断；WORK 日历仅用于 CP-SAT
        # 生成可生产班次区间。
        exception_calendars = [
            row for row in calendars
            if str(row.calendar_type or "").upper() in {"MAINTENANCE", "STOP", "HOLIDAY"}
        ]
        operations_by_route: dict[int, list[ProcessOperationModel]] = {}
        for batch in batch_rows:
            operations_by_route[batch["route_id"]] = (
                await session.scalars(
                    select(ProcessOperationModel).where(
                        ProcessOperationModel.tenant_id == tenant_id,
                        ProcessOperationModel.route_id == batch["route_id"],
                        ProcessOperationModel.status == "ACTIVE",
                    ).order_by(ProcessOperationModel.seq_no, ProcessOperationModel.id)
                )
            ).all()
        operations_by_route = await cls._drop_unscheduled_operations(
            session, tenant_id, operations_by_route
        )
        operation_definitions = {
            int(row.id): row
            for row in (
                await session.scalars(
                    select(OperationModel).where(
                        OperationModel.tenant_id == tenant_id,
                        OperationModel.id.in_({
                            int(operation.operation_id)
                            for operations in operations_by_route.values()
                            for operation in operations
                        }),
                    )
                )
            ).all()
        }
        dye_operation_ids = {
            operation_id
            for operation_id, operation in operation_definitions.items()
            if "染" in f"{operation.operation_name or ''} {operation.operation_category or ''}"
            or "DYE" in f"{operation.operation_code or ''} {operation.operation_category or ''}".upper()
        }
        production_rates = await cls._load_production_rates(
            session, tenant_id,
            {op_id: (op.operation_code, op.operation_name) for op_id, op in operation_definitions.items()},
            [batch["product_id"] for batch in batch_rows],
            batch_rows=batch_rows,
        )
        # 设备能力按面料类别维护：订单产品自身没有历史映射时，同类产品的映射就是
        # 它的候选设备来源，因此这里按类别展开产品范围再读映射。
        mapping_scope = await cls._load_mapping_scope(
            session, tenant_id, [row["product_id"] for row in batch_rows],
        )
        scope_product_ids = {
            product_id
            for product_ids in mapping_scope.values()
            for product_id in product_ids
        }
        mappings = (
            await session.scalars(
                select(ProductResourceMappingModel).where(
                    ProductResourceMappingModel.tenant_id == tenant_id,
                    ProductResourceMappingModel.status == "ACTIVE",
                    ProductResourceMappingModel.product_id.in_(scope_product_ids),
                    ProductResourceMappingModel.operation_id.in_(
                        {
                            int(operation.operation_id)
                            for operations in operations_by_route.values()
                            for operation in operations
                        }
                    ),
                )
            )
        ).all()
        precedence_rows = (
            await session.scalars(
                select(ProcessOperationPrecedenceModel).where(
                    ProcessOperationPrecedenceModel.tenant_id == tenant_id,
                    ProcessOperationPrecedenceModel.route_id.in_(operations_by_route.keys()),
                )
            )
        ).all()
        now = datetime.now(timezone.utc)
        # 顺序回退与合缸排产和 CP-SAT 共用设备工时口径。
        policy_config = operational_rules.get("policy") or {}
        if schedule_from_due or requested_date is not None:
            policy_config = {**policy_config, "general": {
                **(policy_config.get("general") or {}),
                "placementAnchor": "asap" if requested_date is not None else "due",
            }}
        planning_params = cls._planning_objective_params(policy_config)
        placement_anchor = planning_params["placement_anchor"]
        if requested_date is not None:
            placement_anchor = "asap"
        start_floor = cls._requested_start_floor(requested_date, now)
        # 候选设备和 CP-SAT 使用同一排产视界；映射本身不等于真实可排资源。
        epoch, horizon = planning_calendar_range(
            batch_rows, start_floor, anchor=placement_anchor, allow_past=False,
        )

        def _has_real_capacity_and_calendar(machine, operation, operation_mappings, owner_product_id,
                                            owner_batch_id=None) -> bool:
            """正式候选须有对应工序的产能依据和工作日历。"""
            if production_rates is not None and operation.operation_id in production_rates.operation_labels:
                has_capacity = production_rates.allows(
                    operation.operation_id, owner_product_id, machine.machine_code,
                    batch_id=owner_batch_id,
                    workshop_name=production_rates.workshop_names.get(getattr(machine, "workshop_id", None)),
                )
            else:
                has_capacity = cls._minimum_continuous_capacity(
                    machine, operation_mappings, owner_product_id,
                ) > 0
            if not has_capacity:
                return False
            return machine.machine_code in work_calendar_machine_codes

        def _batch_dye_workshop(batch):
            if automatic_replan:
                return workshops_by_code.get(workshop_codes_by_batch.get(batch["id"]))
            return selected_dye_workshop

        def _matches_selected_dye_workshop(machine, operation: ProcessOperationModel, batch) -> bool:
            workshop = _batch_dye_workshop(batch)
            if workshop is None or int(operation.operation_id) not in dye_operation_ids:
                return True
            return int(machine.workshop_id or 0) == int(workshop.id)

        # 当前请求只把所选批次涉及的兼容设备送入求解器。此前这里把租户下
        # 所有 AVAILABLE 设备、全部锁定任务和全部设备日历交给 CP-SAT，
        # 设备越多，候选变量和时间区间越多，页面就越容易长时间无响应。
        # 没有任何能力映射时保留全量设备，让后续校验继续返回“缺少能力映射”
        # 的业务原因，不改变原有阻断口径。
        # Cache the unfiltered resource facts before narrowing the solver's inputs.
        # Later diagnostics must see mapped machines that lack a rate/calendar too.
        diagnostic_machines = tuple(machines)
        work_calendar_machine_codes = _work_calendar_machine_codes(calendars, epoch, horizon)
        selected_machine_ids: set[int] = set()
        for batch in batch_rows:
            batch_workshop = _batch_dye_workshop(batch)
            for operation in operations_by_route.get(batch["route_id"], []):
                operation_mappings = cls._scoped_mappings(
                    mappings,
                    batch["product_id"],
                    operation.operation_id,
                    mapping_scope.get(batch["product_id"]),
                )
                operation_candidates = [
                    machine
                    for machine in machines
                    if cls._machine_matches_operation(
                        machine, operation, operation_mappings,
                        owner_product_id=batch["product_id"],
                    )
                    and _matches_selected_dye_workshop(machine, operation, batch)
                    and _has_real_capacity_and_calendar(
                        machine, operation, operation_mappings, batch["product_id"], batch["id"]
                    )
                ]
                if (
                    batch_workshop is not None
                    and int(operation.operation_id) in dye_operation_ids
                    and not operation_candidates
                ):
                    mapped = [
                        machine for machine in diagnostic_machines
                        if cls._machine_matches_operation(
                            machine, operation, operation_mappings,
                            owner_product_id=batch["product_id"],
                        )
                    ]
                    any_workshop_candidates = [
                        machine for machine in mapped
                        if _has_real_capacity_and_calendar(
                            machine, operation, operation_mappings,
                            batch["product_id"], batch["id"],
                        )
                    ]
                    label = production_rates.operation_labels.get(operation.operation_id, "染色") if production_rates else "染色"
                    usable_workshops = await _dye_workshop_options_for_machines(
                        session, tenant_id, any_workshop_candidates, label,
                    )
                    selected_mapped = [
                        machine for machine in mapped
                        if int(machine.workshop_id or 0) == int(batch_workshop.id)
                    ]
                    missing_rate_machines = [
                        machine for machine in selected_mapped
                        if production_rates is not None
                        and operation.operation_id in production_rates.operation_labels
                        and not production_rates.allows(
                            operation.operation_id, batch["product_id"], machine.machine_code,
                            batch_id=batch["id"],
                            workshop_name=production_rates.workshop_names.get(machine.workshop_id),
                        )
                    ]
                    diagnostics = _resource_failure_diagnostics(
                        label=label, product_id=batch["product_id"],
                        route_id=batch["route_id"], operation_id=operation.operation_id,
                        has_mapping=bool(operation_mappings),
                        has_mapped_machine=bool(selected_mapped),
                        missing_rate=bool(missing_rate_machines),
                        missing_calendar_machine_codes=[
                            machine.machine_code for machine in selected_mapped
                            if machine.machine_code not in work_calendar_machine_codes
                        ],
                        rate_code="MISSING_OPERATION_RATE",
                        rate_detail=(production_rates.missing_reason(operation.operation_id)
                                     if production_rates and operation.operation_id in production_rates.operation_labels
                                     else "映射设备未通过染色工艺能力筛选"),
                        rate_machine_codes=[machine.machine_code for machine in missing_rate_machines],
                    )
                    if usable_workshops:
                        diagnostics = [{
                            "code": "DYE_WORKSHOP_NO_ELIGIBLE_MACHINE",
                            "detail": f"{batch_workshop.workshop_name}没有符合条件的染色设备",
                            "entity": {"type": "dye_workshop", "selected_workshop_code": batch_workshop.workshop_code},
                            "action": "SWITCH_DYE_WORKSHOP",
                            "available_workshops": usable_workshops,
                        }]
                    details = "；".join(item["detail"] for item in diagnostics)
                    raise CustomException(
                        msg=details,
                        status_code=400,
                        data={"reason_code": "SCHEDULING_RESOURCE_FAILURE", "diagnostics": diagnostics},
                    )
                selected_machine_ids.update(machine.id for machine in operation_candidates)
        if selected_machine_ids:
            machines = [machine for machine in machines if machine.id in selected_machine_ids]
            selected_machine_codes = {machine.machine_code for machine in machines}
            task_windows = [
                task for task in task_windows
                if task.machine_id in selected_machine_ids
            ]
            reservations = [
                reservation for reservation in reservations
                if reservation.resource_type != "MACHINE"
                or reservation.resource_code in selected_machine_codes
            ]
            calendars = [
                calendar for calendar in calendars
                if calendar.resource_type != "MACHINE"
                or calendar.resource_code in selected_machine_codes
            ]
        # 设备可生产区间：CP-SAT 分配校验、任务区间落库和顺序回退都要用，
        # epoch/horizon 必须与 _solve_cp_sat 内部同口径，否则两边算出的区间不一致。
        availability = cls._calendar_availability(machines, calendars, shift_templates, epoch, horizon)
        planning_now = (cls._schedule_calendar_start(machines, availability, start_floor)
                        if requested_date is not None else now)
        window_rules = preparation_rules(operational_rules, require_explicit=True)
        # 排程先按资源按时到位的假设定时，再校验实际资源。
        await cls._preparation_context(session, tenant_id, batch_rows, window_rules,
                                       planning_now if requested_date is not None else epoch,
                                       due_anchored=True,
                                       production_anchored=requested_date is not None)
        capacity_basis = planning_params["capacity_basis"]
        tie_break = planning_params["tie_break"]
        due_weight = planning_params["due_weight"]
        due_segments = planning_params["due_segments"]
        grade_factors = planning_params["grade_factors"]
        customer_weight = planning_params["customer_weight"]
        customer_delay_days = cls._customer_delay_days(operational_rules)
        machine_colors = await cls._machine_current_colors(session, tenant_id)
        preparation_by_product_route = await cls._load_preparation_minutes(
            session, tenant_id, batch_rows,
        )
        # 先生成一份真实可行的顺序启发式方案，再把它作为 CP-SAT 的初始解。
        # 求解成功时重新生成任务；求解回退时直接保存这份启发式方案。
        cp_solution = None
        tenant_name = batch_rows[0]["tenant_name"]
        snapshot = ScheduleSnapshotModel(
            tenant_id=tenant_id,
            tenant_name=tenant_name,
            snapshot_no=f"SNAP-{now:%Y%m%d%H%M%S}-{uuid4().hex[:6]}",
            snapshot_at=now,
            data_watermark=data.data_watermark,
            status="READY",
            source_summary={
                "candidate_batch_count": len(batch_rows),
                "material_wait_batch_count": sum(
                    row["status"] == "MATERIAL_WAIT" for row in batch_rows
                ),
                "available_machine_count": len(machines),
                "dye_workshop_code": data.dye_workshop_code,
                "dye_workshop_name": (
                    selected_dye_workshop.workshop_name if selected_dye_workshop else None
                ),
            },
            created_time=now,
            created_id=operator_id,
        )
        session.add(snapshot)
        await session.flush()
        plan = SchedulePlanModel(
            tenant_id=tenant_id,
            tenant_name=tenant_name,
            plan_no=f"TRIAL-{now:%Y%m%d%H%M%S}-{uuid4().hex[:6]}",
            plan_name=data.plan_name,
            snapshot_id=snapshot.id,
            status="TRIAL",
            version=1,
            solver_status="PENDING",
            generated_at=now,
            summary={},
            created_time=now,
            updated_time=now,
            created_id=operator_id,
            updated_id=operator_id,
        )
        session.add(plan)
        await session.flush()

        generated_tasks: list[ScheduleTaskModel] = []
        # (task, batch_id, share_qty)：普通任务一条，合缸共享染色任务多条。
        task_batch_links: list[tuple[ScheduleTaskModel, int, Decimal]] = []
        warnings: list[str] = []
        merge_meta: list[dict] = []
        # 无设备能力工序的返回值标记：与 None（排产失败）区分，表示该工序按
        # 「不占用设备」跳过，链路上继续排下一道工序。
        skip_marker = object()

        def _operation_mappings(batch: dict, operation: ProcessOperationModel) -> list:
            return cls._scoped_mappings(
                mappings,
                batch["product_id"],
                operation.operation_id,
                mapping_scope.get(batch["product_id"]),
            )

        def _eligible_machines(batch: dict, operation: ProcessOperationModel) -> list:
            operation_mappings = _operation_mappings(batch, operation)
            return [
                machine
                for machine in machines
                if cls._machine_matches_operation(
                    machine, operation, operation_mappings,
                    owner_product_id=batch["product_id"],
                )
                and _matches_selected_dye_workshop(machine, operation, batch)
                and _has_real_capacity_and_calendar(
                    machine, operation, operation_mappings, batch["product_id"], batch["id"]
                )
            ]

        def _durations_for(batch: dict, operation: ProcessOperationModel, eligible: list,
                           quantity: Decimal | None = None) -> dict[int, int]:
            """每台候选设备各自的工序时长。"""
            operation_mappings = _operation_mappings(batch, operation)
            total = Decimal(str(batch["quantity"])) if quantity is None else quantity
            return {
                machine.id: cls._machine_minutes(
                    operation, machine, total, operation_mappings, capacity_basis,
                    owner_product_id=batch["product_id"],
                    production_rates=production_rates,
                    owner_batch_id=batch.get("id"),
                )
                for machine in eligible
            }

        def _heuristic_batch_key(batch: dict):
            """与 CP-SAT 同源的交期分段和客户等级优先级，用于回退顺序。"""
            due_at = batch.get("due_at")
            group = merge_group_by_batch.get(int(batch["id"]))
            if group:
                member_dues = [
                    member["batch"].get("due_at")
                    for member in group["members"]
                    if member["batch"].get("due_at")
                ]
                if member_dues:
                    due_at = (max if merge_due_anchor == "latest" else min)(member_dues)
            if not due_at:
                return (1, 0, datetime.max, str(batch.get("batch_no") or batch["id"]))
            effective_due = due_end(due_at)
            delay_days = customer_delay_days.get(
                str(batch.get("customer_level") or "").strip().upper(), 0,
            )
            if delay_days:
                effective_due += timedelta(days=delay_days)
            days_to_due = max(0.0, (effective_due - epoch).total_seconds() / 86400.0)
            factor_percent = next(
                (factor for max_days, factor in due_segments if days_to_due <= max_days),
                due_segments[-1][1],
            )
            urgency = max(0.0, 100.0 - min(100.0, days_to_due * 2.5))
            due_raw = min(100.0, urgency * factor_percent / 100.0)
            grade_percent = grade_factors.get(
                str(batch.get("customer_level") or "").strip().upper(), 100,
            )
            customer_raw = max(0.0, grade_percent - 100.0)
            score = due_raw * due_weight + customer_raw * customer_weight
            return (0, -score, effective_due, str(batch.get("batch_no") or batch["id"]))

        heuristic_batch_rows = sorted(batch_rows, key=_heuristic_batch_key)

        def _add_task(batch: dict, operation: ProcessOperationModel, machine, start_at, end_at,
                      link_batch_id: int | None = None, link_quantity: Decimal | None = None,
                      segments: list[tuple[datetime, datetime]] | None = None):
            task = ScheduleTaskModel(
                tenant_id=tenant_id,
                tenant_name=tenant_name,
                task_no=f"{plan.plan_no}-T{len(generated_tasks) + 1:04d}",
                plan_id=plan.id,
                batch_id=link_batch_id or batch["id"],
                process_operation_id=operation.id,
                machine_id=machine.id,
                start_at=start_at,
                end_at=end_at,
                status="PLANNED",
                lock_state="UNLOCKED",
                sequence_no=operation.seq_no,
                created_time=now,
                updated_time=now,
                created_id=operator_id,
                updated_id=operator_id,
                version=1,
            )
            task._dye_colors = frozenset({batch_colors.get(batch["id"])})
            if segments is not None:
                task._calendar_segments = list(segments)
            else:
                task._calendar_segments = [
                    (max(start_at, segment_start), min(end_at, segment_end))
                    for segment_start, segment_end in (availability.get(machine.id) or [(start_at, end_at)])
                    if max(start_at, segment_start) < min(end_at, segment_end)
                ]
            generated_tasks.append(task)
            task_batch_links.append(
                (task, link_batch_id or batch["id"],
                 Decimal(str(link_quantity if link_quantity is not None else batch["quantity"])))
            )
            return task

        def _assign_window(batch: dict, operation: ProcessOperationModel, earliest, durations: dict[int, int],
                           eligible_machines: list, allow_cp: bool = True,
                           colors: frozenset[str | None] | None = None):
            if colors is None:
                colors = frozenset({batch_colors.get(batch["id"])})
            step_ready = (batch.get("earliest_by_step") or {}).get(operation.id)
            if step_ready:
                earliest = max(earliest, step_ready)
            cp_assignment = (
                cp_solution.get((batch["id"], operation.id))
                if cp_solution and allow_cp else None
            )
            if cp_assignment:
                cp_machine, cp_start, cp_end, cp_chunks = cp_assignment
                # CP-SAT 模型不含合缸共享染色任务的变量，合缸任务由启发式单独排，
                # 可能与 CP-SAT 分配的普通任务在同一设备同一时段重叠。
                # 使用前必须校验 CP-SAT 时间窗不与已生成任务（含合缸共享任务）冲突。
                # 还必须校验它没有早于「按真实前道完工时刻算出的最早开工」：
                # 前道一旦回退顺序启发式（换了设备或改了时长），求解器里那批
                # 互相一致的变量就整体失效，照单采纳会把工序排到前道完工之前。
                check_segments = cp_chunks or [(cp_start, cp_end)]
                if (
                    earliest <= cp_start
                    and check_segments
                    and not any(cls._overlaps(cp_start, cp_end, start, end) for start, end in
                        cls._dye_gap_blockers(cp_machine, task_windows + generated_tasks, colors, dye_gap_minutes))
                    and all(
                        not cls._has_resource_conflict(
                            cp_machine, segment_start, segment_end,
                            task_windows + generated_tasks, reservations, exception_calendars,
                        )
                        for segment_start, segment_end in check_segments
                    )
                ):
                    return cp_assignment
                # 有冲突则回退顺序启发式重新分配
            # 顺序回退与 CP-SAT 用同一口径排序候选设备：先看计划开始时间和预计
            # 完工时间，再比较产能，最后才比较负荷、换色和设备台账顺序。
            # 优先机台（PREFERRED）按「晚一天开工」当量参与排序：优先台排得下就用它，
            # 排不下（window=None 根本不进候选）或明显更晚时，自动落到其他相符设备。
            preferred_ids = cls._preferred_machine_ids(
                _operation_mappings(batch, operation), eligible_machines,
                owner_product_id=batch["product_id"],
            )
            # 「高产能设备优先」与 CP-SAT 同一层级：符合硬约束的候选里先按折算时长
            # （产能越高越长越短）排序，产能相同时才比较完成时间、换色与负荷。
            high_capacity = planning_params["high_capacity"]
            batch_color = str(batch.get("color_code") or "").strip().upper()
            candidates = []
            for machine_candidate in eligible_machines:
                window = cls._find_available_segments(
                    machine_candidate, earliest, durations[machine_candidate.id],
                    task_windows + generated_tasks, reservations, exception_calendars,
                    availability.get(machine_candidate.id), colors, dye_gap_minutes,
                )
                if window:
                    machine_color = str(machine_colors.get(machine_candidate.id) or "").strip().upper()
                    changeover = 1 if (batch_color and machine_color and batch_color != machine_color) else 0
                    deviation = (
                        cls.PREFERRED_MACHINE_DEVIATION_MINUTES
                        if preferred_ids and machine_candidate.id not in preferred_ids
                        else 0
                    )
                    occupied_minutes = 0
                    if tie_break == "当前负荷低的设备优先":
                        blockers = cls._resource_blockers(
                            machine_candidate,
                            task_windows + generated_tasks,
                            reservations,
                            exception_calendars,
                        )
                        occupied_minutes = int(sum(
                            max(0, (block_end - block_start).total_seconds() // 60)
                            for block_start, block_end in blockers
                        ))
                    candidates.append((
                        window[0],
                        window[1],
                        durations[machine_candidate.id] if high_capacity else 0,
                        occupied_minutes,
                        changeover,
                        deviation,
                        machine_candidate.priority_no or 999999,
                        machine_candidate,
                        window,
                    ))
            if not candidates:
                return None
            _, _, _, _, _, _, _, machine, (start_at, end_at, segments) = min(
                candidates,
                key=lambda item: (item[0], item[1], item[2], item[3], item[4], item[5], item[6], item[7].id),
            )
            return machine, start_at, end_at, segments

        def _calendar_failure_note(eligible_machines: list, durations: dict[int, int]) -> str:
            """排不下时说明具体卡点：日历没维护到、班次内可生产分钟不足。"""
            window_end = epoch + timedelta(minutes=horizon)
            notes: list[str] = []
            for candidate in eligible_machines:
                segments = availability.get(candidate.id)
                if segments is None:
                    continue
                required = durations.get(candidate.id, 0)
                coverage = cls._calendar_coverage(candidate, calendars, window_end)
                coverage_note = ""
                if coverage is not None and coverage < window_end:
                    coverage_note = (
                        "，工作日历仅维护至 "
                        f"{coverage.astimezone(cls.CALENDAR_TIMEZONE):%Y-%m-%d}"
                    )
                if not segments:
                    notes.append(
                        f"{candidate.machine_code} 已维护工作日历但视界内没有可生产班次"
                        f"{coverage_note}"
                    )
                    continue
                free = cls._subtract_spans(
                    segments,
                    cls._resource_blockers(
                        candidate, task_windows + generated_tasks, reservations,
                        exception_calendars,
                    ),
                )
                free_minutes = int(
                    sum((end - start).total_seconds() for start, end in free) // 60
                )
                if free_minutes < required:
                    notes.append(
                        f"{candidate.machine_code} 班次内剩余可生产时长 {free_minutes} 分钟，"
                        f"不足本工序所需的 {required} 分钟{coverage_note}"
                    )
                else:
                    notes.append(
                        f"{candidate.machine_code} 班次内没有可用时间窗{coverage_note}"
                    )
            if not notes:
                return ""
            if len(notes) > 4:
                notes = notes[:3] + [f"等 {len(notes)} 台候选设备"]
            return f"（{'；'.join(notes)}）"

        unscheduled_resource_steps: list[str] = []
        resource_diagnostics: list[dict] = []

        def _schedule_operation(batch: dict, operation: ProcessOperationModel,
                                operation_tasks: dict, earliest, *, allow_cp: bool = True):
            """为单个批次的单道工序排任务。

            返回下一工序的最早开始时间；无设备能力时返回 skip_marker（跳过该工序）；
            有设备能力但排不下时返回 None（由调用方中断该批次的后续工序）。
            """
            operation_precedence = [
                relation for relation in precedence_rows
                if relation.route_id == batch["route_id"]
            ]
            eligible_machines = _eligible_machines(batch, operation)
            if not eligible_machines:
                if production_rates is not None and operation.operation_id in production_rates.operation_labels:
                    label = production_rates.operation_labels[operation.operation_id]
                    operation_mappings = _operation_mappings(batch, operation)
                    mapped_machines = [
                        machine for machine in diagnostic_machines
                        if cls._machine_matches_operation(
                            machine, operation, operation_mappings,
                            owner_product_id=batch["product_id"],
                        ) and _matches_selected_dye_workshop(machine, operation, batch)
                    ]
                    missing_rate = [
                        machine for machine in mapped_machines
                        if not production_rates.allows(
                            operation.operation_id, batch["product_id"], machine.machine_code,
                            batch_id=batch["id"],
                            workshop_name=production_rates.workshop_names.get(getattr(machine, "workshop_id", None)),
                        )
                    ]
                    calendar_machine_codes = [
                        machine.machine_code for machine in mapped_machines
                        if machine.machine_code not in work_calendar_machine_codes
                    ]
                    rate_code = "MISSING_OPERATION_RATE"
                    if label == "织造":
                        density = production_rates.weaving_densities.get(batch["id"])
                        rate_code = (
                            "MISSING_WEAVING_DENSITY" if density is None
                            else "MISSING_WEAVING_SPEED"
                        )
                        rate_detail = (
                            "该产品工艺卡缺少有效上机纬密"
                            if density is None
                            else "映射织机所属车间缺少适用轴型的有效织造车速"
                        )
                    else:
                        rate_detail = production_rates.missing_reason(operation.operation_id)
                    reasons = _resource_failure_diagnostics(
                        label=label, product_id=batch["product_id"],
                        route_id=batch["route_id"], operation_id=operation.operation_id,
                        has_mapping=bool(operation_mappings),
                        has_mapped_machine=bool(mapped_machines),
                        missing_rate=bool(missing_rate),
                        missing_calendar_machine_codes=calendar_machine_codes,
                        rate_code=rate_code,
                        rate_detail=rate_detail,
                        rate_machine_codes=[machine.machine_code for machine in missing_rate],
                    )
                    if reasons[0]["code"] == "MISSING_WEAVING_SPEED":
                        workshops = _weaving_rate_edit_options(
                            missing_rate, batch["id"], production_rates,
                        )
                        reasons[0]["entity"]["speed_candidates"] = [
                            {
                                "workshop": item["workshop"],
                                "beam_type": beam_type,
                                "machine_codes": item["machine_codes"],
                            }
                            for item in workshops for beam_type in item["beam_types"]
                        ]
                    resource_diagnostics.extend({
                        "batch_id": batch["id"], "batch_no": batch["batch_no"],
                        "product_id": batch["product_id"], "route_id": batch["route_id"],
                        "operation_id": operation.operation_id, "operation_name": label,
                        **reason,
                    } for reason in reasons)
                    unscheduled_resource_steps.append(
                        f"批次 {batch['batch_no']} 的{label}工序无符合条件的设备："
                        + "；".join(item["detail"] for item in reasons)
                    )
                    return None
                if not cls._has_machine_capability(
                    operation, batch["product_id"], mappings,
                    mapping_scope.get(batch["product_id"]),
                ):
                    warnings.append(
                        f"批次 {batch['batch_no']} 的工序 {operation.seq_no} "
                        "未维护产品-工序设备映射（ERP 无对应机台），按无设备工序跳过，不占用设备"
                    )
                    return skip_marker
                unscheduled_resource_steps.append(
                    f"批次 {batch['batch_no']} 的工序 {operation.seq_no} "
                    "映射的设备当前不可用，未生成任务"
                )
                return None
            step_ready = (batch.get("earliest_by_step") or {}).get(operation.id)
            if step_ready:
                earliest = max(earliest, step_ready)
            durations = _durations_for(batch, operation, eligible_machines)
            # 织造与 readiness 同口径：回轴质检准备 + 交接缓冲一次加在织造开工前。
            weaving_handover = cls._weaving_handover_minutes(
                batch, operation, eligible_machines, preparation_by_product_route,
            )
            # FF/SF 关系要用时长反推最早开工时间，这里取候选里最快的时长：它是
            # 「任何一台候选设备都能满足先后关系」的保守下界（FS 关系不用该值）。
            earliest = cls._dependency_earliest(
                operation, operation_tasks, operation_precedence, earliest,
                min(durations.values()), weaving_handover,
            )
            assignment = _assign_window(
                batch, operation, earliest, durations, eligible_machines, allow_cp=allow_cp,
            )
            if not assignment:
                unscheduled_resource_steps.append(
                    f"批次 {batch['batch_no']} 的工序 {operation.seq_no} 没有可用设备时间窗"
                    f"{_calendar_failure_note(eligible_machines, durations)}"
                )
                return None
            machine, start_at, end_at, segments = assignment
            task = _add_task(batch, operation, machine, start_at, end_at, segments=segments)
            operation_tasks[operation.operation_id] = task
            # 只返回完工时刻：下一道工序的最早开工由 _dependency_earliest 按
            # 「它自己的 min_transfer_minutes」加缓冲，与 CP-SAT 同一口径。
            return end_at

        def _schedule_normal_batch(batch: dict) -> None:
            operations = operations_by_route.get(batch["route_id"], [])
            if not operations:
                warnings.append(f"批次 {batch['batch_no']} 没有启用工艺步骤")
                return
            earliest = epoch
            operation_tasks: dict[int, ScheduleTaskModel] = {}
            for operation in operations:
                next_earliest = _schedule_operation(batch, operation, operation_tasks, earliest)
                if next_earliest is skip_marker:
                    continue
                if next_earliest is None:
                    break
                earliest = next_earliest

        def _schedule_merge_group(group: dict) -> None:
            """合缸分组：成员各自的合缸前/后工序独立排，染色工序合并为一条共享任务。"""
            members = group["members"]
            first_batch = members[0]["batch"]
            first_route_ops = operations_by_route.get(first_batch["route_id"], [])
            dye_candidates = [op for op in first_route_ops if op.operation_id == group["operation_id"]]
            if not dye_candidates:
                warnings.append(
                    f"合缸方案 {group['proposal_no']} 的首成员路线没有染色工序，成员批次改按独立排产"
                )
                for member in members:
                    _schedule_normal_batch(member["batch"])
                return
            dye_process_op = dye_candidates[0]
            dye_seq = dye_process_op.seq_no
            total_qty = Decimal(str(group["total_qty"]))

            # 预检：每个成员 × 每道工序都必须有可用设备映射，避免任务建到一半回退。
            for member in members:
                batch = member["batch"]
                for operation in operations_by_route.get(batch["route_id"], []):
                    # 无设备能力工序本来就不占设备，不参与合缸可行性预检。
                    if not cls._has_machine_capability(
                        operation, batch["product_id"], mappings,
                        mapping_scope.get(batch["product_id"]),
                    ):
                        continue
                    if not _eligible_machines(batch, operation):
                        warnings.append(
                            f"合缸方案 {group['proposal_no']} 的成员批次 {batch['batch_no']} "
                            f"工序 {operation.seq_no} 缺少可用设备，合缸取消，成员批次改按独立排产"
                        )
                        for other in members:
                            _schedule_normal_batch(other["batch"])
                        return

            # 阶段1：各成员合缸前工序（织造/整经等）独立排。
            member_states = []
            for member in members:
                batch = member["batch"]
                operations = operations_by_route.get(batch["route_id"], [])
                earliest = epoch
                operation_tasks: dict[int, ScheduleTaskModel] = {}
                for operation in operations:
                    if operation.seq_no >= dye_seq:
                        break
                    next_earliest = _schedule_operation(batch, operation, operation_tasks, earliest)
                    if next_earliest is skip_marker:
                        continue
                    if next_earliest is None:
                        return
                    earliest = next_earliest
                member_states.append((member, batch, operation_tasks, earliest))

            # 阶段2：唯一共享染色任务，加工量=成员尾量之和，
            # 最早开始时间取所有成员具备染色条件时间的最大值。
            eligible_dye_machines = _eligible_machines(first_batch, dye_process_op)
            if not eligible_dye_machines:
                unscheduled_resource_steps.append(
                    f"合缸方案 {group['proposal_no']} 缺少可用染色设备或有效车速，未生成合缸任务"
                )
                return
            dye_durations = _durations_for(
                first_batch, dye_process_op, eligible_dye_machines, total_qty,
            )
            shared_duration = min(dye_durations.values())
            dye_earliest = epoch
            for member, batch, operation_tasks, earliest in member_states:
                operation_precedence = [
                    relation for relation in precedence_rows
                    if relation.route_id == batch["route_id"]
                ]
                member_dye_earliest = cls._dependency_earliest(
                    dye_process_op, operation_tasks, operation_precedence,
                    earliest, shared_duration,
                )
                # Merged members can have distinct route-step IDs for the same dye operation.
                dye_bounds = list((batch.get("earliest_by_step") or {}).values())
                dye_earliest = max([dye_earliest, member_dye_earliest] + dye_bounds)
            member_colors = frozenset(
                batch_colors.get(batch["id"]) for _, batch, _, _ in member_states
            )
            assignment = _assign_window(
                first_batch, dye_process_op, dye_earliest, dye_durations,
                eligible_dye_machines, allow_cp=False,
                colors=member_colors,
            )
            if not assignment:
                unscheduled_resource_steps.append(f"合缸方案 {group['proposal_no']} 没有可用染缸时间窗，合缸任务未生成")
                return
            machine, start_at, end_at, segments = assignment
            # 共享任务主批次取首个成员；其余成员通过 task_batch 多对多关联。
            shared_task = _add_task(
                first_batch, dye_process_op, machine, start_at, end_at,
                link_batch_id=first_batch["id"],
                link_quantity=Decimal(str(first_batch["quantity"])),
                segments=segments,
            )
            shared_task._dye_colors = member_colors
            for member, batch, _tasks, _earliest in member_states[1:]:
                task_batch_links.append(
                    (shared_task, batch["id"], Decimal(str(batch["quantity"])))
                )
            merge_meta.append({
                "proposal_no": group["proposal_no"],
                "task_no": shared_task.task_no,
                "due_anchor": merge_due_anchor,
                "effective_due_at": (
                    merge_effective_due_by_batch.get(int(first_batch["id"])).isoformat()
                    if merge_effective_due_by_batch.get(int(first_batch["id"])) else None
                ),
                "operation_id": group["operation_id"],
                "total_quantity": float(total_qty),
                "members": [
                    {
                        "production_order_no": batch["production_order_no"],
                        "batch_id": int(batch["id"]),
                        "batch_no": batch["batch_no"],
                        "quantity": float(batch["quantity"]),
                        "promised_due_at": batch["due_at"].isoformat() if batch.get("due_at") else None,
                    }
                    for _member, batch, _tasks, _earliest in member_states
                ],
            })

            # 阶段3：各成员合缸后工序（后整理/包装等）独立排，
            # 前后置以共享染色任务为共同前驱。
            for member, batch, operation_tasks, _earliest in member_states:
                operation_tasks[group["operation_id"]] = shared_task
                operations = operations_by_route.get(batch["route_id"], [])
                earliest = end_at
                for operation in operations:
                    if operation.seq_no <= dye_seq:
                        continue
                    # CP 模型不含共享染缸约束，合缸后段工序必须用启发式，
                    # 否则可能被排到共享染色完成之前。
                    next_earliest = _schedule_operation(
                        batch, operation, operation_tasks, earliest, allow_cp=False,
                    )
                    if next_earliest is skip_marker:
                        continue
                    if next_earliest is None:
                        break
                    earliest = next_earliest

        def _schedule_batches():
            processed_batch_ids: set[int] = set()
            for batch in heuristic_batch_rows:
                if batch["id"] in processed_batch_ids:
                    continue
                group = merge_group_by_batch.get(batch["id"])
                if group is None:
                    _schedule_normal_batch(batch)
                    processed_batch_ids.add(batch["id"])
                else:
                    _schedule_merge_group(group)
                    processed_batch_ids.update(member["batch"]["id"] for member in group["members"])

        _schedule_batches()

        # 启发式先给出一组真实可行的初始任务。合缸共享染色任务没有对应的
        # CP-SAT 变量，因此只把一对一普通任务作为求解器提示。
        hint_link_counts: dict[int, int] = {}
        for task, _batch_id, _quantity in task_batch_links:
            hint_link_counts[id(task)] = hint_link_counts.get(id(task), 0) + 1
        machine_by_id_hint = {machine.id: machine for machine in machines}
        heuristic_solution = {
            (task.batch_id, task.process_operation_id): (
                machine_by_id_hint[task.machine_id], task.start_at, task.end_at,
                getattr(task, "_calendar_segments", None),
            )
            for task in generated_tasks
            if hint_link_counts.get(id(task), 0) == 1
            and task.machine_id in machine_by_id_hint
        }

        cp_solution = await asyncio.to_thread(
            cls._solve_cp_sat,
            [dict(batch, material_ready_at=None) for batch in batch_rows],
            operations_by_route,
            machines,
            mappings,
            task_windows,
            reservations,
            calendars,
            epoch,
            precedence_rows,
            shift_templates,
            policy_config,
            machine_colors,
            customer_delay_days,
            preparation_by_product_route,
            horizon_minutes=horizon,
            initial_solution=heuristic_solution,
            start_floor=start_floor,
            mapping_scope=mapping_scope,
            production_rates=production_rates,
            dye_operation_ids=dye_operation_ids,
            time_limit_seconds=30 if automatic_replan else 60,
        )
        plan.solver_status = "CP_SAT" if cp_solution else "SEQUENTIAL_HEURISTIC"

        if cp_solution:
            # 求解成功时按求解器结果重新生成最终任务。
            generated_tasks.clear()
            task_batch_links.clear()
            warnings.clear()
            unscheduled_resource_steps.clear()
            resource_diagnostics.clear()
            merge_meta.clear()
            _schedule_batches()
        if automatic_replan and len(merge_meta) != len(merge_groups):
            raise CustomException(msg="联合排产无法保持原合缸任务，请核对染色资源和时窗", status_code=409)
        session.add_all(generated_tasks)
        if not generated_tasks:
            reason = "；".join(dict.fromkeys(unscheduled_resource_steps + warnings))
            raise CustomException(
                msg=f"没有生成任务：{reason or '请检查批次工艺和设备数据'}",
                status_code=400,
                data={"reason_code": "SCHEDULING_RESOURCE_FAILURE", "diagnostics": resource_diagnostics},
            )
        warnings.extend(unscheduled_resource_steps)
        machine_by_id = {machine.id: machine for machine in machines}
        operation_by_id = {op.id: op for ops in operations_by_route.values() for op in ops}

        def _backward_free(machine_id, peers):
            spans = availability.get(machine_id) or []
            blockers = cls._resource_blockers(machine_by_id[machine_id],
                task_windows + peers, reservations, exception_calendars)
            return cls._subtract_spans(spans, blockers)

        def _backward_task_free(task, peers):
            spans = _backward_free(task.machine_id, peers)
            blockers = cls._dye_gap_blockers(machine_by_id[task.machine_id], task_windows + peers,
                                            task._dye_colors, dye_gap_minutes)
            return cls._subtract_spans(spans, blockers)

        def _backward_strict(task, peers):
            return cls._dye_gap_blockers(machine_by_id[task.machine_id], task_windows + peers,
                                         task._dye_colors, dye_gap_minutes)

        def _backward_working(machine_id):
            # 日历没维护的设备返回 None：此时无法区分夜班与被占用，沿用旧的逐段拼接。
            spans = availability.get(machine_id)
            return None if spans is None else list(spans)

        def _backward_handover(batch, operation):
            value = cls._weaving_handover_minutes(batch, operation,
                _eligible_machines(batch, operation), preparation_by_product_route)
            return int(operation.min_transfer_minutes or 0) if value is None else value

        batch_by_id = {row["id"]: row for row in batch_rows}
        planning_batches = {bid: dict(batch, material_ready_at=None) for bid, batch in batch_by_id.items()}
        placement_warnings: list[str] = []
        batches_by_task: dict[int, list[int]] = {}
        for linked_task, linked_batch_id, _quantity in task_batch_links:
            batches_by_task.setdefault(id(linked_task), []).append(linked_batch_id)

        def _batch_names(batch_ids):
            return "、".join((batch_by_id.get(bid) or {}).get("batch_no") or str(bid)
                             for bid in batch_ids)

        def _due_first(task):
            # 顺排是"先到先得"：谁先被处理谁先占早班，所以交期最早的组件先排，
            # 否则交期宽松的订单会把近几天的空档吃光，把急单挤到后面去。
            dues = [due_end(batch_by_id[bid]["due_at"]) for bid in batches_by_task.get(id(task), [])
                    if (batch_by_id.get(bid) or {}).get("due_at")]
            if len(dues) > 1:
                selected_due = (max if merge_due_anchor == "latest" else min)(dues)
                dues = [selected_due]
            return (min(dues) if dues else datetime.max.replace(tzinfo=timezone.utc),
                    task.sequence_no, task.task_no)

        def _cp_placement_issues():
            """复核 CP-SAT 直接给出的倒排时间：空列表才允许沿用 solver 的定时。

            三项校验：任务仍是求解器给的那一份机台与时间（联合选轴会换机台、
            合缸共享任务没有求解变量、时间窗冲突会让生成阶段退回启发式）、任务
            片段不与设备既有占用重叠、每个批次完工不晚于有效交期。
            """
            issues: list[str] = []
            for task in generated_tasks:
                assignment = (cp_solution or {}).get(
                    (task.batch_id, task.process_operation_id)
                )
                if assignment is None:
                    issues.append(f"任务 {task.task_no} 没有求解器时间（合缸共享任务或启发式回退）")
                elif (assignment[0].id, assignment[1], assignment[2]) != (
                    task.machine_id, task.start_at, task.end_at,
                ):
                    issues.append(f"任务 {task.task_no} 的机台或时间已偏离求解结果")
                elif task.start_at < start_floor:
                    issues.append(f"任务 {task.task_no} 的开工时间早于本轮排产起点")
            for task in generated_tasks:
                machine = machine_by_id[task.machine_id]
                segments = getattr(task, "_calendar_segments", None) or [(task.start_at, task.end_at)]
                peers = task_windows + [peer for peer in generated_tasks if peer is not task]
                if any(
                    cls._has_resource_conflict(
                        machine, start_at, end_at, peers, reservations, exception_calendars,
                    )
                    for start_at, end_at in segments
                ):
                    issues.append(f"任务 {task.task_no} 与设备 {machine.machine_code} 上的占用重叠")
                if any(cls._overlaps(task.start_at, task.end_at, start, end) for start, end in
                       cls._dye_gap_blockers(machine, peers, task._dye_colors, dye_gap_minutes)):
                    issues.append(f"任务 {task.task_no} 与设备 {machine.machine_code} 的换色间隔不足")
            batch_ends: dict[int, datetime] = {}
            for task, bid, _quantity in task_batch_links:
                batch_ends[bid] = max(batch_ends.get(bid, task.end_at), task.end_at)
            for bid, end_at in batch_ends.items():
                batch = batch_by_id.get(bid) or {}
                if not batch.get("due_at"):
                    continue
                delay_days = customer_delay_days.get(
                    str(batch.get("customer_level") or "").strip().upper(), 0)
                if end_at > due_end(batch.get("schedule_due_at") or batch["due_at"]) + timedelta(days=delay_days):
                    issues.append(f"批次 {batch['batch_no']} 完工晚于有效交期")
            return issues

        def _cp_placement_results():
            """沿用求解器定时时的 placement 摘要；风险口径与倒排一致。"""
            starts: dict[int, datetime] = {}
            for task, bid, _quantity in task_batch_links:
                starts[bid] = min(starts.get(bid, task.start_at), task.start_at)
            results = []
            for bid, start_at in sorted(starts.items()):
                batch = batch_by_id[bid]
                risks = []
                if start_at < now:
                    risks.append(f"批次 {batch['batch_no']} 按交期倒排的计划时间早于当前时间")
                batch_end = max(
                    task.end_at for task, linked_bid, _quantity in task_batch_links if linked_bid == bid
                )
                delay_days = customer_delay_days.get(
                    str(batch.get("customer_level") or "").strip().upper(), 0,
                )
                if batch.get("due_at") and batch_end > due_end(batch["due_at"]) + timedelta(days=delay_days):
                    risks.append(f"批次 {batch['batch_no']} 晚于原承诺交期（合缸按组级有效交期排产）")
                results.append({
                    "batch_ids": [bid], "strategy": "CP_SAT", "reason": None, "risks": risks,
                })
            return results

        def _place_with_risk():
            """按选定锚点定时：asap=尽早开工；due=贴着交期倒排。"""
            if placement_anchor == "asap":
                results = place_forward(generated_tasks, task_batch_links, planning_batches,
                    operation_by_id, precedence_rows, planning_now, _backward_free, _backward_handover,
                    set(batch_by_id), seed_key=_due_first, working=_backward_working,
                    task_free_windows=_backward_task_free, strict_windows=_backward_strict)
                failed = [result for result in results if result["strategy"] != "FORWARD"]
                if failed:
                    raise CustomException(msg="尽早开工排产失败：" + "；".join(
                        result["reason"] for result in failed if result["reason"]), status_code=400)
                for result in results:
                    if not result.get("due_risk"):
                        continue
                    text = (f"批次 {_batch_names(result['batch_ids'])} 已按最早可开工时间排产，"
                            f"完工仍晚于交期（存在交期风险）")
                    if text not in placement_warnings:
                        placement_warnings.append(text)
                return results
            # 贴交期锚点：求解器已按「完工 <= 交期」+「开工尽量靠后」给出倒排时间，
            # place_backward 降级为复核；只有复核不通过（没有求解器时间、机台被
            # 联合选轴改掉、或时间与占用已偏离）才整份重新倒排。
            if cp_solution:
                issues = _cp_placement_issues()
                if not issues:
                    return _cp_placement_results()
                print("[CP-SAT] 倒排时间复核未通过，回退 place_backward 重新定时："
                      + "；".join(issues[:3]), flush=True)
            effective_due_by_shared_task = {}
            linked_due_batches: dict[int, list[int]] = {}
            for linked_task, linked_batch_id, _quantity in task_batch_links:
                linked_due_batches.setdefault(id(linked_task), []).append(linked_batch_id)
            for task_identity, linked_batch_ids in linked_due_batches.items():
                if len(linked_batch_ids) < 2:
                    continue
                group_dues = [
                    merge_effective_due_by_batch[bid]
                    for bid in linked_batch_ids if bid in merge_effective_due_by_batch
                ]
                if group_dues:
                    effective_due_by_shared_task[task_identity] = due_end(group_dues[0])
            results = place_backward(
                generated_tasks, task_batch_links, planning_batches, operation_by_id,
                precedence_rows, start_floor, _backward_free, _backward_handover,
                working=_backward_working,
                effective_due_by_task=effective_due_by_shared_task,
                task_free_windows=_backward_task_free,
                strict_windows=_backward_strict,
            )
            late = [result for result in results if result["strategy"] != "BACKWARD"]
            if not late:
                return results
            forwards = place_forward(generated_tasks, task_batch_links,
                planning_batches, operation_by_id, precedence_rows,
                now, _backward_free, _backward_handover,
                {bid for result in late for bid in result["batch_ids"]}, working=_backward_working,
                task_free_windows=_backward_task_free, strict_windows=_backward_strict)
            unresolved = [result for result in forwards if result["strategy"] != "FORWARD"]
            if unresolved:
                raise CustomException(msg="按交期倒排与顺排均失败：" + "；".join(
                    result["reason"] for result in unresolved if result["reason"]), status_code=400)
            for result in forwards:
                text = (f"批次 {_batch_names(result['batch_ids'])} 无法在交期前完成，已改为顺排（存在交期风险）"
                        if result.get("due_risk") else f"批次 {_batch_names(result['batch_ids'])} 按交期倒排不成立，已改为顺排")
                if text not in placement_warnings:
                    placement_warnings.append(text)
            return [result for result in results
                    if result["strategy"] == "BACKWARD"] + forwards

        placement_results = _place_with_risk()
        joint_replanned = False

        def _replan_joint():
            nonlocal joint_replanned
            joint_replanned = True
            placement_warnings.clear()
            try:
                return _place_with_risk()
            except CustomException as exc:
                if exc.status_code != 400:
                    raise
                return [{"strategy": "FAILED", "reason": str(exc)}]

        joint_selection = await cls._select_joint_weaving_resources(
            session, tenant_id, generated_tasks, task_batch_links,
            {row["id"]: row for row in batch_rows}, operation_by_id, machine_by_id,
            _eligible_machines, _durations_for, _operation_mappings, _replan_joint,
            production_rates=production_rates,
        )
        # Coordinate search may have evaluated and restored several machine
        # trials; rebuild the persisted placement summary from its final state.
        if joint_replanned:
            placement_warnings.clear()
            placement_results = _place_with_risk()
        warnings.extend(joint_selection.get("warnings", []))
        if joint_selection["changes"]:
            warnings.append(f"已为 {len(joint_selection['changes'])} 个织造任务调整机台以匹配可用织轴。")
        if joint_selection["missing_after"]:
            warnings.append("部分织造任务仍使用预估工时，请核对织轴需求、可用米数及车速。")
        warnings.extend(placement_warnings)
        warnings.extend(risk for result in placement_results for risk in result.get("risks", []))
        await session.flush()
        # 为每条逻辑任务落库实际生产片段。跨班次任务的休息/停产间隔不计入
        # processing_minutes，确认与甘特展示可据此恢复真实生产段。
        for task in generated_tasks:
            # 片段用任务的实际加工区间（CP-SAT 选中的片段 / 启发式裁剪出的窗口），
            # 不再按设备全部日历窗口重新裁剪，否则未使用的班次会被算成工时。
            segments = getattr(task, "_calendar_segments", None)
            if segments is None:
                segments = [(task.start_at, task.end_at)]
            segment_no = 0
            for segment_start, segment_end in segments:
                start_at = max(task.start_at, segment_start)
                end_at = min(task.end_at, segment_end)
                if start_at >= end_at:
                    continue
                segment_no += 1
                session.add(ScheduleTaskSegmentModel(
                    tenant_id=tenant_id,
                    task_id=task.id,
                    segment_no=segment_no,
                    machine_id=task.machine_id,
                    start_at=start_at,
                    end_at=end_at,
                    processing_minutes=max(1, int((end_at - start_at).total_seconds() // 60)),
                    created_time=now,
                ))
            if segment_no == 0:
                raise CustomException(msg=f"任务 {task.task_no} 没有落在任何可生产班次内", status_code=400)
        await session.flush()
        # 持久化任务-批次关联（普通任务一条；合缸共享染色任务多条）。
        for task, batch_id, share_qty in task_batch_links:
            session.add(ScheduleTaskBatchModel(
                tenant_id=tenant_id,
                tenant_name=tenant_name,
                task_id=task.id,
                batch_id=batch_id,
                quantity=share_qty,
                created_time=now,
            ))
        await session.flush()
        # 预排只保存候选窗口；正式确认时重新读取资源并原子锁定。
        # 计划行为不能伪造织轴的上机、使用或了机业务事件。
        trial_hold = {"reserved_task_count": 0, "reserved_beam_count": 0, "reserved_comb_count": 0}
        total_minutes = sum((task.end_at - task.start_at).total_seconds() / 60 for task in generated_tasks)
        plan.summary = {
            "unscheduled_resource_steps": unscheduled_resource_steps,
            "resource_diagnostics": resource_diagnostics,
            "assumed_machine_recovery": [
                {
                    "batch_id": int(batch_id),
                    "label": "设备恢复假设",
                    "detail": f"设备 {machine_by_id[task.machine_id].machine_code} 当前为 {machine_by_id[task.machine_id].status}，候选时窗按设备恢复后可用估算。",
                }
                for task, batch_id, _ in task_batch_links
                if machine_by_id[task.machine_id].status != "AVAILABLE"
            ],
            "dye_workshop_code": data.dye_workshop_code,
            **({"dye_workshops_by_batch": workshop_codes_by_batch} if automatic_replan else {}),
            **({"joint_order_count": len({row["production_order_id"] for row in batch_rows}),
                "joint_batch_count": len(batch_rows)} if automatic_replan else {}),
            "dye_workshop_name": (
                selected_dye_workshop.workshop_name if selected_dye_workshop else None
            ),
            "joint_beam_selection": joint_selection,
            "generated_task_count": len(generated_tasks),
            "warning_count": len(warnings),
            "warnings": warnings,
            "algorithm": "CP-SAT" if cp_solution else "SEQUENTIAL_HEURISTIC",
            "algorithm_fallback": bool(not cp_solution),
            "placement_anchor": placement_anchor,
            "schedule_from_due": schedule_from_due,
            "placement": placement_results,
            **({"schedule_start_date": requested_date.isoformat(), "schedule_start_basis": "PRODUCTION",
                "planning_start_at": planning_now.isoformat()} if requested_date is not None else {}),
            "resource_reservation": (
                "TRIAL plan holds machine and support resources"
                if trial_hold["reserved_task_count"]
                else "TRIAL does not reserve resources"
            ),
            "trial_reservations": {
                "reserved_task_count": trial_hold["reserved_task_count"],
                "reserved_beam_count": trial_hold["reserved_beam_count"],
                "reserved_comb_count": trial_hold["reserved_comb_count"],
            },
            "merge_group_count": len(merge_meta),
            "merge_due_anchor": merge_due_anchor,
            "merge_groups": merge_meta,
        }
        resource_steps = await cls._scheduled_resource_steps(
            session, tenant_id, plan.id, [b["id"] for b in batch_rows],
        )
        prepared = preparation_windows(resource_steps, window_rules)
        deadlines = cls._resource_deadlines(resource_steps, prepared, schedule_timing_rules(operational_rules))
        plan.summary = {
            **plan.summary,
            "preparation_windows": prepared,
            "resource_deadlines": deadlines,
            "resource_risks": cls._schedule_resource_risks(resource_steps, deadlines),
        }
        if requested_date is not None:
            cls._record_preparation_risks(plan, generated_tasks, now)
        plan.objective_value = Decimal(str(total_minutes))
        session.add_all([
            SchedulePlanMetricModel(tenant_id=tenant_id, plan_id=plan.id, metric_code="TASK_COUNT", metric_name="试排任务数", metric_value=Decimal(len(generated_tasks)), metric_unit="个", created_time=now),
            SchedulePlanMetricModel(tenant_id=tenant_id, plan_id=plan.id, metric_code="TOTAL_MINUTES", metric_name="计划工时", metric_value=Decimal(str(total_minutes)), metric_unit="分钟", created_time=now),
        ])
        await session.flush()
        await cls._carry_chain_audit(
            session, tenant_id, superseded_plan_ids, plan,
            batch_ids=resolved_batch_ids if automatic_replan else None,
        )
        return (await cls._plans_out(session, [plan]))[0]

    @classmethod
    async def _select_joint_weaving_resources(
        cls, session, tenant_id, tasks, links, batches, operations, machines,
        eligible, durations, mappings, replan, production_rates=None,
    ):
        """Joint choice uses the same lifecycle/compatibility/HELD rules as confirmation."""
        import asyncio

        from app.plugin.module_xinlan.readiness.service import ReadinessService

        from .joint_beam_selection import select_joint_machines

        def role(task):
            machine = machines[task.machine_id]
            value = f"{machine.machine_type} {machine.machine_code} {machine.machine_name}".upper()
            return 'WEAVE' if any(k in value for k in ('WEAVE', '织', 'LOOM')) else (
                'DYE' if any(k in value for k in ('DYE', '染')) else '')

        weaves = [t for t in tasks if role(t) == 'WEAVE']
        context = await ReadinessService._load_resource_context(session, tenant_id) if weaves else None
        params = await ReadinessService._load_param_map(session, tenant_id, list(batches)) if weaves else {}
        beam_by_code = {beam['beam_code']: beam for beam in context['beams']} if context else {}
        members = {}
        task_quantities = {}
        for task, bid, linked_quantity in links:
            members.setdefault(id(task), set()).add(bid)
            task_quantities[id(task)] = task_quantities.get(id(task), Decimal(0)) + Decimal(str(linked_quantity))
        needs, options = {}, {}
        for task in weaves:
            bid = task.batch_id
            batch, param = batches[bid], params.get(bid) or {}
            demand = await cls._beam_demand_from_history(session, tenant_id,
                param.get('beam_type'), param.get('preferred_beam_specification'),
                Decimal(str(batch['quantity'])), product_category=param.get('product_category'),
                yarn_spec=param.get('warp_specification'))
            if demand.get('status') != 'OK' or not demand.get('qty'):
                continue  # Cannot fix missing demand evidence by changing machines.
            needs[id(task)] = (int(demand['qty']), param)
            operation = operations[task.process_operation_id]
            candidates = eligible(batch, operation)
            minutes = durations(batch, operation, candidates)
            preferred = cls._preferred_machine_ids(
                mappings(batch, operation), candidates,
                owner_product_id=batch.get('product_id'),
            )
            card_preferred_machine = param.get('preferred_machine_model')
            options[id(task)] = [(m.id, minutes[m.id],
                (cls.PREFERRED_MACHINE_DEVIATION_MINUTES if preferred and m.id not in preferred else 0)
                + (0 if not card_preferred_machine or beam_machine_compatible(
                    card_preferred_machine, m.machine_code, getattr(m, 'machine_model', None)
                ) else cls.PREFERRED_MACHINE_DEVIATION_MINUTES))
                for m in candidates]

        def evaluate():
            # The trial's first placement uses a conservative plant-level estimate.
            # Once temporary beam picks are known, split meters by actual beam
            # capacities when speeds differ, then place the whole route again.
            original = [(task, task.start_at, task.end_at,
                         list(getattr(task, "_calendar_segments", None) or [])) for task in tasks]
            for _attempt in range(4):
                local = {**context, 'selected': []} if context else {}
                missing, blocked, checks, changed_tasks = 0, 0, {}, []
                for task in sorted(weaves, key=lambda t: (t.start_at, t.task_no)):
                    if id(task) not in needs:
                        blocked += 1
                        missing += 1
                        checks[id(task)] = dict(shortage=1, reason=(
                            f"织造任务 {task.task_no} 缺少织轴需求依据，当前使用预估工时。"
                        ))
                        continue
                    need, param = needs[id(task)]
                    machine = machines[task.machine_id]
                    quantity = task_quantities.get(id(task), Decimal(str(batches[task.batch_id]['quantity'])))
                    dye_starts = [t.start_at for t in tasks if role(t) == 'DYE'
                                  and members.get(id(t), set()) & members.get(id(task), set())]
                    start = min([task.start_at] + dye_starts)
                    value = dict(task_id=task.id or -id(task), start_at=start, end_at=task.end_at,
                        machine_code=machine.machine_code, machine_model=machine.machine_model,
                        machine_workshop_id=machine.workshop_id)
                    picks = ReadinessService._choose_resources(local, value, 'BEAM',
                        param.get('preferred_beam_code') or param.get('beam_code'), need,
                        required_beam_type=param.get('beam_type'),
                        preferred_machine_model=param.get('preferred_machine_model'))
                    local['selected'].extend(('BEAM', code, start, task.end_at) for _, code in picks)
                    # Match confirmation: add beams in selection order until mixed types cover the task.
                    while True:
                        allocation_rows = [
                            (row.get('beam_type'), row.get('capacity'), row.get('capacity_unit'))
                            for _, code in picks if (row := beam_by_code.get(code)) is not None
                        ]
                        shortage = max(0, need - len(picks), len(picks) - len(allocation_rows))
                        kinds = {normalize_beam_type(row[0]) for row in allocation_rows}
                        if shortage or len(kinds) <= 1:
                            break
                        capacities = []
                        for _, capacity, unit in allocation_rows:
                            try:
                                meters = Decimal(str(capacity))
                            except (InvalidOperation, TypeError, ValueError):
                                break
                            if not meters.is_finite() or meters <= 0 or str(unit or '').strip().upper() not in (
                                '', 'M', 'METER', 'METERS', '米'
                            ):
                                break
                            capacities.append(meters)
                        if len(capacities) != len(allocation_rows):
                            shortage = 1
                            break
                        if sum(capacities) >= quantity:
                            break
                        extra = ReadinessService._choose_resources(local, value, 'BEAM',
                            param.get('preferred_beam_code') or param.get('beam_code'), 1,
                            required_beam_type=param.get('beam_type'),
                            preferred_machine_model=param.get('preferred_machine_model'))
                        if not extra:
                            shortage = 1
                            break
                        picks.extend(extra)
                        local['selected'].extend(('BEAM', code, start, task.end_at) for _, code in extra)
                    missing += shortage
                    blocked += int(shortage > 0)
                    checks[id(task)] = dict(shortage=shortage, allocations=allocation_rows or [])
                    if shortage:
                        checks[id(task)]['reason'] = (
                            f"织造任务 {task.task_no} 的实选织轴根数或米容量不足，"
                            "无法按实轴类型和容量完成时长复算。"
                        )
                    if shortage or not allocation_rows:
                        continue  # Keep the conservative estimate; the trial reports shortage.
                    try:
                        required_minutes = cls._machine_minutes(
                            operations[task.process_operation_id], machine, quantity,
                            mappings(batches[task.batch_id], operations[task.process_operation_id]),
                            'actual', owner_product_id=batches[task.batch_id]['product_id'],
                            owner_batch_id=task.batch_id, production_rates=production_rates,
                            beam_allocations=allocation_rows,
                        )
                    except (CustomException, ValueError) as exc:
                        checks[id(task)]['shortage'] = max(1, shortage)
                        checks[id(task)]['reason'] = str(exc)
                        missing += int(shortage == 0)
                        blocked += int(shortage == 0)
                        continue
                    current_minutes = sum(
                        max(0, int((end - begin).total_seconds() // 60))
                        for begin, end in (getattr(task, "_calendar_segments", None) or [(task.start_at, task.end_at)])
                    )
                    if current_minutes != required_minutes:
                        task.end_at = task.start_at + timedelta(minutes=required_minutes)
                        task._calendar_segments = [(task.start_at, task.end_at)]
                        changed_tasks.append(task)
                if not changed_tasks:
                    return missing, blocked, checks
                placement = replan()
                failure = next((row for row in placement if row['strategy'] == 'FAILED'), None)
                if failure:
                    break
            reason = (failure.get('reason') if failure else None) or '可用织轴与生产时窗未能稳定匹配'
            for task in changed_tasks:
                checks[id(task)].update(shortage=1, reason=f"任务 {task.task_no} 使用预估工时：{reason}")
            for task, start, end, segments in original:
                task.start_at, task.end_at, task._calendar_segments = start, end, segments
            return missing + len(changed_tasks), blocked + len(changed_tasks), checks

        return await asyncio.to_thread(select_joint_machines, tasks, options, replan, evaluate)

    @classmethod
    async def _carry_chain_audit(
        cls, session: AsyncSession, tenant_id: str, source_plan_ids: list[int], plan: SchedulePlanModel,
        *, batch_ids: set[int] | None = None,
    ) -> None:
        """把本次重排作废的旧方案上的"已确认建链"审计转记到新方案。

        总览只认 BATCH_SCHEME_CONFIRMED 审计；重排取消旧方案却不补审计的话，
        链路会在页面上凭空消失（同一订单重复生成链路时必然踩到）。
        """
        unique_source_ids = sorted({int(pid) for pid in source_plan_ids if int(pid) != int(plan.id)})
        if not unique_source_ids:
            return
        rows = (
            await session.execute(
                text(
                    """
                    SELECT DISTINCT ON (a.plan_id, a.after_json->>'productionOrderNo', a.after_json->>'round')
                           a.plan_id AS source_plan_id, a.tenant_name,
                           a.before_json, a.after_json, a.reason_text, a.operated_by
                    FROM public.xinlan_schedule_change_audit AS a
                    WHERE a.tenant_id = :tenant_id
                      AND a.change_type = 'BATCH_SCHEME_CONFIRMED'
                      AND a.plan_id = ANY(:source_plan_ids)
                      AND NOT EXISTS (
                          SELECT 1 FROM public.xinlan_schedule_change_audit later
                          WHERE later.tenant_id=a.tenant_id AND later.id>a.id
                            AND later.change_type IN ('BATCH_SCHEME_CONFIRMED','BATCH_SCHEME_ROLLED_BACK')
                            AND later.after_json->>'productionOrderNo'=a.after_json->>'productionOrderNo'
                            AND later.after_json->>'round'=a.after_json->>'round'
                      )
                    ORDER BY a.plan_id, a.after_json->>'productionOrderNo', a.after_json->>'round', a.id DESC
                    """
                ),
                {"tenant_id": tenant_id, "source_plan_ids": unique_source_ids},
            )
        ).mappings().all()
        now = datetime.now(timezone.utc)
        for row in rows:
            after = row["after_json"]
            if isinstance(after, str):
                after = json.loads(after)
            after = after or {}
            if batch_ids is not None and not any(
                item.get("id") in batch_ids for item in after.get("batches", [])
            ):
                continue
            await session.execute(
                text(
                    """
                    INSERT INTO public.xinlan_schedule_change_audit (
                        tenant_id, tenant_name, plan_id, task_id, change_type,
                        before_json, after_json, reason_text, operated_by, operated_at, created_time
                    ) VALUES (
                        :tenant_id, :tenant_name, :plan_id, NULL, 'BATCH_SCHEME_CONFIRMED',
                        CAST(:before_json AS JSONB), CAST(:after_json AS JSONB),
                        :reason, :operated_by, :now, :now
                    )
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "tenant_name": row["tenant_name"],
                    "plan_id": plan.id,
                    "before_json": json.dumps(row["before_json"] or {}, ensure_ascii=False, default=str),
                    "after_json": json.dumps(
                        {**after, "planId": plan.id, "planNo": plan.plan_no,
                         "no": plan.plan_no, "supersededPlanId": row["source_plan_id"]},
                        ensure_ascii=False,
                        default=str,
                    ),
                    "reason": (
                        f"{row['reason_text'] or '确认方案并生成排产链路'}"
                        f"（重排后审计跟随新方案 #{row['source_plan_id']}）"
                    ),
                    "operated_by": row["operated_by"],
                    "now": now,
                },
            )
        await session.flush()

    @staticmethod
    def _is_dye_machine(machine: MachineModel) -> bool:
        machine_type = str(machine.machine_type or "").upper()
        return "DYE" in machine_type or "染" in machine_type

    @classmethod
    async def _dye_colors_by_batch(
        cls, session: AsyncSession, tenant_id: str, batch_ids: list[int]
    ) -> dict[int, str | None]:
        rows = (await session.execute(text("""
            SELECT batch.id, card.warp_color
            FROM public.xinlan_production_batch batch
        """ + _DYE_BATCH_COLOR_JOINS + """
            WHERE batch.tenant_id = :tenant AND batch.id = ANY(:ids)
        """), {"tenant": tenant_id, "ids": batch_ids})).all()
        return {batch_id: cls._normalize_dye_color(color) for batch_id, color in rows}

    @classmethod
    async def _dye_colors_by_task(
        cls, session: AsyncSession, tenant_id: str, tasks: list[ScheduleTaskModel]
    ) -> dict[int, frozenset[str | None]]:
        task_ids = list(dict.fromkeys(task.id for task in tasks))
        if not task_ids:
            return {}
        rows = (await session.execute(text("""
            WITH members AS (
                SELECT id AS task_id, batch_id
                FROM public.xinlan_schedule_task
                WHERE tenant_id = :tenant AND id = ANY(:ids)
                UNION
                SELECT task_id, batch_id
                FROM public.xinlan_schedule_task_batch
                WHERE tenant_id = :tenant AND task_id = ANY(:ids)
            )
            SELECT members.task_id, card.warp_color
            FROM members
            LEFT JOIN public.xinlan_production_batch batch
              ON batch.tenant_id = :tenant AND batch.id = members.batch_id
        """ + _DYE_BATCH_COLOR_JOINS), {"tenant": tenant_id, "ids": task_ids})).all()
        colors_by_task: dict[int, set[str | None]] = {}
        for task_id, color in rows:
            colors_by_task.setdefault(task_id, set()).add(cls._normalize_dye_color(color))
        return {task_id: frozenset(colors) for task_id, colors in colors_by_task.items()}

    @classmethod
    def _active_dye_occupancy(cls, tenant_id: str):
        held_machine = select(ScheduleResourceReservationModel.id).where(
            ScheduleResourceReservationModel.tenant_id == tenant_id,
            ScheduleResourceReservationModel.task_id == ScheduleTaskModel.id,
            ScheduleResourceReservationModel.resource_type == "MACHINE",
            ScheduleResourceReservationModel.status == "HELD",
            ScheduleResourceReservationModel.reserved_to > datetime.now(timezone.utc),
        ).exists()
        return or_(
            ScheduleTaskModel.lock_state == "LOCKED",
            ScheduleTaskModel.status.in_(tuple(sorted(cls.EXECUTING_TASK_STATUS | {"SCHEDULED", "FINISHED"}))),
            held_machine,
        )

    @classmethod
    async def _assert_dye_changeover(
        cls, session: AsyncSession, tenant_id: str, tasks: list[ScheduleTaskModel],
        machines: dict[int, MachineModel], rules: dict | None = None,
    ) -> None:
        candidates = [
            task for task in tasks
            if task.machine_id in machines and cls._is_dye_machine(machines[task.machine_id])
            and task.start_at is not None and task.end_at is not None
        ]
        if not candidates:
            return
        if rules is None:
            rules = await get_json_param("xinlan_operational_rules", session, tenant_id=tenant_id)
        gap_minutes = dye_changeover_minutes(rules)
        if not gap_minutes:
            return
        gap = timedelta(minutes=gap_minutes)
        plan_ids = {task.plan_id for task in candidates}
        active = cls._active_dye_occupancy(tenant_id)
        # 只读取可能互相影响的时间窗。同方案的未锁任务也参与检查。
        neighbors = (await session.execute(
            select(ScheduleTaskModel, active)
            .join(SchedulePlanModel, (SchedulePlanModel.id == ScheduleTaskModel.plan_id)
                  & (SchedulePlanModel.tenant_id == ScheduleTaskModel.tenant_id))
            .where(
                ScheduleTaskModel.tenant_id == tenant_id,
                ScheduleTaskModel.machine_id.in_({task.machine_id for task in candidates}),
                ScheduleTaskModel.status.not_in(("CANCELLED", "CANCELED")),
                SchedulePlanModel.status.not_in(("CANCELLED", "CANCELED")),
                or_(ScheduleTaskModel.plan_id.in_(plan_ids), active),
                ScheduleTaskModel.start_at < max(task.end_at for task in candidates) + gap,
                ScheduleTaskModel.end_at > min(task.start_at for task in candidates) - gap,
            )
        )).all()
        colors_by_task = await cls._dye_colors_by_task(session, tenant_id, candidates + [
            task for task, _ in neighbors
        ])
        for task in candidates:
            for peer, is_active in neighbors:
                if (task.id == peer.id or task.machine_id != peer.machine_id
                        or (task.plan_id != peer.plan_id and not is_active)):
                    continue
                if cls._same_dye_colors(colors_by_task.get(task.id), colors_by_task.get(peer.id)):
                    continue
                earlier, later = sorted((task, peer), key=lambda row: (row.start_at, row.id))
                if earlier.end_at + gap > later.start_at:
                    machine = machines[task.machine_id]
                    raise CustomException(
                        msg=(f"染线 {machine.machine_code} 上任务 {earlier.task_no} 与 {later.task_no} "
                             f"的换色间隔不足 {gap_minutes} 分钟"),
                        status_code=400,
                    )

    @staticmethod
    async def _plan_task_batch_map(
        session: AsyncSession, tenant_id: str, plan_id: int
    ) -> dict[int, tuple[int, ...]]:
        """方案内 task_id → 该任务服务的批次 id 元组（合缸共享任务会服务多个成员批次）。"""
        rows = (
            await session.execute(
                text(
                    """
                    SELECT tb.task_id, tb.batch_id
                    FROM public.xinlan_schedule_task_batch AS tb
                    JOIN public.xinlan_schedule_task AS t
                      ON t.tenant_id = :tenant_id AND t.id = tb.task_id
                    WHERE t.plan_id = :plan_id
                    """
                ),
                {"tenant_id": tenant_id, "plan_id": plan_id},
            )
        ).mappings().all()
        grouped: dict[int, list[int]] = {}
        for row in rows:
            grouped.setdefault(int(row["task_id"]), []).append(int(row["batch_id"]))
        return {task_id: tuple(batch_ids) for task_id, batch_ids in grouped.items()}

    @classmethod
    async def _selected_beam_allocations(cls, session, tenant_id, task):
        ids = list(task.beam_ids or ([task.beam_id] if task.beam_id else []))
        if not ids:
            raise CustomException(msg=f"任务 {task.task_no} 没有可用于计时的织轴", status_code=400)
        beams = (await session.scalars(select(BeamModel).where(
            BeamModel.tenant_id == tenant_id, BeamModel.id.in_(ids)))).all()
        by_id = {int(beam.id): beam for beam in beams}
        if any(int(beam_id) not in by_id for beam_id in ids):
            raise CustomException(msg=f"任务 {task.task_no} 的织轴不存在", status_code=400)
        return [(str(by_id[int(beam_id)].beam_type or "").strip(),
                 by_id[int(beam_id)].capacity, by_id[int(beam_id)].capacity_unit) for beam_id in ids]

    @classmethod
    async def _validate_selected_beam_duration(cls, session, tenant_id, task, machine, segments=None):
        machine_text = " ".join(str(v or "") for v in
            (machine.machine_code, machine.machine_type, machine.machine_name)).upper()
        if not any(marker in machine_text for marker in ("WEAVE", "织", "LOOM")):
            return
        row = (await session.execute(text("""
            SELECT b.id, b.route_id, b.quantity, sol.product_id, o.operation_code, o.operation_name
            FROM public.xinlan_production_batch b
            JOIN public.xinlan_production_order po ON po.id=b.production_order_id AND po.tenant_id=b.tenant_id
            JOIN public.xinlan_sales_order_line sol ON sol.id=po.sales_order_line_id AND sol.tenant_id=po.tenant_id
            JOIN public.xinlan_process_operation p ON p.id=:operation AND p.tenant_id=b.tenant_id
            JOIN public.xinlan_operation o ON o.id=p.operation_id AND o.tenant_id=p.tenant_id
            WHERE b.id=:batch AND b.tenant_id=:tenant
        """), {"operation": task.process_operation_id, "batch": task.batch_id, "tenant": tenant_id})).mappings().one_or_none()
        operation = await session.scalar(select(ProcessOperationModel).where(
            ProcessOperationModel.tenant_id == tenant_id, ProcessOperationModel.id == task.process_operation_id))
        if row is None or operation is None:
            raise CustomException(msg=f"任务 {task.task_no} 缺少织造工时数据", status_code=400)
        batch = dict(row)
        quantity = await session.scalar(select(func.sum(ScheduleTaskBatchModel.quantity)).where(
            ScheduleTaskBatchModel.tenant_id == tenant_id, ScheduleTaskBatchModel.task_id == task.id))
        quantity = Decimal(str(quantity or batch["quantity"]))
        rates = await cls._load_production_rates(session, tenant_id,
            {operation.operation_id: (batch["operation_code"], batch["operation_name"])},
            [batch["product_id"]], batch_rows=[batch])
        required = cls._machine_minutes(operation, machine, quantity, [], "actual",
            owner_product_id=batch["product_id"],
            owner_batch_id=batch["id"], production_rates=rates,
            beam_allocations=await cls._selected_beam_allocations(session, tenant_id, task))
        calendars = (await session.scalars(select(ResourceCalendarModel).where(
            ResourceCalendarModel.tenant_id == tenant_id,
            ResourceCalendarModel.resource_type == "MACHINE"))).all()
        templates = (await session.scalars(select(ShiftTemplateModel).where(
            ShiftTemplateModel.tenant_id == tenant_id, ShiftTemplateModel.active.is_(True)))).all()
        horizon = max(1, ceil((task.end_at - task.start_at).total_seconds() / 60))
        spans = cls._calendar_availability([machine], calendars,
            {t.id: {"shifts": t.shifts or []} for t in templates}, task.start_at, horizon).get(machine.id, [])
        windows = [(segment.start_at, segment.end_at) for segment in segments] if segments else [
            (task.start_at, task.end_at)]
        available = sum((max(0, (min(end, window_end) - max(start, window_start)).total_seconds())
                         for start, end in spans for window_start, window_end in windows), 0) / 60
        if available < required:
            raise CustomException(msg=f"任务 {task.task_no} 的班次内可加工时长不足，所选织轴需要 {required} 分钟，请重新排产", status_code=400)

    @classmethod
    async def _preview_weaving_allocations(cls, session, tenant_id, tasks):
        machine_ids = {task.machine_id for task in tasks if task.machine_id is not None}
        machines = {m.id: m for m in (await session.scalars(select(MachineModel).where(
            MachineModel.tenant_id == tenant_id, MachineModel.id.in_(machine_ids)))).all()}
        blocked, pending, allocations, selected_ids = set(), [], {}, {}
        for task in tasks:
            machine = machines.get(task.machine_id)
            if not machine:
                continue
            machine_text = " ".join(str(value or "") for value in
                (machine.machine_code, machine.machine_type, machine.machine_name)).upper()
            if not any(marker in machine_text for marker in ("WEAVE", "织", "LOOM")):
                continue
            original = (task.beam_id, list(task.beam_ids or []), task.beam_demand_qty,
                        task.reed_specification, task.reed_required_qty)
            try:
                resources = await cls._task_support_resources(session, tenant_id, task, machine,
                    blocked_resource_codes=blocked, soft=True, extra_reservations=pending, allow_shortage=True)
                ids = tuple(task.beam_ids or [])
                if not any(kind == "BEAM" for kind, _ in resources) or not ids or len(ids) < (task.beam_demand_qty or 0):
                    continue
                allocations[task.id] = await cls._selected_beam_allocations(session, tenant_id, task)
                selected_ids[task.id] = ids
                blocked.update(code for kind, code in resources if kind in {"BEAM", "COMB"})
                pending.extend(SimpleNamespace(task_id=task.id, resource_type=kind, resource_code=code,
                    resource_specification=code if kind == "COMB" else None,
                    reserved_qty=task.reed_required_qty if kind == "COMB" else None,
                    reserved_from=(getattr(task, "_beam_reserved_from", task.start_at) if kind == "BEAM"
                                   else getattr(task, "_reed_reserved_from", task.start_at)),
                    reserved_to=(getattr(task, "_reed_reserved_to", task.end_at) if kind == "COMB"
                                 else task.end_at)) for kind, code in resources)
            finally:
                (task.beam_id, task.beam_ids, task.beam_demand_qty,
                 task.reed_specification, task.reed_required_qty) = original
        return allocations, selected_ids

    @staticmethod
    def _beam_duration_signature(allocations):
        types = {str(item[0] or "").strip() for item in allocations}
        if len(types) == 1:
            return (next(iter(types)),)
        return tuple((item[0], item[1], item[2]) for item in allocations)

    @classmethod
    async def _refresh_formal_candidate(cls, session, tenant_id, plan, tasks, *, window_rules=None,
                                        beam_allocations_by_task=None):
        """正式确认重读交期、日历、占用并倒排；不移动人工版本或正式任务。"""
        if not tasks or any(t.lock_state == "LOCKED" or t.status != "PLANNED"
                            or (t.version or 1) > 1 for t in tasks):
            return
        ids = [t.id for t in tasks]
        links = (await session.execute(select(ScheduleTaskBatchModel).where(
            ScheduleTaskBatchModel.tenant_id == tenant_id,
            ScheduleTaskBatchModel.task_id.in_(ids)))).scalars().all()
        bids = sorted({l.batch_id for l in links} | {t.batch_id for t in tasks if t.batch_id})
        rows = (await session.execute(text("""
            SELECT b.id,b.batch_no,b.route_id,b.quantity,b.material_ready_at,sol.product_id,
                   c.customer_level,
                   po.planning_due_date::timestamp AT TIME ZONE 'Asia/Shanghai' AS due_at
            FROM public.xinlan_production_batch b
            JOIN public.xinlan_production_order po ON po.tenant_id=b.tenant_id AND po.id=b.production_order_id
            JOIN public.xinlan_sales_order_line sol ON sol.tenant_id=po.tenant_id AND sol.id=po.sales_order_line_id
            JOIN public.xinlan_sales_order so ON so.tenant_id=sol.tenant_id AND so.id=sol.sales_order_id
            LEFT JOIN public.xinlan_customer c ON c.tenant_id=so.tenant_id AND c.id=so.customer_id
            WHERE b.tenant_id=:tenant AND b.id=ANY(:ids)
        """), {"tenant": tenant_id, "ids": bids})).mappings().all()
        batches = {row["id"]: dict(row) for row in rows}
        if len(batches) != len(bids):
            raise CustomException(msg="正式倒排缺少批次或销售订单资料", status_code=400)
        machines = (await session.scalars(select(MachineModel).where(
            MachineModel.tenant_id == tenant_id))).all()
        machine_by_id = {m.id: m for m in machines}
        task_machine_ids = {task.machine_id for task in tasks}
        assigned_machines = [machine for machine in machines if machine.id in task_machine_ids]
        calendars = (await session.scalars(select(ResourceCalendarModel).where(
            ResourceCalendarModel.tenant_id == tenant_id,
            ResourceCalendarModel.resource_type == "MACHINE",
            ResourceCalendarModel.resource_code.in_([m.machine_code for m in assigned_machines]),
        ))).all()
        templates = (await session.scalars(select(ShiftTemplateModel).where(
            ShiftTemplateModel.tenant_id == tenant_id, ShiftTemplateModel.active.is_(True)))).all()
        now = datetime.now(timezone.utc)
        rules = await get_json_param("xinlan_operational_rules", session, tenant_id=tenant_id)
        merge_due_anchor = _merge_due_anchor(rules)
        objective_params = cls._planning_objective_params(rules.get("policy") or {})
        placement_anchor = "due" if (plan.summary or {}).get("schedule_from_due") else objective_params["placement_anchor"]
        requested_date_text = (plan.summary or {}).get("schedule_start_date")
        requested_date = date.fromisoformat(requested_date_text) if requested_date_text else None
        # 旧版已保存的「备纱起始日」方案保持原含义，新生成方案使用生产起始日。
        production_anchored = (plan.summary or {}).get("schedule_start_basis") == "PRODUCTION"
        if requested_date is not None:
            placement_anchor = "asap"
        start_floor = cls._requested_start_floor(requested_date, now)
        basis = objective_params["capacity_basis"]
        calendar_epoch, calendar_horizon = planning_calendar_range(
            batches.values(), start_floor, anchor=placement_anchor, allow_past=False,
        )
        available = cls._calendar_availability(assigned_machines, calendars,
            {t.id: {"shifts": t.shifts or []} for t in templates},
            calendar_epoch, calendar_horizon)
        planning_now = (cls._schedule_calendar_start(
            assigned_machines, available, start_floor)
            if requested_date is not None else now)
        exceptions = [c for c in calendars if str(c.calendar_type or "").upper() in {"MAINTENANCE", "STOP", "HOLIDAY"}]
        fixed = (await session.scalars(select(ScheduleTaskModel).where(
            ScheduleTaskModel.tenant_id == tenant_id,
            ScheduleTaskModel.id.notin_(ids),
            ScheduleTaskModel.status.notin_(["CANCELLED", "CANCELED"]),
            or_(ScheduleTaskModel.lock_state == "LOCKED", ScheduleTaskModel.plan_id == plan.id,
                and_(ScheduleTaskModel.machine_id.in_([m.id for m in machines if cls._is_dye_machine(m)]),
                     cls._active_dye_occupancy(tenant_id))),
            ScheduleTaskModel.plan_id.in_(select(SchedulePlanModel.id).where(
                SchedulePlanModel.tenant_id == tenant_id,
                SchedulePlanModel.status.notin_(("CANCELLED", "CANCELED")))),
        ))).all()
        dye_gap_minutes = dye_changeover_minutes(rules)
        dye_machine_ids = {machine.id for machine in machines if cls._is_dye_machine(machine)}
        task_colors = await cls._dye_colors_by_task(
            session, tenant_id, [task for task in (*tasks, *fixed) if task.machine_id in dye_machine_ids],
        ) if dye_gap_minutes else {}
        for task in list(tasks) + list(fixed):
            task._dye_colors = task_colors.get(task.id, frozenset())
        # 只确认部分批次时，同方案里没被点名的试排任务仍摆在甘特上，必须当成已占用；
        # 就绪性校验按全方案比对，漏掉它们就会重排出同设备同时段的真实重叠。
        # 这些任务用生产片段互斥，整段外壳会把夜班也误算成占用。
        peer_ids = [task.id for task in fixed if task.plan_id == plan.id]
        if peer_ids:
            peer_segments = (await session.scalars(select(ScheduleTaskSegmentModel).where(
                ScheduleTaskSegmentModel.tenant_id == tenant_id,
                ScheduleTaskSegmentModel.task_id.in_(peer_ids)))).all()
            for task in fixed:
                if task.plan_id == plan.id:
                    task._calendar_segments = [
                        (s.start_at, s.end_at) for s in peer_segments if s.task_id == task.id]
        reservations = (await session.scalars(cls._active_held_reservations(tenant_id).where(
            ScheduleResourceReservationModel.task_id.notin_(ids)))).all()
        operations = (await session.scalars(select(ProcessOperationModel).where(
            ProcessOperationModel.tenant_id == tenant_id,
            ProcessOperationModel.route_id.in_({b["route_id"] for b in batches.values()})))).all()
        by_operation = {op.id: op for op in operations}
        # Keep workshop time in backward placement even though these operations
        # do not compete for numbered machines. Never shorten the route by
        # treating absence of a machine mapping as zero work.
        from .logical_operations import logical_leads
        logical_route_rows = (await session.execute(text("""SELECT po.*,o.operation_code,o.operation_name
            FROM public.xinlan_process_operation po JOIN public.xinlan_operation o
             ON o.tenant_id=po.tenant_id AND o.id=po.operation_id
            WHERE po.tenant_id=:tenant AND po.route_id=ANY(:routes) AND po.status='ACTIVE'"""),
            {"tenant": tenant_id, "routes": list({b['route_id'] for b in batches.values()})})).mappings().all()
        if window_rules is None:
            window_rules = preparation_rules(rules, require_explicit=True)
        # 正式刷新与试算一样，按资源按时到位的假设定时。
        await cls._preparation_context(session, tenant_id, list(batches.values()), window_rules,
            planning_now if requested_date is not None else calendar_epoch,
            due_anchored=True, production_anchored=production_anchored)
        planning_batches = {bid: dict(batch, material_ready_at=None) for bid, batch in batches.items()}
        logical_gaps = {}
        for bid, batch in batches.items():
            route = [r for r in logical_route_rows if r['route_id'] == batch['route_id']]
            logical_gaps[bid] = logical_leads(route, batch['quantity'], cls._operation_minutes)
        relations = (await session.scalars(select(ProcessOperationPrecedenceModel).where(
            ProcessOperationPrecedenceModel.tenant_id == tenant_id,
            ProcessOperationPrecedenceModel.route_id.in_({b["route_id"] for b in batches.values()})))).all()
        preparation = await cls._load_preparation_minutes(session, tenant_id, rows)
        segments = (await session.scalars(select(ScheduleTaskSegmentModel).where(
            ScheduleTaskSegmentModel.tenant_id == tenant_id, ScheduleTaskSegmentModel.task_id.in_(ids)))).all()
        for task in tasks:
            task._calendar_segments = [(s.start_at, s.end_at) for s in segments if s.task_id == task.id]
        mappings = (await session.scalars(select(ProductResourceMappingModel).where(
            ProductResourceMappingModel.tenant_id == tenant_id,
            ProductResourceMappingModel.status == "ACTIVE"))).all()
        formal_scope = await cls._load_mapping_scope(
            session, tenant_id, [batch["product_id"] for batch in batches.values()],
        )
        task_operation_ids = {by_operation[task.process_operation_id].operation_id for task in tasks}
        production_rates = await cls._load_production_rates(
            session, tenant_id,
            {row["operation_id"]: (row["operation_code"], row.get("operation_name"))
             for row in logical_route_rows if row["operation_id"] in task_operation_ids},
            [batch["product_id"] for batch in batches.values()],
            batch_rows=list(batches.values()),
        )
        # 试排后维护的产能与批次数量也必须参与正式倒排，不能继续沿用旧时长。
        for task in tasks:
            batch, op = batches[task.batch_id], by_operation[task.process_operation_id]
            total = sum((Decimal(str(l.quantity)) for l in links if l.task_id == task.id), Decimal(0))
            if not total:
                total = Decimal(str(batch["quantity"]))  # explicit legacy mode validated above
            allocations = (beam_allocations_by_task or {}).get(task.id)
            minutes = cls._machine_minutes(
                op, machine_by_id[task.machine_id], total,
                cls._scoped_mappings(
                    mappings, batch["product_id"], op.operation_id,
                    formal_scope.get(batch["product_id"]),
                ),
                basis, owner_product_id=batch["product_id"], production_rates=production_rates,
                owner_batch_id=batch.get("id"),
                beam_allocations=allocations,
            )
            task._calendar_segments = [(task.start_at, task.start_at + timedelta(minutes=minutes))]

        def free(mid, peers):
            return cls._subtract_spans(available.get(mid) or [],
                cls._resource_blockers(machine_by_id[mid], fixed + peers, reservations, exceptions))

        def task_free(task, peers):
            return cls._subtract_spans(free(task.machine_id, peers), cls._dye_gap_blockers(
                machine_by_id[task.machine_id], fixed + peers, task._dye_colors, dye_gap_minutes))

        def strict_task(task, peers):
            return cls._dye_gap_blockers(machine_by_id[task.machine_id], fixed + peers,
                                         task._dye_colors, dye_gap_minutes)

        def working(mid):
            spans = available.get(mid)
            return None if spans is None else list(spans)

        def gap(batch, op):
            own = [machine_by_id[t.machine_id] for t in tasks if t.process_operation_id == op.id and t.machine_id in machine_by_id]
            value = cls._weaving_handover_minutes(batch, op, own, preparation)
            base = int(op.min_transfer_minutes or 0) if value is None else value
            return max(base, logical_gaps.get(batch['id'], {}).get(op.id, 0))
        task_by_id = {t.id: t for t in tasks}
        allocations = [(task_by_id[l.task_id], l.batch_id, l.quantity) for l in links]
        if not allocations:
            allocations = [(t, t.batch_id, batches[t.batch_id]["quantity"]) for t in tasks]
        linked_batches: dict[int, list[int]] = {}
        effective_due_by_shared_task = {}
        for allocated_task, allocated_batch_id, _quantity in allocations:
            identity = id(allocated_task)
            linked_batches.setdefault(identity, []).append(allocated_batch_id)
        for identity, member_batch_ids in linked_batches.items():
            if len(member_batch_ids) < 2:
                continue
            member_dues = [batches[bid]["due_at"] for bid in member_batch_ids if batches[bid].get("due_at")]
            if member_dues:
                effective_due_by_shared_task[identity] = due_end(
                    (max if merge_due_anchor == "latest" else min)(member_dues)
                )
        original = {t.id: (t.start_at, t.end_at, [(s.start_at, s.end_at) for s in segments if s.task_id == t.id]) for t in tasks}
        # Persist the same effective date used by confirmation so task responses and
        # plan summaries explain the selected group rule alongside member deadlines.
        summary = deepcopy(plan.summary or {})
        merge_meta_by_task = {
            item.get("task_no"): item
            for item in summary.get("merge_groups", [])
            if item.get("task_no")
        }
        task_by_identity = {id(task): task for task in tasks}
        for identity, due in effective_due_by_shared_task.items():
            task = task_by_identity.get(identity)
            item = merge_meta_by_task.get(task.task_no) if task else None
            if item is not None:
                item["due_anchor"] = merge_due_anchor
                item["effective_due_at"] = due.isoformat()
                for member in item.get("members", []):
                    matching = batches.get(int(member.get("batch_id") or 0))
                    if matching:
                        member["promised_due_at"] = (
                            matching["due_at"].isoformat() if matching.get("due_at") else None
                        )
        summary["merge_due_anchor"] = merge_due_anchor
        if placement_anchor == "asap":
            def _due_first(task):
                # 与试排同一口径：顺排先到先得，交期最早的组件先抢早班。
                dues = [due_end(batches[bid]["due_at"]) for bid in linked_batches.get(id(task), [])
                        if batches.get(bid, {}).get("due_at")]
                if len(dues) > 1:
                    selected_due = (max if merge_due_anchor == "latest" else min)(dues)
                    dues = [selected_due]
                return (min(dues) if dues else datetime.max.replace(tzinfo=timezone.utc),
                        task.sequence_no, task.task_no)

            result = place_forward(tasks, allocations, planning_batches, by_operation, relations, planning_now, free, gap,
                                   set(batches), seed_key=_due_first, working=working,
                                   task_free_windows=task_free, strict_windows=strict_task)
            failed = [row for row in result if row["strategy"] != "FORWARD"]
            if failed:
                for task in tasks:
                    task.start_at, task.end_at, task._calendar_segments = original[task.id]
                raise CustomException(msg="正式尽早开工排产失败：" + "；".join(
                    row["reason"] for row in failed if row["reason"]), status_code=400)
            for row in result:
                row["risks"] = (["已按最早可开工时间排产，完工仍晚于交期（存在交期风险）"]
                                if row.get("due_risk") else [])
        else:
            result = place_backward(tasks, allocations,
                planning_batches, by_operation, relations, start_floor, free, gap, working=working,
                effective_due_by_task=effective_due_by_shared_task, task_free_windows=task_free,
                strict_windows=strict_task)
            late = [r for r in result if r["strategy"] != "BACKWARD"]
            if late:
                # 交期前倒排不成立时改顺排：方案仍可执行，交期风险写进任务告警。
                forward_results = place_forward(tasks, allocations, planning_batches, by_operation,
                    relations, now, free, gap, {bid for r in late for bid in r["batch_ids"]}, working=working,
                    task_free_windows=task_free, strict_windows=strict_task)
                unresolved = [r for r in forward_results if r["strategy"] != "FORWARD"]
                if unresolved:
                    for task in tasks:
                        task.start_at, task.end_at, task._calendar_segments = original[task.id]
                    raise CustomException(msg="正式按交期倒排与顺排均失败：" + "；".join(
                        r["reason"] for r in unresolved if r["reason"]), status_code=400)
                for r in forward_results:
                    r["risks"] = ["无法在交期前完成，已改为顺排（存在交期风险）" if r.get("due_risk")
                                  else "按交期倒排不成立，已改为顺排"]
                result = [r for r in result if r["strategy"] == "BACKWARD"] + forward_results
        batch_ends: dict[int, datetime] = {}
        for task, batch_id, _quantity in allocations:
            batch_ends[batch_id] = max(batch_ends.get(batch_id, task.end_at), task.end_at)
        customer_delay_days = cls._customer_delay_days(rules)
        for result_row in result:
            for batch_id in result_row.get("batch_ids", []):
                batch = batches.get(batch_id) or {}
                due_at = batch.get("due_at")
                end_at = batch_ends.get(batch_id)
                if due_at and end_at:
                    delay_days = customer_delay_days.get(
                        str(batch.get("customer_level") or "").strip().upper(), 0,
                    )
                    if end_at > due_end(due_at) + timedelta(days=delay_days):
                        result_row.setdefault("risks", []).append(
                            f"批次 {batch.get('batch_no') or batch_id} 晚于原承诺交期（合缸按组级有效交期排产）"
                        )
        for task in tasks:
            risks = [risk for r in result
                     if any(t.id == task.id and bid in r["batch_ids"] for t, bid, _ in allocations)
                     for risk in r.get("risks", [])]
            prior = str(task.warning_text or "")
            task.warning_text = "；".join(dict.fromkeys(filter(None, [prior, *risks]))) or None
        # Replacement is within the same confirmation transaction as resource locks.
        await session.execute(delete(ScheduleTaskSegmentModel).where(
            ScheduleTaskSegmentModel.tenant_id == tenant_id, ScheduleTaskSegmentModel.task_id.in_(ids)))
        for task in tasks:
            for number, (start, end) in enumerate(task._calendar_segments, 1):
                session.add(ScheduleTaskSegmentModel(tenant_id=tenant_id, task_id=task.id,
                    segment_no=number, machine_id=task.machine_id, start_at=start, end_at=end,
                    processing_minutes=max(1, int((end - start).total_seconds() // 60)), created_time=now))
        plan.summary = {**summary, "placement_anchor": placement_anchor,
                        "formal_placement": result,
                        **({"planning_start_at": planning_now.isoformat()} if requested_date is not None else {})}
        await session.flush()

    @classmethod
    async def confirm_plan(
        cls, session: AsyncSession, tenant_id: str, plan_id: int,
        data: ScheduleConfirmSchema, operator_id: int | None,
        *, fresh_generation: bool = False,
    ) -> dict:
        # 保存点保证服务直接调用时也不会遗留半次确认或被删除的旧预占。
        async with session.begin_nested():
            await session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                                  {"key": f"formal-schedule:{tenant_id}"})
            await cls._release_expired_machine_plan_reservations(session, tenant_id)
            return await cls._confirm_plan_transaction(
                session, tenant_id, plan_id, data, operator_id, fresh_generation=fresh_generation,
            )

    @classmethod
    async def _confirm_plan_transaction(
        cls,
        session: AsyncSession,
        tenant_id: str,
        plan_id: int,
        data: ScheduleConfirmSchema,
        operator_id: int | None,
        *, fresh_generation: bool = False,
    ) -> dict:
        plan = await session.scalar(
            select(SchedulePlanModel)
            .where(
                SchedulePlanModel.id == plan_id,
                SchedulePlanModel.tenant_id == tenant_id,
            )
            .with_for_update()
        )
        if plan is None:
            raise CustomException(msg="排产方案不存在", status_code=404)
        if plan.status not in {"DRAFT", "TRIAL", "CONFIRMED"}:
            raise CustomException(msg="当前排产方案不能重复确认[已允许CONFIRMED重确认]", status_code=400)

        # 单独正式排产：页面只勾选部分链路时，本轮只校验并锁定这些批次的任务。
        # 空集合=整方案确认（旧行为）。合缸共享任务按**整条任务**锁定——缸内任一成员被
        # 勾选就锁该任务，否则会出现半条染色任务已锁、同缸其余批次仍待排的裂口。
        scope_batch_ids = {
            int(batch_id) for batch_id in (data.batch_ids or []) if batch_id is not None
        }
        all_tasks = (
            await session.scalars(
                select(ScheduleTaskModel)
                .where(
                    ScheduleTaskModel.tenant_id == tenant_id,
                    ScheduleTaskModel.plan_id == plan_id,
                )
                .order_by(ScheduleTaskModel.start_at, ScheduleTaskModel.sequence_no, ScheduleTaskModel.id)
                .with_for_update()
            )
        ).all()
        if not all_tasks:
            raise CustomException(msg="排产方案没有任务，不能确认", status_code=400)
        task_batch_ids = await cls._plan_task_batch_map(session, tenant_id, plan_id)
        # task_batch 是合缸共享任务的 M:N 关联表。历史脏数据可能把同一订单的
        # 多个普通任务错误地关联到一起；普通任务不能因此把未勾选批次一并正式排产。
        # 只有染色设备上的多批次任务才允许按协议作为合缸共享任务扩展范围。
        task_machine_ids = {int(task.machine_id) for task in all_tasks if task.machine_id is not None}
        task_machine_types: dict[int, str] = {}
        if task_machine_ids:
            machine_rows = (
                await session.scalars(
                    select(MachineModel).where(
                        MachineModel.tenant_id == tenant_id,
                        MachineModel.id.in_(task_machine_ids),
                    )
                )
            ).all()
            task_machine_types = {
                int(machine.id): str(machine.machine_type or '').upper()
                for machine in machine_rows
            }

        def is_shared_dye_task(task: ScheduleTaskModel) -> bool:
            linked = task_batch_ids.get(int(task.id), ())
            machine_type = task_machine_types.get(int(task.machine_id or 0), '')
            return len(linked) > 1 and ('DYE' in machine_type or '染' in machine_type)

        tasks = list(all_tasks)
        if scope_batch_ids:
            tasks = [
                task for task in all_tasks
                if int(task.batch_id or 0) in scope_batch_ids
                or (
                    is_shared_dye_task(task)
                    and any(int(bid) in scope_batch_ids for bid in task_batch_ids.get(int(task.id), ()))
                )
            ]
            if not tasks:
                raise CustomException(
                    msg="勾选的链路在该方案里没有对应任务，请刷新总览后重试", status_code=400,
                )

        from .mes_dispatch import assert_not_dispatched
        await assert_not_dispatched(session, tenant_id, [t.id for t in tasks])
        if any(str(t.status).upper() not in {"PLANNED", "SCHEDULED"} for t in tasks):
            raise CustomException(msg="执行中、已完成或已取消任务不能重新正式排产", status_code=400)
        reported = await session.scalar(text("""SELECT count(*) FROM public.xinlan_production_report
            WHERE tenant_id=:tenant AND task_id=ANY(:ids) AND is_valid=true"""),
            {"tenant": tenant_id, "ids": [t.id for t in tasks]})
        if reported:
            raise CustomException(msg="已有有效报工的任务不能重新正式排产", status_code=400)
        await session.execute(text("""SELECT tb.id FROM public.xinlan_schedule_task_batch tb
            JOIN public.xinlan_schedule_task t ON t.tenant_id=tb.tenant_id AND t.id=tb.task_id
            WHERE t.tenant_id=:tenant AND t.plan_id=:plan FOR UPDATE OF tb"""),
            {"tenant": tenant_id, "plan": plan_id})
        # 数量守恒始终强制执行，不能随聚合就绪性开关关闭；必须在删除旧预占之前。
        await session.flush()
        await assert_plan_quantities(session, tenant_id, plan_id,
                                     batch_ids=scope_batch_ids or None)
        operational_rules = await get_json_param(
            "xinlan_operational_rules", session, tenant_id=tenant_id)
        window_rules = preparation_rules(operational_rules, require_explicit=True)
        automatic_formal_refresh = all(
            t.lock_state != "LOCKED" and t.status == "PLANNED" and (t.version or 1) <= 1
            for t in tasks
        )
        preview_allocations, preview_ids = {}, {}
        # 刚在同一事务内生成的试排可直接预选实际织轴，省掉用预估轴型重复倒排。
        # 如果没有可用预选结果，仍按原流程刷新窗口并重新选轴。
        if fresh_generation and automatic_formal_refresh:
            preview_allocations, preview_ids = await cls._preview_weaving_allocations(session, tenant_id, tasks)
        if not preview_allocations:
            initial_speed_error = None
            try:
                await cls._refresh_formal_candidate(session, tenant_id, plan, tasks, window_rules=window_rules)
            except MissingWeavingRate as exc:
                initial_speed_error = exc
            preview_allocations, preview_ids = await cls._preview_weaving_allocations(session, tenant_id, tasks)
            if initial_speed_error is not None and not preview_allocations:
                raise initial_speed_error
        # 织轴可用性依赖时间窗，时间窗又依赖所选轴型车速；迭代到选轴不再变化。
        for _ in range(5):
            if not preview_allocations:
                break
            await cls._refresh_formal_candidate(session, tenant_id, plan, tasks,
                window_rules=window_rules, beam_allocations_by_task=preview_allocations)
            next_allocations, next_ids = await cls._preview_weaving_allocations(session, tenant_id, tasks)
            if {key: cls._beam_duration_signature(value) for key, value in next_allocations.items()} == {
                key: cls._beam_duration_signature(value) for key, value in preview_allocations.items()
            }:
                preview_allocations, preview_ids = next_allocations, next_ids
                break
            preview_allocations, preview_ids = next_allocations, next_ids
        else:
            raise CustomException(msg="织轴与排产时窗未能稳定，请重新排产", status_code=400)
        affected_batches = {int(t.batch_id) for t in tasks if t.batch_id is not None}
        for task in tasks:
            affected_batches.update(task_batch_ids.get(int(task.id), ()))
        logical = await assert_dependency_windows(session, tenant_id, plan_id, affected_batches)
        # Formal planned windows are audited separately from actual execution
        # and numbered-machine tasks. Preserve other chains in partial confirms.
        prior = (plan.summary or {}).get("logical_operation_windows", [])
        plan.summary = {**(plan.summary or {}), "logical_operation_windows":
            [r for r in prior if r.get("batch_id") not in affected_batches] +
            [{k: v.isoformat() if isinstance(v, datetime) else v for k, v in row.items()} for row in logical]}

        resource_steps = await cls._scheduled_resource_steps(session, tenant_id, plan_id, affected_batches)
        prepared = preparation_windows(resource_steps, window_rules)
        old_prepared = (plan.summary or {}).get("preparation_windows", [])
        old_deadlines = (plan.summary or {}).get("resource_deadlines", [])
        deadlines = cls._resource_deadlines(resource_steps, prepared, schedule_timing_rules(operational_rules))
        plan.summary = {
            **(plan.summary or {}),
            "preparation_windows": [w for w in old_prepared if w.get("batch_id") not in affected_batches] + prepared,
            "resource_deadlines": [w for w in old_deadlines if w.get("batch_id") not in affected_batches]
            + deadlines,
        }
        cls._record_preparation_risks(plan, tasks, datetime.now(timezone.utc))

        # 惰性导入：readiness 依赖本模块的 get_dye_resources，模块级导入会成环。
        from app.plugin.module_xinlan.readiness.service import ReadinessService
        lock_rules = operational_rules.get("lock", {})
        strict_readiness = rule_flag(lock_rules.get("strict_readiness", True))
        readiness = await ReadinessService.plan_readiness(session, tenant_id, plan_id)
        resource_checks = {"yarn", "beam", "reed", "material_weave"}
        resource_risks = cls._schedule_resource_risks(resource_steps, deadlines)
        blocked_checks = []
        for chain in readiness.get("chains", []):
            if int(chain["batch_id"]) not in affected_batches:
                continue
            for check in chain.get("checks", []):
                if check.get("cascade") or check.get("state") not in {"bad", "warn"}:
                    continue
                risk = {"batch_id": chain["batch_id"], "label": check["label"],
                        "detail": check.get("detail") or check["status"]}
                if strict_readiness and check["level"] == "hard" and check["state"] == "bad":
                    blocked_checks.append(risk)
                elif check["key"] in resource_checks:
                    resource_risks.append(risk)
        if blocked_checks:
            reasons = "；".join(f"{risk['label']}：{risk['detail']}" for risk in blocked_checks[:5])
            raise CustomException(
                msg=f"存在硬约束未通过，不能正式排产：{reasons}", status_code=400,
                data={"risks": blocked_checks},
            )
        plan.summary = {
            **plan.summary,
            "resource_risks": [
                risk for risk in plan.summary.get("resource_risks", [])
                if risk["batch_id"] not in affected_batches
            ] + resource_risks,
        }

        # 已确认方案重新确认时，先释放本轮要重锁任务旧的资源预占，避免重复预占导致冲突。
        # 单独正式排产时只释放**勾选链路**的预占——整方案释放会把同方案里其他
        # 已锁定链路的机台/织轴/钢筘占用一起洗掉，那些任务就变成"锁着但无预占"的脏数据。
        if plan.status == "CONFIRMED":
            existing_task_ids = [task.id for task in tasks if task.id is not None]
            if existing_task_ids:
                await session.execute(
                    delete(ScheduleResourceReservationModel).where(
                        ScheduleResourceReservationModel.tenant_id == tenant_id,
                        ScheduleResourceReservationModel.task_id.in_(existing_task_ids),
                    )
                )
            plan.status = "TRIAL"

        machines = {
            machine.id: machine
            for machine in (
                await session.scalars(
                    select(MachineModel).where(MachineModel.tenant_id == tenant_id)
                )
            ).all()
        }
        operation_ids = {task.process_operation_id for task in tasks}
        operations = {
            operation.id: operation
            for operation in (
                await session.scalars(
                    select(ProcessOperationModel).where(
                        ProcessOperationModel.tenant_id == tenant_id,
                        ProcessOperationModel.id.in_(operation_ids),
                    )
                )
            ).all()
        }
        batch_products = (
            await session.execute(
                text(
                    """
                    SELECT b.id AS batch_id, sol.product_id
                    FROM public.xinlan_production_batch AS b
                    JOIN public.xinlan_production_order AS po
                      ON po.tenant_id = b.tenant_id AND po.id = b.production_order_id
                    JOIN public.xinlan_sales_order_line AS sol
                      ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
                    WHERE b.tenant_id = :tenant_id
                      AND b.id = ANY(CAST(:batch_ids AS BIGINT[]))
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "batch_ids": [task.batch_id for task in tasks if task.batch_id is not None],
                },
            )
        ).mappings().all()
        product_by_batch = {row["batch_id"]: row["product_id"] for row in batch_products}
        # 与会话产一致：候选设备按面料类别展开，同类产品维护过的设备本产品同样可用。
        mapping_scope = await cls._load_mapping_scope(
            session, tenant_id, product_by_batch.values(),
        )
        mappings = (
            await session.scalars(
                select(ProductResourceMappingModel).where(
                    ProductResourceMappingModel.tenant_id == tenant_id,
                    ProductResourceMappingModel.status == "ACTIVE",
                )
            )
        ).all()

        def _scoped(product_id, operation_ref_id):
            return cls._scoped_mappings(
                mappings, int(product_id), int(operation_ref_id),
                mapping_scope.get(int(product_id)),
            )
        machine_calendars = (
            await session.scalars(
                select(ResourceCalendarModel).where(
                    ResourceCalendarModel.tenant_id == tenant_id,
                    ResourceCalendarModel.resource_type == "MACHINE",
                )
            )
        ).all()
        calendars = [
            row for row in machine_calendars
            if str(row.calendar_type or "").upper() in {"MAINTENANCE", "STOP", "HOLIDAY"}
        ]
        shift_template_rows = (await session.scalars(
            select(ShiftTemplateModel).where(
                ShiftTemplateModel.tenant_id == tenant_id,
                ShiftTemplateModel.active.is_(True),
            )
        )).all()
        shift_templates = {
            int(row.id): {"shifts": row.shifts or []}
            for row in shift_template_rows
        }
        # 正式排产终检：任务片段必须落在已维护班次内。旧试排方案若在日历维护前
        # 生成、或生成后日历被改动，这里直接阻断，避免越过车间日历正式锁定。
        # 起点取「现在」与最早任务开工时间的较小值：确认通常发生在试排之后，
        # 若只从确认时刻展开班次，已开工的合法任务会被误判成不在班次内。
        task_starts = [task.start_at for task in tasks if task.start_at is not None]
        confirm_epoch = min(
            [datetime.now(timezone.utc).replace(second=0, microsecond=0), *task_starts]
        )
        task_machine_ids = {task.machine_id for task in tasks if task.machine_id is not None}
        availability = cls._calendar_availability(
            [machine for machine in machines.values() if machine.id in task_machine_ids],
            list(machine_calendars),
            shift_templates,
            confirm_epoch,
            365 * 24 * 60,
        )
        segment_rows = (await session.scalars(
            select(ScheduleTaskSegmentModel).where(
                ScheduleTaskSegmentModel.tenant_id == tenant_id,
                ScheduleTaskSegmentModel.task_id.in_([task.id for task in tasks]),
            )
        )).all()
        segments_by_task: dict[int, list[ScheduleTaskSegmentModel]] = {}
        for segment in segment_rows:
            segments_by_task.setdefault(int(segment.task_id), []).append(segment)
        for task in tasks:
            task._calendar_segments = [
                (segment.start_at, segment.end_at)
                for segment in segments_by_task.get(int(task.id), [])
            ]
        task_specs: dict[int, list[tuple[str, str]]] = {}
        planned_support_codes: set[str] = set()
        pending_reservations: list[SimpleNamespace] = []
        for task in tasks:
            if task.start_at is None or task.end_at is None or task.end_at <= task.start_at:
                raise CustomException(msg=f"任务 {task.task_no} 的时间窗无效，不能确认", status_code=400)
            machine = machines.get(task.machine_id)
            operation = operations.get(task.process_operation_id)
            product_id = product_by_batch.get(task.batch_id)
            if machine is None:
                raise CustomException(msg=f"任务 {task.task_no} 的设备不可用，不能确认", status_code=400)
            if operation is None or product_id is None:
                raise CustomException(msg=f"任务 {task.task_no} 缺少工艺或产品关联，不能确认", status_code=400)
            operation_mappings = _scoped(product_id, operation.operation_id)
            if not cls._machine_matches_operation(
                machine, operation, operation_mappings,
                owner_product_id=int(product_id),
            ):
                raise CustomException(
                    msg=f"任务 {task.task_no} 的设备不符合产品工序资源映射，不能确认",
                    status_code=400,
                )
            support_resources = await cls._task_support_resources(
                session,
                tenant_id,
                task,
                machine,
                blocked_resource_codes=planned_support_codes,
                extra_reservations=pending_reservations,
                allow_shortage=True,
            )
            if task.id in preview_allocations and len(task.beam_ids or []) >= (task.beam_demand_qty or 1) and cls._beam_duration_signature(
                await cls._selected_beam_allocations(session, tenant_id, task)
            ) != cls._beam_duration_signature(preview_allocations[task.id]):
                raise CustomException(msg=f"任务 {task.task_no} 的实选织轴类型或米数发生变化，请重新排产", status_code=400)
            if not automatic_formal_refresh and task.beam_ids and len(task.beam_ids) >= (task.beam_demand_qty or 1):
                await cls._validate_selected_beam_duration(
                    session, tenant_id, task, machine, segments_by_task.get(int(task.id)))
            task_specs[task.id] = (
                cls._reservation_specs(machine, support_resources)
                if machine.status == "AVAILABLE" else list(dict.fromkeys(support_resources))
            )
            planned_support_codes.update(
                code for resource_type, code in support_resources if resource_type in {"BEAM", "COMB"}
            )
            for resource_type, resource_code in support_resources:
                if resource_type == "COMB":
                    pending_reservations.append(
                        SimpleNamespace(
                            task_id=task.id,
                            resource_type=resource_type,
                            resource_code=resource_code,
                            resource_specification=resource_code,
                            reserved_qty=task.reed_required_qty or 1,
                            reserved_from=getattr(task, "_reed_reserved_from", task.start_at),
                            reserved_to=getattr(task, "_reed_reserved_to", task.end_at),
                        )
                    )

        await cls._lock_reservation_resources(
            session,
            tenant_id,
            [spec for specs in task_specs.values() for spec in specs],
        )
        await cls._assert_dye_changeover(session, tenant_id, tasks, machines, operational_rules)
        reservations = (
            await session.scalars(cls._active_held_reservations(tenant_id))
        ).all()
        for task in tasks:
            machine = machines[task.machine_id]
            for resource_type, resource_code in task_specs[task.id]:
                if cls._has_reservation_conflict(
                    resource_type,
                    resource_code,
                    (
                        getattr(task, "_beam_reserved_from", task.start_at)
                        if resource_type == "BEAM"
                        else getattr(task, "_reed_reserved_from", task.start_at)
                        if resource_type == "COMB"
                        else task.start_at
                    ),
                    getattr(task, "_reed_reserved_to", task.end_at) if resource_type == "COMB" else task.end_at,
                    reservations + pending_reservations,
                    task.id,
                ):
                    raise CustomException(
                        msg=f"任务 {task.task_no} 的{resource_type}资源 {resource_code} 已被占用，不能确认",
                        status_code=400,
                    )
            task_windows = segments_by_task.get(int(task.id)) or [
                SimpleNamespace(start_at=task.start_at, end_at=task.end_at)
            ]
            if any(cls._has_resource_conflict(
                machine, segment.start_at, segment.end_at, tasks, reservations, calendars, task.id
            ) for segment in task_windows):
                raise CustomException(msg=f"任务 {task.task_no}（设备 {machine.machine_code}）存在设备时间窗冲突或停机，不能确认", status_code=400)
            allowed_segments = availability.get(machine.id)
            if allowed_segments is not None:
                for segment in task_windows:
                    if not any(
                        allowed_start <= segment.start_at and segment.end_at <= allowed_end
                        for allowed_start, allowed_end in allowed_segments
                    ):
                        raise CustomException(
                            msg=(
                                f"任务 {task.task_no}（设备 {machine.machine_code}）的生产时段 "
                                f"{segment.start_at.astimezone(cls.CALENDAR_TIMEZONE):%m-%d %H:%M}"
                                f"～{segment.end_at.astimezone(cls.CALENDAR_TIMEZONE):%m-%d %H:%M} "
                                "不在已维护的班次日历内，请补维护车间日历后重新排产"
                            ),
                            status_code=400,
                        )
            pending_reservations.extend(
                SimpleNamespace(
                    task_id=task.id,
                    resource_type=resource_type,
                    resource_code=resource_code,
                    reserved_from=getattr(task, "_beam_reserved_from", task.start_at) if resource_type == "BEAM" else task.start_at,
                    reserved_to=task.end_at,
                )
                for resource_type, resource_code in task_specs[task.id]
            )
        for task in tasks:
            cls._sync_task_reservations(
                session,
                tenant_id,
                task,
                task_specs[task.id],
                reservations,
            )
        now = datetime.now(timezone.utc)
        lock_rules = (
            await get_json_param("xinlan_operational_rules", session, tenant_id=tenant_id)
        ).get("lock", {})
        manual_confirm_lock = bool(lock_rules.get("manual_confirm", True))
        try:
            freeze_days = max(0, int(float(lock_rules.get("freeze_days", 0))))
        except (TypeError, ValueError):
            freeze_days = 0
        freeze_cutoff = now + timedelta(days=freeze_days)
        # 正式排产确认必须同步落库任务与批次的执行状态，否则刷新页面后
        # 方案虽为 CONFIRMED，任务仍是 PLANNED/UNLOCKED、批次仍是 READY，
        # 前端只能把链路识别成“待排产”，表现为已排产结果每次刷新丢失。
        for task in tasks:
            task.status = "SCHEDULED"
            task.lock_state = "LOCKED" if manual_confirm_lock or (task.start_at and task.start_at <= freeze_cutoff) else "UNLOCKED"
            task.updated_time = now
        # 合缸共享任务通过任务-批次 M:N 服务多个成员批次，
        # 不能只置 task.batch_id 对应的主批次，成员批次也必须一并 SCHEDULED。
        confirmed_batch_id_rows = (
            await session.execute(
                text(
                    """
                    SELECT DISTINCT tb.batch_id
                    FROM public.xinlan_schedule_task_batch tb
                    WHERE tb.tenant_id = :tenant_id
                      AND tb.task_id = ANY(:task_ids)
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "task_ids": [task.id for task in tasks if task.id is not None],
                },
            )
        ).scalars().all()
        confirmed_batch_ids = {int(batch_id) for batch_id in confirmed_batch_id_rows}
        # 普通任务只确认其主批次；只有真实合缸染色任务才确认 task_batch 的全部成员。
        # 这一步防止 P01 的脏 M:N 关联把同订单 P02 一起置为 SCHEDULED。
        for task in tasks:
            if is_shared_dye_task(task):
                confirmed_batch_ids.update(
                    int(batch_id) for batch_id in task_batch_ids.get(int(task.id), ())
                )
            elif task.batch_id is not None:
                confirmed_batch_ids.add(int(task.batch_id))
        if confirmed_batch_ids:
            await session.execute(
                text(
                    """
                    UPDATE public.xinlan_production_batch
                    SET status = 'SCHEDULED',
                        updated_time = :now,
                        version = COALESCE(version, 0) + 1
                    WHERE tenant_id = :tenant_id
                      AND id = ANY(:batch_ids)
                      AND status NOT IN ('COMPLETED', 'CLOSED')
                    """
                ),
                {"tenant_id": tenant_id, "batch_ids": list(confirmed_batch_ids), "now": now},
            )
        # 单独正式排产后，方案里是否还有没锁定的批次：只有全部覆盖到了，方案才算
        # 整单 CONFIRMED。还剩未锁批次时保持 TRIAL——CONFIRMED 会被后续重排当作
        # "锁了资源、绝不动"的整单方案，而这里只锁了一部分链路。
        plan_batch_ids: set[int] = set()
        for task in all_tasks:
            if task.status == "CANCELLED":
                continue
            linked = (
                task_batch_ids.get(int(task.id)) or []
                if is_shared_dye_task(task)
                else ([task.batch_id] if task.batch_id is not None else [])
            )
            for batch_id in (linked or ([task.batch_id] if task.batch_id is not None else [])):
                plan_batch_ids.add(int(batch_id))
        covered_batch_ids = set(confirmed_batch_ids)
        for task in all_tasks:
            if task.status not in ("SCHEDULED", "RUNNING", "COMPLETED", "DONE"):
                continue
            linked = (
                task_batch_ids.get(int(task.id)) or []
                if is_shared_dye_task(task)
                else ([task.batch_id] if task.batch_id is not None else [])
            )
            for batch_id in (linked or ([task.batch_id] if task.batch_id is not None else [])):
                covered_batch_ids.add(int(batch_id))
        pending_batch_ids = plan_batch_ids - covered_batch_ids
        fully_confirmed = not pending_batch_ids
        if fully_confirmed:
            plan.status = "CONFIRMED"
            plan.confirmed_at = now
        else:
            # 还有链路没正式排产：方案退回 TRIAL，页面据此把未锁链路继续显示为"待排产"。
            plan.status = "TRIAL"
        plan.confirmed_by = operator_id
        history_basis = dict((plan.summary or {}).get("beam_demand_basis") or {})
        history_basis.update({str(task.id): task._beam_demand_basis for task in tasks
                              if hasattr(task, "_beam_demand_basis")})
        plan.summary = {**(plan.summary or {}), "beam_demand_basis": history_basis}
        plan.updated_time = now
        plan.version = (plan.version or 0) + 1
        plan.summary = {
            **(plan.summary or {}),
            "resource_reservation": "CONFIRMED plan holds machine and support resources",
            "confirmed_batch_ids": sorted(covered_batch_ids),
            "pending_batch_ids": sorted(pending_batch_ids),
            "partial_confirm": not fully_confirmed,
        }
        await session.flush()
        confirmed_task_ids = [task.id for task in tasks if task.id is not None]
        await cls._release_task_beams(session, tenant_id, confirmed_task_ids, now)
        await cls._mark_beams_in_use(session, tenant_id, confirmed_task_ids, now)
        await cls._mark_combs_in_use(session, tenant_id, confirmed_task_ids, now)
        return (await cls._plans_out(session, [plan]))[0]

    @classmethod
    async def _set_task_lock(
        cls,
        session: AsyncSession,
        tenant_id: str,
        task_id: int,
        action: str,
        data: ScheduleLockSchema,
        operator_id: int | None,
        release_resources: bool = True,
    ) -> dict:
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                              {"key": f"formal-schedule:{tenant_id}"})
        task = await cls._get_task(session, tenant_id, task_id)
        if action == "LOCK" and task.lock_state == "LOCKED":
            raise CustomException(msg="排产任务已经锁定", status_code=400)
        if action == "UNLOCK" and task.lock_state != "LOCKED":
            raise CustomException(msg="排产任务当前未锁定", status_code=400)
        if action == "UNLOCK":
            if str(task.status).upper() in {"RUNNING", "IN_PROGRESS", "COMPLETED", "DONE"}:
                raise CustomException(msg="执行中或已完成任务禁止解锁调整")
            from .mes_dispatch import invalidate_tasks
            await invalidate_tasks(session, tenant_id, [task_id], data.reason or '')
        reservations = (
            await session.scalars(cls._active_held_reservations(tenant_id))
        ).all()
        machines = []
        calendars = []
        support_resources: list[tuple[str, str]] = []
        if action == "LOCK":
            if task.machine_id is None:
                raise CustomException(msg="任务未分配设备，不能锁定", status_code=400)
            machine = await session.scalar(select(MachineModel).where(MachineModel.id == task.machine_id, MachineModel.tenant_id == tenant_id))
            if machine is None or machine.status != "AVAILABLE":
                raise CustomException(msg="任务设备不可用，不能锁定", status_code=400)
            machines = [machine]
            support_resources = await cls._task_support_resources(session, tenant_id, task, machine)
            await cls._validate_selected_beam_duration(session, tenant_id, task, machine)
            reservation_specs = cls._reservation_specs(machine, support_resources)
            await cls._lock_reservation_resources(session, tenant_id, reservation_specs)
            await cls._assert_dye_changeover(session, tenant_id, [task], {machine.id: machine})
            reservations = (
                await session.scalars(cls._active_held_reservations(tenant_id))
            ).all()
            for resource_type, resource_code in support_resources:
                if cls._has_reservation_conflict(
                    resource_type,
                    resource_code,
                    getattr(task, "_beam_reserved_from", task.start_at) if resource_type == "BEAM" else task.start_at,
                    getattr(task, "_reed_reserved_to", task.end_at) if resource_type == "COMB" else task.end_at,
                    reservations,
                    task.id,
                ):
                    raise CustomException(
                        msg=f"资源 {resource_code} 已被其他任务占用，不能锁定",
                        status_code=400,
                    )
            calendars = (
                await session.scalars(
                    select(ResourceCalendarModel).where(
                        ResourceCalendarModel.tenant_id == tenant_id,
                        ResourceCalendarModel.resource_type == "MACHINE",
                        ResourceCalendarModel.calendar_type.in_(("MAINTENANCE", "STOP", "HOLIDAY")),
                    )
                )
            ).all()
            locked_tasks = (
                await session.scalars(
                    select(ScheduleTaskModel).where(
                        ScheduleTaskModel.tenant_id == tenant_id,
                        ScheduleTaskModel.lock_state == "LOCKED",
                    )
                )
            ).all()
            if cls._has_resource_conflict(machine, task.start_at, task.end_at, locked_tasks, reservations, calendars, task.id):
                raise CustomException(msg="设备时间窗存在锁定占用或停机冲突，不能锁定", status_code=400)
        else:
            reservations = (
                await session.scalars(cls._active_held_reservations(tenant_id))
            ).all()
        now = datetime.now(timezone.utc)
        event = ScheduleLockEventModel(
            tenant_id=tenant_id,
            tenant_name=task.tenant_name,
            event_no=f"{action}-{now:%Y%m%d%H%M%S}-{uuid4().hex[:8]}",
            batch_id=task.batch_id,
            plan_id=task.plan_id,
            action=action,
            reason_code="MANUAL",
            reason_text=data.reason,
            operated_by=operator_id,
            operated_at=now,
            created_time=now,
        )
        session.add(event)
        await session.flush()
        if action == "LOCK":
            machine = machines[0]
            cls._sync_task_reservations(
                session,
                tenant_id,
                task,
                cls._reservation_specs(machine, support_resources),
                reservations,
            )
            task.lock_state = "LOCKED"
        else:
            task.lock_state = "UNLOCKED"
            # 解锁后该任务必须退出正式执行集合；否则资源虽已 RELEASED，
            # SCHEDULED 旧任务仍会参与后续冲突判断，造成甘特图重叠和“已排产但资源不可用”。
            if task.status == "SCHEDULED":
                task.status = "PLANNED"
            # 解锁即释放本任务的资源预占：台账已放开而预占表仍记 HELD 会让重排误判冲突
            if release_resources:
                for reservation in reservations:
                    if reservation.task_id == task.id and reservation.status == "HELD":
                        reservation.status = "RELEASED"
        task.updated_time = now
        task.version = (task.version or 0) + 1
        await session.flush()
        # 台账状态要跟着排产占用走，且必须在 lock_state 落库后执行，
        # 否则释放判定看不到本次解锁、会把别的任务还在用的轴一起放开。
        if action == "LOCK":
            # 重新锁定前若需求根数下降，先释放旧 beam_ids 对应的多余台账状态，
            # 再按当前 task.beam_ids 写回实际占用编号。
            await cls._release_task_beams(session, tenant_id, [task.id], now)
            await cls._mark_beams_in_use(session, tenant_id, [task.id], now)
            await cls._mark_combs_in_use(session, tenant_id, [task.id], now)
        elif release_resources:
            await cls._release_task_beams(session, tenant_id, [task.id], now)
            await cls._release_task_combs(session, tenant_id, [task.id], now)
        return cls._task_out(task)

    @classmethod
    async def lock_task(cls, session: AsyncSession, tenant_id: str, task_id: int, data: ScheduleLockSchema, operator_id: int | None) -> dict:
        return await cls._set_task_lock(session, tenant_id, task_id, "LOCK", data, operator_id)

    @classmethod
    async def unlock_task(cls, session: AsyncSession, tenant_id: str, task_id: int, data: ScheduleLockSchema, operator_id: int | None, operator_roles: list[str] | None = None) -> dict:
        # 与调整一致：解锁原因是否必填由运行参数决定，参数缺失时按「必填」处理
        required = as_bool(
            await get_param_value("xinlan_unlock_reason_required", session, default="true"),
            default=True,
        )
        if required and not (data.reason or "").strip():
            raise CustomException(msg="解锁排产任务必须填写原因", status_code=400)
        rules = await get_json_param("xinlan_operational_rules", session, tenant_id=tenant_id)
        required_role = str(rules.get("lock", {}).get("unlock_role") or "计划主管").strip()
        role_names = {str(item).strip() for item in (operator_roles or [])}
        if required_role and required_role not in role_names and "系统管理员" not in role_names:
            raise CustomException(msg=f"解锁排产任务需要角色：{required_role}", status_code=403)
        release = rules.get("lock", {}).get("resource_release", True)
        result = await cls._set_task_lock(
            session, tenant_id, task_id, "UNLOCK", data, operator_id,
            release_resources=bool(release),
        )
        await cls._restore_schedule_state_after_unlock(session, tenant_id, [task_id])
        return result

    @classmethod
    async def unlock_tasks(
        cls,
        session: AsyncSession,
        tenant_id: str,
        data: ScheduleUnlockBatchSchema,
        operator_id: int | None,
        operator_roles: list[str] | None = None,
    ) -> dict:
        """在一个事务中解锁多个任务，避免方案只释放一部分资源。"""
        # Keep the same advisory-lock -> task-row order as approval and scheduling.
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                              {"key": f"formal-schedule:{tenant_id}"})
        task_ids = list(dict.fromkeys(int(task_id) for task_id in data.task_ids if int(task_id) > 0))
        if not task_ids:
            raise CustomException(msg="至少选择一个排产任务", status_code=400)
        required = as_bool(
            await get_param_value("xinlan_unlock_reason_required", session, default="true"),
            default=True,
        )
        reason = (data.reason or "").strip()
        if required and not reason:
            raise CustomException(msg="解锁排产任务必须填写原因", status_code=400)
        rules = await get_json_param("xinlan_operational_rules", session, tenant_id=tenant_id)
        required_role = str(rules.get("lock", {}).get("unlock_role") or "计划主管").strip()
        role_names = {str(item).strip() for item in (operator_roles or [])}
        if required_role and required_role not in role_names and "系统管理员" not in role_names:
            raise CustomException(msg=f"解锁排产任务需要角色：{required_role}", status_code=403)
        tasks = (
            await session.scalars(
                select(ScheduleTaskModel).where(
                    ScheduleTaskModel.tenant_id == tenant_id,
                    ScheduleTaskModel.id.in_(task_ids),
                ).order_by(ScheduleTaskModel.id).with_for_update()
            )
        ).all()
        task_by_id = {int(task.id): task for task in tasks}
        missing = [task_id for task_id in task_ids if task_id not in task_by_id]
        if missing:
            raise CustomException(msg=f"排产任务不存在：{','.join(map(str, missing))}", status_code=404)
        unlocked = [task_id for task_id in task_ids if task_by_id[task_id].lock_state != "LOCKED"]
        if unlocked:
            raise CustomException(msg=f"排产任务当前未锁定：{','.join(map(str, unlocked))}", status_code=400)
        executing = [task_id for task_id in task_ids if task_by_id[task_id].status in
                     ("RUNNING", "IN_PROGRESS", "COMPLETED", "DONE")]
        if executing:
            raise CustomException(msg=f"执行中或已完成任务不能解锁重排：{','.join(map(str, executing))}", status_code=400)
        # 此接口用于整条链路解锁重排，必须释放预占，不能留下 UNLOCKED + HELD。
        lock_data = ScheduleLockSchema(reason=reason)
        results = []
        for task_id in task_ids:
            results.append(
                await cls._set_task_lock(
                    session,
                    tenant_id,
                    task_id,
                    "UNLOCK",
                    lock_data,
                    operator_id,
                    release_resources=True,
                )
            )
        await cls._restore_schedule_state_after_unlock(session, tenant_id, task_ids)
        return {"task_ids": task_ids, "tasks": results, "released": True}

    @classmethod
    async def _release_unlocked_formal_state(
        cls,
        session: AsyncSession,
        tenant_id: str,
        batch_ids: list[int],
        order_nos: list[str],
    ) -> None:
        """回收“方案仍 CONFIRMED、任务却已全部解锁”的历史中间态。

        2026-10-27 之前 unlock 只改 task.lock_state，方案仍 CONFIRMED、批次仍
        SCHEDULED：重新正式排产选不到 READY 批次，页面也一直判成已排产。
        这里把这类任务退回 PLANNED，再按同一解锁口径回退方案（TRIAL）与批次（READY）。
        仍有锁定或执行任务的方案不会被选中。
        """
        if not batch_ids and not order_nos:
            return
        task_ids = [
            int(task_id)
            for task_id in (
                await session.execute(
                    text(
                        """
                        SELECT t.id
                        FROM public.xinlan_schedule_task AS t
                        JOIN public.xinlan_schedule_plan AS p
                          ON p.tenant_id = t.tenant_id AND p.id = t.plan_id
                        JOIN public.xinlan_production_batch AS b
                          ON b.tenant_id = t.tenant_id AND b.id = t.batch_id
                        JOIN public.xinlan_production_order AS po
                          ON po.tenant_id = b.tenant_id AND po.id = b.production_order_id
                        WHERE t.tenant_id = :tenant_id
                          AND p.status = 'CONFIRMED'
                          AND COALESCE(t.status, '') NOT IN ('CANCELLED', 'CANCELED')
                          AND (
                                (cardinality(CAST(:batch_ids AS BIGINT[])) > 0
                                 AND b.id = ANY(CAST(:batch_ids AS BIGINT[])))
                                OR
                                (cardinality(CAST(:batch_ids AS BIGINT[])) = 0
                                 AND cardinality(CAST(:order_nos AS VARCHAR[])) > 0
                                 AND po.production_order_no = ANY(CAST(:order_nos AS VARCHAR[])))
                          )
                          AND NOT EXISTS (
                                SELECT 1
                                FROM public.xinlan_schedule_task AS active
                                WHERE active.tenant_id = t.tenant_id
                                  AND active.plan_id = p.id
                                  AND (
                                    active.lock_state = 'LOCKED'
                                    OR active.status IN
                                       ('RUNNING', 'IN_PROGRESS', 'COMPLETED', 'DONE', 'FINISHED')
                                  )
                          )
                        """
                    ),
                    {
                        "tenant_id": tenant_id,
                        "batch_ids": list(batch_ids),
                        "order_nos": list(order_nos),
                    },
                )
            ).scalars().all()
        ]
        if not task_ids:
            return
        await session.execute(
            text(
                """
                UPDATE public.xinlan_resource_reservation
                SET status = 'RELEASED'
                WHERE tenant_id = :tenant_id
                  AND status = 'HELD'
                  AND task_id = ANY(:task_ids)
                """
            ),
            {"tenant_id": tenant_id, "task_ids": task_ids},
        )
        await session.execute(
            text(
                """
                UPDATE public.xinlan_schedule_task
                SET status = 'PLANNED', lock_state = 'UNLOCKED', updated_time = CURRENT_TIMESTAMP
                WHERE tenant_id = :tenant_id
                  AND id = ANY(:task_ids)
                  AND lock_state <> 'LOCKED'
                  AND status = 'SCHEDULED'
                """
            ),
            {"tenant_id": tenant_id, "task_ids": task_ids},
        )
        await cls._restore_schedule_state_after_unlock(session, tenant_id, task_ids)
        print(f"[schedule] 回收 {len(task_ids)} 个已解锁历史任务所属的正式方案状态")

    @classmethod
    async def _revert_batches_without_live_tasks(
        cls,
        session: AsyncSession,
        tenant_id: str,
        batch_ids: list[int],
    ) -> None:
        """把已无任何存活任务的 SCHEDULED 批次退回 READY。

        取消任务会删掉 task_batch 关联，删除之后再按关联反查批次必然为空；
        旧实现把回退 UPDATE 放在删除关联之后，等于空操作，批次就一直停在
        SCHEDULED：页面照样显示“已排产”，重新排产也选不到 READY 批次。
        所以调用方必须在删除关联**之前**取好批次号再传进来。
        """
        ids = sorted({int(batch_id) for batch_id in batch_ids if batch_id})
        if not ids:
            return
        await session.execute(
            text(
                """
                UPDATE public.xinlan_production_batch AS batch
                SET status = 'READY',
                    updated_time = :now,
                    version = COALESCE(batch.version, 0) + 1
                WHERE batch.tenant_id = :tenant_id
                  AND batch.id = ANY(:batch_ids)
                  AND batch.status = 'SCHEDULED'
                  AND NOT EXISTS (
                    SELECT 1
                    FROM public.xinlan_schedule_task AS task
                    WHERE task.tenant_id = batch.tenant_id
                      AND COALESCE(task.status, '') NOT IN ('CANCELLED', 'CANCELED')
                      AND (
                        task.lock_state = 'LOCKED'
                        OR task.status IN (
                          'SCHEDULED', 'RUNNING', 'IN_PROGRESS', 'COMPLETED', 'DONE', 'FINISHED'
                        )
                      )
                      AND (
                        task.batch_id = batch.id
                        OR EXISTS (
                          SELECT 1
                          FROM public.xinlan_schedule_task_batch AS link
                          WHERE link.tenant_id = task.tenant_id
                            AND link.task_id = task.id
                            AND link.batch_id = batch.id
                        )
                      )
                  )
                """
            ),
            {"tenant_id": tenant_id, "batch_ids": ids, "now": datetime.now(timezone.utc)},
        )

    @classmethod
    async def _restore_schedule_state_after_unlock(
        cls,
        session: AsyncSession,
        tenant_id: str,
        task_ids: list[int],
    ) -> None:
        """资源解锁后同步回退任务、方案和批次状态。

        仅把资源状态改成 RELEASED 会留下 SCHEDULED/CONFIRMED 的旧执行事实。
        旧任务随后仍会进入冲突检查，造成甘特图重叠，并在刷新后显示“已排产”但
        资源不可用。回退动作和资源释放处于同一事务中，失败时整体回滚。
        """
        ids = [int(task_id) for task_id in task_ids if int(task_id) > 0]
        if not ids:
            return
        plan_ids = list(
            (
                await session.execute(
                    text(
                        """
                        SELECT DISTINCT plan_id
                        FROM public.xinlan_schedule_task
                        WHERE tenant_id = :tenant_id AND id = ANY(:task_ids)
                        """
                    ),
                    {"tenant_id": tenant_id, "task_ids": ids},
                )
            ).scalars()
        )
        batch_ids = list(
            (
                await session.execute(
                    text(
                        """
                        SELECT DISTINCT batch_id
                        FROM public.xinlan_schedule_task
                        WHERE tenant_id = :tenant_id AND id = ANY(:task_ids)
                        UNION
                        SELECT DISTINCT batch_id
                        FROM public.xinlan_schedule_task_batch
                        WHERE tenant_id = :tenant_id AND task_id = ANY(:task_ids)
                        """
                    ),
                    {"tenant_id": tenant_id, "task_ids": ids},
                )
            ).scalars()
        )
        if plan_ids:
            plans = (
                await session.scalars(
                    select(SchedulePlanModel).where(
                        SchedulePlanModel.tenant_id == tenant_id,
                        SchedulePlanModel.id.in_([int(plan_id) for plan_id in plan_ids]),
                    )
                )
            ).all()
            for plan in plans:
                active_count = await session.scalar(
                    text(
                        """
                        SELECT count(*)
                        FROM public.xinlan_schedule_task
                        WHERE tenant_id = :tenant_id
                          AND plan_id = :plan_id
                          AND (
                            lock_state = 'LOCKED'
                            OR status IN ('RUNNING', 'IN_PROGRESS', 'COMPLETED', 'DONE')
                          )
                        """
                    ),
                    {"tenant_id": tenant_id, "plan_id": int(plan.id)},
                )
                if int(active_count or 0) == 0 and plan.status == "CONFIRMED":
                    plan.status = "TRIAL"
                    plan.confirmed_at = None
                    plan.confirmed_by = None
                    plan.updated_time = datetime.now(timezone.utc)
                    plan.summary = {
                        **(plan.summary or {}),
                        "resource_reservation": "UNLOCKED plan resources released; requires rescheduling",
                        "reschedule_required": True,
                    }
        if batch_ids:
            # 只有没有剩余锁定/执行任务的批次才回到 READY；其他批次保持正式执行状态。
            await cls._revert_batches_without_live_tasks(session, tenant_id, batch_ids)

    @classmethod
    async def adjust_tasks(cls, session, tenant_id, data: ScheduleManualAdjustBatchSchema,
                           operator_id, operator_roles=None) -> dict:
        """人工调整在一个保存点内终检和保存，保留正式任务的锁定状态。"""
        async with session.begin_nested():
            await session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                                  {"key": f"formal-schedule:{tenant_id}"})
            await cls._release_expired_machine_plan_reservations(session, tenant_id)
            ids = sorted(item.task_id for item in data.items)
            # 与现有排产资源锁使用相同事务；同租户批量调整固定顺序加锁。
            await session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                                  {"key": f"gantt-adjust:{tenant_id}"})
            tasks = (await session.scalars(select(ScheduleTaskModel).where(
                ScheduleTaskModel.tenant_id == tenant_id, ScheduleTaskModel.id.in_(ids)
            ).order_by(ScheduleTaskModel.id).with_for_update())).all()
            by_id = {task.id: task for task in tasks}
            if len(tasks) != len(ids):
                raise CustomException(msg="部分排产任务不存在，请刷新后重试", status_code=404)
            rules = await get_json_param("xinlan_operational_rules", session, tenant_id=tenant_id)
            required_role = str(rules.get("lock", {}).get("unlock_role") or "计划主管").strip()
            roles = set(operator_roles or [])
            if any(task.lock_state == "LOCKED" for task in tasks) and not ({required_role, "系统管理员"} & roles):
                raise CustomException(msg=f"调整正式任务需要角色：{required_role}", status_code=403)
            for item in data.items:
                task = by_id[item.task_id]
                if (task.version or 0) != item.expected_version:
                    raise CustomException(msg="排产任务已被其他操作更新，请刷新后重试", status_code=409)
                if str(task.status or "").upper() not in {"PLANNED", "SCHEDULED"}:
                    raise CustomException(msg="只能调整尚未生产的有效任务", status_code=400)
            reported = await session.scalar(text("""SELECT count(*) FROM xinlan_production_report
                WHERE tenant_id=:tenant AND task_id=ANY(CAST(:ids AS BIGINT[])) AND is_valid=true"""),
                {"tenant": tenant_id, "ids": ids})
            if reported:
                raise CustomException(msg="已有有效报工的任务不能调整", status_code=400)
            for affected_plan_id in {task.plan_id for task in tasks}:
                await assert_plan_quantities(session, tenant_id, affected_plan_id)
            # 复用单项设备、工装与占用校验。任一项失败，保存点回滚全部任务与审计。
            results = []
            adjusted_machines = {}
            for item in data.items:
                if item.machine_code:
                    machine_id = await session.scalar(select(MachineModel.id).where(
                        MachineModel.tenant_id == tenant_id, MachineModel.machine_code == item.machine_code))
                    if machine_id is None:
                        raise CustomException(msg="目标设备不存在", status_code=400)
                    item.machine_id = machine_id
                result = await cls.adjust_task(session, tenant_id, item.task_id,
                    ScheduleAdjustSchema(machine_id=item.machine_id, start_at=item.start_at,
                        end_at=item.end_at, reason=data.reason), operator_id, operator_roles,
                    _manual_locked=True)
                task = by_id[item.task_id]
                machine = await session.get(MachineModel, task.machine_id)
                adjusted_machines[machine.id] = machine
                operation = await session.get(ProcessOperationModel, task.process_operation_id)
                product_id = await session.scalar(text("""SELECT sol.product_id FROM xinlan_production_batch b
                    JOIN xinlan_production_order po ON po.id=b.production_order_id AND po.tenant_id=b.tenant_id
                    JOIN xinlan_sales_order_line sol ON sol.id=po.sales_order_line_id AND sol.tenant_id=po.tenant_id
                    WHERE b.id=:batch AND b.tenant_id=:tenant"""), {"batch": task.batch_id, "tenant": tenant_id})
                adjust_scope = (
                    await cls._load_mapping_scope(session, tenant_id, [product_id])
                    if product_id else {}
                )
                mappings = (await session.scalars(select(ProductResourceMappingModel).where(
                    ProductResourceMappingModel.tenant_id == tenant_id,
                    ProductResourceMappingModel.product_id.in_(
                        adjust_scope.get(int(product_id)) or {int(product_id)}
                    ),
                    ProductResourceMappingModel.operation_id == operation.operation_id))).all() if operation and product_id else []
                if not operation or not product_id or not cls._machine_matches_operation(
                    machine, operation, mappings, owner_product_id=int(product_id),
                ):
                    raise CustomException(msg="目标设备不符合产品工序资源映射", status_code=400)
                calendars = (await session.scalars(select(ResourceCalendarModel).where(
                    ResourceCalendarModel.tenant_id == tenant_id,
                    ResourceCalendarModel.resource_type == "MACHINE"))).all()
                templates = (await session.scalars(select(ShiftTemplateModel).where(
                    ShiftTemplateModel.tenant_id == tenant_id, ShiftTemplateModel.active.is_(True)))).all()
                available = cls._calendar_availability([machine], calendars,
                    {int(row.id): {"shifts": row.shifts or []} for row in templates},
                    task.start_at, max(1, ceil((task.end_at - task.start_at).total_seconds() / 60)))
                segments = [(max(start, task.start_at), min(end, task.end_at))
                    for start, end in available.get(machine.id, []) or []
                    if start < task.end_at and end > task.start_at]
                if not segments or segments[0][0] != task.start_at or segments[-1][1] != task.end_at:
                    raise CustomException(msg="调整时窗未落在已维护的生产班次内", status_code=400)
                await session.execute(delete(ScheduleTaskSegmentModel).where(
                    ScheduleTaskSegmentModel.tenant_id == tenant_id,
                    ScheduleTaskSegmentModel.task_id == task.id))
                for number, (start, end) in enumerate(segments, 1):
                    session.add(ScheduleTaskSegmentModel(tenant_id=tenant_id, task_id=task.id,
                        segment_no=number, machine_id=task.machine_id, start_at=start, end_at=end,
                        processing_minutes=max(1, int((end - start).total_seconds() // 60)),
                        created_time=datetime.now(timezone.utc)))
                results.append(result)
            await session.flush()
            await cls._assert_dye_changeover(session, tenant_id, tasks, adjusted_machines, rules)
            # 对同一批次（含合缸成员）的有效工序检查先后顺序，不能把织造移到染色前。
            invalid = await session.scalar(text("""
                WITH members AS (
                    SELECT id task_id,batch_id FROM xinlan_schedule_task WHERE tenant_id=:tenant
                    UNION SELECT task_id,batch_id FROM xinlan_schedule_task_batch WHERE tenant_id=:tenant
                )
                SELECT count(*) FROM members a JOIN members b ON a.batch_id=b.batch_id
                JOIN xinlan_schedule_task x ON x.id=a.task_id
                JOIN xinlan_schedule_task y ON y.id=b.task_id AND y.plan_id=x.plan_id
                JOIN xinlan_process_operation px ON px.id=x.process_operation_id
                JOIN xinlan_process_operation py ON py.id=y.process_operation_id
                WHERE (x.id=ANY(CAST(:ids AS BIGINT[])) OR y.id=ANY(CAST(:ids AS BIGINT[])))
                  AND x.tenant_id=:tenant AND y.tenant_id=:tenant AND px.seq_no<py.seq_no
                  AND upper(x.status) NOT IN ('CANCELLED','CANCELED')
                  AND upper(y.status) NOT IN ('CANCELLED','CANCELED') AND x.end_at + coalesce(px.min_transfer_minutes,0)*interval '1 minute'>y.start_at
            """), {"tenant": tenant_id, "ids": ids})
            if invalid:
                raise CustomException(msg="调整后工序先后顺序冲突，整批未保存", status_code=400)
            await cls._refresh_preparation_after_adjustment(session, tenant_id, tasks)
            return {"tasks": results}

    @classmethod
    async def adjust_task(
        cls,
        session: AsyncSession,
        tenant_id: str,
        task_id: int,
        data: ScheduleAdjustSchema,
        operator_id: int | None,
        operator_roles: list[str] | None = None,
        *,
        _manual_locked: bool = False,
    ) -> dict:
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                              {"key": f"formal-schedule:{tenant_id}"})
        from .mes_dispatch import assert_not_dispatched
        await assert_not_dispatched(session, tenant_id, [task_id])
        task = await cls._get_task(session, tenant_id, task_id)
        if task.lock_state == "LOCKED" and not _manual_locked:
            raise CustomException(msg="已锁定的排产任务不能直接调整", status_code=400)
        await assert_plan_quantities(session, tenant_id, task.plan_id)
        before = cls._task_audit_value(task)
        if data.machine_id is not None:
            task.machine_id = data.machine_id
        if data.start_at is not None:
            task.start_at = data.start_at
        if data.end_at is not None:
            task.end_at = data.end_at
        # The final time window may combine an existing value with a new request value.
        # 因此不能只依赖 schema 中“同时传入两个时间”的校验。
        if task.start_at is not None and task.end_at is not None and task.end_at <= task.start_at:
            raise CustomException(msg="排产任务结束时间必须晚于开始时间", status_code=400)
        if task.machine_id is None:
            raise CustomException(msg="任务未分配设备，不能调整", status_code=400)
        machine = await session.scalar(select(MachineModel).where(MachineModel.id == task.machine_id, MachineModel.tenant_id == tenant_id))
        if machine is None or machine.status != "AVAILABLE":
            raise CustomException(msg="目标设备不可用，不能调整", status_code=400)
        support_resources = await cls._task_support_resources(session, tenant_id, task, machine)
        await cls._validate_selected_beam_duration(session, tenant_id, task, machine)
        reservation_specs = cls._reservation_specs(machine, support_resources)
        await cls._lock_reservation_resources(session, tenant_id, reservation_specs)
        if not _manual_locked:
            await cls._assert_dye_changeover(session, tenant_id, [task], {machine.id: machine})
        locked_tasks = (
            await session.scalars(
                select(ScheduleTaskModel).where(
                    ScheduleTaskModel.tenant_id == tenant_id,
                    ScheduleTaskModel.lock_state == "LOCKED",
                )
            )
        ).all()
        reservations = (
            await session.scalars(cls._active_held_reservations(tenant_id))
        ).all()
        conflict_codes: list[str] = []
        for resource_type, resource_code in support_resources:
            if cls._has_reservation_conflict(
                resource_type,
                resource_code,
                (
                    getattr(task, "_beam_reserved_from", task.start_at)
                    if resource_type == "BEAM"
                    else getattr(task, "_reed_reserved_from", task.start_at)
                    if resource_type == "COMB"
                    else task.start_at
                ),
                getattr(task, "_reed_reserved_to", task.end_at) if resource_type == "COMB" else task.end_at,
                reservations,
                task.id,
            ):
                conflict_codes.append(resource_code)
        if conflict_codes:
            raise CustomException(
                msg=f"调整后的资源 {'、'.join(conflict_codes)} 与其他任务冲突，禁止保存",
                status_code=400,
            )
        calendars = (
            await session.scalars(
                select(ResourceCalendarModel).where(
                    ResourceCalendarModel.tenant_id == tenant_id,
                    ResourceCalendarModel.resource_type == "MACHINE",
                    ResourceCalendarModel.calendar_type.in_(("MAINTENANCE", "STOP", "HOLIDAY")),
                )
            )
        ).all()
        if cls._has_resource_conflict(machine, task.start_at, task.end_at, locked_tasks, reservations, calendars, task.id):
            raise CustomException(msg="调整后的设备时间窗与锁定占用或停机日历冲突", status_code=400)
        plan = await cls._get_plan(session, tenant_id, task.plan_id)
        if plan.status == "CONFIRMED" or any(
            reservation.task_id == task.id for reservation in reservations
        ):
            cls._sync_task_reservations(
                session,
                tenant_id,
                task,
                reservation_specs,
                reservations,
            )
        now = datetime.now(timezone.utc)
        task.updated_time = now
        task.version = (task.version or 0) + 1
        after = cls._task_audit_value(task)
        session.add(
            ScheduleChangeAuditModel(
                tenant_id=tenant_id,
                tenant_name=task.tenant_name,
                plan_id=task.plan_id,
                task_id=task.id,
                change_type="TASK_ADJUST",
                before_json=before,
                after_json=after,
                reason_text=(
                    f"{data.reason}（冲突资源：{'、'.join(conflict_codes)}）"
                    if conflict_codes
                    else data.reason
                ),
                operated_by=operator_id,
                operated_at=now,
                created_time=now,
            )
        )
        await session.flush()
        if not _manual_locked:
            await cls._refresh_preparation_after_adjustment(session, tenant_id, [task])
        # 审计存储格式不改变任务接口原有的数值、时间类型。
        return cls._task_out(task)

    @staticmethod
    def _as_utc(value: datetime | None, fallback: datetime) -> datetime:
        """统一时间时区，避免数据库时间和前端 ISO 时间比较时报错。"""
        if value is None:
            return fallback
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @staticmethod
    def _window_minutes(start_at: datetime, end_at: datetime, from_at: datetime, to_at: datetime) -> int:
        """计算两个时间窗口的交集分钟数。"""
        start = max(start_at, from_at)
        end = min(end_at, to_at)
        return max(0, int((end - start).total_seconds() // 60))

    # 协议 §10.2 要求织轴自染色起持续占用到织造结束，§11.2 要求钢筘只占用织造时窗。
    # 工序主数据没有可用的类别字段（operation_category 全为 PRODUCTION），只能按工序
    # 编码识别，编码缺失时回退到工序名称关键字。
    _DYE_OPERATION_CODES = frozenset({"OP-002", "OP-101", "OP-102"})
    _WEAVE_OPERATION_CODES = frozenset({"OP-001"})
    _DYE_NAME_KEYWORDS = ("染色", "片染", "束染")
    _WEAVE_NAME_KEYWORDS = ("织造", "织布")

    @classmethod
    def _operation_role(cls, operation_code: str | None, operation_name: str | None) -> str | None:
        """判断工序在织轴/钢筘占用中的角色：DYE、WEAVE，或 None 表示不占用。"""
        code = (operation_code or "").strip().upper()
        name = (operation_name or "").strip()
        if code in cls._DYE_OPERATION_CODES or any(word in name for word in cls._DYE_NAME_KEYWORDS):
            return "DYE"
        if code in cls._WEAVE_OPERATION_CODES or any(word in name for word in cls._WEAVE_NAME_KEYWORDS):
            return "WEAVE"
        return None

    @staticmethod
    def _is_frozen_task(task: ScheduleTaskModel) -> bool:
        """已锁定或已在执行的任务不可被插单挤动（协议 §13.2 执行事实优先）。

        MES 已下发的任务按 §12.6 默认处于锁定态，因此 lock_state 已覆盖该情形。
        """
        if (task.lock_state or "").upper() == "LOCKED":
            return True
        return (task.status or "").upper() in {"RUNNING", "IN_PROGRESS", "STARTED", "COMPLETED", "DONE"}

    @staticmethod
    def _normalize_spec(value: str | None) -> str:
        """钢筘规格在台账里混用「·」和「/」分隔，比对前先归一，避免误判可用量为 0。"""
        return " ".join((value or "").replace("/", "·").split())

    @classmethod
    async def _comb_spec_capacity(
        cls,
        session: AsyncSession,
        tenant_id: str,
        specification: str,
        start_at: datetime | None,
        end_at: datetime | None,
        exclude_task_id: int | None = None,
        extra_reservations: list | None = None,
    ) -> dict[str, Decimal]:
        """按协议 §11 计算钢筘规格在目标时窗内的数量。

        钢筘是数量资源，不再把 comb_code 当作互斥资源。库存总量包含台账
        的全部规格行；已开工任务的预占与在机数量取大值去重，未开工预占全额扣减。
        extra_reservations 用于同一确认事务尚未 flush 的任务，避免方案内多个任务绕过数量约束。
        """
        spec = cls._normalize_spec(specification)
        sql_spec = spec.replace(" ", "")
        row = (
            await session.execute(
                text(
                    """
                    SELECT COALESCE(SUM(COALESCE(inventory_qty, 0)), 0) AS inventory_qty,
                           COALESCE(SUM(COALESCE(in_machine_qty, 0)), 0) AS in_machine_qty
                    FROM public.xinlan_comb
                    WHERE tenant_id = :tenant_id
                      AND replace(replace(COALESCE(specification, ''), '/', '·'), ' ', '') = :spec
                    """
                ),
                {"tenant_id": tenant_id, "spec": sql_spec},
            )
        ).mappings().one()
        held_mounted_qty = Decimal("0")
        if start_at is not None and end_at is not None:
            held = (
                await session.execute(
                    text(
                        """
                        SELECT r.task_id, r.resource_code, r.resource_specification,
                               COALESCE(r.reserved_qty, 1) AS reserved_qty,
                               r.reserved_from, r.reserved_to,
                               t.lock_state AS task_lock_state, t.status AS task_status
                        FROM public.xinlan_resource_reservation r
                        LEFT JOIN public.xinlan_comb c
                          ON c.tenant_id = r.tenant_id AND c.comb_code = r.resource_code
                        JOIN public.xinlan_schedule_task t
                          ON t.tenant_id = r.tenant_id AND t.id = r.task_id
                        JOIN public.xinlan_schedule_plan p
                          ON p.tenant_id = t.tenant_id AND p.id = t.plan_id
                        WHERE r.tenant_id = :tenant_id
                          AND r.resource_type = 'COMB'
                          AND r.status = 'HELD'
                          AND t.status NOT IN ('CANCELLED', 'CANCELED')
                          AND p.status NOT IN ('CANCELLED', 'CANCELED')
                          AND (replace(replace(COALESCE(r.resource_specification, ''), '/', '·'), ' ', '') = :spec
                               OR (r.resource_specification IS NULL
                                   AND replace(replace(COALESCE(c.specification, ''), '/', '·'), ' ', '') = :spec))
                          AND r.reserved_from < :end_at
                          AND r.reserved_to > :start_at
                        """
                    ),
                    {
                        "tenant_id": tenant_id,
                        "spec": sql_spec,
                        "start_at": start_at,
                        "end_at": end_at,
                    },
                )
            ).mappings().all()
            held_qty = Decimal("0")
            held_mounted_qty = Decimal("0")
            for item in held:
                if exclude_task_id is not None and int(item["task_id"]) == int(exclude_task_id):
                    continue
                qty = Decimal(str(item["reserved_qty"] or 1))
                held_qty += qty
                # 已开工任务的钢筘可能已被计入台账在机数量，两边取大值防重复扣减。
                if str(item["task_status"] or "").upper() in {"RUNNING", "IN_PROGRESS", "STARTED", "COMPLETED", "DONE"}:
                    held_mounted_qty += qty
        for item in extra_reservations or []:
            if isinstance(item, dict):
                resource_type = item.get("resource_type")
                item_specification = item.get("resource_specification")
                item_code = item.get("resource_code")
                item_task_id = item.get("task_id")
                item_from = item.get("reserved_from")
                item_to = item.get("reserved_to")
                item_qty = item.get("reserved_qty")
            else:
                resource_type = getattr(item, "resource_type", None)
                item_specification = getattr(item, "resource_specification", None)
                item_code = getattr(item, "resource_code", None)
                item_task_id = getattr(item, "task_id", None)
                item_from = getattr(item, "reserved_from", None)
                item_to = getattr(item, "reserved_to", None)
                item_qty = getattr(item, "reserved_qty", None)
            if resource_type != "COMB":
                continue
            item_spec = cls._normalize_spec(item_specification or item_code)
            if item_spec != spec or start_at is None or end_at is None:
                continue
            if item_task_id == exclude_task_id:
                continue
            if cls._overlaps(start_at, end_at, item_from, item_to):
                held_qty += Decimal(str(item_qty or 1))
        inventory_qty = Decimal(str(row["inventory_qty"] or 0))
        in_machine_qty = Decimal(str(row["in_machine_qty"] or 0))
        idle_qty = max(Decimal("0"), inventory_qty - in_machine_qty)
        # 已开工任务的 HELD 和在机数量可能指同一批钢筘：取大值，再把未开工预占全额扣掉，
        # 避免「在机 + 预占」把同一把钢筘算两次。
        held_pending_qty = max(Decimal("0"), held_qty - held_mounted_qty)
        unavailable_qty = max(in_machine_qty, held_mounted_qty) + held_pending_qty
        return {
            "inventory_qty": inventory_qty,
            "in_machine_qty": in_machine_qty,
            "idle_qty": idle_qty,
            "held_qty": held_qty,
            "held_mounted_qty": held_mounted_qty,
            "available_qty": max(Decimal("0"), inventory_qty - unavailable_qty),
        }

    @classmethod
    def _simulate_pushback(
        cls,
        insert_windows: list[tuple[int, datetime, datetime]],
        movable_tasks: list[ScheduleTaskModel],
        frozen_tasks: list[ScheduleTaskModel],
        reservations: list[ScheduleResourceReservationModel],
        calendars: list[ResourceCalendarModel],
        machines_by_id: dict[int, MachineModel],
    ) -> list[dict]:
        """把插单窗口和已锁计划当作固定占用，重排可挤动任务，算出真实后移量。

        插单优先于未锁定的试排任务，因此这些任务需要顺延；已锁定任务保持不动。
        逐台设备按原开始时间顺序重排，前一条任务的新窗口成为后一条的阻塞项，
        从而体现同机任务的级联后移。
        """
        results: list[dict] = []
        replaced_by_machine: dict[int, list] = {}
        for task in sorted(movable_tasks, key=lambda item: (item.start_at, item.id)):
            machine = machines_by_id.get(task.machine_id)
            if machine is None or task.start_at is None or task.end_at is None:
                continue
            blockers = [
                SimpleNamespace(machine_id=machine_id, start_at=start_at, end_at=end_at)
                for machine_id, start_at, end_at in insert_windows
                if machine_id == machine.id
            ]
            blockers.extend(item for item in frozen_tasks if item.machine_id == machine.id)
            blockers.extend(replaced_by_machine.get(machine.id, []))
            duration = max(1, int((task.end_at - task.start_at).total_seconds() // 60))
            window = cls._find_available_window(
                machine, task.start_at, duration, blockers, reservations, calendars
            )
            if window is None:
                results.append({
                    "task_id": task.id,
                    "task_no": task.task_no,
                    "machine_id": machine.id,
                    "machine_code": machine.machine_code,
                    "original_start_at": task.start_at,
                    "original_end_at": task.end_at,
                    "new_start_at": None,
                    "new_end_at": None,
                    "delay_minutes": None,
                    "status": "UNPLACED",
                })
                continue
            new_start, new_end = window
            replaced_by_machine.setdefault(machine.id, []).append(
                SimpleNamespace(machine_id=machine.id, start_at=new_start, end_at=new_end)
            )
            delay = max(0, int((new_end - task.end_at).total_seconds() // 60))
            if delay == 0:
                continue
            results.append({
                "task_id": task.id,
                "task_no": task.task_no,
                "machine_id": machine.id,
                "machine_code": machine.machine_code,
                "original_start_at": task.start_at,
                "original_end_at": task.end_at,
                "new_start_at": new_start,
                "new_end_at": new_end,
                "delay_minutes": delay,
                "status": "DELAYED",
            })
        return results

    @staticmethod
    def _beam_cycle_facts(beam):
        return {key: getattr(beam, attribute, None) for key, attribute in {
            "actual_off_machine_at": "actual_off_machine_at", "expected_return_at": "expected_return_at",
            "actual_return_at": "actual_return_at", "outsourced": "occupancy_is_outsourced",
            "cycle_started_at": "cycle_started_at", "current_cycle_id": "occupancy_cycle_id",
            "event_cycle_id": "actual_event_cycle_id",
        }.items()}

    @staticmethod
    async def _beam_demand_from_history(
        session: AsyncSession,
        tenant_id: str,
        beam_type: str | None,
        beam_spec: str | None,
        dye_meters: Decimal,
        *, product_category: str | None = None, yarn_spec: str | None = None,
    ) -> dict:
        """按协议 §10.3 计算本次织轴需求数量。

        单轴米数为同产品分类同原纱的逐批「染色米数/实际空轴数」算术均值。
        缺少匹配历史按用户确认的兼容口径使用原台账分级算术均值，保留来源审计。
        """
        basis: dict = {
            "product_category": product_category,
            "yarn_spec": yarn_spec,
            "beam_type": beam_type,
            "beam_spec": beam_spec,
            "dye_meters": float(dye_meters),
            "sample_count": 0,
            "meters_per_beam": None,
            "basis_level": None,
            "qty": 0,
            "formula": None,
            "status": "NO_BASIS",
        }
        if dye_meters <= 0:
            return basis
        statistics = await beam_meters_statistics(session, tenant_id, product_category=product_category, yarn_spec=yarn_spec)
        picked = pick_beam_meters(statistics, product_category=product_category, yarn_spec=yarn_spec)
        if not picked["meters"]:
            history_reason = picked.get('reason') or 'NO_HISTORY'
            picked = await ledger_mean_fallback(session, tenant_id, beam_type, beam_spec)
            if picked.get('meters'):
                basis.update({k: picked[k] for k in ('basis_source', 'compatibility_fallback', 'source', 'sample_rule', 'warning')})
                basis['sample_values'] = picked['sample_values']
                basis['history_status'] = history_reason
        if not picked["meters"]:
            basis["status"] = "NO_HISTORY"
            basis['reason'] = 'NO_MATCHED_HISTORY_OR_VALID_LEDGER_SAMPLES'
            return basis
        qty = beam_demand_quantity(dye_meters, picked)
        basis.update({
            "sample_ids": picked.get("sample_ids", []),
            "sample_revisions": picked.get("sample_revisions", []),
            "rule_version": picked.get("rule_version"),
            "sample_count": picked["sample_count"],
            "meters_per_beam": picked["meters"],
            "basis_level": picked["level_label"],
            "qty": int(qty),
            "formula": (
                f"本次 {dye_meters} 米 ÷ 单轴米数 {picked['meters']} 米"
                f"（{picked['level_label']}，{picked['sample_count']} "
                f"{'根台账样本' if picked.get('compatibility_fallback') else '批历史样本'}）向上取整 = {qty} 根"
            ),
            "status": "OK",
        })
        basis.setdefault('basis_source', 'MATCHED_BATCH_HISTORY')
        basis.setdefault('compatibility_fallback', False)
        return basis

    @classmethod
    async def _check_insert_yarn(
        cls,
        session: AsyncSession,
        tenant_id: str,
        *,
        batch_id: int,
        quantity: Decimal,
        use_start_at: datetime | None,
    ) -> dict:
        """插单试算的纱线供给校验（协议 §4.5）。

        需求：优先按订单工艺卡（含批次冻结的选纱快照）的用纱量折算，没有工艺卡时回退产品
        BOM 定额，并且一律按**插单数量**折算，而不是按批次原数量。
        可用：与染色资源接口同一实现——现货 + 筒脚料（受系统设置开关）+ 采购待到按 §7.2
        顺位预支 − 截止计划用料时间的其他订单预占；本订单自身的备纱预占不重复扣减。
        """
        result: dict = {
            "items": [],
            "status": "NO_BASIS",
            "blocked": False,
            "basis": None,
            "required_qty": Decimal(0),
            "available_qty": Decimal(0),
            "gap_qty": Decimal(0),
            "reasons": [],
            "warnings": [],
        }
        context = (
            await session.execute(
                text(
                    """
                    SELECT DISTINCT ON (pb.id)
                           pb.id AS batch_id, pb.batch_no, pb.quantity AS batch_quantity,
                           pb.selected_yarns, pb.route_id,
                           po.production_order_no,
                           sol.product_id, sol.line_no,
                           sol.quantity AS sales_order_line_quantity,
                           so.sales_order_no,
                           card.production_quantity AS order_card_quantity,
                           card.warp_yarns, card.weft_yarns,
                           param.warp_material_id, param.weft_material_id
                    FROM public.xinlan_production_batch AS pb
                    JOIN public.xinlan_production_order AS po
                      ON po.tenant_id = pb.tenant_id AND po.id = pb.production_order_id
                    LEFT JOIN public.xinlan_sales_order_line AS sol
                      ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
                    LEFT JOIN public.xinlan_sales_order AS so
                      ON so.tenant_id = sol.tenant_id AND so.id = sol.sales_order_id
                    LEFT JOIN public.xinlan_product AS p
                      ON p.tenant_id = sol.tenant_id AND p.id = sol.product_id
                    LEFT JOIN LATERAL (
                        SELECT oo.production_quantity, oo.warp_yarns, oo.weft_yarns
                        FROM public.xinlan_original_order oo
                        WHERE oo.tenant_id = po.tenant_id
                          AND oo.order_no = so.sales_order_no
                          AND oo.source_detail_key = sol.source_detail_key
                          AND (
                              upper(trim(COALESCE(oo.production_product_no,
                                                      oo.order_product_no)))
                                 = upper(trim(p.product_code))
                          )
                        ORDER BY (oo.seq_no = sol.line_no) DESC NULLS LAST,
                                 oo.seq_no NULLS LAST, oo.id
                        LIMIT 1
                    ) card ON TRUE
                    LEFT JOIN public.xinlan_product_scheduling_parameter AS param
                      ON param.tenant_id = pb.tenant_id
                     AND param.product_id = sol.product_id
                     AND param.route_id = pb.route_id
                     AND param.status = 'ACTIVE'
                    WHERE pb.tenant_id = :tenant_id AND pb.id = :batch_id
                    ORDER BY pb.id, param.effective_from DESC NULLS LAST, param.id DESC
                    """
                ),
                {"tenant_id": tenant_id, "batch_id": batch_id},
            )
        ).mappings().first()
        if context is None:
            result["warnings"].append("未找到插单批次的订单与用纱主数据，本次未做纱线校验。")
            return result
        context = dict(context)
        # 需求一律按插单数量折算：两个定额函数都按 context["batch_quantity"] 线性放大。
        context["batch_quantity"] = quantity

        order_yarns = cls._order_yarn_rows(context)
        material_by_code = await cls._material_ids_by_yarn_code(session, tenant_id, order_yarns)
        material_roles: dict[int, list[str]] = {}
        for yarn in order_yarns:
            if yarn.get("material_id") is None:
                resolved = material_by_code.get(cls._yarn_material_code(yarn).casefold())
                if resolved is not None:
                    yarn["material_id"] = resolved
            if yarn.get("material_id") is not None:
                role = "经纱" if str(yarn.get("role") or "").upper() == "WARP" else "纬纱"
                material_roles.setdefault(int(yarn["material_id"]), []).append(role)

        required_by_material = cls._order_card_required_by_material(context, order_yarns, material_by_code)
        basis = "订单工艺卡用纱"
        if not required_by_material:
            product_id = int(context["product_id"] or 0)
            bom_items = (await cls._bom_items_by_product(session, tenant_id, [product_id])).get(product_id, [])
            required_by_material = cls._yarn_required_by_material(context, bom_items)
            basis = "产品 BOM 定额"
        if not required_by_material:
            result["warnings"].append(
                "该批次既没有订单工艺卡用纱，也没有有效的纱线 BOM 定额，本次未做纱线校验。"
            )
            return result

        material_ids = sorted(set(required_by_material))
        resource_rules = (
            await get_json_param("xinlan_operational_rules", session, tenant_id=tenant_id)
        ).get("resource") or {}
        supply = await cls._load_yarn_supply(
            session,
            tenant_id,
            material_ids,
            leftover_usable=rule_flag(resource_rules.get("leftover_usable", True)),
            purchase_inbound_usable=rule_flag(resource_rules.get("purchase_inbound_usable", True)),
        )
        reserved_rows_by_material = supply["reserved_rows_by_material"]
        pledges = cls._pledge_purchase_inbound(
            inbound_rows_by_material=supply["inbound_rows_by_material"],
            reserved_rows_by_material=reserved_rows_by_material,
            stock_by_material=supply["stock_by_material"],
            leftover_by_material=supply["leftover_by_material"],
        )
        own_reservation_keys = cls._own_reservation_keys(context["production_order_no"])
        own_root = cls._order_root_key(context["production_order_no"])
        cutoff = use_start_at or datetime.now(timezone.utc)

        items: list[dict] = []
        gap_total = Decimal(0)
        available_total = Decimal(0)
        required_total = Decimal(0)
        blocked = False
        for material_id in material_ids:
            material = supply["material_by_id"].get(material_id) or {}
            unit = str(material.get("quantity_unit") or "kg")
            stock = Decimal(str(supply["stock_by_material"].get(material_id, 0) or 0))
            leftover = Decimal(str(supply["leftover_by_material"].get(material_id, 0) or 0))
            inbound = Decimal(str(pledges.get((material_id, own_root), Decimal(0)) or 0))
            reserved = sum(
                (
                    Decimal(str(row.get("open_reserved_qty", row.get("reserved_qty")) or 0))
                    for row in reserved_rows_by_material.get(material_id, [])
                    if row.get("planned_use_at") is not None
                    and row["planned_use_at"] <= cutoff
                    and str(row.get("production_order_no") or "").strip().casefold()
                    not in own_reservation_keys
                ),
                Decimal(0),
            )
            own_picked = sum(
                (
                    Decimal(str(row.get("picked_offset_qty") or 0))
                    for row in reserved_rows_by_material.get(material_id, [])
                    if str(row.get("production_order_no") or "").strip().casefold()
                    in own_reservation_keys
                ),
                Decimal(0),
            )
            required_qty = Decimal(str(required_by_material[material_id]))
            net = max(stock + leftover + inbound + own_picked - reserved, Decimal(0))
            shortage = max(Decimal(0), required_qty - net)
            synced = supply["inventory_rows_by_material"].get(material_id, 0) > 0
            row = {
                "material_id": material_id,
                "material_code": material.get("material_code"),
                "material_name": material.get("material_name") or "原纱",
                "specification": material.get("specification"),
                "quantity_unit": unit,
                "roles": sorted(set(material_roles.get(material_id, []))),
                "required_qty": required_qty,
                "available_qty": net,
                "stock_qty": stock,
                "leftover_qty": leftover,
                "picked_qty": own_picked,
                "inbound_qty": inbound,
                "reserved_qty": reserved,
                "gap_qty": shortage,
                "coverage_percent": (
                    float(min(Decimal(100), net / required_qty * Decimal(100)))
                    if required_qty > 0
                    else None
                ),
                "status": "NO_DATA" if not synced else "BLOCKED" if is_effective_shortage(shortage, required_qty) else "OK",
            }
            row["basis"] = (
                f"需求 {required_qty:.2f} {unit}（{basis}×{quantity} 米折算）；"
                f"可用 = 现货 {stock:.2f} + 筒脚 {leftover:.2f} + 本单已领 {own_picked:.2f}"
                f" + 待到预支 {inbound:.2f}"
                f" − 他单开放预占 {reserved:.2f} = {net:.2f} {unit}"
            )
            items.append(row)
            required_total += required_qty
            available_total += net
            if not synced:
                result["warnings"].append(
                    f"{row['material_name']}（{row['material_code'] or '编码待维护'}）没有库存快照，"
                    "本次未做该物料的纱线硬校验。"
                )
                continue
            gap_total += shortage
            if row["status"] == "BLOCKED":
                blocked = True
                result["reasons"].append(
                    f"纱线不足：{row['material_name']}（{row['material_code'] or '编码待维护'}）"
                    f"需求 {required_qty:.2f} {unit}，试算时窗内可用 {net:.2f} {unit}，缺口 {shortage:.2f} {unit}"
                )

        result["items"] = items
        result["basis"] = basis
        result["required_qty"] = required_total
        result["available_qty"] = available_total
        result["gap_qty"] = gap_total
        result["blocked"] = blocked
        result["status"] = "BLOCKED" if blocked else "NO_DATA" if not items or all(
            item["status"] == "NO_DATA" for item in items
        ) else "OK"
        return result

    @classmethod
    async def _check_insert_resources(
        cls,
        session: AsyncSession,
        tenant_id: str,
        product_id: int,
        route_id: int,
        dye_meters: Decimal,
        beam_span: tuple[datetime, datetime] | None,
        reed_span: tuple[datetime, datetime] | None,
        reservations: list[ScheduleResourceReservationModel],
    ) -> dict:
        """校验目标时窗内织轴编号与钢筘规格数量是否够用（协议 §10.6 / §11.3 硬约束）。

        织轴按编号级校验可用根数，钢筘按「库存总量 − 数采在机数量 − 时窗内已预占把数」
        校验规格数量。织轴占用跨染色到织造，钢筘只占用织造时窗。
        """
        result: dict = {
            "beam": None,
            "reed": None,
            "blocked": False,
            "turnover_buffer_minutes": 0,
            "warnings": [],
            "reasons": [],
        }
        if beam_span is None and reed_span is None:
            result["warnings"].append("该工艺路线不含染色或织造工序，本次插单不占用织轴和钢筘。")
            return result

        # 钢筘的库存总量、在机数量和周转缓冲只存在于数据库列，ORM 未映射，用原生 SQL 读取。
        param = (
            await session.execute(
                text(
                    """
                    SELECT p.beam_id, p.comb_id, p.beam_type, p.reed_specification,
                           product.product_category, warp.specification AS yarn_spec,
                           p.required_reed_qty, p.turnover_buffer_minutes,
                           beam.beam_code AS preferred_beam_code,
                           beam.specification AS preferred_beam_specification,
                           comb.comb_code AS preferred_comb_code,
                           comb.specification AS preferred_comb_specification
                    FROM public.xinlan_product_scheduling_parameter AS p
                    JOIN public.xinlan_product product ON product.tenant_id=p.tenant_id AND product.id=p.product_id
                    LEFT JOIN public.xinlan_material warp ON warp.tenant_id=p.tenant_id AND warp.id=p.warp_material_id
                    LEFT JOIN public.xinlan_beam AS beam
                      ON beam.tenant_id = p.tenant_id AND beam.id = p.beam_id
                    LEFT JOIN public.xinlan_comb AS comb
                      ON comb.tenant_id = p.tenant_id AND comb.id = p.comb_id
                    WHERE p.tenant_id = :tenant_id
                      AND p.product_id = :product_id
                      AND p.route_id = :route_id
                      AND p.status = 'ACTIVE'
                    ORDER BY p.effective_from DESC NULLS LAST, p.id DESC
                    LIMIT 1
                    """
                ),
                {"tenant_id": tenant_id, "product_id": product_id, "route_id": route_id},
            )
        ).mappings().first()
        if param is None:
            result["warnings"].append("产品未维护有效排产参数，无法核对织轴轴型与钢筘规格，本次未做资源硬校验。")
            return result

        # §10.5 / §11.2：织轴了机后、钢筘下机后都还要经过周转缓冲才重新可用，
        # 因此占用时窗的结束点要叠加缓冲，否则会低估与后续计划的冲突。
        rules = await get_json_param("xinlan_operational_rules", session, tenant_id=tenant_id)
        timing_rules = schedule_timing_rules(rules)
        configured_buffer = rules.get("resource", {}).get("beam_turnaround_hours")
        try:
            buffer_minutes = max(0, int(float(configured_buffer) * 60)) if configured_buffer not in (None, "") else int(param["turnover_buffer_minutes"] or 0)
        except (TypeError, ValueError):
            buffer_minutes = int(param["turnover_buffer_minutes"] or 0)
        if beam_span is not None:
            beam_span = (beam_span[0], beam_span[1] + timedelta(minutes=buffer_minutes))
        if reed_span is not None:
            reed_span = (
                reed_span[0] - timedelta(hours=timing_rules["reed_threading_lead_hours"]),
                reed_span[1] + timedelta(hours=timing_rules["reed_turnaround_hours"]),
            )
        result["turnover_buffer_minutes"] = buffer_minutes

        if beam_span is not None:
            demand = await cls._beam_demand_from_history(
                session,
                tenant_id,
                param["beam_type"],
                param["preferred_beam_specification"],
                dye_meters,
                product_category=param["product_category"], yarn_spec=param["yarn_spec"],
            )
            all_beams = (
                await session.scalars(
                    select(BeamModel)
                    .where(BeamModel.tenant_id == tenant_id)
                    .order_by(BeamModel.id)
                )
            ).all()
            ledger_total_count = len(all_beams)
            # 与正式排产同口径（协议 §10.5）：空闲轴，或在目标时窗开始前已完成
            # 「预计了机 + 周转缓冲」的轴都算可用；只按状态枚举会把延期未回写的轴排除在外。
            beams = [
                beam
                for beam in all_beams
                if beam_available_in_window(
                    beam.status,
                    beam.expected_off_machine_at,
                    buffer_minutes,
                    beam_span[0],
                    **cls._beam_cycle_facts(beam),
                )
            ]
            held_beams = [item for item in reservations if item.resource_type == "BEAM"]
            free_beams = [
                beam
                for beam in beams
                if not any(
                    held.resource_code == beam.beam_code
                    and cls._overlaps(beam_span[0], beam_span[1], held.reserved_from, held.reserved_to)
                    for held in held_beams
                )
            ]
            # 排产参数指定的首选织轴排到前面，方便计划员核对是否与正式排产一致。
            free_beams.sort(key=lambda beam: (0 if beam.beam_code == param["preferred_beam_code"] else 1, beam.id))
            min_available = rules.get("resource", {}).get("beam_min_available")
            try:
                min_available = int(float(min_available)) if min_available not in (None, "") else 0
            except (TypeError, ValueError):
                min_available = 0
            if min_available > 0 and len(free_beams) < min_available:
                result["warnings"].append(
                    f"织轴可用数量 {len(free_beams)} 根低于系统设置阈值 {min_available} 根，建议调拨或错峰。"
                )
            need = demand["qty"] if demand["status"] == "OK" else 0
            gap = max(0, need - len(free_beams))
            blocked = demand["status"] != "OK" or gap > 0
            if demand["status"] != "OK":
                result["reasons"].append("缺少同产品分类同原纱的有效逐批历史，无法计算织轴需求，不能正式排产。")
            elif blocked:
                result["reasons"].append(
                    f"织轴不足：目标时窗需求 {need} 根，可用 {len(free_beams)} 根，缺口 {gap} 根"
                )
            result["beam"] = {
                "span": {"from_at": beam_span[0], "to_at": beam_span[1]},
                "demand": demand,
                "preferred_beam_code": param["preferred_beam_code"],
                # 三个数必须同时返回：台账总量只用于说明规模，排产判定只用
                # 当前时窗可用数，避免“台账充足、插单仍不足”的两套口径。
                "ledger_total_count": ledger_total_count,
                "current_available_count": len(free_beams),
                "threshold": min_available,
                "ledger_total": ledger_total_count,
                "current_available": len(free_beams),
                "ledger_available_count": ledger_total_count,
                "window_available_count": len(free_beams),
                "window_available_codes": [beam.beam_code for beam in free_beams][:20],
                "gap": gap,
                "status": "BLOCKED" if blocked else "NO_BASIS" if demand["status"] != "OK" else "OK",
            }
            result["blocked"] = result["blocked"] or blocked

        if reed_span is not None:
            specification = cls._normalize_spec(
                param["reed_specification"] or param["preferred_comb_specification"]
            )
            required = Decimal(str(param["required_reed_qty"] or 0))
            if not specification:
                result["warnings"].append("产品未维护钢筘规格，无法按规格数量校验钢筘可用性。")
            else:
                ledger = (
                    await session.execute(
                        text(
                            """
                            SELECT comb_code, status,
                                   COALESCE(inventory_qty, 0) AS inventory_qty,
                                   COALESCE(in_machine_qty, 0) AS in_machine_qty
                            FROM public.xinlan_comb
                            WHERE tenant_id = :tenant_id
                              AND replace(replace(specification, '/', '·'), ' ', '') = :specification
                            """
                        ),
                        {"tenant_id": tenant_id, "specification": specification.replace(" ", "")},
                    )
                ).mappings().all()
                total_qty = sum((Decimal(str(row["inventory_qty"])) for row in ledger), Decimal("0"))
                in_machine_qty = sum((Decimal(str(row["in_machine_qty"])) for row in ledger), Decimal("0"))
                comb_task_ids = sorted({
                    int(item.task_id)
                    for item in reservations
                    if item.resource_type == "COMB" and item.task_id is not None
                })
                executing_ids: set[int] = set()
                if comb_task_ids:
                    executing_ids = {
                        int(task_id)
                        for task_id, status in (
                            await session.execute(
                                text(
                                    """
                                    SELECT id, status FROM public.xinlan_schedule_task
                                    WHERE tenant_id = :tenant_id AND id = ANY(:ids)
                                    """
                                ),
                                {"tenant_id": tenant_id, "ids": comb_task_ids},
                            )
                        ).all()
                        if str(status or "").upper() in cls.EXECUTING_TASK_STATUS
                    }
                held_count = Decimal("0")
                held_mounted_count = Decimal("0")
                for item in reservations:
                    if not (
                        item.resource_type == "COMB"
                        and cls._normalize_spec(
                            getattr(item, "resource_specification", None) or item.resource_code
                        ) == specification
                        and cls._overlaps(reed_span[0], reed_span[1], item.reserved_from, item.reserved_to)
                    ):
                        continue
                    qty = Decimal(str(item.reserved_qty or 1))
                    held_count += qty
                    # 已开工任务的钢筘可能同时计入台账在机数量，两边取大值防重复扣减。
                    if item.task_id is not None and int(item.task_id) in executing_ids:
                        held_mounted_count += qty
                held_pending_count = max(Decimal("0"), held_count - held_mounted_count)
                idle_qty = max(Decimal("0"), total_qty - in_machine_qty)
                available_qty = max(
                    Decimal("0"),
                    total_qty - max(in_machine_qty, held_mounted_count) - held_pending_count,
                )
                gap = max(Decimal("0"), required - available_qty)
                blocked = required > 0 and gap > 0
                if blocked:
                    result["reasons"].append(
                        f"钢筘不足：规格 {specification} 需求 {required} 把，"
                        f"时窗可用 {available_qty} 把，缺口 {gap} 把"
                    )
                result["reed"] = {
                    "span": {"from_at": reed_span[0], "to_at": reed_span[1]},
                    "specification": specification,
                    "required_qty": float(required),
                    "inventory_qty": float(total_qty),
                    "in_machine_qty": float(in_machine_qty),
                    "idle_qty": float(idle_qty),
                    "held_qty": held_count,
                    "held_mounted_qty": float(held_mounted_count),
                    "available_qty": float(available_qty),
                    "gap": float(gap),
                    "status": "BLOCKED" if blocked else "OK" if required > 0 else "NO_REQUIREMENT",
                }
                result["blocked"] = result["blocked"] or blocked
        return result

    @classmethod
    def _simulate_insert_steps(
        cls,
        *,
        operations: list,
        operation_names: dict[int, tuple[str | None, str | None]],
        mappings: list,
        machines: list,
        precedence_rows: list,
        frozen_tasks: list,
        machine_reservations: list,
        calendars: list,
        earliest: datetime,
        due_at: datetime | None,
        quantity: Decimal,
        product_id: int,
        batch_id: int | None = None,
        capacity_basis: str,
        scope_product_ids: set[int] | None = None,
        high_capacity: bool = True,
        forced_machine: dict[int, int] | None = None,
        production_rates: ProductionRates | None = None,
    ) -> dict:
        """逐工序在已锁计划之外找连续时窗（纯内存，不落库）。

        时长与优先台当量都沿用正式排产口径：每台候选设备各自折算工时，
        非优先台按「晚一天开工」当量参与排序。forced_machine 用于备选方案，把指定
        工序钉到某台设备上；该设备在该工序时窗内排不下时整套方案判不可行。
        """
        simulated: list = []
        operation_tasks: dict[int, SimpleNamespace] = {}
        steps: list[dict] = []
        insert_windows: list[tuple[int, datetime, datetime]] = []
        option_pools: list[tuple[object, list[dict]]] = []
        cursor = earliest
        for operation in operations:
            operation_code, operation_name = operation_names.get(operation.operation_id, (None, None))
            operation_mappings = [
                mapping
                for mapping in mappings
                if mapping.operation_id == operation.operation_id
            ]
            eligible_machines = [
                machine
                for machine in machines
                if cls._machine_matches_operation(
                    machine, operation, operation_mappings,
                    owner_product_id=product_id,
                )
                and (production_rates is None or production_rates.allows(
                    operation.operation_id, product_id, machine.machine_code,
                    batch_id=batch_id,
                    workshop_name=(production_rates.workshop_names.get(getattr(machine, "workshop_id", None))
                        if production_rates else None),
                ))
            ]
            if not eligible_machines:
                if production_rates is not None and operation.operation_id in production_rates.operation_labels:
                    steps.append({
                        "process_operation_id": operation.id,
                        "seq_no": operation.seq_no,
                        "operation_name": operation_name,
                        "operation_role": (
                            "WEAVE" if production_rates.operation_labels[operation.operation_id] == "织造"
                            else "DYE"
                        ),
                        "status": "INFEASIBLE",
                        "reason": (
                            "没有符合产品设备映射且有有效工艺数据的设备。"
                            + production_rates.missing_reason(operation.operation_id)
                        ),
                    })
                    break
                if not cls._has_machine_capability(
                    operation, product_id, mappings, scope_product_ids,
                ):
                    steps.append({
                        "process_operation_id": operation.id,
                        "seq_no": operation.seq_no,
                        "operation_name": operation_name,
                        "operation_role": cls._operation_role(operation_code, operation_name),
                        "status": "SKIPPED",
                        "reason": "该工序在 ERP 中没有对应机台，不占用设备，试算时跳过",
                    })
                    continue
                steps.append({
                    "process_operation_id": operation.id,
                    "seq_no": operation.seq_no,
                    "operation_name": operation_name,
                    "status": "INFEASIBLE",
                    "reason": "映射的设备当前不可用，不能进行插单试算",
                })
                break
            # 与正式排产同一口径：每台候选设备各自折算工时。
            durations = {
                machine.id: cls._machine_minutes(
                    operation, machine, quantity, operation_mappings, capacity_basis,
                    owner_product_id=product_id,
                    production_rates=production_rates,
                    owner_batch_id=batch_id,
                )
                for machine in eligible_machines
            }
            cursor = cls._dependency_earliest(
                operation,
                operation_tasks,
                precedence_rows,
                cursor,
                min(durations.values()),
            )
            candidates = []
            # 与正式排产同一口径：优先机台（PREFERRED）按「晚一天开工」当量参与排序，
            # 优先台排得下就用它，排不下仍落到其他相符设备。
            preferred_ids = cls._preferred_machine_ids(
                operation_mappings, eligible_machines, owner_product_id=product_id,
            )
            for machine in eligible_machines:
                window = cls._find_available_window(
                    machine, cursor, durations[machine.id],
                    frozen_tasks + simulated, machine_reservations, calendars,
                )
                if window:
                    deviation = (
                        cls.PREFERRED_MACHINE_DEVIATION_MINUTES
                        if preferred_ids and machine.id not in preferred_ids
                        else 0
                    )
                    candidates.append((
                        window[0], window[1], durations[machine.id] if high_capacity else 0,
                        deviation, machine.priority_no or 999999, machine, window,
                    ))
            if not candidates:
                steps.append({
                    "process_operation_id": operation.id,
                    "seq_no": operation.seq_no,
                    "operation_name": operation_name,
                    "status": "INFEASIBLE",
                    "reason": "在已锁计划、设备预占和停机日历之外没有找到连续时间窗",
                })
                break
            # 先比较计划开始和预计完工时间，再比较产能；只有时间相同时才使用
            # 优先机台偏好和设备台账顺序。
            ranked = sorted(
                candidates,
                key=lambda item: (item[0], item[1], item[2], item[3], item[4], item[5].id),
            )
            option_pools.append((operation, [
                {
                    "machine_id": item[5].id,
                    "machine_code": item[5].machine_code,
                    "machine_name": item[5].machine_name,
                    "start_at": item[6][0],
                    "end_at": item[6][1],
                    "duration_minutes": item[2],
                }
                for item in ranked
            ]))
            forced_id = (forced_machine or {}).get(operation.id)
            if forced_id is not None:
                chosen = next((item for item in ranked if item[5].id == forced_id), None)
                if chosen is None:
                    steps.append({
                        "process_operation_id": operation.id,
                        "seq_no": operation.seq_no,
                        "operation_name": operation_name,
                        "status": "INFEASIBLE",
                        "reason": "备选设备在本工序的可行时窗内已被占用，这套方案排不下",
                    })
                    break
            else:
                chosen = ranked[0]
            _, _, duration, _, _, machine, (start_at, end_at) = chosen
            steps.append({
                "process_operation_id": operation.id,
                "seq_no": operation.seq_no,
                "operation_name": operation_name,
                "operation_role": cls._operation_role(operation_code, operation_name),
                "machine_id": machine.id,
                "machine_code": machine.machine_code,
                "start_at": start_at,
                "end_at": end_at,
                "duration_minutes": duration,
                "status": "DUE_UNSET" if due_at is None else "ON_TIME" if end_at <= due_at else "LATE",
            })
            insert_windows.append((machine.id, start_at, end_at))
            # 仅作为后续工序的内存占用窗口，不会加入 session。
            placeholder = SimpleNamespace(
                id=-len(simulated) - 1, machine_id=machine.id, start_at=start_at, end_at=end_at
            )
            simulated.append(placeholder)
            operation_tasks[operation.operation_id] = placeholder
            # 缓冲由下一道工序自己的 min_transfer_minutes 承担（见 _dependency_earliest），
            # 与正式排产同口径；在这里按「前道工序」再加一次会双计。
            cursor = end_at

        feasible = len(steps) == len(operations)
        # 末道工序可能是被跳过的无设备工序（没有时间窗），取最后一道真正排入的工序。
        final_end = next((step["end_at"] for step in reversed(steps) if step.get("end_at")), None)
        return {
            "steps": steps,
            "insert_windows": insert_windows,
            "feasible": feasible,
            "final_end": final_end,
            "option_pools": option_pools,
        }

    @classmethod
    def _insert_plan_summary(
        cls,
        label: str,
        steps: list[dict],
        final_end: datetime | None,
        impacted: list[dict],
        due_at: datetime | None,
    ) -> dict:
        """把一套工序安排汇总成备选方案对比行。"""
        machine_codes = [step["machine_code"] for step in steps if step.get("machine_code")]
        delays = [int(item.get("delay_minutes") or 0) for item in impacted]
        return {
            "label": label,
            "machine_text": " + ".join(dict.fromkeys(machine_codes)) or "未分配设备",
            "final_end_at": final_end,
            "on_time": None if due_at is None else final_end is not None and final_end <= due_at,
            "impacted_task_count": len(impacted),
            "max_delay_minutes": max(delays, default=0),
            "steps": steps,
        }

    @classmethod
    async def analyze_insert(
        cls,
        session: AsyncSession,
        tenant_id: str,
        data,
    ) -> dict:
        """在内存中模拟插单，返回建议窗口，不创建方案、任务或资源占用。"""
        batch = (
            await session.execute(
                text(
                    """
                    SELECT b.id, b.tenant_name, b.batch_no, b.route_id, b.quantity,
                           b.material_ready_at, sol.product_id,
                           pr.product_code, po.production_order_no, so.sales_order_no,
                           c.customer_level AS customer_level,
                           po.planning_due_date::timestamp AT TIME ZONE 'Asia/Shanghai' AS promised_due_at
                    FROM public.xinlan_production_batch AS b
                    JOIN public.xinlan_production_order AS po
                      ON po.tenant_id = b.tenant_id AND po.id = b.production_order_id
                    JOIN public.xinlan_sales_order_line AS sol
                      ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
                    JOIN public.xinlan_sales_order AS so
                      ON so.tenant_id = sol.tenant_id AND so.id = sol.sales_order_id
                    LEFT JOIN public.xinlan_customer AS c
                      ON c.tenant_id = so.tenant_id AND c.id = so.customer_id
                    JOIN public.xinlan_product AS pr
                      ON pr.tenant_id = sol.tenant_id AND pr.id = sol.product_id
                    WHERE b.tenant_id = :tenant_id AND b.id = :batch_id
                    """
                ),
                {"tenant_id": tenant_id, "batch_id": data.batch_id},
            )
        ).mappings().first()
        if batch is None:
            raise CustomException(msg="生产批次不存在", status_code=404)

        operational_rules = await get_json_param("xinlan_operational_rules", session, tenant_id=tenant_id)
        now = datetime.now(timezone.utc)
        if data.earliest_start is not None:
            earliest, earliest_source = cls._as_utc(data.earliest_start, now), "USER_INPUT"
        elif batch["material_ready_at"] is not None:
            ready_at = cls._as_utc(batch["material_ready_at"], now)
            # 齐套时间已过去时，机器只能从现在往后排，过去的时窗不可执行。
            if ready_at < now:
                earliest, earliest_source = now, "MATERIAL_READY_PAST"
            else:
                earliest, earliest_source = ready_at, "MATERIAL_READY"
        else:
            earliest, earliest_source = now, "NOW"
        quantity = Decimal(str(data.quantity if data.quantity is not None else batch["quantity"]))
        commitment = batch["promised_due_at"]
        due_at = due_end(commitment) if commitment is not None else None
        due_source = "PROMISED_DATE" if due_at is not None else "MISSING"
        # 允许延期天数以生产订单承诺交期为起点，硬卡交期时保持原截止时间。
        due_delay_days = 0
        if due_at is not None and data.priority != "HARD_DUE":
            due_delay_days = cls._customer_delay_days(operational_rules).get(
                str(batch["customer_level"] or "").strip().upper(), 0,
            )
            due_at = due_at + timedelta(days=due_delay_days)

        operations = (
            await session.scalars(
                select(ProcessOperationModel)
                .where(
                    ProcessOperationModel.tenant_id == tenant_id,
                    ProcessOperationModel.route_id == batch["route_id"],
                    ProcessOperationModel.status == "ACTIVE",
                )
                .order_by(ProcessOperationModel.seq_no, ProcessOperationModel.id)
            )
        ).all()

        operation_names: dict[int, tuple[str | None, str | None]] = {
            row.id: (row.operation_code, row.operation_name)
            for row in (
                await session.scalars(
                    select(OperationModel).where(
                        OperationModel.tenant_id == tenant_id,
                        OperationModel.id.in_({operation.operation_id for operation in operations}),
                    )
                )
            ).all()
        }
        operations = [
            operation for operation in operations
            if operation_names.get(operation.operation_id, (None, None))[0]
            not in cls.UNSCHEDULED_OPERATION_CODES
        ]
        if not operations:
            raise CustomException(msg="生产批次没有可用工艺步骤", status_code=400)

        # 与正式排产一致：候选设备按面料类别展开，同类产品维护过的设备同样可用。
        mapping_scope = await cls._load_mapping_scope(
            session, tenant_id, [batch["product_id"]],
        )
        mappings = (
            await session.scalars(
                select(ProductResourceMappingModel).where(
                    ProductResourceMappingModel.tenant_id == tenant_id,
                    ProductResourceMappingModel.product_id.in_(
                        mapping_scope.get(batch["product_id"]) or {batch["product_id"]}
                    ),
                    ProductResourceMappingModel.status == "ACTIVE",
                )
            )
        ).all()
        precedence_rows = (
            await session.scalars(
                select(ProcessOperationPrecedenceModel).where(
                    ProcessOperationPrecedenceModel.tenant_id == tenant_id,
                    ProcessOperationPrecedenceModel.route_id == batch["route_id"],
                )
            )
        ).all()

        machines = (
            await session.scalars(
                select(MachineModel)
                .where(MachineModel.tenant_id == tenant_id, MachineModel.status == "AVAILABLE")
                .order_by(MachineModel.priority_no, MachineModel.id)
            )
        ).all()
        # 推挤模拟要重排的任务可能落在非 AVAILABLE 设备上，因此另取一份不限状态的设备表。
        machines_by_id = {
            machine.id: machine
            for machine in (
                await session.scalars(select(MachineModel).where(MachineModel.tenant_id == tenant_id))
            ).all()
        }
        tasks = (
            await session.scalars(
                select(ScheduleTaskModel).where(
                    ScheduleTaskModel.tenant_id == tenant_id,
                    ScheduleTaskModel.status.not_in(("CANCELLED", "COMPLETED", "DONE")),
                )
            )
        ).all()
        # 已锁定/执行中的任务冻结避让，未锁定的试排任务允许被插单挤动后顺延。
        frozen_tasks = [task for task in tasks if cls._is_frozen_task(task)]
        movable_tasks = [task for task in tasks if not cls._is_frozen_task(task)]
        movable_ids = {task.id for task in movable_tasks}

        all_reservations = (
            await session.scalars(cls._active_held_reservations(tenant_id))
        ).all()
        # 可挤动任务的设备预占会随任务一起顺延，不能再当作固定阻塞项。
        frozen_reservations = [item for item in all_reservations if item.task_id not in movable_ids]
        machine_reservations = [item for item in frozen_reservations if item.resource_type == "MACHINE"]
        calendars = (
            await session.scalars(
                select(ResourceCalendarModel).where(
                    ResourceCalendarModel.tenant_id == tenant_id,
                    ResourceCalendarModel.resource_type == "MACHINE",
                    ResourceCalendarModel.calendar_type.in_(("MAINTENANCE", "STOP", "HOLIDAY")),
                )
            )
        ).all()

        # 插单试算的工时口径与正式排产一致。
        insert_params = cls._planning_objective_params(operational_rules.get("policy") or {})
        capacity_basis = insert_params["capacity_basis"]
        insert_kwargs = {
            "operations": operations,
            "operation_names": operation_names,
            "mappings": mappings,
            "machines": machines,
            "precedence_rows": precedence_rows,
            "frozen_tasks": frozen_tasks,
            "machine_reservations": machine_reservations,
            "calendars": calendars,
            "earliest": earliest,
            "due_at": due_at,
            "quantity": quantity,
            "product_id": batch["product_id"],
            "capacity_basis": capacity_basis,
            "scope_product_ids": mapping_scope.get(batch["product_id"]),
            "high_capacity": insert_params["high_capacity"],
            "production_rates": await cls._load_production_rates(
                session, tenant_id, operation_names, [batch["product_id"]], batch_rows=[batch],
            ),
            "batch_id": batch["id"],
        }
        simulation = cls._simulate_insert_steps(**insert_kwargs)
        steps = simulation["steps"]
        insert_windows = simulation["insert_windows"]
        feasible = simulation["feasible"]
        final_end = simulation["final_end"]

        # 织轴自染色起持续占用到织造结束（§10.2），钢筘只占用织造时窗（§11.2）。
        beam_span: tuple[datetime, datetime] | None = None
        reed_span: tuple[datetime, datetime] | None = None
        if feasible:
            beam_steps = [step for step in steps if step["operation_role"] in {"DYE", "WEAVE"}]
            weave_steps = [step for step in steps if step["operation_role"] == "WEAVE"]
            if beam_steps:
                beam_span = (
                    min(step["start_at"] for step in beam_steps),
                    max(step["end_at"] for step in beam_steps),
                )
            if weave_steps:
                reed_span = (
                    min(step["start_at"] for step in weave_steps),
                    max(step["end_at"] for step in weave_steps),
                )
        resources = (
            await cls._check_insert_resources(
                session,
                tenant_id,
                batch["product_id"],
                batch["route_id"],
                quantity,
                beam_span,
                reed_span,
                all_reservations,
            )
            if feasible
            else {"beam": None, "reed": None, "blocked": False, "turnover_buffer_minutes": 0, "warnings": [], "reasons": []}
        )
        # 协议 §4.5 要求插单同时看纱线供应：需求按插单数量折算，可用量与染色资源同一口径。
        yarn = (
            await cls._check_insert_yarn(
                session,
                tenant_id,
                batch_id=batch["id"],
                quantity=quantity,
                use_start_at=next(
                    (step["start_at"] for step in steps if step.get("operation_role") == "DYE"),
                    earliest,
                ),
            )
            if feasible
            else {
                "items": [], "status": "NO_BASIS", "blocked": False, "basis": None,
                "required_qty": Decimal(0), "available_qty": Decimal(0), "gap_qty": Decimal(0),
                "reasons": [], "warnings": [],
            }
        )
        resources["blocked"] = bool(resources["blocked"] or yarn["blocked"])
        resources["reasons"] = resources["reasons"] + yarn["reasons"]
        resources["warnings"] = resources["warnings"] + yarn["warnings"]

        impacted = (
            cls._simulate_pushback(
                insert_windows, movable_tasks, frozen_tasks, frozen_reservations, calendars, machines_by_id
            )
            if feasible
            else []
        )
        if impacted:
            context_rows = (
                await session.execute(
                    text(
                        """
                        SELECT t.id, b.batch_no, po.production_order_no, so.sales_order_no,
                               o.operation_name
                        FROM public.xinlan_schedule_task AS t
                        LEFT JOIN public.xinlan_production_batch AS b
                          ON b.tenant_id = t.tenant_id AND b.id = t.batch_id
                        LEFT JOIN public.xinlan_production_order AS po
                          ON po.tenant_id = b.tenant_id AND po.id = b.production_order_id
                        LEFT JOIN public.xinlan_sales_order_line AS sol
                          ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
                        LEFT JOIN public.xinlan_sales_order AS so
                          ON so.tenant_id = sol.tenant_id AND so.id = sol.sales_order_id
                        LEFT JOIN public.xinlan_process_operation AS popt
                          ON popt.id = t.process_operation_id
                        LEFT JOIN public.xinlan_operation AS o
                          ON o.id = popt.operation_id
                        WHERE t.tenant_id = :tenant_id AND t.id = ANY(:task_ids)
                        """
                    ),
                    {"tenant_id": tenant_id, "task_ids": [item["task_id"] for item in impacted]},
                )
            ).mappings().all()
            context_by_task = {row["id"]: row for row in context_rows}
            for item in impacted:
                context = context_by_task.get(item["task_id"])
                item["batch_no"] = context["batch_no"] if context else None
                item["production_order_no"] = context["production_order_no"] if context else None
                item["sales_order_no"] = context["sales_order_no"] if context else None
                item["operation_name"] = context["operation_name"] if context else None

        max_delay_minutes = max((item["delay_minutes"] or 0 for item in impacted), default=0)
        # 备选方案：把前两道「有多个可行候选设备」的工序各自改到次选设备，其余工序用同一套
        # 参数与同一口径重算，并跑同一份推挤模拟，让计划员看到换设备的代价（更晚完工或挤动更多任务）。
        alternatives = [cls._insert_plan_summary("方案A（推荐）", steps, final_end, impacted, due_at)]
        used_signatures = {tuple(step.get("machine_id") for step in steps)}
        variant_index = 1
        if feasible:
            for operation, options in simulation["option_pools"]:
                if variant_index > 2 or len(options) < 2:
                    continue
                alternative = options[1]
                operation_name = (
                    operation_names.get(operation.operation_id, (None, None))[1]
                    or f"第 {operation.seq_no} 道工序"
                )
                variant = cls._simulate_insert_steps(
                    **insert_kwargs, forced_machine={operation.id: alternative["machine_id"]}
                )
                if not variant["feasible"]:
                    continue
                signature = tuple(step.get("machine_id") for step in variant["steps"])
                if signature in used_signatures:
                    continue
                used_signatures.add(signature)
                alternatives.append(cls._insert_plan_summary(
                    f"方案{chr(65 + variant_index)}（{operation_name} 改用 {alternative['machine_code']}）",
                    variant["steps"], variant["final_end"],
                    cls._simulate_pushback(
                        variant["insert_windows"], movable_tasks, frozen_tasks, frozen_reservations,
                        calendars, machines_by_id,
                    ),
                    due_at,
                ))
                variant_index += 1
        can_insert = feasible and not resources["blocked"]
        if resources["reasons"]:
            status = "INFEASIBLE"
            message = "；".join(resources["reasons"]) + "，请调整时窗、拆批错峰或补充资源后再试算。"
        elif not feasible:
            status = "INFEASIBLE"
            message = "没有找到满足设备映射、已锁计划和停机日历的连续时间窗。"
        elif due_at is None:
            status = "DUE_UNSET"
            message = "设备时窗可以排下。订单未设置承诺交期，无法判断能否按期完成。"
        elif final_end is not None and final_end > due_at:
            status = "AT_RISK"
            message = "设备时窗可以排下，但预计完工晚于交期基准，请确认后再正式排产。"
        else:
            status = "ON_TIME"
            message = (
                "该插单可以按期完成，未挤动任何未锁定任务。"
                if not impacted
                else f"该插单可以按期完成，但会顺延 {len(impacted)} 条未锁定任务，最长后移 {round(max_delay_minutes / 60, 1)} 小时。"
            )

        return {
            "batch_id": batch["id"],
            "batch_no": batch["batch_no"],
            "production_order_no": batch["production_order_no"],
            "sales_order_no": batch["sales_order_no"],
            "product_code": batch["product_code"],
            "quantity": quantity,
            "earliest_start": earliest,
            "earliest_start_source": earliest_source,
            "due_at": due_at,
            "due_source": due_source,
            "due_delay_days": due_delay_days,
            "customer_level": batch["customer_level"],
            "priority": data.priority,
            "remark": data.remark,
            "status": status,
            "can_insert": can_insert,
            "final_end_at": final_end,
            "frozen_task_count": len(frozen_tasks),
            "movable_task_count": len(movable_tasks),
            "impacted_task_count": len(impacted),
            "max_delay_minutes": max_delay_minutes,
            "impacted_tasks": impacted,
            "beam_check": resources["beam"],
            "reed_check": resources["reed"],
            "yarn_check": yarn,
            "alternatives": alternatives,
            "turnover_buffer_minutes": resources["turnover_buffer_minutes"],
            "resource_warnings": resources["warnings"],
            "block_reasons": resources["reasons"],
            "steps": steps,
            "message": message,
        }

    @classmethod
    def _daily_machine_load(cls, tasks, calendars, locked_ids, window_from, window_to):
        """按北京时间自然日切分同一统计窗口，跨日任务只计当天交集。"""
        local_tz = timezone(timedelta(hours=8))
        cursor = window_from
        daily = []
        while cursor < window_to:
            midnight = cursor.astimezone(local_tz).replace(hour=0, minute=0, second=0, microsecond=0)
            end = min(window_to, (midnight + timedelta(days=1)).astimezone(timezone.utc))
            # 同一时段的停机、检修日历先取并集，避免重复扣减可用工时。
            intervals = sorted(
                (max(calendar.start_at, cursor), min(calendar.end_at or window_to, end))
                for calendar in calendars
                if calendar.start_at < end and (calendar.end_at or window_to) > cursor
            )
            merged = []
            for start, finish in intervals:
                if merged and start <= merged[-1][1]:
                    merged[-1] = (merged[-1][0], max(merged[-1][1], finish))
                else:
                    merged.append((start, finish))
            blocked = sum(cls._window_minutes(start, finish, cursor, end) for start, finish in merged)
            available = max(0, cls._window_minutes(cursor, end, cursor, end) - blocked)
            planned = sum(cls._window_minutes(task.start_at, task.end_at, cursor, end) for task in tasks)
            locked = sum(cls._window_minutes(task.start_at, task.end_at, cursor, end)
                         for task in tasks if task.id in locked_ids)
            daily.append({
                "date": midnight.date().isoformat(), "from_at": cursor, "to_at": end,
                "available_minutes": available, "planned_minutes": planned, "locked_minutes": locked,
                "load_percent": round(planned / available * 100, 2) if available else (100.0 if planned else 0.0),
            })
            cursor = end
        return daily

    @staticmethod
    def _machine_display_type(machine, workshop):
        model = str(machine.machine_model or "").strip()
        if model:
            return model
        name = str(workshop.workshop_name if workshop else "")
        for process in ("片染", "束染", "浆染", "分经", "整经", "浆纱", "织造", "整理", "检验"):
            if process in name:
                return process
        return {"DYEING": "染色", "WEAVING": "织造", "WARPING": "整经",
                "SIZING": "浆纱", "FINISHING": "整理", "INSPECTION": "检验"}.get(
                    str(machine.machine_type or "").upper(), "工艺未维护")

    @staticmethod
    def _first_machine_gap(intervals, start, end):
        cursor = start
        for blocked_start, blocked_end in sorted(intervals):
            if blocked_end <= cursor:
                continue
            if blocked_start > cursor:
                break
            cursor = max(cursor, blocked_end)
            if cursor >= end:
                return None
        return cursor if cursor < end else None

    @classmethod
    async def get_machine_load(
        cls,
        session: AsyncSession,
        tenant_id: str,
        from_at: datetime | None,
        to_at: datetime | None,
        plan_id: int | None = None,
        plan_ids: list[int] | None = None,
    ) -> list[dict]:
        """按查询窗口实时计算设备负荷，设备无任务时也返回 0%。"""
        selected_plan_ids = [int(value) for value in (plan_ids or []) if int(value) > 0] or None
        now = datetime.now(timezone.utc)
        # 默认今日起14个北京时间自然日，保证监控恰好显示14根逐日柱。
        today = now.astimezone(timezone(timedelta(hours=8))).replace(hour=0, minute=0, second=0, microsecond=0)
        window_from = cls._as_utc(from_at, today.astimezone(timezone.utc))
        window_to = cls._as_utc(to_at, window_from + timedelta(days=14))
        if window_to <= window_from:
            raise CustomException(msg="设备负荷结束时间必须晚于开始时间", status_code=400)

        async def load() -> list[dict]:
            return await cls._get_machine_load_uncached(
                session, tenant_id, from_at, to_at, plan_id, selected_plan_ids
            )

        key = ":".join(
            str(value or "") for value in (
                tenant_id,
                from_at.isoformat() if from_at else "",
                to_at.isoformat() if to_at else "",
                plan_id,
                ",".join(str(value) for value in (selected_plan_ids or [])),
            )
        )
        return await READ_CACHE.get_or_set(f"xinlan:machine-load:{key}", load, ttl=5)

    @classmethod
    async def _get_machine_load_uncached(
        cls, session: AsyncSession, tenant_id: str, from_at: datetime | None,
        to_at: datetime | None, plan_id: int | None, selected_plan_ids: list[int] | None,
    ) -> list[dict]:
        now = datetime.now(timezone.utc)
        # 默认今日起14个北京时间自然日，保证监控恰好显示14根逐日柱。
        today = now.astimezone(timezone(timedelta(hours=8))).replace(hour=0, minute=0, second=0, microsecond=0)
        window_from = cls._as_utc(from_at, today.astimezone(timezone.utc))
        window_to = cls._as_utc(to_at, window_from + timedelta(days=14))
        if window_to <= window_from:
            raise CustomException(msg="设备负荷结束时间必须晚于开始时间", status_code=400)
        machine_rows = (
            await session.execute(
                select(MachineModel, WorkshopModel)
                .outerjoin(
                    WorkshopModel,
                    (WorkshopModel.id == MachineModel.workshop_id)
                    & (WorkshopModel.tenant_id == MachineModel.tenant_id),
                )
                .where(MachineModel.tenant_id == tenant_id)
                .order_by(MachineModel.priority_no, MachineModel.id)
            )
        ).all()
        task_statement = select(ScheduleTaskModel).join(SchedulePlanModel,
            (SchedulePlanModel.id == ScheduleTaskModel.plan_id) &
            (SchedulePlanModel.tenant_id == ScheduleTaskModel.tenant_id)).where(
            SchedulePlanModel.status == "CONFIRMED",
            ScheduleTaskModel.tenant_id == tenant_id,
            ScheduleTaskModel.machine_id.is_not(None),
            ScheduleTaskModel.status.not_in(("CANCELLED", "CANCELED", "COMPLETED", "FINISHED")),
            ScheduleTaskModel.start_at < window_to,
            ScheduleTaskModel.end_at > window_from,
        )
        # Only confirmed plans constitute formal capacity. Explicit filters narrow display,
        # while availability always respects all formal occupancy in this window.
        formal_tasks = (await session.scalars(task_statement)).all()
        tasks = [t for t in formal_tasks if
                 (t.plan_id in selected_plan_ids if selected_plan_ids else
                  t.plan_id == plan_id if plan_id is not None else True)]
        segments = (await session.scalars(select(ScheduleTaskSegmentModel).where(
            ScheduleTaskSegmentModel.tenant_id == tenant_id,
            ScheduleTaskSegmentModel.task_id.in_([t.id for t in formal_tasks])
        ))).all() if formal_tasks else []
        segments_by_task = {}
        for segment in segments:
            segments_by_task.setdefault(segment.task_id, []).append(segment)

        def occupied(task):
            return [SimpleNamespace(id=task.id, machine_id=part.machine_id,
                    start_at=part.start_at, end_at=part.end_at)
                    for part in segments_by_task.get(task.id, [])] or [task]
        execution, execution_warnings = await load_execution(
            session, tenant_id, [m for m, _ in machine_rows], now)
        reservations = (
            await session.scalars(
                cls._active_held_reservations(tenant_id).where(
                    ScheduleResourceReservationModel.resource_type == "MACHINE",
                    SchedulePlanModel.status == "CONFIRMED",
                    ScheduleTaskModel.status.not_in(("COMPLETED", "FINISHED")),
                    ScheduleResourceReservationModel.reserved_from < window_to,
                    ScheduleResourceReservationModel.reserved_to > window_from,
                )
            )
        ).all()
        calendars = (
            await session.scalars(
                select(ResourceCalendarModel).where(
                    ResourceCalendarModel.tenant_id == tenant_id,
                    ResourceCalendarModel.resource_type == "MACHINE",
                    ResourceCalendarModel.calendar_type.in_(("MAINTENANCE", "STOP", "HOLIDAY")),
                    ResourceCalendarModel.start_at < window_to,
                    (ResourceCalendarModel.end_at.is_(None)) | (ResourceCalendarModel.end_at > window_from),
                )
            )
        ).all()
        faults = (await session.scalars(select(EquipmentFaultModel).where(
            EquipmentFaultModel.tenant_id == tenant_id,
            EquipmentFaultModel.fault_at < window_to,
            or_(EquipmentFaultModel.actual_recover_at.is_(None), EquipmentFaultModel.actual_recover_at > window_from),
            EquipmentFaultModel.status.not_in(("CANCELLED", "CANCELED")),
        ))).all()
        # Real fault intervals also reduce calendar capacity; an estimated recovery is not an actual recovery.
        for fault in faults:
            machine = next((m for m, _ in machine_rows if m.id == fault.machine_id), None)
            if machine:
                calendars.append(SimpleNamespace(resource_code=machine.machine_code,
                    start_at=fault.fault_at, end_at=fault.actual_recover_at, calendar_type="FAULT"))
        result = []
        for machine, workshop in machine_rows:
            machine_tasks = [task for task in tasks if task.machine_id == machine.id]
            locked_ids = {task.id for task in machine_tasks if task.lock_state == "LOCKED"}
            locked_ids.update(reservation.task_id for reservation in reservations if reservation.resource_code == machine.machine_code)
            machine_calendars = [c for c in calendars if c.resource_code == machine.machine_code]
            if machine.status in {"FAULT", "STOPPED", "STOP", "MAINTENANCE", "DISABLED", "INACTIVE"}:
                machine_calendars.append(SimpleNamespace(start_at=window_from, end_at=window_to,
                    resource_code=machine.machine_code, calendar_type="STOP"))
            daily = cls._daily_machine_load([p for t in tasks for p in occupied(t) if p.machine_id == machine.id], machine_calendars,
                locked_ids, window_from, window_to)
            available = sum(day["available_minutes"] for day in daily)
            planned = sum(day["planned_minutes"] for day in daily)
            locked = sum(day["locked_minutes"] for day in daily)
            load_percent = round(planned / available * 100, 2) if available else (100.0 if planned else 0.0)
            current_fault = any(f.machine_id == machine.id and f.fault_at <= now
                and (f.actual_recover_at is None or f.actual_recover_at > now) for f in faults)
            active_calendar = next((c for c in machine_calendars if c.start_at <= now
                and (c.end_at is None or c.end_at > now)), None)
            status = "FAULT" if current_fault else machine.status
            if status == "AVAILABLE" and active_calendar:
                status = "MAINTENANCE" if active_calendar.calendar_type == "MAINTENANCE" else "STOPPED"
            stopped = status in {"FAULT", "STOPPED", "STOP", "MAINTENANCE", "DISABLED", "INACTIVE"}
            observed = execution[machine.id]
            verified = observed["state"] in {"IDLE", "RUNNING"}
            risk = "STOPPED" if stopped else "UNKNOWN" if status != "AVAILABLE" else "NO_CAPACITY" if available <= 0 else "OVERLOAD" if load_percent > 100 else "HIGH" if load_percent >= 85 else "NORMAL"
            blocked_intervals = [(p.start_at, p.end_at) for t in formal_tasks for p in occupied(t)
                                 if p.machine_id == machine.id and p.start_at and p.end_at]
            blocked_intervals.extend((c.start_at, c.end_at or window_to) for c in calendars
                if c.resource_code == machine.machine_code)
            blocked_intervals.extend((r.reserved_from, r.reserved_to) for r in reservations
                if r.resource_code == machine.machine_code)
            candidate_start = max(now, window_from)
            release = observed.get("expected_release_at")
            if observed["state"] == "RUNNING" and release:
                blocked_intervals.append((candidate_start, release))
            # An open fault has no trustworthy release estimate; planned calendar ends remain estimates.
            earliest_available = cls._first_machine_gap(blocked_intervals, candidate_start, window_to) if (
                machine.status == "AVAILABLE" and not current_fault) else None
            if not stopped and earliest_available is None:
                risk = "NO_CAPACITY" if machine.status == "AVAILABLE" else "UNKNOWN"
            availability_reason = ("故障未实际恢复" if current_fault
                else "设备档案禁止排产" if machine.status != "AVAILABLE"
                else "窗口内无计划空档" if earliest_available is None
                else "按正式计划分段、有效预占及停机日历计算的预计空档；还需核对具体订单时长和工艺约束")
            if not verified or (observed["state"] == "RUNNING" and not release):
                availability_reason += "；执行核实：" + observed["reason"] + "，此时间仅表示计划空档，不保证实际已释放"
            judgment = ("故障" if current_fault or machine.status == "FAULT" else
                "不可承接" if machine.status != "AVAILABLE" else
                "可承接" if earliest_available else "窗口内无空档")
            # Display the device registry status separately from execution verification.
            status_text = ("停机" if current_fault or machine.status == "FAULT" else
                "运行" if machine.status == "AVAILABLE" else
                "停机" if machine.status in {"STOPPED", "STOP", "MAINTENANCE", "DISABLED", "INACTIVE"}
                else "待核实")
            result.append({
                "machine_id": machine.id,
                "machine_code": machine.machine_code,
                "machine_name": machine.machine_name,
                "workshop_name": workshop.workshop_name if workshop else None,
                "machine_type": cls._machine_display_type(machine, workshop),
                "machine_model": machine.machine_model,
                "status": "FAULT" if current_fault else machine.status,
                "calendar_status_text": ("保养（计划）" if active_calendar.calendar_type == "MAINTENANCE" else "停机（计划）") if active_calendar and not current_fault else None,
                "master_status": machine.status,
                "status_text": status_text,
                "status_basis": "故障记录" if current_fault else "设备档案状态；执行核实：" + observed["reason"],
                "status_updated_at": observed["observed_at"],
                "execution_state": observed["state"],
                "execution_source": observed["source"],
                "execution_evidence": observed["evidence"],
                "data_warnings": execution_warnings,
                "plan_scope": "CONFIRMED",
                "availability_basis": availability_reason,
                "availability_kind": "PLAN",
                "judgment_text": judgment,
                "available_now": earliest_available == candidate_start if earliest_available else False,
                "availability_text": "当前可排（计划）" if earliest_available == candidate_start else "预计计划空档" if earliest_available else "故障待恢复" if current_fault or machine.status == "FAULT" else "停机待恢复" if machine.status != "AVAILABLE" else "窗口内无空档",
                "calculated_at": now,
                "availability_calculated_from": candidate_start,
                "window": {"from_at": window_from, "to_at": window_to},
                "daily": daily,
                "earliest_available_at": earliest_available,
                "available_minutes": available,
                "planned_minutes": planned,
                "locked_minutes": locked,
                "load_percent": load_percent,
                "task_count": len(machine_tasks),
                "locked_task_count": sum(1 for task in machine_tasks if task.id in locked_ids),
                "risk_level": risk,
            })
        return result
