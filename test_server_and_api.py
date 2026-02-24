#!/usr/bin/env python3
"""测试服务器启动和API功能"""
import time
import requests
import json

print("=" * 80)
print("🔍 服务器和API测试")
print("=" * 80)

# 等待服务器启动
print("\n等待服务器启动...")
time.sleep(4)

BASE_URL = "http://localhost:8000"

# ==================== 第4步：服务器和API ====================
print("\n【第4步】服务器启动和API端点测试")
print("-" * 80)

# 4.1 健康检查
print("\n4.1 健康检查端点:")
try:
    resp = requests.get(f"{BASE_URL}/health", timeout=5)
    if resp.status_code == 200:
        data = resp.json()
        print(f"✓ 健康检查成功")
        print(f"  状态: {data.get('status')}")
        print(f"  版本: {data.get('version')}")
        print(f"  模型: {data.get('model')}")
    else:
        print(f"✗ 健康检查失败: {resp.status_code}")
except Exception as e:
    print(f"✗ 健康检查异常: {e}")

# 4.2 根端点
print("\n4.2 根端点:")
try:
    resp = requests.get(f"{BASE_URL}/", timeout=5)
    if resp.status_code == 200:
        data = resp.json()
        print(f"✓ 根端点响应正常")
        print(f"  名称: {data.get('name')}")
        print(f"  状态: {data.get('status')}")
    else:
        print(f"✗ 根端点失败: {resp.status_code}")
except Exception as e:
    print(f"✗ 根端点异常: {e}")

# 4.3 API文档
print("\n4.3 API文档端点:")
try:
    resp = requests.get(f"{BASE_URL}/docs", timeout=5)
    if resp.status_code == 200:
        print(f"✓ API文档可访问")
    else:
        print(f"✗ API文档失败: {resp.status_code}")
except Exception as e:
    print(f"✗ API文档异常: {e}")

# 4.4 主API端点测试（简单查询）
print("\n4.4 主API端点测试:")
try:
    payload = {
        "message_id": "deep-test-001",
        "messages": [{"role": "user", "content": "你好"}],
        "response_mode": "streaming",
        "context_link": ""
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": "Bearer test-token-12345"
    }
    
    resp = requests.post(
        f"{BASE_URL}/chat_messages_curve",
        json=payload,
        headers=headers,
        stream=True,
        timeout=10
    )
    
    if resp.status_code == 200:
        print(f"✓ 主API端点响应正常（状态码200）")
        # 读取前几条消息
        count = 0
        for line in resp.iter_lines():
            if line and count < 3:
                count += 1
        print(f"✓ 接收到流式数据（至少{count}条消息）")
    else:
        print(f"✗ 主API端点失败: {resp.status_code}")
except Exception as e:
    print(f"✗ 主API端点异常: {e}")

print("\n" + "=" * 80)
print("✅ 服务器和API测试完成")
print("=" * 80)
