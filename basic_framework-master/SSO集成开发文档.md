# 玖蕴智能 SSO / OAuth2 接入开发文档

> 文档版本：v3.0  
> 更新日期：2026-07-09  
> 适用项目：`basic_framework` 通用权限框架  
> 适用范围：第三方系统接入统一登录、OAuth2 授权、权限同步、嵌入式 SSO  
> 字符编码：UTF-8

## 1. 当前能力

本项目已调整为通用权限框架，当前保留的核心能力如下：

| 能力 | 说明 |mmm
| --- | --- |
| 用户认证 | 账号密码登录、JWT access token、refresh token |
| 权限管理 | 用户、角色、菜单、按钮权限、岗位、部门、租户 |
| 权限数据管理 | RBAC、菜单权限标识、角色数据范围、租户隔离 |
| OAuth2 / SSO | 授权码模式、refresh token、用户信息接口、token 撤销、嵌入式 SSO |
| 任务管理 | 保留 `plugin/module_admin/tasks` 任务中心 |
| 多数据库 | 通过 `DATABASE_TYPE` 支持 `mysql`、`postgres`、`sqlite` |

已移除与权限框架、SSO 和任务管理无关的旧业务模块。SSO 文档接口以当前代码为准。

## 2. 接口基准地址

后端 API 默认根路径为：

```text
/api/v1
```

系统模块统一前缀为：

```text
/api/v1/system
```

OAuth2 / SSO 相关接口默认如下：

| 类型 | 地址 |
| --- | --- |
| 授权确认 | `GET /api/v1/system/oauth/authorize` |
| 换取 token | `POST /api/v1/system/oauth/token` |
| 获取用户信息 | `GET /api/v1/system/oauth/userinfo` |
| 撤销 token | `POST /api/v1/system/oauth/revoke` |
| SSO 免验证码登录 | `POST /api/v1/system/auth/sso-login` |
| 当前用户权限列表 | `GET /api/v1/system/auth/permissions/list` |
| 当前用户权限校验 | `GET /api/v1/system/auth/permissions/check` |

前端 Hash 路由如下：

| 场景 | 地址 |
| --- | --- |
| SSO 接入页 | `/#/sso?target=/home` |
| iframe 嵌入模式 | `/#/sso?target=/home&embedded=1` |
| SSO 弹窗回调页 | `/#/sso-callback?target=/home` |
| OAuth 授权确认页 | `/#/oauth/authorize?...` |

## 3. OAuth 客户端配置

第三方系统接入前，需要管理员在后台创建 OAuth 应用。前端管理页面对应 `系统管理 -> OAuth应用`。

创建接口：

```http
POST /api/v1/system/oauth/client/create
Authorization: Bearer {admin_access_token}
Content-Type: application/json
```

请求示例：

```json
{
  "name": "第三方业务系统",
  "redirect_uris": [
    "https://app.example.com/oauth/callback"
  ],
  "granted_scopes": "openid,profile,email",
  "tenant_id": "1",
  "expires_time": "2026-12-31T23:59:59"
}
```

字段说明：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `name` | 是 | 应用名称，授权确认页会展示 |
| `redirect_uris` | 是 | 回调地址白名单，必须精确匹配 |
| `granted_scopes` | 否 | 授权范围，默认 `openid,profile` |
| `tenant_id` | 否 | 不传则使用当前管理员所属租户 |
| `expires_time` | 否 | OAuth 应用授权到期时间，不传表示不过期 |

创建成功后会返回 `client_id` 和 `client_secret`。`client_secret` 请只保存在服务端，不要暴露到浏览器。

客户端管理接口：

| 功能 | 接口 |
| --- | --- |
| 列表 | `GET /api/v1/system/oauth/client/list` |
| 详情 | `GET /api/v1/system/oauth/client/{id}` |
| 创建 | `POST /api/v1/system/oauth/client/create` |
| 更新 | `PUT /api/v1/system/oauth/client/update/{id}` |
| 重置密钥 | `PUT /api/v1/system/oauth/client/reset-secret/{id}` |
| 删除 | `DELETE /api/v1/system/oauth/client/delete` |
| 启用/禁用 | `PATCH /api/v1/system/oauth/client/available/setting` |
| 公开信息 | `GET /api/v1/system/oauth/client/info?client_id=...` |

## 4. 标准 OAuth2 授权码流程

适用于第三方系统希望接入完整 OAuth2 登录授权的场景。

### 4.1 跳转到授权确认页

第三方系统在浏览器中跳转到前端授权页：

```text
https://auth.example.com/#/oauth/authorize
  ?client_id={client_id}
  &redirect_uri={urlencoded_redirect_uri}
  &response_type=code
  &scope=openid,profile,email
  &state={random_state}
  &code_challenge={pkce_code_challenge}
  &code_challenge_method=S256
```

