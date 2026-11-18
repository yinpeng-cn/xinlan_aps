"""Regression for startup registration and execution of the async backup job."""
import asyncio
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

from apscheduler.events import EVENT_JOB_REMOVED
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.schedulers.base import STATE_RUNNING
from fastapi import FastAPI

from app.config.setting import settings
from app.plugin import init_app
from app.plugin.module_xinlan.integration.backup import BackupService
from app.utils.scheduler_util import SchedulerUtil


async def _persisted_job():
    pass


class SchedulerStartupTests(unittest.IsolatedAsyncioTestCase):
    async def test_sqlite_jobstore_creates_missing_parent(self):
        with TemporaryDirectory() as directory:
            database = Path(directory) / "tmp" / "scheduler.sqlite3"
            self.assertFalse(database.parent.exists())
            with patch.object(settings, "SCHEDULER_JOBSTORE_URL", f"sqlite:///{database.as_posix()}"):
                try:
                    scheduler = await SchedulerUtil.init_system_scheduler()
                    self.assertTrue(database.is_file())
                    self.assertEqual(scheduler.get_jobs(), [])
                finally:
                    await SchedulerUtil.close_system_scheduler()
                    await asyncio.sleep(0)

    async def test_lifespan_preserves_due_jobs_until_executors_are_registered(self):
        jobs = {
            "beam_lifecycle_sync": "xinlan_beam_async",
            "machine_execution_snapshot_refresh": "xinlan_machine_execution_async",
        }
        removed = []

        async def observe_startup(_app):
            scheduler = SchedulerUtil.get_scheduler()
            scheduler.add_listener(lambda event: removed.append(event.job_id), EVENT_JOB_REMOVED)
            await asyncio.sleep(0)
            self.assertTrue(all(scheduler.get_job(job_id) is not None for job_id in jobs))

        with TemporaryDirectory() as directory:
            database = Path(directory) / "scheduler.sqlite3"
            with patch.object(settings, "SCHEDULER_JOBSTORE_URL", f"sqlite:///{database.as_posix()}"):
                seed = await SchedulerUtil.init_system_scheduler(paused=True)
                due = datetime.now(timezone.utc) - timedelta(minutes=1)
                for job_id, executor in jobs.items():
                    seed.add_job(
                        _persisted_job, "interval", minutes=5, id=job_id,
                        executor=executor, next_run_time=due,
                    )
                await SchedulerUtil.close_system_scheduler()
                await asyncio.sleep(0)

                with (
                    patch.object(settings, "REDIS_ENABLE", False),
                    patch.object(init_app.InitializeData, "init_db", new_callable=AsyncMock),
                    patch.object(init_app, "import_modules_async", new_callable=AsyncMock),
                    patch("app.api.v1.module_system.params.service.ParamsService.init_config_service", new_callable=AsyncMock),
                    patch("app.api.v1.module_system.dict.service.DictDataService.init_dict_service", new_callable=AsyncMock),
                    patch.object(init_app, "_init_oauth_expire_notice_template", side_effect=observe_startup),
                    patch("app.utils.oauth_expire_check.check_expired_oauth_clients", new=_persisted_job),
                    patch.object(BackupService, "recover_drills", new_callable=AsyncMock),
                    patch.object(BackupService, "policy", new_callable=AsyncMock) as backup_policy,
                    patch.object(init_app, "console_run"),
                    patch.object(init_app, "console_close"),
                ):
                    backup_policy.return_value = {
                        "enabled": False, "frequency_text": "", "time": "",
                        "next_run": due, "keep_count": 1,
                    }
                    try:
                        async with init_app.lifespan(FastAPI()):
                            scheduler = SchedulerUtil.get_scheduler()
                            self.assertEqual(scheduler.state, STATE_RUNNING)
                            await asyncio.sleep(0)
                            for job_id, executor in jobs.items():
                                job = scheduler.get_job(job_id)
                                self.assertEqual(job.executor, executor)
                                self.assertGreater(job.next_run_time, due)
                            self.assertEqual(removed, [])
                    finally:
                        await SchedulerUtil.close_system_scheduler()
                        await asyncio.sleep(0)


class BackupStartupTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.scheduler = AsyncIOScheduler(timezone="Asia/Shanghai")
        self.scheduler.start(paused=True)
        self.policy = dict(enabled=True, cron="0 30 2 * * *")
        self.mock = patch.object(SchedulerUtil, 'get_scheduler', return_value=self.scheduler)
        self.mock.start()

    async def asyncTearDown(self):
        self.mock.stop()
        self.scheduler.shutdown(wait=False)
        await asyncio.sleep(0)

    async def test_register_replace_disable(self):
        BackupService.register_schedule(self.policy)
        self.assertEqual(len(self.scheduler.get_jobs()), 1)
        self.policy['cron'] = '0 45 3 * * *'
        BackupService.register_schedule(self.policy)
        self.assertEqual(len(self.scheduler.get_jobs()), 1)
        job = self.scheduler.get_job('xinlan_auto_backup')
        self.assertEqual(str(job.trigger.fields[5]), '3')
        self.assertEqual(str(job.trigger.fields[6]), '45')
        BackupService.register_schedule(dict(enabled=False))
        BackupService.register_schedule(dict(enabled=False))
        self.assertEqual(self.scheduler.get_jobs(), [])

    async def test_coroutine_runs_on_event_loop(self):
        from datetime import datetime
        completed = asyncio.Event()
        async def backup():
            completed.set()
        with patch.object(BackupService, 'run_scheduled_backup', backup):
            BackupService.register_schedule(self.policy)
            self.scheduler.get_job('xinlan_auto_backup').modify(next_run_time=datetime.now().astimezone())
            self.scheduler.resume()
            await asyncio.wait_for(completed.wait(), timeout=3)
