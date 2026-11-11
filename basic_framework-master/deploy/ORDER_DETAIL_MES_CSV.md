# 订单来源替换与 MES CSV 部署说明（2026-11-03）

本次按最终确认口径实现。用户填写的 Excel 保持原文件，不覆盖其中决定；以下以会话中的最新决定为准：CSV 的 JIHUALIANG 显示该成员批次的生产数量，PEIBUAMOUNT 显示订单明细 PEIBUAMOUNT 原值，PLANNAME 留空。

## 固定业务规则

| 对象 | 实现规则 |
| --- | --- |
| 订单/产品 | X_CUSTOMORDER 主表与 X_CUSTOMORDERDETAIL 明细，完整订单号 + 产品号 + 明细 IDKEY |
| 无订单主表的明细 | 原始层保留，stg.aps_order_detail_orphan 可查；不进入排产需求及可派工路线 |
| 工序是否存在 | 仅由订单明细 FYPRODUCTCODE、ZHENGJINGMEMO、DIZUZHI、KOFU、ZHIZAOMEMO 判定；生产边界到织造 |
| 工序内容 | 对应工艺主从表按精确订单号/产品号补充；不去订单后缀、不匹配产品家族、不自动换来源 |
| APS 需求量 | JINGCHANGAMOUNT；缺失或零不改用 ORDERQTY/PEIBUAMOUNT |
| 旧执行/后整理表 | 三张表从抽取清单和排产前 DML 移除；保留兼容性 raw DDL 和已有历史数据，不删除正式排产任务 |
| 路线身份 | route_code=完整订单号-完整产品号；route_version=OD-加IDKEY的MD5前24位；source_version=完整原明细IDKEY |
| 原始订单推送确认 | 使用原始行 row_ids；旧 order_nos 请求只允许单明细订单，不能把未读取的兄弟明细一起确认 |
| 旧路线 | 不再符合当前明细来源的 ERP 路线设 INACTIVE；已有任务引用保留，不把已排批次偷偷切换到新路线 |
| 旧销售行的明细身份 | 仅唯一匹配订单号+BATCHNO+产品号时回填；歧义留空，不猜测 |
| 重复 BATCHNO | 同一订单下重复序号触发明确异常；不重新编号、不按产品合并数据 |

原工艺节拍/人工维护产能规则不在本次改动范围。精确关联后找不到节拍资料的工序，不会通过剥后缀或替换产品来源补齐；原有项目固定时长仍有其原标注，不能当作 Oracle 实测产能。

## CSV 字段

导出为 UTF-8 BOM、标准 CSV 引号与 CRLF 换行。共 50 列，按 Oracle X_CUSTOMORDERPLAN 的字段顺序；原第 51 列“批次号”已取消；GONGDANDTLID 与工厂一致置空，批次归属仅在本系统内部使用。一行代表一个成员批次的一道 MES 工序；只输出片染工序、束染工序、织造工序，内部准备工序留在 APS。

