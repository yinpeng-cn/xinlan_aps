# 数据库初始化 SQL

这里提供通用权限框架的可重复执行初始化脚本：

- `postgres_init.sql`：PostgreSQL
- `sqlite_init.sql`：SQLite

脚本包含：

- 权限框架基础表
- 租户、部门、用户、角色、菜单、按钮权限基础数据
- OAuth2 / SSO 客户端管理表和菜单权限
- 通知模板、系统参数、字典基础数据
- 任务中心表和查询权限

脚本不包含：

- `DROP TABLE`
- 与权限框架、SSO 和任务中心无关的旧业务模块数据
- 业务系统私有数据

## 默认账号

初始化后默认管理员账号：

```text
账号：admin
密码：123456
```

密码字段使用当前项目已有的 BCrypt 哈希。

## PostgreSQL 执行

在目标库中执行：

```bash
psql -h 127.0.0.1 -p 5432 -U postgres -d basic_framework -f deploy/sql/postgres_init.sql
```

如果在服务器上已经进入 `psql`：

```sql
\i deploy/sql/postgres_init.sql
```

## SQLite 执行

```bash
sqlite3 basic_framework.db < deploy/sql/sqlite_init.sql
```

也可以用 Python 执行：

```bash
python -c "import sqlite3; db=sqlite3.connect('basic_framework.db'); db.executescript(open('deploy/sql/sqlite_init.sql', encoding='utf-8').read()); db.close()"
```

## 幂等规则

- 表结构使用 `CREATE TABLE IF NOT EXISTS`。
- 基础数据使用 PostgreSQL `ON CONFLICT DO NOTHING` 或 SQLite `INSERT OR IGNORE`。
- 重复执行不会清空已有数据。
- 如果某条基础数据主键或唯一键已经存在，脚本会跳过该条数据，不覆盖用户后续修改。

## 注意事项

- 建议优先在空库执行。
- 如果目标系统已有同名表但字段结构不同，脚本不会自动迁移旧表结构，需要先做结构差异评估。
- 如果已有数据占用了脚本中的固定基础 ID，相关初始化数据会被跳过，管理员角色和菜单授权可能需要人工补齐。
- PostgreSQL 脚本执行后会重置相关自增序列到当前最大 ID，避免后续新增数据主键冲突。
