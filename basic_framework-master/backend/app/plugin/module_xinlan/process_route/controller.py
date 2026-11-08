import csv
import json
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import TypeAdapter, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import ResponseSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .import_schema import ProcessRouteImportItem, ProcessRouteImportResult
from .csv_import import parse_csv_routes
from .schema import (
    ProcessOperationCreateSchema,
    ProcessOperationOutSchema,
    ProcessOperationUpdateSchema,
    ProcessRouteCreateSchema,
    ProcessRouteOutSchema,
    ProcessRouteQueryParam,
    ProcessRouteUpdateSchema,
)
from .service import (
    ProcessOperationService,
    ProcessRouteImportService,
    ProcessRouteService,
)

# 工艺路线接口路由
ProcessRouteRouter = APIRouter(
    route_class=OperationLogRoute,
    prefix="/process-routes",
    tags=["鑫兰工艺数据"],
)


@ProcessRouteRouter.post(
    "/import",
    summary="导入工艺路线",
)
async def import_process_route_controller(
    file: Annotated[UploadFile, File(description="工艺路线 CSV 文件（兼容 JSON）")],
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:process_route:create"])),
    ],
) -> ResponseSchema[ProcessRouteImportResult]:
    """
    上传并导入工艺路线 CSV，兼容原 JSON 接口。

    工序通过 operation_code 匹配当前租户已有的工序字典，
    前端不能直接传入 tenant_id 或 operation_id。
    """
    if not file.filename or not file.filename.lower().endswith((".csv", ".json")):
        raise HTTPException(status_code=400, detail="请上传 CSV 工艺文件")

    content = await file.read()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="工艺文件不能超过 5 MB")

    try:
        if file.filename.lower().endswith('.csv'):
            routes = await parse_csv_routes(content, db, auth.tenant_id)
        else:
            payload = json.loads(content.decode("utf-8-sig"))
            routes = TypeAdapter(list[ProcessRouteImportItem]).validate_python(payload)
    except (UnicodeDecodeError, ValueError, csv.Error, ValidationError) as exc:
        raise HTTPException(status_code=400, detail=f"工艺文件格式错误：{exc}") from exc

    if not routes:
        raise HTTPException(status_code=400, detail="工艺文件不能为空")

    result = await ProcessRouteImportService.import_service(
        session=db,
        tenant_id=auth.tenant_id,
        routes=routes,
    )
    return ResponseSchema(
        data=result,
        msg=f"工艺路线导入成功：{result['imported_count']} 条路线，{result['operation_count']} 个工序",
    )


@ProcessRouteRouter.get(
    "/operations",
    summary="批量查询全部工艺路线步骤",
)
async def get_all_process_operation_list_controller(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:process_operation:query"])),
    ],
    # 与逐条接口口径一致：只取指定状态的工艺路线下的步骤
    status: Annotated[str | None, Query(description="按工艺路线状态过滤，如 ACTIVE")] = None,
) -> ResponseSchema[list[ProcessOperationOutSchema]]:
    """一次返回当前租户全部路线的步骤，每行带 route_id。

    必须声明在 /{route_id} 之前，否则路径里的 operations 会被当成 route_id 解析。
    """

    operations = await ProcessOperationService.get_all_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_status=status,
    )
    return ResponseSchema(data=operations, msg="工艺路线步骤批量查询成功")


@ProcessRouteRouter.get(
    "/{route_id}/operations",
    summary="查询工艺路线步骤",
)
async def get_process_operation_list_controller(
    route_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:process_operation:query"])),
    ],
) -> ResponseSchema[list[ProcessOperationOutSchema]]:
    """查询指定工艺路线下的全部步骤。"""

    operations = await ProcessOperationService.get_list_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_id=route_id,
    )
    return ResponseSchema(data=operations, msg="工艺路线步骤查询成功")


@ProcessRouteRouter.post(
    "/sync",
    summary="同步工艺路线数据",
)
async def sync_process_route_controller(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:process_route:query"])),
    ],
) -> ResponseSchema[dict]:
    """
    刷新当前租户的工艺路线数据。

    当前从 PostgreSQL 查询；
    后续再接入真实 ERP/PLM。
    """
    sync_result = await ProcessRouteService.sync_service(
        session=db,
        tenant_id=auth.tenant_id,
    )

    return ResponseSchema(
        data=sync_result,
        msg="工艺路线数据同步成功",
    )


@ProcessRouteRouter.get(
    "/{route_id}/operations/{process_operation_id}",
    summary="查询工艺路线步骤详情",
)
async def get_process_operation_detail_controller(
    route_id: int,
    process_operation_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:process_operation:query"])),
    ],
) -> ResponseSchema[ProcessOperationOutSchema]:
    """查询指定工艺路线中的某一个步骤。"""

    operation = await ProcessOperationService.get_detail_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_id=route_id,
        process_operation_id=process_operation_id,
    )
    if operation is None:
        raise HTTPException(status_code=404, detail="工艺路线步骤不存在")
    return ResponseSchema(data=operation, msg="工艺路线步骤详情查询成功")


