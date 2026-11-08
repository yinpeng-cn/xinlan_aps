import asyncio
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


Q = {
    "public.xinlan_process_route": """
        SELECT count(*) AS n,
               min(effective_from)::text AS mn,
               max(effective_from)::text AS mx,
               count(*) FILTER (WHERE effective_from < now() - interval '1 year') AS older_than_1y
          FROM public.xinlan_process_route
    """,
    "stg.stg_clean_process_route": """
        SELECT count(*) AS n,
               min(effective_from)::text AS mn,
               max(effective_from)::text AS mx,
               count(*) FILTER (WHERE effective_from < now() - interval '1 year') AS older_than_1y
          FROM stg.stg_clean_process_route
    """,
    "stg_raw_x_customorder": """
        SELECT count(*) AS n,
               min(jiedanriqi)::text AS mn,
               max(jiedanriqi)::text AS mx
          FROM stg.stg_raw_x_customorder
    """,
    "stg_raw_x_customorderdetail": """
        SELECT count(*) AS n FROM stg.stg_raw_x_customorderdetail
    """,
    "stg_raw_x_zhizaozhizhougongyika": """
        SELECT count(*) AS n,
               min(opertime)::text AS mn,
               max(opertime)::text AS mx,
               count(*) FILTER (WHERE opertime < now() - interval '1 year') AS older_than_1y
          FROM stg.stg_raw_x_zhizaozhizhougongyika
    """,
    "stg_raw_x_zhizaozhizhouguanli": """
        SELECT count(*) AS n,
               min(rukushijian)::text AS mn,
               max(rukushijian)::text AS mx
          FROM stg.stg_raw_x_zhizaozhizhouguanli
    """,
    "stg_raw_x_gangkoudangan": """
        SELECT count(*) AS n,
               min(opertime)::text AS mn,
               max(opertime)::text AS mx
          FROM stg.stg_raw_x_gangkoudangan
    """,
    "stg.etl_watermark": """
        SELECT count(*) AS n,
               count(*) FILTER (WHERE initialized) AS initialized_n,
               min(updated_at)::text AS mn,
               max(updated_at)::text AS mx
          FROM stg.etl_watermark
    """,
}


async def main():
    e = load_env(ENV)
    conn = await asyncpg.connect(
        host=e.get("DATABASE_HOST", "127.0.0.1"),
        port=int(e.get("DATABASE_PORT", "5432")),
        user=e.get("DATABASE_USER", "postgres"),
        password=e.get("DATABASE_PASSWORD", ""),
        database=e.get("DATABASE_NAME", "xinlan_auxiliary_schedule"),
    )
    out = ["host=%s db=%s" % (e.get("DATABASE_HOST"), e.get("DATABASE_NAME"))]
    try:
        for label, sql in Q.items():
            try:
                row = await conn.fetchrow(sql)
                out.append("%-32s %s" % (label, dict(row)))
            except Exception as exc:
                out.append("%-32s ERROR %s" % (label, exc))
    finally:
        await conn.close()
    open(r"E:/work_hit.txt", "w", encoding="utf-8").write("\n".join(out) + "\n")
    print("done")


asyncio.run(main())
