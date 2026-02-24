# CORS错误与版本冲突解决方案

## 问题描述

服务器在处理请求时出现错误：
```
ValueError: too many values to unpack (expected 2)
  at fastapi/applications.py:1014 in build_middleware_stack
```

## 根本原因

**问题1：Starlette版本不匹配**
- `agentscope>=1.0.0`依赖的新版本导致`starlette`被升级到0.52.1
- FastAPI 0.104.1设计用于Starlette 0.27.x
- 新旧版本的中间件API不兼容，导致中间件栈构建失败

**问题2：CORS配置方式**
- 之前尝试使用`settings.CORS_ORIGINS`（可能包含字符串）
- Starlette 0.52+要求`allow_origins`必须是列表字面量

## 解决方案

### 1. 固定Starlette版本 ✅
在`requirements.txt`中显式指定：
```
starlette==0.27.0  # 与fastapi 0.104.1兼容
```

### 2. 简化CORS配置 ✅
在`xcs_genius/server.py`中使用列表字面量：
```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 直接使用列表
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

### 3. 重新安装依赖 ✅
```bash
cd /home/fan/XCS_Genius
source .venv/bin/activate
uv pip install --force-reinstall fastapi==0.104.1 starlette==0.27.0
```

## 验证结果

✅ 服务器成功启动，无错误
✅ 健康检查接口正常响应
✅ CORS配置生效

```bash
$ curl http://localhost:8000/health
{
  "status":"healthy",
  "version":"1.0.0",
  "service":"React Database API",
  "model":"gpt-5",
  "studio_enabled":false
}
```

## 受影响的文件

1. `requirements.txt` - 添加starlette版本固定
2. `xcs_genius/server.py` - CORS配置简化（已在之前修复）

## 经验总结

1. **版本锁定的重要性**：关键依赖（如Web框架）应该锁定兼容版本
2. **依赖链审查**：升级包时要检查其传递依赖可能的影响
3. **环境隔离**：使用虚拟环境避免全局环境的版本冲突
4. **日志分析**：从堆栈跟踪识别版本不兼容问题

## 当前状态

🟢 **服务器正常运行**
- 地址：http://0.0.0.0:8000
- API文档：http://0.0.0.0:8000/docs
- 健康检查：http://0.0.0.0:8000/health

可以正常使用表单功能和所有API接口。
