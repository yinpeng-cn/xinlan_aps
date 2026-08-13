from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.common.response import SuccessResponse
from app.core.exceptions import CustomException
from app.utils.crypto_util import CryptoUtil

CryptoRouter = APIRouter(prefix="/crypto", tags=["加密解密工具"])


class EncryptRequest(BaseModel):
    """加密请求"""

    plain_text: str = Field(..., min_length=1, description="待加密的明文")


class DecryptRequest(BaseModel):
    """解密请求"""

    encrypted_text: str = Field(..., min_length=1, description="待解密的密文（支持 ENC(...) 格式或纯密文）")


class CryptoOutSchema(BaseModel):
    """加密/解密响应"""

    result: str = Field(..., description="处理结果")
    original: str = Field(..., description="原始输入")
    is_encrypted: bool = Field(default=False, description="输入是否为加密格式")


@CryptoRouter.post(
    "/encrypt",
    summary="加密字符串",
    description="将明文加密为 ENC(密文) 格式，可直接用于 .env 配置文件",
    response_model=CryptoOutSchema,
)
async def encrypt_string_controller(data: EncryptRequest) -> JSONResponse:
    """
    加密字符串

    参数:
    - data (EncryptRequest): 加密请求模型

    返回:
    - JSONResponse: 包含加密结果的JSON响应
    """
    try:
        encrypted = CryptoUtil.encrypt_with_prefix(data.plain_text)
        result = CryptoOutSchema(
            result=encrypted,
            original=data.plain_text,
            is_encrypted=False,
        )
        return SuccessResponse(data=result.model_dump(), msg="加密成功")
    except Exception as e:
        raise CustomException(msg=f"加密失败: {e!s}")


@CryptoRouter.post(
    "/decrypt",
    summary="解密字符串",
    description="将 ENC(密文) 格式的加密字符串解密为明文",
    response_model=CryptoOutSchema,
)
async def decrypt_string_controller(data: DecryptRequest) -> JSONResponse:
    """
    解密字符串

    参数:
    - data (DecryptRequest): 解密请求模型

    返回:
    - JSONResponse: 包含解密结果的JSON响应
    """
    try:
        is_encrypted = CryptoUtil.is_encrypted(data.encrypted_text)
        decrypted = CryptoUtil.decrypt_if_encrypted(data.encrypted_text)
        result = CryptoOutSchema(
            result=decrypted,
            original=data.encrypted_text,
            is_encrypted=is_encrypted,
        )
        return SuccessResponse(data=result.model_dump(), msg="解密成功")
    except Exception as e:
        raise CustomException(msg=f"解密失败: {e!s}")
