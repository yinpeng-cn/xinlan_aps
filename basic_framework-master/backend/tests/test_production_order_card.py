"""Execute shared card matching SQL against PostgreSQL, including legacy ambiguity."""
import psycopg
from app.plugin.module_xinlan.production_batch.order_card import ORDER_CARD_SELECT


def test_card_matching_preserves_detail_identity_and_legacy_uniqueness():
    with psycopg.connect('postgresql://postgres:purchase-tests-only@127.0.0.1:55463/purchase_tests') as db:
        db.execute("CREATE TEMP TABLE cards (id int, tenant_id text, order_no text, source_detail_key text, order_product_no text, seq_no int, product_spec text, ends_per_dent int, warp_color text, warp_yarns jsonb, weft_yarns jsonb)")
        db.execute("INSERT INTO cards VALUES (1,'t','O','K1','P',1,'s',2,'black',null,null),(2,'t','O','K2','P',2,'s',2,'blue',null,null),(3,'t','L',null,'P',1,'s',2,'legacy',null,null),(4,'other','L',null,'P',1,'s',2,'wrong tenant',null,null)")
        query = "SELECT card.warp_color FROM (SELECT %s::text tenant_id) po CROSS JOIN (SELECT %s::text sales_order_no) so CROSS JOIN (SELECT %s::text source_detail_key) sol CROSS JOIN (SELECT %s::text product_code) p LEFT JOIN LATERAL (" + ORDER_CARD_SELECT.replace('public.xinlan_original_order', 'pg_temp.cards') + ") card ON true"
        for order,key,product,expected in [('O','K2','P','blue'),('O',None,'P',None),('O','missing','P',None),('L',None,'P','legacy'),('L','','P','legacy'),('L',None,'other',None)]:
            assert db.execute(query,('t',order,key,product)).fetchone()[0] == expected
        db.rollback()
