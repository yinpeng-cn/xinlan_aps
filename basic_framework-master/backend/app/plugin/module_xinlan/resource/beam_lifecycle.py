"""Actual event lifecycle, deliberately independent from planned reservation state."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from sqlalchemy import text

TRANSITIONS = {
    "DYE_STARTED": ("AVAILABLE", "DYEING"),
    "DYE_COMPLETED": ("DYEING", "FULL"),
    "MOUNT_STARTED": ("FULL", "MOUNTING"),
    "WEAVE_STARTED": ("MOUNTING", "OCCUPIED"),
    "OFF_MACHINE": ("OCCUPIED", "TURNAROUND"),
    "TURNOVER_COMPLETED": ("TURNAROUND", "AVAILABLE"),
}

def utc(value):
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("实际事件/释放时间必须包含时区")
    return value.astimezone(timezone.utc)

def beam_release_result(status, expected_off_machine_at=None, buffer_minutes=0, task_start_at=None,
                        *, actual_off_machine_at=None, expected_return_at=None, actual_return_at=None,
                        outsourced=False, cycle_started_at=None, current_cycle_id=None, event_cycle_id=None, now=None):
    start = utc(task_start_at)
    cycle_start = utc(cycle_started_at)
    status = str(status or "").strip().upper()
    try:
        buffer = max(0, int(buffer_minutes or 0))
    except (ValueError, TypeError):
        buffer = 0
    def current(value, actual=False):
        v = utc(value)
        if actual and current_cycle_id and event_cycle_id != current_cycle_id:
            return None
        return v if v is not None and (cycle_start is None or v >= cycle_start) else None
    planned = current(expected_return_at if outsourced else expected_off_machine_at)
    actual = current(actual_return_at if outsourced else actual_off_machine_at, True)
    release = actual or planned
    source = ("ACTUAL_RETURN" if outsourced else "ACTUAL_OFF") if actual else (("EXPECTED_RETURN" if outsourced else "EXPECTED_OFF") if planned else None)
    # Maintenance/scrap cannot be made available by a timestamp.
    blocked = status in ("MAINTENANCE", "SCRAPPED", "UNKNOWN")
    free = status in ("AVAILABLE", "READY", "空闲", "可用") and not outsourced
    available_at = release + timedelta(minutes=buffer) if release else None
    # An overdue estimate is not evidence that a physically occupied beam was released.
    overdue = bool(not free and not actual and planned and planned < utc(now or datetime.now(timezone.utc)))
    available = not blocked and not overdue and (free or bool(available_at and start and available_at <= start))
    return {"available": available, "occupancy_type": "OUTSOURCED" if outsourced else "INTERNAL",
            "planned_release_at": planned, "actual_release_at": actual, "release_source": source,
            "available_at": available_at, "buffer_minutes": buffer,
            "reason": None if available else ("RESOURCE_DISABLED" if blocked else "OVERDUE_RELEASE_UNVERIFIED" if overdue else
                       "MISSING_EXPECTED_RETURN" if outsourced and not release else
                       "MISSING_RELEASE_EVENT" if not release else "TURNOVER_NOT_FINISHED")}

def validate_transition(beam, event, now=None):
    now = utc(now or datetime.now(timezone.utc))
    at = utc(event["occurred_at"])
    if at > now:
        raise ValueError("不能用未来时间声明实际事件")
    kind = event["event_type"]
    if kind not in TRANSITIONS and kind not in ("RETURNED", "EXPECTED_RETURN_UPDATED", "EXPECTED_OFF_UPDATED", "EMPTY_VERIFIED"):
        raise ValueError("不支持的织轴事件")
    cycle = beam.get("occupancy_cycle_id")
    if kind == "EMPTY_VERIFIED":
        if cycle or beam["status"] not in ("UNKNOWN", "AVAILABLE"):
            raise ValueError("空轴初验仅适用于未建立占用周期的新轴/待核验轴")
        return "AVAILABLE"
    if kind != "DYE_STARTED" and (not cycle or cycle != event["cycle_id"]):
        raise ValueError("事件不属于当前织轴占用周期")
    previous = utc(beam.get("last_lifecycle_event_at") if kind in ("EXPECTED_RETURN_UPDATED", "EXPECTED_OFF_UPDATED") else beam.get("last_actual_event_at"))
    if previous and at < previous:
        raise ValueError("乱序事件不能覆盖较新的实际状态")
    if kind in TRANSITIONS:
        before, after = TRANSITIONS[kind]
        if beam["status"] != before:
            raise ValueError(f"非法状态转换：{beam['status']} -> {after}")
        if kind == "DYE_STARTED" and cycle == event["cycle_id"]:
            raise ValueError("新占用必须使用新的周期标识")
        if kind == "TURNOVER_COMPLETED":
            if beam.get('_registered_turnaround') and not beam.get('actual_off_machine_at') and not beam.get('actual_return_at'):
                # The observed initial state has no historical off-machine time.
                # Conservatively start the turnover buffer at registration.
                if at < utc(beam['cycle_started_at']) + timedelta(minutes=event.get('effective_buffer_minutes', beam.get('turnover_buffer_minutes', 0))):
                    raise ValueError('初始了机待周转登记后的周转缓冲尚未完成')
                return after
            released = beam_release_result(beam["status"], beam.get("expected_off_machine_at"),
                event.get("effective_buffer_minutes", beam.get("turnover_buffer_minutes", 0)), at,
                actual_off_machine_at=beam.get("actual_off_machine_at"),
                actual_return_at=beam.get("actual_return_at"),
                outsourced=beam.get("occupancy_is_outsourced", False), cycle_started_at=beam.get("cycle_started_at"),
                current_cycle_id=cycle, event_cycle_id=beam.get("actual_event_cycle_id"))
            # Physical empty requires an actual release, never just an expected date.
            if not released["actual_release_at"] or not released["available"]:
                raise ValueError("实际了机/返厂及周转缓冲尚未完成")
        return after
    if kind == "RETURNED" and (not beam.get("occupancy_is_outsourced") or beam["status"] != "TURNAROUND"):
        raise ValueError("返厂事件必须属于当前外协了机待周转周期")
    return beam["status"]

async def apply_beam_event(session, tenant_id, beam_id, data, operator_id, configured_buffer_minutes=None):
    event = data.model_dump()
    for field in ("occurred_at", "expected_off_machine_at", "expected_return_at"):
        if event.get(field) is not None:
            event[field] = utc(event[field])
    # Beam row serializes same-beam transitions; source key advisory lock serializes cross-beam replays.
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
        {"key": f"beam-event:{tenant_id}:{event['source_system']}:{event['source_event_id']}"})
    beam = (await session.execute(text("SELECT * FROM public.xinlan_beam WHERE tenant_id=:tenant AND id=:id FOR UPDATE"),
        {"tenant":tenant_id,"id":beam_id})).mappings().first()
    if not beam:
        raise ValueError("织轴不存在或不属于当前租户")
    event_payload = json.dumps(dict(event, beam_id=beam_id), ensure_ascii=False, sort_keys=True, default=str)
    digest = hashlib.sha256(event_payload.encode()).hexdigest()
    previous = (await session.execute(text("SELECT id,payload_hash,result FROM public.xinlan_beam_lifecycle_event WHERE tenant_id=:tenant AND source_system=:source AND source_event_id=:eid"),
        {"tenant":tenant_id,"source":event["source_system"],"eid":event["source_event_id"]})).mappings().first()
    if previous:
        if previous["payload_hash"] != digest:
            raise ValueError("同一源事件ID内容冲突")
        return dict(previous["result"], replayed=True)
    beam = dict(beam)
    if event['event_type'] == 'TURNOVER_COMPLETED' and beam['status'] == 'TURNAROUND':
        beam['_registered_turnaround'] = bool(await session.scalar(text("""SELECT 1 FROM public.xinlan_beam_lifecycle_event
          WHERE tenant_id=:tenant AND beam_id=:beam AND cycle_id=:cycle
            AND source_system='APS_BEAM_CREATE' AND event_type='INITIAL_REGISTERED'
            AND payload->>'status'='TURNAROUND' LIMIT 1"""),
          {'tenant':tenant_id,'beam':beam_id,'cycle':beam.get('occupancy_cycle_id')}))
    event["effective_buffer_minutes"] = configured_buffer_minutes if configured_buffer_minutes is not None else beam.get("turnover_buffer_minutes",0)
    after = validate_transition(beam,event)
    kind = event["event_type"]
    changes = {"status":after, "updated_id":operator_id,
               "last_lifecycle_event_at":max(utc(event["occurred_at"]), utc(beam.get("last_lifecycle_event_at")) or utc(event["occurred_at"]))}
    if kind == "DYE_STARTED":
        # Start a new physical cycle only on actual dye start, never on formal locking.
        used = await session.scalar(text("SELECT 1 FROM public.xinlan_beam_lifecycle_event WHERE tenant_id=:tenant AND beam_id=:id AND cycle_id=:cycle AND event_type='DYE_STARTED' LIMIT 1"),
            {"tenant":tenant_id,"id":beam_id,"cycle":event["cycle_id"]})
        if used:
            raise ValueError("占用周期标识已经使用，不能复用旧周期")
        changes.update(occupancy_cycle_id=event["cycle_id"],cycle_started_at=event["occurred_at"],
                       occupancy_is_outsourced=event["outsourced"], actual_off_machine_at=None,
                       actual_return_at=None,expected_off_machine_at=event.get("expected_off_machine_at"),
                       expected_return_at=event.get("expected_return_at"),actual_event_cycle_id=None,
                       current_batch_id=event.get("batch_id"),current_machine_id=event.get("machine_id"))
    if kind in ("EXPECTED_RETURN_UPDATED", "EXPECTED_OFF_UPDATED"):
        field = "expected_return_at" if kind == "EXPECTED_RETURN_UPDATED" else "expected_off_machine_at"
        if event.get(field) is None:
            raise ValueError("预计时间不能为空")
        if utc(event[field]) < utc(beam.get("cycle_started_at")):
            raise ValueError("预计释放时间早于当前周期")
        changes[field] = event[field]
    else:
        changes["last_actual_event_at"] = event["occurred_at"]
    if kind == "OFF_MACHINE":
        changes.update(actual_off_machine_at=event["occurred_at"],actual_event_cycle_id=event["cycle_id"],current_machine_id=None)
    if kind == "RETURNED":
        changes.update(actual_return_at=event["occurred_at"],actual_event_cycle_id=event["cycle_id"])
    if kind == "TURNOVER_COMPLETED":
        changes.update(current_batch_id=None,current_machine_id=None)
    if kind in ("MOUNT_STARTED","WEAVE_STARTED") and event.get("machine_id"):
        changes["current_machine_id"] = event["machine_id"]
    # Verify referenced facts are in the authenticated tenant.
    for field, table in (("batch_id","xinlan_production_batch"),("machine_id","xinlan_machine")):
        if event.get(field) and not await session.scalar(text(f"SELECT 1 FROM public.{table} WHERE tenant_id=:tenant AND id=:id"), {"tenant":tenant_id,"id":event[field]}):
            raise ValueError("事件关联批次/设备不存在或跨租户")
    if event.get('machine_id') and kind in ('DYE_STARTED','MOUNT_STARTED','WEAVE_STARTED'):
        machine_workshop = await session.scalar(text('SELECT workshop_id FROM public.xinlan_machine WHERE tenant_id=:tenant AND id=:id'),
            {'tenant':tenant_id,'id':event['machine_id']})
        if machine_workshop is not None:
            changes['current_workshop_id'] = machine_workshop
    assignments = ",".join(f"{k}=:{k}" for k in changes)
    await session.execute(text(f"UPDATE public.xinlan_beam SET {assignments},updated_time=now(),version=coalesce(version,0)+1 WHERE tenant_id=:tenant AND id=:id"),dict(changes,tenant=tenant_id,id=beam_id))
    # Late actual events expose affected formal reservations; never release/move them.
    conflicts=[]
    merged=dict(beam,**changes)
    if kind in ("OFF_MACHINE","RETURNED","EXPECTED_RETURN_UPDATED","EXPECTED_OFF_UPDATED"):
        release=beam_release_result(after,merged.get("expected_off_machine_at"),event["effective_buffer_minutes"],
            actual_off_machine_at=merged.get("actual_off_machine_at"), expected_return_at=merged.get("expected_return_at"),
            actual_return_at=merged.get("actual_return_at"), outsourced=merged.get("occupancy_is_outsourced",False),
            cycle_started_at=merged.get("cycle_started_at"),current_cycle_id=merged.get("occupancy_cycle_id"),event_cycle_id=merged.get("actual_event_cycle_id"))
        if release["available_at"]:
            conflicts=(await session.execute(text("""SELECT r.id AS reservation_id,t.id AS task_id,t.plan_id,r.reserved_from,r.reserved_to
             FROM public.xinlan_resource_reservation r JOIN public.xinlan_schedule_task t ON t.id=r.task_id AND t.tenant_id=r.tenant_id
             JOIN public.xinlan_schedule_plan p ON p.id=t.plan_id AND p.tenant_id=t.tenant_id
             WHERE r.tenant_id=:tenant AND r.resource_type='BEAM' AND r.resource_code=:code
              AND r.status='HELD' AND t.status<>'CANCELLED' AND p.status='CONFIRMED'
              AND r.reserved_from<:available AND r.reserved_to>:cycle_start
              AND (t.batch_id IS DISTINCT FROM :batch)
              AND NOT EXISTS(SELECT 1 FROM public.xinlan_schedule_task_batch tb WHERE tb.task_id=t.id AND tb.batch_id=:batch)
            """),{"tenant":tenant_id,"code":beam["beam_code"],"available":release["available_at"],
                   "cycle_start":merged.get("cycle_started_at") or event["occurred_at"],"batch":merged.get("current_batch_id")})).mappings().all()
    # 物理入库/周转完成意味着这根轴已经真正空出来。同批次、且占用时窗已结束的 HELD
    # 预占如果不释放，空闲池会一直把这根轴当作被占用，出现越排越少的假短缺。
    released_reservation_ids: list[int] = []
    cycle_batch = beam.get("current_batch_id")
    if kind == "TURNOVER_COMPLETED" and cycle_batch is not None:
        released_reservation_ids = [
            int(row_id)
            for row_id in (
                await session.scalars(
                    text(
                        """
                        UPDATE public.xinlan_resource_reservation r
                        SET status = 'RELEASED'
                        FROM public.xinlan_schedule_task t
                        WHERE r.tenant_id = :tenant
                          AND r.resource_type = 'BEAM'
                          AND r.status = 'HELD'
                          AND r.resource_code = :code
                          AND r.task_id = t.id
                          AND t.tenant_id = r.tenant_id
                          AND r.reserved_to <= :occurred
                          AND (t.batch_id = :batch
                               OR EXISTS (
                                   SELECT 1 FROM public.xinlan_schedule_task_batch tb
                                   WHERE tb.task_id = t.id AND tb.batch_id = :batch
                               ))
                        RETURNING r.id
                        """
                    ),
                    {
                        "tenant": tenant_id,
                        "code": beam["beam_code"],
                        "occurred": event["occurred_at"],
                        "batch": cycle_batch,
                    },
                )
            ).all()
        ]
    result={"beam_id":beam_id,"cycle_id":event["cycle_id"],"status":after,"replayed":False,
            "reservation_conflicts":[dict(r) for r in conflicts],"reservations_preserved":True,
            "released_reservation_ids":released_reservation_ids}
    await session.execute(text("""INSERT INTO public.xinlan_beam_lifecycle_event
      (tenant_id,beam_id,cycle_id,source_system,source_event_id,event_type,occurred_at,payload_hash,payload,result,operator_id)
      VALUES (:tenant,:beam,:cycle,:source,:eid,:kind,:at,:hash,CAST(:payload AS jsonb),CAST(:result AS jsonb),:operator)
      """),{"tenant":tenant_id,"beam":beam_id,"cycle":event["cycle_id"],"source":event["source_system"],
             "eid":event["source_event_id"],"kind":kind,"at":event["occurred_at"],"hash":digest,
             "payload":event_payload,"result":json.dumps(result,ensure_ascii=False,default=str),"operator":operator_id})
    return result
