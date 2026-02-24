#!/bin/bash
# XCS_Genius 服务器启动脚本

# 颜色定义
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}  XCS_Genius 服务器启动${NC}"
echo -e "${BLUE}========================================${NC}"

# 进入项目目录
cd /home/fan/XCS_Genius

# 检查虚拟环境
if [ ! -d ".venv" ]; then
    echo -e "${RED}❌ 虚拟环境不存在！${NC}"
    echo -e "${YELLOW}请先运行: uv venv --python 3.10${NC}"
    exit 1
fi

# 激活虚拟环境
echo -e "${GREEN}✅ 激活虚拟环境...${NC}"
source .venv/bin/activate

# 检查依赖
echo -e "${GREEN}✅ 检查依赖...${NC}"
python -c "import fastapi, agentscope, rdkit" 2>/dev/null
if [ $? -ne 0 ]; then
    echo -e "${RED}❌ 依赖未安装！${NC}"
    echo -e "${YELLOW}正在安装依赖...${NC}"
    uv pip install -r requirements.txt
fi

# 显示配置信息
echo -e "\n${BLUE}服务器配置:${NC}"
echo -e "  Python: $(python --version)"
echo -e "  Host: 0.0.0.0"
echo -e "  Port: 8000"
echo -e "  API文档: http://localhost:8000/docs"

echo -e "\n${GREEN}🚀 启动服务器...${NC}"
echo -e "${YELLOW}按 CTRL+C 停止服务器${NC}\n"

# 启动服务器
python -m xcs_genius.server
