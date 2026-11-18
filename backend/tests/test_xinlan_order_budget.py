from decimal import Decimal
import pytest
from app.plugin.module_xinlan.production_batch.quantity_budget import evaluate_order_budget
ORDER={'id':1,'production_order_no':'PO1','quantity':Decimal('1000')}
def batch(i,q,status='READY'):
    return {'id':i,'quantity':q,'status':status}
@pytest.mark.parametrize('status',['READY','SCHEDULED','RUNNING','IN_PROGRESS','COMPLETED','DONE'])
def test_confirmed_quantities_count(status):
    issue=evaluate_order_budget(ORDER,[batch(1,600,status),batch(2,600,'MATERIAL_WAIT')],[2])
    assert issue['code']=='ORDER_CONFIRMED_QUANTITY_EXCEEDED'
    assert issue['confirmed_quantity']=='1200'
def test_exact_limit_and_pending_not_double_counted():
    assert evaluate_order_budget(ORDER,[batch(1,600),batch(2,400,'MATERIAL_WAIT')],[2]) is None
    assert evaluate_order_budget(ORDER,[batch(1,600),batch(2,400)],[2]) is None
    assert evaluate_order_budget(ORDER,[batch(1,600),batch(2,600,'MATERIAL_WAIT')]) is None
def test_cancelled_not_counted():
    assert evaluate_order_budget(ORDER,[batch(1,1000),batch(2,999,'CANCELLED')],[2]) is None
def test_order_confirmation_combines_incoming():
    assert evaluate_order_budget(ORDER,[batch(1,600,'MATERIAL_WAIT'),batch(2,600,'MATERIAL_WAIT')],[1,2])
@pytest.mark.parametrize('q',[0,-1,'NaN','Infinity','bad'])
def test_invalid_quantities(q):
    assert evaluate_order_budget(ORDER,[batch(1,q)])['code']=='INVALID_ORDER_BATCH_QUANTITY'
def test_decimal_budget():
    assert evaluate_order_budget({**ORDER,'quantity':'0.3'},[batch(1,'0.1'),batch(2,'0.2')]) is None
    assert evaluate_order_budget(ORDER,[batch(1,'1000.0001')])
