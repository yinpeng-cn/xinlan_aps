"""
cloud_ai 数据仓库 - 通用 CRUD 操作

提供分页查询、单条查询、创建、更新、软删除等通用方法。
所有方法自动过滤 deleted=False 的记录。
"""

from datetime import datetime, date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession


async def page_list(
    db: AsyncSession,
    model: Any,
    page_no: int = 1,
    page_size: int = 20,
    filters: list | None = None,
    order_field: Any | None = None,
    deleted: bool = False,
) -> dict:
    """通用分页查询（自动过滤 deleted=False）"""
    where = [model.deleted == deleted]
    if filters:
        where.extend(filters)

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


async def get_by_id(db: AsyncSession, model: Any, row_id: int, deleted: bool = False) -> Any | None:
    """按主键查询（支持任意表的不同主键名）"""
    pk_col = _get_pk(model)
    stmt = select(model).where(pk_col == row_id, model.deleted == deleted)
    result = await db.execute(stmt)
    return result.scalars().first()


async def get_one(db: AsyncSession, model: Any, filters: list | None = None) -> Any | None:
    """按条件查询单条记录"""
    where = [model.deleted == False]
    if filters:
        where.extend(filters)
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
        if value is not None:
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
            data[column.name] = value.isoformat(sep=" ")
        elif isinstance(value, date):
            data[column.name] = value.isoformat()
        else:
            data[column.name] = value
    return data
