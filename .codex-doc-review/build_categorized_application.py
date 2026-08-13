from copy import deepcopy
from pathlib import Path

from docx import Document
from docx.shared import Pt


ROOT = Path(__file__).resolve().parents[1]
INFILE = ROOT / ".codex-doc-review" / "application.docx"
OUTFILE = ROOT / ".codex-doc-review" / "application_reviewed_categorized.docx"


def clean(text: str) -> str:
    return " ".join((text or "").split())


def format_table_cell(cell, font_size=9):
    for paragraph in cell.paragraphs:
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(0)
        paragraph.paragraph_format.line_spacing = 1.15
        for run in paragraph.runs:
            run.font.name = "宋体"
            run.font.size = Pt(font_size)


def set_cell_text(cell, text, font_size=9):
    cell.text = text
    format_table_cell(cell, font_size)


def append_inline_fields(cell, fields):
    text = cell.text.rstrip()
    addition = " ".join(fields)
    if addition and addition not in text:
        cell.text = text + " " + addition
    format_table_cell(cell)


def table_name(row):
    if len(row.cells) < 2:
        return ""
    return clean(row.cells[1].text)


def row_no(row):
    if not row.cells:
        return ""
    return clean(row.cells[0].text)


def insert_after(table, after_row, donor_row, values):
    tr = deepcopy(donor_row._tr)
    after_row._tr.addnext(tr)
    inserted = None
    for idx, row in enumerate(table.rows):
        if row._tr == tr:
            inserted = row
            break
        if row._tr == after_row._tr and idx + 1 < len(table.rows):
            inserted = table.rows[idx + 1]
            break
    if inserted is None:
        raise RuntimeError("Inserted row not found")
    for cell, value in zip(inserted.cells, values):
        set_cell_text(cell, value)
    return inserted


doc = Document(str(INFILE))
main_table = max(doc.tables, key=lambda table: len(table.rows))
donor = main_table.rows[-1]

supplements = {
    "xinlan_customer": [
        "- payment_risk_score（付款风险分）：用于接单预测和优先级计算。",
        "- source_version（ERP源版本/游标）：用于增量同步和旧版本拒绝。",
        "- updated_at（更新时间）：用于判断数据新鲜度。",
    ],
    "xinlan_sales_order": [
        "- requested_delivery_at（客户交期）：如订单头有统一交期则提供。",
        "- priority_override（人工优先分）：用于人工优先级覆盖。",
        "- version（版本号）：用于订单变更冲突校验。",
        "- source_version（ERP源版本/游标）：用于增量同步。",
    ],
    "xinlan_sales_order_line": [
        "- process_type（工艺类型）：片染、束染、白坯、委外等。",
        "- fulfilled_quantity（已完成量）：用于未完结订单净需求计算。",
        "- version（版本号）：用于订单行变更冲突校验。",
    ],
    "xinlan_machine": [
        "- capacity_per_hour（小时产能）：用于按有效产能计算工序时长。",
        "- current_product_code（在机品种）：用于设备看板和换型判断。",
        "- last_heartbeat_at（最后心跳）：用于判断设备离线。",
        "- version（版本号）：用于状态同步冲突校验。",
    ],
    "xinlan_beam": [
        "- current_machine_code（当前机台）：用于经轴占用和预计释放判断。",
        "- available_at（预计可用时间）：用于经轴需求预警。",
        "- source_version（WMS/数采版本）：用于同步校验。",
    ],
    "xinlan_comb": [
        "- usage_count（使用次数）：用于寿命管理。",
        "- life_limit（寿命阈值）：用于寿命预警。",
        "- available_at（预计可用时间）：用于排程占用判断。",
        "- last_batch_no（最近批次）：用于追溯。",
    ],
    "xinlan_product_resource_mapping": [
        "- change_requires_approval（换线是否需授权）：用于人工覆盖权限校验。",
    ],
    "xinlan_material": [
        "- manufacturer_code（厂家编码）：用于物料来源和供应商混用判断。",
        "- safety_stock（安全库存）：用于库存预警和采购净需求。",
        "- min_purchase_qty（最小采购量）：用于采购建议。",
        "- source_version（ERP版本）：用于同步校验。",
    ],
    "xinlan_inventory_lot": [
        "- reserved_qty（已预占数量）：用于避免重复可用和超卖。",
        "- available_qty（可用量）：如企业已有可直接提供。",
        "- source_version（WMS版本）：用于库存同步。",
        "- updated_at（更新时间）：用于库存快照时效判断。",
    ],
    "xinlan_in_transit_stock": [
        "- supplier_code（供应商编码）：用于供应商来源和采购建议。",
        "- version/source_version（版本或游标）：用于迟到事件重放和对账。",
    ],
    "xinlan_leftover_yarn_lot": [
        "- source_batch_no（来源批次）：用于余料追溯。",
        "- available_qty（可用量）：用于齐套分配。",
        "- returned_at（退库时间）：用于余料时效判断。",
        "- version（版本号）：用于同步冲突校验。",
    ],
    "xinlan_production_report": [
        "- operation_code（实际工序）：用于历史节拍和报工合法性校验。",
        "- source_version/event_id（MES版本或事件ID）：用于乱序和重复处理。",
        "- data_quality_flag（数据质量标识）：用于过滤无效历史样本。",
    ],
    "xinlan_unit_conversion": [
        "- effective_from/effective_to（换算关系有效期）：用于历史和当前口径区分。",
        "- source_version（源版本）：用于同步校验。",
    ],
}

