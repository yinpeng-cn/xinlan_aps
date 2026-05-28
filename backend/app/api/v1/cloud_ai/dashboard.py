"""
AI调用统计仪表盘 - 年/月/日趋势、端点分布饼图、配额余量、同比对比

接口：
  GET /dashboard/summary          - 统计概览
  GET /dashboard/trend            - 趋势数据（年/月/日）
  GET /dashboard/endpoint-pie     - 端点调用分布饼图
  GET /dashboard/remaining        - 租户配额余量
  GET /dashboard/comparison       - 同比/环比对比
  POST /dashboard/check-and-alert - 配额不足预警
"""

from datetime import datetime, timedelta, date
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, Query, Body
from fastapi.responses import JSONResponse
from sqlalchemy import case, func, select, text, and_

from app.api.v1.module_system.auth.schema import AuthSchema
from app.api.v1.module_system.notice.model import NoticeModel
from app.api.v1.module_system.notice_template.model import NoticeTemplateModel
from app.api.v1.module_system.params.model import ParamsModel
from app.api.v1.module_system.tenant.model import TenantModel
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission, db_getter
from app.core.exceptions import CustomException
from app.core.logger import log
from app.core.router_class import OperationLogRoute
from app.cloud_ai.models import AiCallStatDaily, AiModelEndpoint, AiTenantModelConfig
from app.utils.email_util import render_template, send_email_by_config
from sqlalchemy.ext.asyncio import AsyncSession

DashboardRouter = APIRouter(route_class=OperationLogRoute, prefix="/dashboard", tags=["AI调用仪表盘"])


def _build_tenant_filter(auth: AuthSchema, tenant_id: str | None = None) -> list:
    """构建租户过滤条件：超管可选租户，普通用户只能看自己"""
    if auth.user and auth.user.is_superuser:
        if tenant_id:
            return [AiCallStatDaily.tenant_id == tenant_id]
        return []  # 超管看全部
    else:
        tid = auth.tenant_id or ""
        return [AiCallStatDaily.tenant_id == tid]


def _build_date_filter(start_date: str | None, end_date: str | None) -> list:
    """构建日期范围过滤（字符串转date对象避免PG date >= varchar错误）"""
    filters = []
    if start_date:
        try:
            sd = datetime.strptime(start_date, "%Y-%m-%d").date()
            filters.append(AiCallStatDaily.stat_date >= sd)
        except ValueError:
            pass
    if end_date:
        try:
            ed = datetime.strptime(end_date, "%Y-%m-%d").date()
            filters.append(AiCallStatDaily.stat_date <= ed)
        except ValueError:
            pass
    return filters


# =============================================================================
# 统计概览
# =============================================================================

@DashboardRouter.get("/summary", summary="AI调用统计概览")
async def dashboard_summary(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:call-stat:query"]))],
    tenant_id: str = Query(default="", description="租户ID（超管可选）"),
    start_date: str = Query(default="", description="开始日期，如2025-01-01"),
    end_date: str = Query(default="", description="结束日期，如2025-12-31"),
) -> JSONResponse:
    tenant_filters = _build_tenant_filter(auth, tenant_id if tenant_id else None)
    date_filters = _build_date_filter(start_date if start_date else None, end_date if end_date else None)
    all_filters = tenant_filters + date_filters + [AiCallStatDaily.deleted == False]

    stmt = select(
        func.coalesce(func.sum(AiCallStatDaily.total_count), 0).label("total_calls"),
        func.coalesce(func.sum(AiCallStatDaily.success_count), 0).label("success_calls"),
        func.coalesce(func.sum(AiCallStatDaily.failed_count), 0).label("failed_calls"),
        func.coalesce(func.sum(AiCallStatDaily.blocked_count), 0).label("blocked_calls"),
        func.coalesce(func.sum(AiCallStatDaily.timeout_count), 0).label("timeout_calls"),
        func.coalesce(func.avg(AiCallStatDaily.avg_duration_ms), 0).label("avg_duration_ms"),
        func.coalesce(func.sum(AiCallStatDaily.token_count), 0).label("total_tokens"),
    ).where(*all_filters)

    result = await auth.db.execute(stmt)
    row = result.one()
    return SuccessResponse(data={
        "total_calls": int(row.total_calls),
        "success_calls": int(row.success_calls),
        "failed_calls": int(row.failed_calls),
        "blocked_calls": int(row.blocked_calls),
        "timeout_calls": int(row.timeout_calls),
        "avg_duration_ms": round(float(row.avg_duration_ms), 2),
        "total_tokens": int(row.total_tokens),
        "success_rate": round(
            int(row.success_calls) / int(row.total_calls) * 100 if int(row.total_calls) > 0 else 0, 2
        ),
    }, msg="查询成功")