| CSV 字段 | 当前来源/含义 |
| --- | --- |
| IDKEY | 32 位大写十六进制：tenant + 生产批次号 + MES工序，UUIDv5 去横线。与 ERP 排产表主键同构，重排或重导原地更新同一行；回执按批次+工序反查 |
| GONXUHAOS | 成员批次内的工序行号 1..N，按工厂排产表的行序：织造行是基础行恒为 1，片染/束染行随后编号（工厂 MW261845 = 1 织造 / 2 束染 / 3 束染）。工厂删行后不重编，APS 每次导出重生成，故恒为连续 |
| ORDERNO | 真实销售订单号 |
| PONO | 对应原明细 PONO |
| ORDERID | 原明细 BATCHNO 原值，不拼订单号 |
| ITEMNO | 原明细所绑定的精确产品编码 |
| ITEMBIANHAO | 原明细 LURUBIANMA（ERP 录入编码，带 -G/-TS 等后缀）。只取这一列，没有回退：未抽取或为空时留空并告警，不用染色计划 PRODUCTCODE 顶替 |
| GONGYIBIANMA | 原明细 CRAFTCODE；缺失留空 |
| GUIGE | 原明细 ITEM_C_SPEC |
| ZUZHI | 原明细 SHANGJIZUZHI |
| JIAOQI | 原明细 DELIVERYDATE1 |
| JIHUALIANG | **该成员批次的生产数量**（PG `xinlan_production_batch.quantity`），同一批次的三道 MES 工序行重复显示，不是订单明细 ORDERQTY，也不能跨批次相加 |
| STARTTIME / ENDTIME | 整条成员批次正式计划起止窗口，三个 MES 工序行使用同一窗口；包含真实合缸成员关联 |
| SHENGCHANJINDU | 留空，没有真实执行进度 |
| STATUS | 固定“正常”，使用已观察到的初始派工值 |
| MEMO | 固定“APS”，标记数据来源 |
| PLANTIME | 首次导出该修订的北京时间；相同修订重复下载复用 |
| PLANNAME | 留空：APS 正式方案名不回填 MES 计划名 |
| GONGXUNAME | 片染工序 / 束染工序 / 织造工序 |
| ZHOULEI | 整条成员批次实际选择的织轴台账 beam_type 去重汇总；该批次每道 MES 工序行均显示同一织轴型号，不按工序分别取值。缺失留空，不用订单要求或历史用轴冒充 |
| CHEJIAN / JITAI | 实际正式任务的车间名称 / 设备编码；并行任务去重列出。后续写 Oracle 前仍需确认 ERP 部门编码字典 |
| DANWEI | 原明细 ORDERUNIT |
| YEWUYUAN | 原订单主表 SALESNAME |
| RANSELEIXING | 原明细 FYPRODUCTCODE |
| PEIBUAMOUNT | **原明细 PEIBUAMOUNT 原值，不分摊**；同样不能跨批次/工序相加当成新增需求 |
| PLANSTATUS | 固定“排产中”，使用已观察到的初始派工值 |
| PLANSEQ | 留空：工序合并成一行后不能伪造唯一设备序列 |
| GONGXUCHANLIANG | 留空，没有实际产出 |
| GONGXUCHANLIANGFEN1 / 2 / 3 / 4 / 5 | 留空，没有分段实际产出 |
| JIHUAZHUANGTAI | 片染=计划整经；束染=计划球经；织造=织造工艺；计划分经/计划上浆保留为后续执行状态 |
| ZHIZAOJIAGONGHU | 该成员批次实际选中织机所属的织造单位名，去掉 PG 车间名的「织造」前缀后填写（织造三分厂→三分厂、织造二分厂(未来工厂)→二分厂(未来工厂)），与工厂排产表一致；所有工序行重复填写，缺失留空并提示 |
| ZHENGLICHEJIAN | 留空：排产范围到织造，无后整理下发 |
| GANGHAO | 留空，尚无已确认新派工缸号规则，不借用历史执行缸号 |
| CHANGDU | 留空：工厂该列是单段缸量（束染 A/B 再÷2），本系统不下发长度 |
| RUKO / PEIBUMENFU / KOHAO / KOFU | 原明细同名字段 |
| DAILIIDKEY / GANGCI | 留空，无已确认权威来源 |
| BANBENHAO | 固定“1”。CSV 修订号仍由审计表 xinlan_mes_csv_export 维护，不回填进文件 |
| JIANGRANLENGTH | 留空，无已确认独立来源 |
| GONGDANDTLID | 留空，与工厂一致；仅在本系统内部按 batch_no 分组，不写进下发文件 |
| GONGDANID | 留空，无已确认权威来源 |

缺失非必需字段允许下载并返回警告。缺失真实订单身份、正式方案、锁定任务、织造窗口，或合缸成员数量不守恒时阻止导出。下载只写 CSV 修订审计，不改 MES 状态、不产生接收回执、不冻结或自动顺延计划。

## 外部拆单接口的必要契约

仓库只有本地 Node-RED 客户端，没有云端 `/integration/erp/sales-source-orders` 与拆单服务实现。现在推送报文携带 `source_detail_key`、`source_line_no`，原有 `raw_payload` 也包含明细身份；下行拆单结果必须透传 `source_detail_key`（或 `raw_payload.source_detail_key`）和真实产品编码。

云端如果仍只按订单号保存一行，会覆盖多产品明细；本地代码无法修复外部云端的数据模型。新版本地入库遇到没有精确明细身份的结果会报 `MISSING_EXACT_SOURCE_DETAIL`，不按产品名或序号猜测、不 ACK 丢弃该结果。生产上线前必须核对云端这个契约；本次未声称已完成云端端到端联调。

## 服务器步骤

1. 暂停 Node-RED 自动抽取、拆单轮询与迁移触发，等待当前轮结束；导出当前 flow 备份。将本次代码/SQL/flow 上传或通过正常代码发布更新。不要用旧 build_combined_sql.py 重新生成覆盖 99 SQL。
2. 在 MobaXterm 的 Linux shell 执行以下命令（不是在 psql 提示符内）。服务器正确 PG 用户为 xinlan，`-W` 提示时输入其现有密码，无需安装 PostgreSQL：

```bash
cd /opt/xinlan/xinlan_auxiliary_scheduling
sudo -u postgres pg_dump -Fc xinlan_auxiliary_schedule > /tmp/xinlan_before_order_detail_20261103.dump
psql -h 127.0.0.1 -p 5432 -U xinlan -d xinlan_auxiliary_schedule -W -v ON_ERROR_STOP=1 -f basic_framework-master/backend/sql/manual/070_xinlan_order_detail_mes_csv.sql
```

