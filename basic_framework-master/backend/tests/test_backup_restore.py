"""Restore controls and transaction-bound policy changes."""
import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session
from app.plugin.module_xinlan.integration.backup import after_commit, _next_run_of
from app.plugin.module_xinlan.integration.restore_drill import RestoreDrill


def test_commit_callbacks_latest_and_rollback_discards_pending_change():
    calls=[]
    with Session() as db:
        session=SimpleNamespace(sync_session=db)
        after_commit(session,'policy',lambda:calls.append('old'))
        after_commit(session,'policy',lambda:calls.append('latest'))
        assert calls==[]
        db.commit()
        assert calls==['latest']
        db.begin()
        after_commit(session,'policy',lambda:calls.append('rolled-back'))
        db.rollback()
        db.commit()
        assert calls==['latest']


def test_nested_commit_waits_for_outer_commit():
    calls=[]
    with Session() as db:
        with db.begin():
            after_commit(SimpleNamespace(sync_session=db),'policy',lambda:calls.append('done'))
            with db.begin_nested():pass
            assert calls==[]
        assert calls==['done']


def test_drop_rejects_business_database_and_unknown_names():
    async def run():
        db=AsyncMock()
        for name,source in [('business','business'),('postgres','source'),('xinlan_drill_'+'1'*32,'xinlan_drill_'+'1'*32)]:
            with pytest.raises(RuntimeError):await RestoreDrill.drop(db,name,source)
        db.execute.assert_not_called()
    asyncio.run(run())


def test_missing_digest_fails_without_database_creation():
    reports=[]
    async def progress(value):reports.append(dict(value))
    result=asyncio.run(RestoreDrill.run(URL.create('postgresql+asyncpg',database='business'),Path('absent'),'/unused',None,1,progress))
    assert result['status']=='FAILED' and result['cleanup'] is True
    assert 'SHA256' in result['error']
    assert reports[-1]['stage']=='FINISHED'


def test_next_run_monthly_december_and_weekly_monday():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    zone=ZoneInfo('Asia/Shanghai')
    assert _next_run_of('monthly',2,30,datetime(2026,12,3,tzinfo=zone))==datetime(2027,1,1,2,30,tzinfo=zone)
    assert _next_run_of('weekly',2,30,datetime(2026,11,3,tzinfo=zone)).weekday()==0
