-- 玖蕴智能通用权限框架 - SQLite 幂等初始化脚本
-- 范围：建表 + 基础权限数据 + SSO/OAuth2 + 任务中心
-- 规则：不 DROP 表；重复执行不清空数据；基础数据冲突时跳过，不覆盖用户已修改内容。

PRAGMA foreign_keys = OFF;
BEGIN TRANSACTION;

CREATE TABLE IF NOT EXISTS sys_tenant (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id TEXT NOT NULL DEFAULT '1',
  status TEXT NOT NULL DEFAULT '0',
  description TEXT,
  created_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  name TEXT NOT NULL,
  code TEXT,
  "order" INTEGER NOT NULL DEFAULT 999,
  contact_name TEXT,
  contact_phone TEXT,
  email TEXT,
  sales_email TEXT,
  address TEXT
);

CREATE TABLE IF NOT EXISTS sys_dept (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id TEXT NOT NULL DEFAULT '1',
  uuid TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT '0',
  description TEXT,
  created_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  name TEXT NOT NULL,
  "order" INTEGER NOT NULL DEFAULT 999,
  code TEXT,
  leader TEXT,
  phone TEXT,
  email TEXT,
  parent_id INTEGER
);

CREATE TABLE IF NOT EXISTS sys_role (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id TEXT NOT NULL DEFAULT '1',
  uuid TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT '0',
  description TEXT,
  created_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  name TEXT NOT NULL,
  code TEXT,
  "order" INTEGER NOT NULL DEFAULT 999,
  data_scope INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS sys_menu (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id TEXT NOT NULL DEFAULT '1',
  uuid TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT '0',
  description TEXT,
  created_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  name TEXT NOT NULL,
  type INTEGER NOT NULL DEFAULT 2,
  "order" INTEGER NOT NULL DEFAULT 999,
  permission TEXT,
  icon TEXT,
  route_name TEXT,
  route_path TEXT,
  component_path TEXT,
  redirect TEXT,
  hidden INTEGER NOT NULL DEFAULT 0,
  keep_alive INTEGER NOT NULL DEFAULT 1,
  always_show INTEGER NOT NULL DEFAULT 0,
  title TEXT,
  params TEXT,
  affix INTEGER NOT NULL DEFAULT 0,
  parent_id INTEGER
);

CREATE TABLE IF NOT EXISTS sys_user (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id TEXT NOT NULL DEFAULT '1',
  uuid TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT '0',
  description TEXT,
  created_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  created_id INTEGER,
  updated_id INTEGER,
  username TEXT NOT NULL UNIQUE,
  password TEXT NOT NULL,
  name TEXT NOT NULL,
  mobile TEXT UNIQUE,
  email TEXT UNIQUE,
  sales_email TEXT,
  gender TEXT DEFAULT '2',
  avatar TEXT,
  is_superuser INTEGER NOT NULL DEFAULT 0,
  last_login TEXT,
  gitee_login TEXT,
  github_login TEXT,
  wx_login TEXT,
  qq_login TEXT,
  dept_id INTEGER
);

CREATE TABLE IF NOT EXISTS sys_user_roles (
  tenant_id TEXT NOT NULL DEFAULT '1',
  user_id INTEGER NOT NULL,
  role_id INTEGER NOT NULL,
  PRIMARY KEY (tenant_id, user_id, role_id)
);

CREATE TABLE IF NOT EXISTS sys_role_menus (
  tenant_id TEXT NOT NULL DEFAULT '1',
  role_id INTEGER NOT NULL,
  menu_id INTEGER NOT NULL,
  PRIMARY KEY (tenant_id, role_id, menu_id)
);

CREATE TABLE IF NOT EXISTS sys_role_depts (
  tenant_id TEXT NOT NULL DEFAULT '1',
  role_id INTEGER NOT NULL,
  dept_id INTEGER NOT NULL,
  PRIMARY KEY (tenant_id, role_id, dept_id)
);

CREATE TABLE IF NOT EXISTS sys_position (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id TEXT NOT NULL DEFAULT '1',
  uuid TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT '0',
  description TEXT,
  created_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  created_id INTEGER,
  updated_id INTEGER,
  name TEXT NOT NULL,
  "order" INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS sys_user_positions (
  tenant_id TEXT NOT NULL DEFAULT '1',
  user_id INTEGER NOT NULL,
  position_id INTEGER NOT NULL,
  PRIMARY KEY (tenant_id, user_id, position_id)
);

CREATE TABLE IF NOT EXISTS sys_dict_type (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id TEXT NOT NULL DEFAULT '1',
  uuid TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT '0',
  description TEXT,
  created_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  dict_name TEXT NOT NULL,
  dict_type TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sys_dict_data (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id TEXT NOT NULL DEFAULT '1',
  uuid TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT '0',
  description TEXT,
  created_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  dict_sort INTEGER NOT NULL DEFAULT 0,
  dict_label TEXT NOT NULL,
  dict_value TEXT NOT NULL,
  css_class TEXT,
  list_class TEXT,
  is_default INTEGER NOT NULL DEFAULT 0,
  dict_type TEXT NOT NULL,
  dict_type_id INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS sys_param (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id TEXT NOT NULL DEFAULT '1',
  uuid TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT '0',
  description TEXT,
  created_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  config_name TEXT NOT NULL,
  config_key TEXT NOT NULL,
  config_value TEXT,
  config_type INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sys_oauth_client (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id TEXT NOT NULL DEFAULT '1',
  uuid TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT '0',
  description TEXT,
  created_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  client_id TEXT NOT NULL UNIQUE,
  client_secret TEXT NOT NULL,
  name TEXT NOT NULL,
  redirect_uris TEXT,
  granted_scopes TEXT DEFAULT 'openid,profile',
  expires_time TEXT,
  deleted INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sys_notice_template (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id TEXT NOT NULL DEFAULT '1',
  uuid TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT '0',
  description TEXT,
  created_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  name TEXT NOT NULL,
  type TEXT NOT NULL DEFAULT 'email',
  title TEXT NOT NULL DEFAULT '',
  content TEXT,
  smtp_host TEXT,
  smtp_port INTEGER DEFAULT 465,
  smtp_sender TEXT,
  smtp_passcode TEXT,
  smtp_ssl INTEGER DEFAULT 1,
  sms_access_key_id TEXT,
  sms_access_key_secret TEXT,
  sms_sign_name TEXT,
  sms_template_code TEXT
);

CREATE TABLE IF NOT EXISTS sys_notice (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id TEXT NOT NULL DEFAULT '1',
  uuid TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT '0',
  description TEXT,
  created_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  created_id INTEGER,
  updated_id INTEGER,
  notice_title TEXT NOT NULL,
  notice_type TEXT NOT NULL,
  notice_content TEXT
);

CREATE TABLE IF NOT EXISTS sys_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id TEXT NOT NULL DEFAULT '1',
  uuid TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT '0',
  description TEXT,
  created_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  created_id INTEGER,
  updated_id INTEGER,
  type INTEGER,
  request_path TEXT,
  request_method TEXT,
  request_payload TEXT,
  request_ip TEXT,
  login_location TEXT,
  request_os TEXT,
  request_browser TEXT,
  response_code INTEGER,
  response_json TEXT,
  process_time TEXT
);

CREATE TABLE IF NOT EXISTS sys_file_record (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id TEXT NOT NULL DEFAULT '1',
  uuid TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT '0',
  description TEXT,
  created_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  created_id INTEGER,
  updated_id INTEGER,
  file_name TEXT NOT NULL,
  file_path TEXT,
  file_url TEXT NOT NULL,
  file_size INTEGER NOT NULL,
  file_type TEXT NOT NULL,
  file_extension TEXT NOT NULL,
  storage_mode TEXT NOT NULL,
  minio_object_name TEXT,
  minio_bucket TEXT
);

CREATE TABLE IF NOT EXISTS sys_async_task (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id TEXT NOT NULL DEFAULT '1',
  uuid TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT '0',
  description TEXT,
  created_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  created_id INTEGER,
  updated_id INTEGER,
  task_id TEXT NOT NULL UNIQUE,
  module_code TEXT NOT NULL,
  project_id INTEGER,
  task_type TEXT NOT NULL,
  task_name TEXT NOT NULL,
  task_status TEXT DEFAULT 'queued',
  progress INTEGER DEFAULT 0,
  trace_id TEXT,
  request_payload TEXT DEFAULT '{}',
  result_payload TEXT DEFAULT '{}',
  failure_reason TEXT
);

CREATE INDEX IF NOT EXISTS idx_sys_tenant_tenant_id ON sys_tenant (tenant_id);
CREATE INDEX IF NOT EXISTS idx_sys_dept_tenant_id ON sys_dept (tenant_id);
CREATE INDEX IF NOT EXISTS idx_sys_role_tenant_id ON sys_role (tenant_id);
CREATE INDEX IF NOT EXISTS idx_sys_menu_tenant_id ON sys_menu (tenant_id);
CREATE INDEX IF NOT EXISTS idx_sys_menu_permission ON sys_menu (permission);
CREATE INDEX IF NOT EXISTS idx_sys_user_tenant_id ON sys_user (tenant_id);
CREATE INDEX IF NOT EXISTS idx_sys_oauth_client_tenant_id ON sys_oauth_client (tenant_id);
CREATE INDEX IF NOT EXISTS idx_sys_async_task_tenant_id ON sys_async_task (tenant_id);
CREATE INDEX IF NOT EXISTS idx_sys_async_task_status ON sys_async_task (task_status);

INSERT OR IGNORE INTO sys_tenant (id, tenant_id, status, description, name, code, "order", contact_name, contact_phone, email, address)
VALUES (1, '1', '0', '默认租户', '玖蕴智能', 'JIUYUN', 1, '管理员', '1582112620', 'admin@example.com', '默认地址');

INSERT OR IGNORE INTO sys_dept (id, tenant_id, uuid, status, description, name, "order", code, leader, phone, email, parent_id)
VALUES (1, '1', 'seed-dept-root', '0', '默认部门', '玖蕴智能', 1, 'GROUP', '管理员', '1582112620', 'deptadmin@example.com', NULL);

INSERT OR IGNORE INTO sys_role (id, tenant_id, uuid, status, description, name, code, "order", data_scope)
VALUES (1, '1', 'seed-role-admin', '0', '初始化管理员角色', '管理员角色', 'ADMIN', 1, 4);

INSERT OR IGNORE INTO sys_user (
  id, tenant_id, uuid, status, description, username, password, name, gender, avatar, is_superuser, dept_id
) VALUES (
  1, '1', 'seed-user-admin', '0', '超级管理员', 'admin',
  '$2b$12$e2IJgS/cvHgJ0H3G7Xa08OXoXnk6N/NX3IZRtubBDElA0VLZhkNOa',
  '超级管理员', '0', 'https://service.fastapiadmin.com/api/v1/static/image/avatar.png', 1, 1
);

INSERT OR IGNORE INTO sys_user_roles (tenant_id, user_id, role_id)
VALUES ('1', 1, 1);

INSERT OR IGNORE INTO sys_menu (
  id, tenant_id, uuid, status, name, type, "order", permission, icon, route_name, route_path,
  component_path, redirect, hidden, keep_alive, always_show, title, params, affix, parent_id
) VALUES
  (100, '1', 'seed-menu-system', '0', 'System', 1, 10, NULL, 'setting', 'System', '/system', 'Layout', '/system/user', 0, 1, 1, '系统管理', NULL, 0, NULL),
  (110, '1', 'seed-menu-tenant', '0', 'Tenant', 2, 10, 'module_system:tenant:query', 'tenant', 'Tenant', '/system/tenant', 'module_system/tenant/index', NULL, 0, 1, 0, '租户管理', NULL, 0, 100),
  (120, '1', 'seed-menu-user', '0', 'User', 2, 20, 'module_system:user:query', 'user', 'User', '/system/user', 'module_system/user/index', NULL, 0, 1, 0, '用户管理', NULL, 0, 100),
  (130, '1', 'seed-menu-role', '0', 'Role', 2, 30, 'module_system:role:query', 'role', 'Role', '/system/role', 'module_system/role/index', NULL, 0, 1, 0, '角色管理', NULL, 0, 100),
  (140, '1', 'seed-menu-menu', '0', 'Menu', 2, 40, 'module_system:menu:query', 'menu', 'Menu', '/system/menu', 'module_system/menu/index', NULL, 0, 1, 0, '菜单管理', NULL, 0, 100),
  (150, '1', 'seed-menu-dept', '0', 'Dept', 2, 50, 'module_system:dept:query', 'tree', 'Dept', '/system/dept', 'module_system/dept/index', NULL, 0, 1, 0, '部门管理', NULL, 0, 100),
  (160, '1', 'seed-menu-position', '0', 'Position', 2, 60, 'module_system:position:query', 'peoples', 'Position', '/system/position', 'module_system/position/index', NULL, 0, 1, 0, '岗位管理', NULL, 0, 100),
  (170, '1', 'seed-menu-dict', '0', 'Dict', 2, 70, 'module_system:dict_type:query', 'dict', 'Dict', '/system/dict', 'module_system/dict/index', NULL, 0, 1, 0, '字典管理', NULL, 0, 100),
  (180, '1', 'seed-menu-param', '0', 'Param', 2, 80, 'module_system:param:query', 'setting', 'Param', '/system/param', 'module_system/param/index', NULL, 0, 1, 0, '参数管理', NULL, 0, 100),
  (190, '1', 'seed-menu-oauth', '0', 'OAuth', 2, 90, 'module_system:oauth:query', 'link', 'OAuth', '/system/oauth', 'module_system/oauth/index', NULL, 0, 1, 0, 'OAuth应用', NULL, 0, 100),
  (200, '1', 'seed-menu-notice-template', '0', 'NoticeTemplate', 2, 100, 'module_system:notice_template:query', 'message', 'NoticeTemplate', '/system/notice-template', 'module_system/notice_template/index', NULL, 0, 1, 0, '通知模板', NULL, 0, 100),
  (210, '1', 'seed-menu-notice', '0', 'Notice', 2, 110, 'module_system:notice:query', 'notice', 'Notice', '/system/notice', 'module_system/notice/index', NULL, 0, 1, 0, '通知公告', NULL, 0, 100),
  (220, '1', 'seed-menu-log', '0', 'Log', 2, 120, 'module_system:log:query', 'log', 'Log', '/system/log', 'module_system/log/index', NULL, 0, 1, 0, '系统日志', NULL, 0, 100),
  (300, '1', 'seed-menu-task', '0', 'TaskCenter', 2, 20, 'module_system:task:query', 'task', 'TaskCenter', '/admin/tasks', 'admin/tasks/index', NULL, 0, 1, 0, '任务中心', NULL, 0, NULL);

INSERT OR IGNORE INTO sys_menu (id, tenant_id, uuid, status, name, type, "order", permission, title, parent_id)
VALUES
  (111, '1', 'seed-perm-tenant-query', '0', 'TenantQuery', 3, 1, 'module_system:tenant:query', '查询', 110),
  (112, '1', 'seed-perm-tenant-detail', '0', 'TenantDetail', 3, 2, 'module_system:tenant:detail', '详情', 110),
  (113, '1', 'seed-perm-tenant-create', '0', 'TenantCreate', 3, 3, 'module_system:tenant:create', '新增', 110),
  (114, '1', 'seed-perm-tenant-update', '0', 'TenantUpdate', 3, 4, 'module_system:tenant:update', '修改', 110),
  (115, '1', 'seed-perm-tenant-delete', '0', 'TenantDelete', 3, 5, 'module_system:tenant:delete', '删除', 110),
  (116, '1', 'seed-perm-tenant-patch', '0', 'TenantPatch', 3, 6, 'module_system:tenant:patch', '状态', 110),
  (121, '1', 'seed-perm-user-query', '0', 'UserQuery', 3, 1, 'module_system:user:query', '查询', 120),
  (122, '1', 'seed-perm-user-detail', '0', 'UserDetail', 3, 2, 'module_system:user:detail', '详情', 120),
  (123, '1', 'seed-perm-user-create', '0', 'UserCreate', 3, 3, 'module_system:user:create', '新增', 120),
  (124, '1', 'seed-perm-user-update', '0', 'UserUpdate', 3, 4, 'module_system:user:update', '修改', 120),
  (125, '1', 'seed-perm-user-delete', '0', 'UserDelete', 3, 5, 'module_system:user:delete', '删除', 120),
  (126, '1', 'seed-perm-user-patch', '0', 'UserPatch', 3, 6, 'module_system:user:patch', '状态', 120),
  (127, '1', 'seed-perm-user-export', '0', 'UserExport', 3, 7, 'module_system:user:export', '导出', 120),
  (128, '1', 'seed-perm-user-import', '0', 'UserImport', 3, 8, 'module_system:user:import', '导入', 120),
  (129, '1', 'seed-perm-user-download', '0', 'UserDownload', 3, 9, 'module_system:user:download', '下载模板', 120),
  (131, '1', 'seed-perm-role-query', '0', 'RoleQuery', 3, 1, 'module_system:role:query', '查询', 130),
  (132, '1', 'seed-perm-role-detail', '0', 'RoleDetail', 3, 2, 'module_system:role:detail', '详情', 130),
  (133, '1', 'seed-perm-role-create', '0', 'RoleCreate', 3, 3, 'module_system:role:create', '新增', 130),
  (134, '1', 'seed-perm-role-update', '0', 'RoleUpdate', 3, 4, 'module_system:role:update', '修改', 130),
  (135, '1', 'seed-perm-role-delete', '0', 'RoleDelete', 3, 5, 'module_system:role:delete', '删除', 130),
  (136, '1', 'seed-perm-role-patch', '0', 'RolePatch', 3, 6, 'module_system:role:patch', '状态', 130),
  (137, '1', 'seed-perm-role-permission', '0', 'RolePermission', 3, 7, 'module_system:role:permission', '分配权限', 130),
  (138, '1', 'seed-perm-role-export', '0', 'RoleExport', 3, 8, 'module_system:role:export', '导出', 130),
  (141, '1', 'seed-perm-menu-query', '0', 'MenuQuery', 3, 1, 'module_system:menu:query', '查询', 140),
  (142, '1', 'seed-perm-menu-detail', '0', 'MenuDetail', 3, 2, 'module_system:menu:detail', '详情', 140),
  (143, '1', 'seed-perm-menu-create', '0', 'MenuCreate', 3, 3, 'module_system:menu:create', '新增', 140),
  (144, '1', 'seed-perm-menu-update', '0', 'MenuUpdate', 3, 4, 'module_system:menu:update', '修改', 140),
  (145, '1', 'seed-perm-menu-delete', '0', 'MenuDelete', 3, 5, 'module_system:menu:delete', '删除', 140),
  (146, '1', 'seed-perm-menu-patch', '0', 'MenuPatch', 3, 6, 'module_system:menu:patch', '状态', 140),
  (151, '1', 'seed-perm-dept-query', '0', 'DeptQuery', 3, 1, 'module_system:dept:query', '查询', 150),
  (152, '1', 'seed-perm-dept-detail', '0', 'DeptDetail', 3, 2, 'module_system:dept:detail', '详情', 150),
  (153, '1', 'seed-perm-dept-create', '0', 'DeptCreate', 3, 3, 'module_system:dept:create', '新增', 150),
  (154, '1', 'seed-perm-dept-update', '0', 'DeptUpdate', 3, 4, 'module_system:dept:update', '修改', 150),
  (155, '1', 'seed-perm-dept-delete', '0', 'DeptDelete', 3, 5, 'module_system:dept:delete', '删除', 150),
  (156, '1', 'seed-perm-dept-patch', '0', 'DeptPatch', 3, 6, 'module_system:dept:patch', '状态', 150),
  (161, '1', 'seed-perm-position-query', '0', 'PositionQuery', 3, 1, 'module_system:position:query', '查询', 160),
  (162, '1', 'seed-perm-position-detail', '0', 'PositionDetail', 3, 2, 'module_system:position:detail', '详情', 160),
  (163, '1', 'seed-perm-position-create', '0', 'PositionCreate', 3, 3, 'module_system:position:create', '新增', 160),
  (164, '1', 'seed-perm-position-update', '0', 'PositionUpdate', 3, 4, 'module_system:position:update', '修改', 160),
  (165, '1', 'seed-perm-position-delete', '0', 'PositionDelete', 3, 5, 'module_system:position:delete', '删除', 160),
  (166, '1', 'seed-perm-position-patch', '0', 'PositionPatch', 3, 6, 'module_system:position:patch', '状态', 160),
  (167, '1', 'seed-perm-position-export', '0', 'PositionExport', 3, 7, 'module_system:position:export', '导出', 160),
  (171, '1', 'seed-perm-dict-type-query', '0', 'DictTypeQuery', 3, 1, 'module_system:dict_type:query', '类型查询', 170),
  (172, '1', 'seed-perm-dict-type-detail', '0', 'DictTypeDetail', 3, 2, 'module_system:dict_type:detail', '类型详情', 170),
  (173, '1', 'seed-perm-dict-type-create', '0', 'DictTypeCreate', 3, 3, 'module_system:dict_type:create', '类型新增', 170),
  (174, '1', 'seed-perm-dict-type-update', '0', 'DictTypeUpdate', 3, 4, 'module_system:dict_type:update', '类型修改', 170),
  (175, '1', 'seed-perm-dict-type-delete', '0', 'DictTypeDelete', 3, 5, 'module_system:dict_type:delete', '类型删除', 170),
  (176, '1', 'seed-perm-dict-type-patch', '0', 'DictTypePatch', 3, 6, 'module_system:dict_type:patch', '类型状态', 170),
  (177, '1', 'seed-perm-dict-type-export', '0', 'DictTypeExport', 3, 7, 'module_system:dict_type:export', '类型导出', 170),
  (178, '1', 'seed-perm-dict-data-query', '0', 'DictDataQuery', 3, 8, 'module_system:dict_data:query', '数据查询', 170),
  (179, '1', 'seed-perm-dict-data-detail', '0', 'DictDataDetail', 3, 9, 'module_system:dict_data:detail', '数据详情', 170),
  (231, '1', 'seed-perm-dict-data-create', '0', 'DictDataCreate', 3, 10, 'module_system:dict_data:create', '数据新增', 170),
  (232, '1', 'seed-perm-dict-data-update', '0', 'DictDataUpdate', 3, 11, 'module_system:dict_data:update', '数据修改', 170),
  (233, '1', 'seed-perm-dict-data-delete', '0', 'DictDataDelete', 3, 12, 'module_system:dict_data:delete', '数据删除', 170),
  (234, '1', 'seed-perm-dict-data-patch', '0', 'DictDataPatch', 3, 13, 'module_system:dict_data:patch', '数据状态', 170),
  (235, '1', 'seed-perm-dict-data-export', '0', 'DictDataExport', 3, 14, 'module_system:dict_data:export', '数据导出', 170),
  (181, '1', 'seed-perm-param-query', '0', 'ParamQuery', 3, 1, 'module_system:param:query', '查询', 180),
  (182, '1', 'seed-perm-param-detail', '0', 'ParamDetail', 3, 2, 'module_system:param:detail', '详情', 180),
  (183, '1', 'seed-perm-param-create', '0', 'ParamCreate', 3, 3, 'module_system:param:create', '新增', 180),
  (184, '1', 'seed-perm-param-update', '0', 'ParamUpdate', 3, 4, 'module_system:param:update', '修改', 180),
  (185, '1', 'seed-perm-param-delete', '0', 'ParamDelete', 3, 5, 'module_system:param:delete', '删除', 180),
  (186, '1', 'seed-perm-param-export', '0', 'ParamExport', 3, 6, 'module_system:param:export', '导出', 180),
  (187, '1', 'seed-perm-param-upload', '0', 'ParamUpload', 3, 7, 'module_system:param:upload', '上传', 180),
  (191, '1', 'seed-perm-oauth-query', '0', 'OAuthQuery', 3, 1, 'module_system:oauth:query', '查询', 190),
  (192, '1', 'seed-perm-oauth-detail', '0', 'OAuthDetail', 3, 2, 'module_system:oauth:detail', '详情', 190),
  (193, '1', 'seed-perm-oauth-create', '0', 'OAuthCreate', 3, 3, 'module_system:oauth:create', '新增', 190),
  (194, '1', 'seed-perm-oauth-update', '0', 'OAuthUpdate', 3, 4, 'module_system:oauth:update', '修改', 190),
  (195, '1', 'seed-perm-oauth-delete', '0', 'OAuthDelete', 3, 5, 'module_system:oauth:delete', '删除', 190),
  (196, '1', 'seed-perm-oauth-patch', '0', 'OAuthPatch', 3, 6, 'module_system:oauth:patch', '状态', 190),
  (201, '1', 'seed-perm-notice-template-query', '0', 'NoticeTemplateQuery', 3, 1, 'module_system:notice_template:query', '查询', 200),
  (202, '1', 'seed-perm-notice-template-detail', '0', 'NoticeTemplateDetail', 3, 2, 'module_system:notice_template:detail', '详情', 200),
  (203, '1', 'seed-perm-notice-template-create', '0', 'NoticeTemplateCreate', 3, 3, 'module_system:notice_template:create', '新增', 200),
  (204, '1', 'seed-perm-notice-template-update', '0', 'NoticeTemplateUpdate', 3, 4, 'module_system:notice_template:update', '修改', 200),
  (205, '1', 'seed-perm-notice-template-delete', '0', 'NoticeTemplateDelete', 3, 5, 'module_system:notice_template:delete', '删除', 200),
  (206, '1', 'seed-perm-notice-template-patch', '0', 'NoticeTemplatePatch', 3, 6, 'module_system:notice_template:patch', '状态', 200),
  (211, '1', 'seed-perm-notice-query', '0', 'NoticeQuery', 3, 1, 'module_system:notice:query', '查询', 210),
  (212, '1', 'seed-perm-notice-detail', '0', 'NoticeDetail', 3, 2, 'module_system:notice:detail', '详情', 210),
  (213, '1', 'seed-perm-notice-create', '0', 'NoticeCreate', 3, 3, 'module_system:notice:create', '新增', 210),
  (214, '1', 'seed-perm-notice-update', '0', 'NoticeUpdate', 3, 4, 'module_system:notice:update', '修改', 210),
  (215, '1', 'seed-perm-notice-delete', '0', 'NoticeDelete', 3, 5, 'module_system:notice:delete', '删除', 210),
  (216, '1', 'seed-perm-notice-patch', '0', 'NoticePatch', 3, 6, 'module_system:notice:patch', '状态', 210),
  (217, '1', 'seed-perm-notice-export', '0', 'NoticeExport', 3, 7, 'module_system:notice:export', '导出', 210),
  (221, '1', 'seed-perm-log-query', '0', 'LogQuery', 3, 1, 'module_system:log:query', '查询', 220),
  (222, '1', 'seed-perm-log-detail', '0', 'LogDetail', 3, 2, 'module_system:log:detail', '详情', 220),
  (223, '1', 'seed-perm-log-delete', '0', 'LogDelete', 3, 3, 'module_system:log:delete', '删除', 220),
  (224, '1', 'seed-perm-log-export', '0', 'LogExport', 3, 4, 'module_system:log:export', '导出', 220),
  (301, '1', 'seed-perm-task-query', '0', 'TaskQuery', 3, 1, 'module_system:task:query', '查询', 300);

INSERT OR IGNORE INTO sys_role_menus (tenant_id, role_id, menu_id)
SELECT '1', 1, id FROM sys_menu WHERE tenant_id = '1';

INSERT OR IGNORE INTO sys_dict_type (id, tenant_id, uuid, status, description, dict_name, dict_type)
VALUES
  (1, '1', 'seed-dict-status', '0', '通用状态', '通用状态', 'sys_common_status'),
  (2, '1', 'seed-dict-gender', '0', '用户性别', '用户性别', 'sys_user_gender'),
  (3, '1', 'seed-dict-menu-type', '0', '菜单类型', '菜单类型', 'sys_menu_type'),
  (4, '1', 'seed-dict-data-scope', '0', '数据权限范围', '数据权限范围', 'sys_data_scope');

INSERT OR IGNORE INTO sys_dict_data (id, tenant_id, uuid, status, description, dict_sort, dict_label, dict_value, list_class, is_default, dict_type, dict_type_id)
VALUES
  (1, '1', 'seed-dict-status-enable', '0', '启用', 1, '启用', '0', 'success', 1, 'sys_common_status', 1),
  (2, '1', 'seed-dict-status-disable', '0', '禁用', 2, '禁用', '1', 'danger', 0, 'sys_common_status', 1),
  (3, '1', 'seed-dict-gender-male', '0', '男', 1, '男', '0', 'primary', 0, 'sys_user_gender', 2),
  (4, '1', 'seed-dict-gender-female', '0', '女', 2, '女', '1', 'danger', 0, 'sys_user_gender', 2),
  (5, '1', 'seed-dict-gender-unknown', '0', '未知', 3, '未知', '2', 'info', 1, 'sys_user_gender', 2),
  (6, '1', 'seed-dict-menu-dir', '0', '目录', 1, '目录', '1', 'primary', 0, 'sys_menu_type', 3),
  (7, '1', 'seed-dict-menu-menu', '0', '菜单', 2, '菜单', '2', 'success', 1, 'sys_menu_type', 3),
  (8, '1', 'seed-dict-menu-button', '0', '按钮', 3, '按钮', '3', 'warning', 0, 'sys_menu_type', 3),
  (9, '1', 'seed-dict-scope-self', '0', '本人数据', 1, '本人数据', '1', 'info', 0, 'sys_data_scope', 4),
  (10, '1', 'seed-dict-scope-dept', '0', '本部门数据', 2, '本部门数据', '2', 'info', 0, 'sys_data_scope', 4),
  (11, '1', 'seed-dict-scope-dept-child', '0', '本部门及子部门', 3, '本部门及子部门', '3', 'info', 0, 'sys_data_scope', 4),
  (12, '1', 'seed-dict-scope-all', '0', '全部数据', 4, '全部数据', '4', 'success', 1, 'sys_data_scope', 4),
  (13, '1', 'seed-dict-scope-custom', '0', '自定义部门', 5, '自定义部门', '5', 'warning', 0, 'sys_data_scope', 4),
  (14, '1', 'seed-dict-scope-tenant', '0', '本租户数据', 6, '本租户数据', '6', 'primary', 0, 'sys_data_scope', 4);

INSERT OR IGNORE INTO sys_param (id, tenant_id, uuid, status, description, config_name, config_key, config_value, config_type)
VALUES
  (1, '1', 'seed-param-title', '0', '系统名称', '网站名称', 'sys_web_title', '玖蕴智能', 1),
  (2, '1', 'seed-param-description', '0', '系统描述', '网站描述', 'sys_web_description', '玖蕴智能通用权限框架', 1),
  (3, '1', 'seed-param-version', '0', '项目版本', '项目版本', 'sys_web_version', '3.0.0', 1),
  (4, '1', 'seed-param-demo', '0', '演示模式', '演示模式启用', 'demo_enable', 'false', 1),
  (5, '1', 'seed-param-white-api', '0', '接口白名单', '接口白名单', 'white_api_list_path', '["/api/v1/system/auth/login","/api/v1/system/auth/token/refresh","/api/v1/system/auth/captcha/get","/api/v1/system/auth/logout","/api/v1/system/oauth/client/info"]', 1);

INSERT OR IGNORE INTO sys_notice_template (
  id, tenant_id, uuid, status, description, name, type, title, content, smtp_port, smtp_ssl
) VALUES (
  1, '1', 'seed-notice-template-oauth-expire', '0',
  'OAuth客户端到期邮件通知模板，变量：app_name, expires_time',
  'oauth_expire_notice', 'email', 'OAuth应用授权到期通知',
  '您好，您的应用「{{app_name}}」使用授权已到期（到期时间：{{expires_time}}），请尽快联系相关管理人员处理。',
  465, 1
);

COMMIT;
PRAGMA foreign_keys = ON;
