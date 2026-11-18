"""
文件记录模型
存储文件上传记录，支持本地和MinIO存储
"""
from sqlalchemy import BigInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import ModelMixin, UserMixin


class FileRecordModel(ModelMixin, UserMixin):
    """
    文件记录表
    存储文件上传记录，支持本地和MinIO存储
    """

    __tablename__: str = "sys_file_record"
    __table_args__: dict[str, str] = {"comment": "文件记录表"}
    __loader_options__: list[str] = ["created_by", "updated_by"]

    file_name: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="原始文件名"
    )
    file_path: Mapped[str | None] = mapped_column(
        String(500), nullable=True, comment="本地存储路径"
    )
    file_url: Mapped[str] = mapped_column(
        String(500), nullable=False, comment="文件访问URL"
    )
    file_size: Mapped[int] = mapped_column(
        BigInteger, nullable=False, comment="文件大小(字节)"
    )
    file_type: Mapped[str] = mapped_column(
        String(100), nullable=False, comment="文件MIME类型"
    )
    file_extension: Mapped[str] = mapped_column(
        String(20), nullable=False, comment="文件扩展名"
    )
    storage_mode: Mapped[str] = mapped_column(
        String(20), nullable=False, comment="存储模式(local/minio/both)"
    )
    minio_object_name: Mapped[str | None] = mapped_column(
        String(500), nullable=True, comment="MinIO对象名称"
    )
    minio_bucket: Mapped[str | None] = mapped_column(
        String(64), nullable=True, comment="MinIO存储桶名称"
    )
