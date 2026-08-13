from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Request
from fastapi.responses import RedirectResponse, JSONResponse
from redis.asyncio.client import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.request import PaginationService
from app.common.response import SuccessResponse
from app.core.base_params import PaginationQueryParam
from app.core.base_schema import BatchSetAvailable
from app.core.dependencies import AuthPermission, db_getter, get_current_user, redis_getter
from app.core.logger import log
from app.core.router_class import OperationLogRoute

from .schema import (
    OauthAuthorizeReq,
    OauthClientCreateSchema,
    OauthClientDetailSchema,
    OauthClientOutSchema,
    OauthClientUpdateSchema,
    OauthRevokeReq,
    OauthTokenReq,
    OauthTokenResp,
    OauthUserInfoResp,
)
from .service import OauthClientCRUD, OauthService

OAuthRouter = APIRouter(route_class=OperationLogRoute, prefix="/oauth", tags=["OAuth2认证"])


# ==================== OAuth2 流程端点 ====================


@OAuthRouter.get(
    "/authorize",
    summary="OAuth2 授权确认页跳转",
    description="用户确认授权后重定向回外部系统",
    include_in_schema=True,
)
async def authorize_controller(
    request: Request,
    db: Annotated[AsyncSession, Depends(db_getter)],
    redis: Annotated[Redis | None, Depends(redis_getter)],
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    client_id: str = Query(..., description="客户端ID"),
    redirect_uri: str = Query(..., description="回调地址"),
    response_type: str = Query(default="code", description="响应类型"),
    scope: str = Query(default="openid,profile", description="授权范围"),
    state: str = Query(default="", description="防CSRF状态码"),
    code_challenge: str | None = Query(default=None, description="PKCE code_challenge"),
    code_challenge_method: str | None = Query(default=None, description="PKCE挑战方法"),
) -> JSONResponse:
    """用户确认授权，返回授权码"""
    from .schema import OauthAuthorizeReq
    req = OauthAuthorizeReq(
        client_id=client_id,
        redirect_uri=redirect_uri,
        response_type=response_type,
        scope=scope,
        state=state,
        code_challenge=code_challenge,
        code_challenge_method=code_challenge_method,
    )

    code = await OauthService.authorize_code_service(
        redis=redis,
        db=db, client_id=req.client_id,
        redirect_uri=req.redirect_uri,
        user_id=auth.user.id,
        scope=req.scope,
        code_challenge=req.code_challenge,
        code_challenge_method=req.code_challenge_method,
    )

    # 重定向回外部系统
    sep = "&" if "?" in req.redirect_uri else "?"
    callback_url = f"{req.redirect_uri}{sep}code={code}&state={req.state}"
    log.info(f"OAuth2授权成功: client_id={client_id}, user_id={auth.user.id}, redirect={req.redirect_uri}")
    return SuccessResponse(data={"redirect_url": callback_url}, msg="授权成功")


@OAuthRouter.post(
    "/token",
    summary="OAuth2 换取token",
    description="用授权码或refresh_token换取access_token",
    response_model=OauthTokenResp,
)
async def token_controller(
    request: Request,
    body: OauthTokenReq,
    db: Annotated[AsyncSession, Depends(db_getter)],
    redis: Annotated[Redis | None, Depends(redis_getter)],
) -> JSONResponse:
    """换取token"""
    token_resp = await OauthService.token_service(
        db=db,
        grant_type=body.grant_type,
        code=body.code,
        refresh_token=body.refresh_token,
        client_id=body.client_id,
        client_secret=body.client_secret,
        request=request,
        redis=redis,
        code_verifier=body.code_verifier,
    )
    log.info(f"OAuth2 token颁发成功: client_id={body.client_id}")
    return SuccessResponse(data=token_resp.model_dump(), msg="token获取成功")


@OAuthRouter.get(
    "/userinfo",
    summary="OAuth2 获取用户信息",
    description="验证access_token并返回用户信息",
    response_model=OauthUserInfoResp,
)
async def userinfo_controller(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    scope: str = Query(default="", description="请求的授权范围"),
) -> JSONResponse:
    """获取当前用户信息（供外部系统通过access_token调用）"""
    userinfo = await OauthService.userinfo_service(db=db, user_id=auth.user.id, scope=scope)
    return SuccessResponse(data=userinfo.model_dump(), msg="获取用户信息成功")


# ==================== OAuth2 Token撤销端点 ====================


@OAuthRouter.post(
    "/revoke",
    summary="OAuth2 撤销token",
    description="撤销access_token或refresh_token（支持Single Logout）",
)
async def revoke_token_controller(
    body: OauthRevokeReq,
    db: Annotated[AsyncSession, Depends(db_getter)],
    redis: Annotated[Redis | None, Depends(redis_getter)],
) -> JSONResponse:
    """撤销token"""
    await OauthService.revoke_token_service(
        db=db, redis=redis,
        token=body.token,
        token_type_hint=body.token_type_hint,
        client_id=body.client_id,
        client_secret=body.client_secret,
    )
    log.info(f"OAuth2 token撤销成功: client_id={body.client_id}")
    return SuccessResponse(msg="token撤销成功")


# ==================== OAuth客户端CRUD管理 ====================


