#!/usr/bin/env python3
"""
XCS_Genius 终极系统性排查脚本
最全面的自动化测试套件
"""
import sys
import os
import sqlite3
import subprocess
import time
import json
from pathlib import Path

sys.path.insert(0, '/home/fan/XCS_Genius')

class bcolors:
    HEADER = '\033[95m'
    OKBLUE = '\033[94m'
    OKCYAN = '\033[96m'
    OKGREEN = '\033[92m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'

def print_header(text):
    print(f"\n{bcolors.HEADER}{bcolors.BOLD}{'='*80}{bcolors.ENDC}")
    print(f"{bcolors.HEADER}{bcolors.BOLD}{text:^80}{bcolors.ENDC}")
    print(f"{bcolors.HEADER}{bcolors.BOLD}{'='*80}{bcolors.ENDC}\n")

def print_section(text):
    print(f"\n{bcolors.OKBLUE}{'─'*80}{bcolors.ENDC}")
    print(f"{bcolors.OKBLUE}{bcolors.BOLD}{text}{bcolors.ENDC}")
    print(f"{bcolors.OKBLUE}{'─'*80}{bcolors.ENDC}")

def print_pass(text):
    print(f"{bcolors.OKGREEN}✓{bcolors.ENDC} {text}")

def print_fail(text):
    print(f"{bcolors.FAIL}✗{bcolors.ENDC} {text}")

def print_warn(text):
    print(f"{bcolors.WARNING}⚠{bcolors.ENDC} {text}")

def print_info(text):
    print(f"{bcolors.OKCYAN}ℹ{bcolors.ENDC} {text}")

# 统计
total_tests = 0
passed_tests = 0
failed_tests = 0
warnings = 0

def test(name, condition, critical=True):
    global total_tests, passed_tests, failed_tests, warnings
    total_tests += 1
    
    if condition:
        passed_tests += 1
        print_pass(name)
        return True
    else:
        if critical:
            failed_tests += 1
            print_fail(f"{name} (关键测试失败)")
        else:
            warnings += 1
            print_warn(f"{name} (非关键)")
        return False

print_header("XCS_Genius 终极系统性排查")
print_info(f"测试时间: {time.strftime('%Y-%m-%d %H:%M:%S')}")
print_info(f"测试位置: /home/fan/XCS_Genius")

# ==================== 阶段1: 项目结构 ====================
print_section("阶段1: 项目结构完整性")

base_path = Path('/home/fan/XCS_Genius')

# 1.1 目录结构
required_dirs = ['xcs_genius', 'data', 'logs', 'docs', 'scripts']
for dir_name in required_dirs:
    test(f"目录存在: {dir_name}/", (base_path / dir_name).exists())

# 1.2 核心文件
required_files = [
    'xcs_genius/__init__.py',
    'xcs_genius/server.py',
    'xcs_genius/config.py',
    'xcs_genius/schema_registry.py',
    'xcs_genius/agent/quotation_agent.py',
    'xcs_genius/api/stream_handler.py',
    'xcs_genius/core/tools.py',
    'xcs_genius/core/protected_tools.py',
    'run_server.py',
    '.env',
    'requirements.txt',
    'README.md',
]
for file_path in required_files:
    test(f"文件存在: {file_path}", (base_path / file_path).exists())

# ==================== 阶段2: Python环境 ====================
print_section("阶段2: Python环境和依赖")

# 2.1 Python版本
import platform
py_version = platform.python_version()
test(f"Python版本: {py_version}", py_version.startswith('3.'))

# 2.2 关键依赖
critical_deps = [
    'agentscope',
    'fastapi',
    'uvicorn',
    'pydantic',
    'sqlite3',
]
for dep in critical_deps:
    try:
        __import__(dep)
        test(f"依赖: {dep}", True)
    except ImportError:
        test(f"依赖: {dep}", False)

# 2.3 可选依赖
optional_deps = [
    ('rdkit', 'rdkit.Chem'),
    ('xcurve_protocol', 'xcurve_protocol'),
]
for dep_name, import_name in optional_deps:
    try:
        parts = import_name.split('.')
        module = __import__(parts[0])
        for part in parts[1:]:
            module = getattr(module, part)
        test(f"依赖: {dep_name}", True)
    except (ImportError, AttributeError):
        test(f"依赖: {dep_name}", False, critical=False)

# ==================== 阶段3: 配置文件 ====================
print_section("阶段3: 配置文件验证")

# 3.1 .env文件
env_path = base_path / '.env'
if env_path.exists():
    with open(env_path) as f:
        env_content = f.read()
    
    required_configs = ['DB_PATH', 'LOG_PATH', 'OPENAI_MODEL_NAME', 'OPENAI_BASE_URL']
    for config in required_configs:
        test(f".env配置: {config}", config in env_content)
    
    # 检查路径配置
    test(".env: DB_PATH指向data/", 'data/xcs_genius.db' in env_content)
    test(".env: LOG_PATH指向logs/", 'logs/' in env_content)
