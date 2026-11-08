"""
短信发送工具类（阿里云 SMS）
通过通知模板中的阿里云短信配置，结合模板变量发送短信
"""
from __future__ import annotations

import json
from typing import Any

from app.core.logger import log
from app.utils.email_util import render_template


def send_sms_by_config(
    access_key_id: str,
    access_key_secret: str,
    sign_name: str,
    template_code: str,
    phone_numbers: list[str],
    template_param: dict[str, Any] | None = None,
) -> None:
    """
    使用阿里云短信服务发送短信

    Args:
        access_key_id: 阿里云AccessKey ID
        access_key_secret: 阿里云AccessKey Secret
        sign_name: 短信签名名称
        template_code: 阿里云短信模板CODE
        phone_numbers: 收件人手机号列表
        template_param: 模板参数，如 {"code": "123456"}
    """
    if not access_key_id or not access_key_secret or not sign_name or not template_code:
        raise ValueError("阿里云短信配置不完整，请检查AccessKey/SignName/TemplateCode")

    try:
        from aliyunsdkcore.client import AcsClient
        from aliyunsdkcore.request import CommonRequest
    except ImportError:
        raise ValueError(
            "缺少 aliyun-python-sdk-core 依赖，请执行: pip install aliyun-python-sdk-core"
        )

    client = AcsClient(access_key_id, access_key_secret, "cn-hangzhou")

    request = CommonRequest()
    request.set_domain("dysmsapi.aliyuncs.com")
    request.set_method("POST")
    request.set_protocol_type("https")
    request.set_version("2017-05-25")
    request.set_action_name("SendSms")

    request.add_query_param("RegionId", "cn-hangzhou")
    request.add_query_param("PhoneNumbers", ",".join(phone_numbers))
    request.add_query_param("SignName", sign_name)
    request.add_query_param("TemplateCode", template_code)
    if template_param:
        request.add_query_param("TemplateParam", json.dumps(template_param, ensure_ascii=False))

    response = client.do_action(request)
    response_str = response.decode("utf-8") if isinstance(response, bytes) else str(response)
    result = json.loads(response_str)

    if result.get("Code") == "OK":
        log.info(f"短信发送成功 -> {phone_numbers}, bizId={result.get('BizId')}")
    else:
        raise ValueError(f"短信发送失败: Code={result.get('Code')}, Message={result.get('Message')}")
