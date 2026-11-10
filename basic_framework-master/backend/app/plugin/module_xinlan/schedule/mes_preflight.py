"""Recheck persisted formal work without moving tasks or releasing reservations."""
from datetime import datetime, timezone
import asyncio
from sqlalchemy import select, text
from app.core.exceptions import CustomException
from .dispatch_receipt import database_dispatch_receipts


async def assert_dispatch_ready(session, tenant_id, groups):
    from .service import (ScheduleService as S, ScheduleTaskModel, MachineModel,
                          ProcessOperationModel, ProductResourceMappingModel,
                          ResourceCalendarModel, ShiftTemplateModel, ScheduleTaskSegmentModel)
    from .dependency_validation import assert_dependency_windows
    from app.plugin.module_xinlan.readiness.service import ReadinessService
    result = await database_dispatch_receipts(session, tenant_id, list(groups))
    issues = [i['detail'] for b in result['batches'] for i in b['issues']]
    if issues:
        raise CustomException(msg='下发资源终检失败：'+'；'.join(issues[:8]))
    for plan_id in {r['plan_id'] for rows in groups.values() for r in rows}:
        scoped = [r for rows in groups.values() for r in rows if r['plan_id'] == plan_id]
        batch_ids = {r['batch_id'] for r in scoped}
        await assert_dependency_windows(session, tenant_id, plan_id, batch_ids)
        readiness = await ReadinessService.plan_readiness(session, tenant_id, plan_id)
        for chain in readiness['chains']:
            if chain['batch_id'] in batch_ids and not chain['ready']:
                raise CustomException(msg=f"{chain['batch_no']}下发终检失败："+ReadinessService.blocked_check_details(chain))
    ids = list({r['task_id'] for rows in groups.values() for r in rows})
    tasks = (await session.scalars(select(ScheduleTaskModel).where(
        ScheduleTaskModel.tenant_id == tenant_id, ScheduleTaskModel.id.in_(ids)))).all()
    machines = {m.id:m for m in (await session.scalars(select(MachineModel).where(MachineModel.tenant_id == tenant_id))).all()}
    operations = {o.id:o for o in (await session.scalars(select(ProcessOperationModel).where(ProcessOperationModel.tenant_id == tenant_id))).all()}
    mappings = (await session.scalars(select(ProductResourceMappingModel).where(
        ProductResourceMappingModel.tenant_id == tenant_id, ProductResourceMappingModel.status == 'ACTIVE'))).all()
    products = dict((await session.execute(text('''SELECT b.id,l.product_id FROM public.xinlan_production_batch b
        JOIN public.xinlan_production_order o ON o.tenant_id=b.tenant_id AND o.id=b.production_order_id
        JOIN public.xinlan_sales_order_line l ON l.tenant_id=o.tenant_id AND l.id=o.sales_order_line_id
        WHERE b.tenant_id=:tenant'''), {'tenant':tenant_id})).all())
    calendars = (await session.scalars(select(ResourceCalendarModel).where(ResourceCalendarModel.tenant_id == tenant_id))).all()
    templates = {t.id:{'shifts':t.shifts or []} for t in (await session.scalars(select(ShiftTemplateModel).where(
        ShiftTemplateModel.tenant_id == tenant_id, ShiftTemplateModel.active.is_(True)))).all()}
    segments = (await session.scalars(select(ScheduleTaskSegmentModel).where(
        ScheduleTaskSegmentModel.tenant_id == tenant_id, ScheduleTaskSegmentModel.task_id.in_(ids)))).all()
    start = min(t.start_at for t in tasks)
    end = max(t.end_at for t in tasks)
    availability = await asyncio.to_thread(S._calendar_availability, list(machines.values()), calendars, templates,
        start, max(1, int((end-start).total_seconds()/60)+1))
    scope = await S._load_mapping_scope(session, tenant_id, products.values())
    for task in tasks:
        machine, operation = machines.get(task.machine_id), operations.get(task.process_operation_id)
        if not machine or machine.status != 'AVAILABLE' or not operation or operation.status != 'ACTIVE':
            raise CustomException(msg=f'{task.task_no}设备或工艺已不可用，禁止下发')
        member_ids = {r['batch_id'] for rows in groups.values() for r in rows if r['task_id']==task.id}
        for batch_id in member_ids:
            product_id = products.get(batch_id)
            relevant = S._scoped_mappings(
                mappings, product_id, operation.operation_id, scope.get(product_id),
            )
            if not S._machine_matches_operation(
                machine, operation, relevant, owner_product_id=product_id,
            ):
                raise CustomException(msg=f'{task.task_no}设备已不符合成员批次产品工序映射，禁止下发')
        if task.start_at < datetime.now(timezone.utc):
            raise CustomException(msg=f'{task.task_no}计划开始时间已过去，请重新确认计划或补齐实际执行事实')
        windows = [(s.start_at,s.end_at) for s in segments if s.task_id == task.id] or [(task.start_at,task.end_at)]
        allowed = availability.get(machine.id)
        if allowed is not None and any(not any(a <= x and y <= b for a,b in allowed) for x,y in windows):
            raise CustomException(msg=f'{task.task_no}时窗已不符合当前班次/停机日历，禁止下发')
    conflicts = (await session.execute(text('''SELECT a.task_id,a.resource_code FROM public.xinlan_resource_reservation a
        JOIN public.xinlan_resource_reservation b ON b.tenant_id=a.tenant_id AND b.task_id<>a.task_id
         AND b.resource_type=a.resource_type AND b.resource_code=a.resource_code AND b.status='HELD'
         AND b.reserved_from<a.reserved_to AND a.reserved_from<b.reserved_to
        WHERE a.tenant_id=:tenant AND a.task_id=ANY(:ids) AND a.status='HELD'
          AND a.resource_type IN ('MACHINE','BEAM') LIMIT 5'''), {'tenant':tenant_id,'ids':ids})).all()
    if conflicts:
        raise CustomException(msg='下发资源存在重复预占：'+'；'.join(f'{t}/{c}' for t,c in conflicts))
    return result