建议第三方系统生成并保存 `state`，回调时必须校验，避免 CSRF。

### 4.2 授权接口

授权确认页会调用后端接口：

```http
GET /api/v1/system/oauth/authorize
Authorization: Bearer {access_token}
```

Query 参数：

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `client_id` | 是 | OAuth 客户端 ID |
| `redirect_uri` | 是 | 回调地址，必须在白名单内 |
| `response_type` | 否 | 固定为 `code` |
| `scope` | 否 | 默认 `openid,profile` |
| `state` | 否 | 原样追加到回调地址 |
| `code_challenge` | 否 | PKCE challenge |
| `code_challenge_method` | 否 | `S256` 或 `plain` |

成功响应：

```json
{
  "code": 200,
  "msg": "授权成功",
  "data": {
    "redirect_url": "https://app.example.com/oauth/callback?code=xxx&state=yyy"
  }
}
```

前端拿到 `redirect_url` 后跳转回第三方系统。

### 4.3 使用授权码换取 Token

第三方系统服务端调用：

```http
POST /api/v1/system/oauth/token
Content-Type: application/json
```

请求示例：

```json
{
  "grant_type": "authorization_code",
  "code": "authorization_code_value",
  "code_verifier": "pkce_code_verifier",
  "client_id": "your_client_id",
  "client_secret": "your_client_secret"
}
```

成功响应：

```json
{
  "code": 200,
  "msg": "token获取成功",
  "data": {
    "access_token": "eyJhbGciOiJIUzI1NiIs...",
    "refresh_token": "refresh_token_value",
    "token_type": "bearer",
    "expires_in": 86400,
    "scope": "openid,profile,email"
  }
}
```

注意：

- 当前代码中 access token 复用系统登录 token 生成逻辑，`expires_in` 来自 `ACCESS_TOKEN_EXPIRE_MINUTES`，代码按秒处理。
- OAuth 授权码过期时间由 `OAUTH_AUTH_CODE_EXPIRE_MINUTES` 控制，默认 10 分钟。
- OAuth refresh token 存储在 Redis 中，过期时间由 `OAUTH_REFRESH_TOKEN_EXPIRE_DAYS` 控制，默认 30 天。
- 授权码只能使用一次。

### 4.4 刷新 Token

```http
POST /api/v1/system/oauth/token
Content-Type: application/json
```

```json
{
  "grant_type": "refresh_token",
  "refresh_token": "refresh_token_value",
  "client_id": "your_client_id",
  "client_secret": "your_client_secret"
}
```

refresh token 使用后会轮换，第三方系统应保存新的 `refresh_token`。

### 4.5 获取用户信息

```http
GET /api/v1/system/oauth/userinfo?scope=openid,profile,email
Authorization: Bearer {access_token}
```

响应示例：

```json
{
  "code": 200,
  "msg": "获取用户信息成功",
  "data": {
    "sub": "1",
    "name": "张三",
    "username": "zhangsan",
    "preferred_username": "zhangsan",
    "tenant_id": "1",
    "email": "zhangsan@example.com",
    "email_verified": true,
    "scope": "openid,profile,email"
  }
}
```

### 4.6 撤销 Token

```http
POST /api/v1/system/oauth/revoke
Content-Type: application/json
```

```json
{
  "token": "access_or_refresh_token",
  "token_type_hint": "access_token",
  "client_id": "your_client_id",
  "client_secret": "your_client_secret"
}
```

`token_type_hint` 可选值为 `access_token` 或 `refresh_token`。

## 5. 嵌入式 SSO 接入

嵌入式 SSO 适用于第三方系统把本平台页面作为 iframe、弹窗或内部入口集成的场景。

### 5.1 SSO 接入页

```text
https://auth.example.com/#/sso?target=/home
```

参数说明：

| 参数 | 说明 |
| --- | --- |
| `target` | 登录成功后的目标页面，默认 `/home` |
| `embedded=1` | iframe 嵌入模式，会在跳转目标页时保留该参数 |

iframe 示例：

```html
<iframe
  src="https://auth.example.com/#/sso?target=/home&embedded=1"
  style="width: 100%; height: 100vh; border: 0"
></iframe>
```

### 5.2 弹窗登录模式

`/#/sso` 页面内置“授权登录”按钮，会打开：

```text
/#/login?redirect=/sso-callback%3Ftarget%3D...
```

登录成功后，`/#/sso-callback` 会向打开它的窗口发送：

```js
window.opener.postMessage({ type: "SSO_AUTH_SUCCESS" }, window.location.origin);
```

SSO 页面收到消息后跳转到 `target`。

### 5.3 postMessage 注入 Token

