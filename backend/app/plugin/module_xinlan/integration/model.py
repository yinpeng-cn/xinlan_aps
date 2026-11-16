"""备份记录表：启动时由 ORM（create_all）自动建表，不落手工 DDL。

只记录"备份档案"本身（文件、校验和、恢复演练结果），业务数据仍留在各业务表里。
"""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import MappedBase


class BackupRecordModel(MappedBase):
    """一次 pg_dump 归档 = 一行记录。"""

    __tablename__ = "xinlan_backup_record"
    __table_args__ = {"schema": "public", "comment": "APS 整库备份与恢复演练记录"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="主键")
    tenant_id: Mapped[str | None] = mapped_column(String(32), nullable=True, comment="租户ID")

    backup_no: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, comment="备份编号")
    backup_type: Mapped[str] = mapped_column(String(16), nullable=False, comment="类型 MANUAL/AUTO")
    status: Mapped[str] = mapped_column(String(16), nullable=False, comment="状态 RUNNING/SUCCESS/FAILED/EXPIRED")

    tool: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="备份工具与版本")
    db_name: Mapped[str | None] = mapped_column(String(128), nullable=True, comment="来源数据库")
    file_name: Mapped[str] = mapped_column(String(255), nullable=False, comment="文件名")
    file_path: Mapped[str] = mapped_column(String(500), nullable=False, comment="文件路径")
    size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True, comment="字节数")
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="归档 SHA256")
    object_count: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="归档内对象数")
    table_count: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="业务表数")

    rule_version: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="备份时生效的规则版本")
    plan_version: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="备份时最新计划版本")

    operator_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, comment="操作人ID")
    operator_name: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="操作人")
    message: Mapped[str | None] = mapped_column(Text, nullable=True, comment="结果说明/错误摘要")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, comment="开始时间")
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, comment="结束时间")
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="耗时秒")

    drill_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, comment="最近恢复演练时间")
    drill_status: Mapped[str | None] = mapped_column(String(16), nullable=True, comment="演练结果 OK/FAILED")
    drill_message: Mapped[str | None] = mapped_column(Text, nullable=True, comment="演练说明")
    drill_by: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="演练执行人")

    created_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, comment="创建时间")
    updated_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, comment="更新时间")
