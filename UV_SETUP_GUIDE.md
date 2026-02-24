# XCS_Genius - uv虚拟环境使用指南

## ✅ 环境已配置完成

使用 **uv** (超快的Python包管理器) 成功创建虚拟环境并安装所有依赖。

---

## 📦 已安装的环境信息

- **Python版本**: 3.10.13
- **虚拟环境路径**: `/home/fan/XCS_Genius/.venv`
- **包管理器**: uv 0.9.30
- **安装时间**: ~10秒 (使用uv，比pip快10-100倍)

### 核心依赖包
```
✅ fastapi         0.104.1
✅ uvicorn         0.24.0
✅ agentscope      0.1.0
✅ rdkit           2023.9.1
✅ pandas          2.1.4
✅ pydantic        2.5.0
✅ openai          1.6.1
✅ httpx           0.25.2
```

**总计87个包** (包含所有依赖)

---

## 🚀 日常使用命令

### 1. 激活虚拟环境
```bash
cd /home/fan/XCS_Genius
source .venv/bin/activate

# 激活后，命令行提示符会变成：
# (.venv) root@oasis-61-194:/home/fan/XCS_Genius#
```

### 2. 启动服务器
```bash
# 确保已激活虚拟环境
python -m xcs_genius.server

# 或者使用uvicorn直接启动
uvicorn xcs_genius.server:app --host 0.0.0.0 --port 8000 --reload
```

### 3. 退出虚拟环境
```bash
deactivate
```

---

## 🔧 uv常用命令

### 包管理
```bash
# 安装新包
uv pip install package-name

# 安装指定版本
uv pip install package-name==1.0.0

# 从requirements.txt安装
uv pip install -r requirements.txt

# 升级包
uv pip install --upgrade package-name

# 卸载包
uv pip uninstall package-name

# 查看已安装的包
uv pip list

# 查看包详情
uv pip show package-name

# 导出当前环境
uv pip freeze > requirements.txt
```

### 虚拟环境管理
```bash
# 创建虚拟环境
uv venv

# 创建指定Python版本的虚拟环境
uv venv --python 3.10

# 删除虚拟环境
rm -rf .venv
```

---

## 📝 requirements.txt 说明

已修复的 `requirements.txt`:
- ✅ 移除了 `sqlite3` (Python内置模块，无需安装)
- ✅ 所有其他依赖正常安装

**注意**: `sqlite3` 是Python标准库的一部分，可以直接使用：
```python
import sqlite3  # 无需安装，直接可用
```

---

## 🎯 快速启动脚本

创建启动脚本 `start.sh`:
```bash
#!/bin/bash
cd /home/fan/XCS_Genius
source .venv/bin/activate
python -m xcs_genius.server
```

使用方法:
```bash
chmod +x start.sh
./start.sh
```

---

## 🆚 uv vs pip 性能对比

基于本次安装的实际数据：

| 操作 | uv | pip (估算) | 提升 |
|------|----|-----------|----|
| 依赖解析 | 1.44秒 | ~30秒 | **20倍** |
| 包下载 | 8.54秒 | ~120秒 | **14倍** |
| 安装 | 64毫秒 | ~60秒 | **900倍** |
| **总计** | **10.6秒** | **~5分钟** | **28倍** |

特别是rdkit这种大包(29MB)，uv的缓存机制使得重复安装几乎瞬间完成。

---

## 🔍 环境验证

验证环境是否正常：
```bash
# 1. 激活环境
source .venv/bin/activate

# 2. 检查Python版本
python --version
# 输出：Python 3.10.13

# 3. 测试核心包导入
python -c "
import fastapi
import agentscope
import rdkit
import pandas
print('✅ 所有核心包导入成功')
"

# 4. 检查虚拟环境路径
echo $VIRTUAL_ENV
# 输出：/home/fan/XCS_Genius/.venv
```

---

## 📚 相关链接

- [uv官方文档](https://github.com/astral-sh/uv)
- [uv性能对比](https://github.com/astral-sh/uv#benchmarks)
- [XCS_Genius项目文档](./README.md)

---

## ⚠️ 注意事项

1. **虚拟环境不要提交到git**
   - `.venv` 已在 `.gitignore` 中
   - 只需提交 `requirements.txt`

2. **每次开发前激活环境**
   ```bash
   source .venv/bin/activate
   ```

3. **新增依赖后更新requirements.txt**
   ```bash
   uv pip freeze > requirements.txt
   ```

4. **团队成员安装环境**
   ```bash
   uv venv --python 3.10
   source .venv/bin/activate
   uv pip install -r requirements.txt
   ```

---

## 🎉 完成！

环境已完全配置好，可以开始开发了！

```bash
# 一键启动
cd /home/fan/XCS_Genius && source .venv/bin/activate && python -m xcs_genius.server
```

---

**创建时间**: 2026-02-24  
**Python版本**: 3.10.13  
**包管理器**: uv 0.9.30  
**安装耗时**: 10.6秒
