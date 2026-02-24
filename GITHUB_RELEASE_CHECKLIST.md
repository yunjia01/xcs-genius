# 🚀 GitHub 发布清单

## 📋 发布前准备 (务必完成！)

### ✅ 第1步：安全检查（必须！）

\`\`\`bash
cd /home/fan/xcurve-agent/XCS_Genius

# 1. 检查API keys
echo "检查API keys..."
grep -r "sk-" . --include="*.py" || echo "✅ 无硬编码API keys"

# 2. 检查敏感配置
echo "检查敏感配置..."
grep -r "DASHSCOPE_API_KEY" . --include="*.py" || echo "✅ 无硬编码DashScope keys"

# 3. 确认.env未被包含
echo "检查.env文件..."
if [ -f ".env" ]; then
    echo "⚠️  发现.env文件，确保它在.gitignore中"
    grep "^\.env$" .gitignore && echo "✅ .env已在.gitignore中"
fi

# 4. 检查数据库文件
echo "检查数据库文件..."
find . -name "*.db" | grep -v data/ && echo "⚠️  发现数据库文件" || echo "✅ 无遗留数据库文件"

# 5. 检查日志文件
echo "检查日志文件..."
find . -name "*.log" | grep -v logs/ && echo "⚠️  发现日志文件" || echo "✅ 无遗留日志文件"
\`\`\`

### ✅ 第2步：更新占位符

编辑以下文件，替换占位符：

**README.md**:
\`\`\`bash
# 替换所有 "your-org" 为实际组织名
sed -i 's/your-org/YOUR_GITHUB_ORG/g' README.md

# 或手动编辑：
nano README.md
# 搜索并替换：
#  - https://github.com/your-org/XCS_Genius
#  - your-org/xcs-genius:latest
\`\`\`

**PROJECT_REFACTOR_REPORT.md**:
\`\`\`bash
# 同样替换占位符
sed -i 's/your-org/YOUR_GITHUB_ORG/g' PROJECT_REFACTOR_REPORT.md
\`\`\`

### ✅ 第3步：初始化Git

\`\`\`bash
cd /home/fan/xcurve-agent/XCS_Genius

# 1. 初始化仓库
git init

# 2. 添加所有文件
git add .

# 3. 查看将要提交的文件
git status

# 4. 确认没有敏感文件（应该都被.gitignore忽略了）
git status | grep -E "\.env$|\.db$|\.log$" && echo "⚠️  检测到敏感文件！" || echo "✅ 安全检查通过"

# 5. 第一次提交
git commit -m "Initial commit: XCS Genius v1.0.0

Features:
- LLM-powered chemical molecule database management
- SMILES data protection with tokenization
- Multi-field file attachment support
- Dual-channel output architecture
- CDXML and Excel batch import
- Two-phase confirmation for safe operations
"
\`\`\`

---

## 🌐 创建GitHub仓库

### 选项A：通过GitHub网页

1. 访问 https://github.com/new
2. 填写：
   - **Repository name**: `XCS_Genius`
   - **Description**: `eXtreme Curve System Genius - An intelligent chemical molecule database management system powered by LLM`
   - **Visibility**: Public 或 Private
   - ⚠️ **不要**勾选 "Initialize this repository with a README"
   - ⚠️ **不要**添加 .gitignore 或 LICENSE（已有）
3. 点击 "Create repository"

### 选项B：通过GitHub CLI

\`\`\`bash
# 如果安装了gh CLI
gh repo create XCS_Genius --public --description "eXtreme Curve System Genius - An intelligent chemical molecule database management system powered by LLM" --source=. --remote=origin --push
\`\`\`

---

## 📤 推送到GitHub

\`\`\`bash
# 1. 添加远程仓库
git remote add origin https://github.com/YOUR_GITHUB_ORG/XCS_Genius.git

# 或使用SSH（推荐）
# git remote add origin git@github.com:YOUR_GITHUB_ORG/XCS_Genius.git

# 2. 设置主分支
git branch -M main

# 3. 推送代码
git push -u origin main

# 4. 创建第一个Release标签
git tag -a v1.0.0 -m "XCS Genius v1.0.0 - Initial Release

New Features:
- LLM-powered database agent with natural language interface
- SMILES data protection system with tokenization
- Multi-field file attachment management (4 file types)
- Dual-channel output (frontend + LLM separate streams)
- Chemical structure similarity search (Tanimoto)
- CDXML structure file import
- Excel batch operations
- Two-phase confirmation for updates/deletes
- NFS-based shared file storage
- Smart file archiving and UUID handling
"

# 5. 推送标签
git push origin v1.0.0
\`\`\`

---

## 🎨 配置GitHub仓库

### 1. 添加Topics

在GitHub仓库页面，点击 "Add topics"，添加：
- `python`
- `fastapi`
- `llm`
- `chemistry`
- `smiles`
- `rdkit`
- `database`
- `agent`
- `ai`

### 2. 设置Description

\`\`\`
eXtreme Curve System Genius - An intelligent chemical molecule database management system powered by LLM
\`\`\`

### 3. 设置Website (可选)

如果有部署的在线演示，添加URL

### 4. 添加Repository Social Preview Image (可选)

创建一个漂亮的社交媒体预览图 (1280x640px)

---

## 📝 创建GitHub Release

1. 访问: `https://github.com/YOUR_ORG/XCS_Genius/releases/new`
2. 选择标签: `v1.0.0`
3. Release标题: `XCS Genius v1.0.0 - Initial Release`
4. 描述（使用Markdown）：

