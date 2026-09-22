from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, DateTime, Integer, Numeric, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import MappedBase


class BeamModel(MappedBase):
    """织轴台账，对应 public.xinlan_beam。"""

    __tablename__ = "xinlan_beam"
    __table_args__ = {"schema": "public"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    beam_code: Mapped[str] = mapped_column(String(64), nullable=False)
    beam_type: Mapped[str] = mapped_column(String(32), nullable=False)
    specification: Mapped[str | None] = mapped_column(String(128), nullable=True)
    capacity: Mapped[Decimal | None] = mapped_column(Numeric(18, 3), nullable=True)
    capacity_unit: Mapped[str | None] = mapped_column(String(16), nullable=True)
    width: Mapped[Decimal | None] = mapped_column(Numeric(18, 3), nullable=True)
    workshop_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    location_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    is_universal: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    compatible_machine_types: Mapped[list | None] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    current_machine_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    current_batch_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    expected_off_machine_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    actual_off_machine_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expected_return_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    actual_return_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    turnover_buffer_minutes: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    updated_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    version: Mapped[int | None] = mapped_column(nullable=True)


class CombModel(MappedBase):
    """钢筘台账，对应 public.xinlan_comb。"""

    __tablename__ = "xinlan_comb"
    __table_args__ = {"schema": "public"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    comb_code: Mapped[str] = mapped_column(String(64), nullable=False)
    comb_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    specification: Mapped[str | None] = mapped_column(String(128), nullable=True)
    width: Mapped[Decimal | None] = mapped_column(Numeric(18, 3), nullable=True)
    workshop_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    location_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    created_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    updated_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    version: Mapped[int | None] = mapped_column(nullable=True)
