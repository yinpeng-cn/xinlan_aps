import asyncio
from sqlalchemy import select
from app.core.database import async_db_session
from app.api.v1.module_system.menu.model import MenuModel
async def main():
    async with async_db_session() as db:
        rows=(await db.execute(select(MenuModel).where(MenuModel.tenant_id=='1').order_by(MenuModel.parent_id,MenuModel.order,MenuModel.id))).scalars().all()
        for x in rows:
            if x.type in (1,2,4):
                print(f'{x.id}|parent={x.parent_id}|type={x.type}|path={x.route_path!r}|name={x.name!r}|title={x.title!r}|hidden={x.hidden}')
asyncio.run(main())
