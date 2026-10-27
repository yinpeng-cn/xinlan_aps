"""在临时 PG16 上真实验证：ORM create_all → 执行新 DDL → 二次执行验幂等 → 结构比对 dump。"""
import re
import sys
from pathlib import Path

BACKEND = Path(r"E:/工作/鑫兰辅助排程/xinlan_auxiliary_scheduling正式/basic_framework-master/backend")
DUMP = Path(r"C:/Users/ZhuanZ/Desktop/public2.sql")
SQLFILE = BACKEND / "sql" / "postgres" / "001_xinlan_schema_base.sql"
DBURL = "postgresql+psycopg://postgres:testpw@127.0.0.1:55432/xinlan_test"

import importlib
from sqlalchemy import create_engine, text

sys.path.insert(0, str(BACKEND))
engine = create_engine(DBURL, echo=False)

# ---- 1) 模拟 create_all（ORM 已覆盖的 54 张表） ----
import app  # noqa: F401
from app.core.base_model import MappedBase

imported = 0
for p in sorted(Path(BACKEND, "app").rglob("*.py")):
    if p.name in ("model.py", "models.py", "file_model.py"):
        try:
            importlib.import_module(".".join(p.with_suffix("").relative_to(BACKEND).parts))
            imported += 1
        except Exception as e:  # noqa: BLE001
            print("[SKIP]", p, e)

with engine.begin() as c:
    MappedBase.metadata.create_all(c)
with engine.connect() as c:
    orm_tables = [r[0] for r in c.execute(text(
        "select tablename from pg_tables where schemaname='public' order by 1"))]
print(f"模型模块 {imported} 个；create_all 后 public 表 {len(orm_tables)} 张")

# ---- 2) 执行新 DDL（与运行时同样方式：exec_driver_sql 整份多语句） ----
sql = SQLFILE.read_text(encoding="utf-8")
with engine.begin() as c:
    c.exec_driver_sql(sql)
with engine.connect() as c:
    after1 = [r[0] for r in c.execute(text(
        "select tablename from pg_tables where schemaname='public' order by 1"))]
print(f"执行 DDL 后表 {len(after1)} 张（新增 {len(set(after1)-set(orm_tables))}）")

# ---- 3) 二次执行验幂等 ----
with engine.begin() as c:
    c.exec_driver_sql(sql)
print("二次执行 OK（幂等）")

# ---- 4) 与 dump 比对 ----
dump = DUMP.read_text(encoding="utf-8", errors="replace")
dblocks = {}
for m in re.finditer(r'^CREATE TABLE "public"\."([^"]+)" \((.*?)^\)\s*;?\s*$', dump, re.S | re.M):
    t, body = m.group(1), m.group(2)
    dd = {}
    for line in body.splitlines():
        mm = re.match(r'^\s+"([^"]+)"\s+(\S+)', line)
        if mm:
            dd[mm.group(1)] = mm.group(2)
    dblocks[t] = dd

with engine.connect() as c:
    rows = c.execute(text("""
        select table_name, column_name, data_type
        from information_schema.columns where table_schema='public'
    """)).all()
live = {}
for t, col, typ in rows:
    live.setdefault(t, {})[col] = typ

# 4a) 新建的 23 张表：列名 + 类型
created = sorted(set(after1) - set(orm_tables))
bad = 0
for t in created:
    dump_cols = dblocks[t]
    got = live.get(t, {})
    if set(got) != set(dump_cols):
        bad += 1
        print(f"[COLDIF] {t} 缺={sorted(set(dump_cols)-set(got))} 多={sorted(set(got)-set(dump_cols))}")
print(f"新建表 {len(created)} 张，列集合不一致 {bad} 张")

# 4b) 15 张补列表：dump 的每一列都在
missing_total = 0
for t in ["xinlan_equipment_fault","xinlan_in_transit_stock","xinlan_inventory_lot","xinlan_leftover_yarn_lot",
          "xinlan_machine","xinlan_material","xinlan_process_operation","xinlan_production_order",
          "xinlan_purchase_requirement","xinlan_resource_reservation","xinlan_sales_order","xinlan_schedule_plan",
          "xinlan_schedule_plan_metric","xinlan_schedule_task","xinlan_workshop"]:
    miss = sorted(set(dblocks[t]) - set(live.get(t, {})))
    if miss:
        missing_total += len(miss)
        print(f"[ALTDIF] {t} 仍缺 {miss}")
print(f"补列表校验：剩余缺失共 {missing_total} 列")

# 4c) 索引数量
with engine.connect() as c:
    idx = c.execute(text("""select tablename, count(*) from pg_indexes
                            where schemaname='public' group by 1""")).all()
print("索引统计（部分）:", {t: n for t, n in idx if t in created})
