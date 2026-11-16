-- Only repair units supported by the exact ERP order-detail route and a
-- metre-denominated production order. Never infer units from product names.
-- Does not change task windows, reservations, capacity or fixed cycle values.
UPDATE public.xinlan_process_operation po
SET quantity_unit = 'M', updated_time = now(), version = coalesce(po.version, 0) + 1
FROM public.xinlan_process_route r
WHERE po.tenant_id = r.tenant_id AND po.route_id = r.id
  AND r.source_system = 'ERP'
  AND nullif(trim(po.quantity_unit), '') IS NULL
  AND EXISTS (
      SELECT 1 FROM public.xinlan_original_order oo
      JOIN public.xinlan_product p ON p.tenant_id=oo.tenant_id
        AND upper(trim(p.product_code))=upper(trim(oo.order_product_no))
      JOIN public.xinlan_sales_order_line sol ON sol.tenant_id=oo.tenant_id
        AND sol.source_detail_key=oo.source_detail_key AND sol.product_id=p.id
      JOIN public.xinlan_production_order prod ON prod.tenant_id=sol.tenant_id
        AND prod.sales_order_line_id=sol.id
      WHERE oo.tenant_id=r.tenant_id AND oo.source_detail_key=r.source_version
        AND p.id=r.product_id AND upper(trim(prod.quantity_unit)) IN ('M','米')
  );
