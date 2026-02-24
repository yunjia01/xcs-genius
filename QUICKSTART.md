# 🚀 XCS Genius 快速使用指南

## ⚠️ 重要：正确的启动方式

### ❌ 错误的启动方式
```bash
# 不要在 xcs_genius/ 目录内运行
cd xcs_genius/
python server.py  # ❌ 会报错 ModuleNotFoundError
```

### ✅ 正确的启动方式

#### 方式1：使用启动脚本（推荐）
```bash
cd /home/fan/XCS_Genius
./scripts/start.sh
```

#### 方式2：使用run_server.py
```bash
cd /home/fan/XCS_Genius
python run_server.py
```

#### 方式3：使用Python模块方式
```bash
cd /home/fan/XCS_Genius
python -m xcs_genius.server
```

---

## 📂 项目目录结构

```
XCS_Genius/                    ← 必须在这里运行！
├── run_server.py             ← 启动脚本
├── scripts/
│   └── start.sh              ← 启动脚本
├── xcs_genius/               ← 包目录
│   ├── server.py             ← 不要直接运行这个
│   ├── core/
│   ├── agent/
│   └── api/
└── ...
```

---

## 🔧 常见问题

### Q1: ModuleNotFoundError: No module named 'xcs_genius'

**原因**: 在错误的目录运行服务器

**解决**:
```bash
# 1. 返回项目根目录
cd /home/fan/XCS_Genius

# 2. 使用正确的启动方式
python run_server.py
```

### Q2: 为什么不能直接运行 server.py？

**原因**: Python包导入机制

当你在 `xcs_genius/` 内运行 `python server.py` 时：
- Python的工作目录是 `xcs_genius/`
- `from xcs_genius.config import ...` 无法找到 `xcs_genius` 包

正确做法是从项目根目录运行，这样Python可以找到 `xcs_genius/` 包。

---

## 📝 快速启动步骤

### 首次使用

```bash
# 1. 进入项目目录
cd /home/fan/XCS_Genius

# 2. 创建虚拟环境（如果还没有）
python3 -m venv venv
source venv/bin/activate

# 3. 安装依赖
pip install -r requirements.txt

# 4. 配置环境变量
cp .env.example .env
nano .env  # 编辑配置

# 5. 启动服务器
python run_server.py
```

### 日常使用

```bash
# 1. 进入项目目录
cd /home/fan/XCS_Genius

# 2. 激活虚拟环境
source venv/bin/activate

# 3. 启动服务器
python run_server.py
```

---

## 🎯 启动验证

服务器启动成功后，您应该看到：

```
INFO:     Started server process [xxxxx]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)
```

测试：
```bash
curl http://localhost:8000/health
```

---

## 📚 更多文档

- **完整说明**: [README.md](README.md)
- **部署指南**: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)
- **安全审计**: [SECURITY_AUDIT_REPORT.md](SECURITY_AUDIT_REPORT.md)

---

## 💡 提示

1. **始终从项目根目录运行**
2. **使用提供的启动脚本**
3. **确保虚拟环境已激活**
4. **检查.env配置正确**

---

祝使用愉快！ 🎉
