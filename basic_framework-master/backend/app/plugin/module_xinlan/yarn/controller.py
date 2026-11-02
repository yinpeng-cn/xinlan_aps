from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import ResponseSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .arrivals import PurchaseArrivals
from .schema import (
    LeftoverYarnOutSchema,
    PurchaseArrivalPlansSchema,
    PurchasePlanOutSchema,
    PurchasePlanUpdateSchema,
    PurchasePlanUpsertSchema,
    PurchaseReceiptCreateSchema,
    YarnDashboardOutSchema,
    YarnQueryParam,
    YarnTransitOutSchema,
)
from .service import YarnService
from .policy import InventoryPolicy, InventoryPolicyUpdate

YarnRouter = APIRouter(
    route_class=OperationLogRoute,
    prefix="/yarn",
    tags=["鑫兰纱线管理"],
)


def authenticated_actor(auth: AuthSchema) -> dict:
    user = auth.user
    if user is None or not user.id or not user.username:
        raise HTTPException(status_code=401, detail="缺少真实认证用户")
    return {"id": user.id, "username": user.username}


@YarnRouter.get("/dashboard", summary="查询纱线管理页面数据")
async def get_yarn_dashboard_controller(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:yarn:query"]))],
) -> ResponseSchema[YarnDashboardOutSchema]:
    # 前端原页面一次需要四块数据：库存、采购待到、筒脚料、采购计划。
    data = await YarnService.dashboard(db, auth.tenant_id)
    return ResponseSchema(data=data, msg="纱线管理页面数据查询成功")


@YarnRouter.get("/inventory", summary="查询纱线库存预警")
async def get_yarn_inventory_controller(
    search: Annotated[YarnQueryParam, Depends()],
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:yarn:query"]))],
) -> ResponseSchema[list[dict]]:
    rows = await YarnService.inventory_list(db, auth.tenant_id, search.keyword)
    return ResponseSchema(data=rows, msg="纱线库存预警查询成功")


@YarnRouter.get("/transits", summary="查询采购待到")
async def get_yarn_transit_controller(
    search: Annotated[YarnQueryParam, Depends()],
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:yarn:query"]))],
) -> ResponseSchema[list[YarnTransitOutSchema]]:
    rows = await YarnService.transit_list(db, auth.tenant_id, search.status)
    return ResponseSchema(data=rows, msg="采购待到查询成功")


@YarnRouter.put('/inventory/{material_id}/policy', summary='调整纱线安全库存与采购提前期')
async def update_inventory_policy(
    material_id: int, data: InventoryPolicyUpdate,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(['module_xinlan:yarn:update']))],
) -> ResponseSchema[dict]:
    row = await InventoryPolicy.save(db, auth.tenant_id, material_id, data, authenticated_actor(auth))
    return ResponseSchema(data=row, msg='安全库存参数已保存')


@YarnRouter.get('/transits/{transit_id}', summary='查询采购分批计划及实际到货')
async def transit_detail_controller(
    transit_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(['module_xinlan:yarn:query']))],
) -> ResponseSchema[dict]:
    return ResponseSchema(data=await PurchaseArrivals.detail(db, auth.tenant_id, transit_id))


@YarnRouter.put('/transits/{transit_id}/arrival-plans', summary='保存采购分批到货计划')
async def transit_plans_controller(
    transit_id: int, data: PurchaseArrivalPlansSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(['module_xinlan:yarn:update']))],
) -> ResponseSchema[dict]:
    return ResponseSchema(data=await PurchaseArrivals.save(db, auth.tenant_id, transit_id, data), msg='分批到货计划已保存')


@YarnRouter.get("/leftovers", summary="查询筒脚料库存")
async def get_yarn_leftover_controller(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:yarn:query"]))],
) -> ResponseSchema[list[LeftoverYarnOutSchema]]:
    rows = await YarnService.leftover_list(db, auth.tenant_id)
    return ResponseSchema(data=rows, msg="筒脚料库存查询成功")


@YarnRouter.get("/purchase-plans", summary="查询采购计划")
async def get_yarn_purchase_plan_controller(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:yarn:query"]))],
) -> ResponseSchema[list[PurchasePlanOutSchema]]:
    rows = await YarnService.purchase_plan_list(db, auth.tenant_id)
    return ResponseSchema(data=rows, msg="采购计划查询成功")


@YarnRouter.post("/sync/{scope}", summary="同步纱线管理数据")
async def sync_yarn_controller(
    scope: str,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:yarn:query"]))],
) -> ResponseSchema[dict]:
    # 现在还没有真实 ERP/WMS 对接资料，所以同步=重新读取 PostgreSQL 当前数据。
    result = await YarnService.sync_service(db, auth.tenant_id, scope)
    return ResponseSchema(data=result, msg="纱线管理数据同步成功")


@YarnRouter.post("/purchase-plans", summary="创建服务器UUID采购计划或更新已有草稿")
async def upsert_yarn_purchase_plan_controller(
    data: PurchasePlanUpsertSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:yarn:create"]))],
) -> ResponseSchema[PurchasePlanOutSchema]:
    plan = await YarnService.upsert_purchase_plan(db, auth.tenant_id, data, authenticated_actor(auth))
    return ResponseSchema(data=plan, msg="采购计划保存成功")


@YarnRouter.put("/purchase-plans/{plan_no}", summary="修改采购计划状态")
async def update_yarn_purchase_plan_controller(
    plan_no: str,
    data: PurchasePlanUpdateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:yarn:update"]))],
) -> ResponseSchema[PurchasePlanOutSchema]:
    plan = await YarnService.update_purchase_plan(db, auth.tenant_id, plan_no, data, authenticated_actor(auth))
    if plan is None:
        raise HTTPException(status_code=404, detail="采购计划不存在")
    return ResponseSchema(data=plan, msg="采购计划修改成功")


@YarnRouter.post("/purchase-plans/{plan_no}/receipts", summary="确认采购到货并入库")
async def receive_yarn_purchase_plan_controller(
    plan_no: str,
    data: PurchaseReceiptCreateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:yarn:update"]))],
) -> ResponseSchema[dict]:
    # 一次请求同时更新采购计划和库存；任一环节失败时，db_getter 会回滚整次操作。
    result = await YarnService.receive_purchase_plan(db, auth.tenant_id, plan_no, data, authenticated_actor(auth))
    if result is None:
        raise HTTPException(status_code=404, detail="采购计划不存在")
    return ResponseSchema(data=result, msg="到货确认并入库成功")
