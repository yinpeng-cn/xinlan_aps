-- Xinlan V3.3.21 yarn prototype data.
-- Rebuilds only yarn master, yarn inventory, yarn transit, leftover and purchase data.
-- This keeps the 27 rows and the 7/14/30-day relationships from the high-fidelity page.
-- System users, permissions, tenants and non-yarn business data are untouched.

BEGIN;

-- Keep a recovery snapshot of the yarn tables before this focused rebuild.
CREATE TABLE IF NOT EXISTS public.xinlan_yarn_high_fidelity_backup_20260819 (
    table_name varchar(128) PRIMARY KEY,
    backed_up_at timestamptz NOT NULL DEFAULT now(),
    row_data jsonb NOT NULL
);
DO $$
DECLARE item record;
DECLARE rows jsonb;
BEGIN
    FOR item IN
        SELECT unnest(ARRAY[
            'xinlan_material', 'xinlan_inventory_lot', 'xinlan_in_transit_stock',
            'xinlan_leftover_yarn_lot', 'xinlan_purchase_requirement'
        ]) AS table_name
    LOOP
        IF NOT EXISTS (SELECT 1 FROM public.xinlan_yarn_high_fidelity_backup_20260819 b WHERE b.table_name = item.table_name) THEN
            EXECUTE format('SELECT coalesce(jsonb_agg(to_jsonb(t)), ''[]''::jsonb) FROM public.%I t', item.table_name) INTO rows;
            INSERT INTO public.xinlan_yarn_high_fidelity_backup_20260819(table_name, row_data)
            VALUES (item.table_name, rows);
        END IF;
    END LOOP;
END $$;

-- Position is used only to map the existing 27 yarn rows onto the 27 prototype rows.
WITH target(pos, code, name, spec, supplier, stock, leftover, demand7, demand14, demand30) AS (
    VALUES
      (1,'YS-JC40S2-001','精梳棉','JC40S/2 本白','山东鲁泰纺纱',3280,90,1780,3460,6940),
      (2,'YS-TC32S-014','涤棉混纺纱','T/C32S 深蓝','江苏华纺',2460,0,1860,2980,6550),
      (3,'YS-OE16S-006','气流纺棉纱','OE16S 黑色','安徽华茂',6820,180,2120,3980,8210),
      (4,'YS-C21S-021','普梳棉纱','C21S 米白','河南新野纺织',4510,220,1120,2240,4820),
      (5,'YS-T150D-011','涤纶长丝','150D/48F 灰色','桐昆集团',3880,70,1680,2880,6020),
      (6,'YS-C32S-028','普梳棉纱','C32S 卡其','魏桥纺织',5240,130,1260,2490,5180),
      (7,'YS-R40S-033','粘胶纱','R40S 酒红','赛得利纤维',1980,40,980,2160,4480),
      (8,'YS-TC45S-039','涤棉混纺纱','T/C45S 浅蓝','江苏大生集团',7620,260,1640,3340,7100),
      (9,'YS-SP40D-045','氨纶丝','40D 本白','华峰化学',1140,25,460,920,1920),
      (10,'YS-C10S-052','粗支棉纱','C10S 墨绿','天虹纺织',2860,110,860,1750,3720),
      (11,'YS-L40S-057','亚麻棉混纺','L/C40S 原色','浙江金鹰',1720,30,760,1640,3540),
      (12,'YS-C60S-063','精梳棉纱','JC60S 本白','山东鲁泰纺纱',6140,150,1180,2380,5060),
      (13,'YS-T300D-068','涤纶低弹丝','300D/96F 藏青','浙江恒逸',4600,80,1950,3900,8450),
      (14,'YS-V30S-072','涤粘混纺纱','T/R30S 中灰','江苏阳光纺织',3350,60,1600,3160,6820),
      (15,'YS-BAM40S-076','竹纤维纱','B40S 象牙白','唐山三友',2180,45,980,2060,4580),
      (16,'YS-NY70D-081','锦纶丝','70D/24F 黑色','浙江锦盛',1340,0,720,1510,3260),
      (17,'YS-MOD40S-085','莫代尔纱','M40S 浅杏','赛得利纤维',5050,140,1320,2640,5620),
      (18,'YS-CO32S-089','有机棉纱','OC32S 原白','新疆溢达纺织',2780,75,1420,2910,6280),
      (19,'YS-PVA20S-093','维纶纱','PVA20S 本白','安徽皖维',1860,35,920,1880,4020),
      (20,'YS-REC150D-097','再生涤纶丝','rPET150D/48F 军绿','福建百宏',6400,200,1730,3510,7460),
      (21,'YS-C32D-101','弹力棉纱组合','C32S+40D 深靛蓝','浙江华孚色纺',3850,0,3375,3375,3375),
      (22,'YS-JC40S-102','精梳棉纱','JC40S 雾灰','山东鲁泰纺纱',1880,0,1463,1463,1463),
      (23,'YS-RC21S-103','再生棉纱','RC21S 军绿','福建百宏',2057,0,2337,2337,2337),
      (24,'YS-CO40S-112','有机棉纱','OC40S 原白','新疆溢达纺织',620,0,1062,1062,1062),
      (25,'YS-JC50S-118','高支精梳棉纱','JC50S 墨蓝','山东鲁泰纺纱',2500,0,968,968,968),
      (26,'YS-C21C16-121','工装棉纱组合','C21S/C16S 铁灰','河南新野纺织',2800,0,1274,1274,1274),
      (27,'YS-C16S-124','粗支棉纱','C16S 橄榄绿','天虹纺织',200,0,1180,1180,1180)
), ranked AS (
    SELECT id, row_number() OVER (ORDER BY id) AS pos
    FROM public.xinlan_material
    WHERE tenant_id = '1' AND material_type = 'YARN'
)
UPDATE public.xinlan_material m
SET material_code = target.code, material_name = target.name, specification = target.spec,
    source_system = target.supplier, source_version = 'V3.3.21-HF-YARN',
    tenant_name = '玖蕴智能', status = 'ACTIVE', updated_time = now()
