"""Regression for startup registration and execution of the async backup job."""
import asyncio
import unittest
from unittest.mock import patch

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.plugin.module_xinlan.integration.backup import BackupService
from app.utils.scheduler_util import SchedulerUtil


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
