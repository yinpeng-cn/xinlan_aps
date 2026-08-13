from copy import deepcopy
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn


ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = ROOT / "鑫兰纺织辅助排程系统数据使用申请.docx"
REVISED = ROOT / "鑫兰纺织辅助排程系统数据使用申请-核对补充版-按类别插入.docx"
OUTPUT = ROOT / ".codex-doc-review" / "application_diff_blue.docx"

BLUE_FILL = "BDD7EE"


def clean(text: str) -> str:
    return " ".join((text or "").split())


def shade_cell(cell, fill: str = BLUE_FILL):
    tc_pr = cell._tc.get_or_add_tcPr()
    for old in tc_pr.findall(qn("w:shd")):
        tc_pr.remove(old)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    shd.set(qn("w:val"), "clear")
    tc_pr.append(shd)


def shade_paragraph(paragraph, fill: str = BLUE_FILL):
    p_pr = paragraph._p.get_or_add_pPr()
    for old in p_pr.findall(qn("w:shd")):
        p_pr.remove(old)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    shd.set(qn("w:val"), "clear")
    p_pr.append(shd)


def main_table(doc: Document):
    return max(doc.tables, key=lambda table: len(table.rows))


def row_key(row):
    cells = [clean(cell.text) for cell in row.cells]
    if not cells:
        return ""
    if cells[0] == "序号":
        return "__HEADER__"
    if cells[0] and all(cell == cells[0] for cell in cells):
        return "CATEGORY:" + cells[0]
    if len(cells) > 1 and cells[1]:
        return "TABLE:" + cells[1]
    return ""


def row_cells_without_sequence(row):
    cells = [clean(cell.text) for cell in row.cells]
    if cells and cells[0].isdigit():
        cells[0] = ""
    return cells


def shade_row(row):
    for cell in row.cells:
        shade_cell(cell)


original_doc = Document(str(ORIGINAL))
revised_doc = Document(str(REVISED))

original_table = main_table(original_doc)
revised_table = main_table(revised_doc)

original_rows = {}
for row in original_table.rows:
    key = row_key(row)
    if key:
        original_rows[key] = row

changed_cells = 0
added_rows = 0
changed_rows = 0

for revised_row in revised_table.rows:
    key = row_key(revised_row)
    if not key:
        continue
    original_row = original_rows.get(key)
    if original_row is None:
        shade_row(revised_row)
        added_rows += 1
        continue

    revised_cells = row_cells_without_sequence(revised_row)
    original_cells = row_cells_without_sequence(original_row)
    max_len = min(len(revised_row.cells), len(revised_cells), len(original_cells))
    row_changed = False
    for index in range(max_len):
        if index == 0 and row_key(revised_row).startswith("TABLE:"):
            continue
        if revised_cells[index] != original_cells[index]:
            shade_cell(revised_row.cells[index])
            changed_cells += 1
            row_changed = True
    if row_changed:
        changed_rows += 1

original_paragraphs = {clean(paragraph.text) for paragraph in original_doc.paragraphs if clean(paragraph.text)}
for paragraph in revised_doc.paragraphs:
    text = clean(paragraph.text)
    if text and text not in original_paragraphs and "补充核对说明" in text:
        shade_paragraph(paragraph)

revised_doc.save(str(OUTPUT))
print(OUTPUT)
print(f"added_rows={added_rows}; changed_rows={changed_rows}; changed_cells={changed_cells}")
