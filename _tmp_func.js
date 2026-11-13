/* 单张表 → Oracle SELECT。
   初始化：initialized=false 或 last_scn=0 时，按清单原窗口抽取。
   后续：按 ORA_ROWSCN >= last_scn - overlap 抽取新增和修改。 */
if (msg.parts) { msg._idx = msg.parts.index; msg._cnt = msg.parts.count; }
const e = msg._entry || (msg.payload && !Array.isArray(msg.payload) && msg.payload.name ? msg.payload : null);
if (!e || !Array.isArray(e.cols)) {
    node.error('缺少表清单项，无法生成 Oracle SQL');
    return null;
}
msg._entry = e;
msg._t0 = msg._t0 || Date.now();

let wm = msg._watermark || null;
if (!wm && Array.isArray(msg.payload) && msg.payload.length > 0) wm = msg.payload[0];
if (!wm && msg.payload && Array.isArray(msg.payload.rows) && msg.payload.rows.length > 0) wm = msg.payload.rows[0];
wm = wm || {};
const initialized = (wm.initialized === true || wm.initialized === 't' || wm.initialized === 1 || wm.initialized === 'true');
const lastScn = Number(wm.last_scn || 0);
const overlap = Number(e.scn_overlap || 100000);
const safeScn = Math.max(0, lastScn - overlap);

const sel = e.cols.map(c => c.toUpperCase()).join(', ');
const cut = e.cutoff_expr || (e.window && e.window.cutoff_expr) || msg._cutoff || 'ADD_MONTHS(TRUNC(SYSDATE), -12)';
const w = e.window || {};
let where = '';
let mode = 'init_window';

if (initialized && lastScn > 0) {
    where = ' WHERE ORA_ROWSCN >= ' + safeScn;
    mode = 'scn_incremental';
} else if (w.col) {
    where = ' WHERE ' + String(w.col).toUpperCase() + ' >= ' + cut;
} else if (w.scope) {
    where = ' WHERE ' + String(w.scope.via).toUpperCase() + ' IN (SELECT ' +
            String(w.scope.parent_key).toUpperCase() + ' FROM ' + w.scope.parent +
            ' WHERE ' + String(w.scope.parent_date).toUpperCase() + ' >= ' + cut + ')';
}

msg._watermark = wm;
msg._extract_mode = mode;
msg._last_scn = lastScn;
msg._safe_scn = safeScn;
msg._windowed = !!where;
msg.query = 'SELECT ' + sel +
    ", '" + e.src + "' AS SRC_FACTORY" +
    ', ' + msg._batch + ' AS ETL_BATCH_ID' +
    ', ORA_ROWSCN AS ORA_ROWSCN_VALUE' +
    ' FROM ' + e.from + where;


// APS_ORACLE_LOOM_QUERY_V1: one current definition per real loom; preserve text identifiers.
if(e.query_kind==='oracle_loom_master'){
  mode='oracle_loom_master';
  msg._extract_mode=mode;msg._windowed=false;
  msg.query=`SELECT MACHINE_CODE,MACHINE_MODEL,WORKSHOP_NAME,'ERPUSER' AS SRC_FACTORY,
    ${Number(msg._batch)} AS ETL_BATCH_ID,ORA_ROWSCN_VALUE
    FROM (SELECT UPPER(TRIM(t.ZHIJIHAO)) MACHINE_CODE,TRIM(t.JIXING) MACHINE_MODEL,
      COALESCE(TRIM(t.ZHIZAODANWEINAME),TRIM(t.ZHIZAODANWEI)) WORKSHOP_NAME,
      t.ORA_ROWSCN ORA_ROWSCN_VALUE,
      ROW_NUMBER() OVER(PARTITION BY UPPER(TRIM(t.ZHIJIHAO))
        ORDER BY COALESCE(t.OPERTIME,t.SHANGZHOUSHIJIAN) DESC NULLS LAST,t.ID DESC) RN
      FROM ERPUSER.X_ZHIZAOZHIZHOUGONGYIKA t WHERE TRIM(t.ZHIJIHAO) IS NOT NULL)
    WHERE RN=1`;
}


// APS_BEAM_LOOM_QUERY_V1: latest card per exact barcode, including empty machine values.
if(e.query_kind==='oracle_beam_loom_link'){
  mode='oracle_beam_loom_link';msg._extract_mode=mode;msg._windowed=false;
  msg.query=`SELECT BEAM_CODE,MACHINE_CODE,'ERPUSER' AS SRC_FACTORY,
    ${Number(msg._batch)} AS ETL_BATCH_ID,ORA_ROWSCN_VALUE
    FROM (SELECT UPPER(TRIM(t.ZHIZHOUTIAOMAO)) BEAM_CODE,
      TRIM(t.ZHIJIHAO) MACHINE_CODE,t.ORA_ROWSCN ORA_ROWSCN_VALUE,
      ROW_NUMBER() OVER(PARTITION BY UPPER(TRIM(t.ZHIZHOUTIAOMAO))
        ORDER BY COALESCE(t.OPERTIME,t.SHANGZHOUSHIJIAN) DESC NULLS LAST,t.ID DESC) RN
      FROM ERPUSER.X_ZHIZAOZHIZHOUGONGYIKA t
      WHERE TRIM(t.ZHIZHOUTIAOMAO) IS NOT NULL) WHERE RN=1`;
}


// APS_COMPLETE_ORDER_SCOPE_V1: these two sources are complete snapshots.
// Other sources retain their SCN incremental extraction and watermark rules.
if (e.query_kind === 'complete_order_header' || e.query_kind === 'complete_order_detail') {
    mode = e.query_kind;
    msg._extract_mode = mode;
    msg._windowed = false;
    msg.query = 'SELECT ' + sel + ", '" + e.src + "' AS SRC_FACTORY" +
        ', ' + msg._batch + ' AS ETL_BATCH_ID, ORA_ROWSCN AS ORA_ROWSCN_VALUE FROM ' + e.from;
}

delete msg.params;
msg.payload = {};
node.status({ fill: 'blue', shape: 'dot', text: (msg._idx + 1) + '/' + msg._cnt + ' ' + e.name + ' ' + mode });
return msg;