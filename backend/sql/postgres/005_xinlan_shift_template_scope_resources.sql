-- 班次模板适用范围与真实资源选择。
-- 旧模板保持 scope_code=NULL、资源空数组，不自动扩大适用范围。
ALTER TABLE IF EXISTS public.xinlan_shift_template
  ADD COLUMN IF NOT EXISTS scope_code VARCHAR(32),
  ADD COLUMN IF NOT EXISTS dye_machine_codes JSON NOT NULL DEFAULT '[]'::json;

COMMENT ON COLUMN public.xinlan_shift_template.scope_code
  IS '适用范围：WS-DY-01/02/03/04、WEAVING、ALL；NULL 表示升级前未配置范围的旧模板';
COMMENT ON COLUMN public.xinlan_shift_template.dye_machine_codes
  IS '班次模板选中的真实染色设备编码列表（xinlan_machine.machine_code）';
COMMENT ON COLUMN public.xinlan_shift_template.dye_workshop_codes
  IS '旧版兼容字段：曾误作染色线保存车间编码；新版仅保存由 scope/resource 推导的车间编码';
