#!/bin/bash

# 前端部署脚本

echo "开始前端部署..."

# 1. 构建项目
echo "正在构建项目..."
npm run build

# 2. 检查构建结果
if [ ! -d "dist" ]; then
    echo "构建失败，dist目录不存在"
    exit 1
fi

echo "构建成功"

# 3. 复制文件到部署目录（请根据实际情况修改路径）
DEPLOY_PATH="/var/www/html/frontend"
echo "复制文件到部署目录: $DEPLOY_PATH"

# 创建部署目录
sudo mkdir -p $DEPLOY_PATH

# 复制文件
sudo cp -r dist/* $DEPLOY_PATH/

# 设置权限
sudo chown -R www-data:www-data $DEPLOY_PATH
sudo chmod -R 755 $DEPLOY_PATH

echo "文件复制完成"

# 4. 重启Nginx
echo "重启Nginx服务..."
sudo systemctl restart nginx

# 5. 检查Nginx状态
if sudo systemctl is-active --quiet nginx; then
    echo "Nginx服务重启成功"
else
    echo "Nginx服务重启失败，请检查配置"
    exit 1
fi

echo "前端部署完成！"
echo "请确保后端服务已在对应服务器上运行"
echo "访问地址: http://xinlan.msftp.com"