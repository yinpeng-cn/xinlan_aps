-- ============================================================================
-- 鑫兰辅助排程 · 039：设置页「权限管理 / 安全与通知」做实所需的底座
-- 目标库：xinlan_auxiliary_schedule
--
-- 两段写操作 + 一段说明：
--   § 1 补齐后端引用但 sys_menu 未登记的 6 个按钮权限码，并授给「管理员角色」
--       （5 个 module_xinlan:* + 1 个 module_system:role:permission）
--   § 2 新增 9 个 sys_param 运行参数（日志保留 / 二次确认 / 登录失败锁定）
--   § 3 说明：站内公告的已读表 sys_notice_read 由后端启动时 ORM 自动建，不写 DDL
--
-- 本脚本可重复执行（全部 WHERE NOT EXISTS 幂等）。
-- ============================================================================

BEGIN;

-- ----------------------------------------------------------------------------
-- § 1 缺失的按钮权限码
--
-- 证据：后端 app/plugin/module_xinlan 去重引用 66 个 module_xinlan:* 码，
--       活库 sys_menu 只登记 50 个，差额恰好是下面 5 个：
--         module_xinlan:order:query/create/update/delete（order/controller.py）
--         module_xinlan:sync:query（integration/controller.py，
--             即「数据同步中心 / 数据快照 / 导出 CSV」三个只读接口）
--       现状只有超管账号能访问（超管绕过校验），任何普通角色点这三处都会 403。
--
-- 口径：name/order/uuid/hidden 沿用同模块既有行（285~402）的写法；
--       type=3（按钮）、parent_id 留空、status='0'、tenant_id='1'。
-- ----------------------------------------------------------------------------
INSERT INTO public.sys_menu
    (name, type, "order", permission, icon, route_name, route_path, component_path,
     redirect, hidden, keep_alive, always_show, title, params, affix, parent_id,
     uuid, status, description, created_time, updated_time, tenant_id)
SELECT v.name, 3, v.order, v.permission, NULL, NULL, NULL, NULL,
       NULL, TRUE, FALSE, FALSE, v.title, NULL, FALSE, NULL,
       v.uuid, '0', v.description, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, '1'
FROM (VALUES
    ('XinlanOrderQuery',  349, 'module_xinlan:order:query',  'xinlan-order-query',  '订单查询',   '查询订单与销售订单'),
    ('XinlanOrderCreate', 350, 'module_xinlan:order:create', 'xinlan-order-create', '订单新增',   '新增订单'),
    ('XinlanOrderUpdate', 351, 'module_xinlan:order:update', 'xinlan-order-update', '订单修改',   '修改订单'),
    ('XinlanOrderDelete', 352, 'module_xinlan:order:delete', 'xinlan-order-delete', '订单停用',   '删除/停用订单'),
    ('XinlanSyncQuery',   353, 'module_xinlan:sync:query',   'xinlan-sync-query',   '数据同步查询', '查看迁移作业日志、数据快照与导出 CSV（只读）')
) AS v(name, "order", permission, uuid, title, description)
WHERE NOT EXISTS (SELECT 1 FROM public.sys_menu m WHERE m.uuid = v.uuid);

-- 框架侧同一个问题：PATCH /role/permission/setting（保存角色授权）要求
-- module_system:role:permission，但该码在 sys_menu 里从未登记（全库比对：
-- 后端引用 86 个 module_system:* 码，库里 81 个，缺 7 个，其中只有这一码是
-- 本次「权限管理」页要用的）。作为「角色管理」(id=212) 的第 8 个子按钮补上。
INSERT INTO public.sys_menu
    (name, type, "order", permission, hidden, keep_alive, always_show, title,
     affix, parent_id, uuid, status, description, created_time, updated_time, tenant_id)
SELECT '配置角色权限', 3, 8, 'module_system:role:permission',
       FALSE, FALSE, FALSE, '配置角色权限',
       FALSE, 212, 'system-role-permission', '0', '保存角色的菜单/按钮授权',
       CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, '1'
WHERE NOT EXISTS (SELECT 1 FROM public.sys_menu m
                  WHERE m.permission = 'module_system:role:permission'
                    AND m.parent_id = 212);

-- 授给「管理员角色」(role_id=1)，使权限矩阵里这 5 行对该角色是「已勾选」的真实状态
INSERT INTO public.sys_role_menus (tenant_id, role_id, menu_id)
SELECT '1', 1, m.id
FROM public.sys_menu m
WHERE m.uuid IN ('xinlan-order-query','xinlan-order-create','xinlan-order-update',
                 'xinlan-order-delete','xinlan-sync-query','system-role-permission')
  AND NOT EXISTS (SELECT 1 FROM public.sys_role_menus rm
                  WHERE rm.role_id = 1 AND rm.menu_id = m.id);

