"""Xinlan 集成观测：ERP→APS 迁移记录、审计日志聚合与数据库快照的只读查询。

系统设置里的「数据同步中心」「审计日志」「备份与恢复」三页此前是前端内置的假数据。
本模块只读：不触发同步、不改任何业务表。

数据来源：
* 同步记录 = ``stg.etl_log``（由 node-red 的全量迁移写入，Python 侧不写）；
* 审计列表 = ``sys_log``（框架的操作日志，只记录写操作）+ 业务对象回查 +
  ``xinlan_schedule_change_audit`` 提供的变更前后值；
* 快照信息 = ``information_schema`` + 各业务表 ``count(*)`` / ``max(updated_time)``。
"""

import csv
import io
import json
import re
from datetime import timedelta

from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import CustomException

# 只暴露业务表：框架表（system_*、sys_*）与迁移中间层（stg.*）不给页面导出。
BUSINESS_TABLE_RE = re.compile(r"^xinlan_[a-z0-9_]{1,60}$")
EXPORT_ROW_LIMIT = 50000

# 审计列表一次扫描的上限：只在最近这么多条写操作里做归类与分页。
AUDIT_SCAN_LIMIT = 5000
API_PREFIX = "/api/v1"

# 页面时间一律按东八区输出为不带时区的字符串，避免前端再做时区换算。
SYNC_TIMEZONE = "Asia/Shanghai"

# 「模块」列的归类规则：按接口路径前缀匹配，顺序即优先级。
AUDIT_MODULE_RULES: list[tuple[str, str]] = [
    ("/xinlan/schedules", "计划排产"),
    ("/xinlan/production-batches", "生产批次确认"),
    ("/xinlan/workshop-calendars", "车间日历"),
    ("/xinlan/yarn", "纱线管理"),
    ("/xinlan/customers", "客户主数据"),
    ("/xinlan/beams", "织轴台账"),
    ("/xinlan/reeds", "钢筘台账"),
    ("/xinlan/equipment", "设备状态与停机记录"),
    ("/xinlan/process-routes", "工艺数据"),
    ("/xinlan/operations", "工艺数据"),
    ("/xinlan/orders", "订单管理"),
    ("/xinlan/integration", "集成观测"),
    ("/system/auth", "登录认证"),
    ("/system/user", "账号与权限"),
    ("/system/role", "账号与权限"),
    ("/system/menu", "账号与权限"),
    ("/system/dept", "账号与权限"),
    ("/system/param", "系统参数"),
    ("/system/log", "审计日志"),
    ("/system/notice", "公告通知"),
]
AUDIT_MODULE_OTHER = "其他"

# 「风险」列的判定规则（库里没有这一列，只能按接口语义推导，规则在页面上公示）：
# 命中高风险词 → HIGH；命中中风险词 → MEDIUM；其余写操作 → 普通。
AUDIT_HIGH_PATTERNS = (
    "%解锁%", "%删除%", "%停用%", "%确认排产方案%", "%确认方案并生成排产链路%",
    "%角色授权%", "%登录%", "%重置密码%", "%恢复%",
)
AUDIT_MEDIUM_PATTERNS = (
    "%生成%", "%新增%", "%修改%", "%调整%", "%锁定%", "%同步%", "%重算%",
    "%插单%", "%导入%", "%导出%", "%拆%", "%日历%", "%上传%",
)

# 「业务对象」从接口路径里提取：命中即作为对象，再按 id 回查业务编号。
AUDIT_OBJECT_PATTERNS: list[tuple[str, str]] = [
    (r"/by-order/(?P<order_no>[^/]+)", "order_no"),
    (r"/original-orders/(?P<order_no>[^/]+)", "order_no"),
    (r"/schedules/tasks/(?P<task_id>\d+)", "task_id"),
    (r"/schedules/plans/(?P<plan_id>\d+)", "plan_id"),
    (r"/plans/(?P<plan_id>\d+)", "plan_id"),
    (r"/customers/(?P<customer_id>\d+)", "customer_id"),
    (r"/beams/(?P<beam_id>\d+)", "beam_id"),
    (r"/reeds/(?P<comb_id>\d+)", "comb_id"),
    (r"/machines/(?P<machine_id>\d+)", "machine_id"),
    (r"/users?/(?P<user_id>\d+)", "user_id"),
    (r"/roles?/(?P<role_id>\d+)", "role_id"),
]
JSON_PREVIEW_LIMIT = 160


