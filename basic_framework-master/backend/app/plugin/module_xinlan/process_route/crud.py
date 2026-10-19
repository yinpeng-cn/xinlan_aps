from collections.abc import Sequence
from datetime import datetime, timezone

from sqlalchemy import and_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.api.v1.module_system.tenant.model import TenantModel
from app.core.exceptions import CustomException
from app.plugin.module_xinlan.equipment.model import MachineModel, WorkshopModel

from .model import (
    OperationModel,
    ProcessOperationModel,
    ProcessOperationPrecedenceModel,
    ProcessRouteModel,
    ProductResourceMappingModel,
)
from .schema import (
    ProcessOperationCreateSchema,
    ProcessOperationUpdateSchema,
    ProcessPrecedenceCreateSchema,
    ProcessPrecedenceUpdateSchema,
    ProcessRouteCreateSchema,
    ProcessRouteUpdateSchema,
    ProductResourceMappingCreateSchema,
    ProductResourceMappingUpdateSchema,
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
    async def get_all_operation_list(
        session: AsyncSession,
        tenant_id: str,
        route_status: str | None = None,
    ) -> Sequence[tuple[ProcessOperationModel, OperationModel]]:
        """一次取回当前租户全部路线的步骤。

        迁移后路线有 1800+ 条，前端按路线逐条请求会打出 1800+ 次接口，
        把 10 个连接的池占满，工艺数据页要等两三分钟才显示完整。
        route_status 过滤的是工艺路线的状态，与逐条接口的口径保持一致。
        """

        statement = (
            select(ProcessOperationModel, OperationModel)
            .join(
                OperationModel,
                OperationModel.id == ProcessOperationModel.operation_id,
            )
            .where(
                ProcessOperationModel.tenant_id == tenant_id,
                OperationModel.tenant_id == tenant_id,
            )
        )
        if route_status:
            statement = statement.join(
                ProcessRouteModel,
                and_(
                    ProcessRouteModel.tenant_id == tenant_id,
                    ProcessRouteModel.id == ProcessOperationModel.route_id,
                ),
            ).where(ProcessRouteModel.status == route_status.strip())
        statement = statement.order_by(
            ProcessOperationModel.route_id,
            ProcessOperationModel.seq_no,
            ProcessOperationModel.id,
        )
        result = await session.execute(statement)
        return result.all()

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


class ProcessPrecedenceCRUD:
    """工序前后置关系的数据访问层。"""

    @staticmethod
    def _list_statement(tenant_id: str, route_id: int):
        predecessor = aliased(OperationModel)
        successor = aliased(OperationModel)
        return (
            select(
                ProcessOperationPrecedenceModel,
                predecessor,
                successor,
            )
            .join(
                predecessor,
                predecessor.id
                == ProcessOperationPrecedenceModel.predecessor_operation_id,
            )
            .join(
                successor,
                successor.id
                == ProcessOperationPrecedenceModel.successor_operation_id,
            )
            .where(
                ProcessOperationPrecedenceModel.tenant_id == tenant_id,
                ProcessOperationPrecedenceModel.route_id == route_id,
                predecessor.tenant_id == tenant_id,
                successor.tenant_id == tenant_id,
            )
            .order_by(
                ProcessOperationPrecedenceModel.id,
            )
        )

    @staticmethod
    async def get_list(
        session: AsyncSession,
        tenant_id: str,
        route_id: int,
    ) -> Sequence[tuple]:
        """查询指定路线的全部工序衔接关系。"""
        result = await session.execute(
            ProcessPrecedenceCRUD._list_statement(tenant_id, route_id)
        )
        return result.all()

    @staticmethod
    async def get_by_id(
        session: AsyncSession,
        tenant_id: str,
        route_id: int,
        precedence_id: int,
    ) -> tuple | None:
        """按 ID 查询关系，并同时限制租户和路线范围。"""
        statement = ProcessPrecedenceCRUD._list_statement(
            tenant_id,
            route_id,
        ).where(
            ProcessOperationPrecedenceModel.id == precedence_id,
        )
        result = await session.execute(statement)
        return result.one_or_none()

    @staticmethod
    async def _validate_route(
        session: AsyncSession,
        tenant_id: str,
        route_id: int,
    ) -> None:
        route_exists = await session.scalar(
            select(ProcessRouteModel.id).where(
                ProcessRouteModel.id == route_id,
                ProcessRouteModel.tenant_id == tenant_id,
            )
        )
        if route_exists is None:
            raise CustomException(msg="工艺路线不存在", status_code=404)

    @staticmethod
    async def _validate_operations(
        session: AsyncSession,
        tenant_id: str,
        predecessor_operation_id: int,
        successor_operation_id: int,
    ) -> None:
        if predecessor_operation_id == successor_operation_id:
            raise CustomException(
                msg="前置工序和后置工序不能相同",
                status_code=400,
            )

        operation_ids = await session.scalars(
            select(OperationModel.id).where(
                OperationModel.tenant_id == tenant_id,
                OperationModel.id.in_(
                    [predecessor_operation_id, successor_operation_id]
                ),
                OperationModel.status == "ACTIVE",
            )
        )
        if len(operation_ids.all()) != 2:
            raise CustomException(
                msg="前置工序或后置工序不存在，或已停用",
                status_code=400,
            )

    @staticmethod
    async def create(
        session: AsyncSession,
        tenant_id: str,
        route_id: int,
        data: ProcessPrecedenceCreateSchema,
    ) -> tuple:
        """新增关系，并阻止重复关系和无效等待时间。"""
        await ProcessPrecedenceCRUD._validate_route(
            session,
            tenant_id,
            route_id,
        )
        await ProcessPrecedenceCRUD._validate_operations(
            session,
            tenant_id,
            data.predecessor_operation_id,
            data.successor_operation_id,
        )
        if (
            data.max_lag_minutes is not None
            and data.max_lag_minutes < data.min_lag_minutes
        ):
            raise CustomException(
                msg="最大等待时间不能小于最小等待时间",
                status_code=400,
            )

        duplicate = await session.scalar(
            select(ProcessOperationPrecedenceModel.id).where(
                ProcessOperationPrecedenceModel.tenant_id == tenant_id,
                ProcessOperationPrecedenceModel.route_id == route_id,
                ProcessOperationPrecedenceModel.predecessor_operation_id
                == data.predecessor_operation_id,
                ProcessOperationPrecedenceModel.successor_operation_id
                == data.successor_operation_id,
            )
        )
        if duplicate is not None:
            raise CustomException(msg="工序前后置关系已存在", status_code=400)

        tenant_name = await session.scalar(
            select(TenantModel.name).where(TenantModel.id == int(tenant_id))
        )
        if not tenant_name:
            raise CustomException(msg="当前租户不存在", status_code=400)

        now = datetime.now(timezone.utc)
        model = ProcessOperationPrecedenceModel(
            **data.model_dump(),
            tenant_id=tenant_id,
            tenant_name=tenant_name,
            route_id=route_id,
            created_time=now,
            updated_time=now,
            version=1,
        )
        session.add(model)
        await session.flush()
        return await ProcessPrecedenceCRUD.get_by_id(
            session,
            tenant_id,
            route_id,
            model.id,
        )

    @staticmethod
    async def update(
        session: AsyncSession,
        tenant_id: str,
        route_id: int,
        precedence_id: int,
        update_data: ProcessPrecedenceUpdateSchema,
    ) -> tuple | None:
        """修改关系，只更新请求中真正传入的字段。"""
        current = await ProcessPrecedenceCRUD.get_by_id(
            session,
            tenant_id,
            route_id,
            precedence_id,
        )
        if current is None:
            return None

        model = current[0]
        data = update_data.model_dump(
            exclude_unset=True,
            exclude_none=True,
        )
        predecessor_id = data.get(
            "predecessor_operation_id",
            model.predecessor_operation_id,
        )
        successor_id = data.get(
            "successor_operation_id",
            model.successor_operation_id,
        )
        await ProcessPrecedenceCRUD._validate_operations(
            session,
            tenant_id,
            predecessor_id,
            successor_id,
        )
        min_lag = data.get("min_lag_minutes", model.min_lag_minutes)
        max_lag = data.get("max_lag_minutes", model.max_lag_minutes)
        if max_lag is not None and max_lag < min_lag:
            raise CustomException(
                msg="最大等待时间不能小于最小等待时间",
                status_code=400,
            )

        duplicate = await session.scalar(
            select(ProcessOperationPrecedenceModel.id).where(
                ProcessOperationPrecedenceModel.tenant_id == tenant_id,
                ProcessOperationPrecedenceModel.route_id == route_id,
                ProcessOperationPrecedenceModel.predecessor_operation_id
                == predecessor_id,
                ProcessOperationPrecedenceModel.successor_operation_id
                == successor_id,
                ProcessOperationPrecedenceModel.id != precedence_id,
            )
        )
        if duplicate is not None:
            raise CustomException(msg="修改后的工序前后置关系已存在", status_code=400)

        for field_name, field_value in data.items():
            setattr(model, field_name, field_value)
        model.updated_time = datetime.now(timezone.utc)
        model.version = (model.version or 0) + 1
        await session.flush()
        return await ProcessPrecedenceCRUD.get_by_id(
            session,
            tenant_id,
            route_id,
            precedence_id,
        )

    @staticmethod
    async def deactivate(
        session: AsyncSession,
        tenant_id: str,
        route_id: int,
        precedence_id: int,
    ) -> tuple | None:
        """停用关系。关系表没有 status 字段，因此采用删除记录。"""
        current = await ProcessPrecedenceCRUD.get_by_id(
            session,
            tenant_id,
            route_id,
            precedence_id,
        )
        if current is None:
            return None
        await session.delete(current[0])
        await session.flush()
        return current


class ProductResourceMappingCRUD:
    """产品与设备能力映射的数据访问层。"""

    @staticmethod
    def _list_statement(tenant_id: str, product_id: int):
        return (
            select(
                ProductResourceMappingModel,
                OperationModel,
                MachineModel,
                WorkshopModel,
            )
            .join(
                OperationModel,
                OperationModel.id == ProductResourceMappingModel.operation_id,
            )
            # 设备映射允许存在非设备资源，因此使用外连接；不存在设备台账时，
            # 接口仍返回映射本身，由前端明确提示而不是误显示为可用设备。
            .outerjoin(
                MachineModel,
                and_(
                    MachineModel.tenant_id == ProductResourceMappingModel.tenant_id,
                    ProductResourceMappingModel.resource_type == "MACHINE",
                    MachineModel.machine_code == ProductResourceMappingModel.resource_code,
                ),
            )
            .outerjoin(
                WorkshopModel,
                and_(
                    WorkshopModel.tenant_id == MachineModel.tenant_id,
                    WorkshopModel.id == MachineModel.workshop_id,
                ),
            )
            .where(
                ProductResourceMappingModel.tenant_id == tenant_id,
                ProductResourceMappingModel.product_id == product_id,
                OperationModel.tenant_id == tenant_id,
            )
            .order_by(
                ProductResourceMappingModel.operation_id,
                ProductResourceMappingModel.resource_code,
                ProductResourceMappingModel.id,
            )
        )

    @staticmethod
    async def _validate_product(
        session: AsyncSession,
        tenant_id: str,
        product_id: int,
    ) -> None:
        product_exists = await session.scalar(
            text(
                """
                SELECT 1
                FROM public.xinlan_product
                WHERE id = :product_id AND tenant_id = :tenant_id
                """
            ),
            {"product_id": product_id, "tenant_id": tenant_id},
        )
        if product_exists is None:
            raise CustomException(msg="产品不存在", status_code=404)

    @staticmethod
    async def _validate_operation(
        session: AsyncSession,
        tenant_id: str,
        operation_id: int,
    ) -> None:
        operation_exists = await session.scalar(
            select(OperationModel.id).where(
                OperationModel.id == operation_id,
                OperationModel.tenant_id == tenant_id,
                OperationModel.status == "ACTIVE",
            )
        )
        if operation_exists is None:
            raise CustomException(msg="工艺字典工序不存在或已停用", status_code=400)

    @staticmethod
    async def _validate_min_continuous_qty(
        session: AsyncSession,
        tenant_id: str,
        resource_type: str,
        resource_code: str,
        efficiency_factor: float | None,
        min_batch_qty: float | None,
    ) -> None:
        """校验最小连续量不得超过该产品设备映射的有效产能。"""
        if resource_type != "MACHINE" or min_batch_qty is None:
            return
        try:
            minimum = float(min_batch_qty)
            factor = float(efficiency_factor if efficiency_factor is not None else 1)
        except (TypeError, ValueError):
            return
        if minimum <= 0:
            return
        machine = await session.execute(
            select(MachineModel.actual_capacity, MachineModel.batch_capacity).where(
                MachineModel.tenant_id == tenant_id,
                MachineModel.machine_code == resource_code,
            )
        )
        row = machine.one_or_none()
        if row is None:
            return
        actual = float(row.actual_capacity or 0)
        standard = float(row.batch_capacity or 0)
        base = actual if actual > 0 else standard
        effective = base * factor
        if minimum > effective:
            raise CustomException(
                msg=(
                    f"最小连续量 {minimum:g} 不能大于有效产能 {effective:g}；"
                    "有效产能按实际产能（缺失时回退标准产能）×效率计算"
                ),
                status_code=400,
            )

    @staticmethod
    async def get_list(
        session: AsyncSession,
        tenant_id: str,
        product_id: int,
    ) -> Sequence[tuple]:
        await ProductResourceMappingCRUD._validate_product(
            session,
            tenant_id,
            product_id,
        )
        result = await session.execute(
            ProductResourceMappingCRUD._list_statement(
                tenant_id,
                product_id,
            )
        )
        return result.all()

    @staticmethod
    async def get_by_id(
        session: AsyncSession,
        tenant_id: str,
        product_id: int,
        mapping_id: int,
    ) -> tuple | None:
        statement = ProductResourceMappingCRUD._list_statement(
            tenant_id,
            product_id,
        ).where(ProductResourceMappingModel.id == mapping_id)
        result = await session.execute(statement)
        return result.one_or_none()

    @staticmethod
    async def create(
        session: AsyncSession,
        tenant_id: str,
        product_id: int,
        data: ProductResourceMappingCreateSchema,
    ) -> tuple:
        await ProductResourceMappingCRUD._validate_product(
            session,
            tenant_id,
            product_id,
        )
        await ProductResourceMappingCRUD._validate_operation(
            session,
            tenant_id,
            data.operation_id,
        )
        if (
            data.max_batch_qty is not None
            and data.min_batch_qty is not None
            and data.max_batch_qty < data.min_batch_qty
        ):
            raise CustomException(msg="最大批量不能小于最小批量", status_code=400)
        await ProductResourceMappingCRUD._validate_min_continuous_qty(
            session,
            tenant_id,
            data.resource_type,
            data.resource_code,
            data.efficiency_factor,
            data.min_batch_qty,
        )

        duplicate = await session.scalar(
            select(ProductResourceMappingModel.id).where(
                ProductResourceMappingModel.tenant_id == tenant_id,
                ProductResourceMappingModel.product_id == product_id,
                ProductResourceMappingModel.operation_id == data.operation_id,
                ProductResourceMappingModel.resource_type == data.resource_type,
                ProductResourceMappingModel.resource_code == data.resource_code,
            )
        )
        if duplicate is not None:
            raise CustomException(msg="产品与设备能力映射已存在", status_code=400)

        tenant_name = await session.scalar(
            select(TenantModel.name).where(TenantModel.id == int(tenant_id))
        )
        if not tenant_name:
            raise CustomException(msg="当前租户不存在", status_code=400)

        now = datetime.now(timezone.utc)
        data_dict = data.model_dump(exclude_none=True)
        data_dict.setdefault("effective_from", now)
        model = ProductResourceMappingModel(
            **data_dict,
            tenant_id=tenant_id,
            tenant_name=tenant_name,
            product_id=product_id,
            created_time=now,
            updated_time=now,
            version=1,
        )
        session.add(model)
        await session.flush()
        return await ProductResourceMappingCRUD.get_by_id(
            session,
            tenant_id,
            product_id,
            model.id,
        )

    @staticmethod
    async def update(
        session: AsyncSession,
        tenant_id: str,
        product_id: int,
        mapping_id: int,
        update_data: ProductResourceMappingUpdateSchema,
    ) -> tuple | None:
        current = await ProductResourceMappingCRUD.get_by_id(
            session,
            tenant_id,
            product_id,
            mapping_id,
        )
        if current is None:
            return None

        model = current[0]
        data = update_data.model_dump(
            exclude_unset=True,
            exclude_none=True,
        )
        operation_id = data.get("operation_id", model.operation_id)
        await ProductResourceMappingCRUD._validate_operation(
            session,
            tenant_id,
            operation_id,
        )
        min_batch_qty = data.get("min_batch_qty", model.min_batch_qty)
        max_batch_qty = data.get("max_batch_qty", model.max_batch_qty)
        if (
            max_batch_qty is not None
            and min_batch_qty is not None
            and max_batch_qty < min_batch_qty
        ):
            raise CustomException(msg="最大批量不能小于最小批量", status_code=400)
        await ProductResourceMappingCRUD._validate_min_continuous_qty(
            session,
            tenant_id,
            data.get("resource_type", model.resource_type),
            data.get("resource_code", model.resource_code),
            data.get("efficiency_factor", model.efficiency_factor),
            min_batch_qty,
        )

        unique_fields = {
            "operation_id": operation_id,
            "resource_type": data.get("resource_type", model.resource_type),
            "resource_code": data.get("resource_code", model.resource_code),
        }
        duplicate = await session.scalar(
            select(ProductResourceMappingModel.id).where(
                ProductResourceMappingModel.tenant_id == tenant_id,
                ProductResourceMappingModel.product_id == product_id,
                ProductResourceMappingModel.operation_id
                == unique_fields["operation_id"],
                ProductResourceMappingModel.resource_type
                == unique_fields["resource_type"],
                ProductResourceMappingModel.resource_code
                == unique_fields["resource_code"],
                ProductResourceMappingModel.id != mapping_id,
            )
        )
        if duplicate is not None:
            raise CustomException(msg="修改后的产品设备能力映射已存在", status_code=400)

        for field_name, field_value in data.items():
            setattr(model, field_name, field_value)
        model.updated_time = datetime.now(timezone.utc)
        model.version = (model.version or 0) + 1
        await session.flush()
        return await ProductResourceMappingCRUD.get_by_id(
            session,
            tenant_id,
            product_id,
            mapping_id,
        )

    @staticmethod
    async def deactivate(
        session: AsyncSession,
        tenant_id: str,
        product_id: int,
        mapping_id: int,
    ) -> tuple | None:
        """停用映射，保留历史记录。"""
        current = await ProductResourceMappingCRUD.get_by_id(
            session,
            tenant_id,
            product_id,
            mapping_id,
        )
        if current is None:
            return None
        model = current[0]
        model.status = "INACTIVE"
        model.updated_time = datetime.now(timezone.utc)
        model.version = (model.version or 0) + 1
        await session.flush()
        return await ProductResourceMappingCRUD.get_by_id(
            session,
            tenant_id,
            product_id,
            mapping_id,
        )
