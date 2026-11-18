from datetime import datetime
from typing import Literal

from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field


class CustomerOutSchema(BaseModel):
    # 定义了一个“客户输出数据格式”。也就是说，
    # 当程序要把客户信息返回给前端、接口调用方、或者其他系统时，
    # 就按这个格式来整理数据。

    # 这句配置的意思是：
    # 这个模型不仅可以接收“字典数据”，也可以直接从数据库对象、ORM对象的属性里取值。
    # 比如 obj.id、obj.customer_name 这样的属性，Pydantic 也能识别并转换。
    model_config = ConfigDict(from_attributes=True)

    # 客户主键ID，通常是数据库里的唯一编号
    id: int

    # 租户相关信息：
    # 如果系统是“多租户”的，一个租户可以理解为一个公司/一个客户环境
    # 这里允许为空，说明有些场景下可能没有这部分信息
    tenant_id: str | None = None
    tenant_name: str | None = None

    # 客户编码、客户名称
    # 这两个没有默认值，表示一般是必填字段
    customer_code: str
    customer_name: str

    # 客户等级、区域编码、优先级分数
    # 都允许为空，说明这些信息可能是后续补充的，不一定一开始就有
    customer_level: str | None = None
    region_code: str | None = None
    priority_score: int | None = None

    # 特殊质量要求：客户主数据页人工维护，Oracle 无来源
    quality_requirement: str | None = None

    # 合缸开关：客户主数据弹窗维护，供前端拆合缸判定使用
    allow_cross_order_combine: bool = True
    allow_cross_customer_combine: bool = False

    # 客户状态、来源系统、来源版本
    # 常见用途是：记录这条客户数据来自哪个系统、当前是什么状态
    status: str | None = None
    source_system: str | None = None
    source_version: str | None = None

    # 创建时间、更新时间
    # 用来记录这条数据是什么时候创建、什么时候被最后一次修改的
    created_time: datetime | None = None
    updated_time: datetime | None = None

    # 创建人ID、更新人ID
    # 一般用于审计：是谁创建的、是谁最后修改的
    created_id: int | None = None
    updated_id: int | None = None

    # 版本号
    # 常见用途是做数据版本控制，或者处理并发更新问题
    version: int | None = None


class CustomerQueryParam:  # noqa: B903 - FastAPI 使用该类收集查询参数
    # 这个类的作用：
    # 专门用来接收“查询客户列表时”的请求参数。
    # 比如前端调用接口时，可能会传 customer_name、customer_level 来筛选数据。
    def __init__(
        self,
        # Query(None, ...) 表示这是一个可选的查询参数
        # 如果前端没传这个参数，它的值就是 None
        customer_name: str | None = Query(None, description="客户名称"),

        # 这个参数也是可选的，用来按客户等级筛选
        # description 主要是给接口文档看的，方便别人知道这个参数是干什么的
        customer_level: str | None = Query(None, description="客户等级，例如 A 或 B"),
    ) -> None:
        # 把外部传进来的参数保存到对象里
        # 后面在接口函数或业务逻辑里，就可以用 self.customer_name / self.customer_level 取值
        self.customer_name = customer_name
        self.customer_level = customer_level


class CustomerCreateSchema(BaseModel):
    # customer_code 是必填字段
    # Field(...) 里的 ... 表示“这个值必须传”
    # min_length=1 表示至少要有 1 个字符，不能传空字符串
    customer_code: str = Field(..., min_length=1, description="客户编码")

    # customer_name 也是必填字段
    # 同样要求不能为空字符串
    customer_name: str = Field(..., min_length=1, description="客户名称")

    # 下面这些字段不是必填的，没传就用默认值
    customer_level: str | None = Field(default=None, description="客户等级")
    region_code: str | None = Field(default=None, description="区域编码")

    # priority_score 默认是 0
    # 也就是说，如果创建客户时没有传这个值，系统会自动给它设成 0
    priority_score: int = Field(default=0, description="客户优先级")

    # 合缸开关，不传时用初始口径：同客户允许、跨客户不允许
    allow_cross_order_combine: bool = Field(default=True, description="允许同客户跨订单合缸")
    allow_cross_customer_combine: bool = Field(default=False, description="允许跨客户合缸")

    # 状态：生效 ACTIVE / 停用 INACTIVE，不传时默认生效
    status: Literal["ACTIVE", "INACTIVE"] = Field(default="ACTIVE", description="客户状态")

    # 特殊质量要求：客户主数据页人工维护
    quality_requirement: str | None = Field(default=None, description="特殊质量要求")

    # source_system 默认写成 MANUAL
    # 一般表示这条数据是“人工录入”的，而不是从其他系统同步过来的
    source_system: str = Field(default="MANUAL", description="数据来源系统")

    # source_version 默认是 V1
    # 一般用于标记这条数据使用的是哪一版数据格式或来源版本
    source_version: str = Field(default="V1", description="数据版本")


class CustomerUpdateSchema(BaseModel):
    """客户修改请求模型：所有字段都可不传，只修改传入的字段。"""
    customer_name: str | None = Field(default=None, description="客户名称")
    customer_level: str | None = Field(default=None, description="客户等级，例如 A/B/C")
    region_code: str | None = Field(default=None, description="区域编码")
    priority_score: int | None = Field(default=None, description="优先级分数")
    # 合缸开关：不传即不修改；显式传 false 表示关闭
    allow_cross_order_combine: bool | None = Field(default=None, description="允许同客户跨订单合缸")
    allow_cross_customer_combine: bool | None = Field(default=None, description="允许跨客户合缸")
    # 状态：生效 ACTIVE / 停用 INACTIVE，不传即不修改
    status: Literal["ACTIVE", "INACTIVE"] | None = Field(default=None, description="客户状态")
    # 特殊质量要求：不传即不修改
    quality_requirement: str | None = Field(default=None, description="特殊质量要求")
    source_system: str | None = Field(default=None, description="来源系统")
    source_version: str | None = Field(default=None, description="来源版本")
    # str | None =
    # 例如只想把客户名称改掉，前端只传："customer_name": "杭州锦华纺织集团有限公司"，其他字段不会因为没传而被清空。
    # 暂时不允许修改：id、customer_code、tenant_id、created_time
    # 因为他们分别是客户身份、客户编号、租户归属、创建记录，不应该被普通修改接口随意改变
    # 这一步只是在定义“修改数据的格式”，还没有真的修改数据库


class CustomerDeleteOutSchema(BaseModel):
    """客户删除成功后返回的数据格式。"""

    customer_id: int = Field(..., description="已删除的客户 ID")
