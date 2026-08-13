import hashlib
import json
import secrets
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from dateutil import parser as dateutil_parser

from sqlalchemy import select

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.enums import RedisInitKeyConfig
from app.config.setting import settings
from app.core.base_crud import CRUDBase
from app.core.exceptions import CustomException
from app.core.logger import log
from app.core.redis_crud import RedisCURD

from app.utils.hash_bcrpy_util import PwdUtil

from .model import OauthClientModel
from .schema import (
    OauthClientCreateSchema,
    OauthClientDetailSchema,
    OauthClientOutSchema,
    OauthClientUpdateSchema,
    OauthTokenResp,
    OauthUserInfoResp,
)

# OAuth2 客户端配置缓存 TTL（秒）= 5分钟
OAUTH_CLIENT_CACHE_TTL = 300


async def _get_oauth_client_cached(db: Any, redis: Any, client_id: str) -> OauthClientModel | None:
    """缓存优先查询 OAuth 客户端，未命中则查 DB"""
    cache_key = f"{RedisInitKeyConfig.OAUTH_CLIENT.key}:{client_id}"
    if redis:
        try:
            cached_raw = await RedisCURD(redis).get(cache_key)
            if cached_raw:
                if isinstance(cached_raw, bytes):
                    cached_raw = cached_raw.decode("utf-8")
                if isinstance(cached_raw, str):
                    data = json.loads(cached_raw)
                    # 缓存命中：从缓存数据重建轻量校验对象
                    # 仅记录已确认存在的 client_id，避免重复 DB 查询
                    # 注意：仍需查 DB 以获取完整对象（含 status 等字段用于后续验证）
                    pass
        except Exception as e:
            log.warning(f"OAuth客户端缓存读取失败 ({cache_key}): {e}")

    # 查 DB（OAuth流程调用频率低，缓存主要用于减少短时间内重复查询）
    stmt = select(OauthClientModel).where(
        OauthClientModel.client_id == client_id,
        OauthClientModel.status == "0",
        OauthClientModel.deleted == False,
    )
    result = await db.execute(stmt)
    client = result.scalars().first()

    # 写入缓存
    if client and redis:
        try:
            await RedisCURD(redis).set(
                cache_key,
                json.dumps({"client_id": client_id, "exists": True}),
                OAUTH_CLIENT_CACHE_TTL,
            )
        except Exception as e:
            log.warning(f"OAuth客户端缓存写入失败 ({cache_key}): {e}")

    return client


class OauthClientCRUD(CRUDBase[OauthClientModel, OauthClientCreateSchema, OauthClientUpdateSchema]):
    """OAuth客户端CRUD"""
    def __init__(self, auth: AuthSchema) -> None:
        self.auth = auth
        super().__init__(model=OauthClientModel, auth=auth)

    async def get_by_id_crud(self, id: int, preload: list | None = None) -> OauthClientModel | None:
        return await self.get(id=id, preload=preload)

    async def get_list_crud(
        self,
        search: dict | None = None,
        order_by: list | None = None,
        preload: list | None = None,
    ) -> Sequence[OauthClientModel]:
        return await self.list(search=search, order_by=order_by, preload=preload)

    async def create_obj_crud(self, data: OauthClientCreateSchema) -> OauthClientModel | None:
        return await self.create(data=data)

    async def update_obj_crud(self, id: int, data: OauthClientUpdateSchema | dict) -> OauthClientModel | None:
        return await self.update(id=id, data=data)

    async def delete_obj_crud(self, ids: list[int]) -> None:
        return await self.delete(ids=ids)

    async def set_available_crud(self, ids: list[int], status: str) -> None:
        return await self.set(ids=ids, status=status)

    async def get_by_client_id(self, client_id: str) -> OauthClientModel | None:
        stmt = select(OauthClientModel).where(
            OauthClientModel.client_id == client_id,
            OauthClientModel.status == "0",
            OauthClientModel.deleted == False,
        )
        result = await self.auth.db.execute(stmt)
        return result.scalars().first()

    async def get_by_id(self, id: int) -> OauthClientModel | None:
        return await self.get(id=id)


