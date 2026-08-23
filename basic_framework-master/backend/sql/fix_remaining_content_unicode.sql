-- Repair readable Chinese content for the remaining Xinlan business tables.
-- This script does not rename columns, change primary keys, or change row counts.
-- All Chinese text uses PostgreSQL Unicode escapes so the script is ASCII-safe.

BEGIN;

DO $$
DECLARE
    target_table text;
    target_tables text[] := ARRAY[
        'xinlan_algorithm_config_version',
        'xinlan_bom_item',
        'xinlan_code_mapping',
        'xinlan_forecast_history',
        'xinlan_integration_event',
        'xinlan_integration_reconciliation',
        'xinlan_material_allocation',
        'xinlan_merge_proposal',
        'xinlan_merge_proposal_item',
        'xinlan_operation',
        'xinlan_outbox_event',
        'xinlan_process_operation',
        'xinlan_process_operation_precedence',
        'xinlan_product',
        'xinlan_product_resource_mapping',
        'xinlan_production_batch',
        'xinlan_production_order',
        'xinlan_production_report',
        'xinlan_recommendation_evidence',
        'xinlan_resource_reservation',
        'xinlan_schedule_change_audit',
        'xinlan_schedule_lock_event',
        'xinlan_schedule_plan',
        'xinlan_schedule_plan_metric',
        'xinlan_schedule_snapshot',
        'xinlan_schedule_task',
        'xinlan_split_proposal',
        'xinlan_split_proposal_item',
        'xinlan_task_precedence'
    ];
BEGIN
    FOREACH target_table IN ARRAY target_tables LOOP
        EXECUTE format(
            'UPDATE public.%I SET tenant_id = ''1'', tenant_name = U&''\7396\8574\667A\80FD''',
            target_table
        );
    END LOOP;
END $$;

UPDATE public.xinlan_algorithm_config_version
SET config_name = CASE id
    WHEN 1 THEN U&'\6392\4EA7\57FA\7840\914D\7F6E-01'
    WHEN 3 THEN U&'\6392\4EA7\57FA\7840\914D\7F6E-03'
    ELSE config_name
END,
description = CASE id
    WHEN 1 THEN U&'\7528\4E8E\65E5\5E38\6392\4EA7\7684\57FA\7840\914D\7F6E'
    WHEN 3 THEN U&'\7528\4E8E\9AD8\4FDD\771F\6392\4EA7\7684\53C2\6570\914D\7F6E'
    ELSE description
END;

UPDATE public.xinlan_operation
SET operation_name = CASE id
    WHEN 1 THEN U&'\7EC7\9020'
    WHEN 2 THEN U&'\67D3\8272'
    WHEN 3 THEN U&'\540E\6574\7406'
    WHEN 13 THEN U&'\6574\7ECF'
    WHEN 14 THEN U&'\6D46\7EB1'
    WHEN 15 THEN U&'\5305\88C5'
    ELSE operation_name
END,
description = CASE id
    WHEN 1 THEN U&'\5C06\7ECF\7EAC\7EBF\4EA4\7EC7\6210\5E03'
    WHEN 2 THEN U&'\6309\5DE5\827A\8981\6C42\5B8C\6210\67D3\8272'
    WHEN 3 THEN U&'\5B8C\6210\5E03\6599\7684\540E\5904\7406'
    WHEN 13 THEN U&'\5C06\7EBA\7EBF\6574\7406\6210\7ECF\8F7F\72B6\6001'
    WHEN 14 THEN U&'\4E3A\7ECF\7EBF\65BD\52A0\6D46\6599'
    WHEN 15 THEN U&'\5B8C\6210\6210\54C1\5305\88C5\4E0E\6807\8BC6'
    ELSE description
END;

UPDATE public.xinlan_product
SET product_name = CASE id
    WHEN 1 THEN U&'\5168\68C9\6DF1\84DD\5BB6\7EBA\5E03'
    WHEN 2 THEN U&'\5168\68C9\94F6\7070\5BB6\7EBA\5E03'
    WHEN 3 THEN U&'\5168\68C9\672C\8272\5E03'
    WHEN 10 THEN U&'\5168\68C9\5929\84DD\5E73\7EC6\5E03'
    WHEN 11 THEN U&'\5168\68C9\7070\8272\5E73\7EC6\5E03'
    WHEN 24 THEN U&'\6DA4\7EB6\6DF1\84DD\5E03'
    WHEN 25 THEN U&'\6DA4\7EB6\7070\8272\5E03'
    WHEN 26 THEN U&'\6DA4\7EB6\767D\8272\5E03'
    WHEN 27 THEN U&'\6DF7\7EBA\6DF1\84DD\5E03'
    WHEN 28 THEN U&'\6DF7\7EBA\7070\8272\5E03'
    WHEN 29 THEN U&'\6DF7\7EBA\767D\8272\5E03'
    WHEN 30 THEN U&'\7AF9\8282\7EBA\6DF1\84DD\5E03'
    WHEN 31 THEN U&'\7AF9\8282\7EBA\7070\8272\5E03'
    WHEN 32 THEN U&'\6DA4\7EB6\5E73\7EC6\6DF1\84DD\5E03'
    WHEN 33 THEN U&'\6DA4\7EB6\5E73\7EC6\7070\8272\5E03'
    WHEN 34 THEN U&'40\652F\7EBF\7EBA\5E03'
    WHEN 35 THEN U&'40\652F\7EBF\67D3\8272\5E03'
    ELSE product_name
