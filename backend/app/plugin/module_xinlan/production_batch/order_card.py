"""Shared ERP order-card selection for summary and detail queries."""

# JCOLOR is stored in warp_color. Never substitute product defaults or WCOLOR.
# Legacy rows without a source key may use only an unambiguous order/product card.
ORDER_CARD_SELECT = """
    SELECT product_spec, ends_per_dent, warp_color, warp_yarns, weft_yarns,
           reed_spec, loom_width
    FROM (
        SELECT oo.*, COUNT(*) OVER () AS matching_cards
        FROM public.xinlan_original_order oo
        WHERE oo.tenant_id = po.tenant_id AND oo.order_no = so.sales_order_no
          AND (
              (NULLIF(TRIM(sol.source_detail_key), '') IS NOT NULL
               AND oo.source_detail_key = sol.source_detail_key)
              OR
              (NULLIF(TRIM(sol.source_detail_key), '') IS NULL
               AND oo.order_product_no = p.product_code)
          )
    ) matched
    WHERE NULLIF(TRIM(sol.source_detail_key), '') IS NOT NULL OR matching_cards = 1
    ORDER BY seq_no, id
    LIMIT 1
"""