父系统已经拿到 token 时，可以向 iframe 发送：

```js
iframe.contentWindow.postMessage(
  {
    type: "SET_TOKEN",
    token: "access_token",
    refreshToken: "refresh_token"
  },
  "https://auth.example.com"
);
```

本平台会保存 token 并跳转到目标页面。

### 5.4 postMessage 自动登录

父系统也可以把账号密码交给 SSO 页，由本平台调用 `/system/auth/sso-login`：

```js
iframe.contentWindow.postMessage(
  {
    type: "LOGIN",
    username: "zhangsan",
    password: "******"
  },
  "https://auth.example.com"
);
```

后端实际接口：

```http
POST /api/v1/system/auth/sso-login
Content-Type: application/json
```

```json
{
  "username": "zhangsan",
  "password": "******",
  "login_type": "password"
}
```

生产环境不建议在浏览器明文传递账号密码。优先使用标准 OAuth2 授权码模式，或者服务端完成登录后再安全注入 token。

### 5.5 URL Token 注入

前端 `Auth.injectTokenFromUrl()` 支持从 URL 中提取：

```text
/#/home?token={access_token}&refresh_token={refresh_token}
```

读取成功后会保存 token，并清理 URL 中的 `token` 和 `refresh_token` 参数。

此方式只建议用于受控内网或短链临时跳转。公网场景优先使用授权码模式，避免 token 出现在浏览器历史、日志或 Referer 中。

### 5.6 支持的消息类型

| 消息类型 | 方向 | 说明 |
| --- | --- | --- |
| `SSO_AUTH_SUCCESS` | 弹窗 -> SSO 页 | 登录完成通知 |
| `SET_TOKEN` | 父系统 -> iframe | 注入 token |
| `LOGIN` | 父系统 -> iframe | 触发 SSO 免验证码登录 |
| `LOGOUT` | 父系统 -> iframe | 清理前端本地 token |

前端通过 `VITE_SSO_ALLOWED_ORIGINS` 校验消息来源。未配置时，仅允许同源消息。

## 6. 权限数据接入

本项目的权限模型为：

```text
租户 -> 用户 -> 角色 -> 菜单 / 按钮权限
```

常用权限标识格式：

```text
module_system:oauth:query
module_system:oauth:create
module_system:role:update
module_system:user:delete
```

后端接口使用 `AuthPermission([...])` 进行权限校验。前端按钮使用 `v-hasPerm` 或 `v-permission` 控制显示。

第三方系统接入后，可以调用权限接口同步当前用户权限。

### 6.1 获取当前用户权限列表

```http
GET /api/v1/system/auth/permissions/list
Authorization: Bearer {access_token}
```

响应示例：

```json
{
  "code": 200,
  "msg": "获取权限列表成功",
  "data": {
    "username": "zhangsan",
    "name": "张三",
    "permissions": [
      "module_system:oauth:query",
      "module_system:user:query"
    ],
    "roles": [
      "管理员"
    ]
  }
}
```

### 6.2 校验单个权限

```http
GET /api/v1/system/auth/permissions/check?permission=module_system:oauth:query
Authorization: Bearer {access_token}
```

响应示例：

```json
{
  "code": 200,
  "msg": "权限校验成功",
  "data": {
    "has_permission": true
  }
}
```

### 6.3 数据权限

角色支持数据范围配置，核心逻辑在 `backend/app/core/permission.py`：

| 数据范围 | 说明 |
| --- | --- |
| 全部数据 | 可访问全部数据 |
| 本租户数据 | 按 `tenant_id` 隔离 |
| 本部门数据 | 仅当前用户部门 |
| 本部门及子部门 | 当前部门及下级部门 |
| 自定义部门 | 角色绑定的部门集合 |
| 本人数据 | 仅本人创建或归属的数据 |

基础 CRUD 会自动根据 `tenant_id` 做租户过滤。第三方系统如果只消费 SSO token，权限以本平台的角色、菜单和数据范围配置为准。

## 7. 多数据库接入

后端通过 `DATABASE_TYPE` 切换数据库：

| `DATABASE_TYPE` | 异步驱动 | 同步驱动 | 说明 |
| --- | --- | --- | --- |
| `mysql` | `asyncmy` | `pymysql` | 默认常用配置 |
| `postgres` | `asyncpg` | `psycopg` | Docker 可使用 PostgreSQL |
| `sqlite` | `aiosqlite` | Python 内置 sqlite | 适合本地演示或轻量测试 |

环境变量示例：

```bash
DATABASE_TYPE=mysql
DATABASE_HOST=127.0.0.1
DATABASE_PORT=3306
DATABASE_USER=root
DATABASE_PASSWORD=your_password
DATABASE_NAME=basic_framework
```

PostgreSQL 示例：

