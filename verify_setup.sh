#!/bin/bash
# 服务器启动验证脚本

echo "========================================="
echo "  XCS_Genius 服务器启动验证"
echo "========================================="

# 颜色
GREEN='\033[0;32m'
RED='\033[0;31m'
NC='\033[0m'

cd /home/fan/XCS_Genius
source .venv/bin/activate

# 1. 检查环境
echo -e "\n1️⃣ 检查Python环境..."
python --version
if [ $? -eq 0 ]; then
    echo -e "${GREEN}✅ Python环境正常${NC}"
else
    echo -e "${RED}❌ Python环境异常${NC}"
    exit 1
fi

# 2. 检查依赖
echo -e "\n2️⃣ 检查核心依赖..."
python -c "import fastapi, agentscope, rdkit, pandas, numpy; print('✅ 核心依赖正常')" 2>/dev/null
if [ $? -eq 0 ]; then
    echo -e "${GREEN}✅ 依赖检查通过${NC}"
else
    echo -e "${RED}❌ 依赖缺失${NC}"
    exit 1
fi

# 3. 检查服务器模块
echo -e "\n3️⃣ 检查服务器模块..."
python -c "from xcs_genius.server import app; print('✅ 服务器模块正常')" 2>&1 | grep "✅"
if [ $? -eq 0 ]; then
    echo -e "${GREEN}✅ 服务器模块正常${NC}"
else
    echo -e "${RED}❌ 服务器模块异常${NC}"
    exit 1
fi

# 4. 检查端口
echo -e "\n4️⃣ 检查8000端口..."
lsof -i :8000 > /dev/null 2>&1
if [ $? -eq 0 ]; then
    echo -e "${RED}⚠️  端口8000已被占用${NC}"
    echo "请先停止占用的进程或使用其他端口"
else
    echo -e "${GREEN}✅ 端口8000可用${NC}"
fi

echo -e "\n========================================="
echo -e "${GREEN}✅ 所有检查通过，可以启动服务器！${NC}"
echo "========================================="
echo ""
echo "启动命令："
echo "  ./start_server.sh"
echo "或"
echo "  python -m xcs_genius.server"
