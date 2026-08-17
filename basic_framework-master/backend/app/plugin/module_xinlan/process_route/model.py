from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Integer, String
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