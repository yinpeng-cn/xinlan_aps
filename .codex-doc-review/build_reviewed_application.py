from pathlib import Path

from docx import Document
from docx.shared import Pt


ROOT = Path(__file__).resolve().parents[1]
INFILE = ROOT / ".codex-doc-review" / "application.docx"
OUTFILE = ROOT / ".codex-doc-review" / "application_reviewed.docx"


def clean(text: str) -> str:
    return " ".join((text or "").split())


doc = Document(str(INFILE))
main_table = max(doc.tables, key=lambda table: len(table.rows))

new_rows = [
    [
        "24",
        "xinlan_employee",
        "员工主数据表",
        "提供员工、班组、所属车间和有效状态，用于员工日历、技能匹配、报工追溯和权限联动。",
        "- employee_code（员工编码）：员工唯一编码，可脱敏。\n"
        "- employee_name（员工姓名）：开发测试可脱敏。\n"
        "- workshop_code（所属车间编码）：员工默认所属车间。\n"
        "- team_code（班组编码）：班组或班次归属。\n"
        "- position_name（岗位）：计划、车间、操作、维修等岗位。\n"
        "- status（员工状态）：在职、停用、离职等。\n"
        "- source_version（源系统版本/游标）：用于增量同步和旧版本拒绝。",
    ],
    [
        "25",
        "xinlan_employee_skill",
        "员工技能与资质表",
        "定义员工可操作工序、设备类型或机台范围，支撑人员资源约束和报工合法性校验。",
        "- employee_code（员工编码）：关联员工主数据。\n"
        "- operation_code（工序编码）：可操作工序。\n"
        "- resource_type（资源类型）：车间、设备类型或具体设备。\n"
        "- resource_code（资源编码）：设备、设备类型或车间编码。\n"
        "- skill_level（技能等级）：熟练度或授权等级。\n"
        "- effective_from/effective_to（生效/失效时间）：技能有效期。\n"
        "- status（状态）：有效或停用。",
    ],
    [
        "26",
        "xinlan_tool_movement",
        "经轴/铜筘流转记录表",
        "记录经轴、铜筘领用、归还、调拨、报废流水，校验当前位置、占用状态、预计释放和寿命追踪。",
        "- movement_no（流水号）：唯一流水编号。\n"
        "- tool_type（工装类型）：经轴或铜筘。\n"
        "- tool_code（工装编码）：经轴/铜筘编码。\n"
        "- action（动作）：领用、归还、调拨、维修、报废。\n"
        "- batch_no/task_no（关联批次或任务）：如企业已有则提供。\n"
        "- from_location/to_location（来源/目标位置）：库位、车间或机台。\n"
        "- occurred_at（发生时间）：流水时间。\n"
        "- operator_code（操作人编码）：可脱敏。",
    ],
    [
        "27",
        "xinlan_historical_batch_execution",
        "历史生产批次/排产实绩表",
        "为历史相似推荐、实际节拍/P50/P80周期、设备合格率和拆缸经验提供近12个月样本。",
        "- history_batch_no（历史批次号）：历史生产批次或缸号。\n"
        "- order_no/line_no（来源订单）：用于追溯。\n"
        "- product_code/specification/color/color_family（产品、规格、颜色）：相似度特征。\n"
        "- route_code/route_version/operation_code（工艺路线与工序）：工艺指纹。\n"
        "- machine_code/workshop_code（实际资源）：历史资源选择。\n"
        "- planned_start/planned_end（原计划时间）：如有排产记录则提供。\n"
        "- actual_start/actual_finish（实际开完工）：用于节拍。\n"
        "- quantity/good_qty/scrap_qty/unit（数量、合格、报废）：用于质量和产能证据。\n"
        "- quality_result/data_quality_flag/status（质量与数据有效性）：过滤无效样本。",
    ],
    [
        "28",
        "xinlan_supplier",
        "供应商主数据表",
        "用于采购净需求中的建议供应商、在途物料来源和避免供应商混用。",
        "- supplier_code（供应商编码）：供应商唯一编码。\n"
        "- supplier_name（供应商名称）：开发测试可脱敏。\n"
        "- material_type/material_code（供应物料范围）：可供物料类别或编码。\n"
        "- lead_days（常规采购提前期）：用于倒推下单日期。\n"
        "- min_order_qty（最小起订量）：采购建议约束。\n"
        "- status（供应商状态）：有效、停用等。",
    ],
    [
        "29",
        "xinlan_purchase_order",
        "采购订单及到货计划表",
        "用于判断缺口是否已被采购覆盖，避免重复采购，并计算在途可用日期。",
        "- purchase_order_no（采购订单号）：采购订单唯一编号。\n"
        "- supplier_code（供应商编码）：关联供应商。\n"
        "- material_code（物料编码）：采购物料。\n"
        "- order_qty/received_qty/unit（采购、已收数量和单位）：剩余在途计算。\n"
        "- order_date（下单日期）：采购发生时间。\n"
        "- expected_arrival_at（预计到货）：计划到货时间。\n"
        "- promised_arrival_at（承诺到货）：如有供应商承诺则提供。\n"
        "- status（采购状态）：已下单、已发货、部分到货、完成、取消、延期。\n"
        "- source_version（源系统版本/游标）：同步与对账。",
    ],
    [
        "30",
        "xinlan_realtime_production_event",
        "数采实时产量/在机事件表",
        "为设备看板、实时节拍、在机品种、经轴使用和心跳过期降级提供数据。",
        "- event_id（事件ID）：唯一事件编号。\n"
        "- machine_code（机台编码）：产量所属机台。\n"
        "- event_time（事件时间）：采集时间。\n"
        "- current_product_code/current_batch_no（在机品种/批次）：当前加工对象。\n"
        "- beam_code（经轴编码）：当前使用经轴。\n"
        "- output_qty/unit（实时产量和单位）：产量统计。\n"
        "- heartbeat_at（心跳时间）：判断离线。\n"
        "- source_version（源系统版本/游标）：乱序和重复处理。",
    ],
    [
        "31",
        "xinlan_user_role_scope",
        "用户、角色与数据范围表",
        "用于方案确认、解锁、参数发布、人工覆盖等高风险操作的权限校验和审计追踪。",
        "- user_code（用户编码）：系统用户唯一编码。\n"
        "- user_name（用户姓名）：开发测试可脱敏。\n"
        "- role_code（角色编码）：计划员、计划主管、车间主管等。\n"
        "- permission_code（功能权限编码）：如 schedule:confirm、schedule:unlock_supervisor。\n"
        "- workshop_scope/customer_scope（车间/客户数据范围）：数据授权边界。\n"
        "- role_version（角色版本）：权限缓存和变更识别。\n"
        "- status（用户状态）：有效或停用。",
    ],
    [
        "32",
        "xinlan_source_watermark",
        "源系统版本水位与编码映射说明",
        "用于多系统快照可复现、增量同步、每日对账和字段映射确认。",
        "- source_system（源系统）：ERP、PLM、MES、WMS、SCM、数采、权限系统。\n"
        "- object_type（对象类型）：订单、库存、报工、工艺、采购等。\n"
        "- source_version/watermark（源版本或游标）：增量同步水位。\n"
        "- business_key（企业业务键）：源系统主键。\n"
        "- mapped_code（本系统映射编码）：如客户、产品、物料、工序、设备编码映射。\n"
        "- updated_at（源更新时间）：判断数据新鲜度。",
    ],
]