@ProcessRouteRouter.post(
    "/{route_id}/operations",
    summary="新增工艺路线步骤",
)
async def create_process_operation_controller(
    route_id: int,
    data: ProcessOperationCreateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:process_operation:create"])),
    ],
) -> ResponseSchema[ProcessOperationOutSchema]:
    """向指定工艺路线追加一个步骤。"""

    operation = await ProcessOperationService.create_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_id=route_id,
        data=data,
    )
    return ResponseSchema(data=operation, msg="工艺路线步骤新增成功")


@ProcessRouteRouter.put(
    "/{route_id}/operations/{process_operation_id}",
    summary="修改工艺路线步骤",
)
async def update_process_operation_controller(
    route_id: int,
    process_operation_id: int,
    data: ProcessOperationUpdateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:process_operation:update"])),
    ],
) -> ResponseSchema[ProcessOperationOutSchema]:
    """修改指定工艺路线中的一个步骤。"""

    operation = await ProcessOperationService.update_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_id=route_id,
        process_operation_id=process_operation_id,
        data=data,
    )
    if operation is None:
        raise HTTPException(status_code=404, detail="工艺路线步骤不存在")
    return ResponseSchema(data=operation, msg="工艺路线步骤修改成功")


@ProcessRouteRouter.delete(
    "/{route_id}/operations/{process_operation_id}",
    summary="停用工艺路线步骤",
)
async def deactivate_process_operation_controller(
    route_id: int,
    process_operation_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:process_operation:delete"])),
    ],
) -> ResponseSchema[ProcessOperationOutSchema]:
    """停用工艺路线步骤，不物理删除数据库记录。"""

    operation = await ProcessOperationService.deactivate_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_id=route_id,
        process_operation_id=process_operation_id,
    )
    if operation is None:
        raise HTTPException(status_code=404, detail="工艺路线步骤不存在")
    return ResponseSchema(data=operation, msg="工艺路线步骤停用成功")


@ProcessRouteRouter.get(
    "",
    summary="查询工艺路线列表",
)
async def get_process_route_list_controller(
    # 接收 route_code、route_version、status 查询条件
    search: Annotated[ProcessRouteQueryParam, Depends()],

    # 获取数据库会话
    db: Annotated[AsyncSession, Depends(db_getter)],

    # 验证登录状态和工艺路线查询权限
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:process_route:query"])),
    ],
) -> ResponseSchema[list[ProcessRouteOutSchema]]:
    """
    查询当前租户的工艺路线列表。
    """

    # 调用 Service 层处理业务
    process_routes = await ProcessRouteService.get_list_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_code=search.route_code,
        route_version=search.route_version,
        status=search.status,
    )

    # 使用项目统一的成功响应格式返回数据
    return ResponseSchema(
        data=process_routes,
        msg="工艺路线列表查询成功",
    )


@ProcessRouteRouter.get(
    "/{route_id}",
    summary="查询工艺路线详情",
)
async def get_process_route_detail_controller(
    route_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:process_route:query"])),
    ],
) -> ResponseSchema[ProcessRouteOutSchema]:
    """根据 ID 查询工艺路线详情。"""

    # 调用 Service 查询详情
    process_route = await ProcessRouteService.get_detail_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_id=route_id,
    )

    # 找不到时返回 404
    if process_route is None:

        raise HTTPException(
            status_code=404,
            detail="工艺路线不存在",
        )

    return ResponseSchema(
        data=process_route,
        msg="工艺路线详情查询成功",
    )


@ProcessRouteRouter.post(
    "",
    summary="新增工艺路线",
)
async def create_process_route_controller(
    data: ProcessRouteCreateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:process_route:create"])),
    ],
) -> ResponseSchema[ProcessRouteOutSchema]:
    """新增一条工艺路线。"""

    # 调用 Service 新增数据
    process_route = await ProcessRouteService.create_service(
        session=db,
        tenant_id=auth.tenant_id,
        data=data,
    )

    return ResponseSchema(
        data=process_route,
        msg="工艺路线新增成功",
    )


@ProcessRouteRouter.put(
    "/{route_id}",
    summary="修改工艺路线",
)
async def update_process_route_controller(
    route_id: int,
    update_data: ProcessRouteUpdateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:process_route:update"])),
    ],
) -> ResponseSchema[ProcessRouteOutSchema]:
    """修改指定工艺路线。"""

    # 调用 Service 修改数据
    process_route = await ProcessRouteService.update_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_id=route_id,
        update_data=update_data,
    )

    # 找不到时返回 404
    if process_route is None:

        raise HTTPException(
            status_code=404,
            detail="工艺路线不存在",
        )

    return ResponseSchema(
        data=process_route,
        msg="工艺路线修改成功",
    )


@ProcessRouteRouter.delete(
    "/{route_id}",
    summary="停用工艺路线",
)
async def deactivate_process_route_controller(
    route_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:process_route:delete"])),
    ],
) -> ResponseSchema[ProcessRouteOutSchema]:
    """停用工艺路线，不物理删除数据库记录。"""

    # 调用 Service 将状态修改为 INACTIVE
    process_route = await ProcessRouteService.deactivate_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_id=route_id,
    )

    # 找不到时返回 404
    if process_route is None:

        raise HTTPException(
            status_code=404,
            detail="工艺路线不存在",
        )

    return ResponseSchema(
        data=process_route,
        msg="工艺路线停用成功",
    )
