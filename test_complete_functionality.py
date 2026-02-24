#!/usr/bin/env python3
"""完整功能测试脚本"""
import requests
import json
import time

BASE_URL = "http://localhost:8000"
TOKEN = "test-token-12345"

def test_query():
    """测试查询功能"""
    print("\n=== 测试查询功能 ===")
    
    payload = {
        "message_id": "test-query-001",
        "messages": [
            {
                "role": "user",
                "content": "查询数据库中的所有记录，限制显示2条"
            }
        ],
        "response_mode": "streaming",
        "context_link": ""
    }
    
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {TOKEN}"
    }
    
    print("发送查询请求...")
    response = requests.post(
        f"{BASE_URL}/chat_messages_curve",
        json=payload,
        headers=headers,
        stream=True,
        timeout=30
    )
    
    print(f"状态码: {response.status_code}")
    
    if response.status_code == 200:
        print("✅ API响应正常")
        print("接收流式数据（前10条）：")
        
        count = 0
        for line in response.iter_lines():
            if line:
                decoded = line.decode('utf-8')
                if decoded.startswith('data: '):
                    count += 1
                    data_json = decoded[6:]  # 去掉 'data: '
                    if data_json.strip() and count <= 10:
                        try:
                            data = json.loads(data_json)
                            if 'content' in data:
                                content = data['content'][:80]
                                print(f"  [{count}] {content}...")
                        except:
                            pass
                    
                    if count >= 10:
                        print(f"  ... (共收到{count}+条消息)")
                        break
        
        return True
    else:
        print(f"❌ API响应错误: {response.text}")
        return False

if __name__ == "__main__":
    print("=" * 60)
    print("XCS Genius 完整功能测试")
    print("=" * 60)
    
    # 等待服务器完全启动
    print("\n等待服务器启动...")
    time.sleep(2)
    
    # 测试健康检查
    print("\n1. 健康检查")
    try:
        resp = requests.get(f"{BASE_URL}/health", timeout=5)
        if resp.status_code == 200:
            print("✅ 服务器运行正常")
        else:
            print("❌ 服务器响应异常")
            exit(1)
    except Exception as e:
        print(f"❌ 无法连接服务器: {e}")
        exit(1)
    
    # 测试查询功能
    success = test_query()
    
    print("\n" + "=" * 60)
    if success:
        print("✅ 功能测试通过")
    else:
        print("❌ 功能测试失败")
    print("=" * 60)
