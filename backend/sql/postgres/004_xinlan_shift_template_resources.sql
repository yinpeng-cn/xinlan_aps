-- 班次模板资源范围：染色线必选，织机类型及数量待客户确认后启用。
ALTER TABLE IF EXISTS public.xinlan_shift_template
  ADD COLUMN IF NOT EXISTS dye_workshop_codes JSON NOT NULL DEFAULT '[]'::json,
  ADD COLUMN IF NOT EXISTS loom_type_quantities JSON NOT NULL DEFAULT '[]'::json;

COMMENT ON COLUMN public.xinlan_shift_template.dye_workshop_codes
  IS '班次模板适用的染色车间编码列表；当前允许片染车间、片染二车间';
COMMENT ON COLUMN public.xinlan_shift_template.loom_type_quantities
  IS '织机类型数量列表，元素格式为 {loom_type, quantity}；客户词表确认前保持空数组';
