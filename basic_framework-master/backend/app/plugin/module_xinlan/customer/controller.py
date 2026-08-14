from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import SuccessResponse
from app.core.dependencies import db_getter
from app.core.router_class import OperationLogRoute

from .schema import CustomerOutSchema, CustomerQueryParam
from .service import CustomerService


CustomerRouter = APIRouter(
    route_class=OperationLogRoute,
    prefix="/customers",
    tags=["鑫兰客户管理"],
)


@CustomerRouter.get(
    "",
    summary="查询客户列表",
    response_model=list[CustomerOutSchema],
)
async def get_customer_list_controller(
    search: Annotated[CustomerQueryParam, Depends()],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    # 接收页面传来的筛选条件，再交给业务层查询。
    customers = await CustomerService.get_list_service(
        session=db,
        customer_name=search.customer_name,
        customer_level=search.customer_level,
    )

    return SuccessResponse(data=customers, msg="客户列表查询成功")

@CustomerRouter.get(
    "/{customer_id}",
    summary="查询客户详情",
    response_model=CustomerOutSchema,
)
async def get_customer_detail_controller(
    customer_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    # 根据网址中的客户 ID 查询一条客户资料。
    customer = await CustomerService.get_detail_service(
        session=db,
        customer_id=customer_id,
    )

    # 查不到客户时，返回标准的 404 状态码。
    # 404 的意思是：请求的网址存在，但这条数据不存在。
    if customer is None:
        raise HTTPException(status_code=404, detail="客户不存在")

    # 查到后，统一包装成项目标准的成功返回格式。
    return SuccessResponse(data=customer, msg="客户详情查询成功")