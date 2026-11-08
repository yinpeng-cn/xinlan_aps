"""
MinIO 工具类
提供文件上传、下载、删除等操作
"""

from datetime import datetime
from io import BytesIO
from pathlib import Path
from urllib.parse import urljoin

from fastapi import UploadFile
from minio import Minio
from minio.error import S3Error

from app.config.setting import settings
from app.core.exceptions import CustomException
from app.core.logger import log


class MinioUtil:
    """
    MinIO 工具类
    """

    _client: Minio | None = None

    @classmethod
    def get_client(cls) -> Minio:
        """
        获取 MinIO 客户端实例（单例模式）

        返回:
        - Minio: MinIO 客户端实例
        """
        if cls._client is None:
            cls._client = Minio(
                endpoint=settings.MINIO_ENDPOINT,
                access_key=settings.MINIO_ACCESS_KEY,
                secret_key=settings.MINIO_SECRET_KEY,
                secure=settings.MINIO_SECURE,
            )
        return cls._client

    @classmethod
    def bucket_exists(cls, bucket_name: str | None = None) -> bool:
        """
        检查存储桶是否存在

        参数:
        - bucket_name (str): 存储桶名称，默认使用配置中的存储桶

        返回:
        - bool: 存储桶是否存在
        """
        bucket = bucket_name or settings.MINIO_BUCKET_NAME
        try:
            return cls.get_client().bucket_exists(bucket)
        except S3Error as e:
            log.error(f"检查存储桶失败: {e}")
            return False

    @classmethod
    def create_bucket(cls, bucket_name: str | None = None) -> bool:
        """
        创建存储桶

        参数:
        - bucket_name (str): 存储桶名称，默认使用配置中的存储桶

        返回:
        - bool: 是否创建成功
        """
        bucket = bucket_name or settings.MINIO_BUCKET_NAME
        try:
            if not cls.bucket_exists(bucket):
                cls.get_client().make_bucket(bucket)
                log.info(f"创建存储桶成功: {bucket}")
            return True
        except S3Error as e:
            log.error(f"创建存储桶失败: {e}")
            return False

    @classmethod
    async def upload_file(
        cls,
        file: UploadFile,
        object_name: str | None = None,
        bucket_name: str | None = None,
    ) -> str:
        """
        上传文件到 MinIO

        参数:
        - file (UploadFile): 上传的文件对象
        - object_name (str): 对象名称（存储路径），默认自动生成
        - bucket_name (str): 存储桶名称，默认使用配置中的存储桶

        返回:
        - str: 文件的访问 URL

        异常:
        - CustomException: 上传失败时抛出
        """
        bucket = bucket_name or settings.MINIO_BUCKET_NAME

        # 确保存储桶存在
        if not cls.bucket_exists(bucket):
            cls.create_bucket(bucket)

        # 生成对象名称
        if object_name is None:
            now = datetime.now()
            object_name = f"{now.strftime('%Y/%m/%d')}/{file.filename}"

        try:
            # 读取文件内容
            content = await file.read()
            content_length = len(content)
            content_type = file.content_type or "application/octet-stream"

            # 上传文件
            cls.get_client().put_object(
                bucket_name=bucket,
                object_name=object_name,
                data=BytesIO(content),
                length=content_length,
                content_type=content_type,
            )

            # 构建访问 URL
            protocol = "https" if settings.MINIO_SECURE else "http"
            file_url = f"{protocol}://{settings.MINIO_ENDPOINT}/{bucket}/{object_name}"

            log.info(f"MinIO 上传文件成功: {object_name}")
            return file_url

        except S3Error as e:
            log.error(f"MinIO 上传文件失败: {e}")
            raise CustomException(msg=f"文件上传失败: {e}")
        except Exception as e:
            log.error(f"MinIO 上传文件异常: {e}")
            raise CustomException(msg=f"文件上传异常: {e}")

    @classmethod
    def delete_file(cls, object_name: str, bucket_name: str | None = None) -> bool:
        """
        从 MinIO 删除文件

        参数:
        - object_name (str): 对象名称（存储路径）
        - bucket_name (str): 存储桶名称，默认使用配置中的存储桶

        返回:
        - bool: 是否删除成功
        """
        bucket = bucket_name or settings.MINIO_BUCKET_NAME
        try:
            cls.get_client().remove_object(bucket, object_name)
            log.info(f"MinIO 删除文件成功: {object_name}")
            return True
        except S3Error as e:
            log.error(f"MinIO 删除文件失败: {e}")
            return False

    @classmethod
    def get_file_url(
        cls,
        object_name: str,
        bucket_name: str | None = None,
        expires: int = 3600,
    ) -> str:
        """
        获取文件的临时访问 URL

        参数:
        - object_name (str): 对象名称（存储路径）
        - bucket_name (str): 存储桶名称，默认使用配置中的存储桶
        - expires (int): URL 过期时间（秒），默认 1 小时

        返回:
        - str: 临时访问 URL
        """
        bucket = bucket_name or settings.MINIO_BUCKET_NAME
        try:
            url = cls.get_client().presigned_get_object(bucket, object_name, expires)
            return url
        except S3Error as e:
            log.error(f"获取文件 URL 失败: {e}")
            raise CustomException(msg=f"获取文件 URL 失败: {e}")

    @classmethod
    def download_file(
        cls,
        object_name: str,
        bucket_name: str | None = None,
    ) -> BytesIO:
        """
        从 MinIO 下载文件

        参数:
        - object_name (str): 对象名称（存储路径）
        - bucket_name (str): 存储桶名称，默认使用配置中的存储桶

        返回:
        - BytesIO: 文件内容
        """
        bucket = bucket_name or settings.MINIO_BUCKET_NAME
        try:
            response = cls.get_client().get_object(bucket, object_name)
            data = BytesIO(response.read())
            response.close()
            response.release_conn()
            return data
        except S3Error as e:
            log.error(f"MinIO 下载文件失败: {e}")
            raise CustomException(msg=f"下载文件失败: {e}")
