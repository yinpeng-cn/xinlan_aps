"""整库备份与恢复演练：调用 pg_dump/pg_restore 生成可下载的归档文件。

边界（页面文案必须与之一致）：
* 备份是真的 —— ``pg_dump --format=custom`` 整库归档，落在 ``backend/backups/``，带 SHA256；
* 恢复演练在唯一隔离数据库实际恢复，逐表核对后清理，不覆盖业务库；
* 不提供一键回滚。真正恢复需要停服、建空库、``pg_restore`` 并核对，属于数据库层操作。

口令只通过子进程环境变量传给 pg_dump/pg_restore，不进命令行参数、不写文件。
"""

import asyncio
import hashlib
import json
import os
import re
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config.path_conf import BASE_DIR
from app.core.exceptions import CustomException
from app.core.logger import log
from app.utils.system_param_util import as_bool, as_int, get_param_value

from .model import BackupRecordModel
from .restore_drill import RestoreDrill

BACKUP_DIR = BASE_DIR / "backups"
BACKUP_OWNER_TENANT_ID = "1"
BACKUP_FILE_RE = re.compile(r"^xinlan_backup_[A-Z]+_\d{8}_\d{6}_[0-9a-f]{4}\.dump$")
DEFAULT_KEEP_COUNT = 7
DEFAULT_BACKUP_TIME = "02:30"
DEFAULT_TIMEOUT_SECONDS = 1800
TIME_RE = re.compile(r"^(?P<hour>[01]?\d|2[0-3]):(?P<minute>[0-5]\d)$")
# 与设置页「备份频率」下拉一一对应；weekly=每周一、monthly=每月 1 日。
FREQUENCY_LABELS = {"daily": "每天", "weekly": "每周", "monthly": "每月"}

_backup_lock = asyncio.Lock()
_drill_tasks: set[asyncio.Task] = set()


def after_commit(session, key, callback):
    sync = session.sync_session
    sync.info.setdefault('xinlan_backup_callbacks', {})[key] = callback
    if sync.info.get('xinlan_backup_callbacks_bound'):
        return
    sync.info['xinlan_backup_callbacks_bound'] = True
    def committed(db):
        if db.in_nested_transaction():
            return
        callbacks=db.info.pop('xinlan_backup_callbacks', {})
        for action in callbacks.values():
            action()
    def rolled_back(db):
        db.info.pop('xinlan_backup_callbacks', None)
    event.listen(sync, 'after_commit', committed)
    event.listen(sync, 'after_rollback', rolled_back)


def _cron_of(frequency: str, hour: int, minute: int) -> str:
    """6 段 cron（秒 分 时 日 月 周），与 SchedulerUtil 的写法一致。"""

    if frequency == "weekly":
        return f"0 {minute} {hour} * * 1"
    if frequency == "monthly":
        return f"0 {minute} {hour} 1 * *"
    return f"0 {minute} {hour} * * *"


def _next_run_of(frequency: str, hour: int, minute: int, now: datetime) -> datetime:
    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if frequency == "weekly":
        candidate += timedelta(days=(7 - candidate.weekday()) % 7)
    elif frequency == "monthly":
        candidate = candidate.replace(day=1)
    if candidate <= now:
        if frequency == "daily":
            candidate += timedelta(days=1)
        elif frequency == "weekly":
            candidate += timedelta(days=7)
        else:
            year, month = (candidate.year + 1, 1) if candidate.month == 12 else (candidate.year, candidate.month + 1)
            candidate = candidate.replace(year=year, month=month, day=1)
    return candidate


