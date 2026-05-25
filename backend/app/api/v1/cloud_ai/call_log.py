"""
调用日志与统计查询接口 - 规范第8节

接口：
  GET /call-logs                    - 查询调用日志列表（分页）
  GET /call-logs/{request_id}       - 查询调用日志详情
  GET /stat/daily                   - 日统计查询
  GET /stat/tenant-summary          - 租户汇总统计
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy import func, select

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission
from app.core.router_class import OperationLogRoute
from app.cloud_ai.models import AiCallLog, AiCallStatDaily
from app.cloud_ai import repository

CallLogRouter = APIRouter(route_class=OperationLogRoute, prefix="/call-logs", tags=["AI调用日志"])
StatRouter = APIRouter(route_class=OperationLogRoute, prefix="/stat", tags=["AI调用统计"])


# =============================================================================
# 调用日志
# =============================================================================

@CallLogRouter.get("", summary="查询调用日志")
async def list_call_logs(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:call-log:query"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    tenant_id: str = Query(default="", description="租户ID，对应sys_tenant.tenant_id"),
    function_code: str = Query(default="", description="功能编码"),
    call_status: str = Query(default="", description="调用状态(success/failed/blocked/timeout)"),
) -> JSONResponse:
    filters = []
    if tenant_id:
        filters.append(AiCallLog.tenant_id == tenant_id)
    if function_code:
        filters.append(AiCallLog.function_code == function_code)
    if call_status:
        filters.append(AiCallLog.call_status == call_status)
    data = await repository.page_list(auth.db, AiCallLog, page_no, page_size, filters=filters, auth=auth)
    return SuccessResponse(data=data, msg="查询成功")


@CallLogRouter.get("/{request_id}", summary="查询调用日志详情")
async def get_call_log(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:call-log:query"]))],
    request_id: str,
) -> JSONResponse:
    obj = await repository.get_one(auth.db, AiCallLog, [AiCallLog.request_id == request_id], auth=auth)
    return SuccessResponse(data=repository._row_to_dict(obj) if obj else None, msg="查询成功")


# =============================================================================
# 调用统计
# =============================================================================

@StatRouter.get("/daily", summary="日统计查询")
async def list_daily_stats(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:call-stat:query"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    tenant_id: str = Query(default="", description="租户ID，对应sys_tenant.tenant_id"),
) -> JSONResponse:
    filters = []
    if tenant_id:
        filters.append(AiCallStatDaily.tenant_id == tenant_id)
    data = await repository.page_list(auth.db, AiCallStatDaily, page_no, page_size, filters=filters, auth=auth)
    return SuccessResponse(data=data, msg="查询成功")


@StatRouter.get("/tenant-summary", summary="租户汇总统计")
async def tenant_summary(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:call-stat:query"]))],
) -> JSONResponse:
    # 非超管只看自己租户的汇总
    tenant_filter = []
    if auth.user and not auth.user.is_superuser and auth.tenant_id:
        tenant_filter = [AiCallStatDaily.tenant_id == auth.tenant_id]
    stmt = select(
        AiCallStatDaily.tenant_id,
        func.sum(AiCallStatDaily.total_count).label("total_calls"),
        func.sum(AiCallStatDaily.success_count).label("success_calls"),
        func.sum(AiCallStatDaily.failed_count).label("failed_calls"),
        func.sum(AiCallStatDaily.blocked_count).label("blocked_calls"),
    ).where(AiCallStatDaily.deleted == False, *tenant_filter).group_by(AiCallStatDaily.tenant_id)
    result = await auth.db.execute(stmt)
    rows = result.all()
    data = [
        {
            "tenant_id": r.tenant_id,
            "total_calls": int(r.total_calls or 0),
            "success_calls": int(r.success_calls or 0),
            "failed_calls": int(r.failed_calls or 0),
            "blocked_calls": int(r.blocked_calls or 0),
        }
        for r in rows
    ]
    return SuccessResponse(data=data, msg="查询成功")