FROM ranked JOIN target ON target.pos = ranked.pos
WHERE m.id = ranked.id;

-- Remove only yarn facts so the prototype quantities are not mixed with older test rows.
DELETE FROM public.xinlan_purchase_requirement
WHERE material_id IN (SELECT id FROM public.xinlan_material WHERE tenant_id = '1' AND material_type = 'YARN');
DELETE FROM public.xinlan_in_transit_stock
WHERE material_id IN (SELECT id FROM public.xinlan_material WHERE tenant_id = '1' AND material_type = 'YARN');
DELETE FROM public.xinlan_leftover_yarn_lot
WHERE material_id IN (SELECT id FROM public.xinlan_material WHERE tenant_id = '1' AND material_type = 'YARN');
DELETE FROM public.xinlan_inventory_lot
WHERE material_id IN (SELECT id FROM public.xinlan_material WHERE tenant_id = '1' AND material_type = 'YARN');

-- One qualified lot per yarn keeps account stock deterministic and easy to inspect.
WITH target(pos, stock) AS (
    VALUES (1,3280),(2,2460),(3,6820),(4,4510),(5,3880),(6,5240),(7,1980),(8,7620),(9,1140),
           (10,2860),(11,1720),(12,6140),(13,4600),(14,3350),(15,2180),(16,1340),(17,5050),
           (18,2780),(19,1860),(20,6400),(21,3850),(22,1880),(23,2057),(24,620),(25,2500),(26,2800),(27,200)
), ranked AS (
    SELECT id, row_number() OVER (ORDER BY id) AS pos
    FROM public.xinlan_material WHERE tenant_id = '1' AND material_type = 'YARN'
)
INSERT INTO public.xinlan_inventory_lot
  (tenant_id, tenant_name, lot_no, material_id, warehouse_code, location_code, on_hand_qty,
   quality_status, snapshot_at, source_system, source_version, status)
SELECT '1','玖蕴智能','YARN-LOT-' || lpad(target.pos::text,3,'0'),ranked.id,'原料一库',
       'A-' || lpad(target.pos::text,3,'0'),target.stock,'QUALIFIED',now(),'WMS','V3.3.21-HF-YARN','AVAILABLE'
FROM ranked JOIN target ON target.pos = ranked.pos;

-- Leftover yarn is included in available inventory, as in the prototype.
WITH target(pos, qty) AS (
    VALUES (1,90),(2,0),(3,180),(4,220),(5,70),(6,130),(7,40),(8,260),(9,25),(10,110),(11,30),
           (12,150),(13,80),(14,60),(15,45),(16,0),(17,140),(18,75),(19,35),(20,200),(21,0),(22,0),(23,0),(24,0),(25,0),(26,0),(27,0)
), ranked AS (
    SELECT id, row_number() OVER (ORDER BY id) AS pos
    FROM public.xinlan_material WHERE tenant_id = '1' AND material_type = 'YARN'
)
INSERT INTO public.xinlan_leftover_yarn_lot
  (tenant_id, tenant_name, leftover_lot_no, material_id, quantity, specification, quality_level,
   warehouse_code, location_code, snapshot_at, status)
SELECT '1','玖蕴智能','TUBE-LEG-' || lpad(target.pos::text,3,'0'),ranked.id,target.qty,m.specification,
       'A','回丝库','回丝区-' || lpad(target.pos::text,3,'0'),now(),'AVAILABLE'
