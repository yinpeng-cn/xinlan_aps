"""Order-level confirmation budget, independent of per-operation conservation."""
from decimal import Decimal, InvalidOperation
from sqlalchemy import text
from app.core.exceptions import CustomException

CANCELLED = {'CANCELLED', 'CANCELED', 'REPLACED', 'SUPERSEDED', '已取消'}
UNCONFIRMED = {'MATERIAL_WAIT', 'DRAFT', 'PROPOSED'}


def evaluate_order_budget(order, batches, confirm_batch_ids=()):
    incoming = set(confirm_batch_ids)
    try:
        limit = Decimal(str(order['quantity']))
        total = Decimal('0')
        for batch in batches:
            status = str(batch['status']).upper()
            if status in CANCELLED or (status in UNCONFIRMED and batch['id'] not in incoming):
                continue
            quantity = Decimal(str(batch['quantity']))
            if not quantity.is_finite() or quantity <= 0:
                raise ValueError('invalid batch quantity')
            total += quantity
        if not limit.is_finite() or limit <= 0:
            raise ValueError('invalid order quantity')
    except (InvalidOperation, ValueError, TypeError, KeyError):
        return {'code':'INVALID_ORDER_BATCH_QUANTITY', 'order_id':order['id'],
                'detail':'订单或已确认批次数量无效，不能确认或排产'}
    if total > limit:
        return {'code':'ORDER_CONFIRMED_QUANTITY_EXCEEDED', 'order_id':order['id'],
                'order_quantity':str(limit), 'confirmed_quantity':str(total),
                'detail':f"订单 {order.get('production_order_no', order['id'])} 累计确认量 {total} 超过订单量 {limit}"}
    return None


async def order_budget_issues(session, tenant_id, order_ids, confirm_batch_ids=(), lock=False):
    ids = sorted(set(int(value) for value in order_ids))
    if not ids:
        return []
    args = {'tenant':tenant_id, 'ids':ids}
    suffix = ' FOR UPDATE' if lock else ''
    orders = (await session.execute(text('SELECT id,production_order_no,quantity FROM public.xinlan_production_order '
        'WHERE tenant_id=:tenant AND id=ANY(CAST(:ids AS bigint[])) ORDER BY id'+suffix), args)).mappings().all()
    if len(orders) != len(ids):
        raise CustomException(msg='生产订单不存在或租户不匹配',status_code=404)
    batches = (await session.execute(text('SELECT id,production_order_id,quantity,status FROM public.xinlan_production_batch '
        'WHERE tenant_id=:tenant AND production_order_id=ANY(CAST(:ids AS bigint[])) ORDER BY production_order_id,id'+suffix),args)).mappings().all()
    return [issue for order in orders if (issue := evaluate_order_budget(order,
        [batch for batch in batches if batch['production_order_id']==order['id']],confirm_batch_ids))]


async def assert_order_budget(session, tenant_id, order_ids, confirm_batch_ids=()):
    # Every confirmation entry locks the parent order before changing any batch.
    issues = await order_budget_issues(session,tenant_id,order_ids,confirm_batch_ids,lock=True)
    if issues:
        raise CustomException(msg='订单累计数量校验失败：'+'；'.join(i['detail'] for i in issues),
                              status_code=400,data={'quantity_issues':issues})
