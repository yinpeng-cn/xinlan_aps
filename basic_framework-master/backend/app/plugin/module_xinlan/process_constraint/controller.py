from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import ResponseSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from ..process_route.schema import (
    ProcessPrecedenceCreateSchema,
    ProcessPrecedenceOutSchema,
    ProcessPrecedenceUpdateSchema,
    ProductResourceMappingCreateSchema,
    ProductResourceMappingOutSchema,
    ProductResourceMappingUpdateSchema,
)
from ..process_route.service import (
    ProcessPrecedenceService,
    ProductResourceMappingService,
)

ProcessConstraintRouter = APIRouter(
    route_class=OperationLogRoute,
    prefix="/process-routes",
    tags=["工艺约束与设备能力"],
)


# ------------------------- 工序前后置关系 -------------------------

@ProcessConstraintRouter.get(
    "/{route_id}/precedence",
    summary="查询工序前后置关系",
)
async def get_process_precedence_list_controller(
    route_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:process_precedence:query"])),
    ],
) -> ResponseSchema[list[ProcessPrecedenceOutSchema]]:
    """查询指定路线中工序之间的衔接约束。"""
    rows = await ProcessPrecedenceService.get_list_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_id=route_id,
    )
    return ResponseSchema(data=rows, msg="工序前后置关系查询成功")


@ProcessConstraintRouter.get(
    "/{route_id}/precedence/{precedence_id}",
    summary="查询工序前后置关系详情",
)
async def get_process_precedence_detail_controller(
    route_id: int,
    precedence_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:process_precedence:query"])),
    ],
) -> ResponseSchema[ProcessPrecedenceOutSchema]:
    """查询单条工序前后置关系。"""
    row = await ProcessPrecedenceService.get_detail_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_id=route_id,
        precedence_id=precedence_id,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="工序前后置关系不存在")
    return ResponseSchema(data=row, msg="工序前后置关系详情查询成功")


@ProcessConstraintRouter.post(
    "/{route_id}/precedence",
    summary="新增工序前后置关系",
)
async def create_process_precedence_controller(
    route_id: int,
    data: ProcessPrecedenceCreateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:process_precedence:create"])),
    ],
) -> ResponseSchema[ProcessPrecedenceOutSchema]:
    """新增一条工序衔接约束。"""
    row = await ProcessPrecedenceService.create_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_id=route_id,
        data=data,
    )
    return ResponseSchema(data=row, msg="工序前后置关系新增成功")


@ProcessConstraintRouter.put(
    "/{route_id}/precedence/{precedence_id}",
    summary="修改工序前后置关系",
)
async def update_process_precedence_controller(
    route_id: int,
    precedence_id: int,
    data: ProcessPrecedenceUpdateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:process_precedence:update"])),
    ],
) -> ResponseSchema[ProcessPrecedenceOutSchema]:
    """修改工序衔接约束，只更新实际传入的字段。"""
    row = await ProcessPrecedenceService.update_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_id=route_id,
        precedence_id=precedence_id,
        data=data,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="工序前后置关系不存在")
    return ResponseSchema(data=row, msg="工序前后置关系修改成功")


@ProcessConstraintRouter.delete(
    "/{route_id}/precedence/{precedence_id}",
    summary="删除工序前后置关系",
)
async def delete_process_precedence_controller(
    route_id: int,
    precedence_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:process_precedence:delete"])),
    ],
) -> ResponseSchema[ProcessPrecedenceOutSchema]:
    """删除工序衔接约束记录。"""
    row = await ProcessPrecedenceService.deactivate_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_id=route_id,
        precedence_id=precedence_id,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="工序前后置关系不存在")
    return ResponseSchema(
        data=ProcessPrecedenceService._to_dict(row),
        msg="工序前后置关系删除成功",
    )


# ------------------------- 产品设备能力映射 -------------------------

