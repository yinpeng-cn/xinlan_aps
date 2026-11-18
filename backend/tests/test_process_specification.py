from types import SimpleNamespace

from app.plugin.module_xinlan.process_route.specification import resolve_specifications


def resolve(codes, rows, bindings=()):
    routes = [SimpleNamespace(id=i, product_id=7, route_code=code)
              for i, code in enumerate(codes, 1)]
    products = {7: {'product_code': 'XF01', 'specification': '棉'}}
    return resolve_specifications(routes, products, rows, bindings)


def row(order, spec):
    return dict(order_no=order, order_product_no='XF01', product_spec=spec)


def test_same_product_keeps_each_orders_specification():
    result = resolve(['MW01-XF01', 'MW02-XF01'], [row('MW01', '7*10'), row('MW02', '10*16')])
    assert result[1]['specification'] == '7*10'
    assert result[2]['specification'] == '10*16'


def test_anchored_missing_does_not_borrow_another_orders_specification():
    result = resolve(['MW01-XF01'], [row('MW01', None), row('MW02', '10*16')])
    assert result[1]['specification'] is None
    assert result[1]['specification_status'] == 'MISSING'


def test_legacy_route_only_uses_consistent_order_details():
    result = resolve(['MOCK-XF01'], [row('MW01', '7*10'), row('MW02', '7*10')])
    assert result[1]['specification'] == '7*10'
    result = resolve(['MOCK-XF01'], [row('MW01', '7*10'), row('MW02', '10*16')])
    assert result[1]['specification'] is None
    assert result[1]['specification_status'] == 'CONFLICT'


def test_bound_route_uses_bound_order_and_duplicate_specs_are_deduplicated():
    result = resolve(['CUSTOM'], [row('MW01', ' 7*10 '), row('MW01', '7*10'), row('MW02', '10*16')],
                     [{'route_id': 1, 'sales_order_no': 'MW01'}])
    assert result[1]['specification'] == '7*10'
    assert result[1]['specification_orders'] == ['MW01']


def test_no_product_master_fallback():
    result = resolve(['MOCK-XF01'], [])
    assert result[1]['specification'] is None
    assert result[1]['specification_status'] == 'MISSING'