3. 发布本次后端和前端静态文件，重启后端。若使用现有 `/usr/local/sbin/xinlan-deploy`，确认它拉取的分支已包含这些文件；99 SQL 在当前工作区原为未跟踪文件，不能假定 git 拉取会自动带过去。发布后检查：

```bash
sudo systemctl restart xinlan-backend.service
sudo systemctl status xinlan-backend.service --no-pager
sudo nginx -t
```

4. Node-RED 导入并替换 `node_red_aps_safe_migration/flows_latest_fixed.json` 的相同 ID 节点，保留服务器连接凭据，不创建重复轮询流。模板内 SQL 与 `99_all_in_one_corrected.sql` 同步。
5. 确认对应抽取水位不会跳过新增列：对订单主/从表做一次受控完整重新抽取，补齐 POPO_TYPE、CRAFTCODE、ZHIZHOU；随后执行一次新版全流程清洗回写，再恢复正常增量。不要以“重跑清洗”代替重新抽取，否则新增源列仍会是空。
6. 浏览器强制刷新，重新读取真实正式排产方案，勾选链路，打开 MES 面板并点“导出派工CSV”。对历史链路，不会自动替换 route_id；不能通过随意更改锁定状态来绕过校验。

## 验收查询

下面在 psql 中执行；`\pset pager off` 需单独一行输入。

```sql
SELECT count(*) AS usable_details FROM stg.aps_order_detail;
SELECT orderid,batchno,itemno,idkey FROM stg.aps_order_detail_orphan ORDER BY orderid,batchno;
SELECT order_no,seq_no,order_product_no,source_detail_key,production_quantity
FROM public.xinlan_original_order ORDER BY order_no,seq_no;
SELECT so.sales_order_no,l.line_no,p.product_code,l.source_detail_key,l.quantity
FROM public.xinlan_sales_order so
JOIN public.xinlan_sales_order_line l ON l.tenant_id=so.tenant_id AND l.sales_order_id=so.id
JOIN public.xinlan_product p ON p.tenant_id=l.tenant_id AND p.id=l.product_id
ORDER BY so.sales_order_no,l.line_no;
SELECT route_code,route_version,source_version,status
FROM public.xinlan_process_route WHERE source_system='ERP' ORDER BY route_code,route_version;
SELECT tenant_id,batch_no,revision,exported_at FROM public.xinlan_mes_csv_export ORDER BY exported_at DESC;
SELECT table_name,status,error_detail,finished_at FROM stg.etl_log
WHERE status='FAILED' ORDER BY id DESC LIMIT 30;
```

原始订单数、销售主表数、销售明细数、路线版本数、生产批次数、工序任务数分别统计不同业务对象，不要求强行相同。应逐个明细身份核对关联、数量口径及异常原因。

## 本机验证范围

- Oracle 只读核实 IDKEY、ORDERID、BATCHNO、ITEMNO、CRAFTCODE、ZHIZHOU、ORDERQTY、PEIBUAMOUNT、JINGCHANGAMOUNT、ITEM_C_SPEC 存在。
- 当前 Oracle 样本 52 条明细，其中 34 条可关联主表、18 条无主表；这是本机样本，不代表服务器生产全量。
- 当前 PG 原始层可用范围计算出 21 条路线、126 道工序、21 条排产参数；所有真实数据计算均为只读结果，临时架构校验事务已回滚。
- PG 验证 17 条相关清洗语句，拆单 UPSERT 可 PREPARE，CSV 查询可 EXPLAIN；这不是服务器完整迁移已成功的声明。
- 23 项相关测试通过；单元测试与浏览器脚本模拟覆盖 CSV 原量值、窗口、合缸成员、UUID、下载不改变 MES 状态、多明细推送/确认。尚未向 Oracle 执行任何 INSERT/UPDATE。

2026-11-03 后续复测：本机应用所连 PG 已实际执行 070 结构升级，不再仅是回滚验证；原始订单及销售明细各 35 条，其中各 21 条已回填精确来源键。37 个列表/页面查询和 114 个详情/就绪性查询成功。100 项相关后端回归通过；5 个真实可导出批次生成 10 行 CSV，验证各工序轴型一致、51 列、原量值及重复导出稳定。试排、正式排产校验及 CSV 测试事务全部回滚，未写 Oracle。完整页面视觉验收仍未完成，详见 outputs/full_system_audit_20261103/复测结果与CSV字段说明.md。

