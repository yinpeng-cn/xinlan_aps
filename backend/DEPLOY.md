# FastapiAdmin 部署说明

## 一、环境准备

### 1.1 服务器要求

| 项目 | 要求 |
|------|------|
| 操作系统 | Linux (推荐 Ubuntu 20.04+/CentOS 7+) |
| Python | 3.10+ |
| Node.js | 18+ |
| PostgreSQL | 13+ |
| Redis | 6.0+ (可选) |
| Nginx | 1.20+ |

### 1.2 安装基础依赖

```bash
# Ubuntu/Debian
sudo apt update
sudo apt install -y python3 python3-pip python3-venv git nginx

# CentOS/RHEL
sudo yum update
sudo yum install -y python3 python3-pip git nginx
```

---

## 二、代码拉取

```bash
# 创建工作目录
mkdir -p /opt/fastapiadmin
cd /opt/fastapiadmin

# 克隆代码
git clone https://gitee.com/ai_delivery/fastapiPF.git

# 进入项目目录
cd fastapiPF
```

项目结构说明：
```
fastapiPF/
├── backend/          # 后端代码 (FastAPI)
└── frontend/         # 前端代码 (Node.js)
```

---

## 三、后端部署

### 3.1 创建 Python 虚拟环境

```bash
cd /opt/fastapiadmin/fastapiPF/backend

# 创建虚拟环境
python3 -m venv venv

# 激活虚拟环境
source venv/bin/activate

# 升级 pip
pip install --upgrade pip
```

### 3.2 安装依赖

```bash
# 安装 uv (快速包管理器)
pip install uv

# 使用 uv 安装依赖
uv pip install -e .
```

### 3.3 配置环境变量

创建环境配置文件：

```bash
# 创建 env 目录
mkdir -p env

# 复制环境配置文件
cp env/.env.example env/.env.prod
```

编辑 `env/.env.prod` 文件：

```bash
# ============================================
# 项目环境配置
# ============================================
ENVIRONMENT=prod

# ============================================
# 服务器配置
# ============================================
SERVER_HOST=0.0.0.0
SERVER_PORT=8001

# ============================================
# API文档配置 (生产环境建议关闭)
# ============================================
DEBUG=False
TITLE="FastapiAdmin"
VERSION="2.0.0"
DESCRIPTION="FastapiAdmin 管理系统"
DOCS_URL=/docs
REDOC_URL=/redoc
ROOT_PATH=/api/v1

# ============================================
# 日志配置
# ============================================
LOGGER_LEVEL=INFO

# ============================================
# 跨域配置
# ============================================
CORS_ORIGIN_ENABLE=True
ALLOW_ORIGINS=["http://localhost", "http://your-domain.com"]
ALLOW_METHODS=["*"]
ALLOW_HEADERS=["*"]
ALLOW_CREDENTIALS=True

# ============================================
# 登录认证配置
# ============================================
# JWT密钥 (建议使用加密工具加密)
SECRET_KEY="your-secret-key-here"
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=86400
REFRESH_TOKEN_EXPIRE_MINUTES=86400

# ============================================
# 数据库配置 (PostgreSQL)
# ============================================
SQL_DB_ENABLE=True
DATABASE_TYPE=postgres
DATABASE_HOST=localhost
DATABASE_PORT=5432
DATABASE_USER=fastapiadmin
# 密码可使用加密格式: ENC(加密后的字符串)
DATABASE_PASSWORD="your-database-password"
DATABASE_NAME=fastapiadmin

# 连接池配置
POOL_SIZE=10
MAX_OVERFLOW=20
POOL_TIMEOUT=30
POOL_RECYCLE=1800

# ============================================
# Redis配置 (可选)
# ============================================
REDIS_ENABLE=False
REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_DB_NAME=1
REDIS_USER=""
REDIS_PASSWORD=""

# ============================================
# 验证码配置
# ============================================
CAPTCHA_ENABLE=True
CAPTCHA_EXPIRE_SECONDS=60

# ============================================
# 静态文件配置
# ============================================
STATIC_ENABLE=True
UPLOAD_FILE_PATH=static/upload
MAX_FILE_SIZE=10485760
```

### 3.4 数据库密码加密

项目内置了加密工具，用于保护敏感信息：

```bash
# 使用加密工具加密密码
python app/utils/crypto_util.py encrypt "your-plain-password"

# 输出示例:
# ENC(gAAAAABl...)
```

将加密后的字符串填入 `.env.prod`：
```bash
DATABASE_PASSWORD="ENC(gAAAAABl...)"
```

### 3.5 初始化数据库

```bash
# 设置环境变量
export ENVIRONMENT=prod

# 执行数据库迁移
python main.py upgrade --env=prod

# 初始化基础数据 (可选)
python app/scripts/initialize.py
```

