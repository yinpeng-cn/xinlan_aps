from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import ResponseSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schema import ProductionBatchConfirmSchema, ProductionBatchQuery
from .service import ProductionBatchService


ProductionBatchRouter = APIRouter(
    route_class=OperationLogRoute,
    prefix="/production-batches",
    tags=["Xinlan 生产批次确认"],
)


@ProductionBatchRouter.get("", summary="查询生产批次")
async def list_production_batches_controller(
    query: Annotated[ProductionBatchQuery, Depends()],
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:query"]))],
) -> ResponseSchema[list[dict]]:
    return ResponseSchema(
        data=await ProductionBatchService.list_batches(
            db, auth.tenant_id, query.status, query.production_order_no
        ),
        msg="生产批次查询成功",
    )


@ProductionBatchRouter.get("/{batch_id}", summary="查询生产批次详情")
async def get_production_batch_controller(
    batch_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:query"]))],
) -> ResponseSchema[dict | None]:
    return ResponseSchema(
        data=await ProductionBatchService.get_batch(db, auth.tenant_id, batch_id),
        msg="生产批次详情查询成功",
    )


@ProductionBatchRouter.post("/{batch_id}/confirm", summary="确认生产批次")
async def confirm_production_batch_controller(
    batch_id: int,
    data: ProductionBatchConfirmSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:confirm"]))],
) -> ResponseSchema[dict]:
    return ResponseSchema(
        data=await ProductionBatchService.confirm_batch(
            db, auth.tenant_id, batch_id, data, auth.user.id if auth.user else None
        ),
        msg="生产批次确认成功",
    )
