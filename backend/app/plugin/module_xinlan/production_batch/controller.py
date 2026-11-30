from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import ResponseSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schema import (
    ProductionBatchConfirmSchema,
    ProductionBatchPlanSchema,
    ProductionBatchQuery,
    ProductionBatchSyncSchema,
    ProductionBatchWithdrawSchema,
)
from .service import ProductionBatchService
from .summary import list_order_summaries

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


@ProductionBatchRouter.get("/order-summaries", summary="分页批量读取生产订单摘要")
async def list_order_summaries_controller(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:query"]))],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 200,
) -> ResponseSchema[dict]:
    return ResponseSchema(
        data=await list_order_summaries(db, auth.tenant_id, page, page_size),
        msg="生产订单摘要查询成功",
    )


@ProductionBatchRouter.get("/by-order/{production_order_no}/context", summary="查询生产订单批次上下文")
async def get_production_order_context_controller(
    production_order_no: str,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:query"]))],
) -> ResponseSchema[dict | None]:
    return ResponseSchema(
        data=await ProductionBatchService.get_order_context(db, auth.tenant_id, production_order_no),
        msg="生产订单批次上下文查询成功",
    )


@ProductionBatchRouter.post("/by-order/{production_order_no}/confirm", summary="确认生产订单全部待确认批次")
async def confirm_production_order_controller(
    production_order_no: str,
    data: ProductionBatchConfirmSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:confirm"]))],
) -> ResponseSchema[dict]:
    return ResponseSchema(
        data=await ProductionBatchService.confirm_order(
            db, auth.tenant_id, production_order_no, data, auth.user.id if auth.user else None
        ),
        msg="生产订单批次确认成功",
    )


@ProductionBatchRouter.post("/sync", summary="同步生产订单")
async def sync_production_orders_controller(
    data: ProductionBatchSyncSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:query"]))],
) -> ResponseSchema[dict]:
    return ResponseSchema(
        data=await ProductionBatchService.sync_orders(db, auth.tenant_id, data.source_system),
        msg="生产订单同步成功",
    )


@ProductionBatchRouter.post("/by-order/{production_order_no}/confirm-split-merge", summary="确认拆合缸方案")
async def confirm_split_merge_controller(
    production_order_no: str,
    data: ProductionBatchConfirmSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:confirm"]))],
) -> ResponseSchema[dict]:
    return ResponseSchema(
        data=await ProductionBatchService.confirm_split_merge(
            db, auth.tenant_id, production_order_no, data, auth.user.id if auth.user else None
        ),
        msg="拆合缸方案确认成功",
    )


@ProductionBatchRouter.post("/by-order/{production_order_no}/generate-split-merge-proposals", summary="生成拆合缸建议")
async def generate_split_merge_proposals_controller(
    production_order_no: str,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:generate"]))],
    data: ProductionBatchPlanSchema | None = None,
) -> ResponseSchema[dict]:
    """生成可审阅建议；不确认批次，也不直接生成排产任务。

    页面可传入本轮的单批容量 `batch_capacity`：传入时以页面设定的值为准，
    并据此重算合缸候选；不传时回退到产品资源映射的参考容量。
    """
    return ResponseSchema(
        data=await ProductionBatchService.generate_split_merge_proposals(
            db,
            auth.tenant_id,
            production_order_no,
            auth.user.id if auth.user else None,
            batch_capacity=data.batch_capacity if data else None,
        ),
        msg="拆合缸建议生成成功",
    )


@ProductionBatchRouter.post("/by-order/{production_order_no}/generate-schedule-chain", summary="确认方案并生成排产链路")
async def generate_schedule_chain_controller(
    production_order_no: str,
    data: ProductionBatchPlanSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:generate"]))],
) -> ResponseSchema[dict]:
    return ResponseSchema(
        data=await ProductionBatchService.generate_schedule_chain(
            db, auth.tenant_id, production_order_no, data, auth.user.id if auth.user else None
        ),
        msg="排产链路生成成功",
    )


@ProductionBatchRouter.post("/by-order/{production_order_no}/confirm-and-generate-schedule-chain", summary="确认拆合缸方案并自动排产")
async def confirm_and_generate_schedule_chain_controller(
    production_order_no: str,
    data: ProductionBatchPlanSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(
            ["module_xinlan:schedule:confirm", "module_xinlan:schedule:generate"],
            require_all=True,
        )),
    ],
) -> ResponseSchema[dict]:
    result = await ProductionBatchService.confirm_and_generate_schedule_chain(
        db, auth.tenant_id, production_order_no, data, auth.user.id if auth.user else None
    )
    messages = {
        "confirmed": "方案已确认并完成自动排产",
        "blocked": "试算已完成，排产资源待复核",
        "deferred": "方案已确认，尾量已暂缓生产",
    }
    return ResponseSchema(data=result, msg=messages[result["formal_schedule_status"]])


@ProductionBatchRouter.post("/by-order/{production_order_no}/recalculate-split-merge", summary="重新计算拆合缸方案")
async def recalculate_split_merge_controller(
    production_order_no: str,
    data: ProductionBatchConfirmSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:confirm"]))],
) -> ResponseSchema[dict]:
    return ResponseSchema(
        data=await ProductionBatchService.recalculate_split_merge(
            db, auth.tenant_id, production_order_no, data, auth.user.id if auth.user else None
        ),
        msg="拆合缸方案已回滚，可重新计算",
    )


@ProductionBatchRouter.post(
    "/by-order/{production_order_no}/withdraw-chain",
    summary="撤回指定排产链路并恢复生产批次确认",
)
async def withdraw_schedule_chain_controller(
    production_order_no: str,
    data: ProductionBatchWithdrawSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(
            ["module_xinlan:schedule:confirm", "module_xinlan:schedule:adjust"],
            require_all=True,
        )),
    ],
) -> ResponseSchema[dict]:
    return ResponseSchema(
        data=await ProductionBatchService.withdraw_schedule_chain(
            db,
            auth.tenant_id,
            production_order_no,
            data,
            auth.user.id if auth.user else None,
        ),
        msg="排产链路已撤回，生产批次已恢复确认状态",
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
