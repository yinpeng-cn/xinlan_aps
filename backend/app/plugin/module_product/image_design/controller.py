from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission
from app.core.router_class import OperationLogRoute
from app.plugin.module_admin.common import list_rows
from app.plugin.module_admin.tasks.model import AsyncTaskModel

from .model import (
    ImageDesignSchemeModel,
    ImageElementModel,
    ImageGenerationJobModel,
    ImageProcessOutputModel,
)

ImageDesignRouter = APIRouter(
    route_class=OperationLogRoute, prefix="/image-design", tags=["印花自动生成"]
)


@ImageDesignRouter.get("/overview", summary="印花首页")
async def overview(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["image_design:element:view"]))],
) -> JSONResponse:
    element_count = (
        await auth.db.execute(
            select(ImageElementModel).where(ImageElementModel.tenant_id == auth.tenant_id)
        )
    ).scalars().all()
    scheme_count = (
        await auth.db.execute(
            select(ImageDesignSchemeModel).where(
                ImageDesignSchemeModel.tenant_id == auth.tenant_id
            )
        )
    ).scalars().all()
    data = {
        "element_count": len(element_count),
        "scheme_count": len(scheme_count),
        "pending_review_count": len([item for item in scheme_count if item.scheme_status == "review"]),
        "monthly_generation_quota": 500,
    }
    return SuccessResponse(data=data, msg="查询印花首页成功")


@ImageDesignRouter.get("/elements", summary="元素库")
async def elements(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["image_design:element:view"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> JSONResponse:
    data = await list_rows(auth, ImageElementModel, page_no, page_size)
    return SuccessResponse(data=data, msg="查询元素库成功")


@ImageDesignRouter.post("/generate", summary="AI生成")
async def generate(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["image_design:generate:create"]))],
) -> JSONResponse:
    trace_id = f"req_{uuid4().hex[:12]}"
    task_id = f"task_img_{uuid4().hex[:12]}"
    task = AsyncTaskModel(
        tenant_id=auth.tenant_id,
        task_id=task_id,
        module_code="image_design",
        task_type="ai_generate",
        task_name="AI图案生成",
        task_status="queued",
        progress=5,
        trace_id=trace_id,
        created_id=auth.user.id if auth.user else None,
        updated_id=auth.user.id if auth.user else None,
        request_payload={"prompt": "web demo prompt"},
        result_payload={"message": "生成任务已进入统一任务中心"},
    )
    job = ImageGenerationJobModel(
        tenant_id=auth.tenant_id,
        task_id=task_id,
        prompt="融合花卉与几何纹理的春夏印花",
        job_status="queued",
        created_id=auth.user.id if auth.user else None,
        updated_id=auth.user.id if auth.user else None,
        result_object=f"tenant/{auth.tenant_id}/module/image_design/generated/{task_id}.png",
    )
    auth.db.add_all([task, job])
    await auth.db.flush()
    return SuccessResponse(
        data={"task_id": task_id, "status": "queued", "trace_id": trace_id},
        msg="AI生成任务已提交",
    )


@ImageDesignRouter.get("/jobs", summary="生成历史")
async def jobs(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["image_design:element:view"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> JSONResponse:
    data = await list_rows(auth, ImageGenerationJobModel, page_no, page_size)
    return SuccessResponse(data=data, msg="查询生成历史成功")


@ImageDesignRouter.get("/schemes", summary="设计方案")
async def schemes(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["image_design:scheme:review"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> JSONResponse:
    data = await list_rows(auth, ImageDesignSchemeModel, page_no, page_size)
    return SuccessResponse(data=data, msg="查询方案成功")


@ImageDesignRouter.get("/process-output", summary="工艺输出")
async def process_output(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["image_design:process:export"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> JSONResponse:
    data = await list_rows(auth, ImageProcessOutputModel, page_no, page_size)
    return SuccessResponse(data=data, msg="查询工艺输出成功")