# =============================================================================
# 趋势数据
# =============================================================================

@DashboardRouter.get("/trend", summary="调用趋势（年/月/日）")
async def dashboard_trend(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:call-stat:query"]))],
    tenant_id: str = Query(default="", description="租户ID（超管可选）"),
    granularity: str = Query(default="day", description="统计粒度：day/month/year"),
    start_date: str = Query(default="", description="开始日期"),
    end_date: str = Query(default="", description="结束日期"),
) -> JSONResponse:
    tenant_filters = _build_tenant_filter(auth, tenant_id if tenant_id else None)
    date_filters = _build_date_filter(start_date if start_date else None, end_date if end_date else None)

    # 按粒度截断日期
    if granularity == "year":
        date_label = func.to_char(AiCallStatDaily.stat_date, "YYYY")
    elif granularity == "month":
        date_label = func.to_char(AiCallStatDaily.stat_date, "YYYY-MM")
    else:
        date_label = func.to_char(AiCallStatDaily.stat_date, "YYYY-MM-DD")

    stmt = select(
        date_label.label("date_key"),
        func.coalesce(func.sum(AiCallStatDaily.total_count), 0).label("total_count"),
        func.coalesce(func.sum(AiCallStatDaily.success_count), 0).label("success_count"),
        func.coalesce(func.sum(AiCallStatDaily.failed_count), 0).label("failed_count"),
        func.coalesce(func.sum(AiCallStatDaily.blocked_count), 0).label("blocked_count"),
    ).where(
        AiCallStatDaily.deleted == False,
        *tenant_filters,
        *date_filters,
    ).group_by(date_label).order_by(date_label)

    result = await auth.db.execute(stmt)
    rows = result.all()
    return SuccessResponse(data=[
        {
            "date": r.date_key,
            "total_count": int(r.total_count),
            "success_count": int(r.success_count),
            "failed_count": int(r.failed_count),
            "blocked_count": int(r.blocked_count),
        }
        for r in rows
    ], msg="查询成功")


# =============================================================================
# 端点调用分布 - 饼图
# =============================================================================

@DashboardRouter.get("/endpoint-pie", summary="端点调用分布饼图")
async def dashboard_endpoint_pie(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:call-stat:query"]))],
    tenant_id: str = Query(default="", description="租户ID（超管可选）"),
    start_date: str = Query(default="", description="开始日期"),
    end_date: str = Query(default="", description="结束日期"),
) -> JSONResponse:
    tenant_filters = _build_tenant_filter(auth, tenant_id if tenant_id else None)
    date_filters = _build_date_filter(start_date if start_date else None, end_date if end_date else None)

    # 按端点聚合并JOIN端点名称
    stmt = select(
        AiCallStatDaily.endpoint_id.label("endpoint_id"),
        AiModelEndpoint.endpoint_name,
        func.coalesce(func.sum(AiCallStatDaily.total_count), 0).label("total_count"),
    ).join(
        AiModelEndpoint,
        and_(
            AiModelEndpoint.endpoint_id == AiCallStatDaily.endpoint_id,
            AiModelEndpoint.deleted == False,
        ),
        isouter=True,
    ).where(
        AiCallStatDaily.deleted == False,
        AiCallStatDaily.endpoint_id.isnot(None),
        *tenant_filters,
        *date_filters,
    ).group_by(AiCallStatDaily.endpoint_id, AiModelEndpoint.endpoint_name).order_by(
        func.sum(AiCallStatDaily.total_count).desc()
    )

    result = await auth.db.execute(stmt)
    rows = result.all()
    return SuccessResponse(data=[
        {
            "endpoint_id": r.endpoint_id,
            "endpoint_name": r.endpoint_name or f"端点#{r.endpoint_id}",
            "total_count": int(r.total_count),
        }
        for r in rows
    ], msg="查询成功")


# =============================================================================
# 租户配额余量
# =============================================================================

