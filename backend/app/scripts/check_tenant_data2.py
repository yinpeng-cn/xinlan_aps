"""检查各租户数据并写入文件"""
import json
import os
os.environ.setdefault("ENVIRONMENT", "dev")

from sqlalchemy import create_engine, text
from app.config.setting import get_settings

engine = create_engine(get_settings().DB_URI)
with engine.connect() as conn:
    result = {}
    
    r = conn.execute(text("select r.tenant_id, count(r.id) as rc, t.name from sys_role r left join sys_tenant t on r.tenant_id=t.tenant_id group by r.tenant_id,t.name order by r.tenant_id")).all()
    result["roles"] = [(str(x[0])[:16], str(x[2]), int(x[1])) for x in r]
    
    r2 = conn.execute(text("select m.tenant_id, count(m.id) as mc, t.name from sys_menu m left join sys_tenant t on m.tenant_id=t.tenant_id group by m.tenant_id,t.name order by m.tenant_id")).all()
    result["menus"] = [(str(x[0])[:16], str(x[2]), int(x[1])) for x in r2]
    
    r3 = conn.execute(text("select rm.tenant_id, count(rm.id) as rc, t.name from sys_role_menus rm left join sys_tenant t on rm.tenant_id=t.tenant_id group by rm.tenant_id,t.name order by rm.tenant_id")).all()
    result["role_menus"] = [(str(x[0])[:16], str(x[2]), int(x[1])) for x in r3]
    
    r4 = conn.execute(text("select u.username, u.tenant_id, r.id as role_id, r.name as role_name from sys_user u left join sys_user_role ur on u.id = ur.user_id left join sys_role r on ur.role_id = r.id order by u.username")).all()
    result["user_role"] = [(str(x[0]), str(x[1])[:16], int(x[2]) if x[2] else None, str(x[3]) if x[3] else None) for x in r4]
    
    r5 = conn.execute(text("select rm.role_id, rm.menu_id from sys_role_menus rm limit 5")).all()
    result["sample_role_menus"] = [(int(x[0]), int(x[1])) for x in r5]

with open(r"D:\PythonProject\basic_framework\backend\check_result.json", "w", encoding="utf-8") as f:
    json.dump(result, f, ensure_ascii=False, indent=2)

print("OK")
