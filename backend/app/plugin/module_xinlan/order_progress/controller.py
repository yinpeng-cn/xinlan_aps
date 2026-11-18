from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import ResponseSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schema import OrderProgressOutSchema
from .service import OrderProgressService


OrderProgressRouter = APIRouter(
    route_class=OperationLogRoute,
    prefix="/order-progress",
    tags=["订单进度跟踪"],
)


@OrderProgressRouter.get("", summary="查询订单进度跟踪")
async def get_order_progress_list_controller(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        # 进度是订单查询的只读延伸，沿用已有订单查询权限，避免新增权限后管理员还要重新授权。
        Depends(AuthPermission(["module_xinlan:order:query"])),
    ],
    sales_order_no: Annotated[str | None, Query(description="订单号模糊查询")] = None,
    view: Annotated[str, Query(description="查询口径：sales 销售订单汇总，production 生产订单逐单")] = "sales",
) -> ResponseSchema[list[OrderProgressOutSchema]]:
    rows = await OrderProgressService.get_list_service(
        db, auth.tenant_id, sales_order_no, production_only=view == "production"
    )
    return ResponseSchema(data=rows, msg="订单进度查询成功")