@ProcessConstraintRouter.get(
    "/capacity-matrix",
    summary="查询产品×设备产能矩阵",
)
async def get_capacity_matrix_controller(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:resource_mapping:query"])),
    ],
) -> ResponseSchema[list[dict]]:
    """给系统设置页返回 PG 中的产品、工序、设备和产能映射。"""
    rows = await ProductResourceMappingService.capacity_matrix_service(
        session=db,
        tenant_id=auth.tenant_id,
    )
    return ResponseSchema(data=rows, msg="产品×设备产能矩阵查询成功")


@ProcessConstraintRouter.get(
    "/products/{product_id}/resource-mappings",
    summary="查询产品设备能力映射",
)
async def get_product_resource_mapping_list_controller(
    product_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:resource_mapping:query"])),
    ],
) -> ResponseSchema[list[ProductResourceMappingOutSchema]]:
    """查询产品允许使用的设备和设备能力。"""
    rows = await ProductResourceMappingService.get_list_service(
        session=db,
        tenant_id=auth.tenant_id,
        product_id=product_id,
    )
    return ResponseSchema(data=rows, msg="产品设备能力映射查询成功")


@ProcessConstraintRouter.get(
    "/products/{product_id}/resource-mappings/{mapping_id}",
    summary="查询产品设备能力映射详情",
)
async def get_product_resource_mapping_detail_controller(
    product_id: int,
    mapping_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:resource_mapping:query"])),
    ],
) -> ResponseSchema[ProductResourceMappingOutSchema]:
    """查询单条产品设备能力映射。"""
    row = await ProductResourceMappingService.get_detail_service(
        session=db,
        tenant_id=auth.tenant_id,
        product_id=product_id,
        mapping_id=mapping_id,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="产品设备能力映射不存在")
    return ResponseSchema(data=row, msg="产品设备能力映射详情查询成功")


@ProcessConstraintRouter.post(
    "/products/{product_id}/resource-mappings",
    summary="新增产品设备能力映射",
)
async def create_product_resource_mapping_controller(
    product_id: int,
    data: ProductResourceMappingCreateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:resource_mapping:create"])),
    ],
) -> ResponseSchema[ProductResourceMappingOutSchema]:
    """新增产品、工序和设备之间的能力映射。"""
    row = await ProductResourceMappingService.create_service(
        session=db,
        tenant_id=auth.tenant_id,
        product_id=product_id,
        data=data,
    )
    return ResponseSchema(data=row, msg="产品设备能力映射新增成功")


@ProcessConstraintRouter.put(
    "/products/{product_id}/resource-mappings/{mapping_id}",
    summary="修改产品设备能力映射",
)
async def update_product_resource_mapping_controller(
    product_id: int,
    mapping_id: int,
    data: ProductResourceMappingUpdateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:resource_mapping:update"])),
    ],
) -> ResponseSchema[ProductResourceMappingOutSchema]:
    """修改产品设备能力映射，只更新实际传入的字段。"""
    row = await ProductResourceMappingService.update_service(
        session=db,
        tenant_id=auth.tenant_id,
        product_id=product_id,
        mapping_id=mapping_id,
        data=data,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="产品设备能力映射不存在")
    return ResponseSchema(data=row, msg="产品设备能力映射修改成功")


@ProcessConstraintRouter.delete(
    "/products/{product_id}/resource-mappings/{mapping_id}",
    summary="停用产品设备能力映射",
)
async def deactivate_product_resource_mapping_controller(
    product_id: int,
    mapping_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:resource_mapping:delete"])),
    ],
) -> ResponseSchema[ProductResourceMappingOutSchema]:
    """停用映射并保留历史记录。"""
    row = await ProductResourceMappingService.deactivate_service(
        session=db,
        tenant_id=auth.tenant_id,
        product_id=product_id,
        mapping_id=mapping_id,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="产品设备能力映射不存在")
    return ResponseSchema(data=row, msg="产品设备能力映射停用成功")