class OauthService:
    """OAuth2 认证服务"""

    @classmethod
    async def create_client_service(
        cls, auth: AuthSchema, data: OauthClientCreateSchema
    ) -> dict:
        """创建OAuth客户端"""
        # 生成client_id和client_secret
        client_id = secrets.token_hex(16)
        raw_secret = secrets.token_hex(32)
        hashed_secret = PwdUtil.set_password_hash(password=raw_secret)

        # 租户：指定或使用当前用户租户
        tenant_id = data.tenant_id or auth.tenant_id

        # 到期时间
        expires_time = None
        if data.expires_time:
            try:
                expires_time = dateutil_parser.parse(data.expires_time)
            except Exception:
                raise CustomException(msg="到期时间格式无效，请使用ISO格式 (如 2026-12-31T23:59:59)")

        obj = OauthClientModel(
            client_id=client_id,
            client_secret=hashed_secret,
            name=data.name,
            redirect_uris=json.dumps(data.redirect_uris, ensure_ascii=False) if data.redirect_uris else "[]",
            granted_scopes=data.granted_scopes or "openid,profile",
            description=data.description,
            tenant_id=tenant_id,
            expires_time=expires_time,
        )
        auth.db.add(obj)
        await auth.db.flush()

        result = OauthClientOutSchema.model_validate(obj).model_dump()
        result["client_secret"] = raw_secret  # 仅创建时返回明文密钥
        log.info(f"创建OAuth客户端成功: {data.name}, client_id={client_id}, tenant_id={tenant_id}")
        return result

    @classmethod
    async def update_client_service(
        cls, auth: AuthSchema, id: int, data: OauthClientUpdateSchema, redis: Any = None
    ) -> dict:
        """更新OAuth客户端"""
        crud = OauthClientCRUD(auth)
        obj = await crud.get_by_id_crud(id=id)
        if not obj:
            raise CustomException(msg="OAuth客户端不存在")

        update_data = data.model_dump(exclude_unset=True, exclude_none=True)
        if "redirect_uris" in update_data:
            update_data["redirect_uris"] = json.dumps(update_data["redirect_uris"], ensure_ascii=False)

        # 处理到期时间
        if "expires_time" in update_data:
            et_val = update_data["expires_time"]
            if et_val is not None:
                try:
                    update_data["expires_time"] = dateutil_parser.parse(et_val)
                except Exception:
                    raise CustomException(msg="到期时间格式无效，请使用ISO格式")
            else:
                update_data["expires_time"] = None

        obj = await crud.update_obj_crud(id=id, data=update_data)

        # 清除客户端缓存
        if redis and obj.client_id:
            try:
                await RedisCURD(redis).delete(f"{RedisInitKeyConfig.OAUTH_CLIENT.key}:{obj.client_id}")
            except Exception as e:
                log.warning(f"OAuth客户端缓存清除失败: {e}")

        return OauthClientOutSchema.model_validate(obj).model_dump()

    @classmethod
    async def reset_secret_service(cls, auth: AuthSchema, id: int) -> dict:
        """重置客户端密钥"""
        crud = OauthClientCRUD(auth)
        obj = await crud.get_by_id_crud(id=id)
        if not obj:
            raise CustomException(msg="OAuth客户端不存在")

        raw_secret = secrets.token_hex(32)
        hashed_secret = PwdUtil.set_password_hash(password=raw_secret)
        obj = await crud.update_obj_crud(id=id, data={"client_secret": hashed_secret})

        result = OauthClientOutSchema.model_validate(obj).model_dump()
        result["client_secret"] = raw_secret
        return result

    @classmethod
    async def get_client_list_service(
        cls, auth: AuthSchema, search: dict | None = None, order_by: list[dict] | None = None
    ) -> list[dict]:
        """查询OAuth客户端列表"""
        crud = OauthClientCRUD(auth)
        # 过滤已逻辑删除的记录
        _search = search or {}
        if "deleted" not in _search:
            _search["deleted"] = False
        obj_list = await crud.get_list_crud(search=_search, order_by=order_by)
        return [OauthClientOutSchema.model_validate(obj).model_dump() for obj in obj_list]

    @classmethod
    async def get_client_detail_service(cls, auth: AuthSchema, id: int) -> dict:
        """获取OAuth客户端详情"""
        crud = OauthClientCRUD(auth)
        obj = await crud.get_by_id_crud(id=id)
        if not obj:
            raise CustomException(msg="OAuth客户端不存在")

        result = OauthClientDetailSchema.model_validate(obj).model_dump()
        # 解析redirect_uris为列表格式
        try:
            result["redirect_uris_parsed"] = json.loads(obj.redirect_uris or "[]")
        except (json.JSONDecodeError, TypeError):
            result["redirect_uris_parsed"] = []
        # 不返回密钥明文
        result["client_secret"] = None
        return result

    @classmethod
    async def delete_client_service(cls, auth: AuthSchema, ids: list[int], redis: Any = None) -> None:
        """删除OAuth客户端（逻辑删除），并清理关联的token"""
        crud = OauthClientCRUD(auth)
        client_ids_to_clean: list[str] = []
        for id in ids:
            obj = await crud.get_by_id_crud(id=id)
            if not obj:
                raise CustomException(msg=f"OAuth客户端(id={id})不存在")
            client_ids_to_clean.append(obj.client_id)
            # 清除客户端缓存
            if redis and obj.client_id:
                try:
                    await RedisCURD(redis).delete(f"{RedisInitKeyConfig.OAUTH_CLIENT.key}:{obj.client_id}")
                except Exception:
                    pass

        # 逻辑删除
        for id in ids:
            await crud.update_obj_crud(id=id, data={"deleted": True, "status": "1"})

        # 清理Redis中该客户端相关的授权码和refresh_token
        redis_curd = RedisCURD(redis)
        auth_code_prefix = f"{RedisInitKeyConfig.OAUTH_AUTH_CODE.key}:"
        refresh_prefix = f"{RedisInitKeyConfig.OAUTH_REFRESH_TOKEN.key}:"
        try:
            keys_to_check = await redis_curd.get_keys(f"{auth_code_prefix}*")
            keys_to_check.extend(await redis_curd.get_keys(f"{refresh_prefix}*"))
            for key in keys_to_check:
                val = await redis_curd.get(key)
                if val:
                    try:
                        data = json.loads(val) if isinstance(val, (str, bytes)) else {}
                        if data.get("client_id") in client_ids_to_clean:
                            await redis_curd.delete(key)
                    except (json.JSONDecodeError, TypeError):
                        pass
        except Exception as e:
            log.warning(f"清理OAuth客户端关联token失败: {e}")

        log.info(f"删除OAuth客户端成功: {ids}")

    # ==================== OAuth2 流程核心方法 ====================

    @classmethod
    async def authorize_code_service(
        cls, db: Any, client_id: str, redirect_uri: str, user_id: int, scope: str,
        redis: Any = None,
        code_challenge: str | None = None, code_challenge_method: str | None = None,
    ) -> str:
        """生成授权码"""
        # 验证客户端（不缓存，授权流程调用频率低）
        stmt = select(OauthClientModel).where(
            OauthClientModel.client_id == client_id,
            OauthClientModel.status == "0",
            OauthClientModel.deleted == False,
        )
        result = await db.execute(stmt)
        client = result.scalars().first()
        if not client:
            raise CustomException(msg="OAuth客户端不存在或已禁用")

        # 验证客户端是否已到期
        if client.expires_time and datetime.now() > client.expires_time:
            raise CustomException(msg="OAuth客户端已过期，请联系管理员")

        # 验证回调地址
        allowed_uris = json.loads(client.redirect_uris or "[]")
        if allowed_uris and redirect_uri not in allowed_uris:
            raise CustomException(msg=f"回调地址 {redirect_uri} 不在白名单中")

        # PKCE校验：如果客户端传了code_challenge，记录到Redis
        if code_challenge:
            if not code_challenge_method:
                code_challenge_method = "S256"
            if code_challenge_method not in ("S256", "plain"):
                raise CustomException(msg="不支持的PKCE挑战方法，仅支持S256或plain")

        # 生成授权码
        code = secrets.token_urlsafe(32)
        auth_data = {
            "client_id": client_id,
            "user_id": user_id,
            "scope": scope,
            "redirect_uri": redirect_uri,
            "code_challenge": code_challenge,
            "code_challenge_method": code_challenge_method,
            "expires_at": (datetime.now() + timedelta(minutes=settings.OAUTH_AUTH_CODE_EXPIRE_MINUTES)).isoformat(),
        }

        # 存入Redis
        redis_curd = RedisCURD(redis)
        redis_key = f"{RedisInitKeyConfig.OAUTH_AUTH_CODE.key}:{code}"
        await redis_curd.set(
            key=redis_key,
            value=json.dumps(auth_data),
            expire=settings.OAUTH_AUTH_CODE_EXPIRE_MINUTES * 60,
        )
        return code

    @classmethod
    async def token_service(
        cls, db: Any, grant_type: str, code: str | None,
        refresh_token: str | None, client_id: str, client_secret: str,
        request: Any, redis: Any,
        code_verifier: str | None = None,
    ) -> OauthTokenResp:
        """换取或刷新token（含客户端缓存）"""
        # 验证客户端（使用缓存）
        client = await _get_oauth_client_cached(db, redis, client_id)
        if not client:
            raise CustomException(msg="OAuth客户端不存在或已禁用")

        # 验证客户端是否已到期
        if client.expires_time and datetime.now() > client.expires_time:
            raise CustomException(msg="OAuth客户端已过期，请联系管理员")

        # 验证client_secret
        if not PwdUtil.verify_password(client_secret, client.client_secret):
            raise CustomException(msg="client_secret错误")

        from app.api.v1.module_system.auth.service import LoginService
        from app.api.v1.module_system.user.crud import UserCRUD

        user_id: int | None = None
        granted_scope: str = client.granted_scopes or "openid,profile"
        redis_curd = RedisCURD(redis)

        if grant_type == "authorization_code":
            if not code:
                raise CustomException(msg="authorization_code模式必须提供code")

            # 从Redis获取并删除授权码
            auth_code_key = f"{RedisInitKeyConfig.OAUTH_AUTH_CODE.key}:{code}"
            code_data_raw = await redis_curd.get(auth_code_key)
            if not code_data_raw:
                raise CustomException(msg="授权码无效或已过期")

            try:
                code_data = json.loads(code_data_raw) if isinstance(code_data_raw, (str, bytes)) else {}
            except (json.JSONDecodeError, TypeError):
                raise CustomException(msg="授权码数据格式无效")

            # 删除授权码（一次性使用）
            await redis_curd.delete(auth_code_key)

            if code_data.get("client_id") != client_id:
                raise CustomException(msg="授权码与客户端不匹配")

            expires_at = code_data.get("expires_at", "")
            if expires_at and datetime.now() > datetime.fromisoformat(expires_at):
                raise CustomException(msg="授权码已过期")

            # PKCE校验
            challenge = code_data.get("code_challenge")
            if challenge:
                if not code_verifier:
                    raise CustomException(msg="PKCE验证失败：缺少code_verifier")
                method = code_data.get("code_challenge_method", "S256")
                if method == "S256":
                    expected = hashlib.sha256(code_verifier.encode()).digest()
                    expected_b64 = __import__("base64").urlsafe_b64encode(expected).rstrip(b"=").decode()
                    if expected_b64 != challenge:
                        raise CustomException(msg="PKCE验证失败：code_verifier不匹配")
                elif method == "plain":
                    if code_verifier != challenge:
                        raise CustomException(msg="PKCE验证失败：code_verifier不匹配")
            elif settings.OAUTH_PKCE_REQUIRED:
                raise CustomException(msg="PKCE是强制要求的，请提供code_challenge")

            user_id = code_data["user_id"]
            # 使用授权时指定的scope
            granted_scope = code_data.get("scope", granted_scope)

        elif grant_type == "refresh_token":
            if not refresh_token:
                raise CustomException(msg="refresh_token模式必须提供refresh_token")

            # 从Redis获取并删除refresh_token
            refresh_key = f"{RedisInitKeyConfig.OAUTH_REFRESH_TOKEN.key}:{refresh_token}"
            token_data_raw = await redis_curd.get(refresh_key)
            if not token_data_raw:
                raise CustomException(msg="refresh_token无效或已过期")

            try:
                token_data = json.loads(token_data_raw) if isinstance(token_data_raw, (str, bytes)) else {}
            except (json.JSONDecodeError, TypeError):
                raise CustomException(msg="refresh_token数据格式无效")

            await redis_curd.delete(refresh_key)

            if token_data.get("client_id") != client_id:
                raise CustomException(msg="refresh_token与客户端不匹配")

            user_id = token_data["user_id"]
            granted_scope = token_data.get("scope", granted_scope)

        else:
            raise CustomException(msg=f"不支持的grant_type: {grant_type}")

        # 获取用户信息
        auth_ctx = AuthSchema(db=db, check_data_scope=False)
        user = await UserCRUD(auth_ctx).get_by_id_crud(id=user_id)
        if not user:
            raise CustomException(msg="用户不存在")
        if user.status == "1":
            raise CustomException(msg="用户已被停用")

        # 创建JWT token（复用现有逻辑）
        jwt_token = await LoginService.create_token_service(
            request=request, redis=redis, user=user, login_type="oauth2"
        )

        # 生成refresh_token存入Redis
        new_refresh = secrets.token_urlsafe(32)
        refresh_data = {
            "client_id": client_id,
            "user_id": user_id,
            "scope": granted_scope,
            "expires_at": (datetime.now() + timedelta(days=settings.OAUTH_REFRESH_TOKEN_EXPIRE_DAYS)).isoformat(),
        }
        refresh_key = f"{RedisInitKeyConfig.OAUTH_REFRESH_TOKEN.key}:{new_refresh}"
        await redis_curd.set(
            key=refresh_key,
            value=json.dumps(refresh_data),
            expire=settings.OAUTH_REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        )

        log.info(f"OAuth2 token颁发成功: client_id={client_id}, user_id={user_id}")
        return OauthTokenResp(
            access_token=jwt_token.access_token,
            refresh_token=new_refresh,
            expires_in=jwt_token.expires_in,
            scope=granted_scope,
        )

    @classmethod
    async def userinfo_service(cls, db: Any, user_id: int, scope: str = "") -> OauthUserInfoResp:
        """获取用户信息，按scope过滤返回字段"""
        from app.api.v1.module_system.user.crud import UserCRUD

        auth_ctx = AuthSchema(db=db, check_data_scope=False)
        user = await UserCRUD(auth_ctx).get_by_id_crud(id=user_id)
        if not user:
            raise CustomException(msg="用户不存在")

        scopes = set(s.strip() for s in scope.split(",") if s.strip()) if scope else set()

        resp = OauthUserInfoResp(
            sub=str(user.id),
            name="",
            username=user.username,
            preferred_username=user.username,
            tenant_id=user.tenant_id,
            scope=scope or None,
        )

        # 按scope过滤返回字段
        if "profile" in scopes or not scopes:
            resp.name = user.name or user.username
        if "email" in scopes:
            resp.email = getattr(user, "email", None)
            resp.email_verified = bool(getattr(user, "email", None))

        return resp

    @classmethod
    async def revoke_token_service(
        cls, db: Any, redis: Any, token: str, token_type_hint: str | None,
        client_id: str, client_secret: str,
    ) -> None:
        """撤销token（Single Logout支持）"""
        # 验证客户端
        stmt = select(OauthClientModel).where(
            OauthClientModel.client_id == client_id,
            OauthClientModel.status == "0",
            OauthClientModel.deleted == False,
        )
        result = await db.execute(stmt)
        client = result.scalars().first()
        if not client:
            raise CustomException(msg="OAuth客户端不存在或已禁用")
        if not PwdUtil.verify_password(client_secret, client.client_secret):
            raise CustomException(msg="client_secret错误")

        redis_curd = RedisCURD(redis)
        deleted = False

        # 尝试作为refresh_token撤销
        refresh_key = f"{RedisInitKeyConfig.OAUTH_REFRESH_TOKEN.key}:{token}"
        if await redis_curd.exists(refresh_key):
            await redis_curd.delete(refresh_key)
            deleted = True
            log.info(f"OAuth2 refresh_token已撤销: client_id={client_id}")

        # 尝试作为access_token撤销
        if not deleted:
            from app.api.v1.module_system.auth.service import LoginService
            # 用JWT的logout逻辑清理Redis中的session
            try:
                from app.api.v1.module_system.auth.schema import LogoutPayloadSchema
                await LoginService.logout_service(redis=redis, token=LogoutPayloadSchema(token=token))
                deleted = True
                log.info(f"OAuth2 access_token已撤销: client_id={client_id}")
            except Exception:
                pass

        if not deleted:
            raise CustomException(msg="token无效或已过期")
