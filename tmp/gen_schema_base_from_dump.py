"""从 public2.sql（Navicat 结构导出）生成幂等 DDL：补齐 ORM 未覆盖的表与列。

输出：backend/sql/postgres/001_xinlan_schema_base.sql
"""
import re
from pathlib import Path

DUMP = Path(r"C:/Users/ZhuanZ/Desktop/public2.sql")
OUT = Path(r"E:/工作/鑫兰辅助排程/xinlan_auxiliary_scheduling正式/basic_framework-master/backend/sql/postgres/001_xinlan_schema_base.sql")

# 不建的：APScheduler 运行时自建 / 一次性备份快照
SKIP_TABLES = {
    "apscheduler_jobs",
    "xinlan_bak_comb_spec_reservation_20261019_064418",
    "xinlan_bak_comb_spec_task_20261019_064418",
}

# 模型已覆盖的 54 张表（由 tmp/schema_diff_public2.py 产出）
MODEL_TABLES = set("""sys_async_task sys_dept sys_dict_data sys_dict_type sys_file_record sys_log sys_menu
sys_notice sys_notice_read sys_notice_template sys_oauth_client sys_param sys_position sys_role sys_role_depts
sys_role_menus sys_tenant sys_user sys_user_positions sys_user_roles xinlan_backup_record xinlan_beam xinlan_comb
xinlan_customer xinlan_equipment_fault xinlan_in_transit_stock xinlan_inventory_lot xinlan_leftover_yarn_lot
xinlan_machine xinlan_material xinlan_operation xinlan_process_operation xinlan_process_operation_precedence
xinlan_process_route xinlan_product_resource_mapping xinlan_production_batch xinlan_production_order
xinlan_purchase_requirement xinlan_resource_calendar xinlan_resource_reservation xinlan_sales_order
xinlan_sales_order_line xinlan_schedule_change_audit xinlan_schedule_lock_event xinlan_schedule_plan
xinlan_schedule_plan_metric xinlan_schedule_snapshot xinlan_schedule_task xinlan_schedule_task_batch
xinlan_schedule_task_segment xinlan_shift_template xinlan_workshop xinlan_yarn_material_profile
xinlan_yarn_reservation""".split())

# 模型缺列的 15 张表（列名清单来自 schema_diff 输出）
MISSING_COLS = {
    "xinlan_equipment_fault": "created_id created_time handled_by updated_id version",
    "xinlan_in_transit_stock": "created_id created_time updated_id updated_time version",
    "xinlan_inventory_lot": "created_id created_time expiry_at updated_id updated_time version",
    "xinlan_leftover_yarn_lot": "created_id created_time updated_id updated_time version",
    "xinlan_machine": "created_id created_time max_width min_width updated_id version",
    "xinlan_material": "created_id remark updated_id",
    "xinlan_process_operation": "description",
    "xinlan_production_order": "split_proposal_item_id",
    "xinlan_purchase_requirement": "adjusted_purchase_qty confirmed_at confirmed_by created_id created_time supplier_code updated_id updated_time version",
    "xinlan_resource_reservation": "created_id created_time lock_event_id tenant_name turnover_buffer_minutes updated_id updated_time version",
    "xinlan_sales_order": "business_person_id business_person_name contract_no delivery_mode merchandiser_id merchandiser_name salesperson_id salesperson_name",
    "xinlan_schedule_plan": "manual_change_seq mes_status source_type",
    "xinlan_schedule_plan_metric": "tenant_name",
    "xinlan_schedule_task": "actual_beam_return_at actual_off_machine_at beam_type execution_completed_at execution_started_at expected_beam_return_at mes_dispatch_id mes_status outsource_type",
    "xinlan_workshop": "created_id created_time status updated_id updated_time version workshop_type",
}
MISSING_COLS = {k: set(v.split()) for k, v in MISSING_COLS.items()}

text = DUMP.read_text(encoding="utf-8", errors="replace")
text = text.replace("\r\n", "\n")

# ---------------- 按 Navicat 分段 ----------------
sections = {}
pat = re.compile(r"^-- -{10,}\n-- (.+?)\n-- -{10,}\n", re.M)
marks = list(pat.finditer(text))
for i, m in enumerate(marks):
    body = text[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(text)]
    sections.setdefault(m.group(1).strip(), body)

cols = {}       # table -> [(name, def_text)]
for title, body in sections.items():
    m = re.match(r"Table structure for (.+)$", title)
    if not m:
        continue
    table = m.group(1)
    mk = re.search(r'CREATE TABLE "public"\."%s" \(\n(.*?)^\)\s*$' % re.escape(table), body, re.S | re.M)
    if not mk:
        print(f"[WARN] 未解析到 CREATE TABLE: {table}")
        continue
    items, buf = [], []
    for line in mk.group(1).splitlines():
        if re.match(r'^\s+"[^"]+"\s', line):
            if buf:
                items.append("\n".join(buf).rstrip().rstrip(","))
            buf = [line]
        elif buf:
            buf.append(line)
    if buf:
        items.append("\n".join(buf).rstrip().rstrip(","))
    parsed = []
    for it in items:
        cm = re.match(r'^\s+"([^"]+)"\s', it)
        parsed.append((cm.group(1), it.strip()))
    cols[table] = parsed

