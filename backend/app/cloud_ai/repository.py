"""
cloud_ai 数据仓库 - 通用 CRUD 操作（含多租户数据隔离）

提供分页查询、单条查询、创建、更新、软删除等通用方法。
所有方法自动过滤 deleted=False 的记录。

租户隔离规则：
- 超管（is_superuser=True）：可查看所有租户数据
- 非超管：自动按 auth.tenant_id 过滤，独立于 check_data_scope
- 模型无 tenant_id（如 provider/endpoint 等全局资源）：不做租户过滤
"""

from datetime import datetime, date
from decimal import Decimal
from typing import Any, TYPE_CHECKING

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

if TYPE_CHECKING:
    from app.api.v1.module_system.auth.schema import AuthSchema


def _tenant_where(model: Any, auth: "AuthSchema | None") -> list:
    """
    根据认证信息构建租户过滤条件（独立于 check_data_scope）。

    多租户数据隔离：普通用户只能看到自己租户的数据。
    超管不受此限制，可查看所有租户的数据。
    该过滤独立于 check_data_scope，确保即使在 check_data_scope=False
    的场景下，租户隔离仍然生效。

    例外：
    - 无用户对象（如登录/注册）→ 不过滤
    - 超管 → 不过滤（需要管理所有租户）
    - 模型无 tenant_id → 不过滤
    - tenant_id 为空 → 不过滤
    """
    if auth is None:
        return []
    # 超管不受租户限制
    if getattr(auth, "user", None) and getattr(auth.user, "is_superuser", False):
        return []
    if not hasattr(model, "tenant_id"):
        return []
    tid = getattr(auth, "tenant_id", None)
    if tid is None:
        return []
    return [model.tenant_id == tid]


async def page_list(
    db: AsyncSession,
    model: Any,
    page_no: int = 1,
    page_size: int = 20,
    filters: list | None = None,
    order_field: Any | None = None,
    deleted: bool = False,
    auth: "AuthSchema | None" = None,
) -> dict:
    """通用分页查询（自动过滤 deleted=False、自动租户隔离）"""
    where = [model.deleted == deleted]
    if filters:
        where.extend(filters)
    where.extend(_tenant_where(model, auth))

    count_stmt = select(func.count(model.create_time)).select_from(model).where(*where)
    total = (await db.execute(count_stmt)).scalar() or 0

    order = order_field if order_field is not None else model.create_time.desc()
    stmt = (
        select(model)
        .where(*where)
        .order_by(order)
        .offset((page_no - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(stmt)).scalars().all()

    return {
        "items": [_row_to_dict(r) for r in rows],
        "total": total,
        "page_no": page_no,
        "page_size": page_size,
        "has_next": page_no * page_size < total,
    }


async def get_by_id(
    db: AsyncSession,
    model: Any,
    row_id: int,
    deleted: bool = False,
    auth: "AuthSchema | None" = None,
) -> Any | None:
    """按主键查询（支持任意表的不同主键名，自动租户隔离）"""
    pk_col = _get_pk(model)
    where = [pk_col == row_id, model.deleted == deleted]
    where.extend(_tenant_where(model, auth))
    stmt = select(model).where(*where)
    result = await db.execute(stmt)
    return result.scalars().first()


async def get_one(
    db: AsyncSession,
    model: Any,
    filters: list | None = None,
    auth: "AuthSchema | None" = None,
) -> Any | None:
    """按条件查询单条记录（自动租户隔离）"""
    where = [model.deleted == False]
    if filters:
        where.extend(filters)
    where.extend(_tenant_where(model, auth))
    stmt = select(model).where(*where)
    result = await db.execute(stmt)
    return result.scalars().first()


async def create(db: AsyncSession, model_instance: Any) -> Any:
    """新增记录"""
    db.add(model_instance)
    await db.flush()
    return model_instance


async def update(db: AsyncSession, model_instance: Any, update_data: dict) -> Any:
    """更新记录（只更新非 None 字段）"""
    for key, value in update_data.items():
        setattr(model_instance, key, value)
    model_instance.update_time = datetime.now()
    await db.flush()
    return model_instance


async def soft_delete(db: AsyncSession, model_instance: Any) -> None:
    """软删除"""
    model_instance.deleted = True
    model_instance.update_time = datetime.now()
    await db.flush()


def _get_pk(model: Any) -> Any:
    """获取模型的主键列"""
    for col in model.__table__.columns:
        if col.primary_key:
            return col
    return model.create_time  # fallback


def _row_to_dict(row: Any) -> dict:
    """模型行转字典（处理 datetime/Decimal/Date 类型）"""
    data = {}
    for column in row.__table__.columns:
        value = getattr(row, column.name)
        if value is None:
            data[column.name] = None
        elif isinstance(value, Decimal):
            data[column.name] = float(value)
        elif isinstance(value, datetime):
            data[column.name] = value.strftime("%Y-%m-%d %H:%M:%S")
        elif isinstance(value, date):
            data[column.name] = value.strftime("%Y-%m-%d")
        else:
            data[column.name] = value
    return data
