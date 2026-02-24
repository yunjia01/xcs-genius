# 🎉 XCS_Genius 服务器启动成功！

## ✅ 问题已修复

**原始错误**:
```
ERROR: Error loading ASGI app. Could not import module "server".
```

**修复方案**:
修改了 `xcs_genius/server.py` 第670行的uvicorn启动配置：
- ❌ 错误: `"server:app"`
- ✅ 正确: `"xcs_genius.server:app"`

---

## 🚀 启动服务器的3种方式

### 方式1：使用启动脚本（推荐）
```bash
cd /home/fan/XCS_Genius
./start_server.sh
```

**优点**：
- 🎨 彩色输出，美观易读
- ✅ 自动检查虚拟环境
- ✅ 自动检查依赖
- ✅ 显示配置信息

---

### 方式2：使用python -m命令
```bash
cd /home/fan/XCS_Genius
source .venv/bin/activate
python -m xcs_genius.server
```

**优点**：
- 简单直接
- 使用server.py中的配置

---

### 方式3：使用uvicorn命令（开发模式）
```bash
cd /home/fan/XCS_Genius
source .venv/bin/activate
uvicorn xcs_genius.server:app --host 0.0.0.0 --port 8000 --reload
```

**优点**：
- 🔄 热重载（修改代码自动重启）
- 适合开发调试

---

## 📊 服务器信息

启动成功后，你会看到：

```
INFO:     Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)
```

### 访问地址

| 服务 | URL | 说明 |
|------|-----|------|
| 主页 | http://localhost:8000 | API信息 |
| API文档 | http://localhost:8000/docs | Swagger UI |
| 健康检查 | http://localhost:8000/health | 服务状态 |
| 对话接口 | POST http://localhost:8000/chat_messages_curve | 主要接口 |

---

## ⚠️ 启动时的警告说明

你可能会看到这些警告（**可以忽略**）：

### 1. RuntimeWarning
```
RuntimeWarning: 'xcs_genius.server' found in sys.modules...
```
**说明**: Python模块加载顺序警告，不影响功能

### 2. DeprecationWarning - websockets
```
DeprecationWarning: websockets.legacy is deprecated
```
**说明**: websockets库版本警告，agentscope依赖导致，不影响功能

### 3. DeprecationWarning - WebSocketServerProtocol
```
DeprecationWarning: websockets.server.WebSocketServerProtocol is deprecated
```
**说明**: uvicorn websocket实现警告，不影响功能

---

## 🔧 停止服务器

在运行的终端中按 `CTRL+C`

---

## 🧪 测试服务器

### 1. 测试健康检查
```bash
curl http://localhost:8000/health
```

预期输出：
```json
{
  "status": "healthy",
  "version": "1.0.0",
  "service": "React Database API",
  "model": "gpt-4-1106-preview",
  "studio_enabled": false
}
```

### 2. 测试对话接口
```bash
curl -X POST http://localhost:8000/chat_messages_curve \
  -H "Content-Type: application/json" \
  -d '{
    "message_id": "test-001",
    "messages": [
      {"role": "user", "content": "查询所有报价记录"}
    ],
    "response_mode": "streaming"
  }'
```

### 3. 查看API文档
在浏览器中打开: http://localhost:8000/docs

---

## 📝 日志说明

启动成功时会看到：

```
2026-02-24 14:50:24,683 - xcs_genius.core.tools - INFO - [DB_INIT] 数据库初始化完成（WAL模式已启用，索引已创建）
2026-02-24 14:50:24,685 - xcs_genius.core.tools - INFO - [POOL] 连接池初始化完成（大小: 5）
INFO:     Started server process [2287589]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)
```

关键信息：
- ✅ 数据库初始化完成
- ✅ 连接池初始化（5个连接）
- ✅ 服务器进程已启动
- ✅ 应用启动完成
- ✅ 监听在0.0.0.0:8000

---

## 🐛 常见问题

### Q: 端口被占用
```
ERROR: [Errno 48] Address already in use
```

**解决方案**：
```bash
# 查找占用8000端口的进程
lsof -i :8000

# 杀死进程
kill -9 <PID>

# 或者使用其他端口
uvicorn xcs_genius.server:app --host 0.0.0.0 --port 8001
```

### Q: 虚拟环境未激活
```
ModuleNotFoundError: No module named 'fastapi'
```

**解决方案**：
```bash
source .venv/bin/activate
```

### Q: 依赖缺失
```
ImportError: cannot import name 'xxx'
```

**解决方案**：
```bash
uv pip install -r requirements.txt
```

---

## 🎯 下一步

服务器已启动，你现在可以：

1. **测试表单功能**
   ```bash
   python test_form_e2e.py
   ```

2. **查看API文档**
   浏览器访问: http://localhost:8000/docs

3. **前端对接**
   使用API接口 `/chat_messages_curve` 进行对话

4. **开发新功能**
   修改代码后，服务器会自动重载（如果使用 `--reload` 模式）

---

## 📚 相关文档

- [环境配置完成](./ENV_SETUP_COMPLETE.md)
- [UV使用指南](./UV_SETUP_GUIDE.md)
- [表单实施报告](./FORM_IMPLEMENTATION_REPORT.md)
- [项目README](./README.md)

---

**🎉 服务器已正常运行，开始开发吧！**
