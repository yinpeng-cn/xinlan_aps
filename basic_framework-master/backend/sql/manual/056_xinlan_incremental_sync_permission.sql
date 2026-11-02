-- Only an explicitly authorized operator may trigger the factory-wide ETL.
BEGIN;
INSERT INTO public.sys_menu
    (name, type, "order", permission, icon, route_name, route_path, component_path,
     redirect, hidden, keep_alive, always_show, title, params, affix, parent_id,
     uuid, status, description, created_time, updated_time, tenant_id)
SELECT 'XinlanSyncExecute', 3, 358, 'module_xinlan:sync:execute', NULL, NULL, NULL, NULL,
       NULL, TRUE, FALSE, FALSE, '执行运营数据增量同步', NULL, FALSE, NULL,
       'xinlan-sync-execute', '0', '触发Node-RED增量抽取和业务表回写并查询任务结果', now(), now(), '1'
WHERE NOT EXISTS (SELECT 1 FROM public.sys_menu WHERE uuid='xinlan-sync-execute');

INSERT INTO public.sys_role_menus (tenant_id, role_id, menu_id)
SELECT '1', 1, m.id FROM public.sys_menu m
WHERE m.uuid='xinlan-sync-execute'
  AND NOT EXISTS (SELECT 1 FROM public.sys_role_menus rm WHERE rm.role_id=1 AND rm.menu_id=m.id);
COMMIT;