for row in main_table.rows:
    note = supplements.get(table_name(row))
    if note:
        append_inline_fields(row.cells[4], note)

rows_to_insert = [
    (
        "xinlan_workshop",
        [
            "",
            "xinlan_employee",
            "员工主数据表",
            "提供员工、班组、所属车间和有效状态，用于员工日历、技能匹配、报工追溯和权限联动。",
            "- employee_code（员工编码）：员工唯一编码，可脱敏。 - employee_name（员工姓名）：开发测试可脱敏。 - workshop_code（所属车间编码）：员工默认所属车间。 - team_code（班组编码）：班组或班次归属。 - position_name（岗位）：计划、车间、操作、维修等岗位。 - status（员工状态）：在职、停用、离职等。 - source_version（源系统版本/游标）：用于增量同步和旧版本拒绝。",
        ],
    ),
    (
        "xinlan_employee",
        [
            "",
            "xinlan_employee_skill",
            "员工技能与资质表",
            "定义员工可操作工序、设备类型或机台范围，支撑人员资源约束和报工合法性校验。",
            "- employee_code（员工编码）：关联员工主数据。 - operation_code（工序编码）：可操作工序。 - resource_type（资源类型）：车间、设备类型或具体设备。 - resource_code（资源编码）：设备、设备类型或车间编码。 - skill_level（技能等级）：熟练度或授权等级。 - effective_from/effective_to（生效/失效时间）：技能有效期。 - status（状态）：有效或停用。",
        ],
    ),
    (
        "xinlan_comb",
        [
            "",
            "xinlan_tool_movement",
            "经轴/铜筘流转记录表",
            "记录经轴、铜筘领用、归还、调拨、报废流水，校验当前位置、占用状态、预计释放和寿命追踪。",
            "- movement_no（流水号）：唯一流水编号。 - tool_type（工装类型）：经轴或铜筘。 - tool_code（工装编码）：经轴/铜筘编码。 - action（动作）：领用、归还、调拨、维修、报废。 - batch_no/task_no（关联批次或任务）：如企业已有则提供。 - from_location/to_location（来源/目标位置）：库位、车间或机台。 - occurred_at（发生时间）：流水时间。 - operator_code（操作人编码）：可脱敏。",
        ],
    ),
    (
        "xinlan_material",
        [
            "",
            "xinlan_supplier",
            "供应商主数据表",
            "用于采购净需求中的建议供应商、在途物料来源和避免供应商混用。",
            "- supplier_code（供应商编码）：供应商唯一编码。 - supplier_name（供应商名称）：开发测试可脱敏。 - material_type/material_code（供应物料范围）：可供物料类别或编码。 - lead_days（常规采购提前期）：用于倒推下单日期。 - min_order_qty（最小起订量）：采购建议约束。 - status（供应商状态）：有效、停用等。",
        ],
    ),
    (
        "xinlan_in_transit_stock",
        [
            "",
            "xinlan_purchase_order",
            "采购订单及到货计划表",
            "用于判断缺口是否已被采购覆盖，避免重复采购，并计算在途可用日期。",
            "- purchase_order_no（采购订单号）：采购订单唯一编号。 - supplier_code（供应商编码）：关联供应商。 - material_code（物料编码）：采购物料。 - order_qty/received_qty/unit（采购、已收数量和单位）：剩余在途计算。 - order_date（下单日期）：采购发生时间。 - expected_arrival_at（预计到货）：计划到货时间。 - promised_arrival_at（承诺到货）：如有供应商承诺则提供。 - status（采购状态）：已下单、已发货、部分到货、完成、取消、延期。 - source_version（源系统版本/游标）：同步与对账。",
        ],
    ),
    (
        "xinlan_production_report",
        [
            "",
            "xinlan_historical_batch_execution",
            "历史生产批次/排产实绩表",
            "为历史相似推荐、实际节拍/P50/P80周期、设备合格率和拆缸经验提供近12个月样本。",
            "- history_batch_no（历史批次号）：历史生产批次或缸号。 - order_no/line_no（来源订单）：用于追溯。 - product_code/specification/color/color_family（产品、规格、颜色）：相似度特征。 - route_code/route_version/operation_code（工艺路线与工序）：工艺指纹。 - machine_code/workshop_code（实际资源）：历史资源选择。 - planned_start/planned_end（原计划时间）：如有排产记录则提供。 - actual_start/actual_finish（实际开完工）：用于节拍。 - quantity/good_qty/scrap_qty/unit（数量、合格、报废）：用于质量和产能证据。 - quality_result/data_quality_flag/status（质量与数据有效性）：过滤无效样本。",
        ],
    ),
    (
        "xinlan_historical_batch_execution",
        [
            "",
            "xinlan_realtime_production_event",
            "数采实时产量/在机事件表",
            "为设备看板、实时节拍、在机品种、经轴使用和心跳过期降级提供数据。",
            "- event_id（事件ID）：唯一事件编号。 - machine_code（机台编码）：产量所属机台。 - event_time（事件时间）：采集时间。 - current_product_code/current_batch_no（在机品种/批次）：当前加工对象。 - beam_code（经轴编码）：当前使用经轴。 - output_qty/unit（实时产量和单位）：产量统计。 - heartbeat_at（心跳时间）：判断离线。 - source_version（源系统版本/游标）：乱序和重复处理。",
        ],
    ),
    (
        "xinlan_unit_conversion",
        [
            "",
            "xinlan_user_role_scope",
            "用户、角色与数据范围表",
            "用于方案确认、解锁、参数发布、人工覆盖等高风险操作的权限校验和审计追踪。",
            "- user_code（用户编码）：系统用户唯一编码。 - user_name（用户姓名）：开发测试可脱敏。 - role_code（角色编码）：计划员、计划主管、车间主管等。 - permission_code（功能权限编码）：如 schedule:confirm、schedule:unlock_supervisor。 - workshop_scope/customer_scope（车间/客户数据范围）：数据授权边界。 - role_version（角色版本）：权限缓存和变更识别。 - status（用户状态）：有效或停用。",
        ],
    ),
    (
        "xinlan_user_role_scope",
        [
            "",
            "xinlan_source_watermark",
            "源系统版本水位与编码映射说明",
            "用于多系统快照可复现、增量同步、每日对账和字段映射确认。",
            "- source_system（源系统）：ERP、PLM、MES、WMS、SCM、数采、权限系统。 - object_type（对象类型）：订单、库存、报工、工艺、采购等。 - source_version/watermark（源版本或游标）：增量同步水位。 - business_key（企业业务键）：源系统主键。 - mapped_code（本系统映射编码）：如客户、产品、物料、工序、设备编码映射。 - updated_at（源更新时间）：判断数据新鲜度。",
        ],
    ),
]

