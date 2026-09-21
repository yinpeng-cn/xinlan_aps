import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import ResponseSchema
from app.core.dependencies import AuthPermission, db_getter, redis_getter
from app.core.redis_crud import RedisCURD
from app.core.router_class import OperationLogRoute

from .schema import (
    MarketingImportRequestSchema,
    MarketingImportResultSchema,
    OriginalOrderConfirmRequestSchema,
    OriginalOrderConfirmResultSchema,
    SalesOrderCreateSchema,
    SalesOrderLineCreateSchema,
    SalesOrderLineOutSchema,
    SalesOrderLineUpdateSchema,
    SalesOrderOutSchema,
    SalesOrderQueryParam,
    SalesOrderUpdateSchema,
)
from .service import OriginalOrderService, SalesOrderService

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


@SalesOrderRouter.post(
    "/import-from-marketing",
    summary="从营销智能推荐系统拉取拆单结果",
)
async def import_from_marketing_controller(
    data: MarketingImportRequestSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:order:create"])),
    ],
) -> ResponseSchema[MarketingImportResultSchema]:
    """按订单号主动从营销系统拉取拆单结果，upsert 落库到本地订单链路表。

    请求体：sales_order_no（单个）或 order_nos（批量），可选 force=true
    覆盖已有批次的订单（默认拒绝覆盖）。

    Mock 模式：MARKETING_MOCK=true 或 MARKETING_BASE_URL 为空时从本地 mock_data 取。
    Live 模式：调用 {MARKETING_BASE_URL}/sales-orders/{order_no}/split-result。
    """
    result = await SalesOrderService.import_from_marketing_service(
        session=db,
        tenant_id=auth.tenant_id,
        request=data,
        user_id=auth.user.id if auth.user else None,
    )
    return ResponseSchema(data=result, msg="营销拆单结果导入完成")


@SalesOrderRouter.get(
    "/original-orders/claim",
    summary="查询待推送的 ERP 原始订单（只读，不改变状态）",
)
async def get_pending_original_orders_controller(
    db: Annotated[AsyncSession, Depends(db_getter)],
    redis: Annotated[Redis | None, Depends(redis_getter)],
    limit: Annotated[
        int,
        Query(ge=1, le=1000, description="单次最多返回的条数，默认 200"),
    ] = 200,
) -> ResponseSchema[list[dict[str, Any]]]:
    """供 node-red 定时（如每 2 小时）调用。

    - 返回所有待推送的原始订单（sync_status=1，按 id 顺序，最多 limit 条）；
    - 只读接口：查询多少次都返回同样内容，不修改任何数据；
      状态变更由后续环节（node-red 处理完确认后）负责；
    - 不设鉴权（同一公司内网系统间调用），表结构见
      backend/sql/manual/028_xinlan_original_order.sql。
    """
    cache = RedisCURD(redis) if redis else None
    cache_key = f"xinlan:orders:original:pending:{limit}"
    rows = None
    if cache:
        cached = await cache.get(cache_key)
        if cached:
            try:
                rows = json.loads(cached) if isinstance(cached, str) else cached
            except (TypeError, json.JSONDecodeError):
                rows = None
    if rows is None:
        rows = await OriginalOrderService.get_pending_service(db, limit)
        if cache:
            # 3 秒短缓存只用于削峰，避免外部同步或确认后长期读到旧状态。
            await cache.set(cache_key, rows, expire=3)
    msg = (
        f"待推送的原始订单共 {len(rows)} 条"
        if rows
        else "当前没有待推送的原始订单"
    )
    return ResponseSchema(data=rows, msg=msg)


@SalesOrderRouter.post(
    "/original-orders/confirm",
    summary="批量确认原始订单已推送（按订单号置为已推送）",
)
async def confirm_original_orders_controller(
    data: OriginalOrderConfirmRequestSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    redis: Annotated[Redis | None, Depends(redis_getter)],
) -> ResponseSchema[OriginalOrderConfirmResultSchema]:
    """推送成功后的回传接口：把传入订单号的状态改成 2（已推送）。

    - 请求体：{"order_nos": ["MW261982", ...]}（单个订单也传列表）；
    - 把这些订单的 sync_status 从 1（待推送）改成 2（已推送），之后
      查询接口 /original-orders/claim 不会再返回它们；
    - 幂等：已经是 2 的订单重复传入不会报错；表里不存在的订单号在
      not_found_order_nos 里单独返回；
    - 不设鉴权（同一公司内网系统间调用）。
    """
    result = await OriginalOrderService.confirm_pushed_service(db, data.order_nos)
    if redis:
        cache = RedisCURD(redis)
        keys = await cache.get_keys("xinlan:orders:original:pending:*")
        if keys:
            await cache.delete(*keys)
    msg = (
        f"已更新 {result['updated_count']} 条订单为已推送"
        if result["updated_count"]
        else "没有需要更新的订单（可能已是已推送状态）"
    )
    return ResponseSchema(data=result, msg=msg)
