"""Chinese business-column CSV adapter for the transactional route importer."""
import asyncio
import csv
import io
from decimal import Decimal, InvalidOperation
from datetime import datetime
import re
from zoneinfo import ZoneInfo

from pydantic import TypeAdapter
from sqlalchemy import text

from .import_schema import ProcessRouteImportItem

CSV_COLUMNS = ('路线编码', '版本', '产品', '工序顺序', '工序', '标准周期小时',
               '工序后等待小时', '生效日期', '状态', '数据来源', '周期模式',
               '标准数量', '计量单位', '准备分钟', '换型分钟', '资源类型',
               '允许外协', '外协提前分钟')


def effective_date(value):
    match = re.fullmatch(r'(\d{4})[-/](\d{1,2})[-/](\d{1,2})', value)
    try:
        parsed = datetime(*(int(part) for part in match.groups())) if match else datetime.fromisoformat(value.replace('Z', '+00:00'))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=ZoneInfo('Asia/Shanghai'))
    except ValueError as exc:
        raise ValueError('生效日期应填写 YYYY-MM-DD 或 YYYY/M/D') from exc


def number(value, label, *, minutes=False, integer=False):
    try:
        result = Decimal(value or '0')
    except InvalidOperation as exc:
        raise ValueError(f'{label}必须是有效数字') from exc
    if not result.is_finite() or result < 0:
        raise ValueError(f'{label}必须是非负有限数字')
    if minutes:
        result *= 60
        # Spreadsheet exports commonly retain seven decimal places in hours:
        # 0.2666667 h is 16 minutes with a 0.000002-minute display tail.
        if abs(result - result.to_integral_value()) <= Decimal('0.00001'):
            result = result.to_integral_value()
    if (integer or minutes) and result != result.to_integral_value():
        raise ValueError(f'{label}换算后必须为整数分钟或整数序号')
    return int(result) if integer or minutes else float(result)


