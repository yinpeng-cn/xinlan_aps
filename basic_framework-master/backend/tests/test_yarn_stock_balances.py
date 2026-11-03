"""Book balances, usable stock and missing records must remain distinct."""
import asyncio
from decimal import Decimal
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from app.plugin.module_xinlan.yarn.crud import YarnCRUD
from app.plugin.module_xinlan.yarn.model import LeftoverYarnLotModel


def test_real_pg_book_usable_zero_missing_and_demo_isolation():
    async def run():
        engine=create_async_engine('postgresql+asyncpg://postgres:purchase-tests-only@127.0.0.1:55463/purchase_tests')
        try:
            async with engine.begin() as schema_connection:
                await schema_connection.run_sync(lambda c: LeftoverYarnLotModel.__table__.create(c,checkfirst=True))
            async with engine.connect() as connection:
                transaction=await connection.begin()
                try:
                    assert await connection.scalar(text('select current_database()'))=='purchase_tests'
                    async with AsyncSession(bind=connection) as db:
                        await db.execute(text('CREATE SCHEMA IF NOT EXISTS stg'))
                        await db.execute(text('CREATE TABLE IF NOT EXISTS stg.stg_raw_d_yarnprofile(yarnstyle text)'))
                        await db.execute(text("INSERT INTO stg.stg_raw_d_yarnprofile(yarnstyle) VALUES ('STOCK-1'),('STOCK-2'),('STOCK-3'),('STOCK-4'),(' stock-1 ')"))
                        await db.execute(text('CREATE TABLE IF NOT EXISTS stg.stg_raw_srm_prod_yarnuse(yarnstyle text)'))
                        await db.execute(text("INSERT INTO stg.stg_raw_srm_prod_yarnuse(yarnstyle) VALUES ('STOCK-6')"))
                        # Yarn-domain use is included; sales-order-only material is not.
                        for i,source in [(1,'ERP'),(2,'ERP'),(3,'ERP'),(4,' mock '),(5,'ERP'),(6,'ERP')]:
                            await db.execute(text("INSERT INTO xinlan_material(id,tenant_id,material_code,material_name,material_type,source_system) VALUES(:id,'stock-contract',:code,'Verification','YARN',:source)"),dict(id=9906000+i,code='STOCK-'+str(i),source=source))
                        lots=[(1,1,100,'AVAILABLE','QUALIFIED','WMS','REAL'),(2,1,50,'AVAILABLE','PENDING','WMS','PENDING'),
                              (3,1,20,'FROZEN','QUALIFIED','WMS','FROZEN'),(4,1,80,'AVAILABLE','QUALIFIED','WMS-PICKED','PICK'),
                              (5,1,999,'AVAILABLE','QUALIFIED','WMS','SEED-MOCK'),(6,1,888,'AVAILABLE','QUALIFIED',' simulation ','SEED'),
                              (7,2,0,'AVAILABLE','QUALIFIED','WMS','ZERO'),(8,1,60,'AVAILABLE','QUALIFIED','WMS-RETURN','RETURN-RECEIPT'),
                              (9,5,500,'AVAILABLE','QUALIFIED','WMS','ORDER-ONLY')]
                        for i,material,qty,status,quality,source,lot in lots:
                            await db.execute(text("INSERT INTO xinlan_inventory_lot(id,tenant_id,material_id,lot_no,on_hand_qty,status,quality_status,source_system) VALUES(:id,'stock-contract',:material,:lot,:qty,:status,:quality,:source)"),dict(id=9906000+i,material=9906000+material,lot=lot,qty=qty,status=status,quality=quality,source=source))
                        for i,lot,qty,quality in [(1,'LY-STOCK-1',100,'QUALIFIED'),(2,'RETURN-REAL',20,'QUALIFIED'),(3,'RETURN-PENDING',50,None)]:
                            await db.execute(text("INSERT INTO xinlan_leftover_yarn_lot(id,tenant_id,material_id,leftover_lot_no,quantity,quality_level,status,snapshot_at) VALUES(:id,'stock-contract',9906001,:lot,:qty,:quality,'AVAILABLE',CURRENT_TIMESTAMP)"),dict(id=9906000+i,lot=lot,qty=qty,quality=quality))
                        assert (await YarnCRUD.leftover_sums(db,'stock-contract'))[9906001]==20
                        balances=await YarnCRUD.stock_balances(db,'stock-contract')
                        assert balances[9906001]['book']==Decimal(170)
                        assert balances[9906001]['usable']==Decimal(100)
                        assert balances[9906001]['returned']==Decimal(60)
                        assert balances[9906002]['book']==0 and balances[9906002]['records']==1
                        assert 9906003 not in balances
                        materials=await YarnCRUD.get_yarn_materials(db,'stock-contract')
                        assert len(materials)==4
                        assert {m.material_code for m in materials}=={'STOCK-1','STOCK-2','STOCK-3','STOCK-6'}
                        assert await YarnCRUD.stock_balances(db,'another-tenant')=={}
                finally:
                    await transaction.rollback()
            async with engine.connect() as connection:
                assert await connection.scalar(text("select count(*) from xinlan_material where tenant_id='stock-contract'"))==0
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_migration_matches_barcode_and_material_and_excludes_explicit_seed():
    import psycopg
    from pathlib import Path
    sql=(Path(__file__).parents[3]/'node_red_aps_safe_migration/99_all_in_one_corrected.sql').read_text(encoding='utf-8')
    start=sql.index('WITH inb AS (',sql.index('TRUNCATE TABLE stg.stg_clean_inventory_lot;'))
    stop=sql.index('INSERT INTO stg.stg_clean_inventory_lot',start)
    query=sql[start:stop].replace('stg.stg_raw_srm_wms_yarnindtl','pg_temp.receipts').replace('stg.stg_raw_srm_wms_yarnoutdtl','pg_temp.issues').replace('stg.stg_raw_srm_wms_yarnin','pg_temp.headers')
    query+='SELECT i.yarnstyle,i.in_qty-coalesce(o.out_qty,0),i.report_res FROM inb i LEFT JOIN outb o ON o.barcode=i.barcode AND o.yarnstyle=i.yarnstyle'
    with psycopg.connect('postgresql://postgres:purchase-tests-only@127.0.0.1:55463/purchase_tests') as connection:
        connection.execute('CREATE TEMP TABLE receipts(id text,mid text,barcode text,yarnstyle text,place_name text,inqty numeric,made_date timestamp,expire timestamp,report_res text,memo text) ON COMMIT DROP')
        connection.execute('CREATE TEMP TABLE headers(id text,in_type text) ON COMMIT DROP')
        connection.execute('CREATE TEMP TABLE issues(barcode text,yarnstyle text,qty numeric,indtl_id text) ON COMMIT DROP')
        connection.execute("INSERT INTO receipts(barcode,yarnstyle,inqty,report_res,memo) VALUES ('SHARED','A',100,'合格',NULL),('SHARED','B',200,NULL,NULL),('SEED','C',999,'合格','辅助排程测试：备货入库验证'),('RETURN','D',60,'合格','原纱退库确认')")
        connection.execute("INSERT INTO issues(barcode,yarnstyle,qty) VALUES('SHARED','A',20),('SHARED','B',30)")
        connection.execute("INSERT INTO receipts(id,barcode,yarnstyle,inqty,report_res,memo) VALUES ('RA','SHARED','A',30,'合格','原纱退库')")
        connection.execute("INSERT INTO issues(barcode,yarnstyle,qty,indtl_id) VALUES('SHARED','A',10,'RA')")
        rows={row[0]:row[1:] for row in connection.execute(query)}
        assert rows=={'A':(Decimal(80),'合格'),'B':(Decimal(170),None)}
        connection.rollback()