@OAuthRouter.get(
    "/client/list",
    summary="查询OAuth客户端列表",
    description="查询OAuth客户端列表",
    response_model=list[OauthClientOutSchema],
)
async def get_client_list_controller(
    page: Annotated[PaginationQueryParam, Depends()],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:oauth:query"]))],
    name: str = Query(default="", description="应用名称(模糊搜索)"),
    tenant_id: str = Query(default="", description="租户ID"),
) -> JSONResponse:
    # 构建搜索条件
    search: dict = {}
    if name:
        search["name"] = ("like", name)
    if tenant_id:
        search["tenant_id"] = tenant_id

    result_dict_list = await OauthService.get_client_list_service(
        auth=auth, search=search, order_by=page.order_by
    )
    result_dict = await PaginationService.paginate(
        data_list=result_dict_list,
        page_no=page.page_no,
        page_size=page.page_size,
    )
    log.info("查询OAuth客户端列表成功")
    return SuccessResponse(data=result_dict, msg="查询OAuth客户端列表成功")


@OAuthRouter.get(
    "/client/{id}",
    summary="查询OAuth客户端详情",
    description="查询单个OAuth客户端详细信息",
    response_model=OauthClientDetailSchema,
)
async def get_client_detail_controller(
    id: Annotated[int, Path(description="客户端ID")],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:oauth:detail"]))],
) -> JSONResponse:
    result_dict = await OauthService.get_client_detail_service(auth=auth, id=id)
    log.info(f"查询OAuth客户端详情成功: id={id}")
    return SuccessResponse(data=result_dict, msg="查询OAuth客户端详情成功")


@OAuthRouter.post(
    "/client/create",
    summary="创建OAuth客户端",
    description="创建OAuth客户端（返回明文密钥，请妥善保存）",
    response_model=OauthClientOutSchema,
)
async def create_client_controller(
    data: OauthClientCreateSchema,
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:oauth:create"]))],
) -> JSONResponse:
    result_dict = await OauthService.create_client_service(auth=auth, data=data)
    log.info(f"创建OAuth客户端成功: {data.name}")
    return SuccessResponse(data=result_dict, msg="创建成功")

@OAuthRouter.put(
    "/client/update/{id}",
    summary="修改OAuth客户端",
    description="修改OAuth客户端信息",
    response_model=OauthClientOutSchema,
)
async def update_client_controller(
    data: OauthClientUpdateSchema,
    id: Annotated[int, Path(description="客户端ID")],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:oauth:update"]))],
    redis: Annotated[Redis | None, Depends(redis_getter)] = None,
) -> JSONResponse:
    result_dict = await OauthService.update_client_service(auth=auth, id=id, data=data, redis=redis)
    log.info(f"修改OAuth客户端成功: id={id}")
    return SuccessResponse(data=result_dict, msg="修改成功")


@OAuthRouter.put(
    "/client/reset-secret/{id}",
    summary="重置客户端密钥",
    description="重置客户端密钥（返回新密钥，请妥善保存）",
    response_model=OauthClientOutSchema,
)
async def reset_secret_controller(
    id: Annotated[int, Path(description="客户端ID")],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:oauth:update"]))],
) -> JSONResponse:
    result_dict = await OauthService.reset_secret_service(auth=auth, id=id)
    log.info(f"重置OAuth客户端密钥成功: id={id}")
    return SuccessResponse(data=result_dict, msg="重置成功")


@OAuthRouter.delete(
    "/client/delete",
    summary="删除OAuth客户端",
    description="删除OAuth客户端",
)
async def delete_client_controller(
    ids: Annotated[list[int], Body(description="ID列表")],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:oauth:delete"]))],
    redis: Annotated[Redis | None, Depends(redis_getter)],
) -> JSONResponse:
    await OauthService.delete_client_service(auth=auth, ids=ids, redis=redis)
    log.info(f"删除OAuth客户端成功: {ids}")
    return SuccessResponse(msg="删除成功")


@OAuthRouter.patch(
    "/client/available/setting",
    summary="批量修改OAuth客户端状态",
    description="批量修改OAuth客户端状态",
)
async def batch_set_available_controller(
    data: BatchSetAvailable,
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:oauth:patch"]))],
) -> JSONResponse:
    crud = OauthClientCRUD(auth)
    await crud.set_available_crud(ids=data.ids, status=data.status)
    log.info(f"批量修改OAuth客户端状态成功: {data.ids}")
    return SuccessResponse(msg="批量修改状态成功")

@OAuthRouter.get(
    "/client/info",
    summary="获取OAuth客户端基本信息（公开）",
    description="通过client_id获取客户端名称和logo，用于授权确认页展示",
    include_in_schema=True,
)
async def get_client_info_controller(
    db: Annotated[AsyncSession, Depends(db_getter)],
    client_id: str = Query(..., description="客户端ID"),
) -> JSONResponse:
    """通过client_id查询客户端基本信息（不需要登录，用于授权确认页展示）"""
    from sqlalchemy import select
    from .model import OauthClientModel
    from app.core.exceptions import CustomException
    stmt = select(OauthClientModel).where(
        OauthClientModel.client_id == client_id,
        OauthClientModel.status == "0",
        OauthClientModel.deleted == False,
    )
    result = await db.execute(stmt)
    client = result.scalars().first()
    if not client:
        raise CustomException(msg="OAuth客户端不存在或已禁用")
    return SuccessResponse(data={
        "name": client.name,
        "granted_scopes": client.granted_scopes or "",
    }, msg="查询成功")


