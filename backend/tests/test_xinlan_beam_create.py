"""Real PG round trips for the create form; all mutations are rolled back."""
import asyncio
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.config.setting import settings
from app.core.exceptions import CustomException
from app.plugin.module_xinlan.resource.schema import BeamCreate, BeamUpdate, ResourceQuery, BeamLifecycleEvent
from app.plugin.module_xinlan.resource.beam_lifecycle import apply_beam_event
from app.plugin.module_xinlan.resource.service import ResourceService


def test_beam_form_validates_blank_and_oversized_identifiers():
    for data in [{'beam_code': ' ', 'beam_type': 'T'}, {'beam_code': 'B', 'beam_type': ' '},
                 {'beam_code': 'B'*65, 'beam_type': 'T'}]:
        with pytest.raises(ValidationError):
            BeamCreate(**data)


def test_beam_create_read_edit_and_initial_verification():
    asyncio.run(_round_trip())


async def _round_trip():
    engine = create_async_engine(settings.ASYNC_DB_URI)
    marker = 'QCREATE-' + uuid4().hex[:14]
    try:
        async with engine.connect() as conn:
            tx = await conn.begin()
            try:
                async with AsyncSession(bind=conn, expire_on_commit=False) as session:
                    options = await ResourceService.beam_form_options(session, '1')
                    assert options['workshops'] and options['machines']
                    nonweaving_id = await session.scalar(text("""SELECT w.id FROM public.xinlan_workshop w
                        WHERE w.tenant_id='1' AND w.workshop_name NOT LIKE '%织造%'
                        AND NOT EXISTS(SELECT 1 FROM public.xinlan_machine m
                          WHERE m.tenant_id=w.tenant_id AND m.workshop_id=w.id AND m.machine_type='WEAVING') LIMIT 1"""))
                    assert nonweaving_id not in {w['id'] for w in options['workshops']}
                    workshop = options['workshops'][0]
                    machine = options['machines'][0]['code']
                    fields = dict(beam_code=marker, beam_type='TEST-TYPE', asset_code='0000-ASSET',
                        workshop_id=workshop['id'], location_code='TEST-AREA', status='AVAILABLE',
                        current_workshop_id=nonweaving_id or workshop['id'],
                        compatible_machine_types=[machine], is_universal=True, remark='初验通过')
                    created = await ResourceService.save_beam(session, '1', BeamCreate(**fields))
                    assert created['asset_code'] == '0000-ASSET'
                    assert created['status'] == 'AVAILABLE'
                    assert created['workshop_id'] == workshop['id']
                    assert created['workshop_name'] == workshop['workshop_name']
                    assert created['compatible_machine_types'] == [machine]
                    assert created['location_code'] == 'TEST-AREA' and created['is_universal']
                    assert created['current_workshop_id'] == (nonweaving_id or workshop['id'])
                    assert created['current_workshop_name']
                    event = (await session.execute(text("SELECT event_type,source_system FROM public.xinlan_beam_lifecycle_event WHERE beam_id=:id"), {'id': created['id']})).one()
                    assert tuple(event) == ('EMPTY_VERIFIED', 'APS_BEAM_CREATE')
                    await session.flush()
                    session.expire_all()
                    query = ResourceQuery(keyword=marker, status=None, workshop_id=None, view=None, beam_ids=None)
                    reread = (await ResourceService.beams(session, '1', query))[0]
                    for key in ['beam_code','beam_type','asset_code','workshop_id','current_workshop_id','current_workshop_name','location_code','status','is_universal','compatible_machine_types','remark']:
                        assert reread[key] == created[key], key
                    changed = await ResourceService.save_beam(session, '1', BeamUpdate(asset_code='UPDATED'), created['id'])
                    assert changed['asset_code'] == 'UPDATED' and changed['status'] == 'AVAILABLE'
                    assert changed['compatible_machine_types'] == [machine]
                    for patch in [dict(), {'beam_code': marker+'-W', 'workshop_id': -999},
                                  {'beam_code': marker+'-M', 'compatible_machine_types': ['NONEXISTENT']},
                                  {'beam_code': marker+'-CW', 'current_workshop_id': -999},
                                  {'beam_code': marker+'-S', 'status': 'INVALID_STATUS'}]:
                        with pytest.raises(CustomException):
                            await ResourceService.save_beam(session, '1', BeamCreate(**(fields | patch)))
                    pending = await ResourceService.save_beam(session, '1', BeamCreate(**(fields | {'beam_code': marker+'-P','status':'UNKNOWN'})))
                    if nonweaving_id is not None:
                        with pytest.raises(CustomException):
                            await ResourceService.save_beam(session, '1', BeamCreate(**(fields | {'beam_code': marker+'-NW','workshop_id':nonweaving_id})))
                    assert pending['status'] == 'UNKNOWN'
                    assert not await session.scalar(text('SELECT 1 FROM public.xinlan_beam_lifecycle_event WHERE beam_id=:id'), {'id': pending['id']})
                    for state, next_event in [('DYEING','DYE_COMPLETED'),('FULL','MOUNT_STARTED'),('MOUNTING','WEAVE_STARTED'),('OCCUPIED','OFF_MACHINE'),('TURNAROUND','TURNOVER_COMPLETED')]:
                        initial = await ResourceService.save_beam(session, '1', BeamCreate(**(fields | {'beam_code':marker+'-'+state,'status':state})))
                        assert initial['status'] == state
                        assert initial['occupancy_cycle_id']
                        assert initial['current_machine_id'] is None and initial['current_batch_id'] is None
                        logged = await session.scalar(text("SELECT event_type FROM public.xinlan_beam_lifecycle_event WHERE beam_id=:id"), {'id':initial['id']})
                        assert logged == 'INITIAL_REGISTERED'
                        event = BeamLifecycleEvent(event_type=next_event,source_system='TEST_CREATE',source_event_id=marker+'-'+state,
                            cycle_id=initial['occupancy_cycle_id'],occurred_at=datetime.now(timezone.utc))
                        if state == 'TURNAROUND':
                            with pytest.raises(ValueError, match='周转缓冲'):
                                await apply_beam_event(session,'1',initial['id'],event,None,configured_buffer_minutes=60)
                        result = await apply_beam_event(session,'1',initial['id'],event,None,configured_buffer_minutes=0)
                        assert result['status'] != state
                    with pytest.raises(CustomException):
                        await ResourceService.save_beam(session, '1', BeamUpdate(status='OCCUPIED'), created['id'])
            finally:
                await tx.rollback()
    finally:
        await engine.dispose()
