"""
邮件发送工具类
通过通知模板中的SMTP配置，结合模板内容使用{{variable}}变量替换发送邮件
"""
from __future__ import annotations

import re
import smtplib
from email.header import Header
from email.mime.text import MIMEText
from typing import Any

from app.core.logger import log


def render_template(content: str, variables: dict[str, Any] | None = None) -> str:
    """
    将模板中的 {{variable}} 替换为实际值
    示例: "您好{{username}}，验证码{{code}}" -> "您好张三，验证码123456"
    """
    if not variables:
        return content

    def _replace(match: re.Match) -> str:
        key = match.group(1).strip()
        return str(variables.get(key, match.group(0)))

    return re.sub(r"\{\{(\w+)\}\}", _replace, content)


def send_email_by_config(
    smtp_host: str,
    smtp_port: int,
    smtp_sender: str,
    smtp_passcode: str,
    to_emails: list[str],
    subject: str,
    content: str,
    smtp_ssl: bool = True,
) -> None:
    """
    使用SMTP配置发送邮件

    Args:
        smtp_host: SMTP服务器地址
        smtp_port: SMTP服务器端口
        smtp_sender: 发件人邮箱
        smtp_passcode: 发件人授权码
        to_emails: 收件人邮箱列表
        subject: 邮件主题
        content: 邮件正文
        smtp_ssl: 是否使用SSL
    """
    if not smtp_host or not smtp_sender or not smtp_passcode:
        raise ValueError("SMTP配置不完整，请检查smtp_host/smtp_sender/smtp_passcode")

    # 创建MIME文本对象
    msg = MIMEText(content, "plain", "utf-8")
    msg["from"] = smtp_sender
    msg["to"] = ",".join(to_emails)
    msg["subject"] = Header(subject, "utf-8")

    # 连接SMTP服务器并发送
    if smtp_ssl:
        conn = smtplib.SMTP_SSL(smtp_host, int(smtp_port))
    else:
        conn = smtplib.SMTP(smtp_host, int(smtp_port))

    try:
        conn.login(smtp_sender, smtp_passcode)
        conn.sendmail(smtp_sender, to_emails, msg.as_string())
        log.info(f"邮件发送成功 -> {to_emails}, subject={subject}")
    except smtplib.SMTPAuthenticationError:
        raise ValueError("SMTP认证失败，请检查发件人邮箱和授权码")
    except smtplib.SMTPRecipientsRefused:
        raise ValueError("收件人邮箱被拒绝")
    except Exception as e:
        raise ValueError(f"邮件发送失败: {e}")
    finally:
        try:
            conn.quit()
        except Exception:
            pass
