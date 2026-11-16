"""Optional PostgreSQL regression: all writes are rolled back; no fixture data is inserted."""
import asyncio
import os
from unittest.mock import patch

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.exceptions import CustomException
from app.plugin.module_xinlan.schedule.schema import ScheduleUnlockBatchSchema
from app.plugin.module_xinlan.schedule.service import ScheduleService


@pytest.mark.skipif(not os.environ.get("XINLAN_TEST_DB_URL"), reason="requires explicit test database URL")
def test_chain_unlock_releases_only_selected_resources_and_rolls_back():
    if os.name == "nt":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(check_unlock())


async def check_unlock():
    engine = create_async_engine(os.environ["XINLAN_TEST_DB_URL"])
    async def rules(*args, **kwargs):
        return {"lock": {"unlock_role": "计划主管", "resource_release": False}}
    async def reason_required(*args, **kwargs):
        return "true"
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            # These two tasks reproduced the released-trial false conflict.
            rows = [{"id": 2701}, {"id": 2724}]
            await ScheduleService._attach_task_segments(session, rows, "1")
            assert rows[0]["machine_reservation_held"] is False
            assert rows[1]["machine_reservation_held"] is True
            ids = list((await session.scalars(text("""
                SELECT DISTINCT t.id FROM public.xinlan_schedule_task t
                JOIN public.xinlan_schedule_task_batch tb ON tb.task_id=t.id AND tb.tenant_id=t.tenant_id
                JOIN public.xinlan_production_batch b ON b.id=tb.batch_id AND b.tenant_id=t.tenant_id
                WHERE b.tenant_id='1' AND b.batch_no='PB-MW262002-P02'
                  AND t.lock_state='LOCKED' AND t.status='SCHEDULED'
                ORDER BY t.id
            """))).all())
            assert 2724 in ids
            before = dict((await session.execute(text("""
                SELECT id, status FROM public.xinlan_resource_reservation WHERE tenant_id='1'
            """))).all())
            targets = set((await session.scalars(text("""
                SELECT id FROM public.xinlan_resource_reservation
                WHERE tenant_id='1' AND task_id=ANY(:ids) AND status='HELD'
            """), {"ids": ids})).all())
            assert targets
            data = ScheduleUnlockBatchSchema(task_ids=ids, reason="事务回滚回归测试")
            with patch("app.plugin.module_xinlan.schedule.service.get_json_param", rules), \
                 patch("app.plugin.module_xinlan.schedule.service.get_param_value", reason_required):
                with pytest.raises(CustomException):
                    await ScheduleService.unlock_tasks(session, "1", data, None, ["普通用户"])
                result = await ScheduleService.unlock_tasks(session, "1", data, None, ["计划主管"])
                assert result["released"] is True
                assert set(result["task_ids"]) == set(ids)
                assert all(t["lock_state"] == "UNLOCKED" and t["status"] == "PLANNED" for t in result["tasks"])
                # A duplicate request must not release more resources or create extra events.
                with pytest.raises(CustomException):
                    await ScheduleService.unlock_tasks(session, "1", data, None, ["计划主管"])
            after = dict((await session.execute(text("""
                SELECT id, status FROM public.xinlan_resource_reservation WHERE tenant_id='1'
            """))).all())
            changed = {key for key in before if before[key] != after[key]}
            assert changed == targets
            assert all(after[key] == "RELEASED" for key in targets)
            assert (await session.scalar(text("""
                SELECT status FROM public.xinlan_production_batch
                WHERE tenant_id='1' AND batch_no='PB-MW262002-P02'
            """))) == "READY"
            await session.rollback()
            restored = dict((await session.execute(text("""
                SELECT id, status FROM public.xinlan_resource_reservation WHERE tenant_id='1'
            """))).all())
            assert restored == before
            print(f"Verified {len(ids)} tasks / {len(targets)} reservations; unrelated resources unchanged; rollback verified")
    finally:
        await engine.dispose()
