from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .model import ProcessRouteModel


class ProcessRouteCRUD:
    """工艺路线数据库操作类。"""

    @staticmethod
    async def get_list(
        session: AsyncSession,
        tenant_id: str,
        route_code: str | None = None,
        route_version: str | None = None,
        status: str | None = None,
    ) -> Sequence[ProcessRouteModel]:
        """
        查询当前租户的工艺路线列表。

        参数：
        session：数据库会话
        tenant_id：当前登录用户所属租户
        route_code：工艺路线编号，可选
        route_version：工艺路线版本，可选
        status：工艺路线状态，可选
        """

        # 第一步：先限定租户，只查询当前租户的数据
        statement = select(ProcessRouteModel).where(
            ProcessRouteModel.tenant_id == tenant_id
        )

        # 第二步：如果传入工艺路线编号，就增加筛选条件
        if route_code:
            statement = statement.where(
                ProcessRouteModel.route_code == route_code.strip()
            )

        # 第三步：如果传入工艺路线版本，就增加筛选条件
        if route_version:
            statement = statement.where(
                ProcessRouteModel.route_version == route_version.strip()
            )

        # 第四步：如果传入状态，就增加筛选条件
        if status:
            statement = statement.where(
                ProcessRouteModel.status == status.strip()
            )

        # 第五步：按照路线编号、版本、ID 排序
        statement = statement.order_by(
            ProcessRouteModel.route_code,
            ProcessRouteModel.route_version,
            ProcessRouteModel.id,
        )

        # 第六步：执行查询并返回所有结果
        result = await session.scalars(statement)
        return result.all()