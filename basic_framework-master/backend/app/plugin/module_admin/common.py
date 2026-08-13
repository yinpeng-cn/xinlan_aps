from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select

from app.api.v1.module_system.auth.schema import AuthSchema


async def list_rows(
    auth: AuthSchema,
    model: type,
    page_no: int = 1,
    page_size: int = 20,
    filters: list[Any] | None = None,
    order_by: Any | None = None,
) -> dict:
    """Return a tenant-scoped page for simple platform tables."""

    where = [model.tenant_id == auth.tenant_id]
    if filters:
        where.extend(filters)
    stmt = select(model).where(*where)
    if order_by is not None:
        stmt = stmt.order_by(order_by)
    else:
        stmt = stmt.order_by(model.id.desc())

    count_stmt = select(func.count(model.id)).where(*where)
    total = (await auth.db.execute(count_stmt)).scalar() or 0
    rows = (
        await auth.db.execute(stmt.offset((page_no - 1) * page_size).limit(page_size))
    ).scalars().all()
    return {
        "items": [to_dict(row) for row in rows],
        "total": total,
        "page_no": page_no,
        "page_size": page_size,
        "has_next": page_no * page_size < total,
    }


def to_dict(row: Any) -> dict:
    data = {}
    for column in row.__table__.columns:
        value = getattr(row, column.name)
        if isinstance(value, datetime):
            value = value.strftime("%Y-%m-%d %H:%M:%S")
        elif isinstance(value, date):
            value = value.strftime("%Y-%m-%d")
        if isinstance(value, Decimal):
            value = float(value)
        data[column.name] = value
    return data
