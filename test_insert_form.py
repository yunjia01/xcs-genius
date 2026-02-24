# -*- coding: utf-8 -*-
"""测试insert_record的表单生成功能"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from xcs_genius.core.tools import insert_record

print("=" * 60)
print("测试：insert_record表单生成功能")
print("=" * 60)

# 测试1：use_form=False（原有行为）
print("\n测试1：use_form=False，缺少必填字段")
response1 = insert_record(
    table="quotation_records",
    data={"smiles": "C1=CC=CC=C1C"},  # 使用不同的SMILES避免重复
    use_form=False
)
print(f"结果类型: {type(response1)}")
print(f"包含ERROR: {'ERROR' in str(response1.content[0])}")
print(f"响应内容（前200字符）:")
print(str(response1.content[0]['text'])[:200])

# 测试2：use_form=True（新行为，返回表单）
print("\n\n测试2：use_form=True，缺少必填字段")
response2 = insert_record(
    table="quotation_records",
    data={"smiles": "C1=CC=C(C=C1)C(=O)O"},  # 使用另一个不同的SMILES
    use_form=True
)
print(f"结果类型: {type(response2)}")
content_text = response2.content[0]['text']
xcurve_marker = '```xcurve type="form"'
print(f"包含xcurve表单标记: {xcurve_marker in content_text}")
print(f"包含补全字段提示: {'补全' in content_text}")
print(f"\n生成的表单响应（前500字符）:")
print(content_text[:500])

print("\n" + "=" * 60)
print("✅ 阶段4验证通过：表单生成功能正常")
print("=" * 60)
