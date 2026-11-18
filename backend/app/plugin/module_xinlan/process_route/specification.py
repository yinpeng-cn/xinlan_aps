"""Read-only ITEM_C_SPEC resolution for the process-data page."""
from collections import defaultdict


def key(value):
    return str(value or '').strip().upper()


def resolve_specifications(routes, products, original_orders, bound_orders):
    """Prefer an exact order/product anchor; never borrow another order's spec."""
    by_order = defaultdict(list)
    by_product = defaultdict(list)
    route_order_keys = defaultdict(set)
    for row in original_orders:
        order, product = key(row['order_no']), key(row['order_product_no'])
        if not order or not product:
            continue
        by_order[(order, product)].append(row)
        by_product[product].append(row)
        route_order_keys[order + '-' + product].add(order)
    bound = defaultdict(set)
    for row in bound_orders:
        bound[row['route_id']].add(key(row['sales_order_no']))
    result = {}
    for route in routes:
        product = key(products.get(route.product_id, {}).get('product_code'))
        orders = route_order_keys.get(key(route.route_code)) or bound.get(route.id)
        if orders:
            rows = [row for order in orders for row in by_order.get((order, product), [])]
            source = 'ORDER_DETAIL.ITEM_C_SPEC'
        else:
            # Legacy/mock routes have no order anchor: display only a single
            # consistent value from that product's actual order details.
            rows = by_product.get(product, [])
            orders = {key(row['order_no']) for row in rows}
            source = 'PRODUCT_ORDER_DETAILS.ITEM_C_SPEC'
        values = sorted({str(row['product_spec']).strip() for row in rows
                         if row.get('product_spec') is not None and str(row['product_spec']).strip()})
        result[route.id] = dict(
            specification=values[0] if len(values) == 1 else None,
            specification_source=source,
            specification_status='FOUND' if len(values) == 1 else 'CONFLICT' if values else 'MISSING',
            specification_orders=sorted(orders or []),
        )
    return result
