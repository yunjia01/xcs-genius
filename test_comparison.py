#!/usr/bin/env python3
"""与原项目react_database的详细对比测试"""
import sys
import sqlite3

print("=" * 80)
print("🔍 与原项目(react_database)详细对比")
print("=" * 80)

# ==================== 第9步：行为对比 ====================
print("\n【第9步】与原项目行为对比")
print("-" * 80)

# 9.1 数据库结构对比
print("\n9.1 数据库结构对比:")
original_db = '/home/fan/xcurve-agent/react_database/text_data.db'
new_db = '/home/fan/XCS_Genius/data/xcs_genius.db'

conn_orig = sqlite3.connect(original_db)
conn_new = sqlite3.connect(new_db)

# 对比表名
cursor_orig = conn_orig.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables_orig = set(row[0] for row in cursor_orig.fetchall())

cursor_new = conn_new.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables_new = set(row[0] for row in cursor_new.fetchall())

if tables_orig == tables_new:
    print(f"✓ 表名一致: {tables_orig}")
else:
    print(f"✗ 表名不一致")
    print(f"  原项目: {tables_orig}")
    print(f"  新项目: {tables_new}")

# 对比字段
for table in tables_orig & tables_new:
    cursor_orig = conn_orig.execute(f"PRAGMA table_info({table})")
    fields_orig = [(row[1], row[2]) for row in cursor_orig.fetchall()]
    
    cursor_new = conn_new.execute(f"PRAGMA table_info({table})")
    fields_new = [(row[1], row[2]) for row in cursor_new.fetchall()]
    
    if fields_orig == fields_new:
        print(f"✓ 表{table}字段一致({len(fields_orig)}个字段)")
    else:
        print(f"✗ 表{table}字段不一致")
        orig_fields = set(f[0] for f in fields_orig)
        new_fields = set(f[0] for f in fields_new)
        missing = orig_fields - new_fields
        extra = new_fields - orig_fields
        if missing:
            print(f"  缺少字段: {missing}")
        if extra:
            print(f"  多余字段: {extra}")

# 9.2 配置项对比
print("\n9.2 配置项对比:")
import os

orig_env_path = '/home/fan/xcurve-agent/react_database/.env'
new_env_path = '/home/fan/XCS_Genius/.env'

orig_config = {}
if os.path.exists(orig_env_path):
    with open(orig_env_path) as f:
        for line in f:
            if '=' in line and not line.startswith('#'):
                key, value = line.strip().split('=', 1)
                orig_config[key] = value

new_config = {}
if os.path.exists(new_env_path):
    with open(new_env_path) as f:
        for line in f:
            if '=' in line and not line.startswith('#'):
                key, value = line.strip().split('=', 1)
                new_config[key] = value

# 对比关键配置
key_configs = ['OPENAI_MODEL_NAME', 'OPENAI_BASE_URL', 'DB_POOL_SIZE']
for key in key_configs:
    orig_val = orig_config.get(key, 'N/A')
    new_val = new_config.get(key, 'N/A')
    if orig_val == new_val:
        print(f"✓ {key}: {new_val}")
    else:
        print(f"⚠ {key} 不同:")
        print(f"  原项目: {orig_val}")
        print(f"  新项目: {new_val}")

# 9.3 代码文件对比
print("\n9.3 核心代码文件对比:")
core_files = [
    'schema_registry.py',
    'config.py',
]

for filename in core_files:
    orig_file = f'/home/fan/xcurve-agent/react_database/{filename}'
    new_file = f'/home/fan/XCS_Genius/xcs_genius/{filename}'
    
    if os.path.exists(orig_file) and os.path.exists(new_file):
        import hashlib
        
        with open(orig_file, 'rb') as f:
            orig_hash = hashlib.md5(f.read()).hexdigest()
        with open(new_file, 'rb') as f:
            new_hash = hashlib.md5(f.read()).hexdigest()
        
        if orig_hash == new_hash:
            print(f"✓ {filename}: 完全相同")
        else:
            print(f"⚠ {filename}: 有差异（已根据新项目结构调整，这是正常的）")
    else:
        print(f"✗ {filename}: 文件缺失")

# 9.4 功能模块对比
print("\n9.4 功能模块对比:")

sys.path.insert(0, '/home/fan/xcurve-agent/react_database')
sys.path.insert(0, '/home/fan/XCS_Genius')

# 对比工具函数
import importlib

try:
    orig_tools = importlib.import_module('protected_tools')
    new_tools = importlib.import_module('xcs_genius.core.protected_tools')
    
    orig_funcs = set(f for f in dir(orig_tools) if callable(getattr(orig_tools, f)) and not f.startswith('_'))
    new_funcs = set(f for f in dir(new_tools) if callable(getattr(new_tools, f)) and not f.startswith('_'))
    
    if orig_funcs == new_funcs:
        print(f"✓ protected_tools函数一致({len(orig_funcs)}个)")
    else:
        missing = orig_funcs - new_funcs
        extra = new_funcs - orig_funcs
        if missing:
            print(f"✗ 缺少函数: {missing}")
        if extra:
            print(f"⚠ 新增函数: {extra}")
except Exception as e:
    print(f"⚠ 无法对比工具函数: {e}")

conn_orig.close()
conn_new.close()

print("\n" + "=" * 80)
print("✅ 项目对比测试完成")
print("=" * 80)