for anchor_name, values in rows_to_insert:
    anchor = None
    for row in main_table.rows:
        if table_name(row) == anchor_name:
            anchor = row
            break
    if anchor is None:
        raise RuntimeError(f"Could not find insertion anchor: {anchor_name}")
    insert_after(main_table, anchor, donor, values)

counter = 1
for row in main_table.rows:
    first = row_no(row)
    if first == "序号" or not row.cells:
        continue
    if first and all(clean(cell.text) == first for cell in row.cells):
        continue
    if len(row.cells) >= 5:
        set_cell_text(row.cells[0], str(counter))
        counter += 1

for paragraph in doc.paragraphs:
    if clean(paragraph.text).startswith("三、"):
        note = paragraph.insert_paragraph_before(
            "补充核对说明：经与《鑫兰辅助排程特性设计2.0》对照，已将补充项按原有数据类别分别并入资源与日历、物料与库存、生产执行、业务规则与编码等分组。若贵司现有系统暂无独立表，可按现有表字段、接口、只读视图或加密文件提供，并在字段映射说明中注明口径。"
        )
        note.style = doc.styles["Normal"]
        for run in note.runs:
            run.font.name = "宋体"
            run.font.size = Pt(10.5)
        break

for table in doc.tables:
    for row in table.rows:
        for cell in row.cells:
            format_table_cell(cell, 9)

doc.save(str(OUTFILE))
print(OUTFILE)
