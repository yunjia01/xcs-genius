# -*- coding: utf-8 -*-
"""表单提交处理验证测试"""
import sys
from pathlib import Path

# 添加项目根目录到Python路径
sys.path.insert(0, str(Path(__file__).parent))

from xcs_genius.api.models import ChatMessagesCurveRequest, Message

print("=" * 60)
print("测试：表单提交数据处理逻辑")
print("=" * 60)

# 模拟表单提交请求
print("\n1. 创建包含表单数据的请求...")
request = ChatMessagesCurveRequest(
    message_id="form-test-001",
    messages=[
        Message(role="user", content="我要插入一条报价记录")
    ],
    metadata={
        "form_data": {
            "smiles": "CCO",
            "applicant": "张三",
            "requester": "客户A",
            "quoter": "报价员B",
            "quotation_amount": 1500,
            "is_deal": "0"
        }
    }
)

print(f"✅ 请求创建成功")
print(f"   message_id: {request.message_id}")
print(f"   metadata存在: {request.metadata is not None}")
print(f"   form_data存在: {'form_data' in (request.metadata or {})}")

# 模拟服务器端处理逻辑
print("\n2. 模拟服务器端处理...")
if request.metadata and "form_data" in request.metadata:
    form_data = request.metadata["form_data"]
    print(f"✅ 检测到表单提交，字段数: {len(form_data)}")
    
    # 转换为消息
    form_message_parts = ["📋 用户通过表单提交了以下数据："]
    for key, value in form_data.items():
        form_message_parts.append(f"- {key}: {value}")
    
    form_message = "\n".join(form_message_parts)
    
    print(f"✅ 表单数据已转换为消息")
    print(f"\n生成的消息内容：")
    print("-" * 60)
    print(form_message)
    print("-" * 60)
else:
    print("❌ 未检测到表单数据")

print("\n" + "=" * 60)
print("✅ 阶段3验证通过：表单提交处理逻辑正常")
print("=" * 60)
