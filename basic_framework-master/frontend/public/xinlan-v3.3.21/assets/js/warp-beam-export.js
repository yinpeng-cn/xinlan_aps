(function () {
  "use strict";
  let excelLibrary;
  function loadExcel() {
    if (window.ExcelJS) return Promise.resolve(window.ExcelJS);
    if (!excelLibrary) {
      excelLibrary = new Promise((resolve, reject) => {
        const script = document.createElement("script");
        script.src = "/xinlan-v3.3.21/assets/vendor/exceljs.min.js?v=4.4.0";
        script.onload = () => window.ExcelJS ? resolve(window.ExcelJS) : reject(new Error("导出组件未正确加载"));
        script.onerror = () => { script.remove(); reject(new Error("导出组件加载失败，请重试")); };
        document.head.appendChild(script);
      }).catch(error => { excelLibrary = null; throw error; });
    }
    return excelLibrary;
  }
  function createLedgerWorkbook(ExcelJS, rows) {
    const book = new ExcelJS.Workbook();
    const sheet = book.addWorksheet("织轴台账");
    const headers = ["织轴编号", "轴型", "绑定车间", "通用属性", "当前状态", "当前织机",
      "当前订单/批次", "预计/实际了机", "下一计划", "下一计划占用窗口", "适配织机"];
    const widths = [28, 20, 22, 16, 18, 20, 30, 24, 30, 24, 40];
    sheet.columns = headers.map((header, index) => ({header, width: widths[index], style: {numFmt: "@"}}));
    for (const row of rows) sheet.addRow(headers.map((_, index) => String(row[index] ?? "")));
    return book;
  }
  async function downloadLedger(rows) {
    const ExcelJS = await loadExcel();
    const buffer = await createLedgerWorkbook(ExcelJS, rows).xlsx.writeBuffer();
    const blob = new Blob([buffer], {type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"});
    const url = URL.createObjectURL(blob), link = document.createElement("a");
    link.href = url; link.download = "织轴台账.xlsx";
    document.body.appendChild(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  window.XinlanBeamExport = {createLedgerWorkbook, downloadLedger};
})();
