
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from .model_manager import get_model_manager, ModelManager
from app.common.response import SuccessResponse
from app.core.exceptions import CustomException
from fastapi import status

router = APIRouter()

class PredictionRequest(BaseModel):
    text: str

@router.post("/predict", summary="使用GPU/NPU进行预测")
async def predict(
    request: Request,
    data: PredictionRequest,
    model_manager: ModelManager = Depends(get_model_manager)
):
    """
    接收文本输入并返回模型的情感分析结果。
    """
    result = await model_manager.predict(data.text)
    if isinstance(result, dict) and "error" in result:
        raise CustomException(msg=result["error"], status_code=status.HTTP_503_SERVICE_UNAVAILABLE)
    
    return SuccessResponse(data=result)