\`\`\`markdown
## 🎉 XCS Genius v1.0.0 - Initial Release

### ✨ What's New

XCS Genius is an intelligent chemical molecule database management system powered by LLM, providing natural language interaction for database operations.

### 🚀 Key Features

#### Core Capabilities
- 🤖 **LLM-Powered Agent**: Natural language database operations
- 🔬 **SMILES Support**: Full chemical structure query and validation
- 📊 **Data Visualization**: Molecular structure rendering
- 🔒 **Data Protection**: Advanced SMILES tokenization
- 📎 **File Management**: Multi-field attachments with NFS support
- 🔄 **Dual-Channel Output**: Separate streams for LLM and frontend

#### Advanced Features
- Fuzzy similarity search (Tanimoto with Morgan fingerprints)
- CDXML file import
- Excel batch operations
- Two-phase confirmation
- Session-based file isolation
- Smart file archiving

### 📦 Installation

\`\`\`bash
# Clone repository
git clone https://github.com/YOUR_ORG/XCS_Genius.git
cd XCS_Genius

# Quick start
./quickstart.sh
\`\`\`

### 📚 Documentation

- [README](https://github.com/YOUR_ORG/XCS_Genius#readme)
- [Deployment Guide](docs/DEPLOYMENT.md)
- [Project Refactor Report](PROJECT_REFACTOR_REPORT.md)

### 🐛 Known Issues

None at this time.

### 📝 Changelog

Initial release with full feature set.

---

**Full Changelog**: https://github.com/YOUR_ORG/XCS_Genius/commits/v1.0.0
\`\`\`

5. 点击 "Publish release"

---

## 🔧 后续配置

### 1. GitHub Actions (CI/CD)

创建 `.github/workflows/python-tests.yml`:

\`\`\`yaml
name: Python Tests

on: [push, pull_request]

jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        python-version: [3.8, 3.9, '3.10', 3.11]
    
    steps:
    - uses: actions/checkout@v3
    - name: Set up Python
      uses: actions/setup-python@v4
      with:
        python-version: \${{ matrix.python-version }}
    - name: Install dependencies
      run: |
        pip install -r requirements.txt
        pip install pytest pytest-cov
    - name: Run tests
      run: pytest tests/
\`\`\`

### 2. Issue Templates

创建 `.github/ISSUE_TEMPLATE/bug_report.md` 和 `feature_request.md`

### 3. Pull Request Template

创建 `.github/pull_request_template.md`

### 4. Contributing Guide

创建 `CONTRIBUTING.md`

---

## 📊 验证清单

### 发布后检查

- [ ] README显示正常
- [ ] LICENSE可见
- [ ] Topics已添加
- [ ] Release创建成功
- [ ] 代码可克隆
- [ ] quickstart.sh可执行
- [ ] 没有敏感信息泄露
- [ ] 所有链接正确（替换了YOUR_ORG）

### 功能测试

\`\`\`bash
# 在新环境中测试
cd /tmp
git clone https://github.com/YOUR_ORG/XCS_Genius.git
cd XCS_Genius
./quickstart.sh
# 按照提示配置.env
python -m xcs_genius.server
\`\`\`

---

## 📣 宣传和推广

### 1. 社交媒体

分享到：
- Twitter/X
- LinkedIn
- Reddit (r/Python, r/MachineLearning)

### 2. 社区

提交到：
- Awesome Lists (Awesome Python, Awesome LLM)
- Product Hunt
- Hacker News

### 3. 博客文章

撰写介绍文章：
- 技术博客
- Medium
- Dev.to

---

## ⚠️ 重要提醒

### 绝对禁止提交的内容

- ❌ `.env` 文件（包含真实API keys）
- ❌ 数据库文件（`.db`, `.sqlite`）
- ❌ 日志文件（`.log`）
- ❌ 私有配置
- ❌ NFS挂载路径下的文件

### 必须检查的配置

- ✅ `.gitignore` 完整
- ✅ `.env.example` 仅包含示例值
- ✅ README中所有链接有效
- ✅ LICENSE信息正确

---

## 🎉 完成！

恭喜！您的项目已准备好发布到GitHub！

**下一步**:
1. 按照本清单执行所有步骤
2. 推送到GitHub
3. 创建Release
4. 分享项目

祝项目成功！ 🚀

---

**需要帮助？**
- 查看 [GitHub文档](https://docs.github.com)
- 提交Issue到本项目
