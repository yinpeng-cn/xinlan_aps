"""
OAuth 客户端到期检查调度任务
功能：
1. 定期扫描已到期的 OAuth 客户端
2. 自动将状态改为停用（status="1"）
3. 通过邮件通知模板发送到期通知给该租户的邮箱用户
"""
from datetime import datetime, timezone

from sqlalchemy import select, update

from app.api.v1.module_system.notice_template.model import NoticeTemplateModel
from app.api.v1.module_system.oauth.model import OauthClientModel
from app.api.v1.module_system.user.model import UserModel
from app.core.database import async_db_session
from app.core.logger import log
from app.utils.email_util import render_template, send_email_by_config

NOTICE_TEMPLATE_NAME = "oauth_expire_notice"  # 通知模板的 name (key)


async def check_expired_oauth_clients() -> None:
    """
    检查已到期的 OAuth 客户端，执行停用+邮件通知。
    每 5 分钟由 APScheduler 触发执行。
    """
    async with async_db_session() as db:
        now = datetime.now(timezone.utc).replace(tzinfo=None)

        # 1. 查询所有已到期的 OAuth 客户端
        stmt = select(OauthClientModel).where(
            OauthClientModel.expires_time.isnot(None),
            OauthClientModel.expires_time <= now,
            OauthClientModel.status != "1",
            OauthClientModel.deleted == False,
        )
        result = await db.execute(stmt)
        expired_clients = result.scalars().all()

        if not expired_clients:
            log.debug("⏰ OAuth到期检查：无到期客户端")
            return

        log.info(f"⏰ OAuth到期检查：发现 {len(expired_clients)} 个到期客户端")

        # 2. 读取通知模板
        tmpl_stmt = select(NoticeTemplateModel).where(
            NoticeTemplateModel.name == NOTICE_TEMPLATE_NAME
        )
        tmpl_result = await db.execute(tmpl_stmt)
        template = tmpl_result.scalar_one_or_none()

        if template and template.smtp_host and template.smtp_sender and template.smtp_passcode:
            smtp_ready = True
        else:
            smtp_ready = False
            if expired_clients:
                log.warning(
                    f"⚠️ 通知模板 '{NOTICE_TEMPLATE_NAME}' SMTP 未配置，"
                    f"到期客户端 {len(expired_clients)} 个无法发送邮件通知，"
                    f"请先在系统管理-通知模板中配置 SMTP 发件信息"
                )

        # 3. 逐个处理
        processed_ids = []
        for client in expired_clients:
            email_sent = False
            if smtp_ready:
                try:
                    await _send_expire_email(db, template, client)
                    email_sent = True
                except Exception as e:
                    log.warning(
                        f"⏰ OAuth到期邮件发送失败 "
                        f"client_id={client.client_id}, name={client.name}: {e!s}"
                    )

            processed_ids.append(client.id)
            log.info(
                f"⏰ OAuth客户端到期: id={client.id}, name={client.name}, "
                f"tenant_id={client.tenant_id}, 邮件通知={'成功' if email_sent else '跳过'}"
            )

        # 4. 批量更新状态为禁用
        if processed_ids:
            update_stmt = (
                update(OauthClientModel)
                .where(OauthClientModel.id.in_(processed_ids))
                .values(status="1")
            )
            await db.execute(update_stmt)
            await db.commit()
            log.info(f"⏰ OAuth到期处理完成: 停用了 {len(processed_ids)} 个客户端")


async def _send_expire_email(db, template: NoticeTemplateModel, client: OauthClientModel) -> None:
    """
    使用通知模板的 SMTP 配置向租户用户发送到期邮件
    """
    # 1. 查找该租户下所有有邮箱且在用的用户
    user_stmt = select(UserModel).where(
        UserModel.tenant_id == client.tenant_id,
        UserModel.email.isnot(None),
        UserModel.email != "",
        UserModel.status == "0",
    )
    user_result = await db.execute(user_stmt)
    users = user_result.scalars().all()

    if not users:
        log.info(
            f"⏰ 租户 {client.tenant_id} 下无可用邮箱用户，跳过邮件发送"
        )
        return

    to_emails = [u.email for u in users if u.email]

    # 2. 变量替换
    expires_str = (
        client.expires_time.strftime("%Y-%m-%d %H:%M:%S")
        if client.expires_time else "未知"
    )
    variables = {
        "app_name": client.name,
        "expires_time": expires_str,
    }
    subject = render_template(template.title or "", variables)
    content = render_template(template.content or "", variables)

    # 3. 发送邮件
    send_email_by_config(
        smtp_host=template.smtp_host,
        smtp_port=template.smtp_port or 465,
        smtp_sender=template.smtp_sender,
        smtp_passcode=template.smtp_passcode,
        to_emails=to_emails,
        subject=subject,
        content=content,
        smtp_ssl=template.smtp_ssl if template.smtp_ssl is not None else True,
    )
    log.info(
        f"⏰ OAuth到期邮件已发送: app_name={client.name}, "
        f"tenant_id={client.tenant_id}, to={to_emails}"
    )