@DashboardRouter.get("/remaining", summary="租户配额余量")
async def dashboard_remaining(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:call-stat:query"]))],
    tenant_id: str = Query(default="", description="租户ID（超管可选）"),
) -> JSONResponse:
    conditions = [AiTenantModelConfig.deleted == False, AiTenantModelConfig.enabled == True]
    if auth.user and auth.user.is_superuser:
        if tenant_id:
            conditions.append(AiTenantModelConfig.tenant_id == tenant_id)
    else:
        conditions.append(AiTenantModelConfig.tenant_id == auth.tenant_id)

    stmt = select(
        AiTenantModelConfig.tenant_id,
        AiTenantModelConfig.endpoint_id,
        AiTenantModelConfig.total_limit,
        AiTenantModelConfig.used_total,
        AiModelEndpoint.endpoint_name,
    ).join(
        AiModelEndpoint,
        and_(
            AiModelEndpoint.endpoint_id == AiTenantModelConfig.endpoint_id,
            AiModelEndpoint.deleted == False,
        ),
        isouter=True,
    ).where(*conditions).order_by(AiTenantModelConfig.tenant_id, AiTenantModelConfig.endpoint_id)

    result = await auth.db.execute(stmt)
    rows = result.all()

    # 获取租户名称映射
    tenant_ids = list(set(r.tenant_id for r in rows))
    tenant_names = {}
    if tenant_ids:
        tstmt = select(TenantModel.tenant_id, TenantModel.name).where(
            TenantModel.tenant_id.in_(tenant_ids)
        )
        tresult = await auth.db.execute(tstmt)
        for trow in tresult:
            tenant_names[trow.tenant_id] = trow.name or trow.tenant_id

    return SuccessResponse(data=[
        {
            "tenant_id": r.tenant_id,
            "tenant_name": tenant_names.get(r.tenant_id, r.tenant_id),
            "endpoint_id": r.endpoint_id,
            "endpoint_name": r.endpoint_name or f"端点#{r.endpoint_id}",
            "total_limit": int(r.total_limit or 0),
            "used_total": int(r.used_total or 0),
            "remaining": int((r.total_limit or 0) - (r.used_total or 0)),
            "is_low": int((r.total_limit or 0) - (r.used_total or 0)) <= 5 and (r.total_limit or 0) > 0,
        }
        for r in rows
    ], msg="查询成功")


# =============================================================================
# 同比/环比对比
# =============================================================================

@DashboardRouter.get("/comparison", summary="同比环比对比")
async def dashboard_comparison(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:call-stat:query"]))],
    tenant_id: str = Query(default="", description="租户ID（超管可选）"),
    granularity: str = Query(default="month", description="统计粒度：day/month/year"),
    current_start: str = Query(default="", description="当前期开始日期"),
    current_end: str = Query(default="", description="当前期结束日期"),
    prev_start: str = Query(default="", description="上一期开始日期"),
    prev_end: str = Query(default="", description="上一期结束日期"),
) -> JSONResponse:
    tenant_filters = _build_tenant_filter(auth, tenant_id if tenant_id else None)

    async def _get_period_data(start_d: str, end_d: str):
        date_filters = _build_date_filter(start_d if start_d else None, end_d if end_d else None)
        stmt = select(
            func.coalesce(func.sum(AiCallStatDaily.total_count), 0).label("total_calls"),
            func.coalesce(func.sum(AiCallStatDaily.success_count), 0).label("success_calls"),
            func.coalesce(func.sum(AiCallStatDaily.failed_count), 0).label("failed_calls"),
        ).where(
            AiCallStatDaily.deleted == False,
            *tenant_filters,
            *date_filters,
        )
        result = await auth.db.execute(stmt)
        row = result.one()
        return {
            "total_calls": int(row.total_calls),
            "success_calls": int(row.success_calls),
            "failed_calls": int(row.failed_calls),
        }

    current = await _get_period_data(current_start, current_end)
    previous = await _get_period_data(prev_start, prev_end)

    def _rate(cur_val, prev_val):
        if prev_val == 0:
            return 100 if cur_val > 0 else 0
        return round((cur_val - prev_val) / prev_val * 100, 2)

    return SuccessResponse(data={
        "current": current,
        "previous": previous,
        "change_rate": {
            "total_calls": _rate(current["total_calls"], previous["total_calls"]),
            "success_calls": _rate(current["success_calls"], previous["success_calls"]),
            "failed_calls": _rate(current["failed_calls"], previous["failed_calls"]),
        },
    }, msg="查询成功")


# =============================================================================
# 配额不足预警 - 邮件 + 站内消息
# =============================================================================

