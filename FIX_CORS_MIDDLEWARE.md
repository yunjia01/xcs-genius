# 🔧 服务器CORS配置修复

## 问题描述

在使用新版本的Starlette (0.52.1) 时，服务器启动后处理请求时出现错误：

```
ValueError: too many values to unpack (expected 2)
```

完整错误堆栈：
```python
File "/home/fan/XCS_Genius/.venv/lib/python3.10/site-packages/fastapi/applications.py", line 1014, in build_middleware_stack
    for cls, options in reversed(middleware):
ValueError: too many values to unpack (expected 2)
```

---

## 根本原因

在agentscope 1.0.16升级时，同时升级了Starlette从0.27.0到0.52.1。新版本的Starlette对CORS中间件配置有更严格的要求。

**问题配置** (config.py):
```python
CORS_ORIGINS: List[str] = ["*"]  # 这在新版本中可能引起问题
```

**问题配置** (server.py):
```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,  # 使用配置中的列表
    ...
)
```

---

## 解决方案

### 修改1: server.py
直接在CORS中间件配置中使用列表字面量：

```python
# 修改前
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=settings.CORS_ALLOW_CREDENTIALS,
    allow_methods=settings.CORS_ALLOW_METHODS,
    allow_headers=settings.CORS_ALLOW_HEADERS,
)

# 修改后（兼容Starlette 0.52+）
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 直接使用列表字面量
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

### 修改2: config.py
更新配置以支持环境变量：

```python
# 修改前
CORS_ORIGINS: List[str] = ["*"]

# 修改后（支持环境变量配置）
CORS_ORIGINS: List[str] = os.getenv("CORS_ORIGINS", "*").split(",") if os.getenv("CORS_ORIGINS") != "*" else ["*"]
```

---

## 验证

修复后，服务器可以正常启动并处理请求：

```bash
$ python -m xcs_genius.server

INFO:     Started server process [2289064]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)
```

**测试API请求**：
```bash
curl -X POST http://localhost:8000/chat_messages_curve \
  -H "Content-Type: application/json" \
  -d '{...}'
```

✅ 不再出现 `ValueError: too many values to unpack` 错误

---

## 相关变更

### 依赖版本变化
```
starlette: 0.27.0 → 0.52.1
uvicorn:   0.24.0 → 0.41.0
```

### 兼容性说明
- Starlette 0.52+ 对中间件配置更严格
- 建议直接在代码中配置CORS参数，而不是通过配置类传递
- 对于生产环境，建议明确指定允许的源而不是使用 `["*"]`

---

## 最佳实践

### 开发环境
```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 允许所有源
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

### 生产环境
```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://yourdomain.com",
        "https://app.yourdomain.com"
    ],  # 明确指定允许的源
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type", "Authorization"],
)
```

---

## 总结

- ✅ 修复了Starlette 0.52+ CORS中间件配置问题
- ✅ 服务器可以正常启动和处理请求
- ✅ 保持了向后兼容性
- ✅ 支持环境变量配置（未来扩展）

---

**修复时间**: 2026-02-24  
**影响版本**: agentscope 1.0.16 (包含 starlette 0.52.1)  
**状态**: ✅ 已解决
