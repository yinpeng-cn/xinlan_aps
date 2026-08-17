from sqlalchemy.ext.asyncio import AsyncSession

from .crud import ProcessRouteCRUD
from .schema import ProcessRouteOutSchema


class ProcessRouteService:
    """工艺路线业务处理类。"""

    @staticmethod
    async def get_list_service(
        session: AsyncSession,
        tenant_id: str,
        route_code: str | None = None,
        route_version: str | None = None,
        status: str | None = None,
    ) -> list[dict]:
        """
        查询工艺路线列表。

        这里不直接写 SQL，而是调用 CRUD 层完成数据库查询。
        """

        # 调用 CRUD 层查询数据库
        process_routes = await ProcessRouteCRUD.get_list(
            session=session,
            tenant_id=tenant_id,
            route_code=route_code,
            route_version=route_version,
            status=status,
        )

        # 将 SQLAlchemy 数据库对象转换为接口返回格式
        return [
            ProcessRouteOutSchema.model_validate(
                process_route
            ).model_dump(mode="json")
            for process_route in process_routes
        ]