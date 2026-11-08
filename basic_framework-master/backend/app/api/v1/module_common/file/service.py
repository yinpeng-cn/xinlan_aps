from pathlib import Path

from fastapi import UploadFile

from app.config.setting import settings
from app.core.base_schema import DownloadFileSchema, UploadResponseSchema
from app.core.database import async_db_session
from app.core.exceptions import CustomException
from app.core.file_model import FileRecordModel
from app.utils.upload_util import UploadUtil


class FileService:
    """
    文件管理服务层
    """

    @classmethod
    async def upload_service(
        cls, base_url: str, file: UploadFile, upload_type: str = "local"
    ) -> dict:
        """
        上传文件。

        参数:
        - base_url (str): 基础访问 URL。
        - file (UploadFile): 上传文件对象。
        - upload_type (str): 上传类型，'local' 或 'oss'，默认 'local'。

        返回:
        - Dict: 上传响应字典。

        异常:
        - CustomException: 当未选择文件或上传类型错误时抛出。
        """
        # 检查文件是否已存在（根据文件名和大小判断）
        async with async_db_session() as session:
            from sqlalchemy import select
            from sqlalchemy.ext.asyncio import AsyncSession

            result = await session.execute(
                select(FileRecordModel).where(
                    FileRecordModel.file_name == file.filename,
                    FileRecordModel.file_size == file.size,
                    FileRecordModel.status == "0"
                )
            )
            existing_file = result.scalar_one_or_none()
            if existing_file:
                raise CustomException(msg=f"上传文件已存在: {file.filename}")

        # 执行文件上传
        if upload_type == "local":
            filename, filepath, file_url = await UploadUtil.upload_file(
                file=file, base_url=base_url
            )
        else:
            raise CustomException(msg="上传类型错误")

        # 保存文件记录到数据库
        async with async_db_session() as session:
            file_record = FileRecordModel(
                file_name=file.filename or filename,
                file_path=str(filepath) if filepath else None,
                file_url=file_url,
                file_size=file.size or 0,
                file_type=file.content_type or "application/octet-stream",
                file_extension=Path(filename).suffix if filename else "",
                storage_mode=settings.UPLOAD_STORAGE_MODE,
                minio_object_name=filename if settings.UPLOAD_STORAGE_MODE in ("minio", "both") else None,
                minio_bucket=settings.MINIO_BUCKET_NAME if settings.UPLOAD_STORAGE_MODE in ("minio", "both") else None,
                status="0",
            )
            session.add(file_record)
            await session.commit()

        return UploadResponseSchema(
            file_path=f"{filepath}",
            file_name=filename,
            origin_name=file.filename,
            file_url=f"{file_url}",
        ).model_dump()

    @classmethod
    async def download_service(cls, file_path: str) -> DownloadFileSchema:
        """
        下载文件。

        参数:
        - file_path (str): 文件路径。

        返回:
        - DownloadFileSchema: 下载文件响应对象。

        异常:
        - CustomException: 当未选择文件或文件不存在时抛出。
        """
        if not file_path:
            raise CustomException(msg="请选择要下载的文件")
        if not UploadUtil.check_file_exists(file_path):
            raise CustomException(msg="文件不存在")
        file_name = UploadUtil.download_file(file_path)

        return DownloadFileSchema(
            file_path=file_path,
            file_name=str(file_name),
        )
