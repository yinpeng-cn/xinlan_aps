# 云服务器与远程服务器前端更新

两套入口均拉取 `lzx` 分支，按锁文件安装依赖，完整构建 Vue 与业务静态页面并检查 `js/css` 和入口依赖。远程服务器备份网站后发布并重载 Nginx；云服务器先组装完整 release，再切换 current、重启和检查健康状态。构建失败不影响运行版本。

已有 `.env.production` 始终保留；缺失时创建同域 `/api/v1` 配置，需要 Nginx 已正确代理 `/api/v1`。脚本不调整 Nginx 路由或数据库。备份在 `/var/backups/xinlan-frontend/`，不自动删除。发布时使用 `/var/www/xinlan` 的实际目录，兼容云服务器的符号链接。

## 远程服务器：替换原一键更新入口

先将本次新增和修改的脚本提交、推送到 Gitee 的 `lzx` 分支，再在服务器同步。以下命令不使用 `reset --hard`；如工作区有修改或分支分叉，应先处理，不要强制覆盖。

首次同步目录调整时，先检查旧源码目录下的 `frontend/.env.production`、`backend/env/.env.prod` 等本机配置，按需迁到仓库根目录下对应位置。若 `xinlan-backend.service` 直接从源码仓库运行，使用 `systemctl cat xinlan-backend.service` 检查 `WorkingDirectory`、`ExecStart` 和环境文件路径，更新仍指向旧源码目录的配置并执行 `systemctl daemon-reload`，再运行新版更新入口。

```bash
cd /opt/xinlan/xinlan_auxiliary_scheduling
git fetch origin lzx
git merge --ff-only origin/lzx
sudo cp -a /usr/local/sbin/xinlan-deploy /usr/local/sbin/xinlan-deploy.before-frontend-build
sudo install -m 0755 deploy/xinlan-deploy-remote.sh /usr/local/sbin/xinlan-deploy
sudo /usr/local/sbin/xinlan-deploy
```

此入口完整发布前端后，重启从该仓库运行的 `xinlan-backend.service`。

## 云服务器：scheduling 用户 release 部署（无需 sudo）

实际布局：`~/xinlan_src` 为源码，`~/xinlan/releases` 为版本目录，`~/xinlan/bin/deploy.sh` 为现有入口。本次仓库中的 `xinlan-deploy-cloud.sh` 是该入口的替代版本，保留后端 app 更新、Redis quote_plus 校验、依赖检查、重启、健康检查与回滚，并加入完整前端构建。构建成功前不会切换 current；健康检查失败会恢复原 release。保留已有 `.env.production`，缺失时使用同域 `/api/v1` 配置。

先将本次脚本推送到 Gitee，然后在 scheduling 用户下执行：

```bash
cd ~/xinlan_src
# 只获取新脚本，不需要强制重置当前源码工作区
git fetch --depth 1 origin lzx
git show FETCH_HEAD:deploy/xinlan-deploy-cloud.sh > ~/xinlan/bin/deploy.sh.new
bash -n ~/xinlan/bin/deploy.sh.new
cp -a ~/xinlan/bin/deploy.sh ~/xinlan/bin/deploy.sh.before-full-build
install -m 0755 ~/xinlan/bin/deploy.sh.new ~/xinlan/bin/deploy.sh
~/xinlan/bin/deploy.sh
```

按行执行，任一步失败不要继续安装。若源码工作区已同步到新目录布局，也可直接运行仓库安装器：

```bash
bash ~/xinlan_src/deploy/install_cloud_deploy_entry.sh
```

以后仍使用：

```bash
~/xinlan/bin/deploy.sh             # lzx 分支，完整前后端 release 更新
~/xinlan/bin/deploy.sh xmy         # 指定分支
~/xinlan/bin/deploy.sh --rollback  # 回退上次成功版本
```

云端需要已有 Node.js、pnpm、Python 3 和 flock；不需要 sudo、Nginx reload 或 systemd 权限。pnpm 使用 `CI=true` 自动处理构建依赖目录的重装确认，不升级锁定版本。没有这些构建工具时会停止，不再只复制业务页面却报告完整部署成功。可用 `node --version`、`pnpm --version` 先检查。

云端默认跟随登录用户的 HOME，可通过 `XINLAN_BASE`、`XINLAN_SRC` 覆盖。旧 release 保留用于回滚，不自动删除。发布时会同步 `backend/sql/postgres` 和后端入口文件；服务重启时由后端执行其中的幂等建表/补列脚本。`backend/sql/manual` 只随 release 保存并提示，不自动执行，其中包含可能清理生产数据的操作，必须先备份并预演后单独执行。该云服务器部署不依赖 Node-RED。

首次从旧布局部署新布局前，将源码工作区自定义的 `frontend/.env.production` 放到 `~/xinlan_src/frontend/.env.production`。Git 切换版本时不会移动这份本机配置。已发布 release 和共享配置仍使用原来的路径。

以下配置只适用于远程服务器的 root 部署入口：

如服务器目录不同，可在 root 管理的 `/etc/xinlan-deploy.conf` 中覆盖：

```bash
REPO=/实际/仓库目录
WEB=/实际/网站目录
BRANCH=lzx
```

如果入口默认仓库路径就不存在，首次执行需要通过 `sudo env REPO=/实际/仓库目录 bash ...` 指定路径，或安装前修改入口默认路径。

## 仅发布当前代码，不拉取或重启后端

在有 sudo 权限的远程服务器 `frontend` 目录运行：

```bash
sudo bash deploy.sh
```

需要已有 Node、pnpm、Python 3、flock、Nginx 和 systemd。依赖安装严格使用锁文件，失败不会自动改变依赖版本。部署成功输出两个相同的 MD5；浏览器 Ctrl+F5 后检查初始化页面和接口。MD5 只证明入口文件一致，不代替浏览器功能验证。

注意：原服务器部署脚本未纳入仓库，本次提供可安装的替代入口；本机修改不会自动替换服务器 `/usr/local/sbin` 下的脚本。
