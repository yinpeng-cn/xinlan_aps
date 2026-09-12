from datetime import datetime, timedelta, timezone
from decimal import Decimal
from math import ceil
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

try:
    from ortools.sat.python import cp_model
except ImportError:  # pragma: no cover - optional runtime fallback
    cp_model = None

from app.core.exceptions import CustomException
from app.plugin.module_xinlan.equipment.model import (
    MachineModel,
    ResourceCalendarModel,
    ScheduleTaskModel,
    WorkshopModel,
)
from app.plugin.module_xinlan.resource.model import BeamModel, CombModel
from app.plugin.module_xinlan.process_route.model import (
    ProcessOperationModel,
    ProcessOperationPrecedenceModel,
    ProductResourceMappingModel,
)

from .model import (
    ScheduleChangeAuditModel,
    ScheduleLockEventModel,
    SchedulePlanMetricModel,
    SchedulePlanModel,
    ScheduleResourceReservationModel,
    ScheduleSnapshotModel,
)
from .schema import (
    ScheduleAdjustSchema,
    ScheduleConfirmSchema,
    ScheduleGenerateSchema,
    ScheduleLockSchema,
)


class ScheduleService:
    """计划排产服务：读取已持久化方案，并管理确认、锁定和调整状态。"""

    @staticmethod
    def _task_out(task: ScheduleTaskModel) -> dict:
        return {
            "id": task.id,
            "task_no": task.task_no,
            "plan_id": task.plan_id,
            "batch_id": task.batch_id,
            "process_operation_id": task.process_operation_id,
            "machine_id": task.machine_id,
            "beam_id": task.beam_id,
            "start_at": task.start_at,
            "end_at": task.end_at,
            "status": task.status,
            "lock_state": task.lock_state,
            "sequence_no": task.sequence_no,
            "warning_text": task.warning_text,
        }

    @staticmethod
    def _task_audit_value(task: ScheduleTaskModel) -> dict:
        """审计表使用 JSONB，时间字段先转换为 ISO 字符串。"""
        value = ScheduleService._task_out(task)
        return {
            key: item.isoformat() if isinstance(item, datetime) else item
            for key, item in value.items()
        }

    @staticmethod
    def _overlaps(start_at: datetime, end_at: datetime, other_start: datetime, other_end: datetime) -> bool:
        """两个时间窗只要交叉，就不能同时占用同一台设备。"""
        return start_at < other_end and end_at > other_start

    @staticmethod
    def _operation_minutes(operation: ProcessOperationModel, quantity: Decimal) -> int:
        """把工艺卡的准备、换型和单位工时合成一个任务时长。"""
        standard_qty = Decimal(str(operation.standard_qty or 1))
        work_count = max(1, ceil(quantity / standard_qty))
        return max(1, (operation.setup_minutes or 0) + (operation.changeover_minutes or 0) + work_count * (operation.standard_minutes or 0))

    @staticmethod
    def _machine_matches_operation(
        machine: MachineModel,
        operation: ProcessOperationModel,
        mappings: list[ProductResourceMappingModel],
    ) -> bool:
        """按产品-工序资源映射筛选设备，避免工序被排到错误类型的设备。"""
        if mappings:
            return any(
                mapping.resource_type == operation.resource_type
                and mapping.resource_code == machine.machine_code
                and mapping.status == "ACTIVE"
                for mapping in mappings
            )
        # 没有映射时不猜测设备能力；调用方会把它作为数据维护告警返回。
        return False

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
            if reservation is None:
                session.add(
                    ScheduleResourceReservationModel(
                        tenant_id=tenant_id,
                        task_id=task.id,
                        resource_type=resource_type,
                        resource_code=resource_code,
                        reserved_from=task.start_at,
                        reserved_to=task.end_at,
                        status="HELD",
                    )
                )
            else:
                reservation.reserved_from = task.start_at
                reservation.reserved_to = task.end_at

        for obsolete in by_spec.values():
            obsolete.status = "RELEASED"

    @classmethod
    async def _task_support_resources(
        cls,
        session: AsyncSession,
        tenant_id: str,
        task: ScheduleTaskModel,
        machine: MachineModel,
        blocked_resource_codes: set[str] | None = None,
    ) -> list[tuple[str, str]]:
        """读取任务对应的织轴、钢筘和纱线资源，并校验主数据和库存。

        试排阶段只读取这些资源；确认或锁定阶段才把返回的资源写入预占表。
        当前本地模型以织造设备作为织轴、钢筘和纱线的使用边界，染色等
        非织造设备不强行关联织造专用资源。
        """
        machine_text = " ".join(
            str(value or "") for value in (machine.machine_code, machine.machine_type, machine.machine_name)
        ).upper()
        if not any(marker in machine_text for marker in ("WEAVE", "织", "LOOM", "WARP", "DRAW")):
            if any(marker in machine_text for marker in ("DYE", "染", "DYEING")):
                # 染色任务不消耗织造专用钢筘，但锁定时仍必须校验本批次 BOM
                # 计算出的实际纱线需求，不能只因存在少量库存就允许锁定。
                dye_context = await cls.get_dye_resources(session, tenant_id, task.id)
                dye_resources: list[tuple[str, str]] = []
                for yarn in dye_context["yarns"]:
                    if not yarn["material_code"]:
                        raise CustomException(msg=f"任务 {task.task_no} 缺少染色纱线物料，不能锁定", status_code=400)
                    if not yarn["requirement_known"]:
                        raise CustomException(
                            msg=f"任务 {task.task_no} 的纱线 {yarn['material_code']} 缺少有效 BOM 定额，不能锁定",
                            status_code=400,
                        )
                    if Decimal(str(yarn["shortage_qty"] or 0)) > 0:
                        raise CustomException(
                            msg=(
                                f"任务 {task.task_no} 的纱线 {yarn['material_code']} 缺口 "
                                f"{yarn['shortage_qty']}{yarn['quantity_unit']}，不能锁定"
                            ),
                            status_code=400,
                        )
                    dye_resources.append(("MATERIAL", yarn["material_code"]))
                if not dye_resources:
                    raise CustomException(msg=f"任务 {task.task_no} 未配置染色纱线物料，不能锁定", status_code=400)
                return dye_resources
            return []

        row = (
            await session.execute(
                text(
                    """
                    SELECT p.beam_id, p.comb_id,
                           p.warp_material_id, p.weft_material_id,
                           beam.beam_code, beam.status AS beam_status,
                           comb.comb_code, comb.status AS comb_status,
                           warp.material_code AS warp_code,
                           weft.material_code AS weft_code,
                           COALESCE((
                               SELECT SUM(i.on_hand_qty)
                               FROM public.xinlan_inventory_lot i
                               WHERE i.tenant_id = p.tenant_id
                                 AND i.material_id = p.warp_material_id
                                 AND COALESCE(i.quality_status, 'QUALIFIED') IN ('QUALIFIED', '合格')
                                 AND COALESCE(i.status, 'AVAILABLE') IN ('AVAILABLE', 'ACTIVE', '可用', '在库')
                           ), 0) AS warp_available_qty,
                           COALESCE((
                               SELECT SUM(i.on_hand_qty)
                               FROM public.xinlan_inventory_lot i
                               WHERE i.tenant_id = p.tenant_id
                                 AND i.material_id = p.weft_material_id
                                 AND COALESCE(i.quality_status, 'QUALIFIED') IN ('QUALIFIED', '合格')
                                 AND COALESCE(i.status, 'AVAILABLE') IN ('AVAILABLE', 'ACTIVE', '可用', '在库')
                           ), 0) AS weft_available_qty
                    FROM public.xinlan_schedule_task task
                    JOIN public.xinlan_production_batch batch
                      ON batch.tenant_id = task.tenant_id AND batch.id = task.batch_id
                    JOIN public.xinlan_production_order production_order
                      ON production_order.tenant_id = batch.tenant_id
                     AND production_order.id = batch.production_order_id
                    JOIN public.xinlan_sales_order_line line
                      ON line.tenant_id = production_order.tenant_id
                     AND line.id = production_order.sales_order_line_id
                    LEFT JOIN public.xinlan_product_scheduling_parameter p
                      ON p.tenant_id = batch.tenant_id
                     AND p.product_id = line.product_id
                     AND p.route_id = batch.route_id
                     AND p.status = 'ACTIVE'
                    LEFT JOIN public.xinlan_beam beam
                      ON beam.tenant_id = p.tenant_id AND beam.id = p.beam_id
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
        if row is None or row["beam_id"] is None or row["comb_id"] is None:
            raise CustomException(msg=f"任务 {task.task_no} 缺少织轴或钢筘排产参数，不能锁定", status_code=400)

        # 原型数据通常只有一条“推荐织轴/钢筘”参数，但一个方案可能包含多个
        # 同时段织造任务。确认模拟方案时，从可用台账中选择未被本次方案占用的
        # 具体编号，形成真正可落库的编号级资源闭环；首选参数仍保持最高优先级。
        blocked = blocked_resource_codes or set()

        async def choose_resource(resource_type: str, preferred_code: str | None) -> tuple[int | None, str | None]:
            model = BeamModel if resource_type == "BEAM" else CombModel
            code_column = model.beam_code if resource_type == "BEAM" else model.comb_code
            candidates = await session.scalars(
                select(model)
                .where(
                    model.tenant_id == tenant_id,
                    model.status.in_(("AVAILABLE", "READY", "空闲", "可用")),
                )
                .order_by(model.id)
            )
            rows = list(candidates.all())
            rows.sort(key=lambda item: (0 if getattr(item, code_column.key) == preferred_code else 1, item.id))
            held = list(
                (
                    await session.scalars(
                        select(ScheduleResourceReservationModel).where(
                            ScheduleResourceReservationModel.tenant_id == tenant_id,
                            ScheduleResourceReservationModel.resource_type == resource_type,
                            ScheduleResourceReservationModel.status == "HELD",
                        )
                    )
                ).all()
            )
            for candidate in rows:
                code = getattr(candidate, code_column.key)
                if code in blocked:
                    continue
                if not cls._has_reservation_conflict(
                    resource_type,
                    code,
                    task.start_at,
                    task.end_at,
                    held,
                    task.id,
                ):
                    return candidate.id, code
            return None, None

        beam_id, beam_code = await choose_resource("BEAM", row["beam_code"])
        comb_id, comb_code = await choose_resource("COMB", row["comb_code"])
        if not beam_code:
            raise CustomException(msg=f"任务 {task.task_no} 的织轴在当前时窗无可用编号", status_code=400)
        if not comb_code:
            raise CustomException(msg=f"任务 {task.task_no} 的钢筘在当前时窗无可用编号", status_code=400)
        task.beam_id = beam_id
        resources = [("BEAM", beam_code), ("COMB", comb_code)]
        for code, available_qty in (
            (row["warp_code"], row["warp_available_qty"]),
            (row["weft_code"], row["weft_available_qty"]),
        ):
            if code is None:
                raise CustomException(msg=f"任务 {task.task_no} 缺少经纬纱线物料，不能锁定", status_code=400)
            if Decimal(str(available_qty or 0)) <= 0:
                raise CustomException(msg=f"任务 {task.task_no} 的纱线 {code} 没有合格库存，不能锁定", status_code=400)
            resources.append(("MATERIAL", code))
        return resources

    @staticmethod
    def _dependency_earliest(
        operation: ProcessOperationModel,
        operation_tasks: dict[int, ScheduleTaskModel],
        precedences: list[ProcessOperationPrecedenceModel],
        fallback: datetime,
        duration_minutes: int,
    ) -> datetime:
        """把工序前后置关系转换为当前工序的最早开始时间。

        目前排产按工序依次生成，因此 FS 是主路径；同时支持数据库中定义的
        SS、FF、SF 最小滞后，避免只按 seq_no 排序而忽略显式约束。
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
        return earliest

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
        """统一检查已锁任务、已占用资源和设备停机日历。"""
        for task in task_windows:
            # 试排过程中，新任务尚未 flush 到数据库，id 为 None。只有调用方
            # 明确传入真实任务 id 时，才可以跳过该任务本身的占用窗口。
            is_current_task = exclude_task_id is not None and task.id == exclude_task_id
            if not is_current_task and task.machine_id == machine.id and cls._overlaps(start_at, end_at, task.start_at, task.end_at):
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
    ) -> tuple[datetime, datetime] | None:
        """从最早允许时间开始向后找一个没有冲突的连续时间窗。"""
        start_at = earliest
        for _ in range(365):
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
    ) -> dict[tuple[int, int], tuple[MachineModel, datetime, datetime]] | None:
        """用 CP-SAT 做全局设备分配；返回 None 时由调用方使用顺序启发式。"""
        if cp_model is None or not batch_rows:
            return None
        epoch = now.replace(second=0, microsecond=0)
        horizon = 365 * 24 * 60
        model = cp_model.CpModel()
        machine_intervals: dict[int, list] = {machine.id: [] for machine in machines}
        variables: dict[tuple[int, int], dict] = {}
        operation_vars: dict[int, dict[int, dict]] = {}
        lateness_vars = []

        def minute(value: datetime) -> int:
            return max(0, int((value - epoch).total_seconds() // 60))

        for task in task_windows:
            if task.machine_id not in machine_intervals or not task.start_at or not task.end_at:
                continue
            start = minute(task.start_at)
            duration = max(1, minute(task.end_at) - start)
            fixed = model.NewIntervalVar(start, duration, start + duration, f"locked_{task.id}")
            machine_intervals[task.machine_id].append(fixed)
        machine_ids_by_code = {machine.machine_code: machine.id for machine in machines}
        for reservation in reservations:
            machine_id = machine_ids_by_code.get(reservation.resource_code)
            if machine_id is None or reservation.resource_type != "MACHINE":
                continue
            start = minute(reservation.reserved_from)
            duration = max(1, minute(reservation.reserved_to) - start)
            machine_intervals[machine_id].append(
                model.NewIntervalVar(start, duration, start + duration, f"reservation_{reservation.id}")
            )
        for calendar in calendars:
            if not calendar.end_at or not calendar.start_at:
                continue
            machine = next((item for item in machines if item.machine_code == calendar.resource_code), None)
            if not machine:
                continue
            start = minute(calendar.start_at)
            duration = max(1, minute(calendar.end_at) - start)
            machine_intervals[machine.id].append(model.NewIntervalVar(start, duration, start + duration, f"stop_{calendar.id}"))

        for batch in batch_rows:
            operations = operations_by_route.get(batch["route_id"], [])
            previous_end = None
            operation_vars[batch["id"]] = {}
            for operation in operations:
                operation_mappings = [
                    mapping
                    for mapping in mappings
                    if mapping.product_id == batch["product_id"]
                    and mapping.operation_id == operation.operation_id
                ]
                eligible = [machine for machine in machines if cls._machine_matches_operation(machine, operation, operation_mappings)]
                if not eligible:
                    return None
                duration = cls._operation_minutes(operation, Decimal(str(batch["quantity"])))
                start = model.NewIntVar(0, horizon, f"start_{batch['id']}_{operation.id}")
                end = model.NewIntVar(0, horizon, f"end_{batch['id']}_{operation.id}")
                choices = []
                for machine in eligible:
                    selected = model.NewBoolVar(f"machine_{batch['id']}_{operation.id}_{machine.id}")
                    interval = model.NewOptionalIntervalVar(start, duration, end, selected, f"interval_{batch['id']}_{operation.id}_{machine.id}")
                    machine_intervals[machine.id].append(interval)
                    choices.append((selected, machine))
                model.AddExactlyOne(selected for selected, _ in choices)
                if previous_end is not None:
                    model.Add(start >= previous_end + int(operation.min_transfer_minutes or 0))
                ready_at = batch["material_ready_at"]
                if ready_at:
                    model.Add(start >= minute(ready_at))
                variables[(batch["id"], operation.id)] = {"start": start, "end": end, "choices": choices}
                operation_vars[batch["id"]][operation.operation_id] = variables[(batch["id"], operation.id)]
                previous_end = end

            # 显式前后置关系也必须进入 CP-SAT；不能只在顺序启发式中校验。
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

            # 模拟排产先尽量保证交期，再在同等交期结果中缩短总工期。
            if batch.get("due_at"):
                due_minute = minute(batch["due_at"])
                batch_ends = [
                    operation_vars[batch["id"]][operation.operation_id]["end"]
                    for operation in operations
                    if operation.operation_id in operation_vars[batch["id"]]
                ]
                if batch_ends:
                    late = model.NewIntVar(0, horizon, f"late_{batch['id']}")
                    model.Add(late >= batch_ends[-1] - due_minute)
                    lateness_vars.append(late)

        for intervals in machine_intervals.values():
            if intervals:
                model.AddNoOverlap(intervals)
        ends = [item["end"] for item in variables.values()]
        if not ends:
            return None
        makespan = model.NewIntVar(0, horizon, "makespan")
        model.AddMaxEquality(makespan, ends)
        model.Minimize(makespan + sum(lateness_vars) * 1000)
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = 8.0
        solver.parameters.num_search_workers = 8
        status = solver.Solve(model)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return None
        result = {}
        for key, item in variables.items():
            machine = next(machine for selected, machine in item["choices"] if solver.BooleanValue(selected))
            start = epoch + timedelta(minutes=solver.Value(item["start"]))
            end = epoch + timedelta(minutes=solver.Value(item["end"]))
            result[key] = (machine, start, end)
        return result

    @classmethod
    async def _plan_out(cls, session: AsyncSession, plan: SchedulePlanModel) -> dict:
        tasks = (
            await session.scalars(
                select(ScheduleTaskModel)
                .where(
                    ScheduleTaskModel.tenant_id == plan.tenant_id,
                    ScheduleTaskModel.plan_id == plan.id,
                )
                .order_by(ScheduleTaskModel.start_at, ScheduleTaskModel.sequence_no)
            )
        ).all()
        metrics = (
            await session.scalars(
                select(SchedulePlanMetricModel)
                .where(
                    SchedulePlanMetricModel.tenant_id == plan.tenant_id,
                    SchedulePlanMetricModel.plan_id == plan.id,
                )
                .order_by(SchedulePlanMetricModel.id)
            )
        ).all()
        return {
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
                for metric in metrics
            ],
            "tasks": [cls._task_out(task) for task in tasks],
        }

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
        return [await cls._plan_out(session, plan) for plan in plans]

    @classmethod
    async def list_tasks(
        cls,
        session: AsyncSession,
        tenant_id: str,
        plan_id: int | None = None,
        status: str | None = None,
        workshop: str | None = None,
    ) -> list[dict]:
        workshop_kind = cls._workshop_kind(workshop)
        if workshop_kind is None:
            statement = select(ScheduleTaskModel).where(ScheduleTaskModel.tenant_id == tenant_id)
            if plan_id is not None:
                statement = statement.where(ScheduleTaskModel.plan_id == plan_id)
            if status:
                statement = statement.where(ScheduleTaskModel.status == status)
            tasks = (
                await session.scalars(
                    statement.order_by(ScheduleTaskModel.start_at, ScheduleTaskModel.sequence_no)
                )
            ).all()
            return [cls._task_out(task) for task in tasks]

        # 车间执行页以任务实际分配的设备为准；未分配设备时才用工序名称兜底。
        # 这样可避免历史试排中“工序名称”和设备所属车间不一致时显示到错误页面。
        # PostgreSQL cannot infer the type of a NULL bind parameter used only
        # in ``:param IS NULL``. Build optional filters only when requested.
        filters = ["st.tenant_id = :tenant_id"]
        params: dict[str, object] = {"tenant_id": tenant_id}
        if plan_id is not None:
            filters.append("st.plan_id = :plan_id")
            params["plan_id"] = plan_id
        if status:
            filters.append("st.status = :status")
            params["status"] = status

        rows = (
            await session.execute(
                text(
                    f"""
                    SELECT
                        st.id, st.task_no, st.plan_id, st.batch_id,
                        st.process_operation_id, st.machine_id, st.beam_id,
                        st.start_at, st.end_at, st.status, st.lock_state,
                        st.sequence_no, st.warning_text,
                        pb.batch_no, pb.quantity AS batch_quantity,
                        pord.production_order_no, pord.quantity AS production_quantity,
                        so.sales_order_no, so.promised_date,
                        so.salesperson_name,
                        c.customer_name,
                        sol.line_no, sol.color_code,
                        p.product_code, p.product_name, p.specification,
                        route.route_code, route.route_version,
                        param.beam_id AS parameter_beam_id,
                        beam.beam_code AS parameter_beam_code,
                        param.comb_id AS parameter_comb_id,
                        comb.comb_code AS parameter_comb_code,
                        comb.specification AS parameter_comb_specification,
                        op.operation_code, op.operation_name, op.operation_category,
                        machine.machine_code, machine.machine_name,
                        machine.machine_type, machine.machine_model,
                        machine.status AS machine_status, machine.batch_capacity,
                        workshop.workshop_code, workshop.workshop_name,
                        CASE
                            WHEN machine.machine_code ILIKE 'WEAVE%%'
                              OR workshop.workshop_code ILIKE 'WEAVE%%' THEN 'weaving'
                            WHEN machine.machine_code ILIKE 'DYE%%'
                              OR workshop.workshop_code ILIKE 'DYE%%' THEN 'dye'
                            WHEN st.machine_id IS NULL AND op.operation_name ILIKE '%%织造%%' THEN 'weaving'
                            WHEN st.machine_id IS NULL AND (
                                op.operation_name ILIKE '%%染色%%'
                                OR op.operation_name ILIKE '%%片染%%'
                                OR op.operation_name ILIKE '%%束染%%'
                            ) THEN 'dye'
                            ELSE 'other'
                        END AS workshop_kind
                    FROM public.xinlan_schedule_task AS st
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
        return [dict(row) for row in rows if row["workshop_kind"] == workshop_kind]

    @classmethod
    async def get_dye_resources(
        cls,
        session: AsyncSession,
        tenant_id: str,
        task_id: int,
    ) -> dict:
        """读取染色任务的真实资源上下文。

        染色详情页需要同时展示纱线、织轴和下游织造关系。纱线需求由当前
        产品的有效 BOM 与批次数量计算，库存、在途和预占量均截止到本任务
        开工时间，避免前端自行计算而出现不同口径。
        """
        context = (
            await session.execute(
                text(
                    """
                    SELECT st.id AS task_id, st.task_no, st.batch_id,
                           st.start_at, st.end_at,
                           pb.batch_no, pb.quantity AS batch_quantity,
                           pb.production_order_id, pb.route_id,
                           po.production_order_no,
                           sol.product_id,
                           p.product_name, p.specification,
                           route.route_code, route.route_version,
                           op.operation_code, op.operation_name,
                           param.dye_mode,
                           param.warp_material_id, param.weft_material_id,
                           param.beam_id,
                           param.preparation_minutes,
                           param.quality_requirement
                    FROM public.xinlan_schedule_task st
                    JOIN public.xinlan_production_batch pb
                      ON pb.tenant_id = st.tenant_id AND pb.id = st.batch_id
                    JOIN public.xinlan_production_order po
                      ON po.tenant_id = pb.tenant_id AND po.id = pb.production_order_id
                    LEFT JOIN public.xinlan_sales_order_line sol
                      ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
                    LEFT JOIN public.xinlan_product p
                      ON p.tenant_id = sol.tenant_id AND p.id = sol.product_id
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
                    WHERE st.tenant_id = :tenant_id AND st.id = :task_id
                    ORDER BY param.effective_from DESC NULLS LAST, param.id DESC
                    LIMIT 1
                    """
                ),
                {"tenant_id": tenant_id, "task_id": task_id},
            )
        ).mappings().first()
        if context is None:
            raise CustomException(msg="未找到染色排产任务", status_code=404)

        bom_requirements = (
            await session.execute(
                text(
                    """
                    SELECT bom.material_id,
                           SUM(
                               :batch_quantity
                               / NULLIF(bom.base_quantity, 0)
                               * bom.quantity_per
                               * (1 + COALESCE(bom.loss_rate, 0))
                           ) AS required_qty
                    FROM public.xinlan_bom_item bom
                    JOIN public.xinlan_material material
                      ON material.tenant_id = bom.tenant_id AND material.id = bom.material_id
                    WHERE bom.tenant_id = :tenant_id
                      AND bom.product_id = :product_id
                      AND COALESCE(bom.status, 'ACTIVE') = 'ACTIVE'
                      AND (UPPER(COALESCE(material.material_type, '')) = 'YARN' OR material.material_type = '纱线')
                    GROUP BY bom.material_id
                    ORDER BY bom.material_id
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "product_id": context["product_id"],
                    "batch_quantity": Decimal(str(context["batch_quantity"] or 0)),
                },
            )
        ).mappings().all()
        required_by_material = {
            row["material_id"]: Decimal(str(row["required_qty"] or 0)) for row in bom_requirements
        }
        # 没有有效纱线 BOM 时保留原有排产参数物料，以便页面明确提示缺少定额。
        material_ids = list(required_by_material) or list(
            dict.fromkeys(
                material_id
                for material_id in (context["warp_material_id"], context["weft_material_id"])
                if material_id is not None
            )
        )
        # 同一物料可能同时承担经纱和纬纱角色，详情中只展示一次并合并角色。
        material_roles: dict[int, list[str]] = {}
        if context["warp_material_id"] is not None:
            material_roles.setdefault(context["warp_material_id"], []).append("经纱")
        if context["weft_material_id"] is not None:
            material_roles.setdefault(context["weft_material_id"], []).append("纬纱")

        yarns: list[dict] = []
        for material_id in material_ids:
            material = (
                await session.execute(
                    text(
                        """
                        SELECT id, material_code, material_name, specification,
                               quantity_unit, material_type, status
                        FROM public.xinlan_material
                        WHERE tenant_id = :tenant_id AND id = :material_id
                        LIMIT 1
                        """
                    ),
                    {"tenant_id": tenant_id, "material_id": material_id},
                )
            ).mappings().first()
            if material is None:
                continue

            stock = (
                await session.execute(
                    text(
                        """
                        SELECT COALESCE(SUM(on_hand_qty), 0) AS quantity
                        FROM public.xinlan_inventory_lot
                        WHERE tenant_id = :tenant_id AND material_id = :material_id
                          AND COALESCE(quality_status, 'QUALIFIED') IN ('QUALIFIED', '合格')
                          AND COALESCE(status, 'AVAILABLE') IN ('AVAILABLE', 'ACTIVE', '可用', '在库')
                        """
                    ),
                    {"tenant_id": tenant_id, "material_id": material_id},
                )
            ).mappings().one()["quantity"]
            leftover = (
                await session.execute(
                    text(
                        """
                        SELECT COALESCE(SUM(quantity), 0) AS quantity
                        FROM public.xinlan_leftover_yarn_lot
                        WHERE tenant_id = :tenant_id AND material_id = :material_id
                          AND COALESCE(quality_level, 'QUALIFIED') IN ('QUALIFIED', '合格', 'A')
                          AND COALESCE(status, 'AVAILABLE') IN ('AVAILABLE', 'ACTIVE', '可用', '在库')
                        """
                    ),
                    {"tenant_id": tenant_id, "material_id": material_id},
                )
            ).mappings().one()["quantity"]
            inbound = (
                await session.execute(
                    text(
                        """
                        SELECT COALESCE(SUM(GREATEST(quantity - COALESCE(actual_received_qty, 0), 0)), 0) AS quantity
                        FROM public.xinlan_in_transit_stock
                        WHERE tenant_id = :tenant_id AND material_id = :material_id
                          AND expected_arrival_at <= COALESCE(:start_at, now())
                          AND COALESCE(status, 'IN_TRANSIT') NOT IN
                              ('CANCELLED', 'CANCELED', '已取消', 'COMPLETED', '已完成')
                        """
                    ),
                    {"tenant_id": tenant_id, "material_id": material_id, "start_at": context["start_at"]},
                )
            ).mappings().one()["quantity"]
            reserved = (
                await session.execute(
                    text(
                        """
                        SELECT COALESCE(SUM(reserved_qty), 0) AS quantity
                        FROM public.xinlan_yarn_reservation
                        WHERE tenant_id = :tenant_id AND material_id = :material_id
                          AND planned_use_at <= COALESCE(:start_at, now())
                          AND COALESCE(status, 'ACTIVE') IN ('ACTIVE', 'HELD', 'RESERVED', 'LOCKED', '已预占', '已锁定')
                        """
                    ),
                    {"tenant_id": tenant_id, "material_id": material_id, "start_at": context["start_at"]},
                )
            ).mappings().one()["quantity"]
            net = Decimal(str(stock or 0)) + Decimal(str(leftover or 0)) + Decimal(str(inbound or 0)) - Decimal(str(reserved or 0))
            required_qty = required_by_material.get(material_id)
            net = max(net, Decimal(0))
            shortage_qty = max(Decimal(0), required_qty - net) if required_qty is not None else None
            coverage_rate = (
                min(Decimal(100), (net / required_qty) * Decimal(100))
                if required_qty is not None and required_qty > 0
                else None
            )
            yarns.append(
                {
                    "material_id": material_id,
                    "material_code": material["material_code"],
                    "material_name": material["material_name"],
                    "specification": material["specification"],
                    "quantity_unit": material["quantity_unit"] or "kg",
                    "roles": material_roles.get(material_id, []),
                    "required_qty": required_qty,
                    "requirement_known": required_qty is not None,
                    "stock_qty": stock or 0,
                    "leftover_qty": leftover or 0,
                    "inbound_qty": inbound or 0,
                    "reserved_qty": reserved or 0,
                    "net_available_qty": net,
                    "shortage_qty": shortage_qty,
                    "coverage_rate": coverage_rate,
                    "data_status": "BOM 已计算" if required_qty is not None else "需求定额未提供",
                }
            )

        beam = None
        if context["beam_id"] is not None:
            beam = (
                await session.execute(
                    text(
                        """
                        SELECT beam_code, beam_type, specification, capacity,
                               capacity_unit, status, location_code
                        FROM public.xinlan_beam
                        WHERE tenant_id = :tenant_id AND id = :beam_id
                        LIMIT 1
                        """
                    ),
                    {"tenant_id": tenant_id, "beam_id": context["beam_id"]},
                )
            ).mappings().first()

        downstream = (
            await session.execute(
                text(
                    """
                    SELECT st.id, st.task_no, st.start_at, st.end_at,
                           st.status, st.lock_state, machine.machine_code,
                           machine.machine_name, op.operation_name
                    FROM public.xinlan_schedule_task st
                    LEFT JOIN public.xinlan_process_operation process_operation
                      ON process_operation.tenant_id = st.tenant_id
                     AND process_operation.id = st.process_operation_id
                    LEFT JOIN public.xinlan_operation op
                      ON op.tenant_id = process_operation.tenant_id
                     AND op.id = process_operation.operation_id
                    LEFT JOIN public.xinlan_machine machine
                      ON machine.tenant_id = st.tenant_id AND machine.id = st.machine_id
                    WHERE st.tenant_id = :tenant_id
                      AND st.batch_id = :batch_id
                      AND (
                          machine.machine_code ILIKE 'WEAVE%%'
                          OR op.operation_name ILIKE '%%织造%%'
                      )
                    ORDER BY st.start_at, st.sequence_no, st.id
                    """
                ),
                {"tenant_id": tenant_id, "batch_id": context["batch_id"]},
            )
        ).mappings().all()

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
        weave_starts = [row["start_at"] for row in downstream if row["start_at"] is not None]
        weave_start_at = min(weave_starts) if weave_starts else None
        preparation_minutes = int(context["preparation_minutes"] or 0)
        handover_buffer_minutes = 60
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
                "quality_requirement": context["quality_requirement"],
            },
            "yarns": yarns,
            "totals": {
                "required_qty": total_required if requirements_known else None,
                "stock_qty": sum((Decimal(str(item["stock_qty"] or 0)) for item in yarns), Decimal(0)),
                "leftover_qty": sum((Decimal(str(item["leftover_qty"] or 0)) for item in yarns), Decimal(0)),
                "inbound_qty": sum((Decimal(str(item["inbound_qty"] or 0)) for item in yarns), Decimal(0)),
                "reserved_qty": sum((Decimal(str(item["reserved_qty"] or 0)) for item in yarns), Decimal(0)),
                "net_available_qty": total_available,
                "shortage_qty": total_shortage if requirements_known else None,
                "coverage_rate": coverage_rate,
                "requirement_known": requirements_known,
            },
            "beam_output": {
                "required_qty": 1 if beam else 0,
                "beam_code": beam["beam_code"] if beam else None,
                "beam_type": beam["beam_type"] if beam else None,
                "specification": beam["specification"] if beam else None,
                "status": beam["status"] if beam else "数据库未提供织轴",
                "capacity": beam["capacity"] if beam else None,
                "capacity_unit": beam["capacity_unit"] if beam else None,
                "location_code": beam["location_code"] if beam else None,
            },
            "downstream": {
                "tasks": [dict(row) for row in downstream],
                "count": len(downstream),
                "weave_start_at": weave_start_at,
                "preparation_minutes": preparation_minutes,
                "handover_buffer_minutes": handover_buffer_minutes,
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
        plans = await cls.list_plans(session, tenant_id)
        current = plans[0] if plans else None
        return {
            "current_plan": current,
            "plan_count": len(plans),
            "task_count": len(current["tasks"]) if current else 0,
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
    async def generate_plan(
        cls,
        session: AsyncSession,
        tenant_id: str,
        data: ScheduleGenerateSchema,
        operator_id: int | None,
    ) -> dict:
        """按批次顺序生成最小可用试排；试排不占用资源，锁定时才会占用。"""
        batch_rows = (
            await session.execute(
                text(
                    """
                    SELECT b.id, b.tenant_name, b.batch_no, b.route_id, b.quantity,
                           b.material_ready_at, b.status,
                           COALESCE((
                               SELECT SUM(GREATEST(req.shortage_qty - req.received_qty, 0))
                               FROM public.xinlan_purchase_requirement AS req
                               WHERE req.tenant_id = b.tenant_id
                                 AND req.batch_id = b.id
                           ), 0) AS material_shortage_qty,
                           sol.product_id,
                           so.promised_date::timestamptz AS due_at
                    FROM public.xinlan_production_batch AS b
                    JOIN public.xinlan_production_order AS po
                      ON po.tenant_id = b.tenant_id AND po.id = b.production_order_id
                    JOIN public.xinlan_sales_order_line AS sol
                      ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
                    JOIN public.xinlan_sales_order AS so
                      ON so.tenant_id = sol.tenant_id AND so.id = sol.sales_order_id
                    WHERE b.tenant_id = :tenant_id
                      AND b.status IN ('MATERIAL_WAIT', 'READY', 'SCHEDULED')
                      AND (CAST(:production_order_no AS VARCHAR) IS NULL
                           OR po.production_order_no = CAST(:production_order_no AS VARCHAR))
                    ORDER BY b.material_ready_at, b.id
                    """
                ),
                {"tenant_id": tenant_id, "production_order_no": data.production_order_no},
            )
        ).mappings().all()
        if not batch_rows:
            raise CustomException(msg="没有可生成链路的生产批次", status_code=400)

        machines = (
            await session.scalars(
                select(MachineModel)
                .where(MachineModel.tenant_id == tenant_id, MachineModel.status == "AVAILABLE")
                .order_by(MachineModel.priority_no, MachineModel.id)
            )
        ).all()
        if not machines:
            raise CustomException(msg="没有可用设备，无法生成试排方案", status_code=400)

        task_windows = (
            await session.scalars(
                select(ScheduleTaskModel).where(
                    ScheduleTaskModel.tenant_id == tenant_id,
                    (ScheduleTaskModel.lock_state == "LOCKED") | (ScheduleTaskModel.status.in_(("RUNNING", "IN_PROGRESS"))),
                )
            )
        ).all()
        reservations = (
            await session.scalars(
                select(ScheduleResourceReservationModel).where(
                    ScheduleResourceReservationModel.tenant_id == tenant_id,
                    ScheduleResourceReservationModel.status == "HELD",
                )
            )
        ).all()
        calendars = (
            await session.scalars(
                select(ResourceCalendarModel).where(
                    ResourceCalendarModel.tenant_id == tenant_id,
                    ResourceCalendarModel.resource_type == "MACHINE",
                    ResourceCalendarModel.calendar_type.in_(("MAINTENANCE", "STOP", "HOLIDAY")),
                )
            )
        ).all()
        mappings = (
            await session.scalars(
                select(ProductResourceMappingModel).where(
                    ProductResourceMappingModel.tenant_id == tenant_id,
                    ProductResourceMappingModel.status == "ACTIVE",
                )
            )
        ).all()
        precedence_rows = (
            await session.scalars(
                select(ProcessOperationPrecedenceModel).where(
                    ProcessOperationPrecedenceModel.tenant_id == tenant_id,
                )
            )
        ).all()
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
        now = datetime.now(timezone.utc)
        cp_solution = cls._solve_cp_sat(
            batch_rows,
            operations_by_route,
            machines,
            mappings,
            task_windows,
            reservations,
            calendars,
            now,
            precedence_rows,
        )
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
            solver_status="CP_SAT" if cp_solution else "SEQUENTIAL_HEURISTIC",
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
        warnings: list[str] = []
        for batch in batch_rows:
            if batch["status"] == "MATERIAL_WAIT":
                shortage = Decimal(str(batch["material_shortage_qty"] or 0))
                warnings.append(
                    f"批次 {batch['batch_no']} 原纱尚未齐套"
                    + (f"（当前缺口 {shortage}）" if shortage > 0 else "")
                    + "，本次仅生成联动方案，正式排产/开工前必须完成齐套"
                )
            operations = operations_by_route.get(batch["route_id"], [])
            if not operations:
                warnings.append(f"批次 {batch['batch_no']} 没有启用工艺步骤")
                continue
            # MATERIAL_WAIT 批次允许先进入联动方案；没有实际齐套时间时，
            # 试排只使用当前时间作为计算起点，正式锁定时再执行物料硬校验。
            earliest = batch["material_ready_at"] or now
            operation_tasks: dict[int, ScheduleTaskModel] = {}
            for operation in operations:
                duration = cls._operation_minutes(operation, Decimal(str(batch["quantity"])))
                operation_precedence = [
                    relation
                    for relation in precedence_rows
                    if relation.route_id == batch["route_id"]
                ]
                earliest = cls._dependency_earliest(
                    operation,
                    operation_tasks,
                    operation_precedence,
                    earliest,
                    duration,
                )
                operation_mappings = [
                    mapping
                    for mapping in mappings
                    if mapping.product_id == batch["product_id"]
                    and mapping.operation_id == operation.operation_id
                ]
                eligible_machines = [
                    machine
                    for machine in machines
                    if cls._machine_matches_operation(machine, operation, operation_mappings)
                ]
                if not eligible_machines:
                    warnings.append(
                        f"批次 {batch['batch_no']} 的工序 {operation.seq_no} "
                        "没有产品-工序设备映射，未生成任务"
                    )
                    break
                cp_assignment = cp_solution.get((batch["id"], operation.id)) if cp_solution else None
                if cp_assignment:
                    machine, start_at, end_at = cp_assignment
                else:
                    candidates = []
                    for machine_candidate in eligible_machines:
                        window = cls._find_available_window(machine_candidate, earliest, duration, task_windows + generated_tasks, reservations, calendars)
                        if window:
                            candidates.append((window[0], machine_candidate.priority_no or 999999, machine_candidate, window))
                    if not candidates:
                        warnings.append(f"批次 {batch['batch_no']} 的工序 {operation.seq_no} 没有可用设备时间窗")
                        break
                    _, _, machine, (start_at, end_at) = min(candidates, key=lambda item: (item[0], item[1], item[2].id))
                task = ScheduleTaskModel(
                    tenant_id=tenant_id,
                    tenant_name=tenant_name,
                    task_no=f"{plan.plan_no}-T{len(generated_tasks) + 1:04d}",
                    plan_id=plan.id,
                    batch_id=batch["id"],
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
                session.add(task)
                generated_tasks.append(task)
                operation_tasks[operation.operation_id] = task
                earliest = end_at + timedelta(minutes=operation.min_transfer_minutes or 0)
        if not generated_tasks:
            raise CustomException(msg="没有生成任务：请检查批次工艺和设备数据", status_code=400)
        await session.flush()
        total_minutes = sum((task.end_at - task.start_at).total_seconds() / 60 for task in generated_tasks)
        plan.summary = {
            "generated_task_count": len(generated_tasks),
            "warning_count": len(warnings),
            "warnings": warnings,
            "algorithm": "CP-SAT" if cp_solution else "SEQUENTIAL_HEURISTIC",
            "algorithm_fallback": bool(not cp_solution),
            "resource_reservation": "TRIAL does not reserve resources",
        }
        plan.objective_value = Decimal(str(total_minutes))
        session.add_all([
            SchedulePlanMetricModel(tenant_id=tenant_id, plan_id=plan.id, metric_code="TASK_COUNT", metric_name="试排任务数", metric_value=Decimal(len(generated_tasks)), metric_unit="个", created_time=now),
            SchedulePlanMetricModel(tenant_id=tenant_id, plan_id=plan.id, metric_code="TOTAL_MINUTES", metric_name="计划工时", metric_value=Decimal(str(total_minutes)), metric_unit="分钟", created_time=now),
        ])
        await session.flush()
        return await cls._plan_out(session, plan)

    @classmethod
    async def confirm_plan(
        cls,
        session: AsyncSession,
        tenant_id: str,
        plan_id: int,
        data: ScheduleConfirmSchema,
        operator_id: int | None,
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
        if plan.status not in {"DRAFT", "TRIAL"}:
            raise CustomException(msg="当前排产方案不能重复确认", status_code=400)
        tasks = (
            await session.scalars(
                select(ScheduleTaskModel)
                .where(
                    ScheduleTaskModel.tenant_id == tenant_id,
                    ScheduleTaskModel.plan_id == plan_id,
                )
                .order_by(ScheduleTaskModel.start_at, ScheduleTaskModel.sequence_no, ScheduleTaskModel.id)
            )
        ).all()
        if not tasks:
            raise CustomException(msg="排产方案没有任务，不能确认", status_code=400)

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
                    """
                ),
                {"tenant_id": tenant_id},
            )
        ).mappings().all()
        product_by_batch = {row["batch_id"]: row["product_id"] for row in batch_products}
        mappings = (
            await session.scalars(
                select(ProductResourceMappingModel).where(
                    ProductResourceMappingModel.tenant_id == tenant_id,
                    ProductResourceMappingModel.status == "ACTIVE",
                )
            )
        ).all()
        calendars = (
            await session.scalars(
                select(ResourceCalendarModel).where(
                    ResourceCalendarModel.tenant_id == tenant_id,
                    ResourceCalendarModel.resource_type == "MACHINE",
                    ResourceCalendarModel.calendar_type.in_(("MAINTENANCE", "STOP", "HOLIDAY")),
                )
            )
        ).all()
        task_specs: dict[int, list[tuple[str, str]]] = {}
        planned_support_codes: set[str] = set()
        for task in tasks:
            if task.start_at is None or task.end_at is None or task.end_at <= task.start_at:
                raise CustomException(msg=f"任务 {task.task_no} 的时间窗无效，不能确认", status_code=400)
            machine = machines.get(task.machine_id)
            operation = operations.get(task.process_operation_id)
            product_id = product_by_batch.get(task.batch_id)
            if machine is None or machine.status != "AVAILABLE":
                raise CustomException(msg=f"任务 {task.task_no} 的设备不可用，不能确认", status_code=400)
            if operation is None or product_id is None:
                raise CustomException(msg=f"任务 {task.task_no} 缺少工艺或产品关联，不能确认", status_code=400)
            operation_mappings = [
                mapping
                for mapping in mappings
                if mapping.product_id == product_id
                and mapping.operation_id == operation.operation_id
            ]
            if not cls._machine_matches_operation(machine, operation, operation_mappings):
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
            )
            task_specs[task.id] = cls._reservation_specs(machine, support_resources)
            planned_support_codes.update(
                code for resource_type, code in support_resources if resource_type in {"BEAM", "COMB"}
            )

        await cls._lock_reservation_resources(
            session,
            tenant_id,
            [spec for specs in task_specs.values() for spec in specs],
        )
        reservations = (
            await session.scalars(
                select(ScheduleResourceReservationModel).where(
                    ScheduleResourceReservationModel.tenant_id == tenant_id,
                    ScheduleResourceReservationModel.status == "HELD",
                )
            )
        ).all()
        pending_reservations: list[SimpleNamespace] = []
        for task in tasks:
            machine = machines[task.machine_id]
            for resource_type, resource_code in task_specs[task.id]:
                if cls._has_reservation_conflict(
                    resource_type,
                    resource_code,
                    task.start_at,
                    task.end_at,
                    reservations + pending_reservations,
                    task.id,
                ):
                    raise CustomException(
                        msg=f"任务 {task.task_no} 的{resource_type}资源 {resource_code} 已被占用，不能确认",
                        status_code=400,
                    )
            if cls._has_resource_conflict(machine, task.start_at, task.end_at, tasks, reservations, calendars, task.id):
                raise CustomException(msg=f"任务 {task.task_no} 存在设备时间窗冲突或停机，不能确认", status_code=400)
            pending_reservations.extend(
                SimpleNamespace(
                    task_id=task.id,
                    resource_type=resource_type,
                    resource_code=resource_code,
                    reserved_from=task.start_at,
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
        plan.status = "CONFIRMED"
        plan.confirmed_at = now
        plan.confirmed_by = operator_id
        plan.updated_time = now
        plan.version = (plan.version or 0) + 1
        plan.summary = {
            **(plan.summary or {}),
            "resource_reservation": "CONFIRMED plan holds machine and support resources",
        }
        await session.flush()
        return await cls._plan_out(session, plan)

    @classmethod
    async def _set_task_lock(
        cls,
        session: AsyncSession,
        tenant_id: str,
        task_id: int,
        action: str,
        data: ScheduleLockSchema,
        operator_id: int | None,
    ) -> dict:
        task = await cls._get_task(session, tenant_id, task_id)
        if action == "LOCK" and task.lock_state == "LOCKED":
            raise CustomException(msg="排产任务已经锁定", status_code=400)
        if action == "UNLOCK" and task.lock_state != "LOCKED":
            raise CustomException(msg="排产任务当前未锁定", status_code=400)
        reservations = (
            await session.scalars(
                select(ScheduleResourceReservationModel).where(
                    ScheduleResourceReservationModel.tenant_id == tenant_id,
                    ScheduleResourceReservationModel.status == "HELD",
                )
            )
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
            reservation_specs = cls._reservation_specs(machine, support_resources)
            await cls._lock_reservation_resources(session, tenant_id, reservation_specs)
            reservations = (
                await session.scalars(
                    select(ScheduleResourceReservationModel).where(
                        ScheduleResourceReservationModel.tenant_id == tenant_id,
                        ScheduleResourceReservationModel.status == "HELD",
                    )
                )
            ).all()
            for resource_type, resource_code in support_resources:
                if cls._has_reservation_conflict(
                    resource_type,
                    resource_code,
                    task.start_at,
                    task.end_at,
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
                await session.scalars(
                    select(ScheduleResourceReservationModel).where(
                        ScheduleResourceReservationModel.tenant_id == tenant_id,
                        ScheduleResourceReservationModel.status == "HELD",
                    )
                )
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
            plan = await cls._get_plan(session, tenant_id, task.plan_id)
            if plan.status != "CONFIRMED":
                for reservation in reservations:
                    if reservation.task_id == task.id:
                        reservation.status = "RELEASED"
        task.updated_time = now
        task.version = (task.version or 0) + 1
        await session.flush()
        return cls._task_out(task)

    @classmethod
    async def lock_task(cls, session: AsyncSession, tenant_id: str, task_id: int, data: ScheduleLockSchema, operator_id: int | None) -> dict:
        return await cls._set_task_lock(session, tenant_id, task_id, "LOCK", data, operator_id)

    @classmethod
    async def unlock_task(cls, session: AsyncSession, tenant_id: str, task_id: int, data: ScheduleLockSchema, operator_id: int | None) -> dict:
        return await cls._set_task_lock(session, tenant_id, task_id, "UNLOCK", data, operator_id)

    @classmethod
    async def adjust_task(
        cls,
        session: AsyncSession,
        tenant_id: str,
        task_id: int,
        data: ScheduleAdjustSchema,
        operator_id: int | None,
    ) -> dict:
        task = await cls._get_task(session, tenant_id, task_id)
        if task.lock_state == "LOCKED":
            raise CustomException(msg="已锁定的排产任务不能直接调整", status_code=400)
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
        reservation_specs = cls._reservation_specs(machine, support_resources)
        await cls._lock_reservation_resources(session, tenant_id, reservation_specs)
        locked_tasks = (
            await session.scalars(
                select(ScheduleTaskModel).where(
                    ScheduleTaskModel.tenant_id == tenant_id,
                    ScheduleTaskModel.lock_state == "LOCKED",
                )
            )
        ).all()
        reservations = (
            await session.scalars(
                select(ScheduleResourceReservationModel).where(
                    ScheduleResourceReservationModel.tenant_id == tenant_id,
                    ScheduleResourceReservationModel.status == "HELD",
                )
            )
        ).all()
        for resource_type, resource_code in support_resources:
            if cls._has_reservation_conflict(
                resource_type,
                resource_code,
                task.start_at,
                task.end_at,
                reservations,
                task.id,
            ):
                raise CustomException(
                    msg=f"调整后的资源 {resource_code} 与其他任务冲突",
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
                reason_text=data.reason,
                operated_by=operator_id,
                operated_at=now,
                created_time=now,
            )
        )
        await session.flush()
        return after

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
                           b.material_ready_at, sol.product_id
                    FROM public.xinlan_production_batch AS b
                    JOIN public.xinlan_production_order AS po
                      ON po.tenant_id = b.tenant_id AND po.id = b.production_order_id
                    JOIN public.xinlan_sales_order_line AS sol
                      ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
                    WHERE b.tenant_id = :tenant_id AND b.id = :batch_id
                    """
                ),
                {"tenant_id": tenant_id, "batch_id": data.batch_id},
            )
        ).mappings().first()
        if batch is None:
            raise CustomException(msg="生产批次不存在", status_code=404)

        now = datetime.now(timezone.utc)
        earliest = cls._as_utc(data.earliest_start, cls._as_utc(batch["material_ready_at"], now))
        quantity = Decimal(str(data.quantity if data.quantity is not None else batch["quantity"]))
        due_at = cls._as_utc(data.due_at, earliest + timedelta(days=14))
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
        if not operations:
            raise CustomException(msg="生产批次没有可用工艺步骤", status_code=400)

        mappings = (
            await session.scalars(
                select(ProductResourceMappingModel).where(
                    ProductResourceMappingModel.tenant_id == tenant_id,
                    ProductResourceMappingModel.product_id == batch["product_id"],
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
        task_windows = (
            await session.scalars(
                select(ScheduleTaskModel).where(
                    ScheduleTaskModel.tenant_id == tenant_id,
                    ScheduleTaskModel.status.not_in(("CANCELLED", "COMPLETED", "DONE")),
                )
            )
        ).all()
        reservations = (
            await session.scalars(
                select(ScheduleResourceReservationModel).where(
                    ScheduleResourceReservationModel.tenant_id == tenant_id,
                    ScheduleResourceReservationModel.status == "HELD",
                    ScheduleResourceReservationModel.resource_type == "MACHINE",
                )
            )
        ).all()
        calendars = (
            await session.scalars(
                select(ResourceCalendarModel).where(
                    ResourceCalendarModel.tenant_id == tenant_id,
                    ResourceCalendarModel.resource_type == "MACHINE",
                    ResourceCalendarModel.calendar_type.in_(("MAINTENANCE", "STOP", "HOLIDAY")),
                )
            )
        ).all()
        simulated: list[ScheduleTaskModel] = []
        operation_tasks: dict[int, ScheduleTaskModel] = {}
        steps: list[dict] = []
        cursor = earliest
        for operation in operations:
            duration = cls._operation_minutes(operation, quantity)
            cursor = cls._dependency_earliest(
                operation,
                operation_tasks,
                precedence_rows,
                cursor,
                duration,
            )
            operation_mappings = [
                mapping
                for mapping in mappings
                if mapping.operation_id == operation.operation_id
            ]
            eligible_machines = [
                machine
                for machine in machines
                if cls._machine_matches_operation(machine, operation, operation_mappings)
            ]
            if not eligible_machines:
                steps.append({
                    "process_operation_id": operation.id,
                    "seq_no": operation.seq_no,
                    "status": "INFEASIBLE",
                    "reason": "没有产品-工序设备映射，不能进行插单试算",
                })
                break
            candidates = []
            for machine in eligible_machines:
                window = cls._find_available_window(
                    machine, cursor, duration, task_windows + simulated, reservations, calendars
                )
                if window:
                    candidates.append((window[0], machine.priority_no or 999999, machine, window))
            if not candidates:
                steps.append({
                    "process_operation_id": operation.id,
                    "seq_no": operation.seq_no,
                    "status": "INFEASIBLE",
                    "reason": "没有找到满足设备、任务占用和停机日历的连续时间窗",
                })
                break
            _, _, machine, (start_at, end_at) = min(candidates, key=lambda item: (item[0], item[1], item[2].id))
            impacted = sum(
                1
                for task in task_windows
                if task.machine_id == machine.id and cls._overlaps(start_at, end_at, task.start_at, task.end_at)
            )
            steps.append({
                "process_operation_id": operation.id,
                "seq_no": operation.seq_no,
                "machine_id": machine.id,
                "machine_code": machine.machine_code,
                "start_at": start_at,
                "end_at": end_at,
                "duration_minutes": duration,
                "impacted_task_count": impacted,
                "status": "ON_TIME" if end_at <= due_at else "LATE",
            })
            simulated.append(
                # 仅作为后续工序的内存占用窗口，不会加入 session。
                type("SimulatedTask", (), {"id": -len(simulated) - 1, "machine_id": machine.id, "start_at": start_at, "end_at": end_at})()
            )
            operation_tasks[operation.operation_id] = simulated[-1]
            cursor = end_at + timedelta(minutes=operation.min_transfer_minutes or 0)

        feasible = len(steps) == len(operations)
        final_end = steps[-1].get("end_at") if steps else None
        status = "INFEASIBLE" if not feasible else "ON_TIME" if final_end <= due_at else "AT_RISK"
        return {
            "batch_id": batch["id"],
            "batch_no": batch["batch_no"],
            "quantity": quantity,
            "earliest_start": earliest,
            "due_at": due_at,
            "status": status,
            "can_insert": feasible,
            "final_end_at": final_end,
            "impacted_task_count": sum(step.get("impacted_task_count", 0) for step in steps),
            "steps": steps,
            "message": "该插单可以按期完成" if status == "ON_TIME" else "存在交期或资源风险，请确认后再正式排产",
        }

    @classmethod
    async def get_machine_load(
        cls,
        session: AsyncSession,
        tenant_id: str,
        from_at: datetime | None,
        to_at: datetime | None,
        plan_id: int | None = None,
    ) -> list[dict]:
        """按查询窗口实时计算设备负荷，设备无任务时也返回 0%。"""
        now = datetime.now(timezone.utc)
        window_from = cls._as_utc(from_at, now)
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
        task_statement = select(ScheduleTaskModel).where(
            ScheduleTaskModel.tenant_id == tenant_id,
            ScheduleTaskModel.machine_id.is_not(None),
            ScheduleTaskModel.status.not_in(("CANCELLED",)),
            ScheduleTaskModel.start_at < window_to,
            ScheduleTaskModel.end_at > window_from,
        )
        # 前端查看某个排产方案时，负荷必须使用同一方案的任务集合。
        # 未传 plan_id 时保留原有的跨方案资源总览语义。
        if plan_id is not None:
            task_statement = task_statement.where(ScheduleTaskModel.plan_id == plan_id)
        tasks = (await session.scalars(task_statement)).all()
        reservations = (
            await session.scalars(
                select(ScheduleResourceReservationModel).where(
                    ScheduleResourceReservationModel.tenant_id == tenant_id,
                    ScheduleResourceReservationModel.resource_type == "MACHINE",
                    ScheduleResourceReservationModel.status == "HELD",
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
        result = []
        total_window_minutes = max(1, int((window_to - window_from).total_seconds() // 60))
        for machine, workshop in machine_rows:
            blocked = sum(
                cls._window_minutes(calendar.start_at, calendar.end_at or window_to, window_from, window_to)
                for calendar in calendars
                if calendar.resource_code == machine.machine_code
            )
            available = max(0, total_window_minutes - min(total_window_minutes, blocked))
            machine_tasks = [task for task in tasks if task.machine_id == machine.id]
            planned = sum(cls._window_minutes(task.start_at, task.end_at, window_from, window_to) for task in machine_tasks)
            locked_ids = {task.id for task in machine_tasks if task.lock_state == "LOCKED"}
            locked_ids.update(reservation.task_id for reservation in reservations if reservation.resource_code == machine.machine_code)
            locked = sum(
                cls._window_minutes(task.start_at, task.end_at, window_from, window_to)
                for task in machine_tasks
                if task.id in locked_ids
            )
            load_percent = round(planned / available * 100, 2) if available else (100.0 if planned else 0.0)
            risk = "STOPPED" if machine.status != "AVAILABLE" else "OVERLOAD" if load_percent > 100 else "HIGH" if load_percent >= 85 else "NORMAL"

            # 页面需要展示一个可解释的时间点：取窗口内第一个没有任务或停机日历占用的时刻。
            # 这不是“设备已经空闲”的承诺，只代表当前统计窗口内的最早可用候选时刻。
            blocked_intervals = [
                (task.start_at, task.end_at)
                for task in machine_tasks
                if task.start_at and task.end_at
            ]
            blocked_intervals.extend(
                (calendar.start_at, calendar.end_at or window_to)
                for calendar in calendars
                if calendar.resource_code == machine.machine_code and calendar.start_at
            )
            cursor = window_from
            for blocked_start, blocked_end in sorted(blocked_intervals, key=lambda item: item[0]):
                start = max(blocked_start, window_from)
                end = min(blocked_end, window_to)
                if end <= window_from or start >= window_to:
                    continue
                if start > cursor:
                    break
                if end > cursor:
                    cursor = end
            earliest_available = min(cursor, window_to)
            result.append({
                "machine_id": machine.id,
                "machine_code": machine.machine_code,
                "machine_name": machine.machine_name,
                "workshop_name": workshop.workshop_name if workshop else None,
                "machine_type": machine.machine_type or machine.machine_model,
                "status": machine.status,
                "window": {"from_at": window_from, "to_at": window_to},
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
