#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
修正PostgreSQL数据库初始化脚本中的OWNER语句问题
解决ALTER TABLE ... OWNER TO语句可能引起的权限错误
"""

import re
import os
from pathlib import Path


def fix_postgres_sql_file(input_file_path: str, output_file_path: str = None):
    """
    修正PostgreSQL SQL文件中的OWNER语句问题
    
    Args:
        input_file_path: 输入SQL文件路径
        output_file_path: 输出SQL文件路径，默认为None，则在原文件名后加_fixed
    """
    if output_file_path is None:
        path_obj = Path(input_file_path)
        output_file_path = str(path_obj.with_name(f"{path_obj.stem}_fixed{path_obj.suffix}"))
    
    with open(input_file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # 替换所有 "ALTER TABLE ... OWNER TO ..." 语句为条件性执行
    # 使用正则表达式匹配 ALTER TABLE ... OWNER TO ... 语句
    pattern = r'(ALTER TABLE\s+[\w\."\s]+\s+OWNER TO\s+\w+;)'
    
    def replace_owner_stmt(match):
        stmt = match.group(1)
        # 将ALTER TABLE ... OWNER TO ... 转换为带异常处理的DO块
        table_owner_part = stmt.replace(';', '')
        return f"""-- 修正的OWNER设置语句
DO $$ 
BEGIN
    {stmt}
EXCEPTION
    WHEN insufficient_privilege THEN
        RAISE NOTICE '无法设置表所有权: %', '{table_owner_part}';
    WHEN OTHERS THEN
        RAISE NOTICE '设置表所有权时发生错误: %', SQLERRM;
END $$;"""
    
    fixed_content = re.sub(pattern, replace_owner_stmt, content, flags=re.IGNORECASE)
    
    # 同样处理SEQUENCE的OWNER语句
    seq_pattern = r'(ALTER SEQUENCE\s+[\w\."\s]+\s+OWNER TO\s+\w+;)'
    fixed_content = re.sub(seq_pattern, replace_owner_stmt, fixed_content, flags=re.IGNORECASE)
    
    # 保存修正后的文件
    with open(output_file_path, 'w', encoding='utf-8') as f:
        f.write(fixed_content)
    
    print(f"已将修正后的SQL文件保存到: {output_file_path}")
    return output_file_path


def main():
    """主函数，处理指定的SQL文件"""
    # 默认处理用户提到的文件
    sql_file_path = r"D:\Python\FastapiAdmin\backend\sql\postgres\fastapiadmin_2026-01-03_213232.sql"
    
    if not os.path.exists(sql_file_path):
        print(f"错误: 文件 {sql_file_path} 不存在")
        return
    
    print(f"正在修正SQL文件: {sql_file_path}")
    output_path = fix_postgres_sql_file(sql_file_path)
    print(f"修正完成，输出文件: {output_path}")


if __name__ == "__main__":
    main()