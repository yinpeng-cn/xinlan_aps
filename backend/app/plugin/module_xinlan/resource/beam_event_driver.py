"""织轴生命周期双源驱动（协议 §10.2/§10.5，2026-11-11 拍板口径）。

- Oracle 端点凭据：stg.v_beam_oracle_event_candidates（出库→DYE_STARTED、上机→MOUNT_STARTED、
  了机→OFF_MACHINE、入库→TURNOVER_COMPLETED 候选）。入库只是实际释放凭据，
  置空轴必须等「入库时刻＋周转缓冲（系统设置 beam_turnaround_hours）」走完才发事件。
- APS 时间轴补中间态：CONFIRMED 方案的染色任务 end→DYE_COMPLETED、
  织造任务 start→（FULL 时先补 MOUNT_STARTED 再）WEAVE_STARTED。
所有事件都走 apply_beam_event 现成通道：幂等、乱序保护、周期校验、HELD 收敛全部复用。
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from app.utils.system_param_util import get_json_param

from .beam_lifecycle import apply_beam_event
from .schema import BeamLifecycleEvent
from .service import beam_turnover_buffer_minutes

TIMELINE_SOURCE = "APS_TIMELINE"


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


async def _oracle_candidates(session, tenant_id):
    sql = text(
        """
        SELECT c.beam_id, c.cycle_id, c.source_system, c.source_event_id,
               c.event_type, c.occurred_at, c.batch_id, c.machine_id,
               b.actual_off_machine_at, b.cycle_started_at
        FROM stg.v_beam_oracle_event_candidates c
        JOIN public.xinlan_beam b ON b.tenant_id = c.tenant_id AND b.id = c.beam_id
        WHERE c.tenant_id = :tenant AND c.blocking_reason IS NULL
          AND NOT EXISTS (
              SELECT 1 FROM public.xinlan_beam_lifecycle_event e
              WHERE e.tenant_id = c.tenant_id AND e.source_system = c.source_system
                AND e.source_event_id = c.source_event_id)
        ORDER BY c.occurred_at, c.beam_id
        """
    )
    try:
        # 060 视图尚未安装的库（如全新环境）：跳过 Oracle 源，时间轴照常。
        # savepoint 保证失败后外层事务仍可用。
        async with session.begin_nested():
            return (await session.execute(sql, {"tenant": tenant_id})).mappings().all()
    except Exception as error:
        if "v_beam_oracle_event_candidates" not in str(error):
            raise
        return []


async def _timeline_candidates(session, tenant_id, now):
    """已确认方案里越界的染色/织造任务窗，对仍在 DYEING/FULL/MOUNTING 的轴补中间态事件。"""
    return (
        await session.execute(
            text(
                """
                SELECT t.id AS task_id, t.start_at, t.end_at, op.operation_name,
                       b.id AS beam_id, b.status AS beam_status, b.occupancy_cycle_id AS cycle_id
                FROM public.xinlan_schedule_task t
                JOIN public.xinlan_schedule_plan p
                  ON p.id = t.plan_id AND p.tenant_id = t.tenant_id AND p.status = 'CONFIRMED'
                JOIN public.xinlan_process_operation po ON po.id = t.process_operation_id
                JOIN public.xinlan_operation op ON op.id = po.operation_id AND op.tenant_id = po.tenant_id
                JOIN LATERAL jsonb_array_elements_text(
                       coalesce(NULLIF(t.beam_ids,'[]'::jsonb), jsonb_build_array(t.beam_id::text))
                     ) AS beam_ref ON true
                JOIN public.xinlan_beam b
                  ON b.tenant_id = t.tenant_id AND b.id = NULLIF(beam_ref,'')::bigint
                WHERE t.tenant_id = :tenant AND upper(coalesce(t.status,'')) <> 'CANCELLED'
                  AND b.occupancy_cycle_id IS NOT NULL
                  AND (
                        (op.operation_name LIKE '%染%' AND t.end_at <= :now AND b.status = 'DYEING')
                     OR (op.operation_name LIKE '%织%' AND t.start_at <= :now
                         AND b.status IN ('FULL','MOUNTING'))
                     OR (op.operation_name LIKE '%织%' AND t.end_at <= :now AND b.status = 'OCCUPIED')
                  )
                ORDER BY t.start_at, b.id
                """
            ),
            {"tenant": tenant_id, "now": now},
        )
    ).mappings().all()


async def _turnover_fallbacks(session, tenant_id, now, buffer_minutes):
    """台账没有入库凭据时退回协议 §10.5：实际了机时刻 + 周转缓冲到点即可置空轴。"""
    has_view = bool(await session.scalar(text("SELECT to_regclass('stg.v_beam_oracle_event_candidates') IS NOT NULL")))
    ledger_priority = (
        """
          AND NOT EXISTS (
              SELECT 1 FROM stg.v_beam_oracle_event_candidates c
              WHERE c.tenant_id = b.tenant_id AND c.beam_id = b.id
                AND c.event_type = 'TURNOVER_COMPLETED'
                AND c.occurred_at >= coalesce(b.cycle_started_at, to_timestamp(0))
                AND c.occurred_at <= :now)
        """
        if has_view else ""
    )
    return (
        await session.execute(
            text(
                f"""
                SELECT b.id AS beam_id, b.occupancy_cycle_id AS cycle_id, b.actual_off_machine_at
                FROM public.xinlan_beam b
                WHERE b.tenant_id = :tenant AND b.status = 'TURNAROUND'
                  AND b.occupancy_cycle_id IS NOT NULL
                  AND b.actual_off_machine_at IS NOT NULL
                  AND b.actual_off_machine_at + make_interval(mins => :buffer) <= :now
                  {ledger_priority}
                ORDER BY b.actual_off_machine_at, b.id
                """
            ),
            {"tenant": tenant_id, "buffer": buffer_minutes, "now": now},
        )
    ).mappings().all()


async def sync_beam_lifecycle(session, tenant_id: str = "1", *, dry_run: bool = False):
    now = datetime.now(timezone.utc)
    rules = (await get_json_param("xinlan_operational_rules", session, tenant_id=tenant_id)).get("resource", {})
    buffer_minutes = beam_turnover_buffer_minutes(rules.get("beam_turnaround_hours"), None)
    emitted, skipped, warnings = [], [], []

    async def emit(beam_id, event):
        record = {"beam_id": beam_id, "event_type": event.event_type,
                  "source_event_id": event.source_event_id, "occurred_at": event.occurred_at}
        if dry_run:
            emitted.append(record)
            return
        try:
            async with session.begin_nested():
                await apply_beam_event(session, tenant_id, beam_id, event, None, buffer_minutes)
            emitted.append(record)
        except ValueError as error:
            skipped.append(dict(record, reason=str(error)))
        except Exception as error:
            warnings.append(dict(record, reason=f"{type(error).__name__}: {error}"))

    for row in await _oracle_candidates(session, tenant_id):
        occurred = _aware(row["occurred_at"])
        if row["event_type"] == "TURNOVER_COMPLETED":
            # 冲突口径：释放不得早于实际了机/本周期起点；入库与了机谁晚以谁为锚。
            anchors = [occurred] + [
                _aware(value)
                for value in (row["actual_off_machine_at"], row["cycle_started_at"])
                if value is not None
            ]
            occurred = max(anchors) + timedelta(minutes=buffer_minutes)
            if occurred > now:
                skipped.append({"beam_id": row["beam_id"], "event_type": "TURNOVER_COMPLETED",
                                "source_event_id": row["source_event_id"],
                                "reason": f"周转缓冲未完成（锚点+{buffer_minutes}分钟）"})
                continue
        cycle_id = row["cycle_id"] or f"AUTO:{row['source_event_id']}"
        await emit(row["beam_id"], BeamLifecycleEvent(
            event_type=row["event_type"], source_system=row["source_system"],
            source_event_id=row["source_event_id"], cycle_id=cycle_id,
            occurred_at=occurred, batch_id=row["batch_id"], machine_id=row["machine_id"]))

    for row in await _timeline_candidates(session, tenant_id, now):
        status = row["beam_status"]
        if row["operation_name"] and "染" in row["operation_name"]:
            await emit(row["beam_id"], BeamLifecycleEvent(
                event_type="DYE_COMPLETED", source_system=TIMELINE_SOURCE,
                source_event_id=f"DYE_COMPLETED:{row['task_id']}:{row['beam_id']}",
                cycle_id=row["cycle_id"], occurred_at=_aware(row["end_at"])))
        elif status == "OCCUPIED" and _aware(row["end_at"]) <= now:
            # 工艺卡「已了机」在现网只有 2018 年一条历史行，实际靠时间轴收口。
            await emit(row["beam_id"], BeamLifecycleEvent(
                event_type="OFF_MACHINE", source_system=TIMELINE_SOURCE,
                source_event_id=f"OFF_MACHINE:{row['task_id']}:{row['beam_id']}",
                cycle_id=row["cycle_id"], occurred_at=_aware(row["end_at"])))
        elif status == "FULL":
            # 织造已开工但 Oracle 没给上机证据：按时间轴补 满轴→上织机中→使用中。
            await emit(row["beam_id"], BeamLifecycleEvent(
                event_type="MOUNT_STARTED", source_system=TIMELINE_SOURCE,
                source_event_id=f"MOUNT_STARTED:{row['task_id']}:{row['beam_id']}",
                cycle_id=row["cycle_id"], occurred_at=_aware(row["start_at"])))
            await emit(row["beam_id"], BeamLifecycleEvent(
                event_type="WEAVE_STARTED", source_system=TIMELINE_SOURCE,
                source_event_id=f"WEAVE_STARTED:{row['task_id']}:{row['beam_id']}",
                cycle_id=row["cycle_id"], occurred_at=_aware(row["start_at"])))
        elif status == "MOUNTING":
            await emit(row["beam_id"], BeamLifecycleEvent(
                event_type="WEAVE_STARTED", source_system=TIMELINE_SOURCE,
                source_event_id=f"WEAVE_STARTED:{row['task_id']}:{row['beam_id']}",
                cycle_id=row["cycle_id"], occurred_at=_aware(row["start_at"])))

    for row in await _turnover_fallbacks(session, tenant_id, now, buffer_minutes):
        await emit(row["beam_id"], BeamLifecycleEvent(
            event_type="TURNOVER_COMPLETED", source_system=TIMELINE_SOURCE,
            source_event_id=f"TURNOVER:{row['cycle_id']}:{_aware(row['actual_off_machine_at']).isoformat()}",
            cycle_id=row["cycle_id"],
            occurred_at=_aware(row["actual_off_machine_at"]) + timedelta(minutes=buffer_minutes)))

    return {"buffer_minutes": buffer_minutes, "emitted": emitted, "skipped": skipped, "warnings": warnings}


async def beam_lifecycle_job():
    """定时任务入口：5 分钟一轮，先 Oracle 凭据后时间轴，单轮内直接提交。"""
    from app.core.database import async_db_session
    from app.core.logger import log

    async with async_db_session() as session:
        result = await sync_beam_lifecycle(session, "1")
        await session.commit()
    log.info(
        f"🧵 织轴生命周期同步：buffer={result['buffer_minutes']}分钟 "
        f"emitted={len(result['emitted'])} skipped={len(result['skipped'])} warnings={len(result['warnings'])}"
    )
    return result
