import asyncio
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from app.plugin.module_xinlan.readiness.service import ReadinessService
from app.plugin.module_xinlan.resource.schema import BeamCreate


@pytest.mark.parametrize('flag,expected',[(True,True),(False,False),('false',False),(None,True)])
def test_context_reads_published_compatibility_switch(flag,expected):
    async def run():
        result=MagicMock()
        result.mappings.return_value.all.return_value=[]
        session=MagicMock(execute=AsyncMock(return_value=result))
        with patch('app.plugin.module_xinlan.readiness.service.get_json_param',
                   new=AsyncMock(return_value={'resource':{'beam_type_strict_check':flag}})):
            context=await ReadinessService._load_resource_context(session,'1')
        assert context['beam_strict_type'] is expected
    asyncio.run(run())


def test_new_beams_default_transferable_but_explicit_false_is_preserved():
    assert BeamCreate(beam_code='B',beam_type='TYPE').is_universal is True
    assert BeamCreate(beam_code='B',beam_type='TYPE',is_universal=False).is_universal is False


def test_fixed_loom_mapping_is_respected():
    from types import SimpleNamespace as NS
    from app.plugin.module_xinlan.schedule.service import ScheduleService
    operation=NS(resource_type='MACHINE')
    mappings=[NS(resource_type='MACHINE',resource_code='A',status='ACTIVE',mapping_type='FIXED'),
              NS(resource_type='MACHINE',resource_code='B',status='ACTIVE',mapping_type='PREFERRED')]
    assert ScheduleService._machine_matches_operation(NS(machine_code='A'),operation,mappings)
    assert not ScheduleService._machine_matches_operation(NS(machine_code='B'),operation,mappings)
