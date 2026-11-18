(function(root){
  'use strict';
  function select(rows, own, anchors){
    const valid = rows.filter(row => row && own.has(String(row.batch_id)) &&
      row.source === 'CONFIRMED_PREPARATION_WINDOW' &&
      ['warping_start_at','warping_end_at','preparation_start_at','preparation_end_at']
        .every(key => row[key] && Number.isFinite(Date.parse(row[key]))) &&
      Date.parse(row.preparation_start_at) <= Date.parse(row.preparation_end_at) &&
      Date.parse(row.preparation_end_at) === Date.parse(row.warping_start_at) &&
      Date.parse(row.warping_start_at) <= Date.parse(row.warping_end_at) &&
      row.dye_start_at && Number.isFinite(Date.parse(row.dye_start_at)) &&
      Date.parse(row.warping_end_at) <= Date.parse(row.dye_start_at) &&
      (!anchors || (anchors.has(String(row.dye_task_id)) &&
        Number(anchors.get(String(row.dye_task_id)).start) === Date.parse(row.dye_start_at) &&
        Number(anchors.get(String(row.dye_task_id)).end) === Date.parse(row.dye_end_at))));
    // Every current dye task must have a valid snapshot. A partial envelope
    // would hide a missing or stale member of the same production chain.
    if (anchors && (!anchors.size || [...anchors.keys()].some(id =>
      !valid.some(row => String(row.dye_task_id) === String(id))))) {
      return {start:'',end:'',preparationStart:'',preparationEnd:''};
    }
    const min = key => valid.map(row => row[key]).sort((a,b)=>Date.parse(a)-Date.parse(b))[0] || '';
    const max = key => valid.map(row => row[key]).sort((a,b)=>Date.parse(a)-Date.parse(b)).at(-1) || '';
    return {start:min('warping_start_at'),end:max('warping_end_at'),
      preparationStart:min('preparation_start_at'),preparationEnd:max('preparation_end_at')};
  }
  root.XinlanPreparationWindows = Object.freeze({select});
})(typeof window === 'undefined' ? globalThis : window);
