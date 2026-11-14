-- 将历史工艺绑定中的占位负责人恢复为实际操作账号姓名。
-- 仅处理能通过 created_id 关联到 sys_user 的记录；无法关联的记录保留原值，避免猜测负责人。
UPDATE public.xinlan_production_order_process_binding b
SET technical_owner_name = u.name,
    updated_time = CURRENT_TIMESTAMP,
    version = COALESCE(b.version, 0) + 1
FROM public.sys_user u
WHERE b.tenant_id = u.tenant_id
  AND COALESCE(b.created_id, b.updated_id) = u.id
  AND NULLIF(TRIM(u.name), '') IS NOT NULL
  AND b.technical_owner_name IN ('待技术部登记', '模拟数据（待技术部登记）');

-- 核对仍未登记的历史记录：这些记录通常没有创建人审计 ID，需人工指定负责人。
-- SELECT b.id, b.production_order_id, b.technical_owner_name, b.created_id
-- FROM public.xinlan_production_order_process_binding b
-- WHERE b.technical_owner_name IN ('待技术部登记', '模拟数据（待技术部登记）');
