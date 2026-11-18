"""Restore controls and transaction-bound policy changes."""
import asyncio
import os
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session
from app.core.dependencies import db_getter, get_current_user
from app.core.exceptions import handle_exception
from app.plugin.module_xinlan.integration import backup
from app.plugin.module_xinlan.integration.backup import after_commit, _next_run_of
from app.plugin.module_xinlan.integration.controller import IntegrationRouter
from app.plugin.module_xinlan.integration.model import BackupRecordModel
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


def test_full_database_backup_routes_require_platform_superuser(tmp_path, monkeypatch):
    data = b"isolated synthetic whole-database archive"
    file = tmp_path / "xinlan_backup_MANUAL_20261117_090000_0001.dump"
    file.write_bytes(data)
    monkeypatch.setattr(backup, "BACKUP_DIR", tmp_path)
    row = SimpleNamespace(tenant_id="1", status="SUCCESS", file_path=str(file), file_name=file.name)
    session = SimpleNamespace(get=AsyncMock(return_value=row))
    user = SimpleNamespace(id=1, is_superuser=False)
    auth = SimpleNamespace(user=user, tenant_id="1")
    app = FastAPI()
    handle_exception(app)
    app.include_router(IntegrationRouter)
    app.dependency_overrides[get_current_user] = lambda: auth
    app.dependency_overrides[db_getter] = lambda: session
    endpoint = "/integration/backup/1/download"
    with TestClient(app) as client:
        for method, path, body in (
            ("GET", "/integration/backups", None),
            ("PUT", "/integration/backup/policy", {}),
            ("POST", "/integration/backup", None),
            ("GET", endpoint, None),
            ("POST", "/integration/backup/1/verify", None),
        ):
            assert client.request(method, path, json=body).status_code == 403
        session.get.assert_not_called()
        user.is_superuser = True
        auth.tenant_id = "2"
        assert client.get(endpoint).status_code == 403
        auth.tenant_id = "1"
        assert client.get(endpoint).content == data
        row.status = "FAILED"
        assert client.get(endpoint).status_code == 409


def test_backup_cleanup_preserves_registered_archives_from_other_tenants(tmp_path, monkeypatch):
    monkeypatch.setattr(backup, "BACKUP_DIR", tmp_path)
    monkeypatch.setattr(backup.BackupService, "policy", AsyncMock(return_value={"keep_count": 1}))
    own, other, orphan, fresh = [
        tmp_path / f"xinlan_backup_MANUAL_20261116_090000_{suffix}.dump"
        for suffix in ("0001", "0002", "0003", "0004")
    ]
    old = time.time() - 7200
    for archive in (own, other, orphan, fresh):
        archive.touch()
        archive.with_suffix(".manifest.json").touch()
        if archive != fresh:
            os.utime(archive, (old, old))

    with create_engine("sqlite://").connect() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS public")
        BackupRecordModel.__table__.create(connection)
        connection.execute(BackupRecordModel.__table__.insert(), [
            {"id": index, "tenant_id": str(index), "backup_no": archive.stem,
             "backup_type": "MANUAL", "status": "SUCCESS", "file_name": archive.name,
             "file_path": str(archive)}
            for index, archive in enumerate((own, other), start=1)
        ])
        with Session(connection) as db:
            session = SimpleNamespace(scalars=AsyncMock(side_effect=db.scalars))
            assert asyncio.run(backup.BackupService.enforce_retention(session, "1")) == 0

    for archive in (own, other, fresh):
        assert archive.exists()
        assert archive.with_suffix(".manifest.json").exists()
    assert not orphan.exists()
    assert not orphan.with_suffix(".manifest.json").exists()
