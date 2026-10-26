import re
from datetime import date, datetime, time, timedelta, timezone
from math import ceil

from sqlalchemy import and_, func, or_, select, text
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

    @classmethod
    async def _sync_workshop_fanout(
        cls, session: AsyncSession, tenant_id: str, row: ResourceCalendarModel
    ) -> int:
        """重建某条车间日历对应的设备级日历行，返回展开台数。"""

        tag = f"WSFAN:{row.id}"
        await session.execute(
            text("DELETE FROM public.xinlan_resource_calendar WHERE tenant_id = :tenant_id AND source_version = :tag"),
            {"tenant_id": tenant_id, "tag": tag},
        )
        await session.flush()
        if row.resource_type != "WORKSHOP" or str(row.calendar_type or "").upper() not in cls.WORKSHOP_CALENDAR_TYPES:
            return 0
        workshop = await session.scalar(
            select(WorkshopModel).where(
                WorkshopModel.tenant_id == tenant_id,
                or_(WorkshopModel.workshop_code == row.resource_code,
                    WorkshopModel.workshop_name == row.resource_code),
            )
        )
        if workshop is None:
            return 0
        machines = list(
            (
                await session.scalars(
                    select(MachineModel)
                    .where(MachineModel.tenant_id == tenant_id, MachineModel.workshop_id == workshop.id)
                    .order_by(MachineModel.id)
                )
            ).all()
        )
        now = datetime.now(timezone.utc)
        for machine in machines:
            if not machine.machine_code:
                continue
            session.add(
                ResourceCalendarModel(
                    tenant_id=tenant_id,
                    tenant_name=row.tenant_name,
                    resource_type="MACHINE",
                    resource_code=machine.machine_code,
                    calendar_type=row.calendar_type,
                    start_at=row.start_at,
                    end_at=row.end_at,
                    shift_name=row.shift_name,
                    shift_template_id=row.shift_template_id,
                    inherit_parent=True,
                    reason=row.reason,
                    source_system="WORKSHOP_FANOUT",
                    source_version=tag,
                    status=row.status,
                    created_time=now,
                    updated_time=now,
                    version=1,
                )
            )
        await session.flush()
        return len(machines)

    @classmethod
    async def sync_workshop_calendars(cls, session: AsyncSession, tenant_id: str) -> dict:
        """把全部车间日历重新展开为设备级日历，供排产引擎读取。"""
        rows = list((
            await session.scalars(
                select(ResourceCalendarModel)
                .where(
                    ResourceCalendarModel.tenant_id == tenant_id,
                    ResourceCalendarModel.resource_type == "WORKSHOP",
                )
                .order_by(ResourceCalendarModel.id)
            )
        ).all())
        # 全量重建：先清掉所有旧展开行，避免已删除/改类型的车间日历残留成
        # 设备级幽灵班次（排产只认 MACHINE 行）。
        await session.execute(
            text(
                "DELETE FROM public.xinlan_resource_calendar "
                "WHERE tenant_id = :tenant_id AND source_system = 'WORKSHOP_FANOUT'"
            ),
            {"tenant_id": tenant_id},
        )
        await session.flush()
        machine_row_count = 0
        for row in rows:
            if str(row.calendar_type or "").upper() not in cls.WORKSHOP_CALENDAR_TYPES:
                continue
            machine_row_count += await cls._sync_workshop_fanout(session, tenant_id, row)
        return {
            "mode": "WORKSHOP_FANOUT",
            "count": machine_row_count,
            "workshop_calendar_count": len(rows),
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

    @staticmethod
    async def delete_calendar(session: AsyncSession, tenant_id: str, row_id: int) -> bool:
        row = await session.scalar(select(ResourceCalendarModel).where(ResourceCalendarModel.id == row_id, ResourceCalendarModel.tenant_id == tenant_id))
        if row is None:
            return False
        # 先连带删掉本条日历展开出的设备级日历行，否则排产仍会按已删除的停机日避让。
        await session.execute(
            text("DELETE FROM public.xinlan_resource_calendar WHERE tenant_id = :tenant_id AND source_version = :tag"),
            {"tenant_id": tenant_id, "tag": f"WSFAN:{row.id}"},
        )
        await session.delete(row)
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
            "beam_type": row.beam_type,
            "specification": row.specification,
            "capacity": row.capacity,
            "capacity_unit": row.capacity_unit,
            "width": row.width,
            "workshop_id": row.workshop_id,
            "workshop_name": workshop.workshop_name if workshop else None,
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
            "actual_off_machine_at": row.actual_off_machine_at,
            "expected_return_at": row.expected_return_at,
            "actual_return_at": row.actual_return_at,
            "current_on_machine_at": usage.get("current_on_machine_at"),
            "next_batch_no": usage.get("next_batch_no"),
            "next_order_no": usage.get("next_order_no"),
            "next_start_at": usage.get("next_start_at"),
            "next_release_at": usage.get("next_release_at"),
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
        """台账的「当前上机时间」「下一计划占用」按已锁定任务时窗还原。

        排产只在织轴上写 current_machine_id / current_batch_id / expected_off_machine_at，
        上机时刻和后续计划不单独存列，读时从任务表聚合，避免多一个会写不一致的第二状态源。
        """

        beam_ids = [row.id for row in rows if row.id]
        if not beam_ids:
            return {}
        # 迁移后任务表里绝大多数行是历次重排留下的非 LOCKED 任务。原先两个分支都从整表开始：
        # 第二分支先对每条任务展开 beam_ids 再过滤，等于把全表 jsonb 展开一遍（实测 72 秒）。
        # 现在两个分支各自走自己的索引：单轴列走 (tenant_id, lock_state, beam_id)，
        # 多轴列走 (tenant_id, lock_state) 前缀，展开只发生在 LOCKED 任务这一小部分行上。
        # 故意不加 MATERIALIZED：物化会把两路都压成一次全量 LOCKED 扫描，
        # 让单轴那条本可以用 beam_id 索引探针的路径也跟着读满整段。
        windows = (
            await session.execute(
                text(
                    """
                    WITH locked AS (
                        SELECT t.beam_id, t.beam_ids, t.batch_id, t.start_at, t.end_at
                        FROM public.xinlan_schedule_task t
                        WHERE t.tenant_id = :tenant_id
                          AND t.lock_state = 'LOCKED'
                    ),
                    spans AS (
                        SELECT locked.beam_id, locked.batch_id, locked.start_at, locked.end_at
                        FROM locked
                        WHERE locked.beam_id = ANY(:ids)
                        UNION
                        -- 一次锁定多根轴时，第二根及以后只写在 beam_ids 里，台账也要认。
                        -- 主轴同时出现在 beam_id 和 beam_ids 里，UNION 去重后一根轴只剩一条记录，
                        -- 否则当前占用的那根轴会把自己的另一份记录当成「下一计划」。
                        SELECT expanded.beam_id, array_rows.batch_id, array_rows.start_at, array_rows.end_at
                        FROM (
                        SELECT locked.batch_id, locked.start_at, locked.end_at, locked.beam_ids
                            FROM locked
                            WHERE jsonb_typeof(locked.beam_ids) = 'array'
                              AND locked.beam_ids <> '[]'::jsonb
                          -- 必须先按当前请求的织轴 ID 过滤，再展开 JSON 数组；
                          -- 否则 1.4 万根织轴的详情请求会先展开全部历史锁定任务。
                          AND locked.beam_ids ?| CAST(:beam_text_ids AS text[])
                        ) array_rows
                        CROSS JOIN LATERAL jsonb_array_elements_text(array_rows.beam_ids) AS elem(value)
                        CROSS JOIN LATERAL (SELECT elem.value::bigint AS beam_id) expanded
                        WHERE expanded.beam_id = ANY(:ids)
                    )
                    SELECT s.beam_id, s.batch_id, b.batch_no, po.production_order_no,
                           MIN(s.start_at) AS start_at, MAX(s.end_at) AS end_at
                    FROM spans s
                    LEFT JOIN public.xinlan_production_batch b
                      ON b.tenant_id = :tenant_id AND b.id = s.batch_id
                    LEFT JOIN public.xinlan_production_order po
                      ON po.tenant_id = :tenant_id AND po.id = b.production_order_id
                    GROUP BY s.beam_id, s.batch_id, b.batch_no, po.production_order_no
                    ORDER BY s.beam_id, start_at
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "ids": list(set(beam_ids)),
                    "beam_text_ids": [str(value) for value in set(beam_ids)],
                },
            )
        ).mappings().all()
        grouped: dict[int, list] = {}
        for item in windows:
            grouped.setdefault(int(item["beam_id"]), []).append(item)

        now = datetime.now(timezone.utc)
        usage: dict[int, dict] = {}
        for row in rows:
            spans = grouped.get(row.id) or []
            current = next(
                (span for span in spans if row.current_batch_id and span["batch_id"] == row.current_batch_id),
                None,
            )
            upcoming = next(
                (span for span in spans if span is not current and span["start_at"] and span["start_at"] > now),
                None,
            )
            usage[row.id] = {
                "current_on_machine_at": current["start_at"] if current else None,
                "next_batch_no": upcoming["batch_no"] if upcoming else None,
                "next_order_no": upcoming["production_order_no"] if upcoming else None,
                "next_start_at": upcoming["start_at"] if upcoming else None,
                "next_release_at": upcoming["end_at"] if upcoming else None,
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
        # 手工构造 ResourceQuery 时 view 可能是 FastAPI 的 Query 标记对象（不是字符串），
        # 只有真正的 "slim" 字符串才走投影，其余一律全量。
        view = query.view if isinstance(query.view, str) else ""
        if view.strip().lower() == "slim":
            return [{key: item[key] for key in BEAM_SLIM_FIELDS} for item in result]
        return result

    @classmethod
    async def beam_forecast(cls, session: AsyncSession, tenant_id: str) -> dict:
        """织轴需求预测：按系统设置「资源与预警」的配比、预测窗口与最低可用阈值核对织轴配置。

        配比与最低可用阈值都按织轴台账总轴数判断（页面口径：「台账总轴数低于阈值才提醒」）；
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
                            WHERE t.tenant_id = :tenant_id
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
            ratio_ok = total >= expected_beams
            checks.append({
                "key": "ratio",
                "state": "ok" if ratio_ok else "bad",
                "label": "织机与织轴配比",
                "main": (
                    f"织机 {machine_count} 台 × 配比 {machine_ratio:g} ≈ 应配 {expected_beams} 根，"
                    f"台账现有 {total} 根"
                    + ("，配置充足。" if ratio_ok else f"，缺 {expected_beams - total} 根，建议补充织轴或调整配比。")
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
            threshold_ok = total >= min_available
            checks.append({
                "key": "threshold",
                "state": "ok" if threshold_ok else "bad",
                "label": "织轴最低可用阈值",
                "main": (
                    f"台账 {total} 根"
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

        return {
            "total": total,
            "available": available,
            "occupied": occupied,
            "machine_count": machine_count,
            "machine_ratio": machine_ratio,
            "expected_beams": expected_beams,
            "forecast_days": forecast_days,
            "min_available": min_available,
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
        return {
            "week_start": start_date.isoformat(),
            "week_end": (start_at + timedelta(days=6)).date().isoformat(),
            "held_total": held_total,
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
                    "machine_code": row["machine_code"],
                }
                for row in rows
            ],
        }

    @classmethod
    async def save_beam(cls, session: AsyncSession, tenant_id: str, data: BeamCreate | BeamUpdate, row_id: int | None = None) -> dict | None:
        row = None if row_id is None else await session.scalar(select(BeamModel).where(BeamModel.id == row_id, BeamModel.tenant_id == tenant_id))
        if row_id is not None and row is None:
            return None
        if row is None:
            now = datetime.now(timezone.utc)
            row = BeamModel(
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
        machines, batches, orders = await cls._beam_usage_labels(session, tenant_id, [row])
        usage = await cls._beam_schedule_usage(session, tenant_id, [row])
        return cls._beam_out(
            row,
            workshop,
            machines.get(row.current_machine_id),
            batches.get(row.current_batch_id),
            orders.get(row.current_batch_id),
            usage.get(row.id),
        )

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
    async def _comb_mounted_qty(session: AsyncSession, tenant_id: str) -> dict[str, float]:
        """台账「当前在机」把数：ERP 钢筘档案与数采接口都没有在机数量，
        唯一有依据的来源是正式排产锁定时形成的 COMB 预占（HELD 且任务 LOCKED）。
        """

        rows = (
            await session.execute(
                text(
                    """
                    SELECT r.resource_code,
                           COALESCE(SUM(GREATEST(COALESCE(r.reserved_qty, 1), 1)), 0) AS qty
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
        return {str(code): float(qty) for code, qty in rows}

    @staticmethod
    def _comb_out(
        row: CombModel,
        workshop: WorkshopModel | None = None,
        ends_per_dent: list[float] | None = None,
        mounted_qty: float | None = None,
    ) -> dict:
        dents = sorted(ends_per_dent or [])
        return {"id": row.id, "comb_code": row.comb_code, "comb_no": row.comb_no, "specification": row.specification, "width": row.width, "inventory_qty": float(row.inventory_qty) if row.inventory_qty is not None else 0.0, "in_machine_qty": float(row.in_machine_qty) if row.in_machine_qty is not None else 0.0, "mounted_qty": float(mounted_qty if mounted_qty is not None else (row.in_machine_qty or 0)), "workshop_id": row.workshop_id, "workshop_name": workshop.workshop_name if workshop else None, "location_code": row.location_code, "status": row.status, "created_time": row.created_time, "updated_time": row.updated_time, "ends_per_dent": dents[0] if len(dents) == 1 else None, "ends_per_dent_options": dents}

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
        mounted = await cls._comb_mounted_qty(session, tenant_id)
        return [
            cls._comb_out(
                row,
                workshop,
                dents.get(_comb_no_key(row.comb_no), []),
                mounted.get(" ".join((row.specification or "").replace("/", "·").split()).replace(" ", ""), 0.0),
            )
            for row, workshop in rows
        ]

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
        mounted = await cls._comb_mounted_qty(session, tenant_id)
        spec_key = " ".join((row.specification or "").replace("/", "·").split()).replace(" ", "")
        return cls._comb_out(row, workshop, mounted_qty=mounted.get(spec_key, 0.0))

    @staticmethod
    async def delete_comb(session: AsyncSession, tenant_id: str, row_id: int) -> bool:
        row = await session.scalar(select(CombModel).where(CombModel.id == row_id, CombModel.tenant_id == tenant_id))
        if row is None:
            return False
        await session.delete(row)
        return True

    @staticmethod
    async def beam_meters_baseline(session: AsyncSession, tenant_id: str) -> dict:
        """查询织轴单轴米数基准表，供前端按「同规格 → 同轴类 → 全厂」倒算本次轴数。"""
        return await beam_meters_statistics(session, tenant_id)


# 单轴米数样本区间：真实织轴 460–3,320 米。上界用于剔除历史种子/异常大轴
# （7,950–23,950 米，共 10 根），它们会把小样本规格组的中位数整体抬高。
BEAM_METERS_SAMPLE_MIN = 1
BEAM_METERS_SAMPLE_MAX = 6000


def _beam_meters_quantile(values: list[float], ratio: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * ratio
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    if lower == upper:
        return round(ordered[lower], 1)
    return round(ordered[lower] * (upper - position) + ordered[upper] * (position - lower), 1)


async def beam_meters_statistics(session: AsyncSession, tenant_id: str) -> dict:
    """织轴单轴米数三级基准（全厂 / 按轴类 / 按轴类+规格），一律取中位数。

    数据源 public.xinlan_beam.capacity，即 ERP X_ZHIZAOZHIZHOUGUANLI.LENGTH 的逐轴米数。
    取中位数而不是均值：样本里混有异常大轴时中位数不受影响（全厂均值 2,397 米 vs 中位 2,450 米）。
    """
    # 同一排产事务内织轴需求会被 readiness、确认和资源校验重复计算。
    # capacity/beam_type/specification 在该事务内不会被这些流程修改，复用结果
    # 不改变业务口径，只避免重复扫描整张织轴台账。
    session_info = getattr(session, "info", None)
    statistics_cache = (
        session_info.setdefault("xinlan_beam_meters_statistics", {})
        if isinstance(session_info, dict)
        else {}
    )
    cached = statistics_cache.get(str(tenant_id))
    if cached is not None:
        return cached

    rows = (
        await session.execute(
            text(
                """
                SELECT beam_type, specification, capacity
                FROM public.xinlan_beam
                WHERE tenant_id = :tenant_id
                  AND capacity IS NOT NULL
                  AND capacity >= :min_meters
                  AND capacity < :max_meters
                """
            ),
            {
                "tenant_id": tenant_id,
                "min_meters": BEAM_METERS_SAMPLE_MIN,
                "max_meters": BEAM_METERS_SAMPLE_MAX,
            },
        )
    ).mappings().all()

    def summarize(values: list[float]) -> dict:
        return {
            "meters": _beam_meters_quantile(values, 0.5),
            "sample_count": len(values),
            "p10": _beam_meters_quantile(values, 0.1),
            "p90": _beam_meters_quantile(values, 0.9),
        }

    plant: list[float] = []
    by_type: dict[str, list[float]] = {}
    by_spec: dict[tuple[str, str], list[float]] = {}
    for row in rows:
        meters = float(row["capacity"])
        beam_type = str(row["beam_type"] or "").strip()
        spec = str(row["specification"] or "").strip()
        plant.append(meters)
        if beam_type:
            by_type.setdefault(beam_type, []).append(meters)
        if beam_type and spec:
            by_spec.setdefault((beam_type, spec), []).append(meters)

    result = {
        "sample_rule": (
            f"public.xinlan_beam.capacity ∈ [{BEAM_METERS_SAMPLE_MIN}, {BEAM_METERS_SAMPLE_MAX}) 米，"
            "取中位数（已剔除 ≥6,000 米的异常大轴/历史种子行）"
        ),
        "source": "public.xinlan_beam.capacity ← ERP X_ZHIZAOZHIZHOUGUANLI.LENGTH（逐轴米数）",
        "computed_at": datetime.now(timezone.utc).isoformat(),
        "plant": summarize(plant),
        "types": [
            {"beam_type": key, **summarize(values)} for key, values in sorted(by_type.items())
        ],
        "specs": [
            {"beam_type": key[0], "specification": key[1], **summarize(values)}
            for key, values in sorted(by_spec.items())
        ],
    }
    statistics_cache[str(tenant_id)] = result
    return result


# 协议 §10.2 的织轴生命周期有七态（空轴/染色中/满轴/上织机中/使用中/了机待周转/外协占用），
# 但台账里的 status 实际只有三个来源值：ERP「已入库/已出库」映射出的 AVAILABLE/OCCUPIED
# （见 15_clean_resource_master.sql），加上排产锁定时写的 MOUNTING。协议 §10.5 又明确
# 「当前使用中的织轴可基于预计了机时间参与未来排产，预计了机后还需经过周转缓冲才重新可用」
# ——所以候选池不能按状态枚举一票否决，否则台账里只要没有 AVAILABLE 就恒报「织轴不足」。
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


def beam_available_in_window(
    status: object,
    expected_off_machine_at: datetime | None,
    buffer_minutes: object,
    task_start_at: datetime | None,
) -> bool:
    """织轴能否用于目标时窗：本身空闲，或按协议 §10.5 能在任务开始前完成周转释放。"""
    if str(status or "").strip() in BEAM_FREE_STATUS:
        return True
    if expected_off_machine_at is None or task_start_at is None:
        return False
    try:
        minutes = max(0, int(buffer_minutes or 0))
    except (TypeError, ValueError):
        minutes = 0
    return expected_off_machine_at + timedelta(minutes=minutes) <= task_start_at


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
            for item in re.split(r"[,，、\[\]\"]+", compatible_machine_types)
            if item.strip() and item.strip() != "null"
        }
    else:
        allowed = set()
    if not allowed:
        return True
    targets = {str(value).strip() for value in (machine_code, machine_model) if str(value or "").strip()}
    return bool(targets & allowed)


def pick_beam_meters(baseline: dict, beam_type: str | None, beam_spec: str | None) -> dict:
    """按「同轴类+同规格 → 同轴类 → 全厂」三级择优取单轴米数。

    三级都取不到样本时返回 meters=None，由调用方按「数据缺失」提示处理，不得编造需求量。
    """
    wanted_type = str(beam_type or "").strip()
    wanted_spec = str(beam_spec or "").strip()
    candidates = (
        (
            "SPEC",
            "同轴类+同规格",
            next(
                (
                    row
                    for row in baseline.get("specs", [])
                    if row["beam_type"] == wanted_type and row["specification"] == wanted_spec
                ),
                None,
            ),
        ),
        (
            "TYPE",
            "同轴类",
            next(
                (row for row in baseline.get("types", []) if row["beam_type"] == wanted_type),
                None,
            ),
        ),
        ("PLANT", "全厂", baseline.get("plant")),
    )
    for level, level_label, row in candidates:
        if row and row.get("meters"):
            return {
                "meters": float(row["meters"]),
                "level": level,
                "level_label": level_label,
                "sample_count": int(row.get("sample_count") or 0),
                "p10": row.get("p10"),
                "p90": row.get("p90"),
                "beam_type": wanted_type or None,
                "beam_spec": wanted_spec or None,
            }
    return {
        "meters": None,
        "level": None,
        "level_label": "无样本",
        "sample_count": 0,
        "p10": None,
        "p90": None,
        "beam_type": wanted_type or None,
        "beam_spec": wanted_spec or None,
    }