def sect(kind, table):
    body = sections.get(f"{kind} structure for table {table}", "")
    if not body:
        body = sections.get(f"{kind} structure for {table}", "")
    return [l.strip() for l in body.splitlines() if l.strip() and not l.strip().startswith("--")]

def wrap_constraint(table, stmt):
    """ALTER TABLE ... ADD CONSTRAINT 幂等化：仅当同名约束不存在时执行。"""
    cn = re.search(r'ADD CONSTRAINT "([^"]+)"', stmt)
    # 主键不走这里（随 CREATE TABLE IF NOT EXISTS 一起内联），已有表整条语句会被跳过
    return (
        "DO $$\nBEGIN\n"
        f"  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = '{cn.group(1)}'"
        f" AND conrelid = 'public.{table}'::regclass) THEN\n"
        f"    {stmt.rstrip(';')};\n"
        "  END IF;\nEND $$;"
    )

def idempotent_index(stmt):
    up = stmt.upper()
    if up.startswith("CREATE UNIQUE INDEX"):
        return stmt.replace("CREATE UNIQUE INDEX ", "CREATE UNIQUE INDEX IF NOT EXISTS ", 1)
    if up.startswith("CREATE INDEX"):
        return stmt.replace("CREATE INDEX ", "CREATE INDEX IF NOT EXISTS ", 1)
    return stmt

lines = []
w = lines.append
w("-- 鑫兰辅助排程：ORM 未覆盖的表/列补齐（幂等，启动时由 app/scripts/initialize.py 执行）")
w("-- 来源：工厂库 public 结构导出（2026-10-27）。仅 CREATE/ALTER IF NOT EXISTS，无 DROP。")
w("-- 不包含：apscheduler_jobs（APScheduler 运行时自建）、一次性 bak_* 备份快照。")
w("")
w("SET client_min_messages TO warning;")
w("")

new_tables = [t for t in cols if t not in MODEL_TABLES and t not in SKIP_TABLES]
new_tables.sort()

w("-- ==================== 一、ORM 未建模的表 ====================")
for t in new_tables:
    w("")
    w(f"-- {t}")
    body = ",\n".join("  " + d for _, d in cols[t])
    pk = sect("Primary Key", t)
    if pk:
        inline = re.sub(r"^ALTER TABLE .*? ADD CONSTRAINT ", "CONSTRAINT ", pk[0].rstrip(";"))
        body += ",\n  " + inline
    for sq in sorted(set(re.findall(r"nextval\('([^']+)'::regclass\)", body))):
        w(f'CREATE SEQUENCE IF NOT EXISTS "public"."{sq}";')
        w("")
    w(f'CREATE TABLE IF NOT EXISTS "public"."{t}" (\n{body}\n);')
    for stmt in sect("Uniques", t):
        w(wrap_constraint(t, stmt))
    for stmt in sect("Checks", t):
        w(wrap_constraint(t, stmt))
    for stmt in sect("Foreign Keys", t):
        w(wrap_constraint(t, stmt))

w("")
w("-- ==================== 二、ORM 模型缺列（15 张表 / 77 列） ====================")
notnull_no_default = []
for t in sorted(MISSING_COLS):
    defs = dict(cols.get(t, []))
    w("")
    w(f"-- {t}")
    for c in sorted(MISSING_COLS[t]):
        if c not in defs:
            print(f"[ERROR] {t}.{c} 在 dump 中未找到定义")
            continue
        d = defs[c]
        if "NOT NULL" in d and "DEFAULT" not in d:
            notnull_no_default.append(f"{t}.{c}")
        w(f'ALTER TABLE "public"."{t}" ADD COLUMN IF NOT EXISTS {d};')

w("")
IDX_TABLES = new_tables + sorted(MISSING_COLS)
w("-- ==================== 三、索引（新建表 + 补列表；必须在补列之后） ====================")
for t in IDX_TABLES:
    idx = sect("Indexes", t)
    if not idx:
        continue
    w("")
    w(f"-- {t}")
    for stmt in idx:
        w(idempotent_index(stmt))

w("")
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")

print(f"新建表 {len(new_tables)} 张: {', '.join(new_tables)}")
print(f"补列 {sum(len(v) for v in MISSING_COLS.values())} 条，涉及 {len(MISSING_COLS)} 张表")
print(f"NOT NULL 且无 DEFAULT 的列: {notnull_no_default or '(无)'}")
print(f"输出 {OUT}  行数={len(lines)}")
