"""
修复角色-菜单关联重复问题

根因: cleanup_dup_menu.py 清理重复菜单时，将 delete_ids 更新为 keep_id，
导致 role_menus 中出现多条完全相同的 (role_id, menu_id) 记录。
前端 JOIN 查询时返回 N 行 → 每个菜单显示 N 个。
"""
import os, sys
os.environ.setdefault("ENVIRONMENT", "dev")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine, text
from app.config.setting import get_settings

OUTFILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fix_role_menus_result.txt")
lines = []

def pr(s=""):
    lines.append(str(s))
    print(s)

engine = create_engine(get_settings().DB_URI)

with engine.begin() as conn:
    # 1. 检查所有重复的 role_id+menu_id 组合
    pr("="*70)
    pr("【1】检查角色-菜单关联重复")
    
    dup_rm = conn.execute(text("""
        SELECT rm.role_id, r.name as role_name, rm.menu_id, m.name as menu_name, 
               m.route_path, count(*) as cnt
        FROM sys_role_menus rm
        JOIN sys_role r ON rm.role_id = r.id
        JOIN sys_menu m ON rm.menu_id = m.id
        GROUP BY rm.role_id, rm.menu_id, r.name, m.name, m.route_path
        HAVING count(*) > 1
        ORDER BY rm.role_id, cnt DESC
    """)).all()
    
    if not dup_rm:
        pr("  ✅ 角色-菜单关联无重复！")
    else:
        pr(f"  发现 {len(dup_rm)} 组重复:")
        for r in dup_rm:
            pr(f"    角色[{r[0]}] {r[1]}: 菜单[{r[2]}] {r[3]} (path={r[4]}) x{r[5]}")
        
        # 2. 修复：删除重复的 role_menus 条目，每组保留 1 条
        pr("\n【2】开始修复...")
        total_deleted = 0
        
        for role_id, _, menu_id, menu_name, _, cnt in dup_rm:
            # 查找该角色-菜单的所有 ctid（PostgreSQL 行标识）
            rows_to_del = conn.execute(text("""
                SELECT ctid FROM sys_role_menus 
                WHERE role_id = :rid AND menu_id = :mid
                ORDER BY ctid
            """), {"rid": role_id, "mid": menu_id}).all()
            
            keep_ctid = rows_to_del[0][0]  # 保留第一个
            del_ctids = rows_to_del[1:]
            
            for ctid in del_ctids:
                conn.execute(
                    text("DELETE FROM sys_role_menus WHERE ctid = :ct"),
                    {"ct": ctid},
                )
                total_deleted += 1
            
            pr(f"    角色[{role_id}] 菜单[{menu_id}] {menu_name}: " +
               f"保留 1 条, 删除 {len(del_ctids)} 条")
        
        pr(f"\n  ✅ 共删除 {total_deleted} 条重复的角色-菜单关联")
    
    # 3. 最终验证
    pr("\n【3】最终验证 - 各角色菜单关联数")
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
        flag = " ⚠️仍有重复!" if dup > 0 else ""
        pr(f"    角色[{r[0]}] {r[1]} (租户{r[2]}...): {r[3]}关联, {r[4]}唯一{flag}")
    
    # 4. AI菜单验证
    pr("\n【4】AI调用治理菜单验证")
    ai = conn.execute(text("""
        SELECT rm.role_id, r.name, m.name, m.route_path, count(*) as cnt
        FROM sys_role_menus rm
        JOIN sys_menu m ON rm.menu_id = m.id
        JOIN sys_role r ON rm.role_id = r.id
        WHERE m.route_path LIKE '/cloud-ai%'
        GROUP BY rm.role_id, r.name, m.name, m.route_path
        HAVING count(*) > 1
        ORDER BY rm.role_id, m.name
    """)).all()
    if ai:
        for r in ai:
            pr(f"    ⚠️ 角色[{r[0]}] {r[1]}: {r[2]} ({r[3]}) x{r[4]}")
    else:
        pr("    ✅ AI菜单无重复")

engine.dispose()

with open(OUTFILE, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))
print(f"\n✅ 结果已写入: {OUTFILE}")
