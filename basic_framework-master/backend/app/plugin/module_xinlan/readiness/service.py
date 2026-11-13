"""Xinlan 排产就绪性（资源齐套 + 设备完备）服务端判定。

权威口径来源（``app/plugin/module_xinlan/schedule/service.py``）：

* ``_task_support_resources``（锁定/确认时解析并校验任务资源）；
* ``confirm_plan``（确认排产方案时的设备、时间窗与资源冲突校验）。

本模块把这些 ``raise CustomException`` 的校验换成"按批次汇总的问题列表"，
一条不多、一条不少，避免出现"就绪性页面说阻断、后端照样能排产"的不一致。
所有输入都来自数据库，不依赖前端状态，同一个 plan 反复查询结果完全一致。
"""

import re
import math
from datetime import datetime
from decimal import Decimal, InvalidOperation
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.plugin.module_xinlan.resource.service import (
    beam_available_in_window,
    beam_machine_compatible,
    beam_turnover_buffer_minutes,
    beam_type_compatible,
    rule_flag,
)
from app.utils.system_param_util import get_json_param
from app.plugin.module_xinlan.schedule.quantity_validation import validate_plan_quantities

# 织造大类的设备标识（与 _task_support_resources 的 machine_text 判定一致）：
# 不含 WARP —— 分经机台（machine_type=WARPING）与织造用的是同一套织轴，不该各占一套。
WEAVING_MACHINE_MARKERS = ("WEAVE", "织", "LOOM")
# 钢筘的可选用状态（与 _task_support_resources.choose_resource 一致）；
# 织轴不再只看这个集合，协议 §10.5 允许「预计了机 + 周转缓冲」早于任务开始的使用中轴参与排产。
RESOURCE_FREE_STATUS = ("AVAILABLE", "READY", "空闲", "可用")


def comb_row_is_available(row: dict) -> bool:
    """页面库存口径：迁移残留 MOUNTING 但仍有未在机数量的记录也可用。"""
    status = str(row.get("status") or "").strip().upper()
    if status in RESOURCE_FREE_STATUS:
        return True
    if status != "MOUNTING":
        return False
    try:
        return Decimal(str(row.get("in_machine_qty") or 0)) < Decimal(str(row.get("inventory_qty") or 0))
    except (InvalidOperation, ValueError):
        return False


# 库存“合格在库”口径（与 _task_support_resources 的库存子查询一致）
QUALIFIED_STOCK_SQL = (
    "COALESCE(i.quality_status, 'QUALIFIED') NOT IN ('UNQUALIFIED', '不合格') "
    "AND COALESCE(i.status, 'AVAILABLE') IN ('AVAILABLE', 'ACTIVE', '可用', '在库')"
)
# 每个检查项的 detail 都注明口径来源，方便用户信任判定结果
STANDARD_NOTE = "【口径同后端“锁定/确认”校验（_task_support_resources / confirm_plan），一条不多、一条不少】"


