import psycopg

conn = psycopg.connect(
    "host=192.168.16.188 port=5432 user=admin password=admin123 "
    "dbname=xinlan_auxiliary_schedule connect_timeout=5"
)
cur = conn.cursor()
cur.execute(
    'select id, parent_id, name, route_path, component_path, type, icon, '
    '"order", permission from sys_menu order by parent_id nulls first, "order", id limit 60'
)
for r in cur.fetchall():
    print(r)
print("---users---")
cur.execute("select id, username, status from sys_user limit 5")
for r in cur.fetchall():
    print(r)
conn.close()
