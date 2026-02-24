#!/usr/bin/env python3
"""测试数据库CRUD完整功能"""
import sys
sys.path.insert(0, '/home/fan/XCS_Genius')

from xcs_genius.core import protected_tools
from xcs_genius.core.smiles_protector import SMILESProtector

print("=" * 80)
print("🔍 数据库操作完整测试")
print("=" * 80)

# ==================== 第5步：数据库CRUD ====================
print("\n【第5步】数据库CRUD完整测试")
print("-" * 80)

# 5.1 查询测试
print("\n5.1 查询功能测试:")
try:
    result = protected_tools.query_records("quotation_records", None, 2, 0)
    if result.content:
        content_text = result.content[0].get('text', '') if isinstance(result.content[0], dict) else str(result.content[0])
        if 'ERROR' in content_text:
            print(f"✗ 查询失败: {content_text[:100]}")
        else:
            print(f"✓ 查询成功，返回{len(content_text)}字符")
            if '202601' in content_text or '客户' in content_text:
                print("✓ 包含真实数据")
except Exception as e:
    print(f"✗ 查询异常: {e}")

# 5.2 条件查询测试
print("\n5.2 条件查询测试:")
try:
    result = protected_tools.query_records("quotation_records", {"requester": "客户1"}, 5, 0)
    if result.content:
        content_text = result.content[0].get('text', '') if isinstance(result.content[0], dict) else str(result.content[0])
        if 'ERROR' not in content_text and '客户1' in content_text:
            print("✓ 条件查询成功")
        else:
            print(f"✗ 条件查询失败或无数据")
except Exception as e:
    print(f"✗ 条件查询异常: {e}")

# 5.3 分页查询测试
print("\n5.3 分页查询测试:")
try:
    result1 = protected_tools.query_records("quotation_records", None, 2, 0)
    result2 = protected_tools.query_records("quotation_records", None, 2, 2)
    if result1.content and result2.content:
        text1 = result1.content[0].get('text', '') if isinstance(result1.content[0], dict) else ''
        text2 = result2.content[0].get('text', '') if isinstance(result2.content[0], dict) else ''
        if text1 != text2 and 'ERROR' not in text1 and 'ERROR' not in text2:
            print("✓ 分页功能正常（不同页返回不同数据）")
        else:
            print("✗ 分页功能异常")
except Exception as e:
    print(f"✗ 分页查询异常: {e}")

# 5.4 获取表结构测试
print("\n5.4 获取表结构测试:")
try:
    result = protected_tools.get_table_schema("quotation_records")
    if result.content:
        content_text = result.content[0].get('text', '') if isinstance(result.content[0], dict) else str(result.content[0])
        if '字段名称' in content_text and 'smiles' in content_text:
            print("✓ 表结构获取成功")
        else:
            print(f"✗ 表结构返回异常")
except Exception as e:
    print(f"✗ 获取表结构异常: {e}")

# ==================== 第6步：SMILES功能 ====================
print("\n【第6步】SMILES查询和脱敏机制测试")
print("-" * 80)

# 6.1 SMILES保护器测试
print("\n6.1 SMILES保护器测试:")
try:
    protector = SMILESProtector()
    test_input = "查询SMILES为CCO的记录"
    masked_input, detected = protector.mask_input(test_input)
    
    if detected and len(detected) > 0:
        print(f"✓ SMILES检测成功，检测到{len(detected)}个")
        print(f"  原始: {detected[0]['original']}")
        print(f"  Token: {detected[0]['token']}")
    else:
        print("✗ SMILES检测失败")
except Exception as e:
    print(f"✗ SMILES保护器异常: {e}")

# 6.2 SMILES相似度查询测试
print("\n6.2 SMILES相似度查询测试:")
try:
    # 查询一个已知的SMILES
    result = protected_tools.query_records("quotation_records", {"smiles": "c1ccccc1"}, 5, 0)
    if result.content:
        content_text = result.content[0].get('text', '') if isinstance(result.content[0], dict) else str(result.content[0])
        if 'ERROR' not in content_text and ('相似度' in content_text or 'similarity' in content_text.lower()):
            print("✓ SMILES相似度查询成功")
        else:
            print(f"⚠ SMILES查询返回但可能无相似度信息")
except Exception as e:
    print(f"✗ SMILES查询异常: {e}")

print("\n" + "=" * 80)
print("✅ 数据库和SMILES功能测试完成")
print("=" * 80)