### 3.6 Nuitka 打包后端代码

在 Linux 服务器上执行打包：

```bash
# 确保在虚拟环境中
source venv/bin/activate

# 安装 Nuitka
pip install nuitka

# 执行打包（默认单文件模式，推荐）
python build.py

# 或打包为文件夹模式
python build.py --folder
```

**重要说明：**

1. **打包环境要求**：必须在 Linux 服务器上执行打包，Nuitka 不支持跨平台交叉编译（不能在 Windows 上打包 Linux 可执行文件）
2. **数据库支持**：打包脚本已针对 PostgreSQL 优化，包含 `asyncpg` 和 `psycopg` 驱动
3. **单文件模式**：默认打包为单文件，方便部署和管理
4. **依赖完整性**：如遇到 `ImportError`，检查 `build.py` 中是否包含了所有必要的 `--include-package` 声明

打包完成后，输出目录为 `dist/`：
```
dist/
├── fastapiadmin           # 单文件模式输出（默认）
└── fastapiadmin.dist/     # 文件夹模式输出
    ├── fastapiadmin       # 可执行文件
    ├── static/            # 静态文件
    ├── alembic.ini        # 迁移配置
    └── ...
```

---

## 四、前端部署

### 4.1 安装 Node.js 依赖

```bash
cd /opt/fastapiadmin/fastapiPF/frontend

# 安装依赖
npm install

# 或使用 yarn
yarn install
```

### 4.2 配置 API 地址

编辑前端配置文件（根据实际项目结构）：

```bash
# 通常是 .env.production 或 vite.config.ts
vim .env.production
```

配置后端 API 地址：
```bash
VITE_API_BASE_URL=http://your-server-ip:8001/api/v1
```

### 4.3 打包前端代码

```bash
# 生产环境打包
npm run build

# 或
yarn build
```

打包完成后，生成 `dist/` 目录：
```
dist/
├── index.html
├── assets/
│   ├── js/
│   └── css/
└── ...
```

---

## 五、服务器部署配置

### 5.1 创建应用目录

```bash
# 创建部署目录
sudo mkdir -p /opt/fastapiadmin/app
sudo mkdir -p /opt/fastapiadmin/logs

# 复制后端文件（单文件模式）
sudo cp /opt/fastapiadmin/fastapiPF/backend/dist/fastapiadmin /opt/fastapiadmin/app/

# 如果是文件夹模式，使用下面的命令
# sudo cp -r /opt/fastapiadmin/fastapiPF/backend/dist/fastapiadmin.dist/* /opt/fastapiadmin/app/

# 复制前端文件
sudo cp -r /opt/fastapiadmin/fastapiPF/frontend/dist/* /opt/fastapiadmin/app/static/

# 设置权限
sudo chown -R www-data:www-data /opt/fastapiadmin
sudo chmod -R 755 /opt/fastapiadmin
```

### 5.2 创建后端 Systemd 服务

创建服务文件：

```bash
sudo vim /etc/systemd/system/fastapiadmin.service
```

内容如下：

```ini
[Unit]
Description=FastapiAdmin Backend Service
After=network.target postgresql.service redis.service
Wants=postgresql.service

[Service]
Type=simple
User=www-data
Group=www-data
WorkingDirectory=/opt/fastapiadmin/app
Environment="ENVIRONMENT=prod"
Environment="PATH=/usr/local/bin:/usr/bin:/bin"
ExecStart=/opt/fastapiadmin/app/fastapiadmin run --env=prod
ExecReload=/bin/kill -HUP $MAINPID
ExecStop=/bin/kill -TERM $MAINPID
Restart=always
RestartSec=5
StandardOutput=append:/opt/fastapiadmin/logs/backend.log
StandardError=append:/opt/fastapiadmin/logs/backend-error.log

[Install]
WantedBy=multi-user.target
```

启动并启用服务：

```bash
# 重新加载 systemd
sudo systemctl daemon-reload

# 启动服务
sudo systemctl start fastapiadmin

# 设置开机自启
sudo systemctl enable fastapiadmin

# 查看服务状态
sudo systemctl status fastapiadmin

# 查看日志
sudo tail -f /opt/fastapiadmin/logs/backend.log
```

### 5.3 配置 Nginx

创建 Nginx 配置文件：

```bash
sudo vim /etc/nginx/sites-available/fastapiadmin
```

内容如下：

