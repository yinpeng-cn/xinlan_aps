from sqlalchemy.ext.asyncio import AsyncSession

from .crud import ProcessRouteCRUD
from .schema import (
    ProcessOperationCreateSchema,
    ProcessOperationOutSchema,
    ProcessOperationUpdateSchema,
    ProcessRouteCreateSchema,
    ProcessRouteOutSchema,
    ProcessRouteUpdateSchema,
)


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

    @staticmethod
    async def get_detail_service(
        session: AsyncSession,
        tenant_id: str,
        route_id: int,
    ) -> dict | None:
        """查询工艺路线详情。"""

        # 调用 CRUD 查询单条工艺路线
        process_route = await ProcessRouteCRUD.get_by_id(
            session=session,
            tenant_id=tenant_id,
            route_id=route_id,
        )

        # 如果数据库中不存在，返回 None
        if process_route is None:
            return None

        # 将数据库对象转换为接口返回的 JSON 数据
        return ProcessRouteOutSchema.model_validate(
            process_route
        ).model_dump(mode="json")

    @staticmethod
    async def create_service(
        session: AsyncSession,
        tenant_id: str,
        data: ProcessRouteCreateSchema,
    ) -> dict:
        """新增工艺路线。"""

        # 调用 CRUD 创建数据库记录
        process_route = await ProcessRouteCRUD.create(
            session=session,
            tenant_id=tenant_id,
            data=data,
        )

        # 转换成前端可以读取的 JSON 格式
        return ProcessRouteOutSchema.model_validate(
            process_route
        ).model_dump(mode="json")

    @staticmethod
    async def update_service(
        session: AsyncSession,
        tenant_id: str,
        route_id: int,
        update_data: ProcessRouteUpdateSchema,
    ) -> dict | None:
        """修改工艺路线。"""

        # 调用 CRUD 修改数据库记录
        process_route = await ProcessRouteCRUD.update(
            session=session,
            tenant_id=tenant_id,
            route_id=route_id,
            update_data=update_data,
        )

        # 找不到工艺路线时返回 None
        if process_route is None:
            return None

        # 返回修改后的完整数据
        return ProcessRouteOutSchema.model_validate(
            process_route
        ).model_dump(mode="json")

    @staticmethod
    async def deactivate_service(
        session: AsyncSession,
        tenant_id: str,
        route_id: int,
    ) -> dict | None:
        """停用工艺路线。"""

        # 调用 CRUD，将 status 修改为 INACTIVE
        process_route = await ProcessRouteCRUD.deactivate(
            session=session,
            tenant_id=tenant_id,
            route_id=route_id,
        )

        # 找不到工艺路线时返回 None
        if process_route is None:
            return None

        # 返回停用后的工艺路线数据
        return ProcessRouteOutSchema.model_validate(
            process_route
        ).model_dump(mode="json")


class ProcessOperationService:
    """工艺路线步骤业务处理类。"""

    @staticmethod
    def _to_dict(row: tuple) -> dict:
        """把步骤模型和工艺字典模型合并成一个接口对象。"""
        process_operation, operation = row
        # 两张表的数据在这里合并，前端可以一次拿到步骤参数和步骤名称
        data = {
        # 两张表的数据在这里合并，前端可以一次拿到步骤参数和步骤名称
            "id": process_operation.id,
            "tenant_id": process_operation.tenant_id,
            "tenant_name": process_operation.tenant_name,
            "route_id": process_operation.route_id,
            "operation_id": process_operation.operation_id,
            "operation_code": operation.operation_code,
            "operation_name": operation.operation_name,
            "operation_category": operation.operation_category,
            "seq_no": process_operation.seq_no,
            "duration_mode": process_operation.duration_mode,
            "standard_qty": process_operation.standard_qty,
            "quantity_unit": process_operation.quantity_unit,
            "standard_minutes": process_operation.standard_minutes,
            "setup_minutes": process_operation.setup_minutes,
            "changeover_minutes": process_operation.changeover_minutes,
            "min_transfer_minutes": process_operation.min_transfer_minutes,
            "resource_type": process_operation.resource_type,
            "can_outsource": process_operation.can_outsource,
            "outsource_lead_minutes": process_operation.outsource_lead_minutes,
            "status": process_operation.status,
            "created_time": process_operation.created_time,
            "updated_time": process_operation.updated_time,
            "created_id": process_operation.created_id,
            "updated_id": process_operation.updated_id,
            "version": process_operation.version,
        }
        return ProcessOperationOutSchema.model_validate(data).model_dump(mode="json")

    @classmethod
    async def get_list_service(cls, session, tenant_id: str, route_id: int) -> list[dict]:
        rows = await ProcessRouteCRUD.get_operation_list(session, tenant_id, route_id)
        return [cls._to_dict(row) for row in rows]

    @classmethod
    async def get_detail_service(cls, session, tenant_id: str, route_id: int, process_operation_id: int) -> dict | None:
        row = await ProcessRouteCRUD.get_operation_by_id(
            session, tenant_id, route_id, process_operation_id
        )
        return None if row is None else cls._to_dict(row)

    @classmethod
    async def create_service(cls, session, tenant_id: str, route_id: int, data: ProcessOperationCreateSchema) -> dict:
        row = await ProcessRouteCRUD.create_operation(session, tenant_id, route_id, data)
        return cls._to_dict(row)

    @classmethod
    async def update_service(cls, session, tenant_id: str, route_id: int, process_operation_id: int, data: ProcessOperationUpdateSchema) -> dict | None:
        row = await ProcessRouteCRUD.update_operation(
            session, tenant_id, route_id, process_operation_id, data
        )
        return None if row is None else cls._to_dict(row)

    @classmethod
    async def deactivate_service(cls, session, tenant_id: str, route_id: int, process_operation_id: int) -> dict | None:
        row = await ProcessRouteCRUD.deactivate_operation(
            session, tenant_id, route_id, process_operation_id
        )
        return None if row is None else cls._to_dict(row)