def test_only_actual_returns_populate_cone_ledger_and_keep_pending_quality():
    import psycopg
    from pathlib import Path
    sql=(Path(__file__).parents[3]/'node_red_aps_safe_migration/99_all_in_one_corrected.sql').read_text(encoding='utf-8')
    start=sql.index('WITH returned AS (',sql.index('-- APS_YARN_RETURNS_SEPARATE_V1'))
    end=sql.index('ANALYZE stg.stg_clean_leftover_yarn_lot;',start)
    query=sql[start:end]
    for before,after in [('stg.stg_raw_srm_wms_yarnindtl','pg_temp.receipts'),('stg.stg_raw_srm_wms_yarnoutdtl','pg_temp.issues'),('stg.stg_raw_srm_wms_yarnin','pg_temp.headers'),('stg.stg_clean_material','pg_temp.material'),('stg.stg_clean_leftover_yarn_lot','pg_temp.return_lots')]:
        query=query.replace(before,after)
    with psycopg.connect('postgresql://postgres:purchase-tests-only@127.0.0.1:55463/purchase_tests') as c:
        c.execute('CREATE TEMP TABLE receipts(id text,mid text,barcode text,yarnstyle text,memo text,inqty numeric,report_res text,daihao text,yarncolor text,place_name text,made_date timestamp,orderno text) ON COMMIT DROP')
        c.execute('CREATE TEMP TABLE issues(indtl_id text,yarnstyle text,qty numeric) ON COMMIT DROP')
        c.execute('CREATE TEMP TABLE headers(id text,in_type text) ON COMMIT DROP')
        c.execute('CREATE TEMP TABLE material(id bigint,material_code text) ON COMMIT DROP')
        c.execute('CREATE TEMP TABLE return_lots(id bigint,tenant_id text,tenant_name text,leftover_lot_no text,material_id bigint,quantity numeric,specification text,quality_level text,warehouse_code text,location_code text,snapshot_at timestamptz,status text,created_time timestamptz,updated_time timestamptz,version int,source_system text,source_reference text,source_order_no text) ON COMMIT DROP')
        c.execute("INSERT INTO material VALUES(1,'A'),(2,'B')")
        c.execute("INSERT INTO headers VALUES('H','生产退料')")
        c.execute("INSERT INTO receipts(id,mid,yarnstyle,inqty,report_res,memo) VALUES('R1',NULL,'A',100,'合格','原纱退库确认'),('R2','H','B',50,NULL,NULL),('NORMAL',NULL,'A',999,'合格','采购入库'),('SEED',NULL,'A',999,'合格','辅助排程测试：备货入库原纱退库')")
        c.execute("INSERT INTO issues VALUES('R1','A',20)")
        c.execute(query)
        rows=c.execute('SELECT leftover_lot_no,quantity,quality_level,source_system FROM return_lots ORDER BY leftover_lot_no').fetchall()
        assert rows==[('RET-R1',Decimal(80),'QUALIFIED','WMS-RETURN'),('RET-R2',Decimal(50),'PENDING','WMS-RETURN')]
        c.rollback()