-- ----------------------------------------------------------------------------
-- § 2 运行参数（sys_param）
--
-- 这些键此后由后端和设置页读写；config_type=false 表示非内置、可改。
-- 键名符合 params/schema.py 的校验：小写字母开头，仅 [a-z0-9_.-]。
--
-- 关于 xinlan_confirm_before_formal_schedule 默认 false：
--   2026-09-20 已定口径「一次点击即正式排产并锁定资源」，删除了预排环节与
--   未锁定弹窗（见 plan-schedule 的 apsConfirmTrialBtn 直排路径），
--   因此该开关默认保持关闭，需要时由业务在页面上打开。
-- ----------------------------------------------------------------------------
INSERT INTO public.sys_param
    (config_name, config_key, config_value, config_type, status, description, tenant_id, uuid, created_time, updated_time)
SELECT v.config_name, v.config_key, v.config_value, FALSE, '0', v.description, '1', v.config_key, now(), now()
FROM (VALUES
    -- 审计日志保留
    ('操作日志保留天数',   'xinlan_log_retention_days',        '90',   '清理任务删除 sys_log 中早于该天数的操作日志；0 表示不清理'),
    ('操作日志自动清理',   'xinlan_log_cleanup_enabled',       'true', '每日 04:10 定时清理过期操作日志的总开关'),
    -- 高风险二次确认
    ('高风险二次确认',     'xinlan_confirm_high_risk_enabled', 'true', '高风险操作二次确认总开关（关闭时下面各项均不生效）'),
    ('下发MES前二次确认',  'xinlan_confirm_before_dispatch',   'true', 'MES 下发前是否弹窗确认'),
    ('正式排产前二次确认', 'xinlan_confirm_before_formal_schedule', 'false', '正式排产前是否弹窗确认（按 2026-09 已定口径默认关闭）'),
    ('解锁必须填原因',     'xinlan_unlock_reason_required',    'true', '解锁计划时是否强制填写原因（同时要求后端校验）'),
    -- 登录安全
    ('登录失败锁定',       'xinlan_login_lock_enabled',        'true', '连续登录失败后临时锁定账号（计数存 Redis，到期自动解锁）'),
    ('登录失败允许次数',   'xinlan_login_max_fail_attempts',   '5',    '触发锁定的连续失败次数'),
    ('登录锁定时长(分钟)', 'xinlan_login_lock_minutes',        '30',   '锁定时长（分钟），到期自动解锁')
) AS v(config_name, config_key, config_value, description)
WHERE NOT EXISTS (SELECT 1 FROM public.sys_param p WHERE p.config_key = v.config_key);

-- ----------------------------------------------------------------------------
-- § 3 站内公告的按用户已读状态：不需要手写 DDL
--
-- 证据：sys_notice 只有 title/type/content 三个业务列，全仓无任何
--       notice_read / 收件人 / is_read 模型（grep 0 命中），
--       所以消息中心的「已读」目前只能记在浏览器 localStorage 里。
--       本次在 notice 模块新增 NoticeReadModel → 表 sys_notice_read，
--       由后端启动时的 ORM create_all（app/scripts/initialize.py:59 →
--       app/core/database.py:112）自动建立；手写 DDL 若与模型有任何出入，
--       create_all 会因为「表已存在」而跳过，反而留下列不匹配，故此处不建表。
-- ----------------------------------------------------------------------------
COMMIT;

-- ============================================================================
-- 复核（只读）
-- ============================================================================
SELECT permission AS 权限码, name AS 名称, "order" AS 序号, uuid
  FROM public.sys_menu
 WHERE uuid IN ('xinlan-order-query','xinlan-order-create','xinlan-order-update',
                'xinlan-order-delete','xinlan-sync-query')
 ORDER BY "order";

SELECT count(*) AS 管理员角色已授xinlan权限数
  FROM public.sys_role_menus rm JOIN public.sys_menu m ON m.id = rm.menu_id
 WHERE rm.role_id = 1 AND m.permission LIKE 'module_xinlan:%';

SELECT config_key AS 参数键, config_value AS 值, config_name AS 名称
  FROM public.sys_param WHERE config_key LIKE 'xinlan_%' ORDER BY config_key;

SELECT count(*) AS 公告已读表行数 FROM public.sys_notice_read;
