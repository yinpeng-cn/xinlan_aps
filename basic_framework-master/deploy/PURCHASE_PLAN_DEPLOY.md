# 采购计划真实业务功能部署与验收

## 已有 ERP 单据关联补齐（2026-11-02）

本次补齐通过 PostgreSQL 已有 stg 快照批量只读关联，不调用 Oracle，不触发采购同步，不新增库存。已安装062/063的环境只需发布前后端代码；本次关联无新增数据库迁移，不必重跑Node-RED全流程。服务器未安装基础结构时仍按下文顺序执行062/063。

| 页面内容 | 来源和口径 |
| --- | --- |
| 计划号 | 已迁移 requirement_no；源申请 CODE + 纱线 YARNSTYLE |
| 合同号 | SRM_BUY_YARNREQDTL.PONO；不冒充正式采购单号 |
| 单据日期 | SRM_BUY_YARNREQ.CREATE_TIME，标注“申请日期” |
| 纱线编码 / 规格 | 明细 YARNSTYLE 关联现有物料主数据；保留已解析的规格 |
| 来源 / 周期 | ERP采购申请；源数据无APS预测周期则显示“周期未记录” |
| 采购数量 | 明细 REQ_QTY，标注“申请数量”；NOTBUY仅在详情显示为源未购量 |
| 已到货 | 申请 CODE → 入库单 REQUIST_NO，按同一YARNSTYLE汇总入库明细 INQTY；不受源申请过时的未入库状态影响 |
| 供应商 / 单价 | 明细 GONGYINGSHANG / PRICE（含税单价）；多值保留源明细，单价不一致不展示统一单价 |

NEEDDATE仅作申请需求日期，不当作供应商承诺到货日或APS最迟到货日。未匹配入库凭证显示“待核对”，不能断言尚未到货。ERP关联申请只读，前后端均阻止将其重复手工入库；本地APS计划原有流程保持可用。

本机只读验收：20/20条申请匹配合同、价格、供应商及入库凭证，申请与实收合计均为60,986.6kg。该结论限于本机已有快照，服务器发布后需核对服务器自身数据。

本次保留高保真采购主表、筛选、操作列、抽屉和弹窗布局，补齐本地采购计划业务。**不开发 ERP/WMS 后续同步，不向外部系统创建采购订单或入库单。**“刷新采购状态”只重新读取 PostgreSQL。

## 服务器升级

需先将本次前后端代码、SQL 062/063 发布到服务器仓库。以下在 MobaXterm 的 shell（`nodered@...$`）执行，不要粘贴到 `psql =>` 提示符。

```bash
cd /opt/xinlan/xinlan_auxiliary_scheduling
backup_dir="$HOME/xinlan-purchase-backup-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$backup_dir"
sudo -u postgres pg_dump -Fc xinlan_auxiliary_schedule > "$backup_dir/xinlan_auxiliary_schedule.dump"
pg_restore --list "$backup_dir/xinlan_auxiliary_schedule.dump" > "$backup_dir/backup.contents.txt"
```

备份成功后按顺序升级结构；每个文件是一个事务，报错立即停止，不要继续重启部署：

```bash
sudo -u postgres psql -X -v ON_ERROR_STOP=1 -d xinlan_auxiliary_schedule -f basic_framework-master/backend/sql/manual/062_xinlan_purchase_arrival_plans.sql
sudo -u postgres psql -X -v ON_ERROR_STOP=1 -d xinlan_auxiliary_schedule -f basic_framework-master/backend/sql/manual/063_xinlan_purchase_plan_lifecycle.sql
```

062 是现有采购待到分批计划的结构依赖；063 在其基础上统一采购保障视图。先062再063，避免062覆盖扩展后的视图。SQL可重复执行，不重跑迁移全流程，不清空订单、历史采购、库存或排程。

```bash
sudo /usr/local/sbin/xinlan-deploy
sudo nginx -t
sudo systemctl status xinlan-backend.service --no-pager
```

浏览器强制刷新。先升级数据库再启用新版后端；新模型读取新增字段，未升级结构时不能直接运行新版后端。本地数据库未自动执行这些升级。

后端详细接口与隔离测试说明见 [后端契约](../backend/app/plugin/module_xinlan/yarn/PURCHASE_PLAN_DEPLOY.md)。

## 操作口径

- **生成计划**：需求按真实链路预计用料日逐日汇总，缺口=毛需求+安全库存-初始可用现货-有效采购保障；需求只扣一次。生成数量按原高保真建议取整，允许在草稿中修改。服务端分配唯一计划号。
- **提交/批量提交**：保存本地审核状态，批量操作逐条报告成功与失败，不等于ERP审核或下单。
- **下单**：登记在外部采购系统已形成的真实采购单号、单据日期、供应商和确认的分批到货计划。没有这些依据，不允许直接标记为已下单。
- **采购保障**：草稿和已提交计划不计入保障。已下单计划仅按各确认批次日期及待到数量计入预测；相同采购单和物料的ERP记录存在时以ERP记录为准，不叠加本地计划。重复本地单据登记被拒绝；库存页与排产读取同一供应口径。
- **实际到货**：填写实际到货单号、时间、数量、计划批次、仓库、库位和检验状态；可填写实际批号。计划实收、分批实收、库存与审计在同一事务保存，幂等请求不会重复入库，超收/未来实际到货/重复单据被拒绝。
- **质量状态**：合格才参与可用现货；待检、不合格会登记实收，但不作为合格库存供应生产。已由ERP记录管理的采购单禁止在APS重复人工增库存。
- **编辑**：草稿/已提交可维护真实字段；已下单或部分到货仅允许调整分批安排，不能减少已收批次数量或删除已收批次；终态只读。
- **取消**：仅未下单计划允许取消；APS不代替外部采购系统取消已下单采购。
- **详情/导出**：展示数据库真实单据、分批计划、实收与操作人履历，CSV按当前筛选导出。单价未知时不显示金额；未知供应商、历史周期、履历不补造。
- **日期**：待排产链路不伪造具体最迟到仓节点；确认的分批计划到货日与排产最迟到仓要求分别保存，保障按计划到货日入账。

历史记录的未知价格、外部采购单、分批到货、操作者与变更历史保持空值；本次升级不会把旧模拟记录转换成真实单据。采购计划号是APS内部编号，不是ERP采购单号。

## 验收

先在测试环境用真实可追溯单据核对，业务库不要点击虚构到货来验证。

1. 编辑供应商、数量、单价、备注、紧急度、分批日期后刷新，核对值保留。
2. 提交/批量提交后刷新，状态保留；接口错误必须显示失败。
3. 未填写真实外部单号/日期/分批计划，不能登记下单。
4. 两批到货分别登记，不重复累计；超收、同单重复操作或并发操作被阻止。
5. 合格入库增加可用库存；待检/不合格不增加合格可用现货。
6. 草稿不抵扣缺口；同采购单/物料不在ERP与APS两处重复抵扣。
7. 详情没有虚构价格、供应商、采购单、客户、履历；刷新仅PG读取，不发起ERP/WMS同步。

自动化：`frontend/scripts/test-purchase-plan.mjs`（浏览器夹具）、`test-purchase-supply.mjs`（逐日需求/供应口径），后端 `tests/test_yarn_purchase_lifecycle.py` 使用独立 PostgreSQL 测试容器，不连接业务配置数据库。具体测试运行前请阅读测试文件的专用数据库要求。
