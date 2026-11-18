from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, DateTime, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import MappedBase


class ProcessRouteModel(MappedBase):
    """工艺路线数据库模型，对应 xinlan_process_route 表。"""

    # 指定数据库表名和所在的 schema
    __tablename__ = "xinlan_process_route"
    __table_args__ = {
        "schema": "public",
        "comment": "Xinlan 工艺路线",
    }

    # 数据库主键
    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
    )

    # 租户信息，用于隔离不同公司的数据
    tenant_id: Mapped[str] = mapped_column(
        String,
        nullable=False,
    )

    tenant_name: Mapped[str] = mapped_column(
        String,
        nullable=False,
    )

    # 工艺路线编号，例如 MOCK-ROUTE-BLUE
    route_code: Mapped[str] = mapped_column(
        String,
        nullable=False,
    )

    # 工艺路线版本，例如 V1
    route_version: Mapped[str] = mapped_column(
        String,
        nullable=False,
    )

    # 对应的产品 ID
    product_id: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )

    # 文件提供的路线规格；NULL 表示沿用产品主档，空串表示明确未填。
    specification: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # 工艺路线生效时间
    effective_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    # 工艺路线失效时间，可以为空
    effective_to: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # 工艺路线状态，例如 ACTIVE、DRAFT、INACTIVE
    status: Mapped[str] = mapped_column(
        String,
        nullable=False,
    )

    # 来源系统，例如 PLM、ERP、MOCK
    source_system: Mapped[str | None] = mapped_column(
        String,
        nullable=True,
    )

    # 来源数据版本，例如 MOCK-V2
    source_version: Mapped[str | None] = mapped_column(
        String,
        nullable=True,
    )

    # 创建时间
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    # 修改时间
    updated_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    # 创建人 ID
    created_id: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )

    # 修改人 ID
    updated_id: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )

    # 数据版本号
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )


class OperationModel(MappedBase):
    """工艺字典模型，对应 xinlan_operation 表。"""

    __tablename__ = "xinlan_operation"
    __table_args__ = {
        "schema": "public",
        "comment": "Xinlan 工艺字典",
    }

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
    )

    tenant_id: Mapped[str] = mapped_column(
        String,
        nullable=False,
    )

    tenant_name: Mapped[str] = mapped_column(
        String,
        nullable=False,
    )

    operation_code: Mapped[str] = mapped_column(
        String,
        nullable=False,
    )

    operation_name: Mapped[str] = mapped_column(
        String,
        nullable=False,
    )

    operation_category: Mapped[str | None] = mapped_column(
        String,
        nullable=True,
    )

    status: Mapped[str] = mapped_column(
        String,
        nullable=False,
    )

    description: Mapped[str | None] = mapped_column(
        String,
        nullable=True,
    )

    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    updated_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    created_id: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )

    updated_id: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )

    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )


class ProcessOperationModel(MappedBase):
    """工艺路线步骤模型，对应 xinlan_process_operation 表。"""

    __tablename__ = "xinlan_process_operation"
    __table_args__ = {
        "schema": "public",
        "comment": "Xinlan 工艺路线步骤",
    }

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
    )

    tenant_id: Mapped[str] = mapped_column(
        String,
        nullable=False,
    )

    tenant_name: Mapped[str] = mapped_column(
        String,
        nullable=False,
    )

    route_id: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )

    operation_id: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )

    seq_no: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    duration_mode: Mapped[str] = mapped_column(
        String,
        nullable=False,
    )

    standard_qty: Mapped[float | None] = mapped_column(
        nullable=True,
    )

    quantity_unit: Mapped[str | None] = mapped_column(
        String,
        nullable=True,
    )

    standard_minutes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    setup_minutes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    changeover_minutes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    min_transfer_minutes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    resource_type: Mapped[str] = mapped_column(
        String,
        nullable=False,
    )

    can_outsource: Mapped[bool] = mapped_column(
        nullable=False,
    )

    outsource_lead_minutes: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    status: Mapped[str] = mapped_column(
        String,
        nullable=False,
    )

    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    updated_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    created_id: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )

    updated_id: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )

    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    # 工序节拍（米/分钟），来自 ERP 各工序车速列；为空表示 ERP 无来源，退回 duration_mode 口径
    rate_m_per_min: Mapped[Decimal | None] = mapped_column(
        Numeric(18, 6),
        nullable=True,
    )

    # 节拍来源说明（ERP 表.列，或「项目侧默认」），供数据字典与页面溯源
    rate_source: Mapped[str | None] = mapped_column(
        String,
        nullable=True,
    )

    # 原高保真模板的工序参数，独立保存，不覆盖产品×设备产能矩阵。
    min_transfer_qty: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    max_batch_qty: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    loss_rate: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)


class ProcessOperationPrecedenceModel(MappedBase):
    """工序前后置关系模型，对应 xinlan_process_operation_precedence 表。"""

    __tablename__ = "xinlan_process_operation_precedence"
    __table_args__ = {
        "schema": "public",
        "comment": "Xinlan 工序前后置关系",
    }

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String, nullable=False)
    tenant_name: Mapped[str] = mapped_column(String, nullable=False)
    route_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    predecessor_operation_id: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )
    successor_operation_id: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )
    # Four scheduling dependencies: FS, SS, FF and SF.
    precedence_type: Mapped[str] = mapped_column(
        String(2),
        nullable=False,
        default="FS",
    )
    min_lag_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    max_lag_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    updated_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    created_id: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )
    updated_id: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)


class ProductResourceMappingModel(MappedBase):
    """产品与设备能力映射模型，对应 xinlan_product_resource_mapping 表。"""

    __tablename__ = "xinlan_product_resource_mapping"
    __table_args__ = {
        "schema": "public",
        "comment": "Xinlan 产品设备能力映射",
    }

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String, nullable=False)
    tenant_name: Mapped[str] = mapped_column(String, nullable=False)
    product_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    operation_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    resource_type: Mapped[str] = mapped_column(String, nullable=False)
    resource_code: Mapped[str] = mapped_column(String, nullable=False)
    mapping_type: Mapped[str] = mapped_column(String, nullable=False)
    efficiency_factor: Mapped[float] = mapped_column(nullable=False)
    min_batch_qty: Mapped[float | None] = mapped_column(nullable=True)
    max_batch_qty: Mapped[float | None] = mapped_column(nullable=True)
    source: Mapped[str | None] = mapped_column(String, nullable=True)
    effective_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    effective_to: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String, nullable=False)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    updated_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    created_id: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )
    updated_id: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
