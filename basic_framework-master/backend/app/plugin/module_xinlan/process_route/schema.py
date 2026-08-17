from datetime import datetime

from fastapi import Query
from pydantic import BaseModel, ConfigDict


class ProcessRouteOutSchema(BaseModel):
    """工艺路线接口返回的数据格式。"""

    # 允许 Pydantic 直接读取 SQLAlchemy 模型对象
    model_config = ConfigDict(from_attributes=True)

    # 主键 ID
    id: int

    # 租户信息
    tenant_id: str
    tenant_name: str

    # 工艺路线编号和版本
    route_code: str
    route_version: str

    # 对应产品 ID
    product_id: int

    # 生效时间和失效时间
    effective_from: datetime
    effective_to: datetime | None = None

    # 工艺路线状态
    status: str

    # 来源系统和来源版本
    source_system: str | None = None
    source_version: str | None = None

    # 创建和修改时间
    created_time: datetime
    updated_time: datetime

    # 创建人、修改人和数据版本
    created_id: int | None = None
    updated_id: int | None = None
    version: int


class ProcessRouteQueryParam:
    """工艺路线列表接口的查询参数。"""

    def __init__(
        self,
        # 按工艺路线编号筛选，例如 MOCK-ROUTE-BLUE
        route_code: str | None = Query(
            default=None,
            description="工艺路线编号",
        ),

        # 按工艺路线版本筛选，例如 V1
        route_version: str | None = Query(
            default=None,
            description="工艺路线版本",
        ),

        # 按状态筛选，例如 ACTIVE
        status: str | None = Query(
            default=None,
            description="工艺路线状态",
        ),
    ) -> None:
        # 保存前端传入的查询条件
        self.route_code = route_code
        self.route_version = route_version
        self.status = status