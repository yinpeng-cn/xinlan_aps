from copy import deepcopy
from pathlib import Path

from docx import Document
from docx.shared import Pt

ROOT = Path.cwd()
INFILE = ROOT / '.codex-doc-review' / 'application_reviewed_compact.docx'
OUTFILE = ROOT / '.codex-doc-review' / 'application_reviewed_grouped.docx'
FINAL = ROOT / '鑫兰纺织辅助排程系统数据使用申请-核对补充版-格式分组修正版.docx'

def clean(text):
    return ' '.join((text or '').split())

doc = Document(str(INFILE))
table = max(doc.tables, key=lambda t: len(t.rows))

category_source = None
insert_before_tr = None
for row in table.rows:
    first = clean(row.cells[0].text) if row.cells else ''
    second = clean(row.cells[1].text) if len(row.cells) > 1 else ''
    if first == '业务规则与编码':
        category_source = row
    if first == '24' and second == 'xinlan_employee':
        insert_before_tr = row._tr
        break

if category_source is None or insert_before_tr is None:
    raise RuntimeError('Could not locate category source or insertion point')

new_tr = deepcopy(category_source._tr)
insert_before_tr.addprevious(new_tr)
# Re-wrap document table rows after XML insert.
inserted = None
for row in table.rows:
    if row._tr is new_tr:
        inserted = row
        break
# python-docx row wrappers may not preserve identity after addprevious; locate by XML object equality fallback.
if inserted is None:
    for row in table.rows:
        if row._tr == new_tr:
            inserted = row
            break
if inserted is None:
    # It is usually the row immediately before 24 now.
    for idx, row in enumerate(table.rows):
        if clean(row.cells[0].text) == '24':
            inserted = table.rows[idx - 1]
            break

for cell in inserted.cells:
    cell.text = '补充关键数据'
    for p in cell.paragraphs:
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        for run in p.runs:
            run.font.size = Pt(10.5)
            run.font.name = '宋体'

# Keep table text compact and consistent.
for row in table.rows:
    for cell in row.cells:
        for p in cell.paragraphs:
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.15
            for run in p.runs:
                if clean(row.cells[0].text) == '补充关键数据':
                    run.font.size = Pt(10.5)
                elif clean(row.cells[0].text) != '序号':
                    run.font.size = Pt(9)
                run.font.name = '宋体'

doc.save(str(OUTFILE))
print(OUTFILE)
