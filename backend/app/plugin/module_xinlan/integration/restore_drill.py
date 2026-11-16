"""Restore an internal archive into a uniquely named disposable PostgreSQL database."""
import asyncio
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from uuid import uuid4

import psycopg
from psycopg import sql

PREFIX = 'xinlan_drill_'
NAME_RE = re.compile(r'^xinlan_drill_[0-9a-f]{32}$')


class RestoreDrill:
    @staticmethod
    async def command(arguments, password, timeout):
        process = await asyncio.create_subprocess_exec(*arguments, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, env={**os.environ, 'PGPASSWORD': password})
        try:
            out, err = await asyncio.wait_for(process.communicate(), timeout)
        except BaseException:
            if process.returncode is None:
                process.kill()
            await process.communicate()
            raise
        if process.returncode:
            # No connection URLs or password-bearing arguments enter errors.
            detail=(err or out).decode('utf-8','replace')[-1200:]
            if password:
                detail=detail.replace(password,'[REDACTED]')
            raise RuntimeError('恢复工具执行失败：'+detail)

    @staticmethod
    def connection_args(url, database):
        return dict(host=url.host or 'localhost',port=url.port or 5432,
            user=url.username,password=url.password,dbname=database,connect_timeout=15)

    @classmethod
    async def drop(cls, connection, name, source):
        if not NAME_RE.fullmatch(name) or name == source:
            raise RuntimeError('拒绝清理非演练数据库')
        await connection.execute('SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()', (name,))
        await connection.execute(sql.SQL('DROP DATABASE IF EXISTS {}').format(sql.Identifier(name)))

    @staticmethod
    async def inspect(connection):
        """Content fingerprints use every row, independent of physical row order."""
        async with connection.cursor() as cursor:
            await cursor.execute("SET LOCAL TIME ZONE 'UTC'")
            await cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")
            tables=[r[0] for r in await cursor.fetchall()]
            result={}
            for table in tables:
                # Internal restore metadata is recorded after the archive snapshot.
                if table in {'xinlan_backup_record','apscheduler_jobs'}:
                    continue
                await cursor.execute(sql.SQL('SELECT count(*), coalesce(sum(hashtextextended(to_jsonb(t)::text, 0)::numeric),0)::text FROM public.{} t').format(sql.Identifier(table)))
                count,fingerprint=await cursor.fetchone()
                result[table]={'rows':count,'fingerprint':fingerprint}
            await cursor.execute("SELECT count(*) FROM pg_constraint c JOIN pg_namespace n ON n.oid=c.connamespace WHERE n.nspname='public' AND NOT c.convalidated")
            invalid_constraints=(await cursor.fetchone())[0]
            await cursor.execute("SELECT count(*) FROM pg_index i JOIN pg_class t ON t.oid=i.indrelid JOIN pg_namespace n ON n.oid=t.relnamespace WHERE n.nspname='public' AND NOT i.indisvalid")
            invalid_indexes=(await cursor.fetchone())[0]
            links={}
            await cursor.execute("SELECT table_name,column_name FROM information_schema.columns WHERE table_schema='public'")
            columns=set(await cursor.fetchall())
            for child,field,parent in [('xinlan_production_batch','production_order_id','xinlan_production_order'),('xinlan_schedule_task_batch','batch_id','xinlan_production_batch'),('xinlan_schedule_task_batch','task_id','xinlan_schedule_task'),('xinlan_resource_reservation','task_id','xinlan_schedule_task'),('sys_role_menus','role_id','sys_role')]:
                if (child,field) in columns and (parent,'id') in columns:
                    query=sql.SQL('SELECT count(*) FROM public.{} c WHERE c.{} IS NOT NULL AND NOT EXISTS(SELECT 1 FROM public.{} p WHERE p.id=c.{})').format(sql.Identifier(child),sql.Identifier(field),sql.Identifier(parent),sql.Identifier(field))
                    await cursor.execute(query)
                    links[child+'.'+field]=(await cursor.fetchone())[0]
        return {'tables':result,'relationships':links,'invalid_constraints':invalid_constraints,'invalid_indexes':invalid_indexes}

    @classmethod
    async def run(cls, url, path, restore_tool, expected_sha, timeout, progress):
        name=PREFIX+uuid4().hex
        report={'kind':'DATABASE_RESTORE','database':name,'started_at':datetime.now(timezone.utc).isoformat(),
            'stage':'PRECHECK','checks':[],'cleanup':False}
        connection=None;created=False
        async def publish(stage):
            report['stage']=stage
            await progress(dict(report))
        try:
            if not expected_sha:
                raise RuntimeError('备份缺少SHA256，不能执行恢复演练')
            def digest():
                with path.open('rb') as f:
                    value=hashlib.sha256()
                    for block in iter(lambda:f.read(1024*1024),b''):
                        value.update(block)
                    return value.hexdigest()
            if await asyncio.to_thread(digest)!=expected_sha:
                raise RuntimeError('SHA256不匹配，归档可能已损坏')
            connection=await psycopg.AsyncConnection.connect(**cls.connection_args(url,'postgres'),autocommit=True)
            async with connection.cursor() as cursor:
                await cursor.execute('SELECT pg_try_advisory_lock(8372, 1)')
                if not (await cursor.fetchone())[0]:
                    raise RuntimeError('已有恢复演练正在执行，请稍后再试')
            # Persist target before creating it, so restart recovery knows the exact name.
            await publish('CREATING')
            created=True
            await connection.execute(sql.SQL('CREATE DATABASE {} TEMPLATE template0').format(sql.Identifier(name)))
            created=True
            await publish('RESTORING')
            await cls.command([restore_tool,f'--host={url.host or "localhost"}',f'--port={url.port or 5432}',
                f'--username={url.username}',f'--dbname={name}','--no-password','--no-owner','--no-acl',
                '--exit-on-error',str(path)],url.password or '',timeout)
            await publish('CHECKING')
            async with await psycopg.AsyncConnection.connect(**cls.connection_args(url,name)) as restored:
                await restored.execute("SET LOCAL statement_timeout = '120s'")
                snapshot=await cls.inspect(restored)
            if not snapshot['tables']:
                raise RuntimeError('恢复后没有可核验的数据表')
            report['invalid_constraints']=snapshot['invalid_constraints']
            report['invalid_indexes']=snapshot['invalid_indexes']
            if snapshot['invalid_indexes']:
                raise RuntimeError('恢复后存在无效索引')
            manifest_path=path.with_suffix('.manifest.json')
            if manifest_path.exists():
                manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
                if manifest.get('archive_sha256') != expected_sha:
                    raise RuntimeError('归档与数据核验清单不匹配')
                mismatches=[table for table,value in manifest['tables'].items() if snapshot['tables'].get(table)!=value]
                if mismatches or set(snapshot['tables'])!=set(manifest['tables']) or snapshot['relationships']!=manifest.get('relationships',{}) or snapshot['invalid_constraints']!=manifest.get('invalid_constraints',0):
                    raise RuntimeError('归档数据核对不一致：'+','.join(mismatches[:10]))
                report['checks'].append('与备份一致性快照逐表比对行数及内容指纹通过')
                report['assurance']='SNAPSHOT_MATCH'
            else:
                # Never compare an old archive with the changing live database.
                report['checks'].append('旧归档无快照清单：已验证真实恢复、逐表读取及约束索引；不宣称与历史源库逐行一致')
                report['assurance']='RESTORED_READABLE'
            report['checks'].extend(['pg_restore实际恢复成功','所有数据表可完整读取','约束状态已检查、索引有效'])
            report['table_count']=len(snapshot['tables'])
            report['row_count']=sum(v['rows'] for v in snapshot['tables'].values())
            report['tables']=snapshot['tables']
            report['relationships']=snapshot['relationships']
            report['warnings']=([f"存在{snapshot['invalid_constraints']}条历史未验证约束，不等同于全部业务一致性通过"] if snapshot['invalid_constraints'] else [])+[f'{key}存在{count}条引用风险，需业务核对' for key,count in snapshot['relationships'].items() if count]
            report['status']='OK'
        except asyncio.CancelledError:
            report['status']='FAILED';report['error']='恢复演练被中断'
            raise
        except Exception as error:
            report['status']='FAILED';report['error']=str(error).replace(url.password or '\x00','[REDACTED]')[:1500]
        finally:
            if connection:
                try:
                    if created:
                        await asyncio.shield(cls.drop(connection,name,url.database))
                    report['cleanup']=True
                except Exception:
                    report['status']='FAILED';report['cleanup']=False
                    report['error']='演练临时库清理失败，需重试清理；不判为通过'
                finally:
                    await connection.close()
            else:
                report['cleanup']=True  # No temporary database was created.
            report['stage']='FINISHED';report['finished_at']=datetime.now(timezone.utc).isoformat()
            await progress(report)
        return report
