# 产能矩阵产品分类改取 POPO_TYPE

## 字段口径

Oracle ERPUSER.X_CUSTOMORDER.POPO_TYPE → PG stg.stg_raw_x_customorder.popo_type。
通过主表 ORDERNO = 从表 X_CUSTOMORDERDETAIL.ORDERID，取得从表 ITEMNO 对应的产品类型，写入 xinlan_product.product_category。产品型号仍为 product_code，不改动其标识。

分类为空的矩阵记录整行不显示，汇总数和分页也不计入。前后端同时过滤，兼容旧接口返回空分类。正式产品级资源映射保留，不因界面隐藏被删除。

同一产品只有一个非空 POPO_TYPE 时采用该值；不同订单的类型冲突时留空，不用 max() 任取一个。BATCHCODE 保留为订单明细面料类别，不再补作产品分类。

2026-11-03 本机 Oracle 只读核验：字段注释为“订单类型，纱卡，牛仔”，52条主表均为牛仔，通过订单号关联得到34个产品，没有发现同品号多类型。此结果仅代表本机样本。

## 服务器步骤

1. 等待 Node-RED 同步空闲，更新项目代码（后端矩阵接口、前端 p0-foundation.js 和 index.html）。
2. 用服务器账号 xinlan 执行一次补列及重置主表增量初始化标记的脚本：

```bash
cd /opt/xinlan/xinlan_auxiliary_scheduling
psql -h 127.0.0.1 -p 5432 -U xinlan -W -d xinlan_auxiliary_schedule -v ON_ERROR_STOP=1 -f basic_framework-master/backend/sql/manual/068_xinlan_product_category_popo_type.sql
```

3. 在 Node-RED 导入并部署本次更新的 node_red_aps_safe_migration/flows_latest_fixed.json。已同时更新主抽取清单、停用的旧抽取清单和内嵌清洗 SQL。也同步更新了 99_all_in_one_corrected.sql。
4. 执行一次“全流程”，确认抽取、清洗、回写成功。只重启后端不能补齐新增字段；不重置主表初始化标记，SCN 增量可能跳过没有业务变动的老订单。
5. 正常发布前后端并强制刷新浏览器。无需安装 PostgreSQL，不清除订单、批次或排程。

## 检测 SQL（psql 中执行）

```sql
SELECT popo_type, count(*)
FROM stg.stg_raw_x_customorder
GROUP BY popo_type;

SELECT upper(trim(d.itemno)) AS product_code,
       count(DISTINCT nullif(trim(h.popo_type), '')) AS type_count,
       string_agg(DISTINCT nullif(trim(h.popo_type), ''), ', ') AS types
FROM stg.stg_raw_x_customorderdetail d
JOIN stg.stg_raw_x_customorder h
  ON upper(trim(h.orderno))=upper(trim(d.orderid))
GROUP BY upper(trim(d.itemno))
ORDER BY product_code;

SELECT product_category, count(*)
FROM public.xinlan_product
WHERE tenant_id='1'
GROUP BY product_category;
```

该改动尚未部署服务器；当前历史 PG 分类只有同步成功后才会按新口径更新。
