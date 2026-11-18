# Backend

## Database Support

The backend supports multiple database engines through `DATABASE_TYPE`:

| DATABASE_TYPE | Async driver | Sync driver | Notes |
| --- | --- | --- | --- |
| `mysql` | `asyncmy` | `pymysql` | Use `DATABASE_HOST`, `DATABASE_PORT`, `DATABASE_USER`, `DATABASE_PASSWORD`, `DATABASE_NAME`. |
| `postgres` | `asyncpg` | `psycopg` | Docker defaults to PostgreSQL, but application code is database-neutral. |
| `sqlite` | `aiosqlite` | built-in `sqlite` | Uses `DATABASE_NAME.db`; host/user/password are ignored. |

Permission, menu, role, user-role, role-menu, OAuth2/SSO, and task management code should use SQLAlchemy ORM APIs instead of vendor-specific SQL.

后端当前定位为通用权限与 SSO 框架，只保留以下能力：

- `module_system`：用户、角色、部门、岗位、菜单、字典、参数、通知、OAuth/SSO
- `module_common`：文件、健康检查、通用加解密等基础能力
- `plugin/module_admin/tasks`：任务管理
- `core`：数据库、鉴权依赖、数据权限、中间件、统一响应
- `scripts`：基础数据初始化和通用迁移脚本

已移除云 AI、监控、代码生成、低代码、产品化、应用市场、套餐/产品插件等业务模块。

## 常用命令

```bash
pip install -r requirements.txt
python main.py run --env=dev
python main.py revision --env=dev
python main.py upgrade --env=dev
```