class IntegrationService:
    """集成观测业务层：全部为只读查询。"""

    @staticmethod
    async def business_tables(session: AsyncSession) -> list[str]:
        rows = (
            await session.execute(
                text(
                    """
                    SELECT table_name FROM information_schema.tables
                    WHERE table_schema = 'public' AND table_name LIKE 'xinlan\\_%' ESCAPE '\\'
                    ORDER BY table_name
                    """
                )
            )
        ).scalars().all()
        return [str(name) for name in rows if BUSINESS_TABLE_RE.match(str(name))]

    @staticmethod
    async def etl_overview(
        session: AsyncSession,
        tenant_id: str,
        limit: int = 200,
        stage: str | None = None,
        status: str | None = None,
        keyword: str | None = None,
    ) -> dict:
        """返回最近若干条迁移明细 + 按批次汇总，供「数据同步中心」列表与指标卡使用。"""

        where = []
        params: dict = {"limit": max(1, min(limit, 1000))}
        if stage:
            where.append("stage = :stage")
            params["stage"] = stage
        if status:
            where.append("status = :status")
            params["status"] = status
        if keyword:
            where.append("table_name ILIKE :keyword")
            params["keyword"] = f"%{keyword.strip()}%"
        clause = ("WHERE " + " AND ".join(where)) if where else ""

        rows = (
            await session.execute(
                text(
                    f"""
                    SELECT id, etl_batch_id, table_name, stage, src_factory, attempt_no,
                           processed_rows, rejected_rows, status, started_at, finished_at,
                           ROUND(EXTRACT(EPOCH FROM (finished_at - started_at))::numeric, 2) AS seconds,
                           left(coalesce(error_detail::text, ''), 500) AS error_text
                    FROM stg.etl_log
                    {clause}
                    ORDER BY started_at DESC
                    LIMIT :limit
                    """
                ),
                params,
            )
        ).mappings().all()

        batches = (
            await session.execute(
                text(
                    """
                    SELECT etl_batch_id,
                           min(started_at) AS started_at,
                           max(coalesce(finished_at, started_at)) AS finished_at,
                           count(*) AS steps,
                           count(*) FILTER (WHERE status = 'SUCCESS') AS success_steps,
                           count(*) FILTER (WHERE status = 'PARTIAL') AS partial_steps,
                           count(*) FILTER (WHERE status = 'FAILED') AS failed_steps,
                           count(DISTINCT table_name) AS tables,
                           coalesce(sum(processed_rows), 0) AS processed_rows,
                           coalesce(sum(rejected_rows), 0) AS rejected_rows
                    FROM stg.etl_log
                    GROUP BY etl_batch_id
                    ORDER BY min(started_at) DESC
                    LIMIT 20
                    """
                )
            )
        ).mappings().all()

        return {
            "rows": [dict(row) for row in rows],
            "batches": [dict(row) for row in batches],
            "row_limit": params["limit"],
        }

    @staticmethod
    async def sync_overview(session: AsyncSession, tenant_id: str) -> dict:
        """数据同步中心：ERP 单一来源的实况 + 指标卡 + 数据对账卡，全部取自实时库。

        本系统只有一条真实集成链路（node-red 把 ERP 整库迁到 APS），所以来源系统只有
        ERP 一行；页面上的「立即全量同步 / 重试失败」由前端置灰，因为 Python 侧不触发迁移。
        """

        latest = (
            await session.execute(
                text(
                    """
                    SELECT etl_batch_id,
                           min(started_at) AS started_at,
                           count(*) AS steps,
                           count(*) FILTER (WHERE status = 'SUCCESS') AS success_steps,
                           count(*) FILTER (WHERE status = 'PARTIAL') AS partial_steps,
                           count(*) FILTER (WHERE status = 'FAILED') AS failed_steps,
                           to_char(max(coalesce(finished_at, started_at)) AT TIME ZONE :tz, 'YYYY-MM-DD HH24:MI:SS') AS finished_at,
                           count(*) FILTER (WHERE finished_at IS NULL) AS running_steps,
                           count(DISTINCT table_name) AS objects,
                           coalesce(sum(processed_rows), 0) AS processed_rows,
                           coalesce(sum(rejected_rows), 0) AS rejected_rows,
                           ROUND(EXTRACT(EPOCH FROM (max(coalesce(finished_at, started_at)) - min(started_at)))::numeric, 1)
                               AS seconds
                    FROM stg.etl_log
                    WHERE etl_batch_id = (SELECT etl_batch_id FROM stg.etl_log ORDER BY started_at DESC LIMIT 1)
                    GROUP BY etl_batch_id
                    """
                ),
                {"tz": SYNC_TIMEZONE},
            )
        ).mappings().first()

        totals = (
            await session.execute(
                text(
                    """
                    SELECT count(DISTINCT table_name) AS all_objects,
                           count(DISTINCT etl_batch_id) AS all_batches,
                           count(*) FILTER (WHERE finished_at IS NULL) AS running_steps,
                           count(DISTINCT etl_batch_id) FILTER (WHERE started_at >= current_date) AS today_batches
                    FROM stg.etl_log
                    """
                )
            )
        ).mappings().first()

        next_run = (
            await session.execute(
                text(
                    """
                    SELECT date_trunc('day', (now() AT TIME ZONE :tz)) + INTERVAL '3 hours 30 minutes'
                        + CASE WHEN date_trunc('day', (now() AT TIME ZONE :tz)) + INTERVAL '3 hours 30 minutes'
                                  >= (now() AT TIME ZONE :tz)
                               THEN INTERVAL '0' ELSE INTERVAL '1 day' END AS next_started_at
                    """
                ),
                {"tz": SYNC_TIMEZONE},
            )
        ).scalar()

        reconcile = (
            await session.execute(
                text(
                    """
                    SELECT
                      (SELECT count(*) FROM xinlan_schedule_task t
                         LEFT JOIN xinlan_process_operation o ON o.id = t.process_operation_id
                        WHERE t.process_operation_id IS NOT NULL AND o.id IS NULL) AS dangling_task_operation,
                      (SELECT count(*) FROM xinlan_production_batch b
                         LEFT JOIN xinlan_process_route r ON r.id = b.route_id
                        WHERE b.route_id IS NOT NULL AND r.id IS NULL) AS dangling_batch_route,
                      (SELECT count(*) FROM xinlan_process_operation o
                         LEFT JOIN xinlan_process_route r ON r.id = o.route_id
                        WHERE o.route_id IS NOT NULL AND r.id IS NULL) AS dangling_operation_route,
                      (SELECT count(*) FROM xinlan_schedule_task t
                         LEFT JOIN xinlan_production_batch b ON b.id = t.batch_id
                        WHERE t.batch_id IS NOT NULL AND b.id IS NULL) AS dangling_task_batch,
                      (SELECT count(*) FROM xinlan_product p WHERE NOT EXISTS
                         (SELECT 1 FROM xinlan_process_route r WHERE r.product_id = p.id)) AS product_without_route,
                      (SELECT count(*) FROM xinlan_product p WHERE NOT EXISTS
                         (SELECT 1 FROM xinlan_product_resource_mapping m WHERE m.product_id = p.id)) AS product_without_mapping,
                      (SELECT count(*) FROM xinlan_product p WHERE NOT EXISTS
                         (SELECT 1 FROM xinlan_product_scheduling_parameter s WHERE s.product_id = p.id)) AS product_without_parameter,
                      (SELECT count(*) FROM xinlan_production_order) AS production_orders,
                      (SELECT count(*) FROM xinlan_production_order o WHERE EXISTS
                         (SELECT 1 FROM xinlan_production_batch b WHERE b.production_order_id = o.id)) AS orders_with_batch,
                      (SELECT count(*) FROM xinlan_production_batch) AS production_batches,
                      (SELECT count(*) FROM xinlan_schedule_task) AS schedule_tasks,
                      (SELECT count(*) FROM xinlan_machine) AS machines,
                      (SELECT count(*) FROM xinlan_beam) AS beams,
                      (SELECT count(*) FROM xinlan_comb) AS combs
                    """
                )
            )
        ).mappings().first()

        steps = int(latest["steps"] or 0) if latest else 0
        failed = int(latest["failed_steps"] or 0) if latest else 0
        partial = int(latest["partial_steps"] or 0) if latest else 0
        running = int(totals["running_steps"] or 0) if totals else 0
        if not latest:
            status = "NEVER"
        elif running:
            status = "RUNNING"
        elif failed:
            status = "FAILED"
        elif partial:
            status = "PARTIAL"
        else:
            status = "SUCCESS"

        reference_errors = (
            int(reconcile["dangling_task_operation"] or 0)
            + int(reconcile["dangling_batch_route"] or 0)
            + int(reconcile["dangling_operation_route"] or 0)
            + int(reconcile["dangling_task_batch"] or 0)
        )
        to_improve = (
            int(reconcile["product_without_route"] or 0)
            + int(reconcile["product_without_mapping"] or 0)
            + int(reconcile["product_without_parameter"] or 0)
        )

        return {
            "sources": [
                {
                    "system": "ERP（用友 U8）",
                    "objects": f"{int(latest['objects'] or 0) if latest else 0} 张业务表（订单 / 批次 / 工艺 / 主数据 / 库存）",
                    "direction": "ERP → APS",
                    "mode": "定时全量 + 手工触发",
                    "last_synced_at": latest["finished_at"] if latest else None,
                    "processed_rows": int(latest["processed_rows"] or 0) if latest else 0,
                    "rejected_rows": int(latest["rejected_rows"] or 0) if latest else 0,
                    "status": status,
                    "seconds": float(latest["seconds"] or 0) if latest else 0,
                    "next_synced_at": next_run,
                    "batch_id": int(latest["etl_batch_id"]) if latest else None,
                    "steps": steps,
                    "success_steps": int(latest["success_steps"] or 0) if latest else 0,
                    "partial_steps": partial,
                    "failed_steps": failed,
                    "cron": "每日 03:30",
                }
            ],
            "metrics": {
                "interfaces": int(totals["all_objects"] or 0) if totals else 0,
                "healthy": steps - failed if steps else 0,
                "failed": failed,
                "running": running,
                "processed_rows": int(latest["processed_rows"] or 0) if latest else 0,
                "batches": int(totals["all_batches"] or 0) if totals else 0,
                "today_batches": int(totals["today_batches"] or 0) if totals else 0,
            },
            "reconcile": {
                "reference_errors": reference_errors,
                "reference_error_items": [
                    {"label": "排产任务→工序 悬空", "count": int(reconcile["dangling_task_operation"] or 0)},
                    {"label": "批次→工艺路线 悬空", "count": int(reconcile["dangling_batch_route"] or 0)},
                    {"label": "工序→工艺路线 悬空", "count": int(reconcile["dangling_operation_route"] or 0)},
                    {"label": "排产任务→批次 悬空", "count": int(reconcile["dangling_task_batch"] or 0)},
                ],
                "to_improve": to_improve,
                "to_improve_items": [
                    {"label": "产品缺工艺路线", "count": int(reconcile["product_without_route"] or 0)},
                    {"label": "产品缺资源映射", "count": int(reconcile["product_without_mapping"] or 0)},
                    {"label": "产品缺排产参数", "count": int(reconcile["product_without_parameter"] or 0)},
                ],
                "production_orders": int(reconcile["production_orders"] or 0),
                "orders_with_batch": int(reconcile["orders_with_batch"] or 0),
                "production_batches": int(reconcile["production_batches"] or 0),
                "schedule_tasks": int(reconcile["schedule_tasks"] or 0),
                "machines": int(reconcile["machines"] or 0),
                "beams": int(reconcile["beams"] or 0),
                "combs": int(reconcile["combs"] or 0),
            },
            "trigger_enabled": False,
            "trigger_note": "全量迁移由 node-red 定时任务（每日 03:30）执行，本页只观测，不触发同步。",
        }

    @classmethod
    async def db_snapshot(cls, session: AsyncSession, tenant_id: str) -> dict:
        """数据库与业务表实况：行数、最近写入时间、最近一次迁移时间。"""

        server = (
            await session.execute(
                text(
                    """
                    SELECT current_database() AS database_name,
                       split_part(version(), ' ', 1) AS server_type,
                       current_setting('server_version') AS server_version
                    """
                )
            )
        ).mappings().first()
        tables = await cls.business_tables(session)
        time_columns = (
            await session.execute(
                text(
                    """
                    SELECT table_name,
                           bool_or(column_name = 'updated_time') AS has_updated,
                           bool_or(column_name = 'created_time') AS has_created
                    FROM information_schema.columns
                    WHERE table_schema = 'public' AND table_name LIKE 'xinlan\\_%' ESCAPE '\\'
                    GROUP BY table_name
                    """
                )
            )
        ).mappings().all()
        time_column = {
            str(row["table_name"]): ("updated_time" if row["has_updated"] else "created_time" if row["has_created"] else None)
            for row in time_columns
        }
        items = []
        total_rows = 0
        for name in tables:
            column = time_column.get(name)
            projection = f"max({column}) AS last_updated" if column else "NULL AS last_updated"
            stat = (
                await session.execute(
                    text(f'SELECT count(*) AS row_count, {projection} FROM public."{name}"')
                )
            ).mappings().first()
            count = int(stat["row_count"] or 0)
            total_rows += count
            items.append({"table": name, "rows": count, "last_updated": stat["last_updated"]})
        last_batch = (
            await session.execute(
                text(
                    """
                    SELECT max(started_at) AS last_started_at,
                           count(DISTINCT etl_batch_id) AS batch_count
                    FROM stg.etl_log
                    """
                )
            )
        ).mappings().first()
        return {
            "database_name": server["database_name"] if server else None,
            "server_type": server["server_type"] if server else None,
            "server_version": server["server_version"] if server else None,
            "tables": items,
            "table_count": len(items),
            "total_rows": total_rows,
            "etl_last_started_at": last_batch["last_started_at"] if last_batch else None,
            "etl_batch_count": int(last_batch["batch_count"] or 0) if last_batch else 0,
        }

    @classmethod
    async def export_csv(cls, session: AsyncSession, tenant_id: str, table: str) -> str:
        """把一张业务表导出为 CSV（只 SELECT）。表名必须先出现在业务表清单里。"""

        if table not in await cls.business_tables(session):
            raise CustomException(msg="该表不在可导出范围内", status_code=400)
        columns = (
            await session.execute(
                text(
                    """
                    SELECT column_name FROM information_schema.columns
                    WHERE table_schema = 'public' AND table_name = :table
                    ORDER BY ordinal_position
                    """
                ),
                {"table": table},
            )
        ).scalars().all()
        names = [str(column) for column in columns]
        quoted = ", ".join(f'"{name}"' for name in names)
        tenant_filter = " WHERE tenant_id = :tenant_id" if "tenant_id" in names else ""
        result = await session.execute(
            text(f'SELECT {quoted} FROM public."{table}"{tenant_filter} ORDER BY 1 LIMIT :limit'),
            {"tenant_id": tenant_id, "limit": EXPORT_ROW_LIMIT},
        )
        buffer = io.StringIO()
        writer = csv.writer(buffer, quoting=csv.QUOTE_MINIMAL)
        writer.writerow(names)
        writer.writerows([["" if value is None else value for value in row] for row in result.all()])
        return buffer.getvalue()

    # ------------------------------------------------------------------
    # 审计日志页：sys_log 的真实写操作 + 业务对象回查 + 变更前后值
    # ------------------------------------------------------------------

    @staticmethod
    def module_of(path: str) -> str:
        stripped = path[len(API_PREFIX):] if path.startswith(API_PREFIX) else path
        for prefix, label in AUDIT_MODULE_RULES:
            if stripped.startswith(prefix):
                return label
        return AUDIT_MODULE_OTHER

    @staticmethod
    def _risk_of(description: str, method: str) -> str:
        text_blob = description or ""
        if (method or "").upper() == "DELETE":
            return "HIGH"
        for pattern in AUDIT_HIGH_PATTERNS:
            if pattern.strip("%") in text_blob:
                return "HIGH"
        for pattern in AUDIT_MEDIUM_PATTERNS:
            if pattern.strip("%") in text_blob:
                return "MEDIUM"
        return "NORMAL"

    @staticmethod
    def _result_of(code: int | None, status: str | None = None) -> str:
        value = int(code or 0)
        if value >= 500 or status == "1":
            return "FAILED"
        if value >= 400:
            return "DENIED"
        return "SUCCESS"

    @staticmethod
    def _object_of(path: str) -> dict:
        """从接口路径里取出业务对象标识（订单号 / 任务 id / 方案 id …）。"""
        for pattern, kind in AUDIT_OBJECT_PATTERNS:
            matched = re.search(pattern, path or "")
            if not matched:
                continue
            value = matched.group(1)
            return {"kind": kind, "value": value, "numeric": value.isdigit()}
        return {}

    @classmethod
    def _filters(cls, search: dict, params: dict) -> str:
        clauses = ["l.tenant_id = :tenant_id", "(l.actor_name IS NOT NULL OR u.id IS NOT NULL)"]
        keyword = (search.get("keyword") or "").strip()
        if keyword:
            params["keyword"] = f"%{keyword}%"
            clauses.append(
                "(l.description ILIKE :keyword OR l.request_path ILIKE :keyword "
                "OR coalesce(l.actor_name, u.name, u.username, '') ILIKE :keyword "
                "OR ((l.actor_name IS NOT NULL OR l.request_path LIKE '%/insert-analysis') "
                "AND coalesce(l.request_payload::text, '') ILIKE :keyword))"
            )
        module = (search.get("module") or "").strip()
        if module:
            prefixes = [prefix for prefix, label in AUDIT_MODULE_RULES if label == module]
            if not prefixes:
                prefixes = ["/"] if module == AUDIT_MODULE_OTHER else []
            parts = []
            for index, prefix in enumerate(prefixes):
                params[f"module_{index}"] = f"{API_PREFIX}{prefix}%"
                parts.append(f"l.request_path LIKE :module_{index}")
            known = " OR ".join(parts) if parts else "FALSE"
            if module == AUDIT_MODULE_OTHER:
                others = " OR ".join(
                    f"l.request_path LIKE '{API_PREFIX}{prefix}%'" for prefix, _ in AUDIT_MODULE_RULES
                )
                clauses.append(f"NOT ({others})")
            elif known:
                clauses.append(f"({known})")
        risk = (search.get("risk") or "").strip().upper()
        if risk in ("HIGH", "MEDIUM", "NORMAL"):
            high = " OR ".join(
                f"l.description LIKE :high_{index}"
                for index in cls._bind_patterns(params, "high", AUDIT_HIGH_PATTERNS)
            )
            medium = " OR ".join(
                f"l.description LIKE :medium_{index}"
                for index in cls._bind_patterns(params, "medium", AUDIT_MEDIUM_PATTERNS)
            )
            conditions = {
                "HIGH": f"({high} OR l.request_method = 'DELETE')",
                "MEDIUM": f"NOT ({high} OR l.request_method = 'DELETE') AND ({medium})",
                "NORMAL": f"NOT ({high} OR l.request_method = 'DELETE') AND NOT ({medium})",
            }
            clauses.append(conditions[risk])
        result = (search.get("result") or "").strip().upper()
        if result == "SUCCESS":
            clauses.append("l.response_code >= 200 AND l.response_code < 400 AND coalesce(l.status, '0') <> '1'")
        elif result == "DENIED":
            clauses.append("l.response_code >= 400 AND l.response_code < 500 AND coalesce(l.status, '0') <> '1'")
        elif result == "FAILED":
            clauses.append("(l.response_code >= 500 OR l.status = '1')")
        if search.get("date_from"):
            params["date_from"] = search["date_from"]
            clauses.append("l.created_time >= :date_from")
        if search.get("date_to"):
            params["date_to"] = search["date_to"]
            clauses.append("l.created_time <= :date_to")
        return "WHERE " + " AND ".join(clauses)

    @staticmethod
    def _bind_patterns(params: dict, prefix: str, patterns: tuple[str, ...]) -> list[int]:
        indexes = []
        for index, pattern in enumerate(patterns):
            params[f"{prefix}_{index}"] = pattern
            indexes.append(index)
        return indexes

    @classmethod
    async def audit_metrics(cls, session: AsyncSession, tenant_id: str) -> dict:
        """当前租户的页顶指标，与列表筛选无关。"""
        row = (
            await session.execute(
                text(
                    """
                    SELECT count(*) AS total,
                           count(*) FILTER (WHERE l.created_time >= current_date) AS today,
                           count(*) FILTER (WHERE l.response_code = 403) AS denied,
                           count(DISTINCT l.created_id) AS operators
                    FROM sys_log l
                    LEFT JOIN sys_user u ON u.id = l.created_id AND u.tenant_id = l.tenant_id
                    WHERE l.tenant_id = :tenant_id AND (l.actor_name IS NOT NULL OR u.id IS NOT NULL)
                    """
                ),
                {"tenant_id": tenant_id},
            )
        ).mappings().first()
        total = int(row["total"] or 0)
        scanned = (
            await session.execute(
                text(
                    """
                    SELECT l.description, l.request_method
                    FROM sys_log l
                    LEFT JOIN sys_user u ON u.id = l.created_id AND u.tenant_id = l.tenant_id
                    WHERE l.tenant_id = :tenant_id AND (l.actor_name IS NOT NULL OR u.id IS NOT NULL)
                    ORDER BY l.created_time DESC, l.id DESC
                    LIMIT :limit
                    """
                ),
                {"tenant_id": tenant_id, "limit": AUDIT_SCAN_LIMIT},
            )
        ).mappings().all()
        high_risk = sum(1 for row_ in scanned if cls._risk_of(row_["description"], row_["request_method"]) == "HIGH")
        return {
            "total": total,
            "today": int(row["today"] or 0),
            "denied": int(row["denied"] or 0),
            "operators": int(row["operators"] or 0),
            "high_risk": high_risk,
            "scanned": len(scanned),
        }

    @staticmethod
    def _detail_of(row) -> str:
        """审计详情文本；插单试算把请求负载里的业务说明一并显示出来。"""
        base = str(row["description"] or row["request_method"] or "")
        if "insert-analysis" not in str(row["request_path"] or ""):
            return base
        payload = row["request_payload"]
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except ValueError:
                payload = None
        if not isinstance(payload, dict):
            return base
        # 框架把入参包在 {"body": {...}} 里，兼容直接是本体的情况。
        body = payload.get("body") if isinstance(payload.get("body"), dict) else payload
        remark = str(body.get("remark") or "").strip()
        return f"{base} · 业务说明：{remark[:200]}" if remark else base

    @classmethod
    async def audit_page(cls, session: AsyncSession, tenant_id: str, search: dict | None = None) -> dict:
        """审计日志列表：分页 + 模块/风险/结果/关键字筛选 + 业务对象与变更前后值。"""

        search = search or {}
        page_no = max(1, int(search.get("page_no") or 1))
        page_size = max(1, min(int(search.get("page_size") or 20), 100))
        params: dict = {"tenant_id": tenant_id, "limit": page_size, "offset": (page_no - 1) * page_size}
        clause = cls._filters(search, params)

        base = f"""
            FROM sys_log l
            LEFT JOIN sys_user u ON u.id = l.created_id AND u.tenant_id = l.tenant_id
            {clause}
        """
        total = int(
            (await session.execute(text(f"SELECT count(*) {base}"), params)).scalar() or 0)
        rows = (
            await session.execute(
                text(
                    f"""
                    SELECT l.id, l.created_time, l.request_path, l.request_method, l.description,
                           l.response_code, l.status, l.process_time, l.tenant_id, l.created_id,
                           l.request_payload,
                           coalesce(l.actor_name, u.name, u.username) AS operator_name
                    {base}
                    ORDER BY l.created_time DESC, l.id DESC
                    LIMIT :limit OFFSET :offset
                    """
                ),
                params,
            )
        ).mappings().all()

        operator_ids = sorted({int(row["created_id"]) for row in rows if row["created_id"] is not None})
        role_rows = (
            await session.execute(
                text(
                    """
                    SELECT DISTINCT ur.user_id, r.name
                    FROM sys_user_roles ur
                    JOIN sys_role r ON r.id = ur.role_id AND r.tenant_id = ur.tenant_id
                    WHERE ur.tenant_id = :tenant_id AND ur.user_id IN :operator_ids
                    ORDER BY ur.user_id, r.name
                    """
                ).bindparams(bindparam("operator_ids", expanding=True)),
                {"tenant_id": tenant_id, "operator_ids": operator_ids},
            )
        ).mappings().all()
        roles_by_user: dict[int, list[str]] = {}
        for row in role_rows:
            roles_by_user.setdefault(int(row["user_id"]), []).append(row["name"])

        items = []
        task_ids: set[int] = set()
        plan_ids: set[int] = set()
        for row in rows:
            path = str(row["request_path"] or "")
            target = cls._object_of(path)
            if target.get("numeric"):
                kind = target["kind"]
                value = int(target["value"])
                if kind == "task_id":
                    task_ids.add(value)
                elif kind == "plan_id":
                    plan_ids.add(value)
            items.append(
                {
                    "id": int(row["id"]),
                    "created_time": row["created_time"],
                    "module": cls.module_of(path),
                    "action": row["description"] or row["request_method"],
                    "operator_id": row["created_id"],
                    "operator_name": row["operator_name"] or "未记录",
                    "role_names": "、".join(roles_by_user.get(row["created_id"], [])),
                    "risk": cls._risk_of(row["description"] or "", row["request_method"] or ""),
                    "result": cls._result_of(row["response_code"], row["status"]),
                    "response_code": row["response_code"],
                    "process_time": row["process_time"],
                    "detail": cls._detail_of(row),
                    "object": target,
                    "before": None,
                    "after": None,
                    "change_type": None,
                    "reason": None,
                }
            )
        await cls._attach_objects(session, tenant_id, items, task_ids, plan_ids)
        await cls._attach_changes(session, tenant_id, items)
        return {
            "items": items,
            "total": total,
            "page_no": page_no,
            "page_size": page_size,
            "has_next": page_no * page_size < total,
            "modules": sorted({label for _, label in AUDIT_MODULE_RULES} | {AUDIT_MODULE_OTHER}),
            "metrics": await cls.audit_metrics(session, tenant_id),
        }

    @staticmethod
    async def _attach_objects(session: AsyncSession, tenant_id: str, items: list[dict], task_ids: set[int], plan_ids: set[int]) -> None:
        """把路径里的数字 id 回查成业务编号（订单号 / 批次号 / 方案号）。"""
        tasks: dict[int, dict] = {}
        plans: dict[int, dict] = {}
        if task_ids:
            ids = ", ".join(str(int(value)) for value in task_ids)
            rows = (
                await session.execute(
                    text(
                        f"""
                        SELECT t.id, t.task_no, b.batch_no, o.production_order_no
                        FROM xinlan_schedule_task t
                        LEFT JOIN xinlan_production_batch b ON b.id = t.batch_id AND b.tenant_id = t.tenant_id
                        LEFT JOIN xinlan_production_order o ON o.id = b.production_order_id AND o.tenant_id = b.tenant_id
                        WHERE t.tenant_id = :tenant_id AND t.id IN ({ids})
                        """
                    ),
                    {"tenant_id": tenant_id},
                )
            ).mappings().all()
            tasks = {int(row["id"]): dict(row) for row in rows}
        if plan_ids:
            ids = ", ".join(str(int(value)) for value in plan_ids)
            rows = (
                await session.execute(
                    text(f"SELECT id, plan_no, status FROM xinlan_schedule_plan WHERE tenant_id = :tenant_id AND id IN ({ids})"),
                    {"tenant_id": tenant_id},
                )
            ).mappings().all()
            plans = {int(row["id"]): dict(row) for row in rows}

        for item in items:
            target = item["object"]
            kind = target.get("kind")
            if not kind:
                item["object_label"] = "—"
                continue
            if kind == "order_no":
                item["object_label"] = f"订单 {target['value']}"
                continue
            if not target.get("numeric"):
                item["object_label"] = f"{kind} {target['value']}"
                continue
            value = int(target["value"])
            if kind == "task_id" and value in tasks:
                info = tasks[value]
                parts = [info.get("production_order_no"), info.get("batch_no"), info.get("task_no")]
                item["object_label"] = " / ".join(str(part) for part in parts if part) or f"任务 #{value}"
                item["task_id"] = value
            elif kind == "plan_id" and value in plans:
                info = plans[value]
                item["object_label"] = f"方案 {info.get('plan_no') or value}"
                item["plan_id"] = value
            else:
                item["object_label"] = f"{kind} #{value}"

    @staticmethod
    async def _attach_changes(session: AsyncSession, tenant_id: str, items: list[dict]) -> None:
        """按方案/任务 + 时间就近（±3 分钟）关联排产变更审计，取变更前后值。"""
        keyed = [
            item for item in items
            if item["result"] == "SUCCESS" and item.get("operator_id") and item.get("created_time")
            and (item.get("task_id") or item.get("plan_id"))
        ]
        if not keyed:
            return
        task_ids = sorted({int(item["task_id"]) for item in keyed if item.get("task_id")})
        plan_ids = sorted({int(item["plan_id"]) for item in keyed if item.get("plan_id")})
        conditions = []
        if task_ids:
            conditions.append(f"task_id IN ({', '.join(str(value) for value in task_ids)})")
        if plan_ids:
            conditions.append(f"plan_id IN ({', '.join(str(value) for value in plan_ids)})")
        times = [item["created_time"] for item in keyed if item.get("created_time")]
        floor = min(times) - timedelta(minutes=10)
        rows = (
            await session.execute(
                text(
                    f"""
                    SELECT plan_id, task_id, operated_by, change_type, reason_text,
                           before_json::text AS before_json, after_json::text AS after_json,
                           (operated_at AT TIME ZONE 'Asia/Shanghai') AS operated_at
                    FROM xinlan_schedule_change_audit
                    WHERE tenant_id = :tenant_id AND ({' OR '.join(conditions)})
                      AND operated_at AT TIME ZONE 'Asia/Shanghai' >= :floor
                    ORDER BY operated_at DESC
                    LIMIT 500
                    """
                ),
                {"tenant_id": tenant_id, "floor": floor},
            )
        ).mappings().all()
        pool = [dict(row) for row in rows]
        for item in keyed:
            moment = item.get("created_time")
            if not moment:
                continue
            best = None
            for row in pool:
                if row["operated_by"] != item["operator_id"]:
                    continue
                same_task = item.get("task_id") and row.get("task_id") == item["task_id"]
                same_plan = item.get("plan_id") and row.get("plan_id") == item["plan_id"]
                if not (same_task or same_plan):
                    continue
                delta = abs((row["operated_at"] - moment).total_seconds())
                if delta <= 180 and (best is None or delta < best[0]):
                    best = (delta, row)
            if not best:
                continue
            row = best[1]
            item["change_type"] = row.get("change_type")
            item["reason"] = row.get("reason_text")
            item["before"] = (row.get("before_json") or "")[:JSON_PREVIEW_LIMIT] or None
            item["after"] = (row.get("after_json") or "")[:JSON_PREVIEW_LIMIT] or None
