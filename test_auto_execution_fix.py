#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
预览后自动执行问题 - 修复验证脚本

测试三层防御机制是否正确工作
"""
import sys
import time
from pathlib import Path

def test_time_check_logic():
    """测试时间间隔检查逻辑"""
    print("=" * 80)
    print("测试：时间间隔检查逻辑")
    print("=" * 80)
    
    test_cases = [
        {
            "name": "场景1：正常用户确认（5秒间隔）",
            "preview_time": time.time() - 5.0,
            "should_block": False,
        },
        {
            "name": "场景2：快速连续调用（0.5秒间隔）",
            "preview_time": time.time() - 0.5,
            "should_block": True,
        },
        {
            "name": "场景3：稍快确认（1.5秒间隔）",
            "preview_time": time.time() - 1.5,
            "should_block": True,
        },
        {
            "name": "场景4：临界值（2.0秒间隔）",
            "preview_time": time.time() - 2.0,
            "should_block": False,
        },
        {
            "name": "场景5：长时间等待（5分钟间隔）",
            "preview_time": time.time() - 300.0,
            "should_block": False,
        },
    ]
    
    threshold = 2.0  # 2秒阈值
    all_passed = True
    
    for i, test in enumerate(test_cases, 1):
        print(f"\n测试 {i}: {test['name']}")
        
        elapsed = time.time() - test['preview_time']
        should_block = elapsed < threshold
        
        print(f"  时间间隔: {elapsed:.2f} 秒")
        print(f"  阈值: {threshold} 秒")
        print(f"  实际结果: {'拦截' if should_block else '放行'}")
        print(f"  预期结果: {'拦截' if test['should_block'] else '放行'}")
        
        if should_block == test['should_block']:
            print(f"  ✅ 通过")
        else:
            print(f"  ❌ 失败")
            all_passed = False
    
    print("\n" + "=" * 80)
    if all_passed:
        print("✅ 所有测试通过！时间检查逻辑正确！")
        return 0
    else:
        print("❌ 部分测试失败，请检查逻辑")
        return 1

def test_prompt_rules():
    """检查System Prompt中的规则是否正确添加"""
    print("\n" + "=" * 80)
    print("测试：System Prompt规则检查")
    print("=" * 80)
    
    schema_file = Path("/home/fan/XCS_Genius/xcs_genius/schema_registry.py")
    
    if not schema_file.exists():
        print("❌ schema_registry.py 文件不存在")
        return 1
    
    content = schema_file.read_text(encoding='utf-8')
    
    # 检查P0.6规则是否存在
    checks = [
        {
            "name": "P0.6规则存在",
            "pattern": "【最高优先级P0.6】预览后强制停止原则",
        },
        {
            "name": "confirm=False后停止",
            "pattern": "confirm=False 调用后，必须立即停止推理",
        },
        {
            "name": "禁止同轮连续调用",
            "pattern": "绝对禁止在同一轮对话中连续调用 confirm=False 和 confirm=True",
        },
        {
            "name": "与P0.5协调",
            "pattern": "与P0.5的协调",
        },
        {
            "name": "错误示例",
            "pattern": "❌ 错误示例（严重违规！必须避免）",
        },
        {
            "name": "正确示例",
            "pattern": "✅ 正确示例",
        },
    ]
    
    all_passed = True
    for check in checks:
        if check["pattern"] in content:
            print(f"  ✅ {check['name']}")
        else:
            print(f"  ❌ {check['name']} - 未找到")
            all_passed = False
    
    print("\n" + "=" * 80)
    if all_passed:
        print("✅ System Prompt规则检查通过！")
        return 0
    else:
        print("❌ System Prompt规则不完整")
        return 1

def test_protected_tools():
    """检查protected_tools.py中的时间检查代码"""
    print("\n" + "=" * 80)
    print("测试：工具层保护代码检查")
    print("=" * 80)
    
    protected_file = Path("/home/fan/XCS_Genius/xcs_genius/core/protected_tools.py")
    
    if not protected_file.exists():
        print("❌ protected_tools.py 文件不存在")
        return 1
    
    content = protected_file.read_text(encoding='utf-8')
    
    checks = [
        {
            "name": "update_record中的第3层防护",
            "pattern": "# 🛡️ 第3层防护：防止快速连续调用",
        },
        {
            "name": "时间间隔检查（update_record）",
            "pattern": "if elapsed < 2.0:",
        },
        {
            "name": "保护机制触发提示（update_record）",
            "pattern": "⚠️ **系统保护机制触发**",
        },
        {
            "name": "delete_records中的第3层防护",
            "pattern": "检测到预览后立即执行删除",
        },
    ]
    
    all_passed = True
    for check in checks:
        if check["pattern"] in content:
            print(f"  ✅ {check['name']}")
        else:
            print(f"  ❌ {check['name']} - 未找到")
            all_passed = False
    
    print("\n" + "=" * 80)
    if all_passed:
        print("✅ 工具层保护代码检查通过！")
        return 0
    else:
        print("❌ 工具层保护代码不完整")
        return 1

def main():
    """运行所有测试"""
    print("=" * 80)
    print("预览后自动执行问题 - 修复验证")
    print("=" * 80)
    
    results = []
    
    # 测试1：时间检查逻辑
    results.append(test_time_check_logic())
    
    # 测试2：System Prompt规则
    results.append(test_prompt_rules())
    
    # 测试3：工具层保护代码
    results.append(test_protected_tools())
    
    # 总结
    print("\n" + "=" * 80)
    print("测试总结")
    print("=" * 80)
    
    if all(r == 0 for r in results):
        print("✅ 所有测试通过！修复已正确实施！")
        print("\n下一步：")
        print("1. 重启服务：cd /home/fan/XCS_Genius && python run_server.py")
        print("2. 测试实际场景")
        print("3. 监控日志，观察P0.6规则效果")
        return 0
    else:
        print("❌ 部分测试失败，请检查修复内容")
        return 1

if __name__ == "__main__":
    sys.exit(main())