FROM ranked JOIN target ON target.pos = ranked.pos
JOIN public.xinlan_material m ON m.id = ranked.id
WHERE target.qty > 0;

-- Three dated requirements per yarn make 7/14/30-day demand reproducible.
WITH target(pos, d7, d14, d30) AS (
    VALUES (1,1780,3460,6940),(2,1860,2980,6550),(3,2120,3980,8210),(4,1120,2240,4820),(5,1680,2880,6020),(6,1260,2490,5180),(7,980,2160,4480),(8,1640,3340,7100),(9,460,920,1920),(10,860,1750,3720),(11,760,1640,3540),(12,1180,2380,5060),(13,1950,3900,8450),(14,1600,3160,6820),(15,980,2060,4580),(16,720,1510,3260),(17,1320,2640,5620),(18,1420,2910,6280),(19,920,1880,4020),(20,1730,3510,7460),(21,3375,3375,3375),(22,1463,1463,1463),(23,2337,2337,2337),(24,1062,1062,1062),(25,968,968,968),(26,1274,1274,1274),(27,1180,1180,1180)
), ranked AS (
    SELECT id, row_number() OVER (ORDER BY id) AS pos
    FROM public.xinlan_material WHERE tenant_id = '1' AND material_type = 'YARN'
), expanded AS (
    SELECT ranked.id, target.pos, 1 AS stage, target.d7 AS qty FROM ranked JOIN target ON target.pos = ranked.pos
    UNION ALL SELECT ranked.id, target.pos, 2, target.d14 - target.d7 FROM ranked JOIN target ON target.pos = ranked.pos
    UNION ALL SELECT ranked.id, target.pos, 3, target.d30 - target.d14 FROM ranked JOIN target ON target.pos = ranked.pos
)
INSERT INTO public.xinlan_purchase_requirement
  (tenant_id, tenant_name, requirement_no, material_id, batch_id, generated_plan_id,
   gross_required_qty, available_qty, shortage_qty, suggested_purchase_qty, received_qty,
   required_at, suggested_order_at, status)
SELECT '1','玖蕴智能','YARN-REQ-' || lpad(pos::text,3,'0') || '-' || stage, id,NULL,NULL,
       qty,0,GREATEST(0,qty),qty,0,
       current_date + CASE stage WHEN 1 THEN 3 WHEN 2 THEN 10 ELSE 20 END,
       now(),CASE stage WHEN 1 THEN 'CONFIRMED' WHEN 2 THEN 'SENT' ELSE 'PROPOSED' END
FROM expanded
WHERE qty > 0;

-- Prototype procurement list: delayed and partially received cases remain visible.
WITH transit(code, supplier, qty, received, day_offset, state, scope, order_no) AS (
    VALUES
      ('YS-RC21S-103','福建百宏',160,0,-6,'SHIPPED','GENERAL',NULL),
      ('YS-RC21S-103','福建百宏',160,0,-4,'SHIPPED','GENERAL',NULL),
      ('YS-CO40S-112','新疆溢达纺织',260,0,-6,'SHIPPED','DEDICATED','MO2607112'),
      ('YS-CO40S-112','新疆溢达纺织',260,0,-4,'SHIPPED','DEDICATED','MO2607112'),
      ('YS-C16S-124','天虹纺织',600,0,-7,'SHIPPED','DEDICATED','MO2607124'),
      ('YS-C16S-124','天虹纺织',600,0,-1,'SHIPPED','DEDICATED','MO2607124'),
      ('YS-SP40D-045','华峰化学',500,260,-10,'DELAYED','GENERAL',NULL),
      ('YS-CO32S-089','新疆溢达纺织',1000,650,-9,'DELAYED','GENERAL',NULL)
)
INSERT INTO public.xinlan_in_transit_stock
  (tenant_id, tenant_name, shipment_no, purchase_order_no, material_id, supplier_code,
   quantity, expected_arrival_at, actual_received_qty, status, source_system, source_version)
SELECT '1','玖蕴智能','YARN-ASN-' || row_number() OVER (), 'YARN-PO-' || row_number() OVER (),
       m.id,t.supplier,t.qty,current_date + t.day_offset,t.received,t.state,'ERP','V3.3.21-HF-YARN'
FROM transit t JOIN public.xinlan_material m ON m.material_code=t.code AND m.tenant_id='1';

COMMIT;

-- Verification:
-- SELECT count(*) FROM public.xinlan_material WHERE tenant_id='1' AND material_type='YARN';
-- SELECT count(*) FROM public.xinlan_purchase_requirement WHERE requirement_no LIKE 'YARN-REQ-%';