END;

UPDATE public.xinlan_schedule_plan
SET plan_name = U&'\6392\4EA7\8BA1\5212-' || lpad(id::text, 3, '0');

UPDATE public.xinlan_schedule_plan_metric
SET metric_name = CASE metric_code
    WHEN 'ON_TIME_RATE' THEN U&'\6309\671F\4EA4\4ED8\7387'
    WHEN 'MACHINE_UTILIZATION' THEN U&'\8BBE\5907\5229\7528\7387'
    WHEN 'DELAYED_ORDER_COUNT' THEN U&'\5EF6\671F\8BA2\5355\6570'
    WHEN 'CHANGE_COUNT' THEN U&'\6392\4EA7\53D8\66F4\6B21\6570'
    WHEN 'WARNING_COUNT' THEN U&'\9884\8B66\6570\91CF'
    WHEN 'TASK_COUNT' THEN U&'\4EFB\52A1\6570\91CF'
    WHEN 'TOTAL_MINUTES' THEN U&'\603B\5DE5\65F6'
    ELSE metric_name
END,
metric_unit = CASE metric_code
    WHEN 'DELAYED_ORDER_COUNT' THEN U&'\6761'
    WHEN 'TASK_COUNT' THEN U&'\6761'
    ELSE metric_unit
END;

UPDATE public.xinlan_schedule_task
SET warning_text = U&'\7269\6599\77ED\7F3A\FF0C\8BF7\786E\8BA4\5230\8D27\8BA1\5212'
WHERE warning_text IS NOT NULL;

UPDATE public.xinlan_schedule_lock_event
SET reason_text = CASE reason_code
    WHEN 'FREEZE_WINDOW' THEN U&'\8FDB\5165\51BB\7ED3\7A97\53E3\FF0C\8BA1\5212\6682\4E0D\5141\8BB8\8C03\6574'
    WHEN 'MATERIAL_DELAY' THEN U&'\5173\952E\7269\6599\5EF6\8FDF\5230\8D27'
    WHEN 'MANUAL' THEN U&'\4EBA\5DE5\9501\5B9A\FF0C\7B49\5F85\6392\4EA7\786E\8BA4'
    ELSE reason_text
END;

UPDATE public.xinlan_schedule_change_audit
SET reason_text = CASE change_type
    WHEN 'MATERIAL_WARNING' THEN U&'\7269\6599\77ED\7F3A\5BFC\81F4\4EFB\52A1\8C03\6574'
    WHEN 'RESOURCE_CHANGE' THEN U&'\8BBE\5907\8D44\6E90\8C03\6574'
    ELSE reason_text
END;

UPDATE public.xinlan_split_proposal
SET confirmed_reason = U&'\62C6\5206\540E\53EF\5206\914D\5230\4E0D\540C\8BBE\5907\FF0C\9884\8BA1\6309\671F\5B8C\6210'
WHERE confirmed_reason IS NOT NULL;

UPDATE public.xinlan_merge_proposal
SET confirmed_reason = U&'\5408\5E76\540E\5DE5\827A\4E00\81F4\FF0C\53EF\51CF\5C11\8BBE\5907\5207\6362\6B21\6570'
WHERE confirmed_reason IS NOT NULL;

UPDATE public.xinlan_recommendation_evidence
SET feature_json = jsonb_set(
    COALESCE(feature_json, '{}'::jsonb),
    '{reason}',
    to_jsonb(CASE target_type
        WHEN 'BATCH' THEN U&'\540C\4EA7\54C1\5386\53F2\6279\6B21\4F7F\7528\76F8\540C\8BBE\5907\FF0C\5EFA\8BAE\4F18\5148\5B89\6392'
        WHEN 'MATERIAL' THEN U&'\67D3\6599\5E93\5B58\4E0D\8DB3\FF0C\5EFA\8BAE\4F18\5148\91C7\8D2D\5E76\786E\8BA4\5230\8D27'
        ELSE U&'\6839\636E\5386\53F2\6570\636E\751F\6210\63A8\8350'
    END),
    true
)
WHERE feature_json IS NOT NULL;

UPDATE public.xinlan_forecast_history
SET suggestion_json = jsonb_set(
    COALESCE(suggestion_json, '{}'::jsonb),
    '{suggestion}',
    to_jsonb(CASE feasibility
        WHEN 'FEASIBLE' THEN U&'\5EFA\8BAE\6309\5F53\524D\65B9\6848\6267\884C\FF0C\5E76\5173\6CE8\7269\6599\5230\8D27'
        WHEN 'CRITICAL' THEN U&'\5EFA\8BAE\4F18\5148\8865\5145\7269\6599\FF0C\518D\786E\8BA4\6392\4EA7\65E5\671F'
        ELSE U&'\8BF7\7ED3\5408\8BBE\5907\8D1F\8377\548C\7269\6599\72B6\6001\786E\8BA4'
    END),
    true
);

COMMIT;
