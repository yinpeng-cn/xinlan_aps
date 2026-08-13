from typing import Any

from app.api.v1.module_system.auth.schema import AuthSchema
from app.core.base_schema import BatchSetAvailable
from app.core.exceptions import CustomException
from app.core.logger import log
from app.utils.email_util import render_template, send_email_by_config
from app.utils.sms_util import send_sms_by_config

from .crud import NoticeTemplateCRUD
from .schema import (
    NoticeTemplateCreateSchema,
    NoticeTemplateOutSchema,
    NoticeTemplateQueryParam,
    NoticeTemplateUpdateSchema,
    SendTestEmailSchema,
    SendTestSmsSchema,
)


class NoticeTemplateService:
    """通知模板服务层"""

    @classmethod
    async def get_detail_service(cls, auth: AuthSchema, id: int) -> dict:
        obj = await NoticeTemplateCRUD(auth).get_by_id_crud(id=id)
        return NoticeTemplateOutSchema.model_validate(obj).model_dump()

    @classmethod
    async def get_list_service(
        cls,
        auth: AuthSchema,
        search: NoticeTemplateQueryParam | None = None,
        order_by: list[dict] | None = None,
    ) -> list[dict]:
        obj_list = None
        if search:
            obj_list = await NoticeTemplateCRUD(auth).get_list_crud(
                search=search.__dict__, order_by=order_by
            )
        else:
            obj_list = await NoticeTemplateCRUD(auth).get_list_crud()
        return [NoticeTemplateOutSchema.model_validate(obj).model_dump() for obj in obj_list]

    @classmethod
    async def create_service(cls, auth: AuthSchema, data: NoticeTemplateCreateSchema) -> dict:
        exist_obj = await NoticeTemplateCRUD(auth).get(name=data.name)
        if exist_obj:
            raise CustomException(msg="创建失败，该模板名称已存在")
        obj = await NoticeTemplateCRUD(auth).create_obj_crud(data=data)
        return NoticeTemplateOutSchema.model_validate(obj).model_dump()

    @classmethod
    async def update_service(cls, auth: AuthSchema, id: int, data: NoticeTemplateUpdateSchema) -> dict:
        exist_obj = await NoticeTemplateCRUD(auth).get_by_id_crud(id=id)
        if not exist_obj:
            raise CustomException(msg="更新失败，该通知模板不存在")
        # 名称唯一性检查（排除自身）
        name_obj = await NoticeTemplateCRUD(auth).get(name=data.name)
        if name_obj and name_obj.id != id:
            raise CustomException(msg="更新失败，模板名称已存在")
        new_obj = await NoticeTemplateCRUD(auth).update_obj_crud(id=id, data=data)
        if not new_obj:
            raise CustomException(msg="更新失败，通知模板不存在")
        return NoticeTemplateOutSchema.model_validate(new_obj).model_dump()

    @classmethod
    async def delete_service(cls, auth: AuthSchema, ids: list[int]) -> None:
        if len(ids) < 1:
            raise CustomException(msg="删除失败，删除对象不能为空")
        for id in ids:
            exist_obj = await NoticeTemplateCRUD(auth).get_by_id_crud(id=id)
            if not exist_obj:
                raise CustomException(msg=f"删除失败，通知模板(id={id})不存在")
        await NoticeTemplateCRUD(auth).delete_obj_crud(ids=ids)
        log.info(f"删除通知模板成功: {ids}")

    @classmethod
    async def set_available_service(cls, auth: AuthSchema, data: BatchSetAvailable) -> None:
        await NoticeTemplateCRUD(auth).set_available_crud(ids=data.ids, status=data.status)
        log.info(f"批量修改通知模板状态成功: {data.ids}")

    @classmethod
    async def send_test_email_service(
        cls,
        auth: AuthSchema,
        template_id: int,
        data: SendTestEmailSchema,
    ) -> dict:
        """发送测试邮件（使用模板中的SMTP配置 + 变量替换）"""
        obj = await NoticeTemplateCRUD(auth).get_by_id_crud(id=template_id)
        if not obj:
            raise CustomException(msg="通知模板不存在")
        if obj.type != "email":
            raise CustomException(msg="该模板类型不是邮箱，不能发送邮件")
        if obj.status != "0":
            raise CustomException(msg="该模板已停用，请先启用")
        if not obj.smtp_host or not obj.smtp_sender or not obj.smtp_passcode:
            raise CustomException(msg="SMTP配置不完整，请填写SMTP服务器地址、发件人邮箱和授权码")

        # 变量替换
        subject = render_template(obj.title, data.variables)
        content = render_template(obj.content or "", data.variables)

        # 发送邮件
        try:
            send_email_by_config(
                smtp_host=obj.smtp_host,
                smtp_port=obj.smtp_port or 465,
                smtp_sender=obj.smtp_sender,
                smtp_passcode=obj.smtp_passcode,
                to_emails=data.to_emails,
                subject=subject,
                content=content,
                smtp_ssl=obj.smtp_ssl if obj.smtp_ssl is not None else True,
            )
            log.info(f"发送测试邮件成功: template_id={template_id}, to={data.to_emails}")
            return {"message": f"测试邮件已成功发送至 {'; '.join(data.to_emails)}"}
        except ValueError as e:
            raise CustomException(msg=str(e))
        except Exception as e:
            log.error(f"发送测试邮件失败: {e}")
            raise CustomException(msg=f"邮件发送失败: {e}")

    @classmethod
    async def send_test_sms_service(
        cls,
        auth: AuthSchema,
        template_id: int,
        data: SendTestSmsSchema,
    ) -> dict:
        """发送测试短信（使用模板中的阿里云短信配置 + 变量替换）"""
        obj = await NoticeTemplateCRUD(auth).get_by_id_crud(id=template_id)
        if not obj:
            raise CustomException(msg="通知模板不存在")
        if obj.type != "sms":
            raise CustomException(msg="该模板类型不是短信，不能发送短信")
        if obj.status != "0":
            raise CustomException(msg="该模板已停用，请先启用")
        if not obj.sms_access_key_id or not obj.sms_access_key_secret or not obj.sms_sign_name or not obj.sms_template_code:
            raise CustomException(msg="阿里云短信配置不完整，请填写AccessKey、签名名称和模板CODE")

        # 变量替换标题和内容（短信标题作为提示，暂不发送）
        content = render_template(obj.content or "", data.variables)
        _ = render_template(obj.title or "", data.variables)  # title 变量替换，暂不使用

        # 发送短信
        try:
            send_sms_by_config(
                access_key_id=obj.sms_access_key_id,
                access_key_secret=obj.sms_access_key_secret,
                sign_name=obj.sms_sign_name,
                template_code=obj.sms_template_code,
                phone_numbers=data.phone_numbers,
                template_param=data.variables,
            )
            log.info(f"发送测试短信成功: template_id={template_id}, to={data.phone_numbers}")
            return {"message": f"测试短信已成功发送至 {'; '.join(data.phone_numbers)}"}
        except ValueError as e:
            raise CustomException(msg=str(e))
        except Exception as e:
            log.error(f"发送测试短信失败: {e}")
            raise CustomException(msg=f"短信发送失败: {e}")
