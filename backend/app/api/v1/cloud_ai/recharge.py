"""
AI使用充值订单管理接口

接口：
  GET    /recharge-orders              - 查询充值订单列表（分页）
  POST   /recharge-orders              - 创建充值订单（提交购买，触发邮件通知）
  PUT    /recharge-orders/{id}/approve - 审核通过（增加租户模型端点总次数）
  PUT    /recharge-orders/{id}/reject  - 审核拒绝
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app.api.v1.module_system.auth.schema import AuthSchema
from app.api.v1.module_system.notice_template.model import NoticeTemplateModel
from app.api.v1.module_system.tenant.model import TenantModel
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission
from app.core.logger import log
from app.core.router_class import OperationLogRoute
from app.cloud_ai.models import AiModelEndpoint, AiRechargeOrder, AiTenantModelConfig
from app.cloud_ai.schemas import RechargeOrderCreate, RechargeOrderOut
from app.cloud_ai import repository
from app.utils.email_util import render_template, send_email_by_config

RechargeRouter = APIRouter(route_class=OperationLogRoute, prefix="/recharge-orders", tags=["AI使用充值"])


async def _send_recharge_notification(
    db,
    tenant_id: str,
    endpoint_id: int,
    purchase_count: int,
) -> None:
    """发送充值通知邮件给租户绑定的业务员邮箱"""
    # 查询通知模板（按名称查找"ai_recharge_notify"）
    stmt = select(NoticeTemplateModel).where(
        NoticeTemplateModel.name == "ai_recharge_notify",
        NoticeTemplateModel.status == "0",
        NoticeTemplateModel.type == "email",
    )
    result = await db.execute(stmt)
    template = result.scalars().first()

    if not template:
        log.warning(f"未找到通知模板 'ai_recharge_notify'，跳过邮件发送")
        return

    if not template.smtp_host or not template.smtp_sender or not template.smtp_passcode:
        log.warning(f"通知模板 'ai_recharge_notify' SMTP配置不完整，跳过邮件发送")
        return

    # 查询租户信息获取业务员邮箱
    tenant_stmt = select(TenantModel).where(
        TenantModel.tenant_id == tenant_id,
        TenantModel.status == "0",
    )
    tenant_result = await db.execute(tenant_stmt)
    tenant = tenant_result.scalars().first()

    to_email = tenant.sales_email if tenant and tenant.sales_email else None
    if not to_email:
        log.warning(f"租户 {tenant_id} 未设置业务员邮箱，跳过邮件发送")
        return

    # 查询端点信息
    endpoint = await repository.get_by_id(db, AiModelEndpoint, endpoint_id)
    endpoint_name = endpoint.endpoint_name if endpoint else f"端点#{endpoint_id}"
    tenant_name = tenant.name if tenant else tenant_id

    # 变量替换
    variables = {
        "tenant_name": tenant_name,
        "endpoint_name": endpoint_name,
        "purchase_count": str(purchase_count),
        "purchase_time": datetime.now().strftime("%Y年%m月%d日 %H时%M分"),
    }

    subject = render_template(template.title, variables)
    content = render_template(template.content or "", variables)

    try:
        send_email_by_config(
            smtp_host=template.smtp_host,
            smtp_port=template.smtp_port or 465,
            smtp_sender=template.smtp_sender,
            smtp_passcode=template.smtp_passcode,
            to_emails=[to_email],
            subject=subject,
            content=content,
            smtp_ssl=template.smtp_ssl if template.smtp_ssl is not None else True,
        )
        log.info(f"充值通知邮件已发送: tenant={tenant_name}, to={to_email}")
    except Exception as e:
        log.error(f"充值通知邮件发送失败: {e}")


async def _send_recharge_success_notification(
    db,
    tenant_id: str,
    endpoint_id: int,
    purchase_count: int,
) -> None:
    """审核通过后发送充值成功通知给租户邮箱"""
    # 查询通知模板（按名称查找"ai_recharge_success"）
    stmt = select(NoticeTemplateModel).where(
        NoticeTemplateModel.name == "ai_recharge_success",
        NoticeTemplateModel.status == "0",
        NoticeTemplateModel.type == "email",
    )
    result = await db.execute(stmt)
    template = result.scalars().first()

    if not template:
        log.warning(f"未找到通知模板 'ai_recharge_success'，跳过邮件发送")
        return

    if not template.smtp_host or not template.smtp_sender or not template.smtp_passcode:
        log.warning(f"通知模板 'ai_recharge_success' SMTP配置不完整，跳过邮件发送")
        return

    # 查询租户信息获取租户邮箱
    tenant_stmt = select(TenantModel).where(
        TenantModel.tenant_id == tenant_id,
        TenantModel.status == "0",
    )
    tenant_result = await db.execute(tenant_stmt)
    tenant = tenant_result.scalars().first()

    to_email = tenant.email if tenant and tenant.email else None
    if not to_email:
        log.warning(f"租户 {tenant_id} 未设置租户邮箱，跳过邮件发送")
        return

    # 查询端点信息
    endpoint = await repository.get_by_id(db, AiModelEndpoint, endpoint_id)
    endpoint_name = endpoint.endpoint_name if endpoint else f"端点#{endpoint_id}"
    tenant_name = tenant.name if tenant else tenant_id

    # 变量替换
    variables = {
        "endpoint_name": endpoint_name,
        "purchase_count": str(purchase_count),
    }

    subject = render_template(template.title, variables)
    content = render_template(template.content or "", variables)

    try:
        send_email_by_config(
            smtp_host=template.smtp_host,
            smtp_port=template.smtp_port or 465,
            smtp_sender=template.smtp_sender,
            smtp_passcode=template.smtp_passcode,
            to_emails=[to_email],
            subject=subject,
            content=content,
            smtp_ssl=template.smtp_ssl if template.smtp_ssl is not None else True,
        )
        log.info(f"充值成功邮件已发送: tenant={tenant_name}, to={to_email}")
    except Exception as e:
        log.error(f"充值成功邮件发送失败: {e}")

@RechargeRouter.get("", summary="查询充值订单列表")
async def list_recharge_orders(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:recharge:query"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    tenant_id: str = Query(default="", description="租户ID筛选"),
    status: str = Query(default="", description="订单状态筛选"),
) -> JSONResponse:
    filters = []
    if tenant_id:
        filters.append(AiRechargeOrder.tenant_id == tenant_id)
    if status:
        filters.append(AiRechargeOrder.status == status)
    data = await repository.page_list(
        auth.db, AiRechargeOrder, page_no, page_size,
        filters=filters, auth=auth,
        order_field=AiRechargeOrder.create_time.desc(),
    )
    return SuccessResponse(data=data, msg="查询成功")


@RechargeRouter.post("", summary="创建充值订单")
async def create_recharge_order(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:recharge:create"]))],
    body: RechargeOrderCreate,
) -> JSONResponse:
    # 验证端点存在
    endpoint = await repository.get_by_id(auth.db, AiModelEndpoint, body.endpoint_id)
    if not endpoint:
        return SuccessResponse(data=None, msg="模型端点不存在")

    obj = AiRechargeOrder(
        tenant_id=body.tenant_id,
        endpoint_id=body.endpoint_id,
        purchase_count=body.purchase_count,
        status="pending",
        remark=body.remark,
    )
    obj = await repository.create(auth.db, obj)

    # 异步发送邮件通知（不阻塞响应）
    await _send_recharge_notification(
        auth.db, body.tenant_id, body.endpoint_id, body.purchase_count,
    )

    return SuccessResponse(data=repository._row_to_dict(obj), msg="充值订单创建成功")


@RechargeRouter.put("/{row_id}/approve", summary="审核通过充值订单")
async def approve_recharge_order(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:recharge:approve"]))],
    row_id: Annotated[int, Path(ge=1)],
) -> JSONResponse:
    obj = await repository.get_by_id(auth.db, AiRechargeOrder, row_id, auth=auth)
    if not obj:
        return SuccessResponse(data=None, msg="充值订单不存在")
    if obj.status != "pending":
        return SuccessResponse(data=None, msg=f"订单状态为'{obj.status}'，无法审核通过")

    # 更新订单状态
    obj.status = "approved"
    obj.approver_id = auth.user.id if auth.user else None
    obj.approve_time = datetime.now()
    obj.update_time = datetime.now()

    # 查找该租户+端点的配置，增加总次数
    config_stmt = select(AiTenantModelConfig).where(
        AiTenantModelConfig.tenant_id == obj.tenant_id,
        AiTenantModelConfig.endpoint_id == obj.endpoint_id,
        AiTenantModelConfig.deleted == False,
    )
    config_result = await auth.db.execute(config_stmt)
    config = config_result.scalars().first()

    if config:
        old_limit = config.total_limit or 0
        config.total_limit = old_limit + obj.purchase_count
        config.update_time = datetime.now()
        log.info(f"租户 {obj.tenant_id} 端点 {obj.endpoint_id} 总次数: {old_limit} -> {config.total_limit}")
    else:
        log.warning(f"未找到租户 {obj.tenant_id} 端点 {obj.endpoint_id} 的配置，无法增加总次数")

    await auth.db.flush()

    # 审核通过后发送充值成功通知给租户邮箱
    await _send_recharge_success_notification(
        auth.db, obj.tenant_id, obj.endpoint_id, obj.purchase_count,
    )

    return SuccessResponse(data=repository._row_to_dict(obj), msg="审核通过，总次数已更新")


@RechargeRouter.put("/{row_id}/reject", summary="审核拒绝充值订单")
async def reject_recharge_order(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:recharge:approve"]))],
    row_id: Annotated[int, Path(ge=1)],
) -> JSONResponse:
    obj = await repository.get_by_id(auth.db, AiRechargeOrder, row_id, auth=auth)
    if not obj:
        return SuccessResponse(data=None, msg="充值订单不存在")
    if obj.status != "pending":
        return SuccessResponse(data=None, msg=f"订单状态为'{obj.status}'，无法审核拒绝")

    obj.status = "rejected"
    obj.approver_id = auth.user.id if auth.user else None
    obj.approve_time = datetime.now()
    obj.update_time = datetime.now()
    await auth.db.flush()
    return SuccessResponse(data=repository._row_to_dict(obj), msg="审核已拒绝")
