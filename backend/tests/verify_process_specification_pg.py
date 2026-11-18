"""Read-only verification of the actual process-route list/detail services."""
import asyncio
import json
from pathlib import Path
import re
import sys

from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from app.plugin.module_xinlan.process_route.service import ProcessRouteService


async def main():
    conf = {}
    for line in (BASE / 'env/.env.dev').read_text(encoding='utf-8-sig').splitlines():
        match = re.match(r'^\s*(DATABASE_\w+)\s*=\s*["\']?([^\n\r"\'#]+)', line)
        if match:
            conf[match[1]] = match[2].strip()
    engine = create_async_engine(URL.create('postgresql+asyncpg', username=conf['DATABASE_USER'],
        password=conf['DATABASE_PASSWORD'], host=conf['DATABASE_HOST'],
        port=int(conf['DATABASE_PORT']), database=conf['DATABASE_NAME']))
    expected = {'MW261961-XF13065FB': '7*10', 'MW262000-XF70126CK': '10*16/40DT/R白',
                'MW262002-XF70326CK': '12*21/70DTR白', 'MW262003-XF70426CK': '10*16/70DT/R白',
                'MW262008-XFS80426DC': '10*200D/40D白'}
    try:
        async with AsyncSession(engine) as db:
            await db.execute(text('SET TRANSACTION READ ONLY'))
            routes = await ProcessRouteService.get_list_service(db, '1')
            checked = []
            for code, spec in expected.items():
                matches = [r for r in routes if r['route_code'] == code]
                assert matches, code
                for route in matches:
                    assert route['specification'] == spec, route
                    detail = await ProcessRouteService.get_detail_service(db, '1', route['id'])
                    assert detail == route
                    checked.append({k: route[k] for k in ('route_code', 'specification', 'specification_source')})
            print(json.dumps({'mode': 'READ_ONLY', 'verified': checked}, ensure_ascii=False, indent=2))
            await db.rollback()
    finally:
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