else:
    test(".env文件存在", False)

# ==================== 阶段4: 数据库 ====================
print_section("阶段4: 数据库完整性")

db_path = base_path / 'data' / 'xcs_genius.db'
if db_path.exists():
    test("数据库文件存在", True)
    
    conn = sqlite3.connect(str(db_path))
    
    # 4.1 表结构
    cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = [row[0] for row in cursor.fetchall()]
    test("数据库表: quotation_records", 'quotation_records' in tables)
    
    # 4.2 字段检查
    cursor = conn.execute("PRAGMA table_info(quotation_records)")
    columns = {row[1]: row[2] for row in cursor.fetchall()}
    
    required_fields = {
        'id': 'TEXT',
        'smiles': 'TEXT',
        'canonical_smiles': 'TEXT',
        'requester': 'TEXT',
        'applicant': 'TEXT',
        'quoter': 'TEXT',
        'quotation_amount': 'REAL',
        'is_deal': 'INTEGER',
        'quotation_files': 'TEXT',
        'qc_files': 'TEXT',
        'final_report_files': 'TEXT',
        'other_files': 'TEXT',
    }
    
    for field, field_type in required_fields.items():
        has_field = field in columns
        correct_type = columns.get(field) == field_type if has_field else False
        test(f"字段: {field} ({field_type})", has_field and correct_type)
    
    # 4.3 数据检查
    cursor = conn.execute("SELECT COUNT(*) FROM quotation_records")
    count = cursor.fetchone()[0]
    test(f"数据记录数: {count}", count > 0)
    
    # 4.4 索引检查
    cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='index'")
    indexes = [row[0] for row in cursor.fetchall()]
    test("索引: idx_canonical_smiles", 'idx_canonical_smiles' in indexes)
    
    conn.close()
else:
    test("数据库文件存在", False)

# ==================== 阶段5: 代码质量 ====================
print_section("阶段5: 代码质量检查")

# 5.1 模块导入
modules_to_import = [
    'xcs_genius.config',
    'xcs_genius.schema_registry',
    'xcs_genius.core.tools',
    'xcs_genius.core.protected_tools',
    'xcs_genius.core.smiles_protector',
    'xcs_genius.agent.quotation_agent',
    'xcs_genius.api.stream_handler',
]

for module_name in modules_to_import:
    try:
        __import__(module_name)
        test(f"模块导入: {module_name}", True)
    except Exception as e:
        test(f"模块导入: {module_name}", False)
        print_info(f"  错误: {str(e)[:100]}")

# 5.2 关键类和函数
try:
    from xcs_genius.config import settings
    test("配置对象: settings", hasattr(settings, 'DB_PATH'))
    
    from xcs_genius.schema_registry import get_schema, get_all_tables
    test("Schema函数: get_schema", callable(get_schema))
    test("Schema函数: get_all_tables", callable(get_all_tables))
    
    from xcs_genius.core.tools import query_records
    test("工具函数: query_records", callable(query_records))
    
    from xcs_genius.core.smiles_protector import SMILESProtector
    test("SMILES类: SMILESProtector", SMILESProtector is not None)
    
except Exception as e:
    test("关键对象加载", False)
    print_info(f"  错误: {str(e)[:100]}")

# ==================== 阶段6: 配置验证 ====================
print_section("阶段6: 运行时配置验证")

try:
    from xcs_genius.config import settings
    
    # 6.1 路径配置
    test("配置: DB_PATH非空", bool(settings.DB_PATH))
    test("配置: DB_PATH正确", 'data/xcs_genius.db' in str(settings.DB_PATH))
    test("配置: LOG_PATH非空", bool(settings.LOG_PATH))
    
    # 6.2 LLM配置
    test("配置: OPENAI_API_KEY非空", bool(settings.OPENAI_API_KEY))
    test("配置: OPENAI_MODEL_NAME非空", bool(settings.OPENAI_MODEL_NAME))
    test("配置: OPENAI_BASE_URL非空", bool(settings.OPENAI_BASE_URL))
    
    # 6.3 数据库配置
    test("配置: DB_POOL_SIZE合理", settings.DB_POOL_SIZE > 0 and settings.DB_POOL_SIZE <= 20)
    
except Exception as e:
    test("配置加载", False)
    print_info(f"  错误: {str(e)[:100]}")

# ==================== 阶段7: 功能测试 ====================
print_section("阶段7: 核心功能测试")

