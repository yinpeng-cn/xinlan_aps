"""综合诊断：检查后端状态、菜单重复、权限配置"""
import os, sys, subprocess
os.environ.setdefault("ENVIRONMENT", "dev")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine, text
from app.config.setting import get_settings

def check_python_processes():
    """检查Python进程"""
    print("="*70)
    print("【1】Python 进程检查")
    try:
        r = subprocess.run(
            ['powershell', '-NoProfile', '-Command',
             'Get-CimInstance Win32_Process -Filter "Name=\'python.exe\'" | '
             'Select-Object ProcessId,CommandLine | Format-Table -AutoSize -Wrap | Out-String'],
            capture_output=True, text=True, timeout=30
        )
        lines = [l for l in r.stdout.split('\n') if l.strip() and 'PSReadLine' not in l]
        for l in lines:
            print(f"  {l.strip()}")
    except Exception as e:
        print(f"  [跳过] 无法获取进程信息: {e}")

def check_menus():
    """检查各租户菜单状态"""
    engine = create_engine(get_settings().DB_URI)
    with engine.connect() as conn:
        print("\n" + "="*70)
        print("【2】各租户菜单数量")
        rows = conn.execute(text("""
            SELECT m.tenant_id, count(m.id) as menu_count, t.name as tenant_name
            FROM sys_menu m
            LEFT JOIN sys_tenant t ON m.tenant_id = t.tenant_id
            GROUP BY m.tenant_id, t.name
            ORDER BY m.tenant_id
        """)).all()
        for r in rows:
            tid = r[0][:16] if r[0] else "None"
            tname = r[2] or "未知"
            print(f"  租户 {tid}... ({tname}): {r[1]} 个菜单")

        print("\n【3】检查 route_path=NULL 的重复按钮菜单")
        all_tenants = conn.execute(
            text("SELECT tenant_id, name FROM sys_tenant WHERE status='0' ORDER BY id")
        ).mappings().all()
        for t in all_tenants:
            tid = t["tenant_id"]
            tname = t["name"]
            dup = conn.execute(text("""
                SELECT a.name, a.permission, a.type, COUNT(*) as cnt
                FROM sys_menu a
                WHERE a.tenant_id = :tid AND a.route_path IS NULL
                GROUP BY a.name, a.permission, a.type
                HAVING COUNT(*) > 1
                ORDER BY a.name
            """), {"tid": tid}).mappings().all()
            total_null = conn.execute(
                text("SELECT COUNT(*) FROM sys_menu WHERE tenant_id=:tid AND route_path IS NULL"),
                {"tid": tid}
            ).scalar()
            if dup:
                print(f"  ⚠️  {tid[:16]}... ({tname}): 有 {len(dup)} 组重复按钮菜单, 共 {total_null} 个 NULL route_path")
                for d in dup[:5]:
                    print(f"       - {d['name']}(perm={d['permission']}) x{d['cnt']}")
                if len(dup) > 5:
                    print(f"       ... 还有 {len(dup)-5} 组")
            else:
                print(f"  ✅ {tid[:16]}... ({tname}): 无重复, {total_null} 个 NULL route_path")

        print("\n【4】AI调用治理菜单检查")
        ai_menus = conn.execute(text("""
            SELECT tenant_id, route_path, name, COUNT(*) as cnt
            FROM sys_menu WHERE route_path LIKE '/cloud-ai%'
            GROUP BY tenant_id, route_path, name
            ORDER BY tenant_id, route_path
        """)).all()
        current_tid = None
        for r in ai_menus:
            tid = r[0][:16] if r[0] else "None"
            if tid != current_tid:
                print(f"  租户 {tid}...")
                current_tid = tid
            status = "⚠️" if r[3] > 1 else "  "
            print(f"    {status} {r[2]} ({r[1]}) x{r[3]}")

        print("\n【5】检查 /system/tenant/available 端点代码")
        # 读取controller.py确认
        with open(os.path.join(os.path.dirname(__file__), "..", "api", "v1", "module_system", "tenant", "controller.py"), "r", encoding="utf-8") as f:
            content = f.read()
            import re
            m = re.search(r'async def get_tenant_available_controller.*?AuthPermission\((\[.*?\])', content, re.DOTALL)
            if m:
                print(f"  AuthPermission 参数: {m.group(1)}")
                if 'module_system:tenant:query' in m.group(1):
                    print("  ❌ 修复未生效！仍然要求 module_system:tenant:query 权限")
                else:
                    print("  ✅ 权限修复已生效，无需特定权限")
    engine.dispose()

if __name__ == "__main__":
    check_python_processes()
    check_menus()
