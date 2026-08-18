from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import ResponseSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schema import (
    SalesOrderCreateSchema,
    SalesOrderLineCreateSchema,
    SalesOrderLineOutSchema,
    SalesOrderLineUpdateSchema,
    SalesOrderOutSchema,
    SalesOrderQueryParam,
    SalesOrderUpdateSchema,
)
from .service import SalesOrderService

SalesOrderRouter = APIRouter(
    route_class=OperationLogRoute,
    prefix="/orders",
    tags=["订单管理"],
)


@SalesOrderRouter.get("", summary="查询订单列表")
async def get_sales_order_list_controller(
    search: Annotated[SalesOrderQueryParam, Depends()],
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:order:query"])),
    ],
) -> ResponseSchema[list[SalesOrderOutSchema]]:
    rows = await SalesOrderService.get_list_service(
        session=db,
        tenant_id=auth.tenant_id,
        sales_order_no=search.sales_order_no,
        customer_id=search.customer_id,
        status=search.status,
    )
    return ResponseSchema(data=rows, msg="订单列表查询成功")


@SalesOrderRouter.get("/{order_id}", summary="查询订单详情")
async def get_sales_order_detail_controller(
    order_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:order:query"])),
    ],
) -> ResponseSchema[SalesOrderOutSchema]:
    row = await SalesOrderService.get_detail_service(db, auth.tenant_id, order_id)
    if row is None:
        raise HTTPException(status_code=404, detail="订单不存在")
    return ResponseSchema(data=row, msg="订单详情查询成功")


@SalesOrderRouter.post("", summary="新增订单")
async def create_sales_order_controller(
    data: SalesOrderCreateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:order:create"])),
    ],
) -> ResponseSchema[SalesOrderOutSchema]:
    row = await SalesOrderService.create_service(db, auth.tenant_id, data)
    return ResponseSchema(data=row, msg="订单新增成功")


@SalesOrderRouter.put("/{order_id}", summary="修改订单")
async def update_sales_order_controller(
    order_id: int,
    data: SalesOrderUpdateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:order:update"])),
    ],
) -> ResponseSchema[SalesOrderOutSchema]:
    row = await SalesOrderService.update_service(db, auth.tenant_id, order_id, data)
    if row is None:
        raise HTTPException(status_code=404, detail="订单不存在")
    return ResponseSchema(data=row, msg="订单修改成功")


@SalesOrderRouter.delete("/{order_id}", summary="取消订单")
async def deactivate_sales_order_controller(
    order_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:order:delete"])),
    ],
) -> ResponseSchema[SalesOrderOutSchema]:
    row = await SalesOrderService.deactivate_service(db, auth.tenant_id, order_id)
    if row is None:
        raise HTTPException(status_code=404, detail="订单不存在")
    return ResponseSchema(data=row, msg="订单已取消")


@SalesOrderRouter.get(
    "/{order_id}/lines",
    summary="查询订单明细",
)
async def get_sales_order_lines_controller(
    order_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:order:query"])),
    ],
) -> ResponseSchema[list[SalesOrderLineOutSchema]]:
    rows = await SalesOrderService.get_lines_service(db, auth.tenant_id, order_id)
    if rows is None:
        raise HTTPException(status_code=404, detail="订单不存在")
    return ResponseSchema(data=rows, msg="订单明细查询成功")


@SalesOrderRouter.post(
    "/{order_id}/lines",
    summary="新增订单明细",
)
async def create_sales_order_line_controller(
    order_id: int,
    data: SalesOrderLineCreateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:order:create"])),
    ],
) -> ResponseSchema[SalesOrderLineOutSchema]:
    row = await SalesOrderService.create_line_service(
        db, auth.tenant_id, order_id, data
    )
    return ResponseSchema(data=row, msg="订单明细新增成功")


@SalesOrderRouter.put(
    "/{order_id}/lines/{line_id}",
    summary="修改订单明细",
)
async def update_sales_order_line_controller(
    order_id: int,
    line_id: int,
    data: SalesOrderLineUpdateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:order:update"])),
    ],
) -> ResponseSchema[SalesOrderLineOutSchema]:
    row = await SalesOrderService.update_line_service(
        db, auth.tenant_id, order_id, line_id, data
    )
    if row is None:
        raise HTTPException(status_code=404, detail="订单明细不存在")
    return ResponseSchema(data=row, msg="订单明细修改成功")


@SalesOrderRouter.delete(
    "/{order_id}/lines/{line_id}",
    summary="取消订单明细",
)
async def deactivate_sales_order_line_controller(
    order_id: int,
    line_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:order:delete"])),
    ],
) -> ResponseSchema[SalesOrderLineOutSchema]:
    row = await SalesOrderService.deactivate_line_service(
        db, auth.tenant_id, order_id, line_id
    )
    if row is None:
        raise HTTPException(status_code=404, detail="订单明细不存在")
    return ResponseSchema(data=row, msg="订单明细已取消")
