import asyncio
import hashlib
import json
import re
from datetime import date, datetime, time, timedelta, timezone
from math import ceil

from sqlalchemy import and_, delete, func, insert, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.tenant.model import TenantModel
from app.core.exceptions import CustomException
from app.plugin.module_xinlan.equipment.model import (
    MachineModel,
    ResourceCalendarModel,
    ShiftTemplateModel,
    WorkshopModel,
)
from app.utils.system_param_util import get_json_param

from .model import BeamModel, CombModel
from .schema import (
    BeamCreate,
    BeamUpdate,
    CalendarCreate,
    CalendarDefinitionSave,
    CalendarQuery,
    CalendarUpdate,
    CombCreate,
    CombUpdate,
    ResourceQuery,
    ShiftTemplateCreate,
    ShiftTemplateUpdate,
)

# 钢筘规格的三段式口径是「幅宽(米) · 筘号# · 穿入数」。
# 台账（xinlan_comb）只有筘号和幅宽，穿入数是订单属性（xinlan_original_order.ends_per_dent），
# 只能按 reed_spec 的前导数字（筘号）回接；同一筘号可能对应多个穿入数，也可能一个订单都没有。
_COMB_NO_DIGITS = re.compile(r"(\d+(?:\.\d+)?)")
_COMB_DENT_SUFFIX = re.compile(r"/\s*(\d+(?:\.\d+)?)")

# 占用计划按业务周（周一 00:00 起）切窗口，用车间日历同一套东八区口径，避免跨零点错一天。
_CN_TZ = timezone(timedelta(hours=8))

SHIFT_TEMPLATE_DYE_WORKSHOPS = (
    ("WS-DY-03", "束染车间"),
    ("WS-DY-01", "片染车间"),
    ("WS-DY-02", "片染二车间"),
    ("WS-DY-04", "浆染车间"),
)
SHIFT_TEMPLATE_SCOPE_LABELS = {
    **dict(SHIFT_TEMPLATE_DYE_WORKSHOPS),
    "WEAVING": "织造车间",
    "ALL": "全部车间",
}

# ?view=slim 只回排产注册表与台账表格消费的列：线上 1.4 万根轴按全量 41 列返回约 17.7MB，
# 而计划排产注册表只用到这些字段；全量视图保持不变，供台账搜索/导出/编辑使用。
BEAM_SLIM_FIELDS = (
    "id",
    "beam_code",
    "beam_type",
    "specification",
    "capacity",
    "capacity_unit",
    "width",
    "workshop_id",
    "workshop_name",
    "location_code",
    "status",
    "is_universal",
    "compatible_machine_types",
    "turnover_buffer_minutes",
    "current_machine_code",
    "current_batch_no",
    "current_order_no",
    "expected_off_machine_at",
    "actual_off_machine_at",
    "actual_return_at",
)


def _comb_no_key(value: object) -> str:
    match = _COMB_NO_DIGITS.match(str(value or "").strip())
    return f"{float(match.group(1)):g}" if match else ""


def _comb_spec_key(value: str | None) -> str:
    return "".join((value or "").replace("/", "·").split())


