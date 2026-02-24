# XCS Genius 部署指南

## 📋 部署前检查

### 系统要求

- **操作系统**: Linux (推荐 Ubuntu 20.04+) / macOS / Windows
- **Python**: 3.8 或更高版本
- **内存**: 最小 2GB，推荐 4GB+
- **磁盘**: 最小 5GB 可用空间
- **网络**: 可访问 OpenAI API 或兼容服务

### 必需服务

- ✅ Python 3.8+
- ✅ pip (Python包管理器)
- ✅ OpenAI-compatible API access
- ⚠️ NFS mount (可选，用于文件共享)

---

## 🚀 部署方式

### 方式1: 单机部署（推荐用于测试）

#### 1.1 克隆项目

\`\`\`bash
git clone https://github.com/your-org/XCS_Genius.git
cd XCS_Genius
\`\`\`

#### 1.2 创建虚拟环境

\`\`\`bash
python3 -m venv venv
source venv/bin/activate  # Windows: venv\\Scripts\\activate
\`\`\`

#### 1.3 安装依赖

\`\`\`bash
pip install --upgrade pip
pip install -r requirements.txt
\`\`\`

#### 1.4 配置环境变量

\`\`\`bash
cp .env.example .env
nano .env  # 或使用其他编辑器
\`\`\`

**最小配置**:
\`\`\`env
OPENAI_API_KEY=sk-your-key-here
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL_NAME=gpt-4
\`\`\`

#### 1.5 创建必要目录

\`\`\`bash
mkdir -p data logs
\`\`\`

#### 1.6 启动服务

\`\`\`bash
# 方式A: 直接启动
python -m xcs_genius.server

# 方式B: 使用脚本
./scripts/start.sh

# 方式C: 使用nohup后台运行
nohup python -m xcs_genius.server > logs/server.log 2>&1 &
\`\`\`

#### 1.7 验证服务

\`\`\`bash
# 检查服务状态
curl http://localhost:8000/health

# 测试API
curl -X POST http://localhost:8000/api/chat/xcurve \\
  -H "Content-Type: application/json" \\
  -d '{
    "messages": [{"role": "user", "content": "你好"}],
    "context_link": "/data"
  }'
\`\`\`

---

### 方式2: 前后端分离部署

#### 架构

\`\`\`
┌────────────┐         ┌────────────┐         ┌──────────────┐
│  Frontend  │ ◄─────► │   Gateway  │ ◄─────► │ XCS Genius   │
│  (XCurve)  │  HTTP   │ (Nginx)    │  HTTP   │  Backend     │
│  :3000     │         │  :9092     │         │  :8000       │
└────────────┘         └────────────┘         └──────────────┘
                              │
                              ↓
                       ┌──────────────┐
                       │  NFS Share   │
                       │ /opt/nfs-... │
                       └──────────────┘
\`\`\`

#### 2.1 后端服务器部署

**服务器A (YOUR_BACKEND_IP:8000)**

\`\`\`bash
# 1. 克隆项目
git clone https://github.com/your-org/XCS_Genius.git
cd XCS_Genius

# 2. 配置环境
cp .env.example .env
nano .env
\`\`\`

**关键配置**:
\`\`\`env
API_HOST=0.0.0.0
API_PORT=8000
BACKEND_URL=http://YOUR_BACKEND_IP:8000
\`\`\`

\`\`\`bash
# 3. 安装依赖
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 4. 挂载NFS
sudo mount -t nfs YOUR_NFS_IP:/nfs-share /opt/nfs-share

# 5. 启动服务
nohup python -m xcs_genius.server > logs/server.log 2>&1 &
\`\`\`

#### 2.2 Gateway配置

**服务器B (YOUR_GATEWAY_IP:9092)**

Nginx配置示例:
\`\`\`nginx
upstream xcs_genius_backend {
    server YOUR_BACKEND_IP:8000;
}

server {
    listen 9092;
    server_name _;
    
    # API路由
    location /api/ {
        proxy_pass http://xcs_genius_backend;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        
        # SSE支持
        proxy_buffering off;
        proxy_cache off;
        proxy_read_timeout 3600s;
        proxy_send_timeout 3600s;
    }
    
    # 文件上传
    location /api/upload {
        client_max_body_size 100M;
        proxy_pass http://xcs_genius_backend;
    }
}
\`\`\`

#### 2.3 NFS配置

**NFS服务器 (YOUR_NFS_IP)**

\`\`\`bash
# 1. 安装NFS服务
sudo apt install nfs-kernel-server

# 2. 创建共享目录
sudo mkdir -p /nfs-share/projects
sudo mkdir -p /nfs-share/attachments
sudo chown -R nobody:nogroup /nfs-share
sudo chmod -R 777 /nfs-share

# 3. 配置导出
sudo nano /etc/exports
\`\`\`

添加:
\`\`\`
/nfs-share YOUR_NETWORK/24(rw,sync,no_subtree_check,no_root_squash)
\`\`\`

\`\`\`bash
# 4. 应用配置
sudo exportfs -ra
sudo systemctl restart nfs-kernel-server
\`\`\`

**客户端挂载 (后端服务器)**

\`\`\`bash
# 1. 安装NFS客户端
sudo apt install nfs-common

# 2. 创建挂载点
sudo mkdir -p /opt/nfs-share

# 3. 挂载
sudo mount -t nfs YOUR_NFS_IP:/nfs-share /opt/nfs-share

# 4. 自动挂载 (添加到/etc/fstab)
echo "YOUR_NFS_IP:/nfs-share /opt/nfs-share nfs defaults 0 0" | sudo tee -a /etc/fstab
\`\`\`

---

### 方式3: Docker部署 (Coming Soon)

\`\`\`bash
# 使用Docker Compose
docker-compose up -d
\`\`\`

---

## 🔒 安全配置

### 1. API Token保护

\`\`\`env
API_TOKENS=secure-token-1,secure-token-2
\`\`\`

### 2. HTTPS配置

使用Nginx SSL:
\`\`\`nginx
server {
    listen 443 ssl;
    ssl_certificate /etc/ssl/certs/your-cert.pem;
    ssl_certificate_key /etc/ssl/private/your-key.pem;
    
    location / {
        proxy_pass http://localhost:8000;
    }
}
\`\`\`

### 3. 防火墙设置

\`\`\`bash
# UFW示例
sudo ufw allow 8000/tcp
sudo ufw allow from YOUR_NETWORK/24 to any port 2049  # NFS
\`\`\`

---

## 📊 监控和日志

### 日志位置

- **应用日志**: `logs/xcs_genius.log`
- **数据库日志**: `logs/database_operations.log`
- **系统日志**: `systemd journal` (如果使用systemd)

### 日志查看

\`\`\`bash
# 实时查看
tail -f logs/xcs_genius.log

# 搜索错误
grep ERROR logs/xcs_genius.log

# 查看最近100行
tail -100 logs/xcs_genius.log
\`\`\`

### Systemd服务配置

创建 `/etc/systemd/system/xcs-genius.service`:

\`\`\`ini
[Unit]
Description=XCS Genius Service
After=network.target

[Service]
Type=simple
User=your-user
WorkingDirectory=/path/to/XCS_Genius
Environment="PATH=/path/to/XCS_Genius/venv/bin"
ExecStart=/path/to/XCS_Genius/venv/bin/python -m xcs_genius.server
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
\`\`\`

启用服务:
\`\`\`bash
sudo systemctl daemon-reload
sudo systemctl enable xcs-genius
sudo systemctl start xcs-genius
sudo systemctl status xcs-genius
\`\`\`

---

## 🔧 性能优化

### 1. 数据库优化

\`\`\`python
# config.py
DB_POOL_SIZE=10  # 增加连接池大小
\`\`\`

### 2. 日志级别

\`\`\`env
LOG_LEVEL=WARNING  # 生产环境降低日志级别
\`\`\`

### 3. Worker进程

\`\`\`bash
# 使用Gunicorn (多worker)
pip install gunicorn
gunicorn xcs_genius.server:app -w 4 -k uvicorn.workers.UvicornWorker
\`\`\`

---

## 🐛 故障排查

### 问题1: 服务无法启动

**检查**:
\`\`\`bash
# 检查端口占用
sudo lsof -i :8000

# 检查环境变量
cat .env | grep OPENAI

# 查看错误日志
tail -50 logs/xcs_genius.log
\`\`\`

### 问题2: 文件未找到

**检查**:
\`\`\`bash
# 检查NFS挂载
df -h | grep nfs
mount | grep nfs

# 检查权限
ls -la /opt/nfs-share

# 手动挂载
sudo mount -t nfs YOUR_NFS_IP:/nfs-share /opt/nfs-share
\`\`\`

### 问题3: API连接超时

**检查**:
\`\`\`bash
# 测试网络
curl -I $OPENAI_BASE_URL

# 检查代理设置
echo $HTTP_PROXY
echo $HTTPS_PROXY
\`\`\`

---

## 📈 扩展部署

### 负载均衡

使用Nginx:
\`\`\`nginx
upstream xcs_genius_cluster {
    server YOUR_BACKEND_IP:8000 weight=1;
    server YOUR_BACKEND_IP_2:8000 weight=1;
    server YOUR_BACKEND_IP_3:8000 weight=1;
}

server {
    listen 80;
    location / {
        proxy_pass http://xcs_genius_cluster;
    }
}
\`\`\`

---

## 📞 技术支持

遇到部署问题？

1. 查看 [FAQ文档](docs/FAQ.md)
2. 提交 [GitHub Issue](https://github.com/your-org/XCS_Genius/issues)
3. 联系技术支持团队

---

**部署成功后，请访问**: http://your-server:8000

祝部署顺利！ 🎉
