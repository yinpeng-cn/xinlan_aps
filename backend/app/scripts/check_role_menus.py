"""检查角色-菜单关联重复问题，输出直接写入文件"""
import os, sys
os.environ.setdefault("ENVIRONMENT", "dev")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine, text
from app.config.setting import get_settings

OUTFILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "check_role_menus_result.txt")
lines = []

def pr(s=""):
    lines.append(str(s))
    print(s)

engine = create_engine(get_settings().DB_URI)
with engine.connect() as conn:
    pr("="*70)
    pr("【1】各角色菜单关联数")
    rows = conn.execute(text("""
        SELECT r.id, r.name, substring(r.tenant_id::text, 1, 16) as tid,
               count(rm.menu_id) as menu_cnt,
               count(DISTINCT rm.menu_id) as distinct_cnt
        FROM sys_role r
        LEFT JOIN sys_role_menus rm ON r.id = rm.role_id
        GROUP BY r.id, r.name, r.tenant_id
        ORDER BY r.id
    """)).all()
    for r in rows:
        dup = r[3] - r[4]
        flag = " ⚠️有重复!" if dup > 0 else ""
        pr(f"  角色[{r[0]}] {r[1]} (租户{r[2]}...): {r[3]}个关联, {r[4]}个唯一{flag}")

    pr("\n【2】跨不同menu_id的语义重复（同名同权限但id不同）")
    cross_dup = conn.execute(text("""
        SELECT rm.role_id, m.name, m.permission,
               array_agg(DISTINCT rm.menu_id ORDER BY rm.menu_id) as menu_ids,
               count(*) as cnt
        FROM sys_role_menus rm
        JOIN sys_menu m ON rm.menu_id = m.id
        GROUP BY rm.role_id, m.name, m.permission
        HAVING count(DISTINCT rm.menu_id) > 1
        ORDER BY rm.role_id, m.name
    """)).all()
    if cross_dup:
        for r in cross_dup[:30]:
            pr(f"  角色[{r[0]}] {r[1]} (perm={r[2]}): menu_ids={r[3]}, 共{r[4]}条")
        if len(cross_dup) > 30:
            pr(f"  ... 还有 {len(cross_dup)-30} 组")
    else:
        pr("  ✅ 无跨id重复")

    pr("\n【3】AI调用治理菜单在角色中的关联")
    ai_in_role = conn.execute(text("""
        SELECT rm.role_id, r.name as role_name, m.name, m.route_path, m.permission,
               count(*) as cnt, array_agg(DISTINCT rm.menu_id) as all_ids
        FROM sys_role_menus rm
        JOIN sys_menu m ON rm.menu_id = m.id
        JOIN sys_role r ON rm.role_id = r.id
        WHERE m.route_path LIKE '/cloud-ai%'
        GROUP BY rm.role_id, r.name, m.name, m.route_path, m.permission
        ORDER BY rm.role_id, m.name
    """)).all()
    for r in ai_in_role:
        dup_flag = " ⚠️重复" if r[5] > 1 else ""
        pr(f"  角色[{r[0]}] {r[1]}: {r[2]} ({r[3]}) x{r[5]}{dup_flag} ids={r[6]}")

    pr("\n【4】角色-菜单完全相同的条目(包括相同menu_id)重复")
    exact_dup = conn.execute(text("""
        SELECT rm.role_id, rm.menu_id, m.name, count(*) as cnt
        FROM sys_role_menus rm
        JOIN sys_menu m ON rm.menu_id = m.id
        GROUP BY rm.role_id, rm.menu_id, m.name
        HAVING count(*) > 1
        ORDER BY rm.role_id, cnt DESC
    """)).all()
    if exact_dup:
        for r in exact_dup[:30]:
            pr(f"  角色[{r[0]}] 菜单[{r[1]}] {r[2]} x{r[3]}")
        if len(exact_dup) > 30:
            pr(f"  ... 还有 {len(exact_dup)-30} 组")
    else:
        pr("  ✅ 无完全相同的重复条目")

engine.dispose()

with open(OUTFILE, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))
print(f"\n✅ 结果已写入: {OUTFILE}")