class ResourceService:
    """资源模块业务层：统一做租户过滤、字段转换和资源预测。"""

    @staticmethod
    async def tenant_name(session: AsyncSession, tenant_id: str) -> str:
        name = await session.scalar(select(TenantModel.name).where(TenantModel.id == int(tenant_id)))
        if not name:
            raise CustomException(msg="当前租户不存在", status_code=400)
        return name

    @staticmethod
    def _shift_template_out(row: ShiftTemplateModel) -> dict:
        return {
            "id": row.id,
            "template_code": row.template_code,
            "template_name": row.template_name,
            "shifts": row.shifts or [],
            "scope_code": row.scope_code,
            "scope_name": SHIFT_TEMPLATE_SCOPE_LABELS.get(row.scope_code, "未配置（旧模板）"),
            "dye_machine_codes": row.dye_machine_codes or [],
            "dye_workshop_codes": row.dye_workshop_codes or [],
            "loom_type_quantities": row.loom_type_quantities or [],
            "active": row.active,
            "created_time": row.created_time,
            "updated_time": row.updated_time,
        }

    @classmethod
    async def shift_templates(cls, session: AsyncSession, tenant_id: str) -> list[dict]:
        rows = (await session.scalars(
            select(ShiftTemplateModel)
            .where(ShiftTemplateModel.tenant_id == tenant_id)
            .order_by(ShiftTemplateModel.template_code, ShiftTemplateModel.id)
        )).all()
        return [cls._shift_template_out(row) for row in rows]

    @classmethod
    async def workshops(cls, session: AsyncSession, tenant_id: str) -> list[dict]:
        """车间下拉的真实来源；machine_count 用于提示该车间日历会展开到几台设备。"""
        rows = (await session.execute(
            select(
                WorkshopModel.id,
                WorkshopModel.workshop_code,
                WorkshopModel.workshop_name,
                func.count(MachineModel.id),
            )
            .outerjoin(
                MachineModel,
                and_(
                    MachineModel.tenant_id == WorkshopModel.tenant_id,
                    MachineModel.workshop_id == WorkshopModel.id,
                ),
            )
            .where(WorkshopModel.tenant_id == tenant_id)
            .group_by(WorkshopModel.id, WorkshopModel.workshop_code, WorkshopModel.workshop_name)
            .order_by(WorkshopModel.id)
        )).all()
        return [
            {
                "id": row[0],
                "workshop_code": row[1],
                "workshop_name": row[2],
                "machine_count": int(row[3] or 0),
            }
            for row in rows
        ]

    @classmethod
    async def shift_template_resource_options(
        cls, session: AsyncSession, tenant_id: str
    ) -> dict:
        workshop_rows = (await session.execute(
            select(
                WorkshopModel.id,
                WorkshopModel.workshop_code,
                WorkshopModel.workshop_name,
            ).where(
                WorkshopModel.tenant_id == tenant_id,
                WorkshopModel.workshop_code.in_([row[0] for row in SHIFT_TEMPLATE_DYE_WORKSHOPS]),
            )
        )).all()
        workshop_by_id = {
            int(row[0]): {"code": row[1], "name": row[2], "dye_lines": []}
            for row in workshop_rows
        }
        machine_rows = (await session.execute(
            select(
                MachineModel.workshop_id,
                MachineModel.machine_code,
                MachineModel.machine_name,
                MachineModel.status,
            ).where(
                MachineModel.tenant_id == tenant_id,
                MachineModel.workshop_id.in_(list(workshop_by_id)),
                MachineModel.machine_type == "DYEING",
                MachineModel.status == "AVAILABLE",
            ).order_by(MachineModel.machine_code)
        )).all() if workshop_by_id else []
        for workshop_id, machine_code, machine_name, status in machine_rows:
            workshop_by_id[int(workshop_id)]["dye_lines"].append({
                "code": machine_code,
                "name": machine_name,
                "status": status,
            })
        by_code = {row["code"]: row for row in workshop_by_id.values()}
        dye_workshops = [
            by_code.get(code, {"code": code, "name": name, "dye_lines": []})
            for code, name in SHIFT_TEMPLATE_DYE_WORKSHOPS
        ]
        loom_rows = (await session.execute(
            select(MachineModel.machine_model, func.count(MachineModel.id))
            .where(
                MachineModel.tenant_id == tenant_id,
                MachineModel.machine_type == "WEAVING",
                MachineModel.status == "AVAILABLE",
                MachineModel.machine_model.is_not(None),
                func.btrim(MachineModel.machine_model) != "",
            )
            .group_by(MachineModel.machine_model)
            .order_by(MachineModel.machine_model)
        )).all()
        return {
            "scope_options": [
                {"code": code, "name": name, "kind": "DYEING"}
                for code, name in SHIFT_TEMPLATE_DYE_WORKSHOPS
            ] + [
                {"code": "WEAVING", "name": "织造车间", "kind": "WEAVING"},
                {"code": "ALL", "name": "全部车间", "kind": "ALL"},
            ],
            "dye_workshops": dye_workshops,
            "loom_types": [
                {"type": row[0], "name": row[0], "available_count": int(row[1] or 0)}
                for row in loom_rows
            ],
        }

    @staticmethod
    def _validate_shift_rows(shifts: list[dict]) -> list[dict]:
        if not shifts:
            raise CustomException(msg="请至少添加一个班次", status_code=400)
        normalized: list[dict] = []
        names: set[str] = set()
        occupied: list[tuple[int, int, str]] = []

        def minutes(value: str) -> int:
            hour, minute = value.split(":", 1)
            return int(hour) * 60 + int(minute)

        for index, item in enumerate(shifts):
            name = str(item.get("name") or "").strip()
            start = str(item.get("start") or "").strip()
            end = str(item.get("end") or "").strip()
            if not name:
                raise CustomException(msg=f"第 {index + 1} 个班次名称不能为空", status_code=400)
            name_key = name.casefold()
            if name_key in names:
                raise CustomException(msg=f"班次名称“{name}”重复", status_code=400)
            names.add(name_key)
            if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", start) or not re.fullmatch(
                r"(?:[01]\d|2[0-3]):[0-5]\d", end
            ):
                raise CustomException(msg=f"班次“{name}”的时间格式无效", status_code=400)
            start_minute, end_minute = minutes(start), minutes(end)
            duration = (end_minute - start_minute) % (24 * 60) or 24 * 60
            break_minutes = int(item.get("breakMinutes") or 0)
            if break_minutes < 0 or break_minutes >= duration:
                raise CustomException(msg=f"班次“{name}”的休息时间无效", status_code=400)
            segments = (
                [(0, 24 * 60)]
                if duration == 24 * 60
                else [(start_minute, end_minute)]
                if start_minute < end_minute
                else [(start_minute, 24 * 60), (0, end_minute)]
            )
            for left, right in segments:
                for existing_left, existing_right, existing_name in occupied:
                    if max(left, existing_left) < min(right, existing_right):
                        raise CustomException(
                            msg=f"班次“{name}”与“{existing_name}”时间重叠", status_code=400
                        )
                occupied.append((left, right, name))
            normalized.append({
                "name": name,
                "start": start,
                "end": end,
                "breakMinutes": break_minutes,
            })
        return normalized

    @classmethod
    async def _validate_shift_template_resources(
        cls, session: AsyncSession, tenant_id: str, values: dict
    ) -> None:
        if "shifts" in values:
            values["shifts"] = cls._validate_shift_rows(values["shifts"] or [])

        scope_code = str(values.get("scope_code") or "").strip()
        if not scope_code:
            # 仅允许升级前旧模板继续存在；新版新增/编辑页面会要求补充适用范围。
            return
        if scope_code not in SHIFT_TEMPLATE_SCOPE_LABELS:
            raise CustomException(msg="班次模板适用范围无效", status_code=400)

        selected_dye_codes = list(dict.fromkeys(
            str(code).strip()
            for code in (values.get("dye_machine_codes") or [])
            if str(code).strip()
        ))
        machine_rows = (await session.execute(
            select(MachineModel.machine_code, WorkshopModel.workshop_code)
            .join(
                WorkshopModel,
                and_(
                    WorkshopModel.tenant_id == MachineModel.tenant_id,
                    WorkshopModel.id == MachineModel.workshop_id,
                ),
            )
            .where(
                MachineModel.tenant_id == tenant_id,
                MachineModel.machine_type == "DYEING",
                MachineModel.status == "AVAILABLE",
                WorkshopModel.workshop_code.in_([row[0] for row in SHIFT_TEMPLATE_DYE_WORKSHOPS]),
            )
        )).all()
        machine_workshops = {str(row[0]): str(row[1]) for row in machine_rows}
        dye_scope_codes = {row[0] for row in SHIFT_TEMPLATE_DYE_WORKSHOPS}

        if scope_code in dye_scope_codes:
            invalid = [
                code for code in selected_dye_codes
                if machine_workshops.get(code) != scope_code
            ]
            if invalid:
                raise CustomException(msg="染色线不存在或不属于所选车间", status_code=400)
            if scope_code != "WS-DY-02" and not selected_dye_codes:
                raise CustomException(msg="请至少选择一条染色线", status_code=400)
            values["loom_type_quantities"] = []
            values["dye_workshop_codes"] = [scope_code]
        elif scope_code == "WEAVING":
            selected_dye_codes = []
            values["dye_workshop_codes"] = []
        else:
            invalid = [code for code in selected_dye_codes if code not in machine_workshops]
            if invalid:
                raise CustomException(msg="染色线不存在或不属于当前租户", status_code=400)
            values["dye_workshop_codes"] = list(dict.fromkeys(
                machine_workshops[code] for code in selected_dye_codes
            ))

        loom_counts = dict((await session.execute(
            select(MachineModel.machine_model, func.count(MachineModel.id))
            .where(
                MachineModel.tenant_id == tenant_id,
                MachineModel.machine_type == "WEAVING",
                MachineModel.status == "AVAILABLE",
                MachineModel.machine_model.is_not(None),
                func.btrim(MachineModel.machine_model) != "",
            )
            .group_by(MachineModel.machine_model)
        )).all())
        normalized_quantities: list[dict] = []
        for item in values.get("loom_type_quantities") or []:
            loom_type = str(item.get("loom_type") or "").strip()
            quantity = int(item.get("quantity") or 0)
            available = int(loom_counts.get(loom_type) or 0)
            if available <= 0:
                raise CustomException(msg=f"织机类型“{loom_type}”不存在或当前不可用", status_code=400)
            if quantity < 1 or quantity > available:
                raise CustomException(
                    msg=f"织机类型“{loom_type}”数量应为 1～{available}", status_code=400
                )
            normalized_quantities.append({"loom_type": loom_type, "quantity": quantity})

        if scope_code in dye_scope_codes:
            normalized_quantities = []
        elif scope_code == "WEAVING" and not normalized_quantities:
            raise CustomException(msg="请至少选择一个织机类型", status_code=400)
        elif scope_code == "ALL" and not selected_dye_codes and not normalized_quantities:
            raise CustomException(msg="请至少选择一项染色线或织机类型", status_code=400)

        values["scope_code"] = scope_code
        values["dye_machine_codes"] = selected_dye_codes
        values["loom_type_quantities"] = normalized_quantities

    @classmethod
    async def save_shift_template(
        cls, session: AsyncSession, tenant_id: str, data: ShiftTemplateCreate | ShiftTemplateUpdate,
        row_id: int | None = None, user_id: int | None = None,
    ) -> dict | None:
        row = None
        if row_id is not None:
            row = await session.scalar(select(ShiftTemplateModel).where(
                ShiftTemplateModel.id == row_id, ShiftTemplateModel.tenant_id == tenant_id,
            ))
            if row is None:
                return None
        values = data.model_dump(exclude_unset=True)
        if row is not None:
            for field in (
                "scope_code", "dye_machine_codes", "dye_workshop_codes",
                "loom_type_quantities", "shifts",
            ):
                if field not in values:
                    values[field] = getattr(row, field) or ([] if field != "scope_code" else None)
        await cls._validate_shift_template_resources(session, tenant_id, values)
        if row is None:
            now = datetime.now(timezone.utc)
            row = ShiftTemplateModel(
                tenant_id=tenant_id,
                tenant_name=await cls.tenant_name(session, tenant_id),
                created_time=now,
                updated_time=now,
                created_id=user_id,
                updated_id=user_id,
                version=1,
                **values,
            )
            session.add(row)
        else:
            for key, value in values.items():
                setattr(row, key, value)
            row.updated_time = datetime.now(timezone.utc)
            row.updated_id = user_id
            row.version = (row.version or 0) + 1
        await session.flush()
        return cls._shift_template_out(row)

    @classmethod
    async def delete_shift_template(cls, session: AsyncSession, tenant_id: str, row_id: int) -> bool:
        row = await session.scalar(select(ShiftTemplateModel).where(
            ShiftTemplateModel.id == row_id, ShiftTemplateModel.tenant_id == tenant_id,
        ))
        if row is None:
            return False
        used = await session.scalar(select(ResourceCalendarModel.id).where(
            ResourceCalendarModel.tenant_id == tenant_id,
            ResourceCalendarModel.shift_template_id == row_id,
        ).limit(1))
        if used is not None:
            raise CustomException(msg="班次模板已被车间日历引用，不能删除，请先更换引用", status_code=409)
        await session.delete(row)
        return True

    @staticmethod
    def _calendar_out(row: ResourceCalendarModel, workshop: WorkshopModel | None = None) -> dict:
        return {
            "id": row.id,
            "resource_type": row.resource_type,
            "resource_code": row.resource_code,
            "calendar_type": row.calendar_type,
            "start_at": row.start_at,
            "end_at": row.end_at,
            "shift_name": row.shift_name,
            "shift_template_id": row.shift_template_id,
            "inherit_parent": row.inherit_parent,
            "reason": row.reason,
            "source_system": row.source_system,
            "source_version": row.source_version,
            "status": row.status,
            "tenant_name": row.tenant_name,
            "workshop_name": workshop.workshop_name if workshop else row.resource_code,
        }

    @classmethod
    async def calendars(cls, session: AsyncSession, tenant_id: str, query: CalendarQuery) -> list[dict]:
        # 日历既可能直接绑定车间，也可能绑定设备；设备日历需要通过设备台账
        # 反查所属车间，否则前端无法把 WEAVE-01 这类设备日历归到对应车间。
        statement = (
            select(ResourceCalendarModel, WorkshopModel)
            .outerjoin(
                MachineModel,
                and_(
                    MachineModel.tenant_id == ResourceCalendarModel.tenant_id,
                    MachineModel.machine_code == ResourceCalendarModel.resource_code,
                ),
            )
            .outerjoin(
                WorkshopModel,
                and_(
                    WorkshopModel.tenant_id == ResourceCalendarModel.tenant_id,
                    or_(
                        WorkshopModel.workshop_code == ResourceCalendarModel.resource_code,
                        WorkshopModel.id == MachineModel.workshop_id,
                    ),
                ),
            )
            .where(ResourceCalendarModel.tenant_id == tenant_id)
        )
        if query.resource_code:
            statement = statement.where(ResourceCalendarModel.resource_code == query.resource_code)
        if query.calendar_type:
            statement = statement.where(ResourceCalendarModel.calendar_type == query.calendar_type)
        if query.start_at:
            statement = statement.where(ResourceCalendarModel.end_at >= query.start_at)
        if query.end_at:
            statement = statement.where(ResourceCalendarModel.start_at <= query.end_at)
        if query.definitions_only:
            # 设备行是车间日历展开出来的派生行（含旧的演示展开行），设置页只列人工维护的定义，
            # 否则同一份班次会以「车间 + 每台设备」重复出现。
            statement = statement.where(
                ResourceCalendarModel.resource_type != "COMB",
                or_(
                    ResourceCalendarModel.source_system.is_(None),
                    ResourceCalendarModel.source_system.notin_(cls.DERIVED_CALENDAR_SOURCES),
                ),
            )
        rows = (await session.execute(statement.order_by(ResourceCalendarModel.start_at))).all()
        return [cls._calendar_out(row, workshop) for row, workshop in rows]

    @classmethod
    async def create_calendar(cls, session: AsyncSession, tenant_id: str, data: CalendarCreate) -> dict:
        now = datetime.now(timezone.utc)
        values = data.model_dump()
        if values["resource_type"] == "WORKSHOP":
            # 前端展示车间名称，数据库保存稳定的车间编码，避免后续查询和排产关联失效。
            workshop = await session.scalar(
                select(WorkshopModel).where(
                    WorkshopModel.tenant_id == tenant_id,
                    or_(
                        WorkshopModel.workshop_code == values["resource_code"],
                        WorkshopModel.workshop_name == values["resource_code"],
                    ),
                )
            )
            if workshop is not None:
                values["resource_code"] = workshop.workshop_code
        # 数据库要求结束时间非空；单点日历没有结束时间时，按开始时间落库。
        values["end_at"] = values["end_at"] or values["start_at"]
        row = ResourceCalendarModel(
            tenant_id=tenant_id,
            tenant_name=await cls.tenant_name(session, tenant_id),
            created_time=now,
            updated_time=now,
            version=1,
            **values,
        )
        session.add(row)
        await session.flush()
        await cls._sync_workshop_fanout(session, tenant_id, row)
        return cls._calendar_out(row)

    # 排产引擎判定设备可用时窗只认「resource_type=MACHINE + resource_code=设备编码」，
    # 车间级工作日历和例外日历都必须展开到车间内每台设备，否则界面配置不会进入排产。
    WORKSHOP_CALENDAR_TYPES = {"WORK", "MAINTENANCE", "STOP", "HOLIDAY"}
    # 设备行只由车间日历展开产生，设置页不把它们当独立日历维护。
    DERIVED_CALENDAR_SOURCES = ("WORKSHOP_FANOUT", "MOCK_CALENDAR_FANOUT")
    CALENDAR_RESOURCE_TYPES = {"FACTORY", "WORKSHOP", "WORK_CENTER", "MACHINE"}
    # 车间日历行按北京时间当天 00:00~23:59:59 落库；这里不用 ZoneInfo，
    # 避免 Windows 运行时缺 tzdata，固定 +08 与现库数据一致。
    CALENDAR_TZ = timezone(timedelta(hours=8))

    @classmethod
    def _calendar_day_start(cls, day: date) -> datetime:
        return datetime(day.year, day.month, day.day, tzinfo=cls.CALENDAR_TZ)

    @classmethod
    def _calendar_day_end(cls, day: date) -> datetime:
        return datetime(day.year, day.month, day.day, 23, 59, 59, tzinfo=cls.CALENDAR_TZ)

    @classmethod
    async def _resolve_calendar_resource(
        cls, session: AsyncSession, tenant_id: str, resource_type: str, resource_code: str
    ) -> tuple[str, str | None, int | None]:
        """把页面填写的资源编码/名称换成库里稳定的编码，并带回展示名称与所属车间。"""

        code = (resource_code or "").strip()
        if not code:
            raise CustomException(msg="请填写资源编码", status_code=400)
        if resource_type == "WORKSHOP":
            workshop = await session.scalar(
                select(WorkshopModel).where(
                    WorkshopModel.tenant_id == tenant_id,
                    or_(WorkshopModel.workshop_code == code, WorkshopModel.workshop_name == code),
                )
            )
            if workshop is None:
                raise CustomException(msg=f"车间 {code} 不存在", status_code=404)
            return workshop.workshop_code, workshop.workshop_name, workshop.id
        if resource_type == "MACHINE":
            machine = await session.scalar(
                select(MachineModel).where(
                    MachineModel.tenant_id == tenant_id, MachineModel.machine_code == code
                )
            )
            if machine is None:
                raise CustomException(msg=f"设备 {code} 不存在", status_code=404)
            return machine.machine_code, machine.machine_name, machine.workshop_id
        return code, None, None

    @classmethod
    async def _workshop_machines(
        cls, session: AsyncSession, tenant_id: str, workshop_id: int
    ) -> list[MachineModel]:
        return list(
            (
                await session.scalars(
                    select(MachineModel)
                    .where(MachineModel.tenant_id == tenant_id, MachineModel.workshop_id == workshop_id)
                    .order_by(MachineModel.id)
                )
            ).all()
        )

    @classmethod
    async def _materialize_machine_calendars(
        cls,
        session: AsyncSession,
        tenant_id: str,
        machine_codes: list[str] | None = None,
        since: datetime | None = None,
    ) -> int:
        """按 设备>车间>工厂 的优先级把日历展开成设备级行，返回新写入的派生行数。

        同一 (设备, 日历类型, 日期) 只保留优先级最高的一条：设备人工行 > 车间行 > 工厂行。
        设备人工行本身不重写，只跳过被它覆盖的派生行；since 为空表示全量重建。
        """

        machine_statement = select(MachineModel).where(MachineModel.tenant_id == tenant_id)
        if machine_codes is not None:
            machine_statement = machine_statement.where(MachineModel.machine_code.in_(machine_codes))
        machines = [
            m
            for m in (await session.scalars(machine_statement.order_by(MachineModel.id))).all()
            if m.machine_code
        ]
        if not machines:
            return 0
        codes = [m.machine_code for m in machines]
        workshop_ids = {m.workshop_id for m in machines if m.workshop_id is not None}
        workshop_code_by_id: dict[int, str] = {}
        if workshop_ids:
            for workshop in (
                await session.scalars(
                    select(WorkshopModel).where(
                        WorkshopModel.tenant_id == tenant_id, WorkshopModel.id.in_(workshop_ids)
                    )
                )
            ).all():
                workshop_code_by_id[workshop.id] = workshop.workshop_code

        stale = [
            ResourceCalendarModel.tenant_id == tenant_id,
            ResourceCalendarModel.resource_type == "MACHINE",
            ResourceCalendarModel.resource_code.in_(codes),
            ResourceCalendarModel.source_system.in_(cls.DERIVED_CALENDAR_SOURCES),
        ]
        if since is not None:
            stale.append(ResourceCalendarModel.start_at >= since)
        await session.execute(delete(ResourceCalendarModel).where(*stale))

        explicit_statement = select(ResourceCalendarModel).where(
            ResourceCalendarModel.tenant_id == tenant_id,
            ResourceCalendarModel.resource_type == "MACHINE",
            ResourceCalendarModel.resource_code.in_(codes),
            or_(
                ResourceCalendarModel.source_system.is_(None),
                ResourceCalendarModel.source_system.notin_(cls.DERIVED_CALENDAR_SOURCES),
            ),
        )
        if since is not None:
            explicit_statement = explicit_statement.where(ResourceCalendarModel.start_at >= since)
        explicit_keys = {
            (row.resource_code, str(row.calendar_type or "").upper(), row.start_at)
            for row in (await session.scalars(explicit_statement)).all()
        }

        workshop_rows: dict[tuple[str, str, datetime], ResourceCalendarModel] = {}
        workshop_codes = set(workshop_code_by_id.values())
        if workshop_codes:
            workshop_statement = select(ResourceCalendarModel).where(
                ResourceCalendarModel.tenant_id == tenant_id,
                ResourceCalendarModel.resource_type == "WORKSHOP",
                ResourceCalendarModel.resource_code.in_(workshop_codes),
                ResourceCalendarModel.calendar_type.in_(cls.WORKSHOP_CALENDAR_TYPES),
            )
            if since is not None:
                workshop_statement = workshop_statement.where(ResourceCalendarModel.start_at >= since)
            for row in (await session.scalars(workshop_statement)).all():
                workshop_rows[(row.resource_code, str(row.calendar_type or "").upper(), row.start_at)] = row

        factory_rows: dict[tuple[str, datetime], ResourceCalendarModel] = {}
        factory_statement = select(ResourceCalendarModel).where(
            ResourceCalendarModel.tenant_id == tenant_id,
            ResourceCalendarModel.resource_type == "FACTORY",
            ResourceCalendarModel.calendar_type.in_(cls.WORKSHOP_CALENDAR_TYPES),
        )
        if since is not None:
            factory_statement = factory_statement.where(ResourceCalendarModel.start_at >= since)
        for row in (await session.scalars(factory_statement)).all():
            factory_rows[(str(row.calendar_type or "").upper(), row.start_at)] = row

        now = datetime.now(timezone.utc)
        payload = []
        for machine in machines:
            workshop_code = workshop_code_by_id.get(machine.workshop_id)
            candidates: dict[tuple[str, datetime], tuple[str, ResourceCalendarModel]] = {}
            if workshop_code:
                for (code, calendar_type, start_at), row in workshop_rows.items():
                    if code == workshop_code:
                        candidates[(calendar_type, start_at)] = ("WS", row)
            for key, row in factory_rows.items():
                candidates.setdefault(key, ("FAC", row))
            for (calendar_type, start_at), (level, row) in candidates.items():
                if (machine.machine_code, calendar_type, start_at) in explicit_keys:
                    continue
                payload.append(
                    {
                        "tenant_id": tenant_id,
                        "tenant_name": row.tenant_name,
                        "resource_type": "MACHINE",
                        "resource_code": machine.machine_code,
                        "calendar_type": row.calendar_type,
                        "start_at": row.start_at,
                        "end_at": row.end_at,
                        "shift_name": row.shift_name,
                        "shift_template_id": row.shift_template_id,
                        "inherit_parent": True,
                        "reason": row.reason,
                        "source_system": "WORKSHOP_FANOUT",
                        "source_version": f"{'WSFAN' if level == 'WS' else 'FACFAN'}:{row.id}",
                        "status": row.status,
                        "created_time": now,
                        "updated_time": now,
                        "version": 1,
                    }
                )
        if payload:
            await session.execute(insert(ResourceCalendarModel), payload)
        return len(payload)

    @classmethod
    async def _resync_resource(
        cls,
        session: AsyncSession,
        tenant_id: str,
        resource_type: str,
        resource_code: str,
        since: datetime | None = None,
    ) -> int:
        """某个资源的日历变更后，按继承优先级重算受影响设备的展开行。"""

        rtype = str(resource_type or "").upper()
        if rtype == "WORKSHOP":
            workshop = await session.scalar(
                select(WorkshopModel).where(
                    WorkshopModel.tenant_id == tenant_id,
                    or_(
                        WorkshopModel.workshop_code == resource_code,
                        WorkshopModel.workshop_name == resource_code,
                    ),
                )
            )
            if workshop is None:
                return 0
            codes = [
                m.machine_code
                for m in await cls._workshop_machines(session, tenant_id, workshop.id)
                if m.machine_code
            ]
            if not codes:
                return 0
            return await cls._materialize_machine_calendars(session, tenant_id, codes, since)
        if rtype == "MACHINE":
            return await cls._materialize_machine_calendars(session, tenant_id, [resource_code], since)
        if rtype == "FACTORY":
            return await cls._materialize_machine_calendars(session, tenant_id, None, since)
        return 0

    @classmethod
    async def save_calendar_definition(
        cls,
        session: AsyncSession,
        tenant_id: str,
        data: CalendarDefinitionSave,
        user_id: int | None = None,
    ) -> dict:
        """按「资源 + 日历类型」整体重写生效日之后的日历行，并重新展开到设备。"""

        resource_type = str(data.resource_type or "WORKSHOP").upper()
        if resource_type not in cls.CALENDAR_RESOURCE_TYPES:
            raise CustomException(msg="日历层级仅支持工厂、车间、工作中心、设备", status_code=400)
        calendar_type = str(data.calendar_type or "WORK").upper()
        code, resource_name, workshop_id = await cls._resolve_calendar_resource(
            session, tenant_id, resource_type, data.resource_code
        )
        weekdays = {int(item) % 7 for item in (data.weekdays or [])}
        if not weekdays:
            raise CustomException(msg="请至少选择一个生产日", status_code=400)
        effective_from = data.effective_from
        effective_to = data.effective_to or (effective_from + timedelta(days=365))
        if effective_to < effective_from:
            raise CustomException(msg="生效截止日期不能早于生效日期", status_code=400)

        shift_name = (data.shift_name or "").strip() or None
        if data.shift_template_id:
            template = await session.scalar(
                select(ShiftTemplateModel).where(
                    ShiftTemplateModel.id == data.shift_template_id,
                    ShiftTemplateModel.tenant_id == tenant_id,
                )
            )
            if template is None:
                raise CustomException(msg="班次模板不存在", status_code=404)
            if not shift_name:
                shift_name = "、".join(
                    f"{item.get('name') or '班次'} {item.get('start') or ''}—{item.get('end') or ''}"
                    for item in (template.shifts or [])
                )
        if calendar_type == "WORK" and data.shift_template_id is None and not shift_name:
            raise CustomException(msg="请选择班次模板", status_code=400)

        boundary = cls._calendar_day_start(effective_from)
        await session.execute(
            delete(ResourceCalendarModel).where(
                ResourceCalendarModel.tenant_id == tenant_id,
                ResourceCalendarModel.resource_type == resource_type,
                ResourceCalendarModel.resource_code == code,
                ResourceCalendarModel.calendar_type == calendar_type,
                ResourceCalendarModel.start_at >= boundary,
            )
        )
        # 设备级日历优先：被覆盖的日期要先清掉车间展开行，否则同一天会出现两套班次。
        derived_codes: list[str] = []
        if resource_type == "MACHINE":
            derived_codes = [code]
        elif resource_type == "WORKSHOP" and workshop_id is not None:
            derived_codes = [
                m.machine_code
                for m in await cls._workshop_machines(session, tenant_id, workshop_id)
                if m.machine_code
            ]
        if derived_codes:
            await session.execute(
                delete(ResourceCalendarModel).where(
                    ResourceCalendarModel.tenant_id == tenant_id,
                    ResourceCalendarModel.resource_type == "MACHINE",
                    ResourceCalendarModel.resource_code.in_(derived_codes),
                    ResourceCalendarModel.source_system.in_(cls.DERIVED_CALENDAR_SOURCES),
                    ResourceCalendarModel.start_at >= boundary,
                )
            )

        now = datetime.now(timezone.utc)
        tenant_label = await cls.tenant_name(session, tenant_id)
        payload = []
        day = effective_from
        while day <= effective_to:
            if (day.isoweekday() % 7) in weekdays:
                payload.append(
                    {
                        "tenant_id": tenant_id,
                        "tenant_name": tenant_label,
                        "resource_type": resource_type,
                        "resource_code": code,
                        "calendar_type": calendar_type,
                        "start_at": cls._calendar_day_start(day),
                        "end_at": cls._calendar_day_end(day),
                        "shift_name": shift_name,
                        "shift_template_id": data.shift_template_id,
                        "inherit_parent": data.inherit_parent,
                        "reason": data.reason,
                        "source_system": "MANUAL",
                        "source_version": "V1",
                        "status": (data.status or "ACTIVE").upper(),
                        "created_time": now,
                        "updated_time": now,
                        "created_id": user_id,
                        "updated_id": user_id,
                        "version": 1,
                    }
                )
            day += timedelta(days=1)
        if payload:
            await session.execute(insert(ResourceCalendarModel), payload)

        machine_rows = await cls._resync_resource(
            session, tenant_id, resource_type, code, boundary
        )
        return {
            "resource_type": resource_type,
            "resource_code": code,
            "resource_name": resource_name,
            "calendar_type": calendar_type,
            "effective_from": effective_from.isoformat(),
            "effective_to": effective_to.isoformat(),
            "weekdays": sorted(weekdays),
            "calendar_days": len(payload),
            "machine_calendar_rows": machine_rows,
        }

    @classmethod
    async def delete_calendar_definition(
        cls,
        session: AsyncSession,
        tenant_id: str,
        resource_type: str,
        resource_code: str,
        calendar_type: str = "WORK",
    ) -> dict:
        resource_type = str(resource_type or "WORKSHOP").upper()
        if resource_type not in cls.CALENDAR_RESOURCE_TYPES:
            raise CustomException(msg="日历层级仅支持工厂、车间、工作中心、设备", status_code=400)
        calendar_type = str(calendar_type or "WORK").upper()
        code, _name, _workshop_id = await cls._resolve_calendar_resource(
            session, tenant_id, resource_type, resource_code
        )
        result = await session.execute(
            delete(ResourceCalendarModel).where(
                ResourceCalendarModel.tenant_id == tenant_id,
                ResourceCalendarModel.resource_type == resource_type,
                ResourceCalendarModel.resource_code == code,
                ResourceCalendarModel.calendar_type == calendar_type,
            )
        )
        machine_rows = await cls._resync_resource(
            session, tenant_id, resource_type, code
        )
        return {
            "resource_type": resource_type,
            "resource_code": code,
            "calendar_type": calendar_type,
            "deleted": result.rowcount or 0,
            "machine_calendar_rows": machine_rows,
        }

    @classmethod
    async def _sync_workshop_fanout(
        cls, session: AsyncSession, tenant_id: str, row: ResourceCalendarModel
    ) -> int:
        """单条日历变更后按继承优先级重算受影响设备，返回展开行数。"""

        return await cls._resync_resource(
            session, tenant_id, row.resource_type, row.resource_code, row.start_at
        )

    @classmethod
    async def sync_workshop_calendars(cls, session: AsyncSession, tenant_id: str) -> dict:
        """把工厂/车间日历按 设备>车间>工厂 优先级全量展开为设备级日历，供排产引擎读取。"""
        workshop_count = await session.scalar(
            select(func.count(ResourceCalendarModel.id)).where(
                ResourceCalendarModel.tenant_id == tenant_id,
                ResourceCalendarModel.resource_type == "WORKSHOP",
            )
        )
        factory_count = await session.scalar(
            select(func.count(ResourceCalendarModel.id)).where(
                ResourceCalendarModel.tenant_id == tenant_id,
                ResourceCalendarModel.resource_type == "FACTORY",
            )
        )
        machine_row_count = await cls._materialize_machine_calendars(session, tenant_id, None, None)
        return {
            "mode": "INHERIT_FANOUT",
            "count": machine_row_count,
            "workshop_calendar_count": int(workshop_count or 0),
            "factory_calendar_count": int(factory_count or 0),
            "machine_calendar_count": machine_row_count,
        }

    @classmethod
    async def update_calendar(cls, session: AsyncSession, tenant_id: str, row_id: int, data: CalendarUpdate) -> dict | None:
        row = await session.scalar(select(ResourceCalendarModel).where(ResourceCalendarModel.id == row_id, ResourceCalendarModel.tenant_id == tenant_id))
        if row is None:
            return None
        for key, value in data.model_dump(exclude_unset=True).items():
            setattr(row, key, value)
        row.updated_time = datetime.now(timezone.utc)
        row.version = (row.version or 0) + 1
        await session.flush()
        await cls._sync_workshop_fanout(session, tenant_id, row)
        return cls._calendar_out(row)

    @classmethod
    async def delete_calendar(cls, session: AsyncSession, tenant_id: str, row_id: int) -> bool:
        row = await session.scalar(select(ResourceCalendarModel).where(ResourceCalendarModel.id == row_id, ResourceCalendarModel.tenant_id == tenant_id))
        if row is None:
            return False
        resource_type, resource_code = row.resource_type, row.resource_code
        # 先连带删掉本条日历展开出的设备级日历行，否则排产仍会按已删除的停机日避让。
        await session.execute(
            text("DELETE FROM public.xinlan_resource_calendar WHERE tenant_id = :tenant_id AND source_version = :tag"),
            {"tenant_id": tenant_id, "tag": f"WSFAN:{row.id}"},
        )
        await session.delete(row)
        await session.flush()
        # 删除后按继承优先级重算，让上级（车间/工厂）日历回填被删日期。
        await cls._resync_resource(session, tenant_id, resource_type, resource_code)
        return True

    @staticmethod
    def _beam_out(
        row: BeamModel,
        workshop: WorkshopModel | None = None,
        machine_code: str | None = None,
        batch_no: str | None = None,
        order_no: str | None = None,
        usage: dict | None = None,
    ) -> dict:
        usage = usage or {}
        return {
            "id": row.id,
            "beam_code": row.beam_code,
            "asset_code": row.asset_code,
            "beam_type": row.beam_type,
            "specification": row.specification,
            "capacity": row.capacity,
            "capacity_unit": row.capacity_unit,
            "width": row.width,
            "workshop_id": row.workshop_id,
            "workshop_name": workshop.workshop_name if workshop else None,
            "current_workshop_id": row.current_workshop_id,
            "location_code": row.location_code,
            "status": row.status,
            "is_universal": row.is_universal,
            "compatible_machine_types": row.compatible_machine_types,
            "turnover_buffer_minutes": row.turnover_buffer_minutes,
            "beam_no": row.beam_no,
            "dye_lot_no": row.dye_lot_no,
            "total_warp_ends": row.total_warp_ends,
            "dye_type": row.dye_type,
            "business_person_name": row.business_person_name,
            "source_order_no": row.source_order_no,
            "contract_no": row.contract_no,
            "product_no": row.product_no,
            "inbound_at": row.inbound_at,
            "outbound_at": row.outbound_at,
            "remark": row.remark,
            "current_machine_id": row.current_machine_id,
            "current_machine_code": machine_code,
            "current_batch_id": row.current_batch_id,
            "current_batch_no": batch_no,
            "current_order_no": order_no,
            "expected_off_machine_at": row.expected_off_machine_at,
            "occupancy_cycle_id": row.occupancy_cycle_id,
            "cycle_started_at": row.cycle_started_at,
            "actual_event_cycle_id": row.actual_event_cycle_id,
            "occupancy_is_outsourced": row.occupancy_is_outsourced,
            "last_actual_event_at": row.last_actual_event_at,
            "actual_off_machine_at": row.actual_off_machine_at,
            "expected_return_at": row.expected_return_at,
            "actual_return_at": row.actual_return_at,
            "current_on_machine_at": usage.get("current_on_machine_at"),
            "next_batch_no": usage.get("next_batch_no"),
            "next_order_no": usage.get("next_order_no"),
            "next_start_at": usage.get("next_start_at"),
            "next_release_at": usage.get("next_release_at"),
            "next_weaving_start_at": usage.get("next_weaving_start_at"),
            "next_task_id": usage.get("next_task_id"),
            "created_time": row.created_time,
            "updated_time": row.updated_time,
        }

    @staticmethod
    async def _beam_usage_labels(
        session: AsyncSession, tenant_id: str, rows: list[BeamModel]
    ) -> tuple[dict, dict, dict]:
        """按占用列上的 id 批量取机台编号、批次号和生产订单号，供台账展示占用明细。"""

        machine_ids = [row.current_machine_id for row in rows if row.current_machine_id]
        batch_ids = [row.current_batch_id for row in rows if row.current_batch_id]
        machines: dict[int, str] = {}
        batches: dict[int, str] = {}
        orders: dict[int, str] = {}
        if machine_ids:
            found = await session.execute(
                text(
                    """
                    SELECT id, machine_code FROM public.xinlan_machine
                    WHERE tenant_id = :tenant_id AND id = ANY(:ids)
                    """
                ),
                {"tenant_id": tenant_id, "ids": list(set(machine_ids))},
            )
            machines = {int(r[0]): r[1] for r in found.all()}
        if batch_ids:
            found = await session.execute(
                text(
                    """
                    SELECT b.id, b.batch_no, po.production_order_no
                    FROM public.xinlan_production_batch b
                    LEFT JOIN public.xinlan_production_order po
                      ON po.tenant_id = b.tenant_id AND po.id = b.production_order_id
                    WHERE b.tenant_id = :tenant_id AND b.id = ANY(:ids)
                    """
                ),
                {"tenant_id": tenant_id, "ids": list(set(batch_ids))},
            )
            for row_id, batch_no, order_no in found.all():
                batches[int(row_id)] = batch_no
                if order_no:
                    orders[int(row_id)] = order_no
        return machines, batches, orders

    @staticmethod
    async def _beam_schedule_usage(
        session: AsyncSession, tenant_id: str, rows: list[BeamModel]
    ) -> dict[int, dict]:
        """台账的「当前上机时间」「下一计划占用」按实际事件与有效预占时窗还原。

        当前上机时间取当前周期实际事件；后续计划时窗来自锁定任务的 HELD 预占记录，仅为计划展示。
        正式锁定不改变物理状态，也不推断实际上机时间。
        """

        beam_ids = [row.id for row in rows if row.id]
        if not beam_ids:
            return {}
        # Only active formal HELD reservations are occupation facts. Display the complete
        # dye-to-weave interval, never reconstruct it from weaving task timestamps.
        windows = (
            await session.execute(
                text(
                    """
                    SELECT beam.id AS beam_id,t.id AS task_id,t.batch_id,b.batch_no,
                           po.production_order_no,t.start_at AS weaving_start_at,
                           min(r.reserved_from) AS start_at,max(r.reserved_to) AS end_at
                    FROM public.xinlan_resource_reservation r
                    JOIN public.xinlan_beam beam ON beam.tenant_id=r.tenant_id AND beam.beam_code=r.resource_code
                    JOIN public.xinlan_schedule_task t ON t.tenant_id=r.tenant_id AND t.id=r.task_id
                    JOIN public.xinlan_schedule_plan p ON p.tenant_id=t.tenant_id AND p.id=t.plan_id
                    LEFT JOIN public.xinlan_production_batch b ON b.tenant_id=t.tenant_id AND b.id=t.batch_id
                    LEFT JOIN public.xinlan_production_order po ON po.tenant_id=b.tenant_id AND po.id=b.production_order_id
                    WHERE r.tenant_id=:tenant_id AND beam.id=ANY(:ids)
                      AND r.resource_type='BEAM' AND r.status='HELD'
                      AND t.lock_state='LOCKED' AND t.status NOT IN ('CANCELLED','CANCELED')
                      AND p.status NOT IN ('CANCELLED','CANCELED')
                    GROUP BY beam.id,t.id,t.batch_id,b.batch_no,po.production_order_no,t.start_at
                    ORDER BY beam.id,start_at,t.id
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "ids": list(set(beam_ids)),
                },
            )
        ).mappings().all()
        grouped: dict[int, list] = {}
        for item in windows:
            grouped.setdefault(int(item["beam_id"]), []).append(item)

        actual_mounts = dict((await session.execute(text("""
            SELECT e.beam_id,min(e.occurred_at) FROM public.xinlan_beam_lifecycle_event e
            JOIN public.xinlan_beam b ON b.id=e.beam_id AND b.tenant_id=e.tenant_id
               AND b.occupancy_cycle_id=e.cycle_id
            WHERE e.tenant_id=:tenant_id AND e.beam_id=ANY(:ids)
              AND e.event_type IN ('MOUNT_STARTED','WEAVE_STARTED') GROUP BY e.beam_id
        """), {"tenant_id": tenant_id, "ids": list(set(beam_ids))})).all())
        now = datetime.now(timezone.utc)
        usage: dict[int, dict] = {}
        for row in rows:
            spans = grouped.get(row.id) or []
            current = next(
                (span for span in spans if row.current_batch_id and span["batch_id"] == row.current_batch_id),
                None,
            )
            upcoming = next(
                (span for span in spans if span is not current and span["end_at"] and span["end_at"] > now),
                None,
            )
            usage[row.id] = {
                "current_on_machine_at": actual_mounts.get(row.id),
                "next_batch_no": upcoming["batch_no"] if upcoming else None,
                "next_order_no": upcoming["production_order_no"] if upcoming else None,
                "next_start_at": upcoming["start_at"] if upcoming else None,
                "next_release_at": upcoming["end_at"] if upcoming else None,
                "next_weaving_start_at": upcoming["weaving_start_at"] if upcoming else None,
                "next_task_id": upcoming["task_id"] if upcoming else None,
            }
        return usage

    @classmethod
    async def beams(cls, session: AsyncSession, tenant_id: str, query: ResourceQuery) -> list[dict]:
        statement = select(BeamModel, WorkshopModel).outerjoin(WorkshopModel, and_(WorkshopModel.id == BeamModel.workshop_id, WorkshopModel.tenant_id == BeamModel.tenant_id)).where(BeamModel.tenant_id == tenant_id)
        # 排产页面只需要当前链路已经涉及的织轴。没有 beam_ids 时保留台账管理页的全量查询，
        # 但计划总览不得再用这个默认分支加载整张台账。
        requested_beam_ids: list[int] = []
        for raw_id in str(getattr(query, "beam_ids", "") or "").split(","):
            try:
                beam_id = int(raw_id.strip())
            except (TypeError, ValueError):
                continue
            if beam_id > 0:
                requested_beam_ids.append(beam_id)
        if requested_beam_ids:
            statement = statement.where(BeamModel.id.in_(sorted(set(requested_beam_ids))))
        if query.keyword:
            word = f"%{query.keyword.strip()}%"
            # 关键词覆盖页面上的识别口径：轴编号/轴型/规格/库位 + ERP 档案（织轴号/缸号/产品号/
            # 来源订单/合同号/业务员），现场常按缸号或合同号找轴。
            statement = statement.where(
                or_(
                    BeamModel.beam_code.ilike(word),
                    BeamModel.beam_type.ilike(word),
                    BeamModel.specification.ilike(word),
                    BeamModel.location_code.ilike(word),
                    BeamModel.beam_no.ilike(word),
                    BeamModel.dye_lot_no.ilike(word),
                    BeamModel.product_no.ilike(word),
                    BeamModel.source_order_no.ilike(word),
                    BeamModel.contract_no.ilike(word),
                    BeamModel.business_person_name.ilike(word),
                )
            )
        if query.status:
            statement = statement.where(BeamModel.status == query.status)
        if query.workshop_id:
            statement = statement.where(BeamModel.workshop_id == query.workshop_id)
        rows = (await session.execute(statement.order_by(BeamModel.beam_code))).all()
        beams = [row for row, _ in rows]
        machines, batches, orders = await cls._beam_usage_labels(session, tenant_id, beams)
        usage = await cls._beam_schedule_usage(session, tenant_id, beams)
        result = [
            cls._beam_out(
                row,
                workshop,
                machines.get(row.current_machine_id),
                batches.get(row.current_batch_id),
                orders.get(row.current_batch_id),
                usage.get(row.id),
            )
            for row, workshop in rows
        ]
        await cls._attach_current_workshops(session, tenant_id, result)
        # 手工构造 ResourceQuery 时 view 可能是 FastAPI 的 Query 标记对象（不是字符串），
        # 只有真正的 "slim" 字符串才走投影，其余一律全量。
        view = query.view if isinstance(query.view, str) else ""
        if view.strip().lower() == "slim":
            return [{key: item[key] for key in BEAM_SLIM_FIELDS} for item in result]
        return result

    @classmethod
    async def beam_forecast(cls, session: AsyncSession, tenant_id: str, days_override: int | None = None) -> dict:
        """织轴需求预测：按系统设置的配比、预测窗口与最低可用阈值核对织轴配置。

        台账总数与当前可用数并列返回，配比和最低可用阈值的判定统一使用当前可用数；
        窗口内的上机需求与了机释放分别用已锁定任务时窗和台账预计了机时间统计，不另建第二状态源。
        """
        rules = await get_json_param("xinlan_operational_rules", session, tenant_id=tenant_id)
        resource_rules = rules.get("resource") or {}

        def _number(value: object) -> float:
            try:
                return float(value)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                return 0.0

        machine_ratio = _number(resource_rules.get("beam_machine_ratio"))
        forecast_days = _number(resource_rules.get("beam_forecast_days"))
        if days_override is not None:
            forecast_days = days_override
        min_available = _number(resource_rules.get("beam_min_available"))

        machine_count = int(
            await session.scalar(
                select(func.count())
                .select_from(MachineModel)
                .where(MachineModel.tenant_id == tenant_id, MachineModel.machine_type == "WEAVING")
            )
            or 0
        )
        beams = (await session.scalars(select(BeamModel).where(BeamModel.tenant_id == tenant_id))).all()
        total = len(beams)
        available = sum(1 for row in beams if (row.status or "") in ("AVAILABLE", "READY", "空闲", "可用"))
        occupied = sum(1 for row in beams if (row.status or "") == "OCCUPIED")

        window_need = 0
        window_release = 0
        if forecast_days > 0:
            days = int(forecast_days)
            window_need = int(
                await session.scalar(
                    text(
                        """
                        WITH upcoming AS MATERIALIZED (
                            SELECT t.beam_id, t.beam_ids
                            FROM public.xinlan_schedule_task AS t
                            JOIN public.xinlan_process_operation pop ON pop.id=t.process_operation_id AND pop.tenant_id=t.tenant_id
                            JOIN public.xinlan_process_route route ON route.id=pop.route_id AND route.tenant_id=t.tenant_id
                            WHERE t.tenant_id = :tenant_id
                              AND coalesce(upper(trim(route.source_system)),'') NOT IN ('MOCK','TEST','DEMO')
                              AND route.route_code !~* '^(MOCK|TEST|DEMO)[_-]'
                              AND t.lock_state = 'LOCKED'
                              AND t.start_at > now()
                              AND t.start_at <= now() + make_interval(days => :days)
                        ),
                        multi_beam AS (
                            SELECT upcoming.beam_ids
                            FROM upcoming
                            WHERE jsonb_typeof(upcoming.beam_ids) = 'array'
                              AND upcoming.beam_ids <> '[]'::jsonb
                        )
                        SELECT COUNT(DISTINCT beam_id)
                        FROM (
                            SELECT upcoming.beam_id
                            FROM upcoming
                            WHERE upcoming.beam_id IS NOT NULL
                            UNION ALL
                            SELECT elem.value::bigint AS beam_id
                            FROM multi_beam
                            CROSS JOIN LATERAL jsonb_array_elements_text(multi_beam.beam_ids) AS elem(value)
                        ) window_beams
                        """
                    ),
                    {"tenant_id": tenant_id, "days": days},
                )
                or 0
            )
            window_release = int(
                await session.scalar(
                    text(
                        """
                        SELECT COUNT(*)
                        FROM public.xinlan_beam
                        WHERE tenant_id = :tenant_id
                          AND expected_off_machine_at > now()
                          AND expected_off_machine_at <= now() + make_interval(days => :days)
                        """
                    ),
                    {"tenant_id": tenant_id, "days": days},
                )
                or 0
            )

        checks: list[dict] = []
        expected_beams = ceil(machine_count * machine_ratio) if machine_ratio > 0 else None
        if expected_beams is None:
            checks.append({
                "key": "ratio",
                "state": "skip",
                "label": "织机与织轴配比",
                "main": "系统设置里未填织机与织轴配比，本次不核对。",
            })
        else:
            # 资源充足性按当前可用数判断；台账总数只作并列展示，不能掩盖已占用织轴。
            ratio_ok = available >= expected_beams
            checks.append({
                "key": "ratio",
                "state": "ok" if ratio_ok else "bad",
                "label": "织机与织轴配比",
                "ledger_total": total,
                "current_available": available,
                "threshold": expected_beams,
                "main": (
                    f"织机 {machine_count} 台 × 配比 {machine_ratio:g} ≈ 阈值 {expected_beams} 根，"
                    f"台账现有 {total} 根、当前可用 {available} 根"
                    + ("，当前可用量充足。" if ratio_ok else f"，当前可用量缺 {expected_beams - available} 根，建议补充织轴或调整配比。")
                ),
            })

        if min_available <= 0:
            checks.append({
                "key": "threshold",
                "state": "skip",
                "label": "织轴最低可用阈值",
                "main": "系统设置里未填最低可用阈值，本次不核对。",
            })
        else:
            threshold_ok = available >= min_available
            checks.append({
                "key": "threshold",
                "state": "ok" if threshold_ok else "bad",
                "label": "织轴最低可用阈值",
                "ledger_total": total,
                "current_available": available,
                "threshold": min_available,
                "main": (
                    f"台账现有 {total} 根、当前可用 {available} 根"
                    + (
                        f"，不低于最低可用阈值 {min_available:g} 根。"
                        if threshold_ok
                        else f"，低于最低可用阈值 {min_available:g} 根，建议调拨、错峰或拆批。"
                    )
                ),
            })

        if forecast_days <= 0:
            checks.append({
                "key": "window",
                "state": "skip",
                "label": "织轴需求预测窗口",
                "main": "系统设置里未填预测窗口天数，本次不做窗口统计。",
            })
        else:
            checks.append({
                "key": "window",
                "state": "info",
                "label": f"未来 {forecast_days:g} 天滚动",
                "main": (
                    f"窗口内预计上机 {window_need} 根、了机释放 {window_release} 根；"
                    f"当前空轴 {available} 根、占用 {occupied} 根。"
                ),
            })

        from .beam_forecast import daily_forecast
        observed_at = datetime.now(_CN_TZ)
        tasks = (await session.execute(text("""
            SELECT t.id,t.batch_id,t.beam_id,t.beam_ids,t.beam_demand_qty,
                   t.start_at,t.end_at,t.lock_state
            FROM public.xinlan_schedule_task t
            JOIN public.xinlan_process_operation pop ON pop.id=t.process_operation_id AND pop.tenant_id=t.tenant_id
            JOIN public.xinlan_operation op ON op.id=pop.operation_id AND op.tenant_id=t.tenant_id
            JOIN public.xinlan_process_route route ON route.id=pop.route_id AND route.tenant_id=t.tenant_id
            WHERE t.tenant_id=:tenant AND t.status<>'CANCELLED'
              AND coalesce(upper(trim(route.source_system)),'') NOT IN ('MOCK','TEST','DEMO')
              AND route.route_code !~* '^(MOCK|TEST|DEMO)[_-]'
              AND t.end_at>:now AND t.start_at<:end
              AND op.operation_code IN ('OP-001','OP-101','OP-102','OP-107','OP-108','OP-109','OP-110')
        """), {'tenant': tenant_id, 'now': observed_at,
                 'end': observed_at.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=int(forecast_days))})).mappings().all() if forecast_days > 0 else []
        daily = await asyncio.to_thread(daily_forecast, beams, tasks, observed_at, int(forecast_days),
            beam_turnover_buffer_minutes(resource_rules.get('beam_turnaround_hours'), 0))
        return {
            **daily,
            "total": total,
            "available": available,
            "ledger_total": total,
            "current_available": available,
            "occupied": occupied,
            "machine_count": machine_count,
            "machine_ratio": machine_ratio,
            "expected_beams": expected_beams,
            "forecast_days": forecast_days,
            "min_available": min_available,
            "threshold": min_available,
            "window_need": window_need,
            "window_release": window_release,
            "checks": checks,
        }

    @classmethod
    async def beam_occupancy(cls, session: AsyncSession, tenant_id: str, week_start: date | None = None) -> dict:
        """占用计划：按周列出排产已预占（含试排生成即预占）的织轴编号。

        预占只认 xinlan_resource_reservation 里 BEAM + HELD 且任务未作废的记录——试排
        生成按台账口径预占、正式锁定同样写入此表，所以不再额外要求任务处于 LOCKED；
        轴型、绑定车间、当前状态与预计了机从织轴台账回接，订单号与批次号从任务回接，
        不另建一套可能与排产结果不一致的占用表。
        """

        today = datetime.now(_CN_TZ).date()
        start_date = week_start or today - timedelta(days=today.weekday())
        start_at = datetime.combine(start_date, time.min, tzinfo=_CN_TZ)
        end_at = start_at + timedelta(days=7)

        rows = (
            await session.execute(
                text(
                    """
                    SELECT COALESCE(r.resource_specification, r.resource_code) AS resource_code,
                           r.reserved_from,
                           r.reserved_to,
                           b.beam_type,
                           b.specification,
                           b.status AS beam_status,
                           b.expected_off_machine_at,
                           w.workshop_name,
                           pb.batch_no,
                           po.production_order_no,
                           t.status AS task_status,
                           t.lock_state,
                           o.operation_code,
                           o.operation_name,
                           m.machine_code
                    FROM public.xinlan_resource_reservation r
                    JOIN public.xinlan_schedule_task t
                      ON t.tenant_id = r.tenant_id AND t.id = r.task_id
                    LEFT JOIN public.xinlan_beam b
                      ON b.tenant_id = r.tenant_id AND b.beam_code = r.resource_code
                    LEFT JOIN public.xinlan_workshop w
                      ON w.tenant_id = b.tenant_id AND w.id = b.workshop_id
                    LEFT JOIN public.xinlan_production_batch pb
                      ON pb.tenant_id = t.tenant_id AND pb.id = t.batch_id
                    LEFT JOIN public.xinlan_production_order po
                      ON po.tenant_id = pb.tenant_id AND po.id = pb.production_order_id
                    LEFT JOIN public.xinlan_process_operation pop
                      ON pop.id = t.process_operation_id
                    LEFT JOIN public.xinlan_operation o
                      ON o.tenant_id = t.tenant_id AND o.id = pop.operation_id
                    LEFT JOIN public.xinlan_machine m
                      ON m.tenant_id = t.tenant_id AND m.id = t.machine_id
                    WHERE r.tenant_id = :tenant_id
                      AND r.resource_type = 'BEAM'
                      AND r.status = 'HELD'
                      AND t.status <> 'CANCELLED'
                      AND r.reserved_to >= :start_at
                      AND r.reserved_from < :end_at
                    ORDER BY r.reserved_from, r.resource_code
                    """
                ),
                {"tenant_id": tenant_id, "start_at": start_at, "end_at": end_at},
            )
        ).mappings().all()
        held_total = int(
            await session.scalar(
                text(
                    """
                    SELECT COUNT(*)
                    FROM public.xinlan_resource_reservation r
                    JOIN public.xinlan_schedule_task t
                      ON t.tenant_id = r.tenant_id AND t.id = r.task_id
                    WHERE r.tenant_id = :tenant_id
                      AND r.resource_type = 'BEAM'
                      AND r.status = 'HELD'
                      AND t.status <> 'CANCELLED'
                    """
                ),
                {"tenant_id": tenant_id},
            )
            or 0
        )
        # Only accepted physical events establish an actual lifecycle interval.
        # Expected timestamps and initial ERP/import snapshots are not evidence.
        lifecycle = (await session.execute(text("""
            WITH events AS (
                SELECT e.id, e.beam_id, e.occurred_at AS actual_from,
                       lead(e.occurred_at) OVER (
                         PARTITION BY e.beam_id ORDER BY e.occurred_at,e.id
                       ) AS next_at,
                       e.event_type, e.source_system,
                       CASE e.event_type
                         WHEN 'EMPTY_VERIFIED' THEN 'AVAILABLE'
                         WHEN 'TURNOVER_COMPLETED' THEN 'AVAILABLE'
                         WHEN 'DYE_STARTED' THEN 'DYEING'
                         WHEN 'DYE_COMPLETED' THEN 'FULL'
                         WHEN 'MOUNT_STARTED' THEN 'MOUNTING'
                         WHEN 'WEAVE_STARTED' THEN 'OCCUPIED'
                         WHEN 'OFF_MACHINE' THEN 'TURNAROUND'
                         WHEN 'RETURNED' THEN 'TURNAROUND'
                       END AS lifecycle_status
                FROM public.xinlan_beam_lifecycle_event e
                WHERE e.tenant_id=:tenant_id AND e.occurred_at<=:observed_at
                  AND e.event_type IN ('EMPTY_VERIFIED','TURNOVER_COMPLETED',
                    'DYE_STARTED','DYE_COMPLETED','MOUNT_STARTED','WEAVE_STARTED',
                    'OFF_MACHINE','RETURNED')
            )
            SELECT b.beam_code,b.beam_type,b.specification,w.workshop_name,
                   e.actual_from,least(coalesce(e.next_at,:observed_at),:observed_at) AS actual_to,
                   e.lifecycle_status,e.event_type,e.source_system
            FROM events e
            JOIN public.xinlan_beam b ON b.id=e.beam_id AND b.tenant_id=:tenant_id
            LEFT JOIN public.xinlan_workshop w ON w.id=b.workshop_id AND w.tenant_id=b.tenant_id
            WHERE e.actual_from<:end_at
              AND least(coalesce(e.next_at,:observed_at),:observed_at)>:start_at
            ORDER BY b.beam_code,e.actual_from,e.id
        """), {"tenant_id": tenant_id, "start_at": start_at, "end_at": end_at,
                 "observed_at": datetime.now(timezone.utc)})).mappings().all()
        return {
            "week_start": start_date.isoformat(),
            "week_end": (start_at + timedelta(days=6)).date().isoformat(),
            "held_total": held_total,
            "lifecycle_rows": [dict(row) for row in lifecycle],
            "rows": [
                {
                    "beam_code": row["resource_code"],
                    "beam_type": row["beam_type"],
                    "specification": row["specification"],
                    "workshop_name": row["workshop_name"],
                    "status": row["beam_status"],
                    "expected_off_machine_at": row["expected_off_machine_at"],
                    "reserved_from": row["reserved_from"],
                    "reserved_to": row["reserved_to"],
                    "batch_no": row["batch_no"],
                    "order_no": row["production_order_no"],
                    "operation_name": row["operation_name"],
                    "operation_code": row["operation_code"],
                    "task_status": row["task_status"],
                    "lock_state": row["lock_state"],
                    "machine_code": row["machine_code"],
                }
                for row in rows
            ],
        }

    @classmethod
    async def beam_form_options(cls, session: AsyncSession, tenant_id: str) -> dict:
        workshops = await cls.workshops(session, tenant_id)
        current_workshops = list(workshops)
        workshop_names = {row['id']: row['workshop_name'] for row in workshops}
        weaving_ids = set((await session.scalars(select(WorkshopModel.id).where(
            WorkshopModel.tenant_id == tenant_id, cls._weaving_workshop_condition(tenant_id)))).all())
        workshops = [row for row in workshops if row['id'] in weaving_ids]
        types = (await session.scalars(select(BeamModel.beam_type).where(BeamModel.tenant_id == tenant_id).distinct().order_by(BeamModel.beam_type))).all()
        machines = (await session.scalars(select(MachineModel).where(MachineModel.tenant_id == tenant_id, MachineModel.machine_type == 'WEAVING', MachineModel.source_system == 'ORACLE_LOOM_CARD').order_by(MachineModel.machine_code))).all()
        return {'workshops': workshops, 'beam_types': [x for x in types if x],
                'current_workshops': current_workshops,
                'machines': [{'code': x.machine_code, 'name': x.machine_name, 'model': x.machine_model, 'workshop_id': x.workshop_id, 'workshop_name': workshop_names.get(x.workshop_id)} for x in machines]}

    @staticmethod
    def _weaving_workshop_condition(tenant_id: str):
        return or_(WorkshopModel.workshop_name.contains('织造'), WorkshopModel.id.in_(
            select(MachineModel.workshop_id).where(MachineModel.tenant_id == tenant_id, MachineModel.machine_type == 'WEAVING')))

    @staticmethod
    async def _attach_current_workshops(session: AsyncSession, tenant_id: str, items: list[dict]):
        ids = {item['current_workshop_id'] for item in items if item.get('current_workshop_id')}
        names = dict((await session.execute(select(WorkshopModel.id, WorkshopModel.workshop_name).where(
            WorkshopModel.tenant_id == tenant_id, WorkshopModel.id.in_(ids)))).all()) if ids else {}
        for item in items:
            item['current_workshop_name'] = names.get(item.get('current_workshop_id'))

    @classmethod
    async def save_beam(cls, session: AsyncSession, tenant_id: str, data: BeamCreate | BeamUpdate, row_id: int | None = None, operator_id: int | None = None) -> dict | None:
        supplied = data.model_dump(exclude_unset=True)
        if row_id is None and supplied.get("status", "UNKNOWN") not in ("UNKNOWN", "AVAILABLE", "DYEING", "FULL", "MOUNTING", "OCCUPIED", "TURNAROUND"):
            raise CustomException(msg="不支持的织轴初始状态", status_code=400)
        if supplied.get("workshop_id") is not None and not await session.scalar(select(WorkshopModel.id).where(WorkshopModel.id == supplied['workshop_id'], WorkshopModel.tenant_id == tenant_id, cls._weaving_workshop_condition(tenant_id))):
            raise CustomException(msg="请选择当前租户的织造车间", status_code=400)
        if supplied.get('current_workshop_id') is not None and not await session.scalar(select(WorkshopModel.id).where(WorkshopModel.tenant_id == tenant_id, WorkshopModel.id == supplied['current_workshop_id'])):
            raise CustomException(msg="当前所在车间不存在或不属于当前租户", status_code=400)
        if supplied.get('compatible_machine_types'):
            known = (await session.execute(select(MachineModel.machine_code, MachineModel.machine_type, MachineModel.machine_model).where(MachineModel.tenant_id == tenant_id))).all()
            allowed = {str(value) for item in known for value in item if value}
            if any(value not in allowed for value in supplied['compatible_machine_types']):
                raise CustomException(msg="适配织机不存在或不属于当前租户", status_code=400)
        row = None if row_id is None else await session.scalar(select(BeamModel).where(BeamModel.id == row_id, BeamModel.tenant_id == tenant_id).with_for_update())
        if row_id is not None and row is None:
            return None
        if row is None:
            if await session.scalar(select(BeamModel.id).where(BeamModel.tenant_id == tenant_id, BeamModel.beam_code == data.beam_code)):
                raise CustomException(msg="织轴编号已存在", status_code=409)
            now = datetime.now(timezone.utc)
            values = data.model_dump()
            values['status'] = 'UNKNOWN'
            row = BeamModel(
                tenant_id=tenant_id,
                tenant_name=await cls.tenant_name(session, tenant_id),
                created_time=now,
                updated_time=now,
                version=1,
                **values,
            )
            session.add(row)
        else:
            if "status" in supplied and supplied["status"] != row.status:
                raise CustomException(msg="实际织轴状态必须通过生命周期事件修改", status_code=409)
            for key, value in data.model_dump(exclude_unset=True).items():
                setattr(row, key, value)
            row.updated_time = datetime.now(timezone.utc)
            row.version = (row.version or 0) + 1
        await session.flush()
        if row_id is None and supplied.get('status') == 'AVAILABLE':
            from .beam_lifecycle import apply_beam_event
            from .schema import BeamLifecycleEvent
            await apply_beam_event(session, tenant_id, row.id, BeamLifecycleEvent(
                event_type='EMPTY_VERIFIED', source_system='APS_BEAM_CREATE',
                source_event_id=f'create-empty:{row.id}', cycle_id=f'initial:{row.id}',
                occurred_at=datetime.now(timezone.utc)), operator_id)
            await session.refresh(row)
        elif row_id is None and supplied.get('status', 'UNKNOWN') != 'UNKNOWN':
            # Register the observed initial state, without fabricating historical
            # dyeing/mounting events, machine assignments or production batches.
            now = datetime.now(timezone.utc)
            cycle = f'initial:{row.id}'
            row.status = supplied['status']
            row.occupancy_cycle_id = cycle
            row.cycle_started_at = now
            row.last_lifecycle_event_at = now
            payload = json.dumps({'status': row.status, 'origin': 'MANUAL_INITIAL_REGISTRATION'}, sort_keys=True)
            result = json.dumps({'beam_id': row.id, 'cycle_id': cycle, 'status': row.status})
            await session.execute(text("""INSERT INTO public.xinlan_beam_lifecycle_event
                (tenant_id,beam_id,cycle_id,source_system,source_event_id,event_type,occurred_at,payload_hash,payload,result,operator_id)
                VALUES (:tenant,:id,:cycle,'APS_BEAM_CREATE',:source,'INITIAL_REGISTERED',:at,:hash,CAST(:payload AS jsonb),CAST(:result AS jsonb),:operator)"""),
                {'tenant': tenant_id, 'id': row.id, 'cycle': cycle, 'source': f'create-initial:{row.id}',
                 'at': now, 'hash': hashlib.sha256(payload.encode()).hexdigest(), 'payload': payload, 'result': result, 'operator': operator_id})
            await session.flush()
        workshop = await session.scalar(select(WorkshopModel).where(WorkshopModel.id == row.workshop_id, WorkshopModel.tenant_id == tenant_id)) if row.workshop_id else None
        machines, batches, orders = await cls._beam_usage_labels(session, tenant_id, [row])
        usage = await cls._beam_schedule_usage(session, tenant_id, [row])
        result = cls._beam_out(
            row,
            workshop,
            machines.get(row.current_machine_id),
            batches.get(row.current_batch_id),
            orders.get(row.current_batch_id),
            usage.get(row.id),
        )
        await cls._attach_current_workshops(session, tenant_id, [result])
        return result

    @staticmethod
    async def delete_beam(session: AsyncSession, tenant_id: str, row_id: int) -> bool:
        row = await session.scalar(select(BeamModel).where(BeamModel.id == row_id, BeamModel.tenant_id == tenant_id))
        if row is None:
            return False
        await session.delete(row)
        return True

    @staticmethod
    async def _comb_ends_per_dent(session: AsyncSession, tenant_id: str) -> dict[str, list[float]]:
        rows = (
            await session.execute(
                text(
                    "SELECT reed_spec, ends_per_dent FROM public.xinlan_original_order "
                    "WHERE tenant_id = :tenant_id AND reed_spec IS NOT NULL AND trim(reed_spec) <> ''"
                ),
                {"tenant_id": tenant_id},
            )
        ).all()
        grouped: dict[str, list[float]] = {}
        for reed_spec, ends_per_dent in rows:
            if ends_per_dent is None:
                # reed_spec 里的 '/N' 后缀就是穿入数（'13.8/3'、'7.32/5入'），ends_per_dent 缺失时用它兜底。
                suffix = _COMB_DENT_SUFFIX.search(str(reed_spec))
                if suffix is None:
                    continue
                ends_per_dent = suffix.group(1)
            no = _comb_no_key(reed_spec)
            if not no:
                continue
            value = float(ends_per_dent)
            values = grouped.setdefault(no, [])
            if value not in values:
                values.append(value)
        return grouped

    @staticmethod
    async def _comb_reservation_quantities(
        session: AsyncSession, tenant_id: str
    ) -> tuple[dict[str, float], dict[str, float]]:
        """分别统计正式预占总量和当前时刻生效的预占量。"""

        rows = (
            await session.execute(
                text(
                    """
                    SELECT r.resource_code,
                           SUM(GREATEST(COALESCE(r.reserved_qty, 1), 1)) AS qty,
                           COALESCE(SUM(GREATEST(COALESCE(r.reserved_qty, 1), 1)) FILTER (
                               WHERE r.reserved_from <= CURRENT_TIMESTAMP
                                 AND CURRENT_TIMESTAMP < r.reserved_to
                           ), 0) AS current_qty
                    FROM public.xinlan_resource_reservation r
                    JOIN public.xinlan_schedule_task t
                      ON t.tenant_id = r.tenant_id AND t.id = r.task_id
                    WHERE r.tenant_id = :tenant_id
                      AND r.resource_type = 'COMB'
                      AND r.status = 'HELD'
                      AND t.lock_state = 'LOCKED'
                    GROUP BY 1
                    """
                ),
                {"tenant_id": tenant_id},
            )
        ).all()
        quantities: dict[str, float] = {}
        current: dict[str, float] = {}
        for code, qty, current_qty in rows:
            key = _comb_spec_key(code)
            quantities[key] = quantities.get(key, 0.0) + float(qty)
            current[key] = current.get(key, 0.0) + float(current_qty)
        return quantities, current

    @staticmethod
    def _comb_out(
        row: CombModel,
        workshop: WorkshopModel | None = None,
        ends_per_dent: list[float] | None = None,
        mounted_qty: float | None = None,
        formal_reserved_qty: float = 0.0,
    ) -> dict:
        dents = sorted(ends_per_dent or [])
        return {
            "id": row.id,
            "comb_code": row.comb_code,
            "comb_no": row.comb_no,
            "specification": row.specification,
            "width": row.width,
            "inventory_qty": float(row.inventory_qty or 0),
            "in_machine_qty": float(row.in_machine_qty or 0),
            "mounted_qty": float(mounted_qty if mounted_qty is not None else (row.in_machine_qty or 0)),
            "formal_reserved_qty": formal_reserved_qty,
            "workshop_id": row.workshop_id,
            "workshop_name": workshop.workshop_name if workshop else None,
            "location_code": row.location_code,
            "status": row.status,
            "created_time": row.created_time,
            "updated_time": row.updated_time,
            "ends_per_dent": dents[0] if len(dents) == 1 else None,
            "ends_per_dent_options": dents,
        }

    @classmethod
    async def combs(cls, session: AsyncSession, tenant_id: str, query: ResourceQuery) -> list[dict]:
        statement = select(CombModel, WorkshopModel).outerjoin(WorkshopModel, and_(WorkshopModel.id == CombModel.workshop_id, WorkshopModel.tenant_id == CombModel.tenant_id)).where(CombModel.tenant_id == tenant_id)
        if query.keyword:
            word = f"%{query.keyword.strip()}%"
            statement = statement.where(or_(CombModel.comb_code.ilike(word), CombModel.comb_no.ilike(word), CombModel.specification.ilike(word), CombModel.location_code.ilike(word)))
        if query.status:
            statement = statement.where(CombModel.status == query.status)
        if query.workshop_id:
            statement = statement.where(CombModel.workshop_id == query.workshop_id)
        rows = (await session.execute(statement.order_by(CombModel.comb_code))).all()
        dents = await cls._comb_ends_per_dent(session, tenant_id)
        formal_reserved, current_reserved = await cls._comb_reservation_quantities(session, tenant_id)
        # 在机数量可能已包含正式排产预占的钢筘，同一规格两边取大值，避免重复计算。
        ledger_mounted: dict[str, float] = {}
        for row, _ in rows:
            key = _comb_spec_key(row.specification)
            ledger_mounted[key] = ledger_mounted.get(key, 0.0) + float(row.in_machine_qty or 0)
        result = []
        for row, workshop in rows:
            key = _comb_spec_key(row.specification)
            reserved_qty = formal_reserved.get(key, 0.0)
            result.append(
                cls._comb_out(
                    row,
                    workshop,
                    dents.get(_comb_no_key(row.comb_no), []),
                    mounted_qty=max(current_reserved.get(key, 0.0), ledger_mounted[key]),
                    formal_reserved_qty=reserved_qty,
                )
            )
        return result

    @classmethod
    async def save_comb(cls, session: AsyncSession, tenant_id: str, data: CombCreate | CombUpdate, row_id: int | None = None) -> dict | None:
        row = None if row_id is None else await session.scalar(select(CombModel).where(CombModel.id == row_id, CombModel.tenant_id == tenant_id))
        if row_id is not None and row is None:
            return None
        if row is None:
            # 钢筘编码是台账的唯一识别码；重复编码会把同一把钢筘重复计入库存。
            duplicate = await session.scalar(
                select(CombModel.id).where(
                    CombModel.tenant_id == tenant_id,
                    CombModel.comb_code == data.comb_code,
                )
            )
            if duplicate is not None:
                raise CustomException(msg="钢筘编码已存在", status_code=400)

            now = datetime.now(timezone.utc)
            row = CombModel(
                tenant_id=tenant_id,
                tenant_name=await cls.tenant_name(session, tenant_id),
                created_time=now,
                updated_time=now,
                version=1,
                **data.model_dump(),
            )
            session.add(row)
        else:
            for key, value in data.model_dump(exclude_unset=True).items():
                setattr(row, key, value)
            row.updated_time = datetime.now(timezone.utc)
            row.version = (row.version or 0) + 1
        await session.flush()
        workshop = await session.scalar(select(WorkshopModel).where(WorkshopModel.id == row.workshop_id, WorkshopModel.tenant_id == tenant_id)) if row.workshop_id else None
        formal_reserved, current_reserved = await cls._comb_reservation_quantities(session, tenant_id)
        spec_key = _comb_spec_key(row.specification)
        reserved_qty = formal_reserved.get(spec_key, 0.0)
        return cls._comb_out(
            row, workshop,
            mounted_qty=max(current_reserved.get(spec_key, 0.0), float(row.in_machine_qty or 0)),
            formal_reserved_qty=reserved_qty,
        )

    @staticmethod
    async def delete_comb(session: AsyncSession, tenant_id: str, row_id: int) -> bool:
        row = await session.scalar(select(CombModel).where(CombModel.id == row_id, CombModel.tenant_id == tenant_id))
        if row is None:
            return False
        await session.delete(row)
        return True

    @staticmethod
    async def beam_meters_baseline(session: AsyncSession, tenant_id: str) -> dict:
        """查询织轴单轴米数基准表，按同产品分类同原纱历史逐批均值计算轴数。"""
        from .beam_history import ledger_baseline_groups
        result = await beam_meters_statistics(session, tenant_id)
        rows = (await session.execute(text('''SELECT id,beam_type,specification,capacity
            FROM public.xinlan_beam WHERE tenant_id=:tenant AND capacity>=1 AND capacity<6000 ORDER BY id'''),
            {'tenant': tenant_id})).mappings().all()
        # API advertises the same server-calculated fallback used at confirmation.
        result['ledger_compatibility'] = await asyncio.to_thread(ledger_baseline_groups, rows)
        return result


async def beam_meters_statistics(session: AsyncSession, tenant_id: str, product_code=None, yarn_spec=None, *, product_category=None) -> dict:
    from .beam_history import history_statistics
    return await history_statistics(session, tenant_id, product_code, yarn_spec, product_category=product_category)


# 物理六态由真实执行事件推进，外协为当前占用周期属性，预占不改变物理状态。
# 预计释放只支持未来排产可用性，不能据此宣告轴实际已空。
BEAM_FREE_STATUS = ("AVAILABLE", "READY", "空闲", "可用")


def beam_turnover_buffer_minutes(configured_hours: object, row_minutes: object) -> int:
    """织轴周转缓冲分钟数：系统设置「资源与预警 → 织轴了机周转缓冲」（小时）优先。

    台账列 ``xinlan_beam.turnover_buffer_minutes`` 没有任何写入者（ERP 织轴档案没有这个
    字段，排产锁定也只写了 expected_off_machine_at），全库恒为 0；协议 §10.5/§11.2 都写明
    周转缓冲取全局配置，所以这里只在系统设置缺失时才退回行值。
    """
    try:
        if configured_hours not in (None, ""):
            return max(0, int(float(configured_hours) * 60))
    except (TypeError, ValueError):
        pass
    try:
        return max(0, int(row_minutes or 0))
    except (TypeError, ValueError):
        return 0


def beam_available_in_window(status, expected_off_machine_at, buffer_minutes, task_start_at, **cycle_facts) -> bool:
    from .beam_lifecycle import beam_release_result
    return beam_release_result(status, expected_off_machine_at, buffer_minutes, task_start_at, **cycle_facts)["available"]


_BEAM_METER_TYPE = re.compile(r"^2\.\d米轴型$")


def rule_flag(value: object, default: bool = True) -> bool:
    """系统设置 JSON 里的开关取值：缺键按 default，兼容 true/"true"/1/"on" 等写法。"""
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "y", "on")


def normalize_beam_type(value: object) -> str:
    """把轴型写法归一：机型规格号（JZ-230/2300/Φ800×2200）折算成「2.3米轴型」，其余去空格原样比。"""
    text = re.sub(r"\s+", "", str(value or ""))
    # Φ800×2200 这类整串写法要先判，否则会被下面「2200」的裸数字规则抢去归成 2.2 米。
    if re.search(r"Φ800×2200|Φ800x2200|JZ-230|2\.3米|2300", text, re.IGNORECASE):
        return "2.3米轴型"
    if re.search(r"JZ-220|2\.2米|2200", text, re.IGNORECASE):
        return "2.2米轴型"
    if re.search(r"JZ-250|2\.5米|2500", text, re.IGNORECASE):
        return "2.5米轴型"
    return text


def beam_type_compatible(ledger_type: object, required_type: object) -> bool:
    """系统设置「轴型与机型强校验」启用时的轴型判定（协议 §5.2 织轴编号级硬约束）。

    任何一侧没维护就不判定（ERP 没有的不补充，不拿空值当不兼容）；两侧一套是米数写法、
    一套是机型名时口径不可比，也放行；只有同口径且都维护时才要求严格相等。
    """
    ledger_text = str(ledger_type or "").strip()
    required_text = str(required_type or "").strip()
    if not ledger_text or not required_text:
        return True
    left = normalize_beam_type(ledger_type)
    right = normalize_beam_type(required_type)
    if bool(_BEAM_METER_TYPE.match(left)) != bool(_BEAM_METER_TYPE.match(right)):
        return True
    return left == right


def beam_machine_compatible(compatible_machine_types: object, machine_code: object, machine_model: object) -> bool:
    """按织轴台账的适配机型列表判定；列表为空＝未维护，不判定。

    注意不要拿台账 ``beam_type``（当前存的是「必佳乐新/宽必佳乐」这类轴型名）去和机台
    ``machine_model``（opti/伽玛/短大轴）比：两套词表只有「必佳乐」偶然重合，一旦判定会让
    opti 机台的候选轴恒为 0。真正的机型适配要靠 ``compatible_machine_types``，目前全库为空。
    """
    if isinstance(compatible_machine_types, (list, tuple, set)):
        allowed = {str(item).strip() for item in compatible_machine_types if str(item or "").strip()}
    elif isinstance(compatible_machine_types, str) and compatible_machine_types.strip():
        allowed = {
            item.strip()
            for item in re.split(r"[,，、/／;；\[\]\"]+", compatible_machine_types)
            if item.strip() and item.strip() != "null"
        }
    else:
        allowed = set()
    if not allowed:
        return True
    targets = {str(value).strip() for value in (machine_code, machine_model) if str(value or "").strip()}
    return bool(targets & allowed)


def pick_beam_meters(baseline: dict, beam_type=None, beam_spec=None, *, product_code=None, yarn_spec=None, product_category=None) -> dict:
    from .beam_history import normalize_product, normalize_yarn_spec, summarize_history
    product, yarn = normalize_product(product_category), normalize_yarn_spec(yarn_spec)
    result = summarize_history([], product, yarn)
    if product and yarn:
        result = next((dict(row) for row in baseline.get("groups", [])
                       if row.get("product_category") == product and row.get("yarn_spec") == yarn), result)
    return dict(result, beam_type=beam_type, beam_spec=beam_spec)
