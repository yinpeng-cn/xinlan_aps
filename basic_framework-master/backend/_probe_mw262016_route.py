import asyncio, os, re
from pathlib import Path
import asyncpg

ENV = Path(__file__).resolve().parents[0] / "env" / ".env.dev"

def load_env(p):
    d = {}
    for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        d[k.strip()] = v.strip().strip('"').strip("'")
    return d

async def main():
    e = load_env(ENV)
    conn = await asyncpg.connect(
        host=e.get("DATABASE_HOST", "127.0.0.1"),
        port=int(e.get("DATABASE_PORT", "5432")),
        user=e.get("DATABASE_USER", "postgres"),
        password=e.get("DATABASE_PASSWORD", ""),
        database=e.get("DATABASE_NAME", "xinlan_auxiliary_schedule"),
    )
    try:
        print("== route rows ==")
        rows = await conn.fetch("""
            SELECT id, tenant_id, product_id, '['||route_code||']' AS route_code,
                   route_version, status, length(route_code) AS code_len,
                   effective_from, updated_time
              FROM public.xinlan_process_route
             WHERE route_code ILIKE '%MW262016%'
             ORDER BY id
        """)
        for r in rows:
            print(dict(r))

        print("== product 14904 / code matches ==")
        rows = await conn.fetch("""
            SELECT p.id, p.tenant_id, '['||p.product_code||']' AS code_raw,
                   p.product_name, p.status,
                   EXISTS (SELECT 1 FROM public.xinlan_process_route r
                            WHERE r.tenant_id=p.tenant_id AND r.status='ACTIVE' AND r.product_id=p.id) AS has_active_route
              FROM public.xinlan_product p
             WHERE p.id=14904
                OR p.product_code ILIKE '%XF22544FB%'
                OR p.product_name ILIKE '%XF22544FB%'
             ORDER BY p.id
        """)
        for r in rows:
            print(dict(r))

        print("== simulate split-flow pick (source=MW262016, product=XF22544FB) ==")
        rows = await conn.fetch("""
            WITH i AS (
              SELECT 'MW262016'::text AS source_order_no,
                     'MW262016-01'::text AS split_order_no,
                     'XF22544FB'::text AS product_name
            ), pick AS (
              SELECT i.*, p.id AS product_id, p.product_code,
                (SELECT r.id FROM public.xinlan_process_route r
                  WHERE r.tenant_id='1' AND r.status='ACTIVE' AND r.product_id=p.id
                    AND r.route_code=(COALESCE(NULLIF(trim(i.source_order_no),''),
                         regexp_replace(trim(i.split_order_no),'-[0-9]+$','')) || '-' || p.product_code)
                  ORDER BY r.effective_from DESC NULLS LAST, r.updated_time DESC NULLS LAST, r.id DESC
                  LIMIT 1) AS route_id
              FROM i
              LEFT JOIN LATERAL (
                SELECT p0.id, p0.product_code, p0.product_name
                  FROM public.xinlan_product p0
                 WHERE p0.tenant_id='1' AND p0.status='ACTIVE'
                   AND (trim(p0.product_code)=trim(i.product_name)
                        OR trim(p0.product_name)=trim(i.product_name))
                 ORDER BY (trim(p0.product_code)=trim(i.product_name)) DESC,
                          EXISTS (SELECT 1 FROM public.xinlan_process_route r0
                                   WHERE r0.tenant_id='1' AND r0.status='ACTIVE' AND r0.product_id=p0.id) DESC,
                          (trim(p0.product_name)=trim(i.product_name)) DESC, p0.id
                 LIMIT 1
              ) p ON true
            )
            SELECT * FROM pick
        """)
        for r in rows:
            print(dict(r))
    finally:
        await conn.close()

asyncio.run(main())
