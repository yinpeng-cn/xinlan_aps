# 采购计划闭环部署与契约

## 本次范围

只实现 PostgreSQL 本地采购计划、真实外部单据登记、分批收货、库存与审计事务；无 ERP 下单 API、无新增 ERP/WMS 同步。`POST /yarn/sync/{scope}` 只重新读取 PG。本次未执行业务数据库迁移、未写入业务数据，前端由本任务另行配套修改。并发修改的采购待到 arrivals.py、062 迁移及其接口予以保留。

## 迁移及部署

1. 暂停采购写请求，保存当前后端部署版本。先备份目标数据库，验证备份可读取；操作人员自行设置目标连接，避免把业务连接用于下面的测试命令。
2. 在 backend 目录依次执行 **当前版本 062，再执行 063**。063 依赖 062 的 `xinlan_purchase_arrival_plan` 表字段，并覆盖统一供应视图；不要在 063 后单独重新执行 062，否则会丢失本地计划供应分支。

```powershell
# $purchaseDbUrl 由部署人员指定真实目标；不要在日志中打印。
pg_dump --dbname=$purchaseDbUrl --format=custom --file=purchase_before_063.dump
if ($LASTEXITCODE -ne 0) { throw '数据库备份失败' }
pg_restore --list purchase_before_063.dump
if ($LASTEXITCODE -ne 0) { throw '备份目录检查失败' }
psql --dbname=$purchaseDbUrl -v ON_ERROR_STOP=1 -f sql/manual/062_xinlan_purchase_arrival_plans.sql
if ($LASTEXITCODE -ne 0) { throw '062失败，停止部署' }
psql --dbname=$purchaseDbUrl -v ON_ERROR_STOP=1 -f sql/manual/063_xinlan_purchase_plan_lifecycle.sql
if ($LASTEXITCODE -ne 0) { throw '063失败，停止部署' }
```

3. 部署 yarn 后端文件并重启后端进程；按现有 `backend/DEPLOY.md` 的 systemd 部署，使用 `sudo systemctl restart xinlan-backend.service`，再检查服务状态和日志；其他运行方式重启实际后端进程。数据库与新后端须配套发布。
4. 只读验证：查询采购计划、库存、在途列表及 `public.xinlan_purchase_supply`；核对未知单价/供应商/单据为空、真实历史生成时间未变、旧计划没有被补造 PO/分批/审计。生产收货验收应由用户按真实业务单据操作，不用测试单据写入业务库。

063 包含事务，可重复执行；仅执行 DDL，不执行历史业务数据 UPDATE/INSERT，不补造历史。保留现有 supplier_code、created_time、version。required_at 放宽为空，毛需求允许零。新增 receipt 表、JSON 日志/分批字段及索引。新增字段为空不等于零或未知事件已发生。历史已实收但缺少分批凭证时，拒绝推定分配；须另行依据真实凭证审核迁移。

回退：先停采购写请求。DDL 失败会回滚本文件事务；若 062 已成功而 063 失败，修复后重跑 063。已有新收货记录时，不自动删表或回滚历史库存，先保留凭证与库存一致性并人工核对。完整恢复备份会丢失备份后的真实交易，应在核对影响后由部署人员处理。

## 接口契约

路径前缀 `/api/v1/xinlan/yarn`；沿用现有权限认证，actor 只取 `AuthSchema.user.id/username`。

