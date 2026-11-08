import asyncio
import csv
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import UploadFile, HTTPException

from app.plugin.module_xinlan.process_route.csv_import import CSV_COLUMNS, csv_payload
from app.plugin.module_xinlan.process_route.controller import import_process_route_controller

PRODUCTS = [{'id': 7, 'product_code': 'XF,01'}]
OPERATIONS = [{'operation_code': 'WEAVING', 'operation_name': '织造'}]


def content(rows=None):
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=CSV_COLUMNS)
    writer.writeheader()
    for changes in rows or [{}]:
        row = dict.fromkeys(CSV_COLUMNS, '')
        row.update({'路线编码': 'R"01', '版本': 'V1', '产品': 'XF,01', '工序顺序': '1',
                    '工序': '织造', '标准周期小时': '0.5', '生效日期': '2026-11-02', '状态': '生效'})
        row.update(changes)
        writer.writerow(row)
    return ('\ufeff' + stream.getvalue()).encode('utf-8')


def test_business_columns_group_sort_quote_and_convert_hours():
    routes = csv_payload(content([{'工序顺序': '2'}, {'工序顺序': '1', '工序': '织造',
                           '工序后等待小时': '1.5', '周期模式': 'BY_QUANTITY', '标准数量': '100',
                           '准备分钟': '10', '换型分钟': '5', '允许外协': '是', '外协提前分钟': '60'}]), PRODUCTS, OPERATIONS)
    assert len(routes) == 1 and routes[0].product_id == 7
    assert routes[0].route_code == 'R"01'
    first, second = routes[0].operations
    assert (first.seq_no, second.seq_no) == (1, 2)
    assert first.standard_minutes == 30 and first.min_transfer_minutes == 90
    assert first.standard_qty == 100 and first.can_outsource and first.outsource_lead_minutes == 60
    assert second.duration_mode == 'FIXED'
    assert csv_payload(content([{'标准周期小时': str(1 / 60)}]), PRODUCTS, OPERATIONS)[0].operations[0].standard_minutes == 1
    assert csv_payload(content([{'标准周期小时': '0.2666667'}]), PRODUCTS, OPERATIONS)[0].operations[0].standard_minutes == 16
    assert csv_payload(content([{'标准周期小时': '0.15'}]), PRODUCTS, OPERATIONS)[0].operations[0].standard_minutes == 9
    assert second.outsource_lead_minutes is None
    parsed_date = csv_payload(content([{'生效日期': '2026/9/21'}]), PRODUCTS, OPERATIONS)[0].effective_from
    assert parsed_date.isoformat() == '2026-09-21T00:00:00+08:00'


def test_high_fidelity_minimal_template_without_resource_extensions_imports():
    minimal = content().decode('utf-8').splitlines()
    headers = ['路线编码', '版本', '产品', '规格', '工序顺序', '工序',
               '标准周期小时', '工序后等待小时', '生效日期', '状态', '数据来源']
    row = ['R01', 'V1', 'XF,01', 'C32×C32 / 128×60', '1', '织造',
           '4', '0', '2026-11-04', '生效', '文件导入']
    stream = io.StringIO(newline='')
    writer = csv.writer(stream)
    writer.writerow(headers)
    writer.writerow(row)
    routes = csv_payload(('\ufeff' + stream.getvalue()).encode('utf-8'), PRODUCTS, OPERATIONS)
    assert routes[0].specification == 'C32×C32 / 128×60'
    operation = routes[0].operations[0]
    assert operation.duration_mode == 'FIXED'
    assert operation.standard_qty is None and operation.resource_type == 'MACHINE'


@pytest.mark.parametrize('changes, message', [
    ({'产品': 'missing'}, '产品编码不存在'),
    ({'工序': 'missing'}, '工序不存在'),
    ({'工序': 'WEAVING'}, '具体工序名称'),
    ({'工序顺序': '0'}, '必须大于0'),
    ({'工序顺序': '1.5'}, '整数'),
    ({'标准周期小时': 'NaN'}, '有限数字'),
    ({'标准周期小时': '-1'}, '非负'),
    ({'标准周期小时': '0.0001'}, '整数分钟'),
    ({'周期模式': 'BY_QUANTITY'}, '标准数量必须大于0'),
    ({'允许外协': 'maybe'}, '允许外协只支持'),
    ({'状态': '随意'}, '状态只支持'),
    ({'生效日期': '2026/2/31'}, '生效日期'),
])
def test_invalid_row_has_line_number_and_is_rejected(changes, message):
    with pytest.raises(ValueError, match=f'CSV 第 2 行：.*{message}'):
        csv_payload(content([changes]), PRODUCTS, OPERATIONS)


def test_duplicates_metadata_and_headers_are_not_silently_ignored():
    with pytest.raises(ValueError, match='工序顺序重复'):
        csv_payload(content([{}, {}]), PRODUCTS, OPERATIONS)
    with pytest.raises(ValueError, match='不一致'):
        csv_payload(content([{}, {'工序顺序': '2', '状态': '停用'}]), PRODUCTS, OPERATIONS)
    with pytest.raises(ValueError, match='缺少列'):
        csv_payload(b'route_code,version\nR,V1', PRODUCTS, OPERATIONS)
    ambiguous = OPERATIONS + [{'operation_code': 'W2', 'operation_name': '织造'}]
    with pytest.raises(ValueError, match='名称不唯一'):
        csv_payload(content(), PRODUCTS, ambiguous)
    extended = content().decode('utf-8').replace('外协提前分钟', '最大批量')
    lines = list(csv.reader(io.StringIO(extended)))
    lines[1][-1] = '5000'
    stream = io.StringIO(); csv.writer(stream).writerows(lines)
    assert csv_payload(stream.getvalue().encode('utf-8'), PRODUCTS, OPERATIONS)[0].operations[0].max_batch_qty == 5000


def test_csv_upload_uses_tenant_dictionary_then_transactional_import_service():
    class Result:
        def __init__(self, rows): self.rows = rows
        def mappings(self): return self
        def all(self): return self.rows

    async def run():
        db = AsyncMock()
        db.execute.side_effect = [Result(PRODUCTS), Result(OPERATIONS)]
        auth = SimpleNamespace(tenant_id='tenant-test')
        imported = {'imported_count': 1, 'operation_count': 1, 'source': 'FILE_IMPORT', 'import_time': '2026-11-02T00:00:00Z'}
        with patch('app.plugin.module_xinlan.process_route.controller.ProcessRouteImportService.import_service',
                   new=AsyncMock(return_value=imported)) as write:
            result = await import_process_route_controller(UploadFile(filename='工艺.csv', file=io.BytesIO(content())), db, auth)
            assert result.data['imported_count'] == 1
            assert write.await_args.kwargs['tenant_id'] == 'tenant-test'
            assert write.await_args.kwargs['routes'][0].product_id == 7
        assert all(call.args[1] == {'tenant': 'tenant-test'} for call in db.execute.await_args_list)
        with pytest.raises(HTTPException) as error:
            await import_process_route_controller(UploadFile(filename='wrong.txt', file=io.BytesIO(b'')), db, auth)
        assert error.value.status_code == 400
    asyncio.run(run())
