from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import MappedBase


class CustomerModel(MappedBase):
    __tablename__ = "xinlan_customer"
    __table_args__ = {"schema": "public", "comment": "Xinlan customer"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)

    tenant_id: Mapped[str | None] = mapped_column(String, nullable=True)
    tenant_name: Mapped[str | None] = mapped_column(String, nullable=True)

    customer_code: Mapped[str] = mapped_column(String, nullable=False)
    customer_name: Mapped[str] = mapped_column(String, nullable=False)
    customer_level: Mapped[str | None] = mapped_column(String, nullable=True)
    region_code: Mapped[str | None] = mapped_column(String, nullable=True)
    priority_score: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # 特殊质量要求：客户主数据页人工维护，Oracle 无来源
    quality_requirement: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # 合缸开关：前端 canCombineOrders 逐对判定合缸候选时读的就是这两列
    allow_cross_order_combine: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    allow_cross_customer_combine: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )

    status: Mapped[str | None] = mapped_column(String, nullable=True)
    source_system: Mapped[str | None] = mapped_column(String, nullable=True)
    source_version: Mapped[str | None] = mapped_column(String, nullable=True)

    created_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    updated_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    version: Mapped[int | None] = mapped_column(Integer, nullable=True)
