from sqlalchemy.ext.asyncio import AsyncSession

from .crud import CustomerCRUD
from .schema import CustomerCreateSchema, CustomerOutSchema,CustomerUpdateSchema





class CustomerService:
    @staticmethod
    async def get_list_service(
    # “查询客户列表”的业务函数    
        session: AsyncSession,
        tenant_id: str,
        # session：数据库会话对象，也就是前面说的 db
        customer_name: str | None = None,
        customer_level: str | None = None,
        # 这个参数可以传字符串，也可以不传；如果不传，默认是空。”
        # 这一层接收了 controller 传过来的查询条件
    ) -> list[dict]:
        customers = await CustomerCRUD.get_list(
        # 真正的数据库查询，交给 CustomerCRUD.get_list 去做    
            session=session,
            tenant_id=tenant_id,
            customer_name=customer_name,
            customer_level=customer_level,
        )

        # 将数据库对象转换为浏览器可识别的 JSON 数据。
        return [
            CustomerOutSchema.model_validate(customer).model_dump(mode="json")
            for customer in customers
        ]
        # CustomerOutSchema.model_validate(customer)表示把数据库对象
        # 按 CustomerOutSchema 的规则检查并转换一下
        # .model_dump(mode="json")把数据库查出来的客户对象，
        # 转换成可返回给前端的标准字典数据。
        """
        上面3行代码等价于:
        result = []
        for customer in customers:
            item = CustomerOutSchema.model_validate(customer).model_dump(mode="json")
            result.append(item)
        return result
        """





    @staticmethod
    async def get_detail_service(
        session: AsyncSession,
        tenant_id: str,
        customer_id: int,
    ) -> dict | None:
        # 调用 CRUD 层，根据客户主键查询一条记录。
        customer = await CustomerCRUD.get_by_id(
            session=session,
            tenant_id=tenant_id,
            customer_id=customer_id,
        )

        # 数据库没有对应记录时，先返回 None。
        # controller.py 会根据这个结果决定是否返回“客户不存在”。
        if customer is None:
            return None

        # 将 SQLAlchemy 的客户对象转换为普通 JSON 字典。
        # mode="json" 会把时间等特殊类型转换成浏览器能识别的格式。
        return CustomerOutSchema.model_validate(customer).model_dump(mode="json")  


    
    @staticmethod
    async def create_service(
        session: AsyncSession,
        tenant_id: str,
        data: CustomerCreateSchema,
    ) -> dict:
        # 调用 CRUD 层，将新客户写入数据库。
        customer = await CustomerCRUD.create(
            session=session,
            tenant_id=tenant_id,
            data=data,
        )

        # 将新建后的数据库对象转换为浏览器可读取的 JSON 数据。
        return CustomerOutSchema.model_validate(customer).model_dump(mode="json")    



    @classmethod
    async def update_service(
        cls,
        session: AsyncSession,
        tenant_id: str,
        customer_id: int,
        update_data: CustomerUpdateSchema,
    ):
        """修改客户：只更新请求中实际传入的字段。"""

        customer = await CustomerCRUD.update(
            session=session,
            tenant_id=tenant_id,
            customer_id=customer_id,
            update_data=update_data,
        )

        # CRUD 找不到对应客户时会返回 None，这里把它变成“客户不存在”的业务提示。
        if customer is None:
            return None

        return CustomerOutSchema.model_validate(customer).model_dump(mode="json")


    @staticmethod
    async def delete_service(
        session: AsyncSession,
        tenant_id: str,
        customer_id: int,
    ) -> dict | None:
        """
        删除客户的业务方法。

        返回值：
        - 删除成功：返回被删除客户的 ID。
        - 客户不存在：返回 None。
        """

        # 调用 CRUD 层执行真正的数据库删除操作。
        # deleted 是 True 表示删除成功，False 表示没找到客户。
        deleted = await CustomerCRUD.delete(
            session=session,
            tenant_id=tenant_id,
            customer_id=customer_id,
        )

        # 业务层把“删除失败”统一转换成 None。
        # controller.py 看到 None 后，会返回 HTTP 404。
        if not deleted:
            return None

        # 返回简单结果给 controller，供接口成功响应使用。
        return {"customer_id": customer_id}
          
