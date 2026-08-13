from copy import deepcopy
from pathlib import Path

from docx import Document
from docx.shared import Pt


ROOT = Path(__file__).resolve().parents[1]
INFILE = ROOT / ".codex-doc-review" / "important_base.docx"
OUTFILE = ROOT / ".codex-doc-review" / "important_fields_version.docx"


def clean(text: str) -> str:
    return " ".join((text or "").split())


def format_cell(cell, size=9):
    for paragraph in cell.paragraphs:
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(0)
        paragraph.paragraph_format.line_spacing = 1.15
        for run in paragraph.runs:
            run.font.name = "宋体"
            run.font.size = Pt(size)


def set_cell_text(cell, text, size=9):
    cell.text = text
    format_cell(cell, size)


def table_name(row):
    return clean(row.cells[1].text) if len(row.cells) > 1 else ""


def append_fields(row, fields):
    cell = row.cells[4]
    text = cell.text.rstrip()
    addition = " ".join(fields)
    if addition not in text:
        cell.text = text + " " + addition
    format_cell(cell)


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
        raise RuntimeError("Could not find inserted row")
    for cell, value in zip(inserted.cells, values):
        set_cell_text(cell, value)
    return inserted


doc = Document(str(INFILE))
main_table = max(doc.tables, key=lambda table: len(table.rows))
donor = main_table.rows[-1]

important_supplements = {
    "xinlan_shipment_plan": [
        "- container_no（柜号）：用于分柜交付和拆缸/排程约束。",
        "- destination（目的地/港口）：用于出货计划识别和交付优先顺序。",
    ],
    "xinlan_workshop": [
        "- effective_minutes_per_day（日有效分钟）：用于车间负荷和产能计算。",
        "- standard_utilization（标准利用率）：用于接单预测和资源负荷判断。",
    ],
    "xinlan_product": [
        "- source_version（源版本/游标）：用于快照复现和增量同步。",
        "- updated_at（更新时间）：用于判断产品主数据新鲜度。",
    ],
    "xinlan_process_route": [
        "- source_version（PLM源版本/游标）：用于工艺路线版本追溯和快照复现。",
    ],
    "xinlan_bom_item": [
        "- source_version（ERP/PLM源版本/游标）：用于BOM版本追溯和快照复现。",
    ],
}

for row in main_table.rows:
    name = table_name(row)
    if name in important_supplements:
        append_fields(row, important_supplements[name])

existing_names = {table_name(row) for row in main_table.rows}
if "xinlan_algorithm_rule_config" not in existing_names:
    anchor = None
    for row in main_table.rows:
        if table_name(row) == "xinlan_unit_conversion":
            anchor = row
            break
    if anchor is None:
        raise RuntimeError("Could not find xinlan_unit_conversion anchor")
    insert_after(
        main_table,
        anchor,
        donor,
        [
            "",
            "xinlan_algorithm_rule_config",
            "业务参数与算法规则配置表",
            "提供排程算法的关键业务参数和权重，用于拆缸、并缸、预警、冷冻期和方案评分复现。",
            "- freeze_days（计划冷冻期）：进入冷冻期的任务自动锁定天数。 "
            "- split_max_qty（拆缸最大量）：单缸或单批最大生产数量。 "
            "- merge_due_threshold_days（并缸交期阈值）：超过阈值默认不并缸。 "
            "- beam_warning_threshold（经轴预警阈值）：按车间、轴型配置。 "
            "- inventory_warning_rule（库存预警阈值）：绿色、黄色、红色天数规则。 "
            "- objective_weight_json（目标函数权重）：延期、逾期数、优先级、换型、等待、提前、变动等权重。 "
            "- effective_from/effective_to（生效/失效时间）：参数版本有效期。 "
            "- status（状态）：草稿、有效或停用。",
        ],
    )

# Renumber data rows only. Category rows have the same text repeated in every cell.
counter = 1
for row in main_table.rows:
    cells = [clean(cell.text) for cell in row.cells]
    if not cells or cells[0] == "序号":
        continue
    if cells[0] and all(cell == cells[0] for cell in cells):
        continue
    if len(row.cells) >= 5:
        set_cell_text(row.cells[0], str(counter))
        counter += 1

for table in doc.tables:
    for row in table.rows:
        for cell in row.cells:
            format_cell(cell)

doc.save(str(OUTFILE))
print(OUTFILE)
