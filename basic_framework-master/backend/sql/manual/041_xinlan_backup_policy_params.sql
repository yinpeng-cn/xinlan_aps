-- ============================================================================
-- 鑫兰辅助排程 · 041：备份策略参数对齐设置页「自动备份策略」三项
-- 目标库：xinlan_auxiliary_schedule
--
-- 背景：040 号脚本先按「保留天数」写了 xinlan_backup_keep_days，但高保真设计图的
--       右侧策略栏是「备份频率 / 执行时间 / 保留版本数」三项。现按图改为
--       频率 + 时刻 + 版本数，keep_days 已无代码读取，一并删除，避免留下死参数。
--
-- 本脚本可重复执行（插入用 WHERE NOT EXISTS，删除按 key 精确匹配）。
-- 依据：integration/backup.py:BackupService.policy() 读这三个键；
--       controller.py 的 PUT /integration/backup/policy 负责写。
-- ============================================================================

BEGIN;

-- ----------------------------------------------------------------------------
-- § 1 新增两个策略键（保留版本数取代原来的保留天数）
--
-- xinlan_backup_frequency：daily / weekly / monthly。weekly 取每周一，
--   monthly 取每月 1 日，与 backup.py:_cron_of 的 cron 表达式一一对应。
-- xinlan_backup_keep_count：最新 N 个成功归档的文件保留在磁盘上，
--   更早的删文件、记录标 EXPIRED（记录本身不删，审计要能看到曾经备份过）。
--   取值范围 1~365，超出后端会拒绝保存。
-- 两项改完都需重启后端，定时任务才会按新策略重新登记。
-- ----------------------------------------------------------------------------
INSERT INTO public.sys_param
    (config_name, config_key, config_value, config_type, status, description, tenant_id, uuid, created_time, updated_time)
SELECT v.config_name, v.config_key, v.config_value, FALSE, '0', v.description, '1', v.config_key, now(), now()
FROM (VALUES
    ('备份频率',     'xinlan_backup_frequency',  'daily', '每天 / 每周 / 每月；每周=周一、每月=1 日。改后需重启后端才重新登记定时任务'),
    ('保留版本数',   'xinlan_backup_keep_count', '7',     '最多保留多少个成功归档，更早的删文件并标 EXPIRED。取值 1~365')
) AS v(config_name, config_key, config_value, description)
WHERE NOT EXISTS (SELECT 1 FROM public.sys_param p WHERE p.config_key = v.config_key);

-- ----------------------------------------------------------------------------
-- § 2 删除 040 草稿里的按天保留键
--
-- 该键是 040 号脚本自己写入的，写完后策略改成按版本数保留，代码已不再读取它。
-- 留着会在库里出现一个没人读的参数，故按 key 精确删除，限 tenant_id='1'。
-- ----------------------------------------------------------------------------
DELETE FROM public.sys_param
 WHERE config_key = 'xinlan_backup_keep_days' AND tenant_id = '1';

COMMIT;

-- ============================================================================
-- 复核（只读）
-- ============================================================================
SELECT config_key AS 参数键, config_value AS 值, config_name AS 名称
  FROM public.sys_param
 WHERE config_key LIKE 'xinlan_backup_%' OR config_key = 'xinlan_pg_bin_dir'
 ORDER BY config_key;

SELECT id AS 任务, job_state AS 状态, next_run_time AS 下次执行
  FROM public.apscheduler_jobs
 ORDER BY next_run_time NULLS LAST;
