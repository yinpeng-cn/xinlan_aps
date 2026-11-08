"""
系统参数（sys_param）读取工具

用于定时任务、登录流程等「没有 AuthSchema」或「不希望被数据权限过滤」的场景，
按 config_key 直接取 config_value。sys_param.config_value 一律是字符串，
类型转换由 as_bool / as_int 完成。
"""

import json

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logger import log


async def get_param_value(
    config_key: str,
    db: AsyncSession | None = None,
    default: str | None = None,
    tenant_id: str | None = None,
) -> str | None:
    """
    读取系统参数值

    参数:
    - config_key (str): 参数键
    - db (AsyncSession | None): 复用已有会话；为空时自行开启会话（定时任务用）
    - default (str | None): 参数不存在时的兜底值
    - tenant_id (str | None): 指定租户；为空表示不按租户过滤

    返回:
    - str | None: 参数值，读取失败返回 default（配置缺失不应阻断业务）
    """
    try:
        # 延迟导入：工具层不得在模块导入期依赖 module_system（会与 auth/controller 形成循环导入）
        from app.api.v1.module_system.params.model import ParamsModel

        stmt = select(ParamsModel.config_value).where(ParamsModel.config_key == config_key)
        if tenant_id:
            stmt = stmt.where(ParamsModel.tenant_id == tenant_id)

        if db is not None:
            value = (await db.execute(stmt)).scalars().first()
        else:
            from app.core.database import async_db_session

            async with async_db_session() as session:
                value = (await session.execute(stmt)).scalars().first()

        return value if value is not None else default
    except Exception as e:
        log.error(f"❌ 读取系统参数 {config_key} 失败: {e}")
        return default


def as_bool(value: str | None, default: bool = False) -> bool:
    """把参数值转成布尔，无法识别时返回 default。"""
    if value is None:
        return default
    text = value.strip().lower()
    if text in ("1", "true", "yes", "y", "on"):
        return True
    if text in ("0", "false", "no", "n", "off"):
        return False
    return default


def as_int(value: str | None, default: int = 0) -> int:
    """把参数值转成整数，无法识别时返回 default。"""
    if value is None:
        return default
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return default


async def get_json_param(
    config_key: str,
    db: AsyncSession,
    default: dict | None = None,
    tenant_id: str | None = None,
) -> dict:
    """读取租户级 JSON 业务配置；格式错误时安全回退默认值。"""
    raw = await get_param_value(config_key, db=db, default=None, tenant_id=tenant_id)
    if not raw:
        return dict(default or {})
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return dict(default or {})
    if not isinstance(value, dict):
        return dict(default or {})
    # 鑫兰运行规则采用 draft/published 双层结构。业务服务只能读取
    # published，避免“保存草稿”提前影响拆并缸、资源校验和正式排产。
    # 旧数据没有 published 时继续按旧格式读取，保证平滑迁移。
    if config_key == "xinlan_operational_rules":
        published = value.get("published")
        if isinstance(published, dict):
            return published
    return value