class ReadinessService:
    """排产就绪性业务层：按方案逐批次做 9 项检查。"""

    # 已开工任务占用的资源可能同时计入台账「在机数量」，核算时两边取大值防重复。
    EXECUTING_TASK_STATUS = {"RUNNING", "IN_PROGRESS", "STARTED", "COMPLETED", "DONE"}

    @staticmethod
    def _formal_route_id(plan: dict | None, relations: list[dict]) -> int | None:
        """Only an already formal chain may retain its historical route version."""
        tasks = [t for t in relations if t.get("kind") in {"dye", "weave"}]
        statuses = {"SCHEDULED", "CONFIRMED", "RUNNING", "IN_PROGRESS", "COMPLETED", "FINISHED"}
        executing = {"RUNNING", "IN_PROGRESS", "COMPLETED", "FINISHED"}
        # 任务被单独解锁后 status 仍是 SCHEDULED，只看任务状态会把“方案已确认、
        # 任务已解锁”的中间态继续算成已排产。正式事实必须要求资源仍在锁定，
        # 或任务已经进入执行；否则页面会一直显示已排产却无法申请解锁。
        locked = all(
            str(t.get("lock_state", "")).upper() == "LOCKED"
            or str(t.get("status", "")).upper() in executing
            for t in tasks
        )
        routes = {t.get("task_route_id") for t in tasks}
        if (plan and plan["status"] == "CONFIRMED" and tasks and locked
                and all(str(t.get("status", "")).upper() in statuses for t in tasks)
                and len(routes) == 1 and None not in routes):
            return next(iter(routes))
        return None

    # ------------------------------------------------------------------
    # 通用小工具
    # ------------------------------------------------------------------
    @staticmethod
    def _num(value: Any) -> Decimal | None:
        """把数据库返回值安全转成 Decimal，非法值返回 None。"""
        if value is None:
            return None
        try:
            result = Decimal(str(value))
        except (InvalidOperation, ValueError):
            return None
        if not result.is_finite():
            return None
        return result

    @staticmethod
    def _fnum(value: Any) -> float | None:
        """把数据库返回值安全转成 float（JSON 友好），非法值返回 None。"""
        result = ReadinessService._num(value)
        return None if result is None else float(result)

    @staticmethod
    def _fmt(value: Any) -> str:
        """把数量格式化成可读文本：整数不带小数，非整数按实际有效位最多保留四位。

        只保留两位会把 0.004 这类取整残差显示成「0」，让用户看到
        「缺口 0KG，不能锁定」这种自相矛盾的提示。
        """
        result = ReadinessService._num(value)
        if result is None:
            return "0"
        if result == result.to_integral_value():
            return str(int(result))
        return f"{float(result):.4f}".rstrip("0").rstrip(".")

    @classmethod
    def _check(cls, key: str, label: str, level: str, state: str, status: str, detail: str, with_note: bool = True) -> dict:
        """构造一个检查项结果；默认在 detail 末尾注明判定口径。"""
        return {
            "key": key,
            "label": label,
            "level": level,
            "state": state,
            "status": status,
            "detail": f"{detail}{STANDARD_NOTE}" if with_note else detail,
        }

    @staticmethod
    def _machine_marker_text(task: dict) -> str:
        """拼接机台文本，用于判断该任务是否属于织造/染色大类。"""
        return " ".join(
            str(value or "")
            for value in (task.get("machine_code"), task.get("machine_type"), task.get("machine_name"))
        ).upper()

    @classmethod
    def _is_weaving_machine(cls, task: dict) -> bool:
        """是否走织造资源校验路径（与 _task_support_resources 的 gate 条件一致）。"""
        return any(marker in cls._machine_marker_text(task) for marker in WEAVING_MACHINE_MARKERS)

    @classmethod
    def _is_dyeing_machine(cls, task: dict) -> bool:
        """是否走染色资源校验路径。"""
        text_value = cls._machine_marker_text(task)
        return any(marker in text_value for marker in ("DYE", "染", "DYEING"))

    # ------------------------------------------------------------------
    # 检查 1：技术工艺卡
    # ------------------------------------------------------------------
    @classmethod
    async def _check_tech(cls, session: AsyncSession, tenant_id: str, row: dict) -> dict:
        """订单必须存在 ACTIVE 的工艺卡绑定，且绑定路线本身有效。"""
        # Existing formal task versions are historical facts, independent of the
        # order's current binding. This does not authorize a new confirmation.
        if row.get("formal_route_id") is not None:
            route = (await session.execute(text("""
                SELECT route_code, route_version, status FROM public.xinlan_process_route
                WHERE tenant_id=:tenant_id AND id=:route_id
            """), {"tenant_id": tenant_id, "route_id": row["formal_route_id"]})).mappings().first()
            if route is None:
                return cls._check("tech", "技术工艺卡", "hard", "bad", "历史工艺版本缺失",
                                  "正式任务引用的工艺版本已不存在，需核对历史数据，不能自动替换。")
            return cls._check("tech", "技术工艺卡", "hard", "ok",
                              f"{route['route_code']} / {route['route_version']}（正式计划版本）",
                              "沿用已正式排产任务引用的工艺版本；后续版本停用不追溯撤销正式计划。"
                              "设备、数量、库存和实际冲突仍独立校验；新排产必须绑定有效工艺。")
        binding = (
            await session.execute(
                text(
                    """
                    SELECT b.route_id,
                           b.route_version AS binding_route_version,
                           b.technical_owner_name,
                           b.status AS binding_status,
                           b.bound_at,
                           route.route_code,
                           route.route_version,
                           route.status AS route_status
                    FROM public.xinlan_production_order_process_binding b
                    LEFT JOIN public.xinlan_process_route route
                      ON route.tenant_id = b.tenant_id AND route.id = b.route_id
                    WHERE b.tenant_id = :tenant_id
                      AND b.production_order_id = :production_order_id
                      AND b.status = 'ACTIVE'
                    ORDER BY b.bound_at DESC NULLS LAST, b.id DESC
                    LIMIT 1
                    """
                ),
                {"tenant_id": tenant_id, "production_order_id": row["production_order_id"]},
            )
        ).mappings().first()
        if binding is None:
            return cls._check(
                "tech",
                "技术工艺卡",
                "hard",
                "bad",
                "未绑定工艺卡",
                f"生产订单 {row['production_order_no']} 没有 ACTIVE 状态的工艺卡绑定"
                "（xinlan_production_order_process_binding），无法确认工艺路线。",
            )
        route_code = binding["route_code"] or f"route_id={binding['route_id']}"
        route_version = binding["route_version"] or binding["binding_route_version"]
        route_label = f"{route_code} / {route_version}" if route_version else str(route_code)
        route_status = str(binding["route_status"] or "").strip().upper()
        if route_status not in ("ACTIVE", "EFFECTIVE"):
            return cls._check(
                "tech",
                "技术工艺卡",
                "hard",
                "bad",
                f"{route_label} 已失效",
                f"绑定路线 {route_label} 当前状态为 {binding['route_status'] or '未知'}，"
                "不在 ACTIVE / EFFECTIVE 范围内。",
            )
        return cls._check(
            "tech",
            "技术工艺卡",
            "hard",
            "ok",
            route_label,
            f"生产订单 {row['production_order_no']} 绑定工艺卡 {route_label}"
            f"（技术负责人 {binding['technical_owner_name'] or '未登记'}），路线状态"
            f" {binding['route_status']}，有效。",
        )

    # ------------------------------------------------------------------
    # 检查 2：任务完整性
    # ------------------------------------------------------------------
    @staticmethod
    def _calendar_root_cause(plan_summary: dict | None, batch_no: str | None) -> str:
        """从方案生成告警里提炼“任务为什么没生成”的一句话原因。

        生成端在排不下时会写入形如「批次 X 的工序 6 没有可用设备时间窗（3009
        班次内剩余可生产时长 380 分钟，不足本工序所需的 853 分钟，工作日历仅
        维护至 2026-10-24；等 12 台候选设备）」的告警。整段告警会重复每台设备
        的日历截止日期，这里只保留需求时长、最长剩余时长和日历截止日。
        """
        warnings = (plan_summary or {}).get("warnings") or []
        prefix = f"批次 {batch_no} 的工序 "
        candidates = [
            str(item)
            for item in warnings
            if str(item).startswith(prefix) and "没有可用设备时间窗" in str(item)
        ]
        if not candidates:
            return ""
        # 工序链按顺序排产，越靠后的告警越接近“缺织造任务”的直接原因。
        text_value = candidates[-1]
        seq = re.search(r"的工序\s*(\d+)", text_value)
        required = re.search(r"所需的\s*(\d+)\s*分钟", text_value)
        remaining = [int(value) for value in re.findall(r"剩余可生产时长\s*(\d+)\s*分钟", text_value)]
        calendar_end = re.findall(r"工作日历仅维护至\s*(\d{4}-\d{2}-\d{2})", text_value)
        parts: list[str] = []
        if seq:
            parts.append(f"工序 {seq.group(1)}")
        if required:
            parts.append(f"需 {required.group(1)} 分钟")
        if remaining:
            parts.append(f"候选设备班次内最多剩余 {max(remaining)} 分钟")
        if calendar_end:
            parts.append(f"工作日历仅维护至 {min(calendar_end)}")
        if not parts:
            return ""
        return "，".join(parts)

    @staticmethod
    def _calendar_root_cause_live(root_cause: str, machine_end, workshop_end) -> str:
        """方案存档告警里的「日历仅维护至 X」会过期：用户延长日历后，旧方案生成的
        告警还在反复让人去延长日历。这里拿当前设备级/车间级日历覆盖重新判定，
        把下一步动作换成「重新生成方案」或「先同步到排产引擎」。

        口径与排产引擎一致：只认 resource_type=MACHINE、calendar_type=WORK、
        status=ACTIVE 的行（schedule/service.py 的 _calendar_coverage）。
        """
        if not root_cause or "工作日历仅维护至" not in root_cause:
            return root_cause
        stored_match = re.search(r"工作日历仅维护至\s*(\d{4}-\d{2}-\d{2})", root_cause)
        if not stored_match:
            return root_cause
        try:
            stored_date = datetime.strptime(stored_match.group(1), "%Y-%m-%d").date()
        except ValueError:
            return root_cause
        seq = re.search(r"工序\s*(\d+)", root_cause)
        required = re.search(r"需\s*(\d+)\s*分钟", root_cause)
        prefix = "，".join(
            part
            for part in (
                f"工序 {seq.group(1)}" if seq else "",
                f"需 {required.group(1)} 分钟" if required else "",
            )
            if part
        )
        machine_date = machine_end.date() if isinstance(machine_end, datetime) else None
        workshop_date = workshop_end.date() if isinstance(workshop_end, datetime) else None
        if machine_date is not None and machine_date > stored_date:
            return (
                f"{prefix}，工作日历现已维护至 {machine_date:%Y-%m-%d}，"
                "方案生成于日历延长前，请重新生成方案以补出织造任务"
            )
        if (
            workshop_date is not None
            and machine_date is not None
            and workshop_date > machine_date
        ):
            return (
                f"{prefix}，车间日历已设置至 {workshop_date:%Y-%m-%d} 但未同步到排产引擎"
                f"（设备级日历仅维护至 {machine_date:%Y-%m-%d}），请先同步再重新生成方案"
            )
        return root_cause

    @classmethod
    def _check_task(
        cls,
        row: dict,
        relations: list[dict],
        plan_summary: dict | None = None,
        calendar_hint: tuple | None = None,
    ) -> dict:
        """本方案内该批次必须同时存在非取消的染色任务和织造任务。"""
        dye_tasks = [t for t in relations if t["kind"] == "dye"]
        weave_tasks = [t for t in relations if t["kind"] == "weave"]
        # 合缸共享 = 该任务通过 xinlan_schedule_task_batch 实际服务多个批次
        shared_dye = [t for t in dye_tasks if t["serves_batch_count"] > 1]
        own_dye = [t for t in dye_tasks if t["serves_batch_count"] <= 1]
        shared_weave = [t for t in weave_tasks if t["serves_batch_count"] > 1]
        own_weave = [t for t in weave_tasks if t["serves_batch_count"] <= 1]
        root_cause = cls._calendar_root_cause(plan_summary, row.get("batch_no"))
        if calendar_hint and not weave_tasks:
            root_cause = cls._calendar_root_cause_live(
                root_cause, calendar_hint[0], calendar_hint[1]
            )
        cause_text = f"根因：{root_cause}。" if root_cause else ""
        counts = f"（染色任务 {len(dye_tasks)} 个、织造任务 {len(weave_tasks)} 个）"
        detail = (
            f"染色任务 {len(dye_tasks)} 个、织造任务 {len(weave_tasks)} 个（本方案内非取消任务）；"
            f"其中本批次专属染色任务 {len(own_dye)} 个、合缸共享染色任务 {len(shared_dye)} 个"
            "（通过 xinlan_schedule_task_batch 服务多批次）、"
            f"本批次专属织造任务 {len(own_weave)} 个、合缸共享织造任务 {len(shared_weave)} 个。"
        )
        if not dye_tasks and not weave_tasks:
            return cls._check(
                "task",
                "任务完整性",
                "hard",
                "bad",
                "染色与织造任务均缺失",
                f"本方案内既没有覆盖该批次的非取消染色任务，也没有织造任务{counts}。{cause_text}",
            )
        if not dye_tasks:
            return cls._check(
                "task",
                "任务完整性",
                "hard",
                "bad",
                "缺少染色任务",
                f"本方案内没有覆盖该批次的非取消染色任务{counts}。{cause_text}",
            )
        if not weave_tasks:
            return cls._check(
                "task",
                "任务完整性",
                "hard",
                "bad",
                "缺少织造任务",
                f"本方案内没有覆盖该批次的非取消织造任务{counts}。{cause_text}",
            )
        return cls._check(
            "task",
            "任务完整性",
            "hard",
            "ok",
            f"染色 {len(dye_tasks)} / 织造 {len(weave_tasks)}",
            detail,
        )

    # ------------------------------------------------------------------
    # 检查 3：原纱供给（逐条 yarn 判断，与锁定校验收敛一致）
    # ------------------------------------------------------------------
    @classmethod
    async def _check_yarn(
        cls,
        session: AsyncSession,
        tenant_id: str,
        row: dict,
        relations: list[dict],
        dye_resources_by_task: dict[int, dict] | None = None,
        dye_resource_errors: dict[int, str] | None = None,
    ) -> dict:
        """染色任务逐条校验 BOM 定额与缺口，判定条件与锁定校验完全一致。"""
        dye_tasks = [t for t in relations if t["kind"] == "dye"]
        if not dye_tasks:
            return cls._check(
                "yarn",
                "原纱供给",
                "hard",
                "bad",
                "无染色任务可核算",
                "该批次在本方案内没有染色任务，无法通过染色资源接口核算原纱需求。",
            )

        parts: list[str] = []
        for task in dye_tasks:
            try:
                task_id = int(task["task_id"])
                if dye_resources_by_task is None:
                    context = await cls._dye_resources(session, tenant_id, task_id)
                else:
                    if dye_resource_errors and task_id in dye_resource_errors:
                        raise RuntimeError(dye_resource_errors[task_id])
                    context = dye_resources_by_task.get(task_id)
                    if context is None:
                        raise RuntimeError("未找到染色排产任务")
            except Exception as error:  # noqa: BLE001 - 单任务异常不能拖垮整个方案判定
                return cls._check(
                    "yarn",
                    "原纱供给",
                    "hard",
                    "bad",
                    "染色资源读取失败",
                    f"任务 {task['task_no']} 读取染色资源失败：{error}",
                )

            yarns = context.get("yarns") or []
            if not yarns:
                return cls._check(
                    "yarn",
                    "原纱供给",
                    "hard",
                    "bad",
                    "未配置染色纱线物料",
                    f"任务 {task['task_no']} 未配置染色纱线物料（BOM 与排产参数的经/纬纱均未挂接）。",
                )

            for yarn in yarns:
                code = yarn.get("material_code")
                if not code:
                    return cls._check(
                        "yarn",
                        "原纱供给",
                        "hard",
                        "bad",
                        "缺少染色纱线物料",
                        f"任务 {task['task_no']} 缺少染色纱线物料（material_code 为空）。",
                    )
                if not yarn.get("requirement_known"):
                    return cls._check(
                        "yarn",
                        "原纱供给",
                        "hard",
                        "bad",
                        "缺少有效 BOM 定额",
                        f"任务 {task['task_no']} 的纱线 {code} 缺少有效 BOM 定额，无法核算需求量。",
                    )
                shortage = cls._num(yarn.get("shortage_qty")) or Decimal(0)
                unit = yarn.get("quantity_unit") or "kg"
                # has_shortage 由 _build_dye_resources 统一判定：折单耗按 6 位小数取整
                # 产生的极小残差（如 0.004KG）不算缺口，否则就绪性页面与锁定校验
                # 会因一个取整误差把整单判成阻断。
                if not yarn.get("inventory_data_synced", False):
                    return cls._check(
                        "yarn",
                        "原纱供给",
                        "hard",
                        "bad",
                        "原纱供给数据未同步",
                        f"纱线 {code} 尚无库存同步记录，无法确认供给状态，请同步后重新检查。",
                    )
                if yarn.get("has_shortage") or yarn.get("has_spot_shortage"):
                    arrival_risk = yarn.get("purchase_arrival_risk")
                    arrival_note = ""
                    if arrival_risk == "BUFFER_RISK":
                        arrival_note = "，采购到货落在安全缓冲内"
                    elif arrival_risk == "LATE":
                        arrival_note = "，采购到货晚于最迟到仓节点"
                    elif arrival_risk == "NO_GUARANTEE":
                        arrival_note = "，当前没有可确认的采购到货保障"
                    parts.append(
                        f"任务 {task['task_no']}：{code}（{yarn.get('material_name')}）需求 "
                        f"{cls._fmt(yarn.get('required_qty'))}{unit}，现货可用 "
                        f"{cls._fmt(yarn.get('spot_available_qty', yarn.get('net_available_qty')))}{unit}，现货缺口 "
                        f"{cls._fmt(yarn.get('spot_shortage_qty', shortage))}{unit}；"
                        f"计划到货保障 {cls._fmt(yarn.get('inbound_qty'))}{unit}，"
                        f"开工前须实际齐套，当前保留为最晚备齐风险{arrival_note}"
                    )
                    continue
                if yarn.get("purchase_arrival_risk") == "BUFFER_RISK":
                    parts.append(
                        f"任务 {task['task_no']}：{code} 到货时间落在采购安全缓冲内，"
                        "当前数量可覆盖，但建议跟踪到货"
                    )
                    continue
                if yarn.get("purchase_arrival_risk") == "LATE":
                    parts.append(
                        f"任务 {task['task_no']}：{code} 采购到货晚于最迟到仓节点，"
                        "当前数量可覆盖但需立即跟踪"
                    )
                    continue
                parts.append(
                    f"任务 {task['task_no']}：{code}（{yarn.get('material_name')}）需求 "
                    f"{cls._fmt(yarn.get('required_qty'))}{unit}，现货 {cls._fmt(yarn.get('stock_qty'))}"
                    f" + 余料 {cls._fmt(yarn.get('leftover_qty'))}"
                    f" + 本单已领 {cls._fmt(yarn.get('picked_qty'))} - 他单开放预占 "
                    f"{cls._fmt(yarn.get('reserved_qty'))} = {cls._fmt(yarn.get('net_available_qty'))}{unit}，无缺口"
                )

        has_shortage_risk = any("最晚备齐风险" in item for item in parts)
        return cls._check(
            "yarn",
            "原纱供给",
            "soft" if has_shortage_risk else "hard",
            "warn" if has_shortage_risk else "ok",
            f"{len(dye_tasks)}个染色任务原纱供给已同步"
            + ("，存在最晚备齐风险" if has_shortage_risk else "且无缺口"),
            "；".join(parts) + "。",
        )

    @staticmethod
    async def _dye_resources(session: AsyncSession, tenant_id: str, task_id: int) -> dict:
        """延迟导入 schedule 模块，避免就绪性模块和排产模块产生循环依赖。"""
        from app.plugin.module_xinlan.schedule.service import ScheduleService

        return await ScheduleService.get_dye_resources(session, tenant_id, task_id)

    @staticmethod
    async def _dye_resources_batch(
        session: AsyncSession,
        tenant_id: str,
        task_ids: list[int],
    ) -> tuple[dict[int, dict], dict[int, str]]:
        """批量读取同一方案的染色资源，保持与单任务接口相同的业务口径。"""
        from app.plugin.module_xinlan.schedule.service import ScheduleService

        return await ScheduleService.get_dye_resources_batch(session, tenant_id, task_ids)

    # ------------------------------------------------------------------
    # 检查 4 / 8：染色、织造设备可用性
    # ------------------------------------------------------------------
    @staticmethod
    async def _load_operation_mappings(session: AsyncSession, tenant_id: str, pairs: list[tuple[int, int]]) -> dict[tuple[int, int], list[dict]]:
        """读取 产品-工序 对应的 ACTIVE 设备映射（照抄 confirm_plan 的 mappings 查询）。

        设备能力按面料类别维护，因此同类产品在同一工序上的映射也算该产品的候选
        设备；返回的键仍然是待判定产品自己的 (product_id, operation_id)。
        """
        unique_pairs = sorted({(int(product_id), int(operation_id)) for product_id, operation_id in pairs})
        if not unique_pairs:
            return {}
        rows = (
            await session.execute(
                text(
                    """
                    SELECT want.product_id AS scope_product_id, map.operation_id,
                           map.resource_type, map.resource_code, map.status
                    FROM unnest(CAST(:product_ids AS bigint[]), CAST(:operation_ids AS bigint[]))
                      AS want(product_id, operation_id)
                    JOIN public.xinlan_product AS target
                      ON target.tenant_id = :tenant_id
                     AND target.id = want.product_id
                    JOIN public.xinlan_product_resource_mapping map
                      ON map.tenant_id = :tenant_id
                     AND map.operation_id = want.operation_id
                     AND map.status = 'ACTIVE'
                    JOIN public.xinlan_product AS src
                      ON src.tenant_id = map.tenant_id
                     AND src.id = map.product_id
                    WHERE map.tenant_id = :tenant_id
                      AND map.status = 'ACTIVE'
                      AND (
                          map.product_id = want.product_id
                          OR (
                              NULLIF(btrim(target.product_category), '') IS NOT NULL
                              AND NULLIF(btrim(target.product_category), '')
                                  = NULLIF(btrim(src.product_category), '')
                          )
                      )
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "product_ids": [pair[0] for pair in unique_pairs],
                    "operation_ids": [pair[1] for pair in unique_pairs],
                },
            )
        ).mappings().all()
        mapping_map: dict[tuple[int, int], list[dict]] = {}
        for item in rows:
            mapping_map.setdefault(
                (int(item["scope_product_id"]), int(item["operation_id"])), []
            ).append(dict(item))
        return mapping_map

    @classmethod
    async def _check_machine(
        cls,
        session: AsyncSession,
        tenant_id: str,
        kind: str,
        relations: list[dict],
        mapping_map: dict[tuple[int, int], list[dict]] | None = None,
    ) -> dict:
        """任务必须已分配机台、机台为 AVAILABLE，且命中产品-工序资源映射。

        三条判定分别照抄 confirm_plan 第 2349-2363 行：
        设备存在且 status == 'AVAILABLE'、工艺与产品关联存在、
        _machine_matches_operation 判定设备属于该产品该工序的可用范围。
        """
        if kind == "dye":
            key, label, name = "dye_machine", "染色资源", "染色"
        else:
            key, label, name = "weave_machine", "织造资源", "织造"
        tasks = [t for t in relations if t["kind"] == kind]
        if not tasks:
            return cls._check(
                key,
                label,
                "hard",
                "bad",
                f"缺少{name}任务",
                f"本方案内没有覆盖该批次的非取消{name}任务，无法确认设备分配。",
            )

        missing = [t for t in tasks if t["machine_id"] is None]
        if missing:
            nos = "、".join(str(t["task_no"]) for t in missing)
            return cls._check(
                key,
                label,
                "hard",
                "bad",
                f"{name}机台未分配",
                f"{len(missing)}个{name}任务未分配机台（machine_id 为空）：{nos}。",
            )

        machine_ids = sorted({int(t["machine_id"]) for t in tasks})
        rows = (
            await session.execute(
                text(
                    """
                    SELECT m.id, m.machine_code, m.machine_name, m.machine_type, m.status,
                           w.workshop_name
                    FROM public.xinlan_machine m
                    LEFT JOIN public.xinlan_workshop w
                      ON w.tenant_id = m.tenant_id AND w.id = m.workshop_id
                    WHERE m.tenant_id = :tenant_id
                      AND m.id = ANY(:machine_ids)
                    """
                ),
                {"tenant_id": tenant_id, "machine_ids": machine_ids},
            )
        ).mappings().all()
        machine_map = {int(item["id"]): item for item in rows}

        # 1) 设备必须存在且 status == 'AVAILABLE'
        unavailable: list[str] = []
        for machine_id in machine_ids:
            machine = machine_map.get(machine_id)
            if machine is None:
                unavailable.append(f"machine_id={machine_id}（设备台账缺失）")
                continue
            if str(machine["status"] or "").strip() != "AVAILABLE":
                unavailable.append(f"{machine['machine_code']}（status={machine['status'] or '空'}）")
        if unavailable:
            return cls._check(
                key,
                label,
                "hard",
                "bad",
                f"{len(unavailable)}台{name}机台不可用",
                "设备状态必须为 AVAILABLE（与 confirm_plan 一致），当前不可用："
                + "、".join(unavailable)
                + "。",
            )

        # 2) 工艺与产品关联必须存在
        for task in tasks:
            if task.get("operation_id") is None or task.get("product_id") is None:
                return cls._check(
                    key,
                    label,
                    "hard",
                    "bad",
                    "缺少工艺或产品关联",
                    f"任务 {task['task_no']} 缺少工艺或产品关联（operation 或 product 为空），"
                    "与 confirm_plan 一致判定为阻断。",
                )

        # 3) 命中产品-工序资源映射（_machine_matches_operation）
        if mapping_map is not None:
            for task in tasks:
                pair = (int(task["product_id"]), int(task["operation_id"]))
                operation_mappings = mapping_map.get(pair, [])
                machine = machine_map.get(int(task["machine_id"]))
                machine_code = machine["machine_code"] if machine else None
                if not operation_mappings:
                    return cls._check(
                        key,
                        label,
                        "hard",
                        "bad",
                        "缺少产品工序资源映射",
                        f"任务 {task['task_no']} 的产品 product_id={pair[0]} 与工序 "
                        f"operation_id={pair[1]} 没有 ACTIVE 的 xinlan_product_resource_mapping，"
                        "无法判定设备能力，与 confirm_plan 一致判定为阻断。",
                    )
                hit = any(
                    mapping["resource_type"] == task.get("operation_resource_type")
                    and mapping["resource_code"] == machine_code
                    for mapping in operation_mappings
                )
                if not hit:
                    allowed = "、".join(
                        sorted(
                            {
                                mapping["resource_code"]
                                for mapping in operation_mappings
                                if mapping["resource_type"] == task.get("operation_resource_type")
                            }
                        )
                    ) or "无"
                    return cls._check(
                        key,
                        label,
                        "hard",
                        "bad",
                        f"{machine_code} 不符合产品工序资源映射",
                        f"任务 {task['task_no']} 的{name}设备 {machine_code} 未命中产品 "
                        f"product_id={pair[0]}、工序 operation_id={pair[1]}（resource_type="
                        f"{task.get('operation_resource_type')}）的 ACTIVE 映射；"
                        f"该工序允许的设备为：{allowed}。与 confirm_plan 的 "
                        "_machine_matches_operation 一致判定为阻断。",
                    )

        codes = [machine_map[mid]["machine_code"] for mid in machine_ids if mid in machine_map]
        task_desc = "、".join(f"{t['task_no']}→{t['machine_code']}" for t in tasks)
        mapping_desc = ""
        if mapping_map is not None:
            mapping_desc = "".join(
                f"任务 {t['task_no']} 已命中产品-工序资源映射（product_id={t['product_id']}、"
                f"operation_id={t['operation_id']}、resource_type={t.get('operation_resource_type')}、"
                f"resource_code={t['machine_code']}）；"
                for t in tasks
            )
        return cls._check(
            key,
            label,
            "hard",
            "ok",
            "、".join(codes),
            f"{len(tasks)}个{name}任务均已分配机台且状态为 AVAILABLE：{task_desc}。{mapping_desc}",
        )

    # ------------------------------------------------------------------
    # 检查 5 / 6：织轴、钢筘编号级可用性
    # ------------------------------------------------------------------
    @classmethod
    async def _choose_resource(cls, context: dict, task: dict, resource_type: str, preferred_code: str | None) -> tuple[int | None, str | None]:
        """单选入口：钢筘等按单编号占用的资源走这个。"""
        picked = cls._choose_resources(context, task, resource_type, preferred_code, 1)
        return picked[0] if picked else (None, None)

    @classmethod
    def _choose_resources(
        cls,
        context: dict,
        task: dict,
        resource_type: str,
        preferred_code: str | None,
        need: int = 1,
        reserved_codes: set[str] | None = None,
        required_beam_type: str | None = None,
        preferred_beam_type: str | None = None,
        preferred_machine_model: str | None = None,
        preferred_specification: str | None = None,
    ) -> list[tuple[int, str]]:
        """照抄 _task_support_resources.choose_resources 的编号选择逻辑（可多选）。

        织轴候选须满足协议 §10.5：状态空闲，或「预计了机时间 + 周转缓冲」不晚于本任务开始；
        钢筘仍只认 AVAILABLE/READY/空闲/可用。两者都还要求本任务时间窗内没有 status='HELD'
        的 xinlan_resource_reservation 冲突，且不与本次方案内已选编号重复。
        新选织轴先空轴后预计释放，同一档首选编号优先，再按 id 升序，最多取 need 个。
        织轴一次要按台账口径锁多根，所以这里必须支持多选，否则就绪性会比
        确认排产宽松（说 ok 却锁定失败）。
        """
        key = "beams" if resource_type == "BEAM" else "combs"
        code_key = "beam_code" if resource_type == "BEAM" else "comb_code"
        candidates = sorted(
            context[key],
            key=lambda item: (
                0 if resource_type != "BEAM" or item.get("status") in ("AVAILABLE", "READY", "空闲", "可用") else 1,
                0 if resource_type != "BEAM" or not preferred_specification or str(item.get("specification") or "").strip() == str(preferred_specification).strip() else 1,
                0 if resource_type != "BEAM" or not preferred_beam_type or str(item.get("beam_type") or "").strip() == str(preferred_beam_type).strip() else 1,
                0 if resource_type != "BEAM" or not preferred_machine_model or beam_machine_compatible(
                    preferred_machine_model, task.get("machine_code"), task.get("machine_model")
                ) else 1,
                0 if item[code_key] == preferred_code else 1, item["id"]),
        )
        # 同一方案内的钢筘/织轴只有在时间窗重叠时才互斥。
        # 旧逻辑把 selected 里的编号全局排除，导致前两道连续工序选过一把钢筘后，
        # 后续不重叠工序也永远不能复用；库存明明有 1 把可用钢筘，却被错误判为时窗可用 0。
        blocked = set(reserved_codes or set())
        for selected_item in context.get("selected", []):
            if len(selected_item) >= 4:
                selected_kind, selected_code, selected_start, selected_end = selected_item[:4]
                overlaps = (
                    task.get("start_at") is not None
                    and task.get("end_at") is not None
                    and selected_start is not None
                    and selected_end is not None
                    and task["start_at"] < selected_end
                    and task["end_at"] > selected_start
                )
                if selected_kind == resource_type and overlaps:
                    blocked.add(selected_code)
            else:
                # 兼容旧上下文格式；仅在无法取得时间窗时保守互斥。
                selected_kind, selected_code = selected_item[:2]
                if selected_kind == resource_type:
                    blocked.add(selected_code)
        eligible = []
        for candidate in candidates:
            code = candidate[code_key]
            if not code or code in blocked:
                continue
            if resource_type == "BEAM" and not (
                (
                    bool(candidate.get("is_universal"))
                    or (
                        candidate.get("workshop_id") is not None
                        and candidate.get("workshop_id") == task.get("machine_workshop_id")
                    )
                )
                and
                beam_available_in_window(
                    candidate.get("status"),
                    candidate.get("expected_off_machine_at"),
                    beam_turnover_buffer_minutes(
                        context.get("beam_buffer_hours"),
                        candidate.get("turnover_buffer_minutes"),
                    ),
                    task.get("start_at"),
                    actual_off_machine_at=candidate.get("actual_off_machine_at"),
                    expected_return_at=candidate.get("expected_return_at"),
                    actual_return_at=candidate.get("actual_return_at"),
                    outsourced=bool(candidate.get("occupancy_is_outsourced")),
                    cycle_started_at=candidate.get("cycle_started_at"),
                    current_cycle_id=candidate.get("occupancy_cycle_id"),
                    event_cycle_id=candidate.get("actual_event_cycle_id"),
                )
                # 显式轴型始终是硬约束；空轴型表示自动推导，才允许从台账候选中选择。
                and (
                    (
                        not required_beam_type
                        or (
                            bool(str(candidate.get("beam_type") or "").strip())
                            and beam_type_compatible(candidate.get("beam_type"), required_beam_type)
                        )
                    )
                    and (
                        not context.get("beam_strict_type", True)
                        or beam_machine_compatible(
                            candidate.get("compatible_machine_types"),
                            task.get("machine_code"),
                            task.get("machine_model"),
                        )
                    )
                )
            ):
                continue
            if cls._has_reservation_conflict(
                resource_type,
                code,
                task.get("start_at"),
                task.get("end_at"),
                context["held_reservations"],
                task.get("task_id"),
            ):
                continue
            eligible.append(candidate)
        if resource_type == "BEAM" and not required_beam_type:
            groups = {}
            for candidate in eligible:
                key = str(candidate.get("beam_type") or "").strip() or "未维护轴型"
                groups.setdefault(key, []).append(candidate)
            ranked = sorted(groups.values(), key=lambda group: (-len(group), group[0]["id"]))
            selected = next(
                (group[: max(1, need)] for group in ranked if len(group) >= max(1, need)),
                [item for group in ranked for item in group][: max(1, need)],
            )
        else:
            selected = eligible[: max(1, need)]
        picked = [(candidate["id"], candidate[code_key]) for candidate in selected]
        return picked

    @staticmethod
    def _has_reservation_conflict(
        resource_type: str,
        resource_code: str,
        start_at: datetime | None,
        end_at: datetime | None,
        reservations: list[dict],
        exclude_task_id: int | None = None,
    ) -> bool:
        """检查织轴/钢筘在给定时间窗内是否已被 HELD 预占（照抄后端同名方法）。

        物料按数量供给不是编号级互斥资源，因此 MATERIAL 永远不算冲突。
        """
        if resource_type == "MATERIAL":
            return False
        if start_at is None or end_at is None:
            return False
        return any(
            item["resource_type"] == resource_type
            and item["resource_code"] == resource_code
            and item["task_id"] != exclude_task_id
            and start_at < item["reserved_to"]
            and end_at > item["reserved_from"]
            for item in reservations
        )

    @staticmethod
    def _own_held_codes(context: dict, task: dict, resource_type: str) -> list[str]:
        """本任务已持有（HELD 预占）的资源编号，去重排序。

        确认排产会把选定的织轴写成 HELD 预占，这批轴在台账里随即变成
        「上织机中/使用中」，不再出现在空闲候选池里；就绪性与锁定校验必须单独认它们。
        """
        task_id = task.get("task_id")
        if task_id is None:
            return []
        return sorted(
            {
                str(item["resource_code"])
                for item in context.get("held_reservations") or []
                if item.get("resource_type") == resource_type
                and item.get("task_id") == task_id
                and item.get("resource_code")
            }
        )

    @classmethod
    async def _load_param_map(cls, session: AsyncSession, tenant_id: str, batch_ids: list[int]) -> dict[int, dict]:
        """按 批次 → 最新 ACTIVE 排产参数 读取织轴、钢筘与经纬纱物料。

        查询条件与 join 方式照抄 _task_support_resources / confirm_plan：
        product_id + batch.route_id + status='ACTIVE'，
        ORDER BY effective_from DESC NULLS LAST, id DESC。
        """
        if not batch_ids:
            return {}
        rows = (
            await session.execute(
                text(
                    """
                    SELECT pb.id AS batch_id,
                           product.product_code,
                           product.product_category,
                           p.beam_id, p.comb_id, p.beam_type,
                           p.reed_specification, p.required_reed_qty,
                           p.warp_material_id, p.weft_material_id,
                           beam.beam_code, beam.status AS beam_status,
                           beam.workshop_id AS parameter_beam_workshop_id,
                           beam.is_universal AS parameter_beam_is_universal,
                           tech_beam.beam_code AS tech_card_beam_code,
                           tech_beam.beam_specification AS tech_card_beam_specification,
                           tech_beam.beam_type AS tech_card_beam_type,
                           tech_beam.machine_model AS tech_card_machine_model,
                           COALESCE(NULLIF(trim(tech_beam.beam_code), ''), beam.beam_code)
                               AS preferred_beam_code,
                           COALESCE(NULLIF(trim(tech_beam.beam_specification), ''), beam.specification,
                                    NULLIF(trim(order_card.item_c_spec), '')) AS preferred_beam_specification,
                           tech_beam.beam_type AS preferred_beam_type,
                           comb.comb_code, comb.status AS comb_status,
                           warp.material_code AS warp_code, warp.material_name AS warp_name,
                           warp.specification AS warp_specification,
                           weft.material_code AS weft_code, weft.material_name AS weft_name,
                           COALESCE((
                               SELECT SUM(i.on_hand_qty)
                               FROM public.xinlan_inventory_lot i
                               WHERE i.tenant_id = p.tenant_id
                                 AND i.material_id = p.warp_material_id
                                 AND %s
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
                                 AND %s
                                 AND COALESCE(i.source_system, 'WMS') <> 'WMS-PICKED'
                           ), 0) AS weft_available_qty,
                           COALESCE((
                               SELECT COUNT(*)
                               FROM public.xinlan_inventory_lot i
                               WHERE i.tenant_id = p.tenant_id
                                 AND i.material_id = p.weft_material_id
                           ), 0) AS weft_inventory_row_count
                    FROM public.xinlan_production_batch pb
                    JOIN public.xinlan_production_order production_order
                      ON production_order.tenant_id = pb.tenant_id
                     AND production_order.id = pb.production_order_id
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
                      ON p.tenant_id = pb.tenant_id
                     AND p.product_id = line.product_id
                     AND p.route_id = pb.route_id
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
                    WHERE pb.tenant_id = :tenant_id
                      AND pb.id = ANY(:batch_ids)
                    ORDER BY pb.id, p.effective_from DESC NULLS LAST, p.id DESC NULLS LAST
                    """
                    % (QUALIFIED_STOCK_SQL, QUALIFIED_STOCK_SQL)
                ),
                {"tenant_id": tenant_id, "batch_ids": batch_ids},
            )
        ).mappings().all()
        param_map: dict[int, dict] = {}
        for item in rows:
            batch_id = int(item["batch_id"])
            if batch_id not in param_map:
                value = dict(item)
                value["beam_type"] = str(value.get("beam_type") or value.get("tech_card_beam_type") or "").strip() or None
                value["preferred_beam_type"] = value.get("tech_card_beam_type")
                value["preferred_machine_model"] = value.get("tech_card_machine_model")
                param_map[batch_id] = value
        return param_map

    @classmethod
    async def _load_resource_context(cls, session: AsyncSession, tenant_id: str) -> dict:
        """一次性读取可选织轴、钢筘与 HELD 预占，避免逐任务重复全表扫描。"""
        beams = (
            await session.execute(
                text(
                    """
                    SELECT id, beam_code, status, beam_type, compatible_machine_types, current_batch_id,
                           workshop_id, is_universal,
                           expected_off_machine_at, turnover_buffer_minutes,
                           actual_off_machine_at, expected_return_at, actual_return_at,
                           occupancy_is_outsourced, cycle_started_at,
                           occupancy_cycle_id, actual_event_cycle_id
                    FROM public.xinlan_beam
                    WHERE tenant_id = :tenant_id
                    ORDER BY id
                    """
                ),
                {"tenant_id": tenant_id},
            )
        ).mappings().all()
        combs = (
            await session.execute(
                text(
                    """
                    SELECT id, comb_code, specification, status, inventory_qty, in_machine_qty
                    FROM public.xinlan_comb
                    WHERE tenant_id = :tenant_id
                    ORDER BY id
                    """
                ),
                {"tenant_id": tenant_id, "statuses": list(RESOURCE_FREE_STATUS)},
            )
        ).mappings().all()
        reservations = (
            await session.execute(
                text(
                    """
                    SELECT r.task_id, r.resource_type, r.resource_code, r.resource_specification,
                           COALESCE(r.reserved_qty, 1) AS reserved_qty, r.reserved_from, r.reserved_to,
                           t.lock_state AS task_lock_state, t.status AS task_status
                    FROM public.xinlan_resource_reservation r
                    LEFT JOIN public.xinlan_schedule_task t
                      ON t.tenant_id = r.tenant_id AND t.id = r.task_id
                    WHERE r.tenant_id = :tenant_id
                      AND r.status = 'HELD'
                      AND r.resource_type = ANY(:resource_types)
                    """
                ),
                {"tenant_id": tenant_id, "resource_types": ["BEAM", "COMB"]},
            )
        ).mappings().all()
        # 协议 §10.5 的周转缓冲取系统设置全局值（资源与预警 → 织轴了机周转缓冲，小时），
        # 与 _task_support_resources / _check_insert_resources 同一份来源。
        resource_rules = (
            await get_json_param("xinlan_operational_rules", session, tenant_id=tenant_id)
        ).get("resource", {})
        return {
            "beams": [dict(item) for item in beams],
            "combs": [dict(item) for item in combs],
            "held_reservations": [dict(item) for item in reservations],
            "beam_buffer_hours": resource_rules.get("beam_turnaround_hours"),
            "beam_strict_type": rule_flag(resource_rules.get("beam_type_strict_check"), True),
            "selected": [],
        }

    @classmethod
    async def _executed_beam_check(cls, session, tenant_id, task, context):
        """Protocol §15: execution facts take priority over new history fields.

        No new allocation, demand inference, history import or reservation write.
        A locked/SCHEDULED task alone is not evidence of execution.
        """
        if session is None or not task or task.get('status') not in {
            'SCHEDULED','RUNNING','IN_PROGRESS','STARTED','COMPLETED','DONE'
        }:
            return None
        facts = (await session.execute(text("""
            SELECT t.id,t.status,t.beam_demand_qty,t.start_at,t.end_at,
                (t.status IN ('RUNNING','IN_PROGRESS','STARTED','COMPLETED','DONE')
                 OR EXISTS(SELECT 1 FROM public.xinlan_production_report pr
                    WHERE pr.tenant_id=t.tenant_id AND pr.task_id=t.id AND pr.is_valid=true
                     AND pr.reported_at<=now() AND nullif(trim(pr.source_system),'') IS NOT NULL
                     AND (coalesce(pr.good_qty,0)+coalesce(pr.scrap_qty,0)>0
                          OR pr.report_type IN ('START','STARTED','RUNNING','COMPLETE','COMPLETED','FINISH')))) execution_fact
            FROM public.xinlan_schedule_task t JOIN public.xinlan_schedule_plan p
             ON p.tenant_id=t.tenant_id AND p.id=t.plan_id
            WHERE t.tenant_id=:tenant AND t.id=:task
             AND p.confirmed_at IS NOT NULL AND p.status NOT IN ('DRAFT','TRIAL','CANCELLED','CANCELED')
             AND t.status IN ('SCHEDULED','RUNNING','IN_PROGRESS','STARTED','COMPLETED','DONE')
        """), {'tenant':tenant_id,'task':task['task_id']})).mappings().first()
        if not facts or not facts['execution_fact']:
            return None
        assigned = (await session.execute(text("""
            SELECT DISTINCT b.id,b.beam_code,b.status FROM public.xinlan_beam b
            JOIN public.xinlan_schedule_task t ON t.tenant_id=b.tenant_id
            WHERE t.tenant_id=:tenant AND t.id=:task AND
             (b.id=t.beam_id OR coalesce(t.beam_ids,'[]'::jsonb) @> jsonb_build_array(b.id)
              OR EXISTS(SELECT 1 FROM public.xinlan_resource_reservation r
                WHERE r.tenant_id=t.tenant_id AND r.task_id=t.id AND r.resource_type='BEAM'
                 AND r.resource_code=b.beam_code AND r.status IN ('HELD','RELEASED')))
            ORDER BY b.id
        """), {'tenant':tenant_id,'task':task['task_id']})).mappings().all()
        if not assigned:
            return None  # No actual numbered allocation: no grandfathering.
        codes = [b['beam_code'] for b in assigned]
        completed = facts['status'] in {'COMPLETED','DONE'}
        problems = []
        if not completed:
            held = set(cls._own_held_codes(context, task, 'BEAM'))
            if not set(codes).issubset(held):
                problems.append('执行中织轴分配缺少对应有效预占，需核实资源释放异常')
            if any(b['status'] in {'MAINTENANCE','SCRAPPED'} for b in assigned):
                problems.append('执行中已分配织轴存在维修或报废异常')
            if facts['beam_demand_qty'] and len(codes)<facts['beam_demand_qty']:
                problems.append('实际编号分配少于原正式计划已记录的需求数量')
            for reservation in context.get('held_reservations', []):
                if (reservation['resource_type']=='BEAM' and reservation['resource_code'] in codes
                    and reservation['task_id']!=task['task_id'] and facts['start_at'] and facts['end_at']
                    and facts['start_at']<reservation['reserved_to']
                    and facts['end_at']>reservation['reserved_from']):
                    problems.append('已分配织轴与其他任务存在真实时窗预占冲突')
                    break
        check = cls._check('beam','织轴需求','hard','bad' if problems else 'ok',
            '执行资源异常' if problems else '、'.join(codes),
            '；'.join(problems) if problems else
            '已有正式执行事实及明确织轴编号分配，沿用原分配；不因新增历史字段缺失重新计算或撤销。',
            with_note=False)
        check.update(demand_status='EXECUTION_FACT', basis_source='EXISTING_EXECUTED_ALLOCATION',
                     allocated_beam_codes=codes, allocated_qty=len(codes),
                     history_recalculated=False, reservations_preserved=True)
        return check

    @classmethod
    async def _check_beam(cls, session: AsyncSession, tenant_id: str, row: dict, task: dict | None, context: dict) -> dict:
        """织轴：工艺参数必须有 beam_id，且当前时窗能按台账口径选出足够根数。"""
        if task is None:
            return cls._check(
                "beam",
                "织轴需求",
                "hard",
                "bad",
                "无织造任务可校验",
                "本方案内没有覆盖该批次的织造任务，无法校验织轴排产参数。",
            )
        executed = await cls._executed_beam_check(session, tenant_id, task, context)
        if executed is not None:
            return executed
        param = row.get("param") or {}
        # beam_id/beam_code 是首选织轴，不是唯一候选。指定织轴缺失、已占用或
        # 不在台账时，继续由 _choose_resources 从 public.xinlan_beam 选择其他
        # 当前可用织轴；只有候选池不足时才在下面返回硬阻断。
        # 同品种指产品分类；无匹配历史时由统一计算服务执行台账均值兼容，不能默认一根。
        from app.plugin.module_xinlan.schedule.service import ScheduleService

        product_category = str(param.get("product_category") or "").strip()
        demand = await ScheduleService._beam_demand_from_history(
            session,
            tenant_id,
            param.get("beam_type"),
            param.get("preferred_beam_specification"),
            Decimal(str(row.get("quantity") or 0)),
            product_category=product_category,
            yarn_spec=param.get("warp_specification"),
        )
        demand_qty = cls._num(demand.get("qty"))
        if demand.get("status") != "OK" or demand_qty is None or demand_qty <= 0 or demand_qty != demand_qty.to_integral_value():
            check = cls._check(
                "beam", "织轴需求", "hard", "bad", "缺少有效织轴需求历史",
                "有效匹配历史及可用台账均值依据不足，或需求无效，无法计算织轴根数；"
                "请补充可追溯的历史数据或有效台账长度，不得按默认一根放行。",
                with_note=False,
            )
            check["demand_status"] = demand.get("status")
            return check
        beam_need = int(demand_qty)
        demand_desc = (
            f"按{demand.get('basis_level') or '同产品分类同原纱逐批均值'}需要 {beam_need} 根（本次 {cls._fmt(row.get('quantity'))} 米 ÷ "
            f"单轴米数 {demand['meters_per_beam']} 米）"
        )
        if demand.get('compatibility_fallback'):
            demand_desc += '；'+demand['warning']
        # 本任务已持有的织轴（确认排产写下 HELD 预占的那些）必须算进可用量：它们在台账里
        # 已经是「上织机中/使用中」，不会再出现在空闲候选池里，不认它们会让已确认的方案
        # 反复校验恒报「织轴在当前时窗不足」。只认本任务自己的预占，别的任务的不算。
        owned_codes = cls._own_held_codes(context, task, "BEAM")
        # A HELD reservation does not override another batch's physical occupation.
        owned_rows = {b['beam_code']: b for b in context['beams']}
        invalid_owned = []
        for code in owned_codes:
            beam = owned_rows.get(code)
            same_batch = bool(beam and beam.get('current_batch_id') and beam.get('current_batch_id') == task.get('batch_id'))
            if not beam or (not same_batch and not beam_available_in_window(
                beam.get('status'), beam.get('expected_off_machine_at'),
                beam_turnover_buffer_minutes(context.get('beam_buffer_hours'), beam.get('turnover_buffer_minutes')),
                task.get('start_at'),
                **{key: beam.get(key) for key in ('actual_off_machine_at','expected_return_at','actual_return_at','cycle_started_at')},
                outsourced=bool(beam.get('occupancy_is_outsourced')),
                current_cycle_id=beam.get('occupancy_cycle_id'), event_cycle_id=beam.get('actual_event_cycle_id'))):
                invalid_owned.append(code)
        if invalid_owned:
            return cls._check('beam', '织轴需求', 'hard', 'bad', '已预占织轴实际释放待核实',
                '织轴 ' + '、'.join(invalid_owned) + ' 仍被占用或释放依据无效；预计了机过期不能视为空轴。请核实执行记录或按解锁审批重新排产。')
        owned_qty = min(beam_need, len(owned_codes))
        need_more = max(0, beam_need - owned_qty)
        # §10.5 放宽后，本任务已持有的轴也可能通过空闲判定，显式占住避免重复选同一根。
        picks = (
            cls._choose_resources(
                context,
                task,
                "BEAM",
                param.get("preferred_beam_code") or param.get("beam_code"),
                need_more,
                reserved_codes=set(owned_codes[:owned_qty]),
                required_beam_type=param.get("beam_type"),
                preferred_specification=param.get("preferred_beam_specification"),
                preferred_beam_type=param.get("preferred_beam_type"),
                preferred_machine_model=param.get("preferred_machine_model"),
            )
            if need_more
            else []
        )
        pick_codes = [code for _, code in picks]
        if len(picks) + owned_qty < beam_need:
            held_codes = sorted(
                {
                    item["resource_code"]
                    for item in context["held_reservations"]
                    if item["resource_type"] == "BEAM"
                    and item["task_id"] != task.get("task_id")
                    and task.get("start_at") is not None
                    and task.get("end_at") is not None
                    and task["start_at"] < item["reserved_to"]
                    and task["end_at"] > item["reserved_from"]
                }
            )
            detail = (
                f"任务 {task['task_no']}（{task.get('start_at')} ~ {task.get('end_at')}）{demand_desc}，"
                "空闲或可在本任务开始前完成周转释放（协议 §10.5 按预计了机时间+周转缓冲判定）"
                "的织轴台账中只找到 "
                f"{len(picks)} 根未被 HELD 预占冲突的编号"
            )
            if context.get("beam_strict_type") and param.get("beam_type"):
                detail += (
                    f"；系统设置已启用「轴型与机型强校验」，本方案只接受轴型 "
                    f"{param.get('beam_type')} 的织轴"
                )
            if pick_codes:
                detail += f"（已选 {'、'.join(pick_codes)}）"
            if owned_codes:
                detail += f"；本任务已持有 {'、'.join(owned_codes)}"
            if held_codes:
                detail += f"；时间窗内被其他任务占用：{'、'.join(held_codes)}"
            detail += "。"
            return cls._check("beam", "织轴需求", "hard", "bad", "织轴在当前时窗不足", detail)
        context["selected"].extend(
            ("BEAM", code, task.get("start_at"), task.get("end_at"))
            for _, code in picks
        )
        codes = owned_codes[:owned_qty] + pick_codes
        preferred_code = param.get("preferred_beam_code") or param.get("beam_code")
        preferred_label = "订单工艺卡" if param.get("tech_card_beam_code") else "排产参数"
        if pick_codes and preferred_code == pick_codes[0]:
            preferred_note = f"（首选{preferred_label}织轴 {preferred_code}）"
        elif pick_codes and preferred_code:
            preferred_note = (
                f"（首选{preferred_label}织轴 {preferred_code} 已被占用或与同方案其他任务重复，"
                "已按 id 升序改选）"
            )
        elif pick_codes:
            preferred_note = "（未登记可用首选织轴，已按当前可用织轴回退）"
        else:
            preferred_note = "（全部由本任务已持有的织轴满足，不再新占空闲轴）"
        owned_note = (
            f"其中本任务已持有 {owned_qty} 根（{'、'.join(owned_codes[:owned_qty])}），"
            if owned_qty
            else ""
        )
        return cls._check(
            "beam",
            "织轴需求",
            "hard",
            "ok",
            "、".join(codes),
            f"任务 {task['task_no']}{demand_desc}，选定织轴 {'、'.join(codes)}"
            f"（{owned_note}新选 id={'、'.join(str(picked_id) for picked_id, _ in picks) or '无'}）"
            f"{preferred_note}；"
            f"首选来源={preferred_label}，织轴记录号 beam_id={param.get('beam_id') or '未配置'}，"
            f"织轴状态为 {param.get('beam_status') or '台账未登记'}，时间窗内无 HELD 预占冲突。",
        )

    @classmethod
    async def _check_reed(cls, session: AsyncSession, row: dict, task: dict | None, context: dict) -> dict:
        """钢筘：按规格总量、在机数量和目标时窗预占数量校验。"""
        if task is None:
            return cls._check(
                "reed",
                "钢筘资源",
                "hard",
                "bad",
                "无织造任务可校验",
                "本方案内没有覆盖该批次的织造任务，无法校验钢筘排产参数。",
            )
        param = row.get("param") or {}
        specification = " ".join(
            (str(param.get("reed_specification") or "")).replace("/", "·").split()
        )
        if not specification:
            return cls._check(
                "reed",
                "钢筘资源",
                "hard",
                "bad",
                "缺少钢筘规格",
                f"任务 {task['task_no']} 对应批次的 ACTIVE 排产参数"
                "（product_id + batch.route_id）没有 reed_specification，无法按规格核算钢筘。",
            )
        normalized = specification.replace(" ", "")
        ledger = [
            item for item in context["combs"]
            if " ".join(str(item.get("specification") or "").replace("/", "·").split()).replace(" ", "")
            == normalized
        ]
        inventory_qty = sum((cls._num(item.get("inventory_qty")) or Decimal("0") for item in ledger), Decimal("0"))
        in_machine_qty = sum((cls._num(item.get("in_machine_qty")) or Decimal("0") for item in ledger), Decimal("0"))
        held_mounted_qty = Decimal("0")
        held_pending_qty = Decimal("0")
        if task.get("start_at") is not None and task.get("end_at") is not None:
            for item in context["held_reservations"]:
                item_spec = " ".join(
                    str(item.get("resource_specification") or item.get("resource_code") or "")
                    .replace("/", "·").split()
                ).replace(" ", "")
                if (
                    item.get("resource_type") == "COMB"
                    and item_spec == normalized
                    and item.get("task_id") != task.get("task_id")
                    and task["start_at"] < item["reserved_to"]
                    and task["end_at"] > item["reserved_from"]
                ):
                    qty = cls._num(item.get("reserved_qty")) or Decimal("1")
                    # 已开工任务的钢筘可能同时出现在台账「在机数量」里，两边取大值防重复扣减；
                    # 未开工的 HELD 只占库存，必须全额再扣一次。
                    if str(item.get("task_status") or "").upper() in cls.EXECUTING_TASK_STATUS:
                        held_mounted_qty += qty
                    else:
                        held_pending_qty += qty
        held_qty = held_mounted_qty + held_pending_qty
        required = cls._num(param.get("required_reed_qty")) or Decimal("1")
        required = max(Decimal("1"), required)
        unavailable_qty = max(in_machine_qty, held_mounted_qty) + held_pending_qty
        available_qty = max(Decimal("0"), inventory_qty - unavailable_qty)
        gap = max(Decimal("0"), required - available_qty)
        if gap > 0:
            return cls._check(
                "reed", "钢筘资源", "hard", "bad", "钢筘规格时窗不足",
                f"任务 {task['task_no']} 规格 {specification}：库存 {cls._fmt(inventory_qty)} 把，"
                f"在机 {cls._fmt(in_machine_qty)} 把，时窗预占 {cls._fmt(held_qty)} 把"
                f"（其中已开工 {cls._fmt(held_mounted_qty)} 把与在机去重），"
                f"可用 {cls._fmt(available_qty)} 把，需求 {cls._fmt(required)} 把，缺口 {cls._fmt(gap)} 把。",
            )
        return cls._check(
            "reed",
            "钢筘资源",
            "hard",
            "ok",
            specification,
            f"任务 {task['task_no']} 规格 {specification}：库存 {cls._fmt(inventory_qty)} 把，"
            f"在机 {cls._fmt(in_machine_qty)} 把，时窗预占 {cls._fmt(held_qty)} 把"
            f"（其中已开工 {cls._fmt(held_mounted_qty)} 把与在机去重），"
            f"可用 {cls._fmt(available_qty)} 把，需求 {cls._fmt(required)} 把，满足规格级时窗约束。",
        )

    # ------------------------------------------------------------------
    # 检查 7：经纬纱库存
    # ------------------------------------------------------------------
    @classmethod
    async def _check_material_weave(cls, row: dict, task: dict | None) -> dict:
        """经纬纱物料必须挂接，且各自在库存台账里有合格在库量（照抄锁定校验）。"""
        if task is None:
            return cls._check(
                "material_weave",
                "经纬纱库存",
                "hard",
                "bad",
                "无织造任务可校验",
                "本方案内没有覆盖该批次的织造任务，无法校验经纬纱物料与库存。",
            )
        from app.plugin.module_xinlan.schedule.yarn_contract import assess_yarn_supply
        verdict = assess_yarn_supply(row.get("weave_yarns") or [])
        return cls._check("material_weave", "经纬纱库存", verdict["level"], verdict["state"],
                          verdict["status"], verdict["detail"])

    # ------------------------------------------------------------------
    # 检查 9：交期基础（soft，绝不阻断）
    # ------------------------------------------------------------------
    @classmethod
    async def _check_machine_window(
        cls,
        session: AsyncSession,
        tenant_id: str,
        plan_id: int,
        batch_relations: list[dict],
        context: dict,
    ) -> dict:
        """设备时间窗冲突与停机日历——等价于 confirm_plan 的 _has_resource_conflict。

        这里**直接复用** ScheduleService._has_resource_conflict，而不是把同一套
        重叠判定再写一遍：重写会引入第三个真值，正是本模块要消灭的问题。
        四份输入（同设备任务窗、HELD 预占、停机日历、机台编号）按方案一次性
        加载并缓存在 context 里，避免按批次重复查询。
        """
        # 惰性导入：schedule 与本模块互相引用，模块级导入会成环。
        from app.plugin.module_xinlan.schedule.service import ScheduleService

        cache = context.setdefault("_machine_window_cache", {})
        if not cache.get("loaded"):
            task_rows = (
                await session.execute(
                    text(
                        """
                        SELECT id, machine_id, start_at, end_at
                        FROM public.xinlan_schedule_task
                        WHERE tenant_id = :tenant_id AND plan_id = :plan_id
                          AND status NOT IN ('CANCELLED', 'CANCELED')
                        """
                    ),
                    {"tenant_id": tenant_id, "plan_id": plan_id},
                )
            ).mappings().all()
            # 任务时窗在日历上按班次分段，跨停产日/周末时中间没有生产片段。
            # 冲突判定必须按片段比对：用整段 [start_at, end_at] 会把“跨过 10/15
            # 停产日”的织造长任务判成与停机日历重叠（正式排产假阻断）。
            # confirm_plan 就是按 _calendar_segments 校验的，两处不变量必须一致。
            task_ids = [int(r["id"]) for r in task_rows]
            segments_by_task: dict[int, list[tuple]] = {}
            if task_ids:
                segment_rows = (
                    await session.execute(
                        text(
                            """
                            SELECT task_id, start_at, end_at
                            FROM public.xinlan_schedule_task_segment
                            WHERE tenant_id = :tenant_id
                              AND task_id = ANY(:task_ids)
                            ORDER BY task_id, start_at
                            """
                        ),
                        {"tenant_id": tenant_id, "task_ids": task_ids},
                    )
                ).mappings().all()
                for row in segment_rows:
                    segments_by_task.setdefault(int(row["task_id"]), []).append(
                        (row["start_at"], row["end_at"])
                    )
            cache["tasks"] = [
                SimpleNamespace(
                    id=int(r["id"]),
                    machine_id=r["machine_id"],
                    start_at=r["start_at"],
                    end_at=r["end_at"],
                    # 没有片段（旧数据或未展开）时回退整段，保持旧口径。
                    _calendar_segments=segments_by_task.get(int(r["id"])) or None,
                )
                for r in task_rows
            ]
            cache["segments"] = segments_by_task
            reservation_rows = (
                await session.execute(
                    text(
                        """
                        SELECT task_id, resource_code, reserved_from, reserved_to
                        FROM public.xinlan_resource_reservation
                        WHERE tenant_id = :tenant_id AND status = 'HELD'
                        """
                    ),
                    {"tenant_id": tenant_id},
                )
            ).mappings().all()
            cache["reservations"] = [
                SimpleNamespace(
                    task_id=r["task_id"],
                    resource_code=r["resource_code"],
                    reserved_from=r["reserved_from"],
                    reserved_to=r["reserved_to"],
                )
                for r in reservation_rows
            ]
            calendar_rows = (
                await session.execute(
                    text(
                        """
                        SELECT resource_code, start_at, end_at
                        FROM public.xinlan_resource_calendar
                        WHERE tenant_id = :tenant_id
                          AND COALESCE(status, 'ACTIVE') NOT IN ('CANCELLED', 'CANCELED')
                          AND UPPER(COALESCE(calendar_type, '')) IN ('MAINTENANCE', 'STOP', 'HOLIDAY')
                        """
                    ),
                    {"tenant_id": tenant_id},
                )
            ).mappings().all()
            cache["calendars"] = [
                SimpleNamespace(
                    resource_code=r["resource_code"],
                    start_at=r["start_at"],
                    end_at=r["end_at"],
                )
                for r in calendar_rows
            ]
            machine_rows = (
                await session.execute(
                    text(
                        """
                        SELECT id, machine_code
                        FROM public.xinlan_machine
                        WHERE tenant_id = :tenant_id
                        """
                    ),
                    {"tenant_id": tenant_id},
                )
            ).mappings().all()
            cache["machines"] = {
                int(r["id"]): SimpleNamespace(id=int(r["id"]), machine_code=r["machine_code"])
                for r in machine_rows
            }
            cache["loaded"] = True

        conflicts: list[str] = []
        checked = 0
        for task in batch_relations:
            machine_id = task.get("machine_id")
            start_at = task.get("start_at")
            end_at = task.get("end_at")
            task_id = task.get("task_id")
            if machine_id is None or start_at is None or end_at is None or task_id is None:
                continue
            machine = cache["machines"].get(int(machine_id))
            if machine is None:
                continue
            checked += 1
            # 当前任务同样按生产片段逐段比对：整段 [start_at, end_at] 跨过停产日
            # 时必然与停机日历重叠，只有片段级判定才与 confirm_plan 同口径。
            task_segments = cache["segments"].get(int(task_id)) or [(start_at, end_at)]
            if any(
                ScheduleService._has_resource_conflict(
                    machine,
                    segment_start,
                    segment_end,
                    cache["tasks"],
                    cache["reservations"],
                    cache["calendars"],
                    exclude_task_id=int(task_id),
                )
                for segment_start, segment_end in task_segments
            ):
                label = task.get("task_no") or task_id
                conflicts.append(f"{label}（{machine.machine_code}）")

        if conflicts:
            return cls._check(
                "machine_window",
                "设备时窗",
                "hard",
                "bad",
                "设备时间窗冲突或停机",
                f"以下任务的时间窗与同设备其它任务、已占用资源或停机日历重叠：{'、'.join(conflicts)}。",
            )
        return cls._check(
            "machine_window",
            "设备时窗",
            "hard",
            "ok",
            "无时窗冲突",
            f"本批次 {checked} 个任务的时间窗与同设备任务、已占用资源及停机日历均不重叠。",
        )

    @classmethod
    async def _check_due(cls, session: AsyncSession, tenant_id: str, row: dict) -> dict:
        """Only a fully formal chain has a definitive delivery verdict.

        A CONFIRMED plan may still contain PLANNED/unlocked trial chains.
        Shared tasks are found via allocations, not only their primary batch.
        """
        facts = (
            await session.execute(
                text(
                    """
                    SELECT MAX(st.end_at) AS latest_end_at,
                           count(*) AS task_count,
                           bool_and(
                             sp.status = 'CONFIRMED' AND
                             ((st.status = 'SCHEDULED' AND st.lock_state = 'LOCKED')
                              OR st.status IN ('RUNNING', 'IN_PROGRESS', 'STARTED', 'COMPLETED', 'DONE'))
                             AND st.start_at IS NOT NULL AND st.end_at > st.start_at
                           ) AS fully_formal
                    FROM public.xinlan_schedule_task st
                    JOIN public.xinlan_schedule_plan sp
                      ON sp.tenant_id = st.tenant_id AND sp.id = st.plan_id
                    WHERE st.tenant_id = :tenant_id
                      AND st.plan_id = :plan_id
                      AND (EXISTS (
                          SELECT 1 FROM public.xinlan_schedule_task_batch tb
                          WHERE tb.tenant_id=st.tenant_id AND tb.task_id=st.id AND tb.batch_id=:batch_id
                      ) OR (st.batch_id=:batch_id AND NOT EXISTS (
                          SELECT 1 FROM public.xinlan_schedule_task_batch tb WHERE tb.task_id=st.id
                      )))
                      AND COALESCE(st.status, '') NOT IN ('CANCELLED', 'CANCELED', '已取消', 'REPLACED', 'SUPERSEDED')
                    """
                ),
                {"tenant_id": tenant_id, "plan_id": row["plan_id"], "batch_id": row["batch_id"]},
            )
        ).mappings().one()

        if not facts['task_count'] or not facts['fully_formal']:
            check = cls._check(
                'due', '交期基础', 'soft', 'ok', '交期可行性待正式排产校验',
                '该链路尚未形成完整正式排产任务，交期可行性待正式排产校验。',
                with_note=False,
            )
            check.update(evaluation_stage='pending_formal_validation', pending_formal_validation=True)
            return check
        latest = facts['latest_end_at']

        def formal_check(*args, **kwargs):
            check = cls._check(*args, **kwargs)
            check.update(evaluation_stage='formal', pending_formal_validation=False)
            return check

        promised_date = row.get("promised_date")
        if latest is None:
            return formal_check(
                "due",
                "交期基础",
                "soft",
                "warn",
                "无方案任务时窗",
                "该批次在本方案内没有非取消任务，无法核算最晚完工时间。",
                with_note=False,
            )
        if promised_date is None:
            return formal_check(
                "due",
                "交期基础",
                "soft",
                "warn",
                "订单无承诺交期",
                f"批次最晚完工 {latest:%Y-%m-%d %H:%M}，但销售订单未登记 promised_date，无法比对交期。",
                with_note=False,
            )

        # PostgreSQL/session timezone must not change the customer's due date.
        if latest.tzinfo is not None:
            latest = latest.astimezone(ZoneInfo('Asia/Shanghai'))
        from ..schedule.backward import due_end
        deadline = due_end(row.get('promised_at') or promised_date).astimezone(ZoneInfo('Asia/Shanghai'))
        overdue_seconds = (latest - deadline).total_seconds()
        overdue_days = math.ceil(max(0, overdue_seconds) / 86400)
        buffer_days = math.floor(max(0, -overdue_seconds) / 86400)
        if overdue_seconds > 0:
            return formal_check(
                "due",
                "交期基础",
                "soft",
                "warn",
                f"超期 {overdue_days} 天",
                f"本方案最晚完工 {latest:%Y-%m-%d %H:%M} 晚于订单 {row.get('sales_order_no') or ''} "
                f"交期截止 {deadline:%Y-%m-%d %H:%M}（北京时间），超期 {overdue_days} 天（warn 级，绝不阻断）。",
                with_note=False,
            )
        return formal_check(
            "due",
            "交期基础",
            "soft",
            "ok",
            f"交期 {promised_date:%Y-%m-%d} 内",
            f"本方案最晚完工 {latest:%Y-%m-%d %H:%M}，不晚于交期截止 {deadline:%Y-%m-%d %H:%M}（北京时间）；"
            f"缓冲 {buffer_days} 天，满足交期基础要求。",
            with_note=False,
        )

    # ------------------------------------------------------------------
    # 批次 / 任务上下文
    # ------------------------------------------------------------------
    @staticmethod
    async def _load_batches(session: AsyncSession, tenant_id: str, plan_id: int) -> list[dict]:
        """读取本方案覆盖的生产批次及其订单、产品信息。"""
        rows = (
            await session.execute(
                text(
                    """
                    SELECT pb.id AS batch_id, pb.batch_no, pb.quantity, pb.route_id,
                           pb.status AS batch_status,
                           po.id AS production_order_id,
                           po.production_order_no,
                           sol.product_id, sol.color_code,
                           p.product_name, p.specification,
                           so.sales_order_no, so.promised_date, so.promised_at,
                           route.route_code, route.route_version, route.status AS route_status
                    FROM public.xinlan_production_batch pb
                    JOIN public.xinlan_production_order po
                      ON po.tenant_id = pb.tenant_id AND po.id = pb.production_order_id
                    LEFT JOIN public.xinlan_sales_order_line sol
                      ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
                    LEFT JOIN public.xinlan_product p
                      ON p.tenant_id = sol.tenant_id AND p.id = sol.product_id
                    LEFT JOIN public.xinlan_sales_order so
                      ON so.tenant_id = sol.tenant_id AND so.id = sol.sales_order_id
                    LEFT JOIN public.xinlan_process_route route
                      ON route.tenant_id = pb.tenant_id AND route.id = pb.route_id
                    WHERE pb.tenant_id = :tenant_id
                      AND pb.id IN (
                          SELECT st.batch_id
                          FROM public.xinlan_schedule_task st
                          WHERE st.tenant_id = :tenant_id
                            AND st.plan_id = :plan_id
                            AND st.batch_id IS NOT NULL
                          UNION
                          SELECT tb.batch_id
                          FROM public.xinlan_schedule_task st
                          JOIN public.xinlan_schedule_task_batch tb
                            ON tb.tenant_id = st.tenant_id AND tb.task_id = st.id
                          WHERE st.tenant_id = :tenant_id
                            AND st.plan_id = :plan_id
                            AND tb.batch_id IS NOT NULL
                      )
                      AND COALESCE(pb.status, '') NOT IN ('CANCELLED', 'CANCELED', '已取消')
                    ORDER BY pb.id
                    """
                ),
                {"tenant_id": tenant_id, "plan_id": plan_id},
            )
        ).mappings().all()
        batches: list[dict] = []
        for item in rows:
            record = dict(item)
            record["plan_id"] = plan_id
            record["quantity"] = ReadinessService._fnum(item["quantity"])
            batches.append(record)
        return batches

    @staticmethod
    async def _load_task_relations(session: AsyncSession, tenant_id: str, plan_id: int) -> dict[int, list[dict]]:
        """建立 批次 → 非取消任务 的关系，含合缸共享染色任务的映射。"""
        rows = (
            await session.execute(
                text(
                    """
                    WITH plan_task AS (
                        SELECT DISTINCT st.id AS task_id, st.task_no, st.batch_id, st.machine_id,
                               st.start_at, st.end_at, st.status, st.lock_state, st.plan_id,
                               po.id AS process_operation_id, po.route_id AS task_route_id,
                               po.operation_id,
                               o.operation_code,
                               po.resource_type AS operation_resource_type,
                               o.operation_name,
                               m.machine_code, m.machine_name, m.machine_type, m.machine_model,
                               m.workshop_id AS machine_workshop_id,
                               m.status AS machine_status,
                               line.product_id
                        FROM public.xinlan_schedule_task st
                        LEFT JOIN public.xinlan_process_operation po
                          ON po.tenant_id = st.tenant_id AND po.id = st.process_operation_id
                        LEFT JOIN public.xinlan_operation o
                          ON o.tenant_id = po.tenant_id AND o.id = po.operation_id
                        LEFT JOIN public.xinlan_machine m
                          ON m.tenant_id = st.tenant_id AND m.id = st.machine_id
                        LEFT JOIN public.xinlan_production_batch pb
                          ON pb.tenant_id = st.tenant_id AND pb.id = st.batch_id
                        LEFT JOIN public.xinlan_production_order pord
                          ON pord.tenant_id = pb.tenant_id AND pord.id = pb.production_order_id
                        LEFT JOIN public.xinlan_sales_order_line line
                          ON line.tenant_id = pord.tenant_id AND line.id = pord.sales_order_line_id
                        WHERE st.tenant_id = :tenant_id
                          AND st.plan_id = :plan_id
                          AND COALESCE(st.status, '') NOT IN ('CANCELLED', 'CANCELED', '已取消')
                    ),
                    batch_serve AS (
                        -- xinlan_schedule_task_batch 是任务服务批次的权威映射，
                        -- 合缸共享染色任务在这里会出现多行；没有该表的任务退化为自身 batch_id
                        SELECT pt.task_id,
                               CASE WHEN COUNT(DISTINCT tb.batch_id) > 0
                                    THEN ARRAY_AGG(DISTINCT tb.batch_id)
                                    ELSE ARRAY[pt.batch_id] END AS batch_id_list
                        FROM plan_task pt
                        LEFT JOIN public.xinlan_schedule_task_batch tb
                          ON tb.tenant_id = :tenant_id AND tb.task_id = pt.task_id
                        GROUP BY pt.task_id, pt.batch_id
                    ),
                    relation AS (
                        SELECT pt.*, pt.batch_id AS relation_batch_id, false AS shared
                        FROM plan_task pt
                        WHERE pt.batch_id IS NOT NULL
                        UNION
                        SELECT pt.*, tb.batch_id AS relation_batch_id, true AS shared
                        FROM plan_task pt
                        JOIN public.xinlan_schedule_task_batch tb
                          ON tb.tenant_id = :tenant_id AND tb.task_id = pt.task_id
                        WHERE tb.batch_id IS NOT NULL
                          AND (pt.batch_id IS NULL OR pt.batch_id <> tb.batch_id)
                    )
                    SELECT relation.*, batch_serve.batch_id_list
                    FROM relation
                    JOIN batch_serve ON batch_serve.task_id = relation.task_id
                    ORDER BY relation_batch_id, start_at, task_id
                    """
                ),
                {"tenant_id": tenant_id, "plan_id": plan_id},
            )
        ).mappings().all()

        relations: dict[int, list[dict]] = {}
        seen: set[tuple[int, int]] = set()
        for item in rows:
            record = dict(item)
            identity = (int(record["relation_batch_id"]), int(record["task_id"]))
            if identity in seen:
                continue
            seen.add(identity)
            batch_id_list = [int(value) for value in (record.pop("batch_id_list", None) or []) if value is not None]
            record["serves_batch_ids"] = sorted(batch_id_list)
            record["serves_batch_count"] = len(batch_id_list)
            # 历史迁移数据中 operation_name 可能为空，或 process_operation
            # 的关联路线已被清洗；任务仍可由工序编码、资源类型和设备大类
            # 判定。只依赖 operation_name 会把真实任务归为 other，导致每个
            # 批次都显示“缺少染色/织造任务”。
            operation_text = " ".join(
                str(record.get(field) or "")
                for field in (
                    "operation_name",
                    "operation_code",
                    "operation_resource_type",
                    "machine_code",
                    "machine_type",
                    "machine_name",
                )
            ).upper()
            if "染" in operation_text or any(marker in operation_text for marker in ("DYE", "DYEING")):
                record["kind"] = "dye"
            elif "织" in operation_text or any(marker in operation_text for marker in ("WEAV", "LOOM")):
                record["kind"] = "weave"
            else:
                record["kind"] = "other"
            record["is_weaving_machine"] = ReadinessService._is_weaving_machine(record)
            record["is_dyeing_machine"] = ReadinessService._is_dyeing_machine(record)
            relations.setdefault(int(record["relation_batch_id"]), []).append(record)
        return relations

    # ------------------------------------------------------------------
    # 对外入口
    # ------------------------------------------------------------------
    @classmethod
    async def _live_weave_calendar_hint(cls, session: AsyncSession, tenant_id: str) -> tuple:
        """织造机台的当前日历覆盖：设备级（排产引擎实际读取的）与车间级（界面维护的）。

        排产引擎只读设备级 WORK/ACTIVE 行（schedule/service.py 的 _calendar_coverage），
        车间级行必须经「同步到排产引擎」展开成设备级行才生效。
        """
        machine_end = (
            await session.execute(
                text(
                    """
                    SELECT max(rc.end_at)
                    FROM public.xinlan_resource_calendar rc
                    JOIN public.xinlan_machine m
                      ON m.machine_code = rc.resource_code AND m.tenant_id = rc.tenant_id
                    WHERE rc.tenant_id = :tenant_id
                      AND rc.resource_type = 'MACHINE'
                      AND upper(rc.calendar_type) = 'WORK'
                      AND upper(coalesce(rc.status, 'ACTIVE')) = 'ACTIVE'
                      AND m.machine_type = 'WEAVING'
                    """
                ),
                {"tenant_id": tenant_id},
            )
        ).scalar()
        workshop_end = (
            await session.execute(
                text(
                    """
                    SELECT max(rc.end_at)
                    FROM public.xinlan_resource_calendar rc
                    JOIN public.xinlan_workshop w
                      ON (w.workshop_code = rc.resource_code OR w.workshop_name = rc.resource_code)
                     AND w.tenant_id = rc.tenant_id
                    JOIN public.xinlan_machine m
                      ON m.workshop_id = w.id AND m.tenant_id = w.tenant_id
                    WHERE rc.tenant_id = :tenant_id
                      AND rc.resource_type = 'WORKSHOP'
                      AND upper(rc.calendar_type) = 'WORK'
                      AND upper(coalesce(rc.status, 'ACTIVE')) = 'ACTIVE'
                      AND m.machine_type = 'WEAVING'
                    """
                ),
                {"tenant_id": tenant_id},
            )
        ).scalar()
        return machine_end, workshop_end

    @classmethod
    async def plan_readiness(cls, session: AsyncSession, tenant_id: str, plan_id: int) -> dict:
        """对指定排产方案下的每个生产批次给出就绪性判定。

        判定完全基于数据库当前数据，与调用时机、前端状态无关，
        同一个 plan 反复查询返回完全一致的结果。
        """
        plan = (
            await session.execute(
                text(
                    """
                    SELECT id, plan_no, plan_name, status, source_type, summary
                    FROM public.xinlan_schedule_plan
                    WHERE tenant_id = :tenant_id AND id = :plan_id
                    LIMIT 1
                    """
                ),
                {"tenant_id": tenant_id, "plan_id": plan_id},
            )
        ).mappings().first()

        plan_summary = (plan or {}).get("summary") or {}
        batches = await cls._load_batches(session, tenant_id, plan_id)
        relations = await cls._load_task_relations(session, tenant_id, plan_id)
        param_map = await cls._load_param_map(session, tenant_id, [int(row["batch_id"]) for row in batches])
        context = await cls._load_resource_context(session, tenant_id)
        quantity_issues = await validate_plan_quantities(session, tenant_id, plan_id)
        # 产品-工序资源映射（confirm_plan 的 _machine_matches_operation 依赖）
        mapping_pairs = [
            (int(task["product_id"]), int(task["operation_id"]))
            for tasks in relations.values()
            for task in tasks
            if task.get("product_id") is not None and task.get("operation_id") is not None
        ]
        mapping_map = await cls._load_operation_mappings(session, tenant_id, mapping_pairs)
        dye_task_ids = [
            int(task["task_id"])
            for tasks in relations.values()
            for task in tasks
            if task.get("kind") in {"dye", "weave"} and task.get("task_id") is not None
        ]
        dye_resources_by_task, dye_resource_errors = await cls._dye_resources_batch(
            session,
            tenant_id,
            dye_task_ids,
        )

        chains: list[dict] = []
        calendar_hint: tuple | None = None
        for row in batches:
            row["param"] = param_map.get(int(row["batch_id"]), {})
            batch_relations = relations.get(int(row["batch_id"]), [])
            if calendar_hint is None and not any(
                item["kind"] == "weave" for item in batch_relations
            ):
                calendar_hint = await cls._live_weave_calendar_hint(session, tenant_id)
            weave_task = next((item for item in batch_relations if item["kind"] == "weave"), None)
            if weave_task is not None and not weave_task["is_weaving_machine"]:
                # 织造任务没有落在织造类设备上时，织造专有资源（织轴/钢筘/经纬纱）
                # 与后端 _task_support_resources 的 gate 一致：不进入校验分支。
                weave_task = None
            formal_route_id = cls._formal_route_id(plan, batch_relations)
            if formal_route_id is not None:
                row["formal_route_id"] = formal_route_id
            if weave_task is not None:
                resource = dye_resources_by_task.get(int(weave_task["task_id"]))
                row["weave_yarns"] = resource.get("yarns", []) if resource else []
            # 编号级占用从该批次染色开始持续到织造结束，与正式确认同一窗口。
            beam_task = dict(weave_task) if weave_task is not None else None
            if beam_task is not None:
                dye_starts = [item["start_at"] for item in batch_relations
                              if item.get("kind") == "dye" and item.get("start_at") is not None]
                if dye_starts:
                    beam_task["start_at"] = min(dye_starts + (
                        [beam_task["start_at"]] if beam_task.get("start_at") is not None else []))
            checks = [
                await cls._check_tech(session, tenant_id, row),
                cls._check_task(row, batch_relations, plan_summary, calendar_hint),
                await cls._check_yarn(
                    session,
                    tenant_id,
                    row,
                    batch_relations,
                    dye_resources_by_task,
                    dye_resource_errors,
                ),
                await cls._check_machine(session, tenant_id, "dye", batch_relations, mapping_map),
                await cls._check_beam(session, tenant_id, row, beam_task, context),
                await cls._check_reed(session, row, weave_task, context),
                await cls._check_material_weave(row, weave_task),
                await cls._check_machine(session, tenant_id, "weave", batch_relations, mapping_map),
                await cls._check_machine_window(
                    session, tenant_id, int(plan_id), batch_relations, context
                ),
                await cls._check_due(session, tenant_id, row),
            ]
            batch_quantity_issues = [i for i in quantity_issues if i.get('batch_id') in (None, int(row['batch_id']))]
            quantity_check = cls._check(
                'quantity', '工序数量守恒', 'hard', 'bad' if batch_quantity_issues else 'ok',
                '工序数量不守恒' if batch_quantity_issues else '各必要工序数量守恒',
                '；'.join(i['detail'] for i in batch_quantity_issues) if batch_quantity_issues
                else '各必要排程工序按本批次分摊加工量分别等于批次数量。',
                with_note=False,
            )
            quantity_check['issues'] = batch_quantity_issues
            checks.append(quantity_check)
            # 任务链缺失时，织轴/钢筘/经纬纱/织造资源只是“无织造任务可校验”，
            # 不是独立的硬阻断。把这类下游检查标成 cascade，只让任务完整性作为
            # 首要阻断进入 blocked_by；否则界面会一次列出 5 条同源问题，看不出根因。
            missing_dye = not any(item["kind"] == "dye" for item in batch_relations)
            missing_weave = not any(item["kind"] == "weave" for item in batch_relations)
            if any(item["key"] == "task" and item["state"] == "bad" for item in checks):
                cascade_keys: set[str] = set()
                if missing_dye:
                    cascade_keys.update({"yarn", "dye_machine"})
                if missing_weave:
                    cascade_keys.update({"beam", "reed", "material_weave", "weave_machine"})
                for item in checks:
                    if item["key"] in cascade_keys and item["state"] == "bad":
                        item["cascade"] = True
            blocked_by = [
                item["key"]
                for item in checks
                if item["level"] == "hard" and item["state"] == "bad" and not item.get("cascade")
            ]
            chains.append(
                {
                    "plan_id": int(plan_id),
                    "plan_status": plan["status"] if plan else None,
                    "production_order_no": row.get("production_order_no"),
                    "batch_id": int(row["batch_id"]),
                    "batch_no": row.get("batch_no"),
                    "quantity": row.get("quantity"),
                    "ready": not blocked_by,
                    "blocked_by": blocked_by,
                    "checks": checks,
                    "formally_scheduled": formal_route_id is not None and not missing_dye and not missing_weave,
                    "yarn_task_id": next((int(t["task_id"]) for t in batch_relations
                                          if t.get("kind") == "dye"),
                                         int(weave_task["task_id"]) if weave_task else None),
                    "yarns": (next((dye_resources_by_task.get(int(t["task_id"]), {}).get("yarns", [])
                                    for t in batch_relations if t.get("kind") == "dye"), [])
                              or row.get("weave_yarns", [])),
                }
            )

        return {
            "plan_id": int(plan_id),
            "plan_no": plan["plan_no"] if plan else None,
            "plan_status": plan["status"] if plan else None,
            "chain_count": len(chains),
            "ready_count": sum(1 for chain in chains if chain["ready"]),
            "blocked_count": sum(1 for chain in chains if not chain["ready"]),
            "chains": chains,
        }

    @classmethod
    def blocked_check_names(cls, chain: dict) -> str:
        """把 blocked_by 的英文检查项翻译成人能读的中文名。

        名称只取检查自带的 label（`_check` 是唯一来源），不再另建一份 key→中文映射，
        否则同一件事又会出现两套真值。
        """
        blocked = set(chain.get("blocked_by") or [])
        names = [
            str(item.get("label") or item.get("key") or "")
            for item in chain.get("checks") or []
            if item.get("key") in blocked
        ]
        return "、".join(name for name in names if name) or "、".join(sorted(blocked)) or "未知检查项"

    @classmethod
    def blocked_check_details(cls, chain: dict) -> str:
        """被阻断检查项的判定依据原文，用于把「为什么没过」直接带回前端。

        只报检查项名称时，界面无法区分「无织造任务」「缺排产参数」「时窗内数量不足」
        三种完全不同的修法，只能另开面板重查。多条详情用「；」相连（前端按它逐条拆行），
        所以单条详情内部的分号先换成逗号，否则一条判断会被劈成两条。
        """
        blocked = set(chain.get("blocked_by") or [])
        details = [
            str(item.get("detail") or "").strip().replace(STANDARD_NOTE, "").replace("；", "，")
            for item in chain.get("checks") or []
            if item.get("key") in blocked and item.get("detail")
        ]
        return "；".join(details)


__all__ = ["ReadinessService"]
