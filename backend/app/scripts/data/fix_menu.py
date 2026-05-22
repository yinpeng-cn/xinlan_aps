import json

with open('D:\\PythonProject\\basic_framework\\backend\\app\\scripts\\data\\sys_menu.json', 'r', encoding='utf-8') as f:
    data = json.load(f)

# Keep only the first two menus
filtered = [item for item in data if item['name'] in ('产品中心', '系统管理')]

with open('D:\\PythonProject\\basic_framework\\backend\\app\\scripts\\data\\sys_menu.json', 'w', encoding='utf-8') as f:
    json.dump(filtered, f, ensure_ascii=False, indent=2)

print(f"Kept {len(filtered)} menus: {[m['name'] for m in filtered]}")
