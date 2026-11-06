"""Xinlan 排产就绪性（资源齐套 + 设备完备）接口。

路由在 ``app/plugin/init_app.py`` 中显式注册：``module_xinlan`` → ``/xinlan``，
配合本文件的 ``prefix="/readiness"``，最终路径为
``GET /api/v1/xinlan/readiness/plans/{plan_id}``。
"""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import ResponseSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schema import PlanReadiness
from .service import ReadinessService

ReadinessRouter = APIRouter(
    route_class=OperationLogRoute,
    prefix="/readiness",
    tags=["Xinlan 排产就绪性"],
)

# 就绪性只读判定，复用排产查询权限，避免新增权限点导致前端 403
_QUERY = "module_xinlan:schedule:query"


@ReadinessRouter.get("/plans/{plan_id}", summary="查询排产方案各批次就绪性")
async def get_plan_readiness_controller(
    plan_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission([_QUERY]))],
) -> ResponseSchema[PlanReadiness]:
    return ResponseSchema(
        data=await ReadinessService.plan_readiness(db, auth.tenant_id, plan_id),
        msg="排产就绪性查询成功",
    )


__all__ = ["ReadinessRouter"]
