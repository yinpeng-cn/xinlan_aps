import assert from 'node:assert/strict';
import {readFileSync, mkdirSync, writeFileSync} from 'node:fs';
import vm from 'node:vm';

const source = readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/warp-beam-export.js', import.meta.url), 'utf8');
const context = vm.createContext({window: {}, setTimeout, clearTimeout, TextEncoder, TextDecoder});
vm.runInContext(readFileSync(new URL('../public/xinlan-v3.3.21/assets/vendor/exceljs.min.js', import.meta.url), 'utf8'), context);
const ExcelJS = context.window.ExcelJS;
vm.runInContext(source, context);
const headers = ['织轴编号','轴型','绑定车间','通用属性','当前状态','当前织机','当前订单/批次','预计/实际了机','下一计划','下一计划开始','适配织机'];
const rows = [
  ['00512609123456789012','必佳乐','织造一分厂','非通用','空轴','—','—','2026-11-02 15:30','MW262001','2026-11-03 08:00','W1-08、W1-10'],
  ['512609123456','必佳乐','织造一分厂','通用','满轴','W1-08','=ORDER-1','—','—','—','W1-08'],
];
const book = context.window.XinlanBeamExport.createLedgerWorkbook(ExcelJS, rows);
const buffer = await book.xlsx.writeBuffer();
const loaded = new ExcelJS.Workbook();
await loaded.xlsx.load(buffer);
const sheet = loaded.getWorksheet('织轴台账');
assert.equal(sheet.columnCount, 11);
assert.equal(sheet.rowCount, 3);
assert.deepEqual(Array.from(sheet.getRow(1).values).slice(1), headers);
for (let i = 0; i < rows.length; i++) {
  assert.deepEqual(Array.from(sheet.getRow(i + 2).values).slice(1), rows[i]);
  assert.equal(sheet.getCell(i + 2, 1).type, ExcelJS.ValueType.String);
  assert.equal(sheet.getCell(i + 2, 1).numFmt, '@');
}
assert.equal(sheet.getCell('G3').type, ExcelJS.ValueType.String);
assert.ok(sheet.getColumn(1).width >= 28);
assert.ok(sheet.getColumn(8).width >= 24);
assert.equal(sheet.getRow(1).font?.bold, undefined);
assert.equal(sheet.getRow(1).fill?.pattern, undefined);
assert.equal(sheet.autoFilter, undefined);
assert.ok(!sheet.views?.some(view => view.state === 'frozen'));
const directory = new URL('../../../tmp/beam_export_20261102/', import.meta.url);
mkdirSync(directory, {recursive: true});
writeFileSync(new URL('织轴台账_格式核验.xlsx', directory), buffer);
console.log('PASS: genuine XLSX; 11 prototype columns; plain original appearance; long/leading-zero IDs preserved as text; dates and identifiers round-trip');
