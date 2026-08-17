from collections.abc import Sequence
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.tenant.model import TenantModel
from app.core.exceptions import CustomException

from .model import OperationModel, ProcessOperationModel, ProcessRouteModel
from .schema import (
    ProcessOperationCreateSchema,
    ProcessOperationUpdateSchema,
    ProcessRouteCreateSchema,
    ProcessRouteUpdateSchema,
)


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

    @staticmethod
    async def get_by_id(
        session: AsyncSession,
        tenant_id: str,
        route_id: int,
    ) -> ProcessRouteModel | None:
        """
        根据工艺路线 ID 查询详情。

        同时限制 tenant_id，避免查询到其他租户的数据。
        """

        # 根据 ID 和租户 ID 查询工艺路线
        statement = select(ProcessRouteModel).where(
            ProcessRouteModel.id == route_id,
            ProcessRouteModel.tenant_id == tenant_id,
        )

        # 查询单条数据，找不到时返回 None
        return await session.scalar(statement)

    @staticmethod
    async def create(
        session: AsyncSession,
        tenant_id: str,
        data: ProcessRouteCreateSchema,
    ) -> ProcessRouteModel:
        """新增一条工艺路线。"""

        # 检查工艺路线编号和版本是否已经存在
        existing_route = await session.scalar(
            select(ProcessRouteModel.id).where(
                ProcessRouteModel.tenant_id == tenant_id,
                ProcessRouteModel.route_code == data.route_code,
                ProcessRouteModel.route_version == data.route_version,
            )
        )

        if existing_route is not None:
            raise CustomException(
                msg="工艺路线编号和版本已经存在",
                status_code=400,
            )

        # 将租户 ID 转换成系统租户表使用的整数 ID
        try:
            tenant_primary_key = int(tenant_id)
        except (TypeError, ValueError) as exc:
            raise CustomException(
                msg="当前登录用户的租户编号无效",
                status_code=400,
            ) from exc

        # 查询租户名称，不能由前端自行传入
        tenant_name = await session.scalar(
            select(TenantModel.name).where(
                TenantModel.id == tenant_primary_key
            )
        )

        if not tenant_name:
            raise CustomException(
                msg="当前登录用户所属租户不存在",
                status_code=400,
            )

        # 获取前端传入的数据
        route_data = data.model_dump()

        # 系统字段由后端统一生成
        now = datetime.now(timezone.utc)

        route_data.update(
            {
                "tenant_id": tenant_id,
                "tenant_name": tenant_name,
                "created_time": now,
                "updated_time": now,
                "version": 1,
            }
        )

        # 创建数据库对象
        process_route = ProcessRouteModel(**route_data)

        # 添加到当前数据库事务
        session.add(process_route)

        # flush 将数据发送给数据库，但不在这里 commit
        await session.flush()

        # 重新读取数据库生成的内容
        await session.refresh(process_route)

        return process_route

    @staticmethod
    async def update(
        session: AsyncSession,
        tenant_id: str,
        route_id: int,
        update_data: ProcessRouteUpdateSchema,
    ) -> ProcessRouteModel | None:
        """修改指定工艺路线。"""

        # 先查询当前租户下的工艺路线
        process_route = await ProcessRouteCRUD.get_by_id(
            session=session,
            tenant_id=tenant_id,
            route_id=route_id,
        )

        # 找不到时返回 None，由 Service 层处理
        if process_route is None:
            return None

        # 只获取前端真正传入的字段
        data = update_data.model_dump(
            exclude_unset=True,
            exclude_none=True,
        )

        # 如果修改了路线编号或版本，需要检查是否重复
        new_route_code = data.get(
            "route_code",
            process_route.route_code,
        )
        new_route_version = data.get(
            "route_version",
            process_route.route_version,
        )

        duplicate_route = await session.scalar(
            select(ProcessRouteModel.id).where(
                ProcessRouteModel.tenant_id == tenant_id,
                ProcessRouteModel.route_code == new_route_code,
                ProcessRouteModel.route_version == new_route_version,
                ProcessRouteModel.id != route_id,
            )
        )

        if duplicate_route is not None:
            raise CustomException(
                msg="修改后的工艺路线编号和版本已经存在",
                status_code=400,
            )

        # 只修改请求中实际传入的字段
        for field_name, field_value in data.items():
            setattr(process_route, field_name, field_value)

        # 更新系统维护字段
        process_route.updated_time = datetime.now(timezone.utc)
        process_route.version = (process_route.version or 0) + 1

        # 发送 UPDATE，但不在这里提交事务
        await session.flush()
        await session.refresh(process_route)

        return process_route

    @staticmethod
    async def deactivate(
        session: AsyncSession,
        tenant_id: str,
        route_id: int,
    ) -> ProcessRouteModel | None:
        """停用工艺路线，不物理删除数据库记录。"""

        # 查询当前租户下的工艺路线
        process_route = await ProcessRouteCRUD.get_by_id(
            session=session,
            tenant_id=tenant_id,
            route_id=route_id,
        )

        if process_route is None:
            return None

        # 将状态改为 INACTIVE，保留历史数据
        process_route.status = "INACTIVE"
        process_route.updated_time = datetime.now(timezone.utc)
        process_route.version = (process_route.version or 0) + 1

        # 保存本次修改，但不直接 commit
        await session.flush()
        await session.refresh(process_route)

        return process_route

    @staticmethod
    async def get_operation_list(
        session: AsyncSession,
        tenant_id: str,
        route_id: int,
    ) -> Sequence[tuple[ProcessOperationModel, OperationModel]]:
        """查询指定路线的步骤，并同时带出工艺字典名称。"""

        statement = (
            select(ProcessOperationModel, OperationModel)
            .join(
                OperationModel,
                OperationModel.id == ProcessOperationModel.operation_id,
            )
            .where(
                ProcessOperationModel.tenant_id == tenant_id,
                ProcessOperationModel.route_id == route_id,
                OperationModel.tenant_id == tenant_id,
            )
            .order_by(ProcessOperationModel.seq_no, ProcessOperationModel.id)
        )
        result = await session.execute(statement)
        return result.all()

    @staticmethod
    async def get_operation_by_id(
        session: AsyncSession,
        tenant_id: str,
        route_id: int,
        process_operation_id: int,
    ) -> tuple[ProcessOperationModel, OperationModel] | None:
        """按步骤 ID 查询详情，并限制租户和工艺路线范围。"""

        statement = (
            select(ProcessOperationModel, OperationModel)
            .join(
                OperationModel,
                OperationModel.id == ProcessOperationModel.operation_id,
            )
            .where(
                ProcessOperationModel.id == process_operation_id,
                ProcessOperationModel.tenant_id == tenant_id,
                ProcessOperationModel.route_id == route_id,
                OperationModel.tenant_id == tenant_id,
            )
        )
        result = await session.execute(statement)
        return result.one_or_none()

    @staticmethod
    async def create_operation(
        session: AsyncSession,
        tenant_id: str,
        route_id: int,
        data: ProcessOperationCreateSchema,
    ) -> tuple[ProcessOperationModel, OperationModel]:
        """新增路线步骤，并检查路线、工艺字典和重复顺序。"""

        # 先确认路线属于当前租户，防止跨租户写入
        process_route = await ProcessRouteCRUD.get_by_id(
            session=session,
            tenant_id=tenant_id,
            route_id=route_id,
        )
        if process_route is None:
            raise CustomException(msg="工艺路线不存在", status_code=404)

        operation = await session.scalar(
            select(OperationModel).where(
                OperationModel.id == data.operation_id,
                OperationModel.tenant_id == tenant_id,
                OperationModel.status == "ACTIVE",
            )
        )
        if operation is None:
            raise CustomException(msg="工艺字典操作不存在或已停用", status_code=400)

        duplicate = await session.scalar(
            select(ProcessOperationModel.id).where(
                ProcessOperationModel.tenant_id == tenant_id,
                ProcessOperationModel.route_id == route_id,
                ProcessOperationModel.seq_no == data.seq_no,
                ProcessOperationModel.status != "INACTIVE",
            )
        )
        if duplicate is not None:
            raise CustomException(msg="该工艺路线的步骤顺序已经存在", status_code=400)

        try:
            tenant_primary_key = int(tenant_id)
        except (TypeError, ValueError) as exc:
            raise CustomException(msg="当前登录用户的租户编号无效", status_code=400) from exc

        tenant_name = await session.scalar(
            select(TenantModel.name).where(TenantModel.id == tenant_primary_key)
        )
        if not tenant_name:
            raise CustomException(msg="当前登录用户所属租户不存在", status_code=400)

        now = datetime.now(timezone.utc)
        operation_data = data.model_dump()
        operation_data.update(
            {
                "tenant_id": tenant_id,
                "tenant_name": tenant_name,
                "route_id": route_id,
                "created_time": now,
                "updated_time": now,
                "version": 1,
            }
        )
        process_operation = ProcessOperationModel(**operation_data)
        session.add(process_operation)
        await session.flush()
        await session.refresh(process_operation)
        return process_operation, operation

    @staticmethod
    async def update_operation(
        session: AsyncSession,
        tenant_id: str,
        route_id: int,
        process_operation_id: int,
        update_data: ProcessOperationUpdateSchema,
    ) -> tuple[ProcessOperationModel, OperationModel] | None:
        """修改路线步骤，只更新请求中实际传入的字段。"""

        current = await ProcessRouteCRUD.get_operation_by_id(
            session=session,
            tenant_id=tenant_id,
            route_id=route_id,
            process_operation_id=process_operation_id,
        )
        if current is None:
            return None

        process_operation, current_operation = current
        data = update_data.model_dump(exclude_unset=True, exclude_none=True)
        new_operation_id = data.get("operation_id", process_operation.operation_id)
        new_seq_no = data.get("seq_no", process_operation.seq_no)

        if new_operation_id != process_operation.operation_id:
            new_operation = await session.scalar(
                select(OperationModel).where(
                    OperationModel.id == new_operation_id,
                    OperationModel.tenant_id == tenant_id,
                    OperationModel.status == "ACTIVE",
                )
            )
            if new_operation is None:
                raise CustomException(msg="新的工艺字典操作不存在或已停用", status_code=400)
        else:
            new_operation = current_operation

        duplicate = await session.scalar(
            select(ProcessOperationModel.id).where(
                ProcessOperationModel.tenant_id == tenant_id,
                ProcessOperationModel.route_id == route_id,
                ProcessOperationModel.seq_no == new_seq_no,
                ProcessOperationModel.id != process_operation_id,
                ProcessOperationModel.status != "INACTIVE",
            )
        )
        if duplicate is not None:
            raise CustomException(msg="该工艺路线的步骤顺序已经存在", status_code=400)

        for field_name, field_value in data.items():
            setattr(process_operation, field_name, field_value)

        process_operation.updated_time = datetime.now(timezone.utc)
        process_operation.version = (process_operation.version or 0) + 1
        await session.flush()
        await session.refresh(process_operation)
        return process_operation, new_operation

    @staticmethod
    async def deactivate_operation(
        session: AsyncSession,
        tenant_id: str,
        route_id: int,
        process_operation_id: int,
    ) -> tuple[ProcessOperationModel, OperationModel] | None:
        """停用路线步骤，保留数据库历史记录。"""

        current = await ProcessRouteCRUD.get_operation_by_id(
            session=session,
            tenant_id=tenant_id,
            route_id=route_id,
            process_operation_id=process_operation_id,
        )
        if current is None:
            return None

        process_operation, operation = current
        process_operation.status = "INACTIVE"
        process_operation.updated_time = datetime.now(timezone.utc)
        process_operation.version = (process_operation.version or 0) + 1
        await session.flush()
        await session.refresh(process_operation)
        return process_operation, operation
