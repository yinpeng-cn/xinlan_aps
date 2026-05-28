import uuid

from app.api.v1.module_system.auth.schema import AuthSchema
from app.core.base_schema import BatchSetAvailable
from app.core.exceptions import CustomException
from app.scripts.init_cloud_ai_menu import seed_cloud_ai_menus, _assign_menus

from .crud import TenantCRUD
from .schema import (
    TenantCreateSchema,
    TenantOutSchema,
    TenantQueryParam,
    TenantUpdateSchema,
)


class TenantService:
    """
    租户管理模块服务层
    """

    @classmethod
    async def get_tenant_detail_service(cls, auth: AuthSchema, id: int) -> dict:
        """
        获取租户详情。

        参数:
        - auth (AuthSchema): 认证对象。
        - id (int): 租户 ID。

        返回:
        - dict: 租户详情对象。
        """
        tenant = await TenantCRUD(auth).get_by_id_crud(id=id)
        return TenantOutSchema.model_validate(tenant).model_dump()

    @classmethod
    async def get_tenant_page_service(
        cls,
        auth: AuthSchema,
        page_no: int,
        page_size: int,
        search: TenantQueryParam | None = None,
        order_by: list[dict] | None = None,
    ) -> dict:
        """
        获取租户分页列表。

        参数:
        - auth (AuthSchema): 认证对象。
        - page_no (int): 页码。
        - page_size (int): 每页条数。
        - search (TenantQueryParam | None): 查询参数对象。
        - order_by (list[dict] | None): 排序参数。

        返回:
        - dict: 分页数据。
        """
        return await TenantCRUD(auth).page(
            offset=(page_no - 1) * page_size,
            limit=page_size,
            order_by=order_by or [{"order": "asc"}],
            search=search.__dict__ if search else {},
            out_schema=TenantOutSchema,
        )

    @classmethod
    async def get_tenant_list_service(
        cls,
        auth: AuthSchema,
        search: TenantQueryParam | None = None,
        order_by: list[dict] | None = None,
    ) -> list[dict]:
        """
        获取全部租户列表。

        参数:
        - auth (AuthSchema): 认证对象。
        - search (TenantQueryParam | None): 查询参数对象。
        - order_by (list[dict] | None): 排序参数。

        返回:
        - list[dict]: 租户列表。
        """
        tenant_list = await TenantCRUD(auth).get_list_crud(
            search=search.__dict__ if isinstance(search, TenantQueryParam) else (search or {}),
            order_by=order_by or [{"order": "asc"}],
        )
        return [TenantOutSchema.model_validate(t).model_dump() for t in tenant_list]

    @classmethod
    async def create_tenant_service(cls, auth: AuthSchema, data: TenantCreateSchema) -> dict:
        """
        创建租户。

        参数:
        - auth (AuthSchema): 认证对象。
        - data (TenantCreateSchema): 租户创建对象。

        返回:
        - dict: 新创建的租户对象。

        异常:
        - CustomException: 当租户名称已存在时抛出。
        """
        tenant = await TenantCRUD(auth).get(name=data.name)
        if tenant:
            raise CustomException(msg="创建失败，该租户名称已存在")

        if data.code:
            exist = await TenantCRUD(auth).get(code=data.code)
            if exist:
                raise CustomException(msg="创建失败，该租户编码已存在")

        obj = await TenantCRUD(auth).create(data=data)
        # 自动生成全局唯一租户ID（32位十六进制，适配String(32)）
        obj.tenant_id = uuid.uuid4().hex
        await auth.db.flush()
        await auth.db.refresh(obj)

        # 自动为新租户初始化 AI 调用治理菜单（含 type-3 按钮权限）
        try:
            sync_conn = auth.db.sync_session.connection()
            menu_ids = seed_cloud_ai_menus(sync_conn, obj.tenant_id)
            _assign_menus(sync_conn, obj.tenant_id, menu_ids)
            await auth.db.flush()
        except Exception:
            pass  # 菜单初始化失败不阻断租户创建

        return TenantOutSchema.model_validate(obj).model_dump()

    @classmethod
    async def update_tenant_service(cls, auth: AuthSchema, id: int, data: TenantUpdateSchema) -> dict:
        """
        更新租户。

        参数:
        - auth (AuthSchema): 认证对象。
        - id (int): 租户 ID。
        - data (TenantUpdateSchema): 租户更新对象。

        返回:
        - dict: 更新后的租户对象。

        异常:
        - CustomException: 当租户不存在或名称重复时抛出。
        """
        tenant = await TenantCRUD(auth).get_by_id_crud(id=id)
        if not tenant:
            raise CustomException(msg="更新失败，该租户不存在")

        if id == 1:
            raise CustomException(msg="默认租户不可编辑")

        exist_tenant = await TenantCRUD(auth).get(name=data.name)
        if exist_tenant and exist_tenant.id != id:
            raise CustomException(msg="更新失败，租户名称重复")

        if data.code:
            exist = await TenantCRUD(auth).get(code=data.code)
            if exist and exist.id != id:
                raise CustomException(msg="更新失败，租户编码重复")

        obj = await TenantCRUD(auth).update(id=id, data=data)
        return TenantOutSchema.model_validate(obj).model_dump()

    @classmethod
    async def delete_tenant_service(cls, auth: AuthSchema, ids: list[int]) -> None:
        """
        删除租户。

        参数:
        - auth (AuthSchema): 认证对象。
        - ids (List[int]): 租户 ID 列表。

        返回:
        - None

        异常:
        - CustomException: 当删除对象为空时抛出。
        """
        if len(ids) < 1:
            raise CustomException(msg="删除失败，删除对象不能为空")

        if 1 in ids:
            raise CustomException(msg="默认租户不可删除")

        await TenantCRUD(auth).delete(ids=ids)

    @classmethod
    async def batch_set_available_service(cls, auth: AuthSchema, data: BatchSetAvailable) -> None:
        """
        批量设置租户可用状态。

        参数:
        - auth (AuthSchema): 认证对象。
        - data (BatchSetAvailable): 批量设置可用状态对象。

        返回:
        - None
        """
        await TenantCRUD(auth).set_available_crud(ids=data.ids, status=data.status)