def csv_payload(content, products, operations):
    reader = csv.DictReader(io.StringIO(content.decode('utf-8-sig'), newline=''), strict=True)
    headers = [h.strip() for h in reader.fieldnames or []]
    required = {'路线编码', '版本', '产品', '工序顺序', '工序', '标准周期小时', '生效日期'}
    if len(headers) != len(set(headers)):
        raise ValueError('CSV 表头存在重复列')
    if not required.issubset(headers):
        raise ValueError('CSV 缺少列：' + '、'.join(sorted(required - set(headers))))
    allowed = set(CSV_COLUMNS) | {'规格', '最小流转量', '最大批量', '损耗率'}
    if set(headers) - allowed:
        raise ValueError('CSV 不支持的列：' + '、'.join(sorted(set(headers) - allowed)))
    reader.fieldnames = headers
    product_by_code = {r['product_code']: r['id'] for r in products}
    operation_by_name = {}
    for row in operations:
        operation_by_name.setdefault(row['operation_name'], []).append(row['operation_code'])
    groups = {}
    for raw in reader:
        if not any(raw.values()):
            continue
        line = reader.line_num
        try:
            if None in raw or any(v is None for v in raw.values()):
                raise ValueError('列数与表头不一致')
            r = {k: v.strip() for k, v in raw.items()}
            for key in required:
                if not r[key]:
                    raise ValueError(f'{key}不能为空')
            product_id = product_by_code.get(r['产品'])
            if product_id is None:
                raise ValueError(f"产品编码不存在：{r['产品']}")
            candidates = operation_by_name.get(r['工序'], [])
            if len(candidates) != 1:
                raise ValueError(f"工序不存在或名称不唯一，请填写具体工序名称（如片染、织造）：{r['工序']}")
            code = candidates[0]
            status = {'生效': 'ACTIVE', '停用': 'INACTIVE', '草稿': 'DRAFT',
                      'ACTIVE': 'ACTIVE', 'INACTIVE': 'INACTIVE', 'DRAFT': 'DRAFT'}.get(r.get('状态') or '生效')
            if status is None:
                raise ValueError('状态只支持生效、停用、草稿')
            route = dict(route_code=r['路线编码'], route_version=r['版本'], product_id=product_id,
                         effective_from=effective_date(r['生效日期']), status=status,
                         source_system=r.get('数据来源') or 'FILE_IMPORT', source_version='CSV-V1')
            if '规格' in r:
                route['specification'] = r['规格']
            key = (r['路线编码'], r['版本'])
            if key not in groups:
                groups[key] = dict(route, operations=[])
            elif any(groups[key][k] != v for k, v in route.items()):
                raise ValueError('同路线同版本的产品、规格、生效日期、状态或来源不一致')
            mode = r.get('周期模式') or 'FIXED'
            if mode not in ('FIXED', 'BY_QUANTITY'):
                raise ValueError('周期模式只支持 FIXED、BY_QUANTITY')
            standard_qty = number(r.get('标准数量', ''), '标准数量')
            if mode == 'BY_QUANTITY' and standard_qty <= 0:
                raise ValueError('按数量计算时标准数量必须大于0')
            external = r.get('允许外协') or '否'
            if external not in ('是', '否', 'true', 'false', '1', '0'):
                raise ValueError('允许外协只支持是、否、true、false、1、0')
            step = dict(operation_code=code, seq_no=number(r['工序顺序'], '工序顺序', integer=True),
                        standard_minutes=number(r['标准周期小时'], '标准周期小时', minutes=True),
                        min_transfer_minutes=number(r.get('工序后等待小时', ''), '工序后等待小时', minutes=True),
                        duration_mode=mode, standard_qty=standard_qty if r.get('标准数量') else None,
                        quantity_unit=r.get('计量单位') or None,
                        setup_minutes=number(r.get('准备分钟', ''), '准备分钟', integer=True),
                        changeover_minutes=number(r.get('换型分钟', ''), '换型分钟', integer=True),
                        resource_type=r.get('资源类型') or 'MACHINE', can_outsource=external in ('是', 'true', '1'),
                        outsource_lead_minutes=number(r['外协提前分钟'], '外协提前分钟', integer=True)
                        if r.get('外协提前分钟') else None)
            if step['seq_no'] <= 0 or step['standard_minutes'] <= 0:
                raise ValueError('工序顺序、标准周期必须大于0')
            for col, field, scale in [('最小流转量', 'min_transfer_qty', 6),
                                      ('最大批量', 'max_batch_qty', 6), ('损耗率', 'loss_rate', 4)]:
                if col in r:
                    number(r[col], col)
                    value = Decimal(r[col] or '0')
                    if not value.is_finite() or value < 0 or value >= Decimal(10**12):
                        raise ValueError(f'{col}必须是有效的非负数字')
                    if value != value.quantize(Decimal(1).scaleb(-scale)):
                        raise ValueError(f'{col}最多支持{scale}位小数')
                    step[field] = float(value)
            if step.get('loss_rate', 0) > 20:
                raise ValueError('损耗率必须在0%—20%之间')
            if step.get('max_batch_qty', 0) > 0 and step.get('min_transfer_qty', 0) > step['max_batch_qty']:
                raise ValueError('最小流转量不能大于最大批量')
            if any(s['seq_no'] == step['seq_no'] for s in groups[key]['operations']):
                raise ValueError('工序顺序重复')
            groups[key]['operations'].append(step)
        except ValueError as exc:
            raise ValueError(f'CSV 第 {line} 行：{exc}') from exc
    for route in groups.values():
        route['operations'].sort(key=lambda step: step['seq_no'])
    return TypeAdapter(list[ProcessRouteImportItem]).validate_python(list(groups.values()))


async def parse_csv_routes(content, session, tenant_id):
    products = (await session.execute(text('''SELECT id, product_code FROM public.xinlan_product
        WHERE tenant_id=:tenant AND status='ACTIVE' '''), {'tenant': tenant_id})).mappings().all()
    operations = (await session.execute(text('''SELECT operation_code, operation_name FROM public.xinlan_operation
        WHERE tenant_id=:tenant AND status='ACTIVE' '''), {'tenant': tenant_id})).mappings().all()
    return await asyncio.to_thread(csv_payload, content, products, operations)
