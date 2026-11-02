from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import ResponseSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .backup import BackupService
from .service import IntegrationService
from .incremental_sync import IncrementalSyncService

IntegrationRouter = APIRouter(route_class=OperationLogRoute, tags=["Xinlan集成观测"])

CSV_HEADERS = {"Content-Disposition": 'attachment; filename="xinlan_table_export.csv"'}


@IntegrationRouter.post("/integration/incremental-sync", summary="触发运营数据增量同步")
async def start_incremental_sync(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:sync:execute"]))],
) -> ResponseSchema[dict]:
    run = await IncrementalSyncService.start(auth.user.id if auth.user else None)
    return ResponseSchema(data=run, msg="同步任务已受理，请查询执行结果")


@IntegrationRouter.get("/integration/incremental-sync/{run_id}", summary="查询运营数据增量同步任务")
async def incremental_sync_status(
    run_id: UUID,
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:sync:execute"]))],
) -> ResponseSchema[dict]:
    return ResponseSchema(data=await IncrementalSyncService.status(run_id), msg="同步任务状态查询成功")


class BackupPolicySchema(BaseModel):
    """设置页「自动备份策略」提交体；三项都可缺省，只提交要改的项。"""

    frequency: str | None = Field(default=None, description="daily / weekly / monthly")
    time: str | None = Field(default=None, description="执行时间 HH:MM")
    keep_count: int | None = Field(default=None, description="保留版本数")


@IntegrationRouter.get("/integration/etl", summary="查询数据同步记录")
async def etl_runs(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:sync:query"]))],
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
    stage: str | None = None,
    status: str | None = None,
    keyword: str | None = None,
) -> ResponseSchema[dict]:
    return ResponseSchema(
        data=await IntegrationService.etl_overview(db, auth.tenant_id, limit=limit, stage=stage, status=status, keyword=keyword),
        msg="数据同步记录查询成功",
    )


@IntegrationRouter.get("/integration/sync-overview", summary="查询数据同步总览")
async def sync_overview(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:sync:query"]))],
) -> ResponseSchema[dict]:
    return ResponseSchema(data=await IntegrationService.sync_overview(db, auth.tenant_id), msg="数据同步总览查询成功")


@IntegrationRouter.get("/integration/audit", summary="查询审计日志聚合")
async def audit_page(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:log:query"]))],
    page_no: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    keyword: str | None = None,
    module: str | None = None,
    risk: str | None = None,
    result: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> ResponseSchema[dict]:
    search = {
        "page_no": page_no,
        "page_size": page_size,
        "keyword": keyword,
        "module": module,
        "risk": risk,
        "result": result,
        "date_from": f"{date_from} 00:00:00" if date_from else None,
        "date_to": f"{date_to} 23:59:59" if date_to else None,
    }
    return ResponseSchema(data=await IntegrationService.audit_page(db, auth.tenant_id, search), msg="审计日志查询成功")


@IntegrationRouter.get("/integration/snapshot", summary="查询数据库快照信息")
async def snapshot(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:sync:query"]))],
) -> ResponseSchema[dict]:
    return ResponseSchema(data=await IntegrationService.db_snapshot(db, auth.tenant_id), msg="数据库快照信息查询成功")


@IntegrationRouter.get("/integration/export/{table_name}", summary="导出业务表CSV")
async def export_table(
    table_name: str,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:sync:query"]))],
) -> Response:
    csv_text = await IntegrationService.export_csv(db, auth.tenant_id, table_name)
    return Response(content=csv_text, media_type="text/csv; charset=utf-8", headers=CSV_HEADERS)


@IntegrationRouter.get("/integration/backups", summary="查询备份档案")
async def list_backups(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:backup:query"]))],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> ResponseSchema[dict]:
    return ResponseSchema(data=await BackupService.list_backups(db, auth.tenant_id, limit=limit), msg="备份档案查询成功")


@IntegrationRouter.put("/integration/backup/policy", summary="保存自动备份策略")
async def save_backup_policy(
    data: BackupPolicySchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:backup:create"]))],
) -> ResponseSchema[dict]:
    policy = await BackupService.save_policy(
        db,
        auth.tenant_id,
        frequency=data.frequency,
        time_text=data.time,
        keep_count=data.keep_count,
    )
    return ResponseSchema(
        data=policy,
        msg=f"策略已保存：{policy['frequency_text']} {policy['time']}，保留 {policy['keep_count']} 个版本（下次 {policy['next_run']:%Y-%m-%d %H:%M}）",
    )


@IntegrationRouter.post("/integration/backup", summary="创建整库备份")
async def create_backup(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:backup:create"]))],
) -> ResponseSchema[dict]:
    record = await BackupService.create_backup(
        db,
        auth.tenant_id,
        backup_type="MANUAL",
        operator_id=auth.user.id if auth.user else None,
        operator_name=(auth.user.name or auth.user.username) if auth.user else "—",
    )
    if record["status"] != "SUCCESS":
        # 不能抛异常：抛了会把刚写入的 FAILED 记录一起回滚掉，备份档案就丢了。
        return ResponseSchema(data=record, msg=f"备份失败：{record['message']}", success=False)
    return ResponseSchema(data=record, msg="整库备份已完成")


@IntegrationRouter.get("/integration/backup/{backup_id}/download", summary="下载备份归档")
async def download_backup(
    backup_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:backup:download"]))],
) -> FileResponse:
    record, path = await BackupService.resolve_file(db, auth.tenant_id, backup_id)
    return FileResponse(
        path=str(path),
        filename=record.file_name,
        media_type="application/octet-stream",
    )


@IntegrationRouter.post("/integration/backup/{backup_id}/verify", summary="校验备份归档（不执行恢复）")
async def verify_backup(
    backup_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:backup:verify"]))],
) -> ResponseSchema[dict]:
    record = await BackupService.verify_drill(
        db,
        auth.tenant_id,
        backup_id,
        operator_name=(auth.user.name or auth.user.username) if auth.user else "—",
    )
    return ResponseSchema(data=record, success=record["drill_status"] == "OK",
        msg="归档校验通过（未执行数据库恢复）" if record["drill_status"] == "OK" else f"归档校验失败：{record['drill_message']}")
