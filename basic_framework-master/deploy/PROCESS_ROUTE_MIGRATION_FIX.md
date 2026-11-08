# 工艺步骤引用保护与验证（2026-10-30）

已修正 `node_red_aps_safe_migration/flows_latest_fixed.json` 的内联迁移 SQL，只改 SQL 模板节点 `37ecf046deb7c0db`，不改连接、凭据、定时器、销售拆单或实际了机桥接节点。工作区的单页版、Q01/Q02 版、修正版及 SQL 导出同步更新；Gitee 中以 `flows_latest_fixed.json` 为发布入口。

## 行为

- 已被任意状态任务引用的路线，若同版本的工序集合、顺序或状态改变，隔离整条路线的本轮回写，保留原步骤、路线及排产参数。不会插入新的有效步骤后再混用旧步骤。其他路线和主数据继续同步。
- 原路线 id 映射仍保留；新路线版本可以新增；无任务引用的路线仍按清洗结果更新、清理。跨租户按租户及路线版本匹配。
- `stg.etl_log` 记录 `REFERENCED_ROUTE_CHANGE` 和受影响路线，状态为 `PARTIAL`。这不是变更已生效的成功提示。先核对 Oracle 工艺来源；确需变更应发布新路线版本，再走现有解锁、重新生成流程处理未执行方案。已执行任务不自动改指。
- 新增 `fk_aps_task_process_step` 外键，`ON DELETE RESTRICT NOT VALID`。不扫描或自动修复历史悬空引用；新建悬空引用和删除被引用步骤会被数据库拒绝。首次安装仅等锁 1 秒，拿不到锁则退出，空闲后重试。
- 装载 21 和清理 22 在同一事务内，路线或步骤装载失败就禁止清理。并发任务在保护快照之后引用待删步骤时，外键使 21/22 一起回滚，不能留下新增与旧步骤混杂的半成品。

## 服务器操作

将本次修改上传 Gitee 后，使用现有一键部署命令拉取。数据库保护需先由表所有者或 postgres 安装一次：

```bash
cd /opt/xinlan/xinlan_auxiliary_scheduling
sudo /usr/local/sbin/xinlan-deploy
sudo -u postgres psql -X -v ON_ERROR_STOP=1 -d xinlan_auxiliary_schedule \
  -f basic_framework-master/backend/sql/manual/054_xinlan_task_process_step_reference_guard.sql
```

如 054 提示锁超时，待当前数据库写入结束后重试；不要结束未知事务。脚本可重复执行。Node-RED 的内联 SQL 也包含幂等安装检查，预先由 postgres 安装可避免迁移账号没有 ALTER TABLE 权限。

备份服务器现有 Node-RED 流程，导入更新的 `flows_latest_fixed.json`。确认保留现场连接配置且只有一套迁移定时器后部署，执行一轮抽取及清洗回写。已有服务器独有节点应保留，不用整包覆盖删除。单纯运行一键部署不会更新正在运行的 Node-RED 流程。

回写结束后执行：

```bash
sudo -u postgres psql -X -v ON_ERROR_STOP=1 -d xinlan_auxiliary_schedule \
  -f basic_framework-master/deploy/sql/verify_process_route_references.sql
```

结果应有 `fk_aps_task_process_step`；`convalidated=false` 是本次保留旧坏数据的预期状态。旧悬空任务列表须单独修复；本修复不代替 plan98 数据修复，也不宣称旧任务已恢复或所有正式排产条件均通过。连跑两轮后不应新增悬空任务。若出现保护日志，核对其中路线并处理版本变更，不应反复重新生成来绕过。

## 已验证

运行 `basic_framework-master/deploy/tests/test_process_route_reference_guard.py`，连接本机 PG，实际执行流程中的装载、清理 SQL 和后台数量校验器；使用 PG 临时表，结束全部回滚，不改业务表或生产约束。

覆盖：旧运行/完成任务和共享批次数量关联保持；工序顺序变更、重复工序隔离；未使用路线更新；租户隔离；重复迁移幂等；新版本新增且旧任务不换版本；数据库拒绝删除在用步骤及新悬空引用；模拟保护快照后新增任务时两段回滚；装载不完整时禁止清理。

`test-beam-auto-sync.mjs` 与前端 48 项整经交接、40 项织轴依据及初始加载检查通过。旧 `test_beam_flow.mjs` 要求合页后的完整流程与旧 Q01/Q02 整包完全相同，该假设已不成立，会因原有标签页/桥接布局差异失败；它不作为本次修复验收项。未远程连接服务器执行迁移或正式排产，现场验证仍需按以上步骤完成。