for row_data in new_rows:
    row = main_table.add_row()
    for index, value in enumerate(row_data):
        row.cells[index].text = value

supplements = {
    "xinlan_customer": "建议补充字段：payment_risk_score（付款风险分）、source_version（ERP源版本/游标）、updated_at（更新时间）。",
    "xinlan_sales_order": "建议补充字段：requested_delivery_at（客户交期，如订单头有）、priority_override（人工优先分）、version（乐观锁版本）、source_version（ERP源版本/游标）。",
    "xinlan_sales_order_line": "建议补充字段：process_type（片染/束染/白坯/委外等）、fulfilled_quantity（已完成量）、version（版本）。",
    "xinlan_machine": "建议补充字段：capacity_per_hour（小时产能/有效产能）、current_product_code（在机品种）、last_heartbeat_at（最后心跳）、version（版本）。",
    "xinlan_beam": "建议补充字段：current_machine_code（当前机台）、available_at（预计可用时间）、source_version（WMS/数采版本）。",
    "xinlan_comb": "建议补充字段：usage_count（使用次数）、life_limit（寿命阈值）、available_at（预计可用时间）、last_batch_no（最近批次）。",
    "xinlan_product_resource_mapping": "建议补充字段：change_requires_approval（换线/换资源是否需授权）。",
    "xinlan_material": "建议补充字段：manufacturer_code（厂家）、safety_stock（安全库存）、min_purchase_qty（最小采购量）、source_version（ERP版本）。",
    "xinlan_inventory_lot": "建议补充字段：reserved_qty（已预占数量）、available_qty（可用量，如有）、source_version（WMS版本）、updated_at（更新时间）。",
    "xinlan_in_transit_stock": "建议补充字段：supplier_code（供应商编码）、version/source_version（版本或游标）。",
    "xinlan_leftover_yarn_lot": "建议补充字段：source_batch_no（来源批次）、available_qty（可用量）、returned_at（退库时间）、version（版本）。",
    "xinlan_production_report": "建议补充字段：operation_code（实际工序）、source_version/event_id（MES版本或事件ID）、data_quality_flag（数据质量标识，如有）。",
    "xinlan_unit_conversion": "建议补充字段：effective_from/effective_to（换算关系有效期）、source_version（源版本）。",
}

for row in main_table.rows:
    if len(row.cells) < 5:
        continue
    table_name = clean(row.cells[1].text)
    note = supplements.get(table_name)
    if note:
        row.cells[4].text = row.cells[4].text.rstrip() + "\n" + note

for paragraph in doc.paragraphs:
    if clean(paragraph.text).startswith("三、"):
        note = paragraph.insert_paragraph_before(
            "补充核对说明：经与《鑫兰辅助排程特性设计2.0》对照，以上补充项主要覆盖历史实绩、人员技能、工装流转、采购供应商、数采实时事件、权限范围及源系统版本水位。若贵司现有系统暂无独立表，可按现有表字段、接口、只读视图或加密文件提供，并在字段映射说明中注明口径。"
        )
        note.style = doc.styles["Normal"]
        for run in note.runs:
            run.bold = True
        break

for table in doc.tables:
    for row in table.rows:
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                for run in paragraph.runs:
                    run.font.size = Pt(9)

doc.save(str(OUTFILE))
print(OUTFILE)