2026-11-03 续测：按用户确认的初始工序状态、具体织造车间和原始经长更新 CSV。102 项后端与 21 项前端回归通过，5 个真实批次的 CSV 在回滚事务中复核。各可见业务入口及系统设置子页已浏览器实际打开。完整结果与未验证写操作边界见 outputs/full_system_audit_20261103/完整页面验收_续测.md。


## MES CSV记录与预留备纱/整经回执接口（2026-11-03）

CSV 只代替对外传输。导出前仍检查正式方案、锁定、数量守恒、资源预占、工序依赖、物料、设备适配及日历。CSV生成记录为 EXPORTED，不能当作MES接收成功。新记录存入 xinlan_mes_csv_dispatch，保留原有 xinlan_mes_dispatch 表及数据。

本机应用开发PG已执行071结构升级；服务器需在070之后、发布后端之前执行：

```bash
cd /opt/xinlan/xinlan_auxiliary_scheduling
psql -h 127.0.0.1 -p 5432 -U xinlan -d xinlan_auxiliary_schedule -W -v ON_ERROR_STOP=1 -f basic_framework-master/backend/sql/manual/071_xinlan_mes_dispatch.sql
```

发布前完成现有数据库备份，发布本次前后端，重启后端并强制刷新浏览器。无需重新安装PG。此操作仅升级结构，不触发Oracle写入。新版结构不能省略，否则MES记录与回执查询会报错。

同批次、同来源/计划指纹的重复导出保持派工号及CSV行ID。明确点击“重新导出”后增加导出尝试记录，仍复用行ID；来源内容变化会阻止重用旧包。已生成派工包的任务调整必须先填写原因解锁，旧包失效后再调整并重新正式确认。

### 当前回执范围

按用户确认，先预留备纱YARN、整经WARP的状态接口。整经没有回执时显示“完成”，注明“无回执默认完成”；领纱不再按无回执默认完成，MES 下发后按纱线出库表（WMS-PICKED，批号 `PICK-<领料订单>-<纱种>`）的实际明细判定：批次需要的每种纱都能按“订单主单号 + 纱种”匹配到出库行才为“已完成”，只匹配到一部分为“领纱中”，没有匹配行为“待领纱”。两个阶段的实际完成时间在无真实回执时为空，不生成完成数量、生产报工、库存流水或资源释放。真实回执优先于上述默认与出库判定。库存是否充足仍读取真实库存和预占数据，领纱完成不等于库存齐套。

出库行由 ETL 3b 按“领料订单 × 纱种”聚合，不带生产批次号与产品编码，因此领纱完成态只能精确到订单+纱种：同一订单同一纱种下的各个拆单批次会同时变为已完成。

Oracle X_CUSTOMORDERDETAIL.STATUS 注释为订单状态，本机52条：备纱中31、已排产14、未下达5、已下达2。它不能证明整经完成，也不能以已排产证明备纱完成。本版保留其订单状态语义，不自动转换为两阶段执行回执。

接口统一前缀 `/api/v1/xinlan/schedules`，沿用应用Bearer认证及租户隔离：

- GET `/mes-dispatches`：查询数据库派工记录，需要排产查询权限。
- POST `/mes-preparation-status`，请求 `{"batch_nos":["实际批次号"]}`：查询领纱/整经状态（领纱按WMS出库明细判定，整经缺省按完成），每次最多256批次，需要排产查询权限。
- POST `/mes-receipts`：预留状态回执，需要排产下发权限。尚未接入外部MES自动推送或Oracle轮询。
- POST `/mes-dispatches/{dispatch_no}/retry`：重新导出已有包，需要排产下发权限。

状态回执示例（派工号、回执号和时间需使用真实数据）：

```json
{
  "dispatch_no": "从mes-dispatches查询到的实际派工号",
  "receipt_no": "来源系统唯一回执号",
  "source": "MES",
  "stage": "YARN",
  "status": "IN_PROGRESS",
  "actual_at": "2026-11-03T09:00:00+08:00",
  "message": "备纱中"
}
```

stage仅YARN/WARP；status仅PENDING/IN_PROGRESS/COMPLETED/FAILED。时间必填、带时区且不能晚于当前时间。相同回执号与内容重复请求幂等；相同编号内容冲突、状态时间倒退、完成状态回退、跨租户、旧包失效或任务版本改变均拒绝。回执当前只更新前置状态，不更新染色、织造等实际执行事实。

### 新版验证及限制

120项相关后端测试通过；前端CSV及回执脚本通过；真实PG回滚验证13项派工/回执生命周期检查，实际HTTP查询正常且拒绝染色工序回执。5个历史批次在新版终检中均因工序交接时窗不足被阻止，不代表已成功下发。前文5批次导出成功记录为此前版本结果，不能作为本版终检通过的依据。本版未进行新的完整页面视觉验收，未向Oracle写入。
