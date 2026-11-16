from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import ResponseSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schema import (
    CustomerCreateSchema,
    CustomerDeleteOutSchema,
    CustomerOutSchema,
    CustomerQueryParam,
    CustomerUpdateSchema,
)
from .service import CustomerService

CustomerRouter = APIRouter(
    route_class=OperationLogRoute,
    prefix="/customers",
    tags=["鑫兰客户管理"],
)


@CustomerRouter.get(
    "",
    summary="查询客户列表",
)
# 返回类型中的 ResponseSchema 表示统一外层，list 表示 data 中是客户列表。
async def get_customer_list_controller(
    # 用异步函数来查询
    search: Annotated[CustomerQueryParam, Depends()],
    # 表示从请求里拿查询参数，并且自动装进CustomerQueryParam
    # 之后就可以通过 search.customer_name、search.customer_level 去取值
    # Depends()表示这个 search 对象，不需要自己写，FastAPI 把请求参数自动装成查询对象
    db: Annotated[AsyncSession, Depends(db_getter)],
    # AsyncSession 说明 db 类型（异步数据库会话对象），可以理解为是操作数据库的工具
    # Depends(db_getter)让 FastAPI 先去执行 db_getter，再把结果传给 db
    # 简而言之就是，这个接口要用数据库工具，但不用自己去拿，
    # 系统会按 db_getter 这套规则自动发给我。
    # 登录后还必须拥有客户查询权限，不能只依靠前端隐藏按钮。
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:customer:query"])),
    ],
) -> ResponseSchema[list[CustomerOutSchema]]:

    # 接收页面传来的筛选条件，再交给业务层查询。
    customers = await CustomerService.get_list_service(
        # 这里是真正把工作交出去
        session=db,
        tenant_id=auth.tenant_id,
        # 把数据库连接 db 传给业务层
        customer_name=search.customer_name,
        customer_level=search.customer_level,
        # 把查询条件一起传过去
        # 这一层只是“转发任务”，真正的查询逻辑在 service.py 里
    )

    return ResponseSchema(data=customers, msg="客户列表查询成功")
    # 把查到的客户列表放进 data，再附带一句 "客户列表查询成功"，用统一格式返回给前端


@CustomerRouter.post(
    "",
    summary="新增客户",
)
async def create_customer_controller(
    data: CustomerCreateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:customer:create"])),
    ],
) -> ResponseSchema[CustomerOutSchema]:
    # 接收 Swagger 或前端提交的客户资料。
    customer = await CustomerService.create_service(
        session=db,
        tenant_id=auth.tenant_id,
        data=data,
    )

    # 返回刚创建成功的客户资料。
    return ResponseSchema(data=customer, msg="客户新增成功")


@CustomerRouter.get(
    "/{customer_id}",
    summary="查询客户详情",
)
async def get_customer_detail_controller(
    customer_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:customer:query"])),
    ],
) -> ResponseSchema[CustomerOutSchema]:
    # 根据网址中的客户 ID 查询一条客户资料。
    customer = await CustomerService.get_detail_service(
        session=db,
        tenant_id=auth.tenant_id,
        customer_id=customer_id,
    )

    # 查不到客户时，返回标准的 404 状态码。
    # 404 的意思是：请求的网址存在，但这条数据不存在。
    if customer is None:
        raise HTTPException(status_code=404, detail="客户不存在")

    # 查到后，统一包装成项目标准的成功返回格式。
    return ResponseSchema(data=customer, msg="客户详情查询成功")


@CustomerRouter.put(
    "/{customer_id}",
    summary="修改客户",
)
async def update_customer_controller(
    customer_id: int,
    update_data: CustomerUpdateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:customer:update"])),
    ],
) -> ResponseSchema[CustomerOutSchema]:
    """修改指定客户的信息。"""

    customer = await CustomerService.update_service(
        session=db,
        tenant_id=auth.tenant_id,
        customer_id=customer_id,
        update_data=update_data,
    )

    if customer is None:
        raise HTTPException(status_code=404, detail="客户不存在")

    # 返回数据库中已更新并转换完成的客户资料，而不是原始请求参数。
    return ResponseSchema(data=customer, msg="客户信息修改成功")


@CustomerRouter.delete(
    "/{customer_id}",
    summary="删除客户",
)
async def delete_customer_controller(
    customer_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[
        AuthSchema,
        Depends(AuthPermission(["module_xinlan:customer:delete"])),
    ],
) -> ResponseSchema[CustomerDeleteOutSchema]:
    """
    删除指定客户。

    网址示例：
    DELETE /api/v1/xinlan/customers/1
    """

    # 将客户 ID 和数据库连接交给业务层处理。
    result = await CustomerService.delete_service(
        session=db,
        tenant_id=auth.tenant_id,
        customer_id=customer_id,
    )

    # 业务层返回 None，表示数据库中没有这个客户。
    if result is None:
        raise HTTPException(status_code=404, detail="客户不存在")

    # 删除成功后，返回被删除的客户 ID。
    return ResponseSchema(data=result, msg="客户删除成功")
