from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import ResponseSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from ..process_route.schema import (
    OperationCreateSchema,
    OperationOutSchema,
    OperationUpdateSchema,
)
from .service import OperationService

OperationRouter = APIRouter(
    route_class=OperationLogRoute,
    prefix="/operation-dictionary",
    tags=["工艺字典"],
)


@OperationRouter.get(
    "",
    summary="查询工艺字典",
)
async def get_operation_list_controller(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:operation:query"])),
    ],
    operation_code: Annotated[
        str | None,
        Query(description="工序编码"),
    ] = None,
    status: Annotated[
        str | None,
        Query(description="工序状态"),
    ] = None,
) -> ResponseSchema[list[OperationOutSchema]]:
    """查询当前租户的工艺字典。"""
    rows = await OperationService.get_list_service(
        session=db,
        tenant_id=auth.tenant_id,
        operation_code=operation_code,
        status=status,
    )
    return ResponseSchema(data=rows, msg="工艺字典查询成功")


@OperationRouter.get(
    "/{operation_id}",
    summary="查询工艺字典详情",
)
async def get_operation_detail_controller(
    operation_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:operation:query"])),
    ],
) -> ResponseSchema[OperationOutSchema]:
    """查询单条工艺字典。"""
    row = await OperationService.get_detail_service(
        session=db,
        tenant_id=auth.tenant_id,
        operation_id=operation_id,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="工艺字典不存在")
    return ResponseSchema(data=row, msg="工艺字典详情查询成功")


@OperationRouter.post(
    "",
    summary="新增工艺字典",
)
async def create_operation_controller(
    data: OperationCreateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:operation:create"])),
    ],
) -> ResponseSchema[OperationOutSchema]:
    """新增工艺字典记录。"""
    row = await OperationService.create_service(
        session=db,
        tenant_id=auth.tenant_id,
        data=data,
    )
    return ResponseSchema(data=row, msg="工艺字典新增成功")


@OperationRouter.put(
    "/{operation_id}",
    summary="修改工艺字典",
)
async def update_operation_controller(
    operation_id: int,
    data: OperationUpdateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:operation:update"])),
    ],
) -> ResponseSchema[OperationOutSchema]:
    """修改工艺字典，只更新实际传入的字段。"""
    row = await OperationService.update_service(
        session=db,
        tenant_id=auth.tenant_id,
        operation_id=operation_id,
        data=data,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="工艺字典不存在")
    return ResponseSchema(data=row, msg="工艺字典修改成功")


@OperationRouter.delete(
    "/{operation_id}",
    summary="停用工艺字典",
)
async def deactivate_operation_controller(
    operation_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:operation:delete"])),
    ],
) -> ResponseSchema[OperationOutSchema]:
    """停用工艺字典，保留历史步骤引用。"""
    row = await OperationService.deactivate_service(
        session=db,
        tenant_id=auth.tenant_id,
        operation_id=operation_id,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="工艺字典不存在")
    return ResponseSchema(data=row, msg="工艺字典停用成功")