```bash
DATABASE_TYPE=postgres
DATABASE_HOST=127.0.0.1
DATABASE_PORT=5432
DATABASE_USER=postgres
DATABASE_PASSWORD=your_password
DATABASE_NAME=basic_framework
```

SQLite 示例：

```bash
DATABASE_TYPE=sqlite
DATABASE_NAME=basic_framework
```

开发约定：

- 业务代码使用 SQLAlchemy ORM，不写数据库厂商专用 SQL。
- 初始化脚本按当前 `DATABASE_TYPE` 执行兼容逻辑。
- 权限、菜单、角色、用户角色、角色菜单、OAuth2/SSO、任务管理都应保持数据库中立。

## 8. 环境配置

后端主要配置：

```bash
# JWT / 登录 token
SECRET_KEY=change_me
ACCESS_TOKEN_EXPIRE_MINUTES=86400
REFRESH_TOKEN_EXPIRE_MINUTES=86400

# OAuth2 / SSO
OAUTH_AUTH_CODE_EXPIRE_MINUTES=10
OAUTH_REFRESH_TOKEN_EXPIRE_DAYS=30
OAUTH_PKCE_REQUIRED=false
SSO_RATE_LIMIT_ENABLE=true
SSO_RATE_LIMIT_MAX_ATTEMPTS=5
SSO_RATE_LIMIT_WINDOW_SECONDS=60
SSO_ALLOWED_ORIGINS=["https://app.example.com"]

# Redis，OAuth refresh token、授权码和限流建议开启
REDIS_ENABLE=true
REDIS_HOST=127.0.0.1
REDIS_PORT=6379
REDIS_DB_NAME=1
REDIS_PASSWORD=your_password
```

前端主要配置：

```bash
VITE_API_BASE_URL=http://127.0.0.1:8001
VITE_APP_BASE_API=/api/v1
VITE_SSO_ALLOWED_ORIGINS=https://app.example.com
```

## 9. 安全建议

- 生产环境必须使用 HTTPS。
- `redirect_uri` 必须精确匹配，不要使用通配符。
- 第三方系统必须校验 `state`。
- 生产环境建议启用 `OAUTH_PKCE_REQUIRED=true`。
- `client_secret` 只允许存放在第三方服务端。
- 不建议长期把 token 存在 `localStorage`，高安全场景优先使用服务端会话或 HttpOnly Cookie。
- postMessage 必须配置来源白名单，避免接受任意域消息。
- URL token 注入只用于受控场景，公网接入优先 OAuth2 授权码。
- 建议开启 Redis，否则授权码、refresh token、限流等能力会受影响。
- 定期检查 OAuth 应用 `expires_time`，过期应用会被拒绝授权。

## 10. 常见错误

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 客户端不存在或已禁用 | `client_id` 错误、应用禁用或逻辑删除 | 检查 OAuth 应用状态 |
| 回调地址不在白名单 | `redirect_uri` 与配置不完全一致 | 使用完整协议、域名、路径精确匹配 |
| 授权码无效或过期 | code 超时或已被使用 | 重新发起授权流程 |
| PKCE 校验失败 | `code_verifier` 与 `code_challenge` 不匹配 | 检查 PKCE 生成逻辑 |
| refresh_token 无效 | token 已过期、已轮换或客户端不匹配 | 使用最新 refresh token 或重新登录 |
| postMessage 无响应 | 来源不在白名单 | 配置 `VITE_SSO_ALLOWED_ORIGINS` |
| SSO 登录 429 | 触发限流 | 等待 `SSO_RATE_LIMIT_WINDOW_SECONDS` 后重试 |

## 11. 接入检查清单

- [ ] 已创建 OAuth 应用，并保存 `client_id`、`client_secret`
- [ ] 已配置所有环境的 `redirect_uris`
- [ ] 已决定使用标准 OAuth2、iframe SSO、postMessage 注入还是 URL token 注入
- [ ] 授权码模式已实现 `state` 校验
- [ ] 生产环境已启用 HTTPS
- [ ] 生产环境已配置 postMessage 来源白名单
- [ ] 第三方服务端已安全保存 `client_secret`
- [ ] 已实现 token 刷新和退出登录逻辑
- [ ] 已按业务需要同步 `/permissions/list` 或实时调用 `/permissions/check`
- [ ] 已确认 `DATABASE_TYPE` 与部署数据库一致

## 12. 文档访问

后端已挂载当前文档：

| 地址 | 说明 |
| --- | --- |
| `/sso-doc` | 直接返回 Markdown 文件 |
| `/sso-doc/content` | 返回 `{ code, msg, content }`，供前端展示 |

本文件必须以 UTF-8 保存，否则 `/sso-doc/content` 会出现乱码。