```nginx
server {
    listen 80;
    server_name your-domain.com;

    # 前端静态文件
    location / {
        root /opt/fastapiadmin/app/static;
        index index.html;
        try_files $uri $uri/ /index.html;
    }

    # 后端 API 代理
    location /api/ {
        proxy_pass http://127.0.0.1:8001;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection 'upgrade';
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_cache_bypass $http_upgrade;
    }

    # 静态文件访问
    location /static/ {
        alias /opt/fastapiadmin/app/static/;
        expires 30d;
        add_header Cache-Control "public, immutable";
    }

    # 上传文件访问
    location /upload/ {
        alias /opt/fastapiadmin/app/static/upload/;
        expires 7d;
    }
}

# HTTPS 配置 (推荐使用)
server {
    listen 443 ssl http2;
    server_name your-domain.com;

    ssl_certificate /path/to/your/certificate.crt;
    ssl_certificate_key /path/to/your/private.key;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers HIGH:!aNULL:!MD5;

    location / {
        root /opt/fastapiadmin/app/static;
        index index.html;
        try_files $uri $uri/ /index.html;
    }

    location /api/ {
        proxy_pass http://127.0.0.1:8001;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection 'upgrade';
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_cache_bypass $http_upgrade;
    }

    location /static/ {
        alias /opt/fastapiadmin/app/static/;
        expires 30d;
        add_header Cache-Control "public, immutable";
    }
}
```

启用配置：

```bash
# 创建符号链接
sudo ln -s /etc/nginx/sites-available/fastapiadmin /etc/nginx/sites-enabled/

# 测试配置
sudo nginx -t

# 重启 Nginx
sudo systemctl restart nginx

# 设置开机自启
sudo systemctl enable nginx
```

### 5.4 创建 Nginx Systemd 服务 (如需要)

Nginx 通常已自带 systemd 服务，如需自定义：

```bash
sudo vim /etc/systemd/system/nginx-custom.service
```

```ini
[Unit]
Description=Nginx Custom Service
After=network.target

[Service]
Type=forking
PIDFile=/run/nginx.pid
ExecStartPre=/usr/sbin/nginx -t
ExecStart=/usr/sbin/nginx
ExecReload=/usr/sbin/nginx -s reload
ExecStop=/bin/kill -s QUIT $MAINPID
PrivateTmp=true
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

---

## 六、防火墙配置

```bash
# 开放 HTTP/HTTPS 端口
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp

# 或 iptables
sudo iptables -A INPUT -p tcp --dport 80 -j ACCEPT
sudo iptables -A INPUT -p tcp --dport 443 -j ACCEPT

# 保存规则
sudo ufw enable
```

---

## 七、部署验证

### 7.1 检查服务状态

```bash
# 检查后端服务
sudo systemctl status fastapiadmin

# 检查 Nginx
sudo systemctl status nginx

# 检查端口监听
sudo netstat -tlnp | grep -E '8001|80|443'
```

### 7.2 测试接口

```bash
# 测试后端 API
curl http://localhost:8001/api/v1/health

# 测试前端
curl http://localhost/
```

### 7.3 浏览器访问

```
http://your-domain.com
```

---

## 八、常用维护命令

```bash
# 重启后端服务
sudo systemctl restart fastapiadmin

# 查看后端日志
sudo tail -f /opt/fastapiadmin/logs/backend.log

# 查看 Nginx 日志
sudo tail -f /var/log/nginx/access.log
sudo tail -f /var/log/nginx/error.log

# 数据库迁移
cd /opt/fastapiadmin/fastapiPF/backend
source venv/bin/activate
export ENVIRONMENT=prod
python main.py upgrade --env=prod

# 备份数据库 (PostgreSQL)
pg_dump -U fastapiadmin -d fastapiadmin -f backup_$(date +%Y%m%d).sql
```

---

## 九、安全建议

1. **修改默认密钥**：生产环境务必修改 `SECRET_KEY` 和 `HARDCODED_CRYPTO_KEY`
2. **使用 HTTPS**：配置 SSL 证书启用 HTTPS
3. **数据库安全**：使用强密码，限制数据库访问 IP
4. **定期备份**：设置定时任务备份数据库和上传文件
5. **日志审计**：定期检查日志文件，发现异常及时处理
6. **防火墙配置**：仅开放必要端口，关闭其他端口

---

## 十、故障排查

| 问题 | 解决方案 |
|------|-----------|
| 服务无法启动 | 检查日志 `journalctl -u fastapiadmin -f` |
| 数据库连接失败 | 检查 PostgreSQL 服务状态、数据库配置和密码加密是否正确 |
| 前端 404 错误 | 检查 Nginx 配置中的 root 路径 |
| 接口跨域错误 | 检查 `ALLOW_ORIGINS` 配置 |
| 权限错误 | 检查文件权限 `chown -R www-data:www-data` |
| ImportError: asyncpg | 检查 `build.py` 中是否包含 `--include-package=asyncpg` |
| Nuitka 打包失败 | 确保在 Linux 上打包，不能在 Windows 上交叉编译 |

---

如需进一步帮助，请查看项目文档或提交 Issue 到 Gitee 仓库。