@DashboardRouter.post("/check-and-alert", summary="配额不足预警")
async def check_and_alert(
    db: Annotated[AsyncSession, Depends(db_getter)],
    tenant_id: str = Body(default="", embed=True, description="指定租户ID（空则检查全部）"),
) -> JSONResponse:
    """
    检查租户配额余量，若≤阈值次则：
    1. 发送邮件通知（通过通知模板"ai_quota_alert"）
    2. 创建站内消息（sys_notice表）
    阈值从 sys_param 的 ai_quota_alert_threshold 读取，默认5
    """
    # 查询配额不足的租户
    conditions = [AiTenantModelConfig.deleted == False, AiTenantModelConfig.enabled == True]
    if tenant_id:
        conditions.append(AiTenantModelConfig.tenant_id == tenant_id)

    # 读取 sys_param 中的预警阈值
    threshold = 5  # 默认值
    param_stmt = select(ParamsModel).where(
        ParamsModel.config_key == "ai_quota_alert_threshold",
        ParamsModel.status == "0",
    )
    param_result = await db.execute(param_stmt)
    param = param_result.scalars().first()
    if param and param.config_value:
        try:
            threshold = int(param.config_value)
        except (ValueError, TypeError):
            pass

    stmt = select(
        AiTenantModelConfig.tenant_id,
        AiTenantModelConfig.endpoint_id,
        AiTenantModelConfig.total_limit,
        AiTenantModelConfig.used_total,
        AiModelEndpoint.endpoint_name,
    ).join(
        AiModelEndpoint,
        and_(
            AiModelEndpoint.endpoint_id == AiTenantModelConfig.endpoint_id,
            AiModelEndpoint.deleted == False,
        ),
        isouter=True,
    ).where(*conditions)

    result = await db.execute(stmt)
    rows = result.all()

    alerted = []
    for r in rows:
        remaining = int((r.total_limit or 0) - (r.used_total or 0))
        if remaining > threshold or (r.total_limit or 0) == 0:
            continue

        tenant_result = await db.execute(
            select(TenantModel).where(
                TenantModel.tenant_id == r.tenant_id,
                TenantModel.status == "0",
            )
        )
        tenant = tenant_result.scalars().first()
        if not tenant:
            continue

        tenant_name = tenant.name or r.tenant_id
        endpoint_name = r.endpoint_name or f"端点#{r.endpoint_id}"
        to_email = tenant.email

        # 1. 发送邮件通知
        template_result = await db.execute(
            select(NoticeTemplateModel).where(
                NoticeTemplateModel.name == "ai_quota_alert",
                NoticeTemplateModel.status == "0",
                NoticeTemplateModel.type == "email",
            )
        )
        template = template_result.scalars().first()

        if template and template.smtp_host and template.smtp_sender and template.smtp_passcode and to_email:
            variables = {
                "tenant_name": tenant_name,
                "endpoint_name": endpoint_name,
                "remaining": str(remaining),
                "total_limit": str(r.total_limit or 0),
                "alert_time": datetime.now().strftime("%Y-%m-%d %H:%M"),
            }
            try:
                subject = render_template(template.title, variables)
                content = render_template(template.content or "", variables)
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
                log.info(f"配额预警邮件已发送: tenant={tenant_name}, remaining={remaining}")
            except Exception as e:
                log.error(f"配额预警邮件发送失败: {e}")

        # 2. 创建站内消息
        notice_content = (
            f"<p>尊敬的<b>{tenant_name}</b>，您好！</p>"
            f"<p>您的智能AI模型端点 <b>{endpoint_name}</b> "
            f"可使用次数已不足，当前剩余 <b style='color:#e74c3c'>{remaining}</b> 次，"
            f"总量为 {r.total_limit or 0} 次。</p>"
            f"<p>请尽快去平台进行充值，以免影响正常使用。</p>"
            f"<p style='color:#999;font-size:12px'>预警时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>"
        )
        notice = NoticeModel(
            notice_title=f"AI使用配额预警 - {tenant_name}",
            notice_type="1",  # 通知
            notice_content=notice_content,
            status="0",
        )
        db.add(notice)
        alerted.append({
            "tenant_id": r.tenant_id,
            "tenant_name": tenant_name,
            "endpoint_name": endpoint_name,
            "remaining": remaining,
        })

    if alerted:
        await db.commit()
        log.info(f"配额预警完成：共 {len(alerted)} 个租户配额不足")

    return SuccessResponse(data={
        "alerted_count": len(alerted),
        "alerted_items": alerted,
    }, msg=f"配额预警检查完成，{len(alerted)} 个租户配额不足")
