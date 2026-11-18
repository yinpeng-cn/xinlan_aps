# Basic Permission Framework

仓库根目录下的 `backend/`、`frontend/` 和 `deploy/` 分别存放后端、前端和部署文件，`node_red_aps_safe_migration/` 存放 Node-RED 同步流程。

## Database Support

The backend supports multiple database engines through `DATABASE_TYPE`:

| DATABASE_TYPE | Async driver | Sync driver | Notes |
| --- | --- | --- | --- |
| `mysql` | `asyncmy` | `pymysql` | Use `DATABASE_HOST`, `DATABASE_PORT`, `DATABASE_USER`, `DATABASE_PASSWORD`, `DATABASE_NAME`. |
| `postgres` | `asyncpg` | `psycopg` | Docker defaults to PostgreSQL, but application code is database-neutral. |
| `sqlite` | `aiosqlite` | built-in `sqlite` | Uses `DATABASE_NAME.db`; host/user/password are ignored. |

Permission, menu, role, user-role, role-menu, OAuth2/SSO, and task management code should use SQLAlchemy ORM APIs instead of vendor-specific SQL.

这是一个基于 FastAPI + Vue3 的通用权限管理框架，当前保留的核心能力包括：

- 用户、角色、部门、岗位、菜单和按钮权限管理
- 基于 RBAC 的后端接口鉴权和前端权限指令
- 数据权限范围控制
- OAuth2 / SSO 单点登录能力
- 系统参数、字典、通知模板等基础配置
- 任务管理模块

## 后端结构

```txt
backend/app/
├── api/v1/module_common/    # 通用能力
├── api/v1/module_system/    # 用户、角色、菜单、OAuth/SSO 等系统模块
├── core/                    # 鉴权、权限、数据库、中间件等核心能力
├── plugin/module_admin/     # 保留的后台任务管理模块
├── scripts/                 # 初始化脚本与基础数据
└── utils/                   # 公共工具
```

## 前端结构

```txt
frontend/src/
├── api/module_system/       # 系统管理 API
├── api/admin/               # 任务管理 API
├── views/module_system/     # 系统管理页面
├── views/admin/tasks/       # 任务管理页面
├── views/sso/               # SSO 登录与回调页面
└── directives/permission/   # 权限指令
```

## 本地启动

后端：

```bash
cd backend
pip install -r requirements.txt
python main.py run --env=dev
```

前端：

```bash
cd frontend
pnpm install
pnpm dev
```

## 初始化数据

初始化菜单数据位于：

```txt
backend/app/scripts/data/sys_menu.json
```

当前初始化菜单只保留系统管理、OAuth 应用管理和任务管理相关入口。
