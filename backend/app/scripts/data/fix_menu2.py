# -*- coding: utf-8 -*-
import json

FILE = "D:\\PythonProject\\basic_framework\\backend\\app\\scripts\\data\\sys_menu.json"

# Read entire file
with open(FILE, 'r', encoding='utf-8') as f:
    content = f.read()

# Find the valid JSON end - the system management section closing
# Look for the pattern: }  ]  ] (closing of system management + main array)
lines = content.split('\n')
# Lines 1-1736 (0-indexed: 0-1735) are valid
valid_lines = lines[:1736]
valid_text = '\n'.join(valid_lines)

# Validate by parsing
try:
    data = json.loads(valid_text)
    print(f"VALID JSON: {len(data)} top-level items")
    for item in data:
        name = item.get('name', 'unnamed')
        children = len(item.get('children', []))
        print(f"  - {name} ({children} children)")
    
    # Write back only valid content
    with open(FILE, 'w', encoding='utf-8') as f:
        f.write(valid_text)
    print("File fixed and written successfully!")
except json.JSONDecodeError as e:
    print(f"ERROR: {e}")
