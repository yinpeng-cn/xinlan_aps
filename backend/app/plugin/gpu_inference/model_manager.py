
from fastapi.concurrency import run_in_threadpool
import torch
from transformers import pipeline
import logging
from app.config.setting import settings

logger = logging.getLogger(__name__)

class ModelManager:
    def __init__(self):
        if not settings.LOCAL_GPU_ENABLE:
            logger.info("Local GPU/NPU is disabled in settings.")
            self.sentiment_pipeline = None
            return

        if settings.LOCAL_DEVICE == "auto":
            self.device = "cuda" if torch.cuda.is_available() else "cpu"
        else:
            self.device = settings.LOCAL_DEVICE
            
        logger.info(f"Using device: {self.device}")
        
        # 加载本地模型，使用配置中的模型名称
        try:
            self.sentiment_pipeline = pipeline(
                "sentiment-analysis", 
                model=settings.LOCAL_MODEL_NAME,
                device=0 if self.device == "cuda" else -1
            )
            logger.info(f"Model '{settings.LOCAL_MODEL_NAME}' loaded successfully.")
        except Exception as e:
            logger.error(f"Error loading model: {e}")
            self.sentiment_pipeline = None

    async def predict(self, text: str):
        if not self.sentiment_pipeline:
            return {"error": "Model not loaded"}
            
        # 使用 run_in_threadpool 来运行同步的推理代码
        # 这样就不会阻塞 FastAPI 的事件循环
        result = await run_in_threadpool(self.sentiment_pipeline, text)
        return result

# 在应用启动时，可以创建一个单例
model_manager: ModelManager | None = None

def get_model_manager() -> ModelManager:
    if model_manager is None:
        raise RuntimeError("ModelManager is not initialized")
    return model_manager

def startup_event():
    global model_manager
    logger.info("Starting up and loading ML model...")
    model_manager = ModelManager()

def shutdown_event():
    global model_manager
    logger.info("Shutting down and cleaning up ML model...")
    model_manager = None