- POST `/purchase-plans`：新计划号服务器 UUID；未知客户端 plan_no 不能决定新计划编号。已有 plan_no 仅 PROPOSED 且 version 匹配时允许重算需求快照，记录真实审计。字段 `supplier_code/unit_price/horizon/source/urgency/remark/delivery_schedules` 持久化；unit_price 和 required_at 可空。
- PUT `/purchase-plans/{plan_no}`：只传变化字段，version 可选；冲突返回 409。draft→submitted→ordered；draft/submitted 可取消。到货状态只由收货产生。ordered 登记必须有真实 `purchase_order_no/document_date(YYYY-MM-DD)` 和分批合计等于采购量。不生成或回写 ERP 采购单。
- 分批输入 `delivery_schedules:[{id:UUID,date:YYYY-MM-DD,qty,received_qty?}]`，输出 `deliverySchedules`；received_qty 仅允许回显服务器值，不能修改。已下单/部分到货仅允许调整真实分批，保留已有实收；终态不可编辑。历史缺失外部单据可补真实登记，不能改写已存在单据。
- POST `/purchase-plans/{plan_no}/receipts` 必填 `quantity/warehouse_code/location_code/request_id(UUID)/receipt_no/received_at(带时区且不晚于当前时间)/schedule_id(UUID)/quality_status`，可选 `lot_no`。质量必选 `QUALIFIED/PENDING/UNQUALIFIED`，无默认值。实收按所选批次累计，不能超收。待检/不合格增加实收库存账，但不计可用现货。
- request_id 在租户内唯一；相同内容重试不重复入库，改变内容返回409。计划内相同 receipt_no+schedule_id 再次登记返回409。计划、批次实收、库存、receipt、审计同一事务。追加实际库存批次必须为 APS/MANUAL_RECEIPT 且物料/库位/质量一致；外部快照拒绝累加。未提供实际批次时只生成内部库存批号，receipts.lot_no 仍为 null，内部编号另见 inventory_lot_no。
- 同 tenant+PO+material 的非取消本地计划拒绝重复登记（事务 advisory lock）。同键存在任意状态 ERP 在途记录时，禁止 APS 手工入库，统一供应视图完全采用 ERP 分支，不重复本地。不同 PO 正常独立供应。
- 输出 camelCase，增加 `version/deliverySchedules/receipts/changeLogs/supplierSuggestions`。receipts 包含 receipt_no/received_at/quantity/warehouse_code/location_code/lot_no/schedule_id/quality_status；changeLogs 含 time/operator/actor/event/field/oldValue/newValue/reason。expectedDate 为首个真实分批日期，无计划为空；latestDate 使用可空 required_at；generatedAt 只用真实 created_time。
- 库存 orders 保留真实试排链路，并标识 planConfirmed/phase。毛需求包含试排，不生成虚假订单或历史。供应商未知为空，supplierSuggestions 按同物料在途历史频次取 top8。purchaseSupply7/14/30 只计合法本地真实分批剩余量，且排除 ERP 同键与重复本地计划；demand7/14/30、reserved 使用真实链路需求。
- 统一供应视图保留 062 ERP 分支并追加合法本地 SENT/PART_RECEIVED 分批，ERP 任意状态同键优先。本地 transit_id 使用负 plan.id，保持与 ERP 正 id 区分。schedule/service.py 使用排除状态过滤，接受 SENT/PART_RECEIVED，无需修改。

## 本机隔离验证

测试固定连接独立容器 `127.0.0.1:55463/purchase_tests`，不读应用业务连接；会重建该容器库中的测试表，不能转向业务库。若端口或容器名已被占用先确认占用来源，不要复用业务服务。

```powershell
docker run --detach --name xinlan-purchase-tests-20261102 --publish 127.0.0.1:55463:5432 --env POSTGRES_PASSWORD=purchase-tests-only --env POSTGRES_DB=purchase_tests postgres:16-alpine
docker exec xinlan-purchase-tests-20261102 pg_isready -U postgres -d purchase_tests
# 在 backend 目录运行；等待 pg_isready 成功后再测试。
.\.venv\Scripts\python.exe -m pytest tests/test_yarn_purchase_lifecycle.py -q
# 测试结束后仅清理上述测试容器。
docker rm --force xinlan-purchase-tests-20261102
```

验证结果：27 passed。覆盖真实 PG 持久化、旧表升级及重复迁移、不造历史、状态流转、version、真实 actor、分批保障、同 PO 并发登记拒重、ERP 任意状态优先、同请求并发重试、重复真实到货单拒收、超收、质量、外部快照拒绝累加、失败事务整体回滚，以及供应商 top8。测试依赖现有 .venv 中 pytest/asyncpg/psycopg。
