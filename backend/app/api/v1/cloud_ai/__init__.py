"""
cloud_ai API 路由汇总 - 规范第8节

管理接口路径前缀统一为 /cloud-ai。
"""
from fastapi import APIRouter

from .provider import ProviderRouter
from .endpoint import EndpointRouter
from .tenant_model import TenantModelRouter
from .call_log import CallLogRouter, StatRouter
from .invoke import InvokeRouter
from .auth import CloudAiAuthRouter
from .recharge import RechargeRouter
from .dashboard import DashboardRouter

cloud_ai_router = APIRouter(prefix="/cloud-ai")

cloud_ai_router.include_router(ProviderRouter)
cloud_ai_router.include_router(EndpointRouter)
cloud_ai_router.include_router(TenantModelRouter)
cloud_ai_router.include_router(CallLogRouter)
cloud_ai_router.include_router(StatRouter)
cloud_ai_router.include_router(InvokeRouter)
cloud_ai_router.include_router(CloudAiAuthRouter)
cloud_ai_router.include_router(RechargeRouter)
cloud_ai_router.include_router(DashboardRouter)