class BackupService:
    """备份档案业务层：创建、列表、下载、恢复演练、按保留期清理。"""

    @classmethod
    def register_schedule(cls, policy: dict) -> None:
        """登记唯一备份任务；异步备份必须在调度器的事件循环中执行。"""
        from apscheduler.executors.asyncio import AsyncIOExecutor
        from apscheduler.triggers.cron import CronTrigger

        from app.utils.scheduler_util import SchedulerUtil

        scheduler = SchedulerUtil.get_scheduler()
        job_id = "xinlan_auto_backup"
        # Retire the old persisted job, otherwise both schedules would run.
        if scheduler.get_job("xinlan_database_backup") is not None:
            scheduler.remove_job("xinlan_database_backup")
        if not policy["enabled"]:
            if scheduler.get_job(job_id) is not None:
                scheduler.remove_job(job_id)
            return
        executor = "xinlan_backup_async"
        if executor not in scheduler._executors:
            scheduler.add_executor(AsyncIOExecutor(), alias=executor)
        second, minute, hour, day, month, weekday = policy["cron"].split()
        # APScheduler uses Monday=0; the existing six-part cron uses Monday=1.
        weekday = "mon" if policy.get("frequency")=="weekly" else weekday
        scheduler.add_job(
            cls.run_scheduled_backup,
            trigger=CronTrigger(second=second, minute=minute, hour=hour,
                                day=day, month=month, day_of_week=weekday,
                                timezone="Asia/Shanghai"),
            id=job_id, name="鑫兰整库自动备份", executor=executor,
            replace_existing=True, coalesce=True, max_instances=1,
        )

    # ------------------------------------------------------------------
    # 工具与元信息
    # ------------------------------------------------------------------

    @staticmethod
    def _tool(name: str, bin_dir: str | None) -> str:
        """解析 pg_dump / pg_restore 可执行文件；找不到就报业务异常而不是静默失败。"""

        candidates: list[str] = []
        directory = (bin_dir or "").strip()
        if directory:
            candidates += [str(Path(directory) / f"{name}.exe"), str(Path(directory) / name)]
        candidates += [shutil.which(name) or "", shutil.which(f"{name}.exe") or ""]
        for candidate in candidates:
            if candidate and Path(candidate).is_file():
                return candidate
        raise CustomException(
            msg=f"服务器上未找到 {name}：请安装 PostgreSQL 客户端工具，或配置参数 xinlan_pg_bin_dir",
            status_code=500,
        )

    @staticmethod
    async def _versions(session: AsyncSession) -> tuple[str | None, str | None]:
        """备份时点的规则版本（生效中的排产基础配置）与计划版本（最新方案号）。"""

        rule = (
            await session.execute(
                text(
                    """
                    SELECT config_version FROM xinlan_algorithm_config_version
                    WHERE status = 'ACTIVE' ORDER BY effective_at DESC NULLS LAST LIMIT 1
                    """
                )
            )
        ).scalar()
        plan = (
            await session.execute(text("SELECT plan_no FROM xinlan_schedule_plan ORDER BY id DESC LIMIT 1"))
        ).scalar()
        return rule, plan

    @staticmethod
    def _sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()

    @classmethod
    async def _count_objects(cls, restore_tool: str, path: Path) -> int:
        """``pg_restore --list`` 的对象条目数：>0 说明归档完整可读。"""

        process = await asyncio.create_subprocess_exec(
            restore_tool,
            "--list",
            str(path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()
        if process.returncode != 0:
            raise CustomException(
                msg=f"归档校验失败：{stderr.decode('utf-8', 'ignore').strip()[:200]}",
                status_code=500,
            )
        listed = [line for line in stdout.decode("utf-8", "ignore").splitlines() if line.strip() and not line.startswith(";")]
        return len(listed)

    # ------------------------------------------------------------------
    # 策略（系统参数）
    # ------------------------------------------------------------------

    @staticmethod
    async def policy(session: AsyncSession | None) -> dict:
        """当前生效的自动备份策略。参数缺失或写坏时逐项回退默认值，不阻断页面。"""

        async def param(key: str, default: str) -> str:
            return await get_param_value(key, session, default=default, tenant_id=BACKUP_OWNER_TENANT_ID) or default

        enabled = as_bool(await param("xinlan_backup_enabled", "true"), default=True)
        raw_time = await param("xinlan_backup_time", DEFAULT_BACKUP_TIME)
        matched = TIME_RE.match(raw_time.strip())
        if not matched:
            matched = TIME_RE.match(DEFAULT_BACKUP_TIME)
        raw_frequency = await param("xinlan_backup_frequency", "daily")
        frequency = raw_frequency.strip().lower()
        if frequency not in FREQUENCY_LABELS:
            frequency = "daily"
        keep_count = as_int(
            await param("xinlan_backup_keep_count", str(DEFAULT_KEEP_COUNT)),
            DEFAULT_KEEP_COUNT,
        )
        keep_count = max(1, keep_count)
        timeout = as_int(
            await param("xinlan_backup_timeout_seconds", str(DEFAULT_TIMEOUT_SECONDS)),
            DEFAULT_TIMEOUT_SECONDS,
        )
        timeout = max(60, timeout)
        hour, minute = int(matched.group("hour")), int(matched.group("minute"))
        return {
            "enabled": enabled,
            "frequency": frequency,
            "frequency_text": FREQUENCY_LABELS[frequency],
            "time": f"{hour:02d}:{minute:02d}",
            "keep_count": keep_count,
            "timeout_seconds": timeout,
            "cron": _cron_of(frequency, hour, minute),
            "next_run": _next_run_of(frequency, hour, minute, datetime.now(ZoneInfo("Asia/Shanghai"))),
            "backup_dir": str(BACKUP_DIR),
        }

    @classmethod
    async def save_policy(
        cls,
        session: AsyncSession,
        tenant_id: str,
        *,
        frequency: str | None = None,
        time_text: str | None = None,
        keep_count: int | str | None = None,
    ) -> dict:
        """保存设置页「自动备份策略」的三项。只改值，不动参数行的其它列。"""

        updates: dict[str, str] = {}
        if frequency is not None:
            value = str(frequency).strip().lower()
            if value not in FREQUENCY_LABELS:
                raise CustomException(msg="备份频率只能是「每天 / 每周 / 每月」", status_code=400)
            updates["xinlan_backup_frequency"] = value
        if time_text is not None:
            value = str(time_text).strip()
            if not TIME_RE.match(value):
                raise CustomException(msg="执行时间格式应为 HH:MM（24 小时制）", status_code=400)
            hour, minute = value.split(":")
            updates["xinlan_backup_time"] = f"{int(hour):02d}:{int(minute):02d}"
        if keep_count is not None:
            count = as_int(str(keep_count), 0)
            if count < 1 or count > 365:
                raise CustomException(msg="保留版本数应在 1~365 之间", status_code=400)
            updates["xinlan_backup_keep_count"] = str(count)

        for key, value in updates.items():
            result = await session.execute(
                text(
                    """
                    UPDATE public.sys_param
                       SET config_value = :value, updated_time = CURRENT_TIMESTAMP
                     WHERE config_key = :key AND tenant_id = :tenant
                    """
                ),
                {"value": value, "key": key, "tenant": tenant_id},
            )
            if not result.rowcount:
                raise CustomException(msg=f"系统参数 {key} 不存在，无法保存备份策略", status_code=500)
        if updates:
            await session.flush()
            log.info(f"[备份] 策略已更新：{'、'.join(f'{k}={v}' for k, v in updates.items())}")
        policy = await cls.policy(session)
        # Validate before accepting a save, then apply only after the transaction commits.
        from app.utils.scheduler_util import SchedulerUtil
        SchedulerUtil.get_scheduler()
        after_commit(session, 'schedule', lambda: cls.register_schedule(policy))
        return policy

    # ------------------------------------------------------------------
    # 创建备份
    # ------------------------------------------------------------------

    @classmethod
    async def create_backup(
        cls,
        session: AsyncSession,
        tenant_id: str,
        *,
        backup_type: str = "MANUAL",
        operator_id: int | None = None,
        operator_name: str | None = None,
    ) -> dict:
        """执行一次整库 pg_dump 并登记备份档案。

        pg_dump 失败不抛异常（否则 FAILED 记录会随事务回滚丢掉），改为返回 status=FAILED，
        由调用方按状态提示；只有"根本没开始备份"的前置错误才抛异常。
        """

        from app.config.setting import settings

        if settings.DATABASE_TYPE != "postgres":
            raise CustomException(msg="当前数据库不是 PostgreSQL，整库备份未启用", status_code=400)
        if _backup_lock.locked():
            raise CustomException(msg="已有备份正在进行，请稍后再试", status_code=409)

        async with _backup_lock:
            bin_dir = await get_param_value("xinlan_pg_bin_dir", session, default="")
            dump_tool = cls._tool("pg_dump", bin_dir)
            restore_tool = cls._tool("pg_restore", bin_dir)
            policy = await cls.policy(session)

            BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            file_name = f"xinlan_backup_{backup_type.upper()}_{stamp}_{uuid4().hex[:4]}.dump"
            path = BACKUP_DIR / file_name
            database = str((await session.execute(text("SELECT current_database()"))).scalar() or settings.DATABASE_NAME)
            rule_version, plan_version = await cls._versions(session)
            started_at = datetime.now()

            record = BackupRecordModel(
                tenant_id=tenant_id,
                backup_no=file_name[: -len(".dump")],
                backup_type=backup_type.upper(),
                status="RUNNING",
                tool=os.path.basename(dump_tool),
                db_name=database,
                file_name=file_name,
                file_path=str(path),
                rule_version=rule_version,
                plan_version=plan_version,
                operator_id=operator_id,
                operator_name=operator_name,
                started_at=started_at,
                created_time=started_at,
                updated_time=started_at,
            )
            session.add(record)
            await session.flush()

            command = [
                dump_tool,
                f"--host={session.bind.url.host}",
                f"--port={session.bind.url.port or 5432}",
                f"--username={session.bind.url.username}",
                f"--dbname={database}",
                "--format=custom",
                "--compress=6",
                "--no-password",
                f"--file={path}",
            ]
            finished_at = datetime.now()
            record.finished_at = finished_at
            record.updated_time = finished_at
            record.duration_seconds = int((finished_at - started_at).total_seconds())
            snapshot_connection = None
            manifest = None
            process = None
            try:
                import psycopg
                snapshot_connection = await psycopg.AsyncConnection.connect(**RestoreDrill.connection_args(session.bind.url, database))
                await snapshot_connection.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
                async with snapshot_connection.cursor() as cursor:
                    await cursor.execute('SELECT pg_export_snapshot()')
                    snapshot_id = (await cursor.fetchone())[0]
                manifest = await RestoreDrill.inspect(snapshot_connection)
                command.append(f'--snapshot={snapshot_id}')
                process = await asyncio.create_subprocess_exec(
                    *command,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env={**os.environ, "PGPASSWORD": session.bind.url.password or ""},
                )
                stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=policy["timeout_seconds"])
            except (TimeoutError, asyncio.TimeoutError):
                if process is not None and process.returncode is None:
                    process.kill()
                if process is not None:
                    await process.communicate()
                path.unlink(missing_ok=True)
                record.status = "FAILED"
                record.message = f"备份超时（{policy['timeout_seconds']} 秒），归档已删除"
                await session.flush()
                return await cls.to_dict(record)
            except Exception as exc:
                path.unlink(missing_ok=True)
                record.status = "FAILED"
                record.message = f"备份失败：{type(exc).__name__}"[:500]
                await session.flush()
                return await cls.to_dict(record)

            finally:
                if process is not None and process.returncode is None:
                    process.kill()
                    await process.communicate()
                if snapshot_connection:
                    await snapshot_connection.close()

            output = (stderr or stdout).decode("utf-8", "ignore").strip()
            if process.returncode != 0 or not path.exists():
                path.unlink(missing_ok=True)
                record.status = "FAILED"
                record.message = (output or f"pg_dump 退出码 {process.returncode}")[:500]
                await session.flush()
                return await cls.to_dict(record)

            finished_at=datetime.now()
            record.finished_at=record.updated_time=finished_at
            record.duration_seconds=int((finished_at-started_at).total_seconds())
            record.size_bytes = path.stat().st_size
            record.sha256 = cls._sha256(path)
            if manifest:
                manifest['archive_sha256'] = record.sha256
                path.with_suffix('.manifest.json').write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')
            record.object_count = await cls._count_objects(restore_tool, path)
            record.table_count = len(
                (
                    await session.execute(
                        text(
                            """
                            SELECT table_name FROM information_schema.tables
                            WHERE table_schema = 'public' AND table_name LIKE 'xinlan\\_%' ESCAPE '\\'
                            """
                        )
                    )
                )
                .scalars()
                .all()
            )
            record.status = "SUCCESS"
            record.message = f"归档 {record.object_count} 个对象 · {_mb(record.size_bytes)} MB"
            await session.flush()
            await cls.enforce_retention(session, tenant_id)
            return await cls.to_dict(record)

    # ------------------------------------------------------------------
    # 查询 / 下载 / 演练 / 清理
    # ------------------------------------------------------------------

    @staticmethod
    async def to_dict(record: BackupRecordModel) -> dict:
        try:
            result=json.loads(record.drill_message or '{}')
            result=result if isinstance(result,dict) and result.get('kind')=='DATABASE_RESTORE' else None
        except (ValueError,TypeError):
            result=None
        return {
            "id": int(record.id),
            "backup_no": record.backup_no,
            "backup_type": record.backup_type,
            "status": record.status,
            "tool": record.tool,
            "db_name": record.db_name,
            "file_name": record.file_name,
            "size_bytes": record.size_bytes,
            "size_text": f"{_mb(record.size_bytes)} MB" if record.size_bytes else "—",
            "sha256": record.sha256,
            "object_count": record.object_count,
            "table_count": record.table_count,
            "rule_version": record.rule_version,
            "plan_version": record.plan_version,
            "operator_name": record.operator_name or "—",
            "message": record.message,
            "started_at": record.started_at,
            "finished_at": record.finished_at,
            "duration_seconds": record.duration_seconds,
            "drill_at": record.drill_at,
            "drill_status": record.drill_status,
            "drill_message": record.drill_message,
            "drill_by": record.drill_by,
            "drill_result": result,
            "file_exists": bool(record.file_path) and Path(record.file_path).exists(),
        }

    @classmethod
    async def list_backups(cls, session: AsyncSession, tenant_id: str, limit: int = 50) -> dict:
        rows = (
            await session.scalars(
                select(BackupRecordModel)
                .where(BackupRecordModel.tenant_id == tenant_id)
                .order_by(BackupRecordModel.id.desc())
                .limit(max(1, min(limit, 200)))
            )
        ).all()
        items = [await cls.to_dict(row) for row in rows]
        success = [item for item in items if item["status"] == "SUCCESS"]
        drilled = [item for item in items if item.get("drill_at")]
        drilled.sort(key=lambda item: item["drill_at"], reverse=True)
        return {
            "items": items,
            "total": len(items),
            "success_count": len(success),
            "total_size_bytes": sum(int(item["size_bytes"] or 0) for item in success),
            "latest_success": success[0] if success else None,
            "latest_drill": drilled[0] if drilled else None,
            "policy": await cls.policy(session),
        }

    @classmethod
    async def resolve_file(cls, session: AsyncSession, tenant_id: str, backup_id: int) -> tuple[BackupRecordModel, Path]:
        record = await session.get(BackupRecordModel, backup_id)
        if not record or str(record.tenant_id) != str(tenant_id):
            raise CustomException(msg="备份记录不存在", status_code=404)
        if record.status != "SUCCESS":
            raise CustomException(msg="只有成功归档才能下载或演练", status_code=409)
        path = Path(record.file_path)
        if path.resolve().parent != BACKUP_DIR.resolve() or not BACKUP_FILE_RE.fullmatch(path.name):
            raise CustomException(msg="备份路径不合法", status_code=400)
        if not path.is_file():
            raise CustomException(msg="备份文件已不在磁盘上（可能已过保留期）", status_code=404)
        return record, path

    @classmethod
    async def verify_drill(
        cls,
        session: AsyncSession,
        tenant_id: str,
        backup_id: int,
        *,
        operator_name: str | None = None,
    ) -> dict:
        """Accept a real isolated restore; start only after RUNNING metadata commits."""
        await session.execute(select(BackupRecordModel.id).where(BackupRecordModel.id==backup_id, BackupRecordModel.tenant_id==tenant_id).with_for_update())
        record, path = await cls.resolve_file(session, tenant_id, backup_id)
        if record.status != 'SUCCESS':
            raise CustomException(msg='仅成功备份可执行恢复演练', status_code=400)
        if any(not task.done() for task in _drill_tasks):
            raise CustomException(msg='已有恢复演练正在执行', status_code=409)
        if record.drill_status == 'RUNNING':
            raise CustomException(msg='该备份正在恢复演练，请等待完成', status_code=409)
        bin_dir = await get_param_value('xinlan_pg_bin_dir', session, default='')
        tool = cls._tool('pg_restore', bin_dir)
        policy = await cls.policy(session)
        record.drill_status, record.drill_at, record.drill_by = 'RUNNING', datetime.now(), operator_name
        record.drill_message = json.dumps({'kind':'DATABASE_RESTORE','stage':'QUEUED','cleanup':False},ensure_ascii=False)
        await session.flush()
        engine = session.bind
        digest = record.sha256
        def committed(sync_session):
            task = asyncio.create_task(cls._run_drill(engine, backup_id, tenant_id, path, tool, digest, policy['timeout_seconds']))
            _drill_tasks.add(task)
            task.add_done_callback(_drill_tasks.discard)
        after_commit(session, f'drill:{backup_id}', lambda: committed(None))
        return await cls.to_dict(record)

    @classmethod
    async def _run_drill(cls, engine, backup_id, tenant_id, path, tool, sha256, timeout):
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async def progress(result):
            async with factory.begin() as db:
                row = await db.get(BackupRecordModel, backup_id)
                if row and str(row.tenant_id) == str(tenant_id):
                    row.drill_status = result.get('status', 'RUNNING')
                    row.drill_message = json.dumps(result, ensure_ascii=False)
                    row.updated_time = datetime.now()
        try:
            await asyncio.wait_for(RestoreDrill.run(engine.url,path,tool,sha256,timeout,progress), timeout+180)
        except Exception as error:
            log.error('[备份] 恢复演练任务异常：{}', type(error).__name__)
            async with factory() as db:
                row=await db.get(BackupRecordModel,backup_id)
                previous=json.loads(row.drill_message or '{}') if row else {}
            previous.update(kind='DATABASE_RESTORE',stage='FINISHED',status='FAILED',cleanup=False,error='任务异常中断，请检查临时库清理状态')
            await progress(previous)

    @classmethod
    async def recover_drills(cls):
        """Recover recorded interrupted drills after a restart; never guess target names."""
        import psycopg
        from app.core.database import async_db_session
        async with async_db_session() as db:
            url=db.bind.url
            if url.get_backend_name()!='postgresql':
                return
            async with await psycopg.AsyncConnection.connect(**RestoreDrill.connection_args(url,'postgres'),autocommit=True) as maintenance:
                async with maintenance.cursor() as cur:
                    await cur.execute('SELECT pg_try_advisory_lock(8372, 1)')
                    if not (await cur.fetchone())[0]:
                        return  # Another process still owns a running drill.
                async with db.begin():
                    rows=(await db.scalars(select(BackupRecordModel).where(BackupRecordModel.drill_status=='RUNNING'))).all()
                    for row in rows:
                        data=json.loads(row.drill_message or '{}')
                        name=data.get('database')
                        cleaned=True
                        if name:
                            try:
                                await RestoreDrill.drop(maintenance,name,url.database)
                            except Exception:
                                cleaned=False
                        data.update(kind='DATABASE_RESTORE',stage='FINISHED',status='FAILED',cleanup=cleaned,error='服务重启中断演练；请重新执行')
                        row.drill_status='FAILED';row.drill_message=json.dumps(data,ensure_ascii=False)

    @classmethod
    async def enforce_retention(cls, session: AsyncSession, tenant_id: str) -> int:
        """保留最新 N 个成功归档（N=保留版本数），更早的删文件并把记录标为 EXPIRED。

        记录本身不删：审计要能看到「曾经备份过、后来被保留策略清掉」。
        """

        policy = await cls.policy(session)
        removed_orphans = await cls._remove_orphans(session)
        if removed_orphans:
            log.info(f"[备份] 清理无档案记录的孤儿归档 {removed_orphans} 个")
        keep = int(policy["keep_count"] or 0)
        if keep <= 0:
            return 0
        rows = (
            await session.scalars(
                select(BackupRecordModel)
                .where(BackupRecordModel.tenant_id == tenant_id)
                .where(BackupRecordModel.status == "SUCCESS")
                .order_by(BackupRecordModel.id.desc())
                .offset(keep)
            )
        ).all()
        for row in rows:
            archive=Path(row.file_path)
            if archive.parent.resolve()!=BACKUP_DIR.resolve() or not BACKUP_FILE_RE.fullmatch(archive.name):
                raise CustomException(msg='拒绝清理非备份目录文件',status_code=400)
            archive.unlink(missing_ok=True)
            archive.with_suffix('.manifest.json').unlink(missing_ok=True)
            row.status = "EXPIRED"
            row.message = f"超出保留版本数 {keep}，归档文件已删除"
            row.updated_time = datetime.now()
        if rows:
            await session.flush()
            log.info(f"[备份] 保留策略清理：{len(rows)} 个归档超出保留版本数 {keep}")
        return len(rows)

    @staticmethod
    async def _remove_orphans(session: AsyncSession) -> int:
        """删掉磁盘上没有任何档案记录、且已存在超过 1 小时的 .dump。

        只在「pg_dump 已落盘、但那次请求的事务最终回滚」时才会产生孤儿文件。
        留 1 小时缓冲是为了不误删另一个进程正在写、尚未提交的归档。
        """

        if not BACKUP_DIR.exists():
            return 0
        # 归档目录由所有租户共用，孤儿判定须保留任一租户登记的文件。
        known = set((await session.scalars(select(BackupRecordModel.file_name))).all())
        fresh_after = datetime.now() - timedelta(hours=1)
        removed = 0
        for path in BACKUP_DIR.glob("*.dump"):
            if path.name in known or not BACKUP_FILE_RE.match(path.name):
                continue
            if datetime.fromtimestamp(path.stat().st_mtime) > fresh_after:
                continue
            path.unlink(missing_ok=True)
            path.with_suffix('.manifest.json').unlink(missing_ok=True)
            removed += 1
        return removed

    @staticmethod
    async def run_scheduled_backup() -> None:
        """定时任务入口：按「备份频率 + 执行时间」跑一次整库备份。"""

        from app.core.database import async_db_session

        async with async_db_session() as session:
            async with session.begin():
                policy = await BackupService.policy(session)
                if not policy["enabled"]:
                    log.info("[备份] 自动备份开关为关，跳过本次")
                    return
                result = await BackupService.create_backup(
                    session,
                    tenant_id=BACKUP_OWNER_TENANT_ID,
                    backup_type="AUTO",
                    operator_name="系统定时任务",
                )
                log.info(f"[备份] 自动备份 {result['status']}：{result['backup_no']} {result['message']}")


def _mb(size: int | None) -> float:
    return round((int(size or 0)) / 1024 / 1024, 2)