try:
    from xcs_genius.core import protected_tools
    
    # 7.1 数据库查询
    result = protected_tools.query_records("quotation_records", None, 2, 0)
    has_content = result.content and len(result.content) > 0
    test("功能: 数据库查询", has_content)
    
    if has_content:
        content_text = result.content[0].get('text', '') if isinstance(result.content[0], dict) else str(result.content[0])
        test("功能: 查询返回数据", 'ERROR' not in content_text and len(content_text) > 100)
        test("功能: 包含真实记录", '202601' in content_text or '客户' in content_text)
    
    # 7.2 SMILES保护
    from xcs_genius.core.smiles_protector import SMILESProtector
    protector = SMILESProtector()
    masked, detected = protector.mask_input("查询CCO")
    test("功能: SMILES检测", len(detected) > 0)
    test("功能: Token生成", detected[0]['token'].startswith('SMILES_') if detected else False)
    
    # 7.3 Schema查询
    from xcs_genius.schema_registry import get_schema
    schema = get_schema("quotation_records")
    test("功能: 获取Schema", schema is not None)
    test("功能: Schema包含字段", 'fields' in schema if schema else False)
    
except Exception as e:
    test("功能测试", False)
    print_info(f"  错误: {str(e)[:100]}")

# ==================== 阶段8: 与原项目对比 ====================
print_section("阶段8: 与react_database对比")

original_db = '/home/fan/xcurve-agent/react_database/text_data.db'
if os.path.exists(original_db):
    conn_orig = sqlite3.connect(original_db)
    conn_new = sqlite3.connect(str(db_path))
    
    # 8.1 表结构对比
    cursor_orig = conn_orig.execute("PRAGMA table_info(quotation_records)")
    orig_fields = set(row[1] for row in cursor_orig.fetchall())
    
    cursor_new = conn_new.execute("PRAGMA table_info(quotation_records)")
    new_fields = set(row[1] for row in cursor_new.fetchall())
    
    test("对比: 字段数量一致", len(orig_fields) == len(new_fields))
    test("对比: 字段名称一致", orig_fields == new_fields)
    
    # 8.2 配置对比
    orig_env = '/home/fan/xcurve-agent/react_database/.env'
    if os.path.exists(orig_env):
        with open(orig_env) as f:
            orig_config = {}
            for line in f:
                if '=' in line and not line.startswith('#'):
                    key, val = line.strip().split('=', 1)
                    orig_config[key] = val
        
        from xcs_genius.config import settings
        test("对比: 模型配置一致", orig_config.get('OPENAI_MODEL_NAME') == settings.OPENAI_MODEL_NAME)
        test("对比: 连接池大小一致", int(orig_config.get('DB_POOL_SIZE', 5)) == settings.DB_POOL_SIZE)
    
    conn_orig.close()
    conn_new.close()
else:
    print_warn("原项目不存在，跳过对比测试")

# ==================== 结果统计 ====================
print_header("测试结果统计")

print(f"\n{bcolors.BOLD}总测试数:{bcolors.ENDC} {total_tests}")
print(f"{bcolors.OKGREEN}{bcolors.BOLD}通过:{bcolors.ENDC} {passed_tests}")
print(f"{bcolors.FAIL}{bcolors.BOLD}失败:{bcolors.ENDC} {failed_tests}")
print(f"{bcolors.WARNING}{bcolors.BOLD}警告:{bcolors.ENDC} {warnings}")

pass_rate = (passed_tests / total_tests * 100) if total_tests > 0 else 0
print(f"\n{bcolors.BOLD}通过率:{bcolors.ENDC} {pass_rate:.1f}%")

# 生成报告
if failed_tests == 0:
    print(f"\n{bcolors.OKGREEN}{bcolors.BOLD}{'='*80}{bcolors.ENDC}")
    print(f"{bcolors.OKGREEN}{bcolors.BOLD}✅ 所有关键测试通过！项目完全可用！{bcolors.ENDC:^80}")
    print(f"{bcolors.OKGREEN}{bcolors.BOLD}{'='*80}{bcolors.ENDC}\n")
    exit_code = 0
else:
    print(f"\n{bcolors.FAIL}{bcolors.BOLD}{'='*80}{bcolors.ENDC}")
    print(f"{bcolors.FAIL}{bcolors.BOLD}❌ 有{failed_tests}个关键测试失败，需要修复{bcolors.ENDC:^80}")
    print(f"{bcolors.FAIL}{bcolors.BOLD}{'='*80}{bcolors.ENDC}\n")
    exit_code = 1

# 保存结果
result_data = {
    'timestamp': time.strftime('%Y-%m-%d %H:%M:%S'),
    'total_tests': total_tests,
    'passed': passed_tests,
    'failed': failed_tests,
    'warnings': warnings,
    'pass_rate': pass_rate,
    'status': 'PASSED' if failed_tests == 0 else 'FAILED'
}

with open('/home/fan/XCS_Genius/test_results.json', 'w') as f:
    json.dump(result_data, f, indent=2)

print_info(f"详细结果已保存到: test_results.json")

sys.exit(exit_code)
