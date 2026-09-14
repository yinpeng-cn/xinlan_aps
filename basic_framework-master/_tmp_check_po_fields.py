# -*- coding: utf-8 -*-
"""只读查询：xinlan_production_order 表字段结构。"""
import psycopg2

conn = psycopg2.connect(
    host="192.168.16.188", port=5432,
    user="admin", password="admin123",
    dbname="xinlan_auxiliary_schedule", connect_timeout=8,
)
cur = conn.cursor()
cur.execute(
    """
    SELECT column_name, data_type, is_nullable, COALESCE(column_default, '')
    FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'xinlan_production_order'
    ORDER BY ordinal_position
    """
)
print("=== xinlan_production_order 字段 ===")
for r in cur.fetchall():
    print(r[0], "|", r[1], "| nullable:", r[2], "| default:", r[3])
cur.close()
conn.close()
