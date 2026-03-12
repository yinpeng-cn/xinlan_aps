import uuid

from app.api.v1.module_system.auth.schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.logger import log

from .crud import ProcessProfileCRUD
from .schema import (
    ProcessCreateSchema,
    ProcessOutSchema,
    ProcessQueryParam,
    ProcessStatusUpdateSchema,
    ProcessUpdateSchema,
)


class ProcessManageService:
    """工艺管理服务层"""

    @classmethod
    def _generate_process_code(cls, spec_height: float) -> str:
        """生成工艺编号"""
        height_str = str(int(spec_height))
        short_uuid = uuid.uuid4().hex[:6].upper()
        return f"P{height_str}-{short_uuid}"

    @classmethod
    async def get_process_list_service(
        cls,
        auth: AuthSchema,
        search: ProcessQueryParam | None = None,
        order_by: list[dict] | None = None,
    ) -> list[dict]:
        """
        获取工艺列表

        参数:
        - auth (AuthSchema): 认证信息
        - search (ProcessQueryParam | None): 查询参数
        - order_by (list[dict] | None): 排序参数

        返回:
        - list[dict]: 工艺列表
        """
        search_dict = search.__dict__ if search else {}
        obj_list = await ProcessProfileCRUD(auth).get_process_list(
            search=search_dict, order_by=order_by
        )
        return [ProcessOutSchema.model_validate(obj).model_dump() for obj in obj_list]

    @classmethod
    async def get_process_detail_service(
        cls, auth: AuthSchema, process_code: str
    ) -> dict:
        """
        获取工艺详情

        参数:
        - auth (AuthSchema): 认证信息
        - process_code (str): 工艺编号

        返回:
        - dict: 工艺详情
        """
        obj = await ProcessProfileCRUD(auth).get_by_process_code(process_code=process_code)
        if not obj:
            raise CustomException(msg=f"工艺编号 {process_code} 不存在")
        return ProcessOutSchema.model_validate(obj).model_dump()

    @classmethod
    async def create_process_service(
        cls, auth: AuthSchema, data: ProcessCreateSchema
    ) -> dict:
        """
        创建工艺

        参数:
        - auth (AuthSchema): 认证信息
        - data (ProcessCreateSchema): 创建数据

        返回:
        - dict: 创建结果
        """
        process_code = cls._generate_process_code(data.spec_height)

        create_data = data.model_dump()
        create_data["process_code"] = process_code

        obj = await ProcessProfileCRUD(auth).create_process(data=create_data)
        log.info(f"创建工艺成功: process_code={process_code}")
        return ProcessOutSchema.model_validate(obj).model_dump()

    @classmethod
    async def update_process_service(
        cls, auth: AuthSchema, process_code: str, data: ProcessUpdateSchema
    ) -> dict:
        """
        更新工艺

        参数:
        - auth (AuthSchema): 认证信息
        - process_code (str): 工艺编号
        - data (ProcessUpdateSchema): 更新数据

        返回:
        - dict: 更新结果
        """
        obj = await ProcessProfileCRUD(auth).get_by_process_code(process_code=process_code)
        if not obj:
            raise CustomException(msg=f"工艺编号 {process_code} 不存在")

        update_data = data.model_dump(exclude_unset=True)
        updated_obj = await ProcessProfileCRUD(auth).update_process(id=obj.id, data=update_data)
        log.info(f"更新工艺成功: process_code={process_code}")
        return ProcessOutSchema.model_validate(updated_obj).model_dump()

    @classmethod
    async def update_process_status_service(
        cls, auth: AuthSchema, process_code: str, data: ProcessStatusUpdateSchema
    ) -> dict:
        """
        更新工艺状态

        参数:
        - auth (AuthSchema): 认证信息
        - process_code (str): 工艺编号
        - data (ProcessStatusUpdateSchema): 状态数据

        返回:
        - dict: 更新结果
        """
        if data.status not in ("启用", "禁用", "废弃"):
            raise CustomException(msg="状态值无效，应为: 启用/禁用/废弃")

        obj = await ProcessProfileCRUD(auth).get_by_process_code(process_code=process_code)
        if not obj:
            raise CustomException(msg=f"工艺编号 {process_code} 不存在")

        await ProcessProfileCRUD(auth).update_status(ids=[obj.id], status=data.status)
        log.info(f"更新工艺状态成功: process_code={process_code}, status={data.status}")

        updated_obj = await ProcessProfileCRUD(auth).get_by_process_code(process_code=process_code)
        return ProcessOutSchema.model_validate(updated_obj).model_dump()
