#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
文件归档修复验证脚本

测试修复后的 _archive_attachments 逻辑是否正确处理各种文件路径场景
"""
import sys
from pathlib import Path

# 模拟修复前后的逻辑对比
def test_old_logic(file_input: str):
    """旧逻辑（有bug）"""
    file_path = Path(file_input)
    
    if file_path.is_absolute() and file_path.exists():
        # 情况1
        original_filename = file_path.name
        return ("情况1", original_filename)
    else:
        # 情况2（BUG）
        original_filename = str(file_input)  # ← 完整路径字符串
        return ("情况2-BUG", original_filename)

def test_new_logic(file_input: str):
    """新逻辑（已修复）"""
    file_path = Path(file_input)
    
    if file_path.is_absolute():
        if file_path.exists():
            # 情况1：路径存在
            original_filename = file_path.name
            return ("情况1", original_filename)
        else:
            # 情况2：路径不存在（修复）
            original_filename = file_path.name  # ← 提取文件名
            return ("情况2-FIXED", original_filename)
    else:
        # 情况3：纯文件名
        original_filename = str(file_input)
        return ("情况3", original_filename)

def run_tests():
    """运行测试场景"""
    test_cases = [
        {
            "name": "场景A：存在的绝对路径",
            "input": "/home/fan/XCS_Genius/README.md",  # 实际存在
            "expected": ("情况1", "README.md"),
        },
        {
            "name": "场景B：不存在的绝对路径（关键测试）",
            "input": "/opt/nfs-share/projects/607b057e-875d-45f6-8713-45183ab73b72/报价1_xxx.doc",
            "expected": ("情况2-FIXED", "报价1_xxx.doc"),
        },
        {
            "name": "场景C：纯文件名",
            "input": "报价1.doc",
            "expected": ("情况3", "报价1.doc"),
        },
        {
            "name": "场景D：带UUID的文件名",
            "input": "/opt/nfs-share/projects/xxx/报价2_bf9fe735-2b09-4d88-8b57-170901a21016.jpg",
            "expected": ("情况2-FIXED", "报价2_bf9fe735-2b09-4d88-8b57-170901a21016.jpg"),
        },
    ]
    
    print("=" * 80)
    print("文件归档修复验证测试")
    print("=" * 80)
    
    all_passed = True
    
    for i, test in enumerate(test_cases, 1):
        print(f"\n测试 {i}: {test['name']}")
        print(f"输入: {test['input']}")
        
        # 旧逻辑
        old_result = test_old_logic(test['input'])
        print(f"  旧逻辑: 分支={old_result[0]}, 文件名={old_result[1]}")
        
        # 新逻辑
        new_result = test_new_logic(test['input'])
        print(f"  新逻辑: 分支={new_result[0]}, 文件名={new_result[1]}")
        
        # 验证
        if new_result == test['expected']:
            print(f"  ✅ 通过")
        else:
            print(f"  ❌ 失败 (预期: {test['expected']})")
            all_passed = False
        
        # 检查是否修复了bug
        if "场景B" in test['name'] or "场景D" in test['name']:
            if old_result[1].startswith("/opt/"):
                print(f"  🔧 旧逻辑BUG: 将完整路径当作文件名 → 会导致 'Non-relative patterns' 错误")
            if new_result[1] and not new_result[1].startswith("/"):
                print(f"  ✅ 新逻辑修复: 正确提取文件名")
    
    print("\n" + "=" * 80)
    if all_passed:
        print("✅ 所有测试通过！修复成功！")
        return 0
    else:
        print("❌ 部分测试失败，请检查修复逻辑")
        return 1

if __name__ == "__main__":
    sys.exit(run_tests())
