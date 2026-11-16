"""Generator and quantity gate must agree on the machine scheduling scope."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from app.plugin.module_xinlan.schedule.service import ScheduleService


def test_fixed_workshop_steps_are_excluded_without_mapping_queries():
    session = MagicMock()
    session.scalars = AsyncMock(return_value=MagicMock(all=lambda: [105, 106, 108, 109, 110]))
    steps = [SimpleNamespace(operation_id=i) for i in (105, 106, 108, 109, 110, 1, 101, 102, 107)]
    result = asyncio.run(ScheduleService._drop_unscheduled_operations(session, '1', {1: steps}))
    assert [s.operation_id for s in result[1]] == [1, 101, 102, 107]
    session.execute.assert_not_called()
    assert ScheduleService.UNSCHEDULED_OPERATION_CODES == {'OP-108'}
    assert ScheduleService.MACHINELESS_OPERATION_CODES == {'OP-105','OP-106','OP-109','OP-110'}


def test_empty_scope_requires_no_queries():
    session = MagicMock()
    assert asyncio.run(ScheduleService._drop_unscheduled_operations(session, '1', {})) == {}
    session.execute.assert_not_called()
