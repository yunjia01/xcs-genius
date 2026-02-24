#!/usr/bin/env python3
"""
XCS_Genius 深度审查脚本
从头到尾系统性验证所有功能
"""
import sys
import os

sys.path.insert(0, '/home/fan/XCS_Genius')

print("=" * 80)
print("🔍 XCS_Genius 深度审查开始")
print("=" * 80)

# ==================== 第1步：环境和依赖 ====================
print("\n【第1步】环境和依赖完整性检查")
print("-" * 80)

# 1.1 Python版本
import platform
print(f"✓ Python版本: {platform.python_version()}")

# 1.2 关键依赖
dependencies = [
    ('agentscope', 'agentscope'),
    ('xcurve_protocol', 'xcurve_protocol'),
    ('rdkit', 'rdkit'),
    ('fastapi', 'fastapi'),
    ('uvicorn', 'uvicorn'),
    ('pydantic', 'pydantic'),
    ('sqlite3', 'sqlite3'),
]

missing_deps = []
for name, module_name in dependencies:
    try:
        if module_name == 'rdkit':
            __import__('rdkit.Chem')
        else:
            __import__(module_name)
        print(f"✓ {name}: 已安装")
    except ImportError:
        print(f"✗ {name}: 未安装")
        missing_deps.append(name)

if missing_deps:
    print(f"\n❌ 缺少依赖: {', '.join(missing_deps)}")
    sys.exit(1)

# ==================== 第2步：配置和数据库 ====================
print("\n【第2步】配置文件和数据库验证")
print("-" * 80)

# 2.1 .env文件
if os.path.exists('/home/fan/XCS_Genius/.env'):
    print("✓ .env文件存在")
    with open('/home/fan/XCS_Genius/.env') as f:
        lines = f.readlines()
        for line in lines:
            if 'DB_PATH' in line:
                print(f"  {line.strip()}")
else:
    print("✗ .env文件不存在")
    sys.exit(1)

# 2.2 数据库文件
db_path = '/home/fan/XCS_Genius/data/xcs_genius.db'
if os.path.exists(db_path):
    import sqlite3
    conn = sqlite3.connect(db_path)
    
    # 检查表
    cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = [row[0] for row in cursor.fetchall()]
    print(f"✓ 数据库存在，表: {tables}")
    
    # 检查记录数
    cursor = conn.execute("SELECT COUNT(*) FROM quotation_records")
    count = cursor.fetchone()[0]
    print(f"✓ 记录数: {count}")
    
    # 检查字段
    cursor = conn.execute("PRAGMA table_info(quotation_records)")
    columns = [row[1] for row in cursor.fetchall()]
    print(f"✓ 字段数: {len(columns)}")
    
    # 验证关键字段
    required_fields = ['id', 'smiles', 'canonical_smiles', 'quotation_files', 'qc_files']
    missing_fields = [f for f in required_fields if f not in columns]
    if missing_fields:
        print(f"✗ 缺少字段: {missing_fields}")
        sys.exit(1)
    else:
        print(f"✓ 关键字段完整")
    
    conn.close()
else:
    print(f"✗ 数据库不存在: {db_path}")
    sys.exit(1)

# ==================== 第3步：模块导入 ====================
print("\n【第3步】代码导入和模块加载测试")
print("-" * 80)

modules_to_test = [
    ('xcs_genius.config', 'settings'),
    ('xcs_genius.schema_registry', 'get_schema'),
    ('xcs_genius.core.tools', 'query_records'),
    ('xcs_genius.core.smiles_protector', 'SMILESProtector'),
    ('xcs_genius.core.protected_tools', 'insert_record'),
    ('xcs_genius.agent.quotation_agent', 'QuotationAgent'),
    ('xcs_genius.api.stream_handler', 'stream_quotation_agent_response'),
]

failed_imports = []
for module_name, item_name in modules_to_test:
    try:
        module = __import__(module_name, fromlist=[item_name])
        item = getattr(module, item_name)
        print(f"✓ {module_name}.{item_name}")
    except Exception as e:
        print(f"✗ {module_name}.{item_name}: {e}")
        failed_imports.append((module_name, item_name, str(e)))

if failed_imports:
    print(f"\n❌ {len(failed_imports)}个模块导入失败")
    sys.exit(1)

print(f"\n✓ 所有{len(modules_to_test)}个模块导入成功")

print("\n" + "=" * 80)
print("✅ 基础环境检查完成")
print("=" * 80)
