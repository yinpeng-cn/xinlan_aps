from fastapi import APIRouter

common_router = APIRouter(prefix="/common")

# 延迟导入避免循环依赖
def _register_routers():
    from .crypto.controller import CryptoRouter
    from .file.controller import FileRouter
    from .health.controller import HealthRouter
    
    common_router.include_router(CryptoRouter)
    common_router.include_router(FileRouter)
    common_router.include_router(HealthRouter)

_register_routers()
