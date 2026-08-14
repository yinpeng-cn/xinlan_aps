import asyncio
import hashlib
import io
import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_CEILING, Decimal
from math import ceil
from typing import Any
from uuid import UUID, uuid4

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import text

from app.core.database import engine

try:
    from ortools.sat.python import cp_model
except ImportError:  # pragma: no cover - exercised only when dependency is missing.
    cp_model = None


LEGACY_DEMO_TABLE_FILTER = """

    table_name like 'schedule_%'
    or table_name like 'fact_%'
    or table_name like 'dim_%'
    or table_name like 'biz_%'
    or table_name like 'gen_%'
"""
# 筛选数据库表名，会找到以这些schedule_、fact_等开头的表
DEFAULT_PREVIEW_TENANT_ID = "mock_tenant"
# 默认租户id


@dataclass(frozen=True)
# 自动创建对象；frozen=True表示这个对象创建之后，里面的值不能改。
class XinlanEntityConfig:
# 这是定义一个类    
    domain: str
    table_name: str
    list_columns: tuple[str, ...]
    order_by: str = "id desc"
    # 表示排序方式，"id desc" 是默认值，按 id 从大到小排


def serialize_db_value(value: Any) -> Any:
# 这段函数的作用：把数据库里不好直接传给前端的值，
# 转换成前端容易看懂的格式。
# Any表示任何类型    
    if isinstance(value, (datetime, date)):
    # 如果 value 是日期或时间    
        return value.isoformat()
        # 就转成字符串（因为 JSON/前端更喜欢字符串形式的时间）
    if isinstance(value, Decimal):
        return float(value)
    # 如果 value 是 Decimal 小数，就转成普通浮点数。
    if isinstance(value, UUID):
        return str(value)
    
    return value
    # 如果不是上面这些特殊类型，就原样返回。


class XinlanMetadataService:
# 定义一个类    
    """Read-only database metadata for the formal Xinlan module."""

    @classmethod
    # @classmethod表示下面这个方法是“类方法”
    async def get_database_health(cls) -> dict[str, Any]:
    # 定义一个异步方法，检查数据库健康状态
    # async def：异步函数，适合做数据库、网络这类等待操作  
    # cls：代表这个类本身，类似普通方法里的 self
    # -> dict[str, Any]：返回一个字典  
        return await asyncio.to_thread(cls._get_database_health_sync)
        # 把一个普通同步函数 _get_database_health_sync 
        # 放到单独线程里执行，避免卡住主程序。
        """
        可以理解为
        主服务：继续接待其他请求
        另一个线程：去检查数据库
        检查完：把结果拿回来
        """
    @classmethod
    async def list_xinlan_tables(cls) -> dict[str, Any]:
    # 作用是：列出鑫兰模块相关的数据表。    
        return await asyncio.to_thread(cls._list_xinlan_tables_sync)
        """
        get_database_health 是外面调用的异步入口，
        _get_database_health_sync 是里面真正检查数据库的同步函数，
        中间用 asyncio.to_thread 把同步代码包装成异步可用。
        """

    @classmethod
    # 这段是真正检查数据库健康信息的代码。
    # 它不是排产算法，是看看数据库连上没有、里面有什么
    def _get_database_health_sync(cls) -> dict[str, Any]:
        # 定义一个类方法，名字前面有 _，表示它主要给类内部使用
        # sync 表示这是同步函数
        with engine.connect() as conn:
        # 连接数据库,拿到一个连接 conn,with用完会自动关闭连接     
            database = cls._scalar(conn, "select current_database()")
            # 查询当前连接的是哪个数据库
            current_user = cls._scalar(conn, "select current_user")
            # 查询当前数据库用户是谁
            version = cls._scalar(conn, "select version()")
            # 查询数据库版本。
            table_count = cls._scalar(
                conn,
                """
                select count(*)
                from information_schema.tables
                where table_schema = 'public'
                  and table_type = 'BASE TABLE'
                """,
            )
            # 查询 public 这个 schema 下面有多少张普通表。
            xinlan_table_count = cls._scalar(
                conn,
                """
                select count(*)
                from information_schema.tables
                where table_schema = 'public'
                  and table_type = 'BASE TABLE'
                  and table_name like 'xinlan_%'
                """,
            )
            # 查询有多少张表名以 xinlan_ 开头的表
            legacy_demo_table_count = cls._legacy_demo_table_count(conn)
            # 查询旧演示表数量

        return {
            "database": database,
            "user": current_user,
            "version": version,
            "table_count": table_count,
            "xinlan_table_count": xinlan_table_count,
            "legacy_demo_table_count": legacy_demo_table_count,
        }
        # 把刚才查到的信息打包成字典返回。

    @classmethod
    def _list_xinlan_tables_sync(cls) -> dict[str, Any]:
    # 这段函数的作用：从数据库里找出所有 xinlan_ 开头的表，
    # 并统计每张表有几个字段。    
        with engine.connect() as conn:
        #连接数据库。conn 就是数据库连接。
        # with 的好处是用完自动关闭连接。    
            result = conn.execute(
                text(
                    """
                    select
                        t.table_name,
                        count(c.column_name) as column_count
                    from information_schema.tables t
                    left join information_schema.columns c
                      on c.table_schema = t.table_schema
                     and c.table_name = t.table_name
                    where t.table_schema = 'public'
                      and t.table_type = 'BASE TABLE'
                      and t.table_name like 'xinlan_%'
                    group by t.table_name
                    order by t.table_name
                    """
                )
            )
            tables = [
                {
                    "table_name": row.table_name,
                    "column_count": int(row.column_count),
                }
                for row in result
            ]

        return {
            "count": len(tables),
            "tables": tables,
        }
        # 返回总数量和表列表。

    @classmethod
    def _legacy_demo_table_count(cls, conn) -> int:
    # 定义一个类方法。_legacy_demo_table_count：统计旧演示表数量
        return cls._scalar(
        # 调用本类里的 _scalar(...) 方法。
        # _scalar 一般表示：执行 SQL，只拿第一行第一列的值。
        
            conn,
            f"""
            select count(*)
            from information_schema.tables
            where table_schema = 'public'
              and table_type = 'BASE TABLE'
              and ({LEGACY_DEMO_TABLE_FILTER})
            """,
        )
            # f"""...""" 就是“可以写多行、还能把变量塞进去的字符串”。
            #where table_schema = 'public'只看 public 下面的表。
            #只看真正的数据表，不看视图。套用前面定义的过滤规则

    @staticmethod
    # @staticmethod表示这是静态方法。就是说它只是放在类里面的“工具函数”。
    def _scalar(conn, sql: str) -> Any:
    # _scalar 是一个查数据库的小工具：执行 SQL，
    # 然后只拿一个单独的值回来。
        result = conn.execute(text(sql))
        # sql: str：SQL 字符串
        value = result.scalar_one()
        # 只取结果里的第一行第一列。
        if isinstance(value, int):
        # isinstance 的意思是：判断一个东西是不是某种类型。
        #     
            return value
        # 如果这个值是整数，就直接返回。
        return value
        # 如果不是整数，也直接返回。


class XinlanDashboardService:
    # XinlanDashboardService 是看板统计服务
    """Read-only overview metrics for the formal Xinlan business tables."""

    CORE_TABLES = {
        "sales_orders": "xinlan_sales_order",
        "sales_order_lines": "xinlan_sales_order_line",
        "production_orders": "xinlan_production_order",
        "machines": "xinlan_machine",
        "schedule_plans": "xinlan_schedule_plan",
        "schedule_tasks": "xinlan_schedule_task",
    }
    # 定义一个类变量，叫 CORE_TABLES。它是一个字典。
    # 作用是：保存“业务名字”和“数据库表名”的对应关系。
    # CORE_TABLES 记录了首页统计要关注的几张核心业务表。

    @classmethod
    async def get_overview(cls) -> dict[str, int]:
    # 定义异步函数。 get_overview：获取概览统计   
        return await asyncio.to_thread(cls._get_overview_sync)
    # 把真正干活的同步函数 _get_overview_sync 放到
    # 另一个线程里执行，然后等待结果返回。
    # get_overview 是给接口调用的异步方法，它自己不统计，
    # 只把任务交给_get_overview_sync 去数据库查统计数据。

    @staticmethod
    def _get_overview_sync() -> dict[str, int]:
    # 这段是真正去数据库里统计“看板数字”的函数。    
        with engine.connect() as conn:
            overview: dict[str, int] = {}
            # 创建一个空字典，用来装统计结果。
            for key, table_name in XinlanDashboardService.CORE_TABLES.items():
            # 遍历刚才那个核心表字典。    
                overview[key] = XinlanDashboardService._count_table_rows(conn, table_name)
                # 统计这张表有多少行数据。

            overview["legacy_demo_tables"] = XinlanMetadataService._legacy_demo_table_count(conn)
            # 再额外统计旧演示表数量。

        return overview

    @staticmethod
    def _count_table_rows(conn, table_name: str) -> int:
        result = conn.execute(text(f"select count(*) from {table_name}"))
        return int(result.scalar_one())


class XinlanEntityService:
    """Whitelisted read-only access to the first formal Xinlan domains."""

    ENTITY_CONFIGS: dict[str, XinlanEntityConfig] = {
        "sales_orders": XinlanEntityConfig(
            domain="sales_orders",
            table_name="xinlan_sales_order",
            list_columns=(
                "id",
                "tenant_id",
                "order_no",
                "customer_id",
                "order_date",
                "priority_level",
                "status",
                "updated_time",
            ),
        ),
        "production_orders": XinlanEntityConfig(
            domain="production_orders",
            table_name="xinlan_production_order",
            list_columns=(
                "id",
                "tenant_id",
                "production_order_no",
                "sales_order_line_id",
                "quantity",
                "quantity_unit",
                "status",
                "updated_time",
            ),
        ),
        "machines": XinlanEntityConfig(
            domain="machines",
            table_name="xinlan_machine",
            list_columns=(
                "id",
                "tenant_id",
                "machine_code",
                "machine_name",
                "workshop_id",
                "machine_type",
                "status",
                "updated_time",
            ),
        ),
        "schedule_plans": XinlanEntityConfig(
            domain="schedule_plans",
            table_name="xinlan_schedule_plan",
            list_columns=(
                "id",
                "tenant_id",
                "plan_no",
                "strategy_code",
                "status",
                "solver_status",
                "is_active",
                "updated_time",
            ),
        ),
        "schedule_tasks": XinlanEntityConfig(
            domain="schedule_tasks",
            table_name="xinlan_schedule_task",
            list_columns=(
                "id",
                "tenant_id",
                "task_no",
                "plan_id",
                "resource_type",
                "resource_id",
                "execution_status",
                "lock_state",
            ),
        ),
    }

    @classmethod
    def list_domains(cls) -> list[str]:
        return list(cls.ENTITY_CONFIGS)

    @classmethod
    async def list_entities(cls, domain: str, page_no: int = 1, page_size: int = 20) -> dict[str, Any]:
        return await asyncio.to_thread(cls._list_entities_sync, domain, page_no, page_size)

    @classmethod
    async def get_entity_detail(cls, domain: str, id: int) -> dict[str, Any] | None:
        return await asyncio.to_thread(cls._get_entity_detail_sync, domain, id)

    @classmethod
    def _list_entities_sync(cls, domain: str, page_no: int, page_size: int) -> dict[str, Any]:
        config = cls._get_config(domain)
        normalized_page_no = max(page_no, 1)
        normalized_page_size = min(max(page_size, 1), 100)
        offset = (normalized_page_no - 1) * normalized_page_size
        columns = ", ".join(config.list_columns)

        with engine.connect() as conn:
            total_result = conn.execute(text(f"select count(*) from {config.table_name}"))
            total = int(total_result.scalar_one())
            rows = conn.execute(
                text(
                    f"""
                    select {columns}
                    from {config.table_name}
                    order by {config.order_by}
                    limit :limit offset :offset
                    """
                ),
                {"limit": normalized_page_size, "offset": offset},
            ).mappings()
            items = [cls._serialize_row(row) for row in rows]

        return {
            "domain": domain,
            "page_no": normalized_page_no,
            "page_size": normalized_page_size,
            "total": total,
            "items": items,
        }

    @classmethod
    def _get_entity_detail_sync(cls, domain: str, id: int) -> dict[str, Any] | None:
        config = cls._get_config(domain)
        with engine.connect() as conn:
            row = conn.execute(
                text(f"select * from {config.table_name} where id = :id"),
                {"id": id},
            ).mappings().one_or_none()

        if row is None:
            return None
        return cls._serialize_row(row)

    @classmethod
    def _get_config(cls, domain: str) -> XinlanEntityConfig:
        try:
            return cls.ENTITY_CONFIGS[domain]
        except KeyError as exc:
            raise ValueError(f"Unsupported Xinlan domain: {domain}") from exc

    @staticmethod
    def _serialize_row(row) -> dict[str, Any]:
        return {key: serialize_db_value(value) for key, value in dict(row).items()}


@dataclass(frozen=True)
class ScheduleInputSectionConfig:
    name: str
    table_name: str
    columns: tuple[str, ...]
    order_by: str = "id desc"


@dataclass(frozen=True)
class SourceDataEditConfig:
    table_name: str
    allowed_fields: tuple[str, ...]
    status_values: tuple[str, ...]


@dataclass(frozen=True)
class ScheduleCandidate:
    task_no: str
    production_batch_id: int
    batch_no: str
    route_id: int
    sales_order_line_id: int
    order_no: str
    product_id: int
    process_operation_id: int
    operation_id: int
    operation_code: str
    operation_name: str
    seq_no: int
    resource_type: str
    resource_code: str
    machine_id: int | None
    planned_quantity: Any
    quantity_unit: str
    duration_minutes: int
    min_transfer_minutes: int
    requested_due_at: datetime | None
    material_ready_at: datetime | None
    priority_level: int
    candidate_rank: int


@dataclass(frozen=True)
class SchedulePrecedence:
    production_batch_id: int
    predecessor_process_operation_id: int
    successor_process_operation_id: int
    min_lag_minutes: int
    max_lag_minutes: int | None


@dataclass(frozen=True)
class LockedScheduleTask:
    production_batch_id: int
    process_operation_id: int
    machine_id: int
    resource_code: str
    planned_start: datetime
    planned_end: datetime


class XinlanScheduleInputPreviewService:
    """Build a read-only preview of the data shape consumed by the scheduler."""

    SECTION_CONFIGS: dict[str, ScheduleInputSectionConfig] = {
        "demand_lines": ScheduleInputSectionConfig(
            name="demand_lines",
            table_name="xinlan_sales_order_line",
            columns=(
                "id",
                "tenant_id",
                "sales_order_id",
                "line_no",
                "product_id",
                "quantity",
                "quantity_unit",
                "requested_due_at",
                "priority_level",
                "status",
            ),
        ),
        "production_orders": ScheduleInputSectionConfig(
            name="production_orders",
            table_name="xinlan_production_order",
            columns=(
                "id",
                "tenant_id",
                "production_order_no",
                "sales_order_line_id",
                "quantity",
                "quantity_unit",
                "status",
            ),
        ),
        "production_batches": ScheduleInputSectionConfig(
            name="production_batches",
            table_name="xinlan_production_batch",
            columns=(
                "id",
                "tenant_id",
                "batch_no",
                "production_order_id",
                "route_id",
                "quantity",
                "status",
                "material_ready_at",
                "updated_time",
                "version",
            ),
        ),
        "products": ScheduleInputSectionConfig(
            name="products",
            table_name="xinlan_product",
            columns=(
                "id",
                "tenant_id",
                "product_code",
                "product_name",
                "specification",
                "default_color",
                "standard_width",
                "quantity_unit",
                "status",
            ),
        ),
        "process_routes": ScheduleInputSectionConfig(
            name="process_routes",
            table_name="xinlan_process_route",
            columns=(
                "id",
                "tenant_id",
                "route_code",
                "route_version",
                "product_id",
                "effective_from",
                "effective_to",
                "status",
            ),
        ),
        "process_operations": ScheduleInputSectionConfig(
            name="process_operations",
            table_name="xinlan_process_operation",
            columns=(
                "id",
                "tenant_id",
                "route_id",
                "operation_id",
                "seq_no",
                "standard_qty",
                "standard_minutes",
                "setup_minutes",
                "resource_type",
                "status",
            ),
        ),
        "operation_precedences": ScheduleInputSectionConfig(
            name="operation_precedences",
            table_name="xinlan_process_operation_precedence",
            columns=(
                "id",
                "tenant_id",
                "route_id",
                "predecessor_operation_id",
                "successor_operation_id",
                "min_lag_minutes",
                "max_lag_minutes",
            ),
        ),
        "resource_mappings": ScheduleInputSectionConfig(
            name="resource_mappings",
            table_name="xinlan_product_resource_mapping",
            columns=(
                "id",
                "tenant_id",
                "product_id",
                "operation_id",
                "resource_type",
                "resource_code",
                "efficiency_factor",
                "min_batch_qty",
                "max_batch_qty",
                "status",
            ),
        ),
        "machines": ScheduleInputSectionConfig(
            name="machines",
            table_name="xinlan_machine",
            columns=(
                "id",
                "tenant_id",
                "machine_code",
                "machine_name",
                "workshop_id",
                "machine_type",
                "batch_capacity",
                "capacity_unit",
                "priority_no",
                "status",
                "updated_time",
                "version",
            ),
        ),
        "resource_calendars": ScheduleInputSectionConfig(
            name="resource_calendars",
            table_name="xinlan_resource_calendar",
            columns=(
                "id",
                "tenant_id",
                "resource_type",
                "resource_code",
                "calendar_type",
                "start_at",
                "end_at",
                "shift_name",
                "status",
                "updated_time",
                "version",
            ),
        ),
        "inventory_lots": ScheduleInputSectionConfig(
            name="inventory_lots",
            table_name="xinlan_inventory_lot",
            columns=(
                "id",
                "tenant_id",
                "lot_no",
                "material_id",
                "warehouse_code",
                "on_hand_qty",
                "quality_status",
                "snapshot_at",
                "status",
            ),
        ),
        "in_transit_stocks": ScheduleInputSectionConfig(
            name="in_transit_stocks",
            table_name="xinlan_in_transit_stock",
            columns=(
                "id",
                "tenant_id",
                "shipment_no",
                "purchase_order_no",
                "material_id",
                "supplier_code",
                "quantity",
                "expected_arrival_at",
                "status",
            ),
        ),
    }

    @classmethod
    async def get_preview(cls, sample_size: int = 20) -> dict[str, Any]:
        return await asyncio.to_thread(cls._get_preview_sync, sample_size)

    @classmethod
    def _get_preview_sync(cls, sample_size: int) -> dict[str, Any]:
        normalized_sample_size = min(max(sample_size, 0), 100)
        sections: dict[str, dict[str, Any]] = {}
        summary: dict[str, int] = {}
        source_tables = {
            name: config.table_name
            for name, config in cls.SECTION_CONFIGS.items()
        }

        with engine.connect() as conn:
            for name, config in cls.SECTION_CONFIGS.items():
                count = cls._count_rows(conn, config.table_name)
                sample = cls._sample_rows(conn, config, normalized_sample_size)
                summary[name] = count
                sections[name] = {
                    "name": name,
                    "source_table": config.table_name,
                    "count": count,
                    "sample": sample,
                }

        return {
            "sample_size": normalized_sample_size,
            "source_tables": source_tables,
            "summary": summary,
            "sections": sections,
        }

    @staticmethod
    def _count_rows(conn, table_name: str) -> int:
        result = conn.execute(text(f"select count(*) from {table_name}"))
        return int(result.scalar_one())

    @staticmethod
    def _sample_rows(conn, config: ScheduleInputSectionConfig, sample_size: int) -> list[dict[str, Any]]:
        if sample_size <= 0:
            return []

        columns = ", ".join(config.columns)
        rows = conn.execute(
            text(
                f"""
                select {columns}
                from {config.table_name}
                order by {config.order_by}
                limit :limit
                """
            ),
            {"limit": sample_size},
        ).mappings()
        return [XinlanEntityService._serialize_row(row) for row in rows]


class XinlanSourceDataMaintenanceService:
    """Controlled editing for mock scheduling source data."""

    REQUIRED_DATABASE = "xinlan_auxiliary_schedule"
    EDIT_CONFIGS = {
        "production_batches": SourceDataEditConfig(
            table_name="xinlan_production_batch",
            allowed_fields=("quantity", "status", "material_ready_at"),
            status_values=("READY", "RELEASED", "HOLD", "COMPLETED", "CANCELLED"),
        ),
        "machines": SourceDataEditConfig(
            table_name="xinlan_machine",
            allowed_fields=("status", "priority_no", "batch_capacity"),
            status_values=("AVAILABLE", "MAINTENANCE", "DOWN", "INACTIVE"),
        ),
        "resource_calendars": SourceDataEditConfig(
            table_name="xinlan_resource_calendar",
            allowed_fields=(
                "calendar_type",
                "start_at",
                "end_at",
                "shift_name",
                "reason",
                "status",
            ),
            status_values=("ACTIVE", "INACTIVE"),
        ),
    }
    CALENDAR_TYPES = ("WORK", "OVERTIME", "MAINTENANCE", "DOWNTIME")

    @classmethod
    async def update_record(
        cls,
        domain: str,
        record_id: int,
        tenant_id: str,
        version: int,
        values: dict[str, Any],
        operator_id: int,
    ) -> dict[str, Any] | None:
        result = await asyncio.to_thread(
            cls._update_record_sync,
            domain,
            record_id,
            tenant_id,
            version,
            values,
            operator_id,
        )
        if result is None:
            return None
        result["diagnostics"] = await XinlanScheduleInputDiagnosticsService.get_diagnostics()
        return result

    @classmethod
    def _update_record_sync(
        cls,
        domain: str,
        record_id: int,
        tenant_id: str,
        version: int,
        values: dict[str, Any],
        operator_id: int,
    ) -> dict[str, Any] | None:
        config = cls._get_config(domain)
        cls._validate_scope(tenant_id)
        normalized = cls._validate_values(domain, config, values)
        if not normalized:
            raise ValueError("At least one editable field is required.")

        now = datetime.now(timezone.utc)
        assignments = [f"{field} = :{field}" for field in normalized]
        assignments.extend(
            ("updated_time = :updated_time", "updated_id = :updated_id", "version = version + 1")
        )
        params = {
            **normalized,
            "record_id": record_id,
            "tenant_id": tenant_id,
            "version": version,
            "updated_time": now,
            "updated_id": operator_id,
        }

        with engine.begin() as conn:
            database = conn.execute(text("select current_database() ")).scalar_one()
            if database != cls.REQUIRED_DATABASE:
                raise ValueError("Source data can only be edited in xinlan_auxiliary_schedule.")
            existing = conn.execute(
                text(
                    f"select id, version from {config.table_name} "
                    "where id = :record_id and tenant_id = :tenant_id"
                ),
                params,
            ).mappings().one_or_none()
            if existing is None:
                return None
            if int(existing["version"]) != version:
                raise ValueError("Source data changed. Refresh and try again.")
            result = conn.execute(
                text(
                    f"update {config.table_name} set {', '.join(assignments)} "
                    "where id = :record_id and tenant_id = :tenant_id and version = :version"
                ),
                params,
            )
            if result.rowcount != 1:
                raise ValueError("Source data changed. Refresh and try again.")
            row = conn.execute(
                text(f"select * from {config.table_name} where id = :record_id"),
                {"record_id": record_id},
            ).mappings().one()

        return {
            "domain": domain,
            "record": XinlanEntityService._serialize_row(row),
        }

    @classmethod
    def _validate_scope(cls, tenant_id: str) -> None:
        if engine.url.database != cls.REQUIRED_DATABASE:
            raise ValueError("Source data can only be edited in xinlan_auxiliary_schedule.")
        if tenant_id != DEFAULT_PREVIEW_TENANT_ID:
            raise ValueError("Only mock_tenant source data can be edited during development.")

    @classmethod
    def _get_config(cls, domain: str) -> SourceDataEditConfig:
        try:
            return cls.EDIT_CONFIGS[domain]
        except KeyError as exc:
            raise ValueError("Unsupported source-data domain.") from exc

    @classmethod
    def _validate_values(
        cls,
        domain: str,
        config: SourceDataEditConfig,
        values: dict[str, Any],
    ) -> dict[str, Any]:
        unknown = set(values) - set(config.allowed_fields)
        if unknown:
            raise ValueError(f"Fields are not editable: {', '.join(sorted(unknown))}")
        normalized = dict(values)
        if "status" in normalized and normalized["status"] not in config.status_values:
            raise ValueError("Unsupported status value.")
        if domain == "production_batches" and "quantity" in normalized:
            normalized["quantity"] = cls._positive_decimal(normalized["quantity"], "quantity")
        if domain == "machines":
            if "priority_no" in normalized:
                value = int(normalized["priority_no"])
                if value < 1:
                    raise ValueError("priority_no must be at least 1.")
                normalized["priority_no"] = value
            if "batch_capacity" in normalized and normalized["batch_capacity"] is not None:
                normalized["batch_capacity"] = cls._positive_decimal(
                    normalized["batch_capacity"], "batch_capacity"
                )
        if domain == "resource_calendars":
            if "calendar_type" in normalized and normalized["calendar_type"] not in cls.CALENDAR_TYPES:
                raise ValueError("Unsupported calendar_type value.")
            for field in ("start_at", "end_at"):
                if field in normalized:
                    normalized[field] = cls._datetime_value(normalized[field], field)
            if ("start_at" in normalized) != ("end_at" in normalized):
                raise ValueError("start_at and end_at must be updated together.")
            if "start_at" in normalized and "end_at" in normalized:
                if normalized["end_at"] <= normalized["start_at"]:
                    raise ValueError("end_at must be later than start_at.")
            for field in ("shift_name", "reason"):
                if field in normalized and normalized[field] == "":
                    normalized[field] = None
        return normalized

    @staticmethod
    def _positive_decimal(value: Any, field: str) -> Decimal:
        parsed = Decimal(str(value))
        if parsed <= 0:
            raise ValueError(f"{field} must be greater than 0.")
        return parsed

    @staticmethod
    def _datetime_value(value: Any, field: str) -> datetime:
        if isinstance(value, datetime):
            return value
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"{field} must be a valid datetime.") from exc


class XinlanScheduleInputDiagnosticsService:
    """Validate whether the current formal data can feed a scheduling run."""

    SECTION_LABELS = {
        "demand_lines": "销售订单明细",
        "production_orders": "生产订单",
        "production_batches": "生产批次",
        "products": "产品档案",
        "process_routes": "工艺路线",
        "process_operations": "工序参数",
        "operation_precedences": "工序衔接规则",
        "resource_mappings": "设备能力匹配",
        "machines": "设备台账",
        "resource_calendars": "设备日历",
        "inventory_lots": "库存批次",
        "in_transit_stocks": "在途物料",
    }
    REQUIRED_SECTIONS = (
        "demand_lines",
        "production_orders",
        "production_batches",
        "products",
        "process_routes",
        "process_operations",
        "operation_precedences",
        "resource_mappings",
        "machines",
    )
    OPTIONAL_SECTIONS = (
        "resource_calendars",
        "inventory_lots",
        "in_transit_stocks",
    )

    @classmethod
    async def get_diagnostics(cls) -> dict[str, Any]:
        return await asyncio.to_thread(cls._get_diagnostics_sync)

    @classmethod
    def _get_diagnostics_sync(cls) -> dict[str, Any]:
        preview = XinlanScheduleInputPreviewService._get_preview_sync(sample_size=0)
        summary = preview["summary"]
        missing_required_sections = [
            section for section in cls.REQUIRED_SECTIONS if summary.get(section, 0) <= 0
        ]
        missing_optional_sections = [
            section for section in cls.OPTIONAL_SECTIONS if summary.get(section, 0) <= 0
        ]
        errors = [
            cls._issue(
                severity="error",
                section=section,
                message=f"{cls.SECTION_LABELS.get(section, section)}没有数据，无法生成排程。",
            )
            for section in missing_required_sections
        ]
        warnings = [
            cls._issue(
                severity="warning",
                section=section,
                message=f"{cls.SECTION_LABELS.get(section, section)}暂无数据，排程会按基础规则处理。",
            )
            for section in missing_optional_sections
        ]

        with engine.connect() as conn:
            errors.extend(cls._relationship_errors(conn))
            warnings.extend(cls._quality_warnings(conn))

        ready = not errors
        return {
            "ready": ready,
            "can_schedule": ready,
            "required_sections": list(cls.REQUIRED_SECTIONS),
            "optional_sections": list(cls.OPTIONAL_SECTIONS),
            "missing_required_sections": missing_required_sections,
            "missing_optional_sections": missing_optional_sections,
            "summary": summary,
            "errors": errors,
            "warnings": warnings,
            "source_tables": preview["source_tables"],
            "section_labels": cls.SECTION_LABELS,
            "check_items": cls._build_check_items(summary, errors, warnings),
        }

    @staticmethod
    def _issue(severity: str, section: str, message: str) -> dict[str, str]:
        return {
            "severity": severity,
            "level": "错误" if severity == "error" else "警告",
            "section": section,
            "section_label": XinlanScheduleInputDiagnosticsService.SECTION_LABELS.get(section, section),
            "message": message,
        }

    @classmethod
    def _relationship_errors(cls, conn) -> list[dict[str, str]]:
        checks = (
            (
                "production_orders",
                """
                select count(*)
                from xinlan_production_order po
                left join xinlan_sales_order_line sol on sol.id = po.sales_order_line_id
                where po.status not in ('CANCELLED', 'CLOSED') and sol.id is null
                """,
                "存在生产订单没有关联销售订单明细。",
            ),
            (
                "production_batches",
                """
                select count(*)
                from xinlan_production_batch pb
                left join xinlan_production_order po on po.id = pb.production_order_id
                left join xinlan_process_route pr on pr.id = pb.route_id
                where pb.status in ('READY', 'RELEASED')
                  and (po.id is null or pr.id is null)
                """,
                "存在待排生产批次缺少生产订单或工艺路线。",
            ),
            (
                "process_operations",
                """
                select count(*)
                from xinlan_process_operation pro
                where pro.status = 'ACTIVE'
                  and (pro.standard_minutes is null or pro.standard_minutes <= 0
                       or pro.standard_qty is null or pro.standard_qty <= 0)
                """,
                "存在启用工序缺少标准产量或标准工时。",
            ),
            (
                "resource_mappings",
                """
                select count(*)
                from xinlan_product_resource_mapping prm
                left join xinlan_machine m
                  on m.tenant_id = prm.tenant_id
                 and m.machine_code = prm.resource_code
                 and m.status = 'ACTIVE'
                where prm.status = 'ACTIVE'
                  and prm.resource_type = 'MACHINE'
                  and m.id is null
                """,
                "存在设备能力匹配找不到启用设备。",
            ),
        )
        issues: list[dict[str, str]] = []
        for section, sql, message in checks:
            count = int(conn.execute(text(sql)).scalar_one())
            if count > 0:
                issues.append(cls._issue("error", section, f"{message} 影响记录数：{count}。"))
        return issues

    @classmethod
    def _quality_warnings(cls, conn) -> list[dict[str, str]]:
        checks = (
            (
                "demand_lines",
                """
                select count(*)
                from xinlan_sales_order_line
                where status not in ('CANCELLED', 'CLOSED') and requested_due_at is null
                """,
                "存在销售订单明细没有需求交期，延期判断会不完整。",
            ),
            (
                "production_batches",
                """
                select count(*)
                from xinlan_production_batch
                where status in ('READY', 'RELEASED') and material_ready_at is null
                """,
                "存在待排生产批次没有物料齐套时间，会按当前可排处理。",
            ),
            (
                "resource_calendars",
                """
                select count(*)
                from xinlan_resource_calendar
                where status = 'ACTIVE'
                  and calendar_type in ('WORK', 'OVERTIME')
                  and end_at > now()
                """,
                "当前没有未来可用的设备工作日历，排程可能不可行。",
            ),
        )
        issues: list[dict[str, str]] = []
        for section, sql, message in checks:
            count = int(conn.execute(text(sql)).scalar_one())
            if section == "resource_calendars":
                if count <= 0:
                    issues.append(cls._issue("warning", section, message))
            elif count > 0:
                issues.append(cls._issue("warning", section, f"{message} 影响记录数：{count}。"))
        return issues

    @classmethod
    def _build_check_items(
        cls,
        summary: dict[str, int],
        errors: list[dict[str, str]],
        warnings: list[dict[str, str]],
    ) -> list[dict[str, Any]]:
        error_sections = {item["section"] for item in errors}
        warning_sections = {item["section"] for item in warnings}
        items: list[dict[str, Any]] = []
        for section in (*cls.REQUIRED_SECTIONS, *cls.OPTIONAL_SECTIONS):
            if section in error_sections:
                status = "error"
            elif section in warning_sections:
                status = "warning"
            else:
                status = "pass"
            items.append(
                {
                    "section": section,
                    "section_label": cls.SECTION_LABELS.get(section, section),
                    "required": section in cls.REQUIRED_SECTIONS,
                    "count": summary.get(section, 0),
                    "status": status,
                }
            )
        return items


class XinlanAlgorithmConfigService:
    """Versioned, whitelisted scheduling parameters for the mock tenant."""

    REQUIRED_DATABASE = "xinlan_auxiliary_schedule"
    DEFAULT_CONFIG = {
        "tardiness_weight": 10000,
        "makespan_weight": 1,
        "resource_rank_weight": 1,
        "priority_weight": 1,
        "solver_time_limit_seconds": 30,
        "solver_workers": 8,
        "random_seed": 17,
    }
    RANGES = {
        "tardiness_weight": (1, 100000),
        "makespan_weight": (0, 10000),
        "resource_rank_weight": (0, 10000),
        "priority_weight": (1, 1000),
        "solver_time_limit_seconds": (1, 60),
        "solver_workers": (1, 32),
        "random_seed": (0, 2147483647),
    }

    @classmethod
    async def get_active_config(cls, tenant_id: str = DEFAULT_PREVIEW_TENANT_ID) -> dict[str, Any]:
        return await asyncio.to_thread(cls._get_active_config_sync, tenant_id)

    @classmethod
    async def save_config(
        cls,
        tenant_id: str,
        name: str,
        description: str | None,
        values: dict[str, Any],
        operator_id: int,
    ) -> dict[str, Any]:
        return await asyncio.to_thread(
            cls._save_config_sync, tenant_id, name, description, values, operator_id
        )

    @classmethod
    def _get_active_config_sync(cls, tenant_id: str) -> dict[str, Any]:
        with engine.connect() as conn:
            row = conn.execute(
                text(
                    """
                    select id, config_version, config_name, config_json, description,
                           effective_at, version
                    from xinlan_algorithm_config_version
                    where tenant_id = :tenant_id and status = 'APPROVED'
                    order by effective_at desc, id desc
                    limit 1
                    """
                ),
                {"tenant_id": tenant_id},
            ).mappings().one_or_none()
        if row is None:
            return {
                "id": None,
                "config_version": "built-in-default",
                "config_name": "Built-in scheduling defaults",
                "description": "",
                "effective_at": None,
                "version": 0,
                "values": dict(cls.DEFAULT_CONFIG),
            }
        stored = row["config_json"] or {}
        values = cls._normalize_values(
            {key: value for key, value in stored.items() if key in cls.DEFAULT_CONFIG}
        )
        return {
            "id": int(row["id"]),
            "config_version": row["config_version"],
            "config_name": row["config_name"],
            "description": row["description"] or "",
            "effective_at": serialize_db_value(row["effective_at"]),
            "version": int(row["version"]),
            "values": values,
        }

    @classmethod
    def _save_config_sync(
        cls,
        tenant_id: str,
        name: str,
        description: str | None,
        values: dict[str, Any],
        operator_id: int,
    ) -> dict[str, Any]:
        if tenant_id != DEFAULT_PREVIEW_TENANT_ID:
            raise ValueError("Only mock_tenant scheduling parameters can be changed during development.")
        normalized = cls._normalize_values(values)
        now = datetime.now(timezone.utc)
        with engine.begin() as conn:
            database = conn.execute(text("select current_database()")).scalar_one()
            if database != cls.REQUIRED_DATABASE:
                raise ValueError("Scheduling parameters can only be changed in xinlan_auxiliary_schedule.")
            conn.execute(text("select pg_advisory_xact_lock(hashtext(:key))"), {"key": tenant_id})
            config_id = int(
                conn.execute(
                    text("select coalesce(max(id), 0) + 1 from xinlan_algorithm_config_version")
                ).scalar_one()
            )
            config_version = f"mock-config-{now:%Y%m%d%H%M%S}-{config_id}"
            conn.execute(
                text(
                    """
                    insert into xinlan_algorithm_config_version (
                        id, tenant_id, tenant_name, config_version, config_name, config_json,
                        status, effective_at, description, created_id, updated_id
                    ) values (
                        :id, :tenant_id, 'mock tenant', :config_version, :config_name,
                        cast(:config_json as jsonb), 'APPROVED', :effective_at, :description,
                        :operator_id, :operator_id
                    )
                    """
                ),
                {
                    "id": config_id,
                    "tenant_id": tenant_id,
                    "config_version": config_version,
                    "config_name": name.strip(),
                    "config_json": json.dumps(normalized),
                    "effective_at": now,
                    "description": (description or "").strip() or None,
                    "operator_id": operator_id,
                },
            )
        return cls._get_active_config_sync(tenant_id)

    @classmethod
    def _normalize_values(cls, values: dict[str, Any]) -> dict[str, int]:
        unknown = set(values) - set(cls.DEFAULT_CONFIG)
        if unknown:
            raise ValueError(f"Unsupported scheduling parameters: {', '.join(sorted(unknown))}")
        normalized = dict(cls.DEFAULT_CONFIG)
        for key, value in values.items():
            try:
                numeric = int(value)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{key} must be an integer.") from exc
            minimum, maximum = cls.RANGES[key]
            if numeric < minimum or numeric > maximum:
                raise ValueError(f"{key} must be between {minimum} and {maximum}.")
            normalized[key] = numeric
        return normalized


class XinlanScheduleSuggestionPreviewService:
    """Generate a non-persistent first-pass scheduling suggestion."""

    @classmethod
    async def get_preview(cls, tenant_id: str = DEFAULT_PREVIEW_TENANT_ID) -> dict[str, Any]:
        return await asyncio.to_thread(cls._get_preview_sync, tenant_id)

    @classmethod
    def _get_preview_sync(
        cls,
        tenant_id: str,
        locked_tasks_override: list[LockedScheduleTask] | None = None,
    ) -> dict[str, Any]:
        diagnostics = cls._diagnostics_for_tenant(tenant_id)
        if not diagnostics["can_schedule"]:
            return {
                "tenant_id": tenant_id,
                "persisted": False,
                "can_schedule": False,
                "solver": "none",
                "solver_status": "INPUT_NOT_READY",
                "objective_value": None,
                "task_count": 0,
                "tasks": [],
                "diagnostics": diagnostics,
            }

        with engine.connect() as conn:
            horizon_start = cls._earliest_start(conn, tenant_id)
            candidates = cls._schedule_candidates(conn, tenant_id)

        if not candidates:
            return {
                "tenant_id": tenant_id,
                "persisted": False,
                "can_schedule": False,
                "solver": "none",
                "solver_status": "NO_READY_BATCHES",
                "objective_value": None,
                "task_count": 0,
                "tasks": [],
                "diagnostics": diagnostics,
            }

        cp_sat_result = cls._cp_sat_preview(
            tenant_id=tenant_id,
            diagnostics=diagnostics,
            horizon_start=horizon_start,
            candidates=candidates,
        )
        if cp_sat_result is not None:
            return cp_sat_result

        raise RuntimeError("The legacy preview path is disabled; use the batch CP-SAT path.")

    @classmethod
    def _cp_sat_preview(
        cls,
        tenant_id: str,
        diagnostics: dict[str, Any],
        horizon_start: datetime,
        candidates: list[ScheduleCandidate],
    ) -> dict[str, Any] | None:
        if cp_model is None:
            return None

        model = cp_model.CpModel()
        horizon_minutes = cls._horizon_minutes(horizon_start, candidates)
        starts = []
        ends = []
        intervals_by_resource: dict[str, list[Any]] = {}

        for index, candidate in enumerate(candidates):
            start = model.NewIntVar(0, horizon_minutes, f"start_{index}")
            end = model.NewIntVar(0, horizon_minutes, f"end_{index}")
            interval = model.NewIntervalVar(
                start,
                candidate.duration_minutes,
                end,
                f"interval_{index}",
            )
            starts.append(start)
            ends.append(end)
            intervals_by_resource.setdefault(candidate.resource_code, []).append(interval)

        for resource_intervals in intervals_by_resource.values():
            if len(resource_intervals) > 1:
                model.AddNoOverlap(resource_intervals)

        indexes_by_line: dict[int, list[int]] = {}
        for index, candidate in enumerate(candidates):
            indexes_by_line.setdefault(candidate.sales_order_line_id, []).append(index)
        for indexes in indexes_by_line.values():
            ordered_indexes = sorted(indexes, key=lambda item: candidates[item].seq_no)
            for previous_index, current_index in zip(
                ordered_indexes,
                ordered_indexes[1:],
                strict=False,
            ):
                model.Add(
                    ends[previous_index] + candidates[previous_index].min_transfer_minutes
                    <= starts[current_index]
                )

        tardiness_vars = []
        for indexes in indexes_by_line.values():
            final_index = max(indexes, key=lambda item: candidates[item].seq_no)
            due_at = candidates[final_index].requested_due_at
            if due_at is None:
                continue
            due_offset = max(cls._minutes_between(horizon_start, due_at), 0)
            tardiness = model.NewIntVar(0, horizon_minutes, f"tardiness_{final_index}")
            model.AddMaxEquality(tardiness, [ends[final_index] - due_offset, 0])
            tardiness_vars.append(tardiness)

        makespan = model.NewIntVar(0, horizon_minutes, "makespan")
        model.AddMaxEquality(makespan, ends)
        model.Minimize(sum(tardiness_vars) * 1000 + makespan)

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = 5.0
        solver.parameters.num_search_workers = 8
        status = solver.Solve(model)
        solver_status = solver.StatusName(status)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return None

        tasks = [
            cls._task_payload(
                candidate=candidate,
                planned_start=horizon_start + timedelta(minutes=int(solver.Value(starts[index]))),
                planned_end=horizon_start + timedelta(minutes=int(solver.Value(ends[index]))),
            )
            for index, candidate in enumerate(candidates)
        ]
        tasks.sort(key=lambda task: (task["sales_order_line_id"], task["seq_no"]))

        return {
            "tenant_id": tenant_id,
            "persisted": False,
            "can_schedule": True,
            "task_count": len(tasks),
            "solver": "cp_sat",
            "solver_status": solver_status,
            "objective_value": solver.ObjectiveValue(),
            "wall_time_seconds": solver.WallTime(),
            "tasks": tasks,
            "diagnostics": diagnostics,
        }

    @classmethod
    def _schedule_candidates(cls, conn, tenant_id: str) -> list[ScheduleCandidate]:
        demand_rows = conn.execute(
            text(
                """
                select
                    sol.id as sales_order_line_id,
                    so.order_no,
                    sol.line_no,
                    sol.product_id,
                    sol.quantity,
                    sol.quantity_unit,
                    sol.requested_due_at,
                    sol.priority_level
                from xinlan_sales_order_line sol
                join xinlan_sales_order so on so.id = sol.sales_order_id
                where sol.tenant_id = :tenant_id
                  and so.tenant_id = :tenant_id
                  and sol.status = 'APPROVED'
                  and so.status = 'APPROVED'
                order by sol.requested_due_at asc, sol.priority_level asc, sol.id asc
                """
            ),
            {"tenant_id": tenant_id},
        ).mappings().all()

        candidates: list[ScheduleCandidate] = []
        for demand in demand_rows:
            operations = cls._operations_for_product(conn, tenant_id, demand["product_id"])
            selected_operations = cls._first_resource_per_operation(operations)
            for operation in selected_operations:
                duration_minutes = cls._duration_minutes(
                    quantity=demand["quantity"],
                    standard_qty=operation["standard_qty"],
                    standard_minutes=operation["standard_minutes"],
                    setup_minutes=operation["setup_minutes"],
                    changeover_minutes=operation["changeover_minutes"],
                )
                candidates.append(
                    ScheduleCandidate(
                        task_no=(
                            f"PREVIEW-{demand['order_no']}-{demand['line_no']}-"
                            f"{operation['seq_no']}"
                        ),
                        sales_order_line_id=demand["sales_order_line_id"],
                        order_no=demand["order_no"],
                        product_id=demand["product_id"],
                        operation_id=operation["operation_id"],
                        operation_code=operation["operation_code"],
                        operation_name=operation["operation_name"],
                        seq_no=operation["seq_no"],
                        resource_type=operation["resource_type"],
                        resource_code=operation["resource_code"],
                        machine_id=operation["machine_id"],
                        planned_quantity=serialize_db_value(demand["quantity"]),
                        quantity_unit=demand["quantity_unit"],
                        duration_minutes=duration_minutes,
                        min_transfer_minutes=operation["min_transfer_minutes"],
                        requested_due_at=cls._as_datetime(demand["requested_due_at"]),
                    )
                )
        return candidates

    @staticmethod
    def _task_payload(
        candidate: ScheduleCandidate,
        planned_start: datetime,
        planned_end: datetime,
    ) -> dict[str, Any]:
        return {
            "task_no": candidate.task_no,
            "sales_order_line_id": candidate.sales_order_line_id,
            "order_no": candidate.order_no,
            "product_id": candidate.product_id,
            "operation_id": candidate.operation_id,
            "operation_code": candidate.operation_code,
            "operation_name": candidate.operation_name,
            "seq_no": candidate.seq_no,
            "resource_type": candidate.resource_type,
            "resource_code": candidate.resource_code,
            "machine_id": candidate.machine_id,
            "planned_quantity": candidate.planned_quantity,
            "quantity_unit": candidate.quantity_unit,
            "duration_minutes": candidate.duration_minutes,
            "planned_start": serialize_db_value(planned_start),
            "planned_end": serialize_db_value(planned_end),
            "persisted": False,
        }

    @classmethod
    def _horizon_minutes(cls, horizon_start: datetime, candidates: list[ScheduleCandidate]) -> int:
        workload_minutes = sum(
            candidate.duration_minutes + candidate.min_transfer_minutes for candidate in candidates
        )
        due_offsets = [
            cls._minutes_between(horizon_start, candidate.requested_due_at)
            for candidate in candidates
            if candidate.requested_due_at is not None
        ]
        latest_due_offset = max(due_offsets, default=0)
        return max(workload_minutes + 1440, latest_due_offset + workload_minutes + 1440, 1440)

    @classmethod
    def _minutes_between(cls, start_at: datetime, end_at: datetime) -> int:
        normalized_start = cls._normalize_datetime(start_at)
        normalized_end = cls._normalize_datetime(end_at)
        return int((normalized_end - normalized_start).total_seconds() // 60)

    @staticmethod
    def _normalize_datetime(value: datetime) -> datetime:
        if value.tzinfo is None:
            return value
        return value.replace(tzinfo=None)

    @staticmethod
    def _as_datetime(value: Any) -> datetime | None:
        if value is None:
            return None
        if isinstance(value, datetime):
            return value
        if isinstance(value, date):
            return datetime.combine(value, datetime.min.time())
        if isinstance(value, str):
            try:
                return datetime.fromisoformat(value)
            except ValueError:
                return None
        return None

    @classmethod
    def _diagnostics_for_tenant(cls, tenant_id: str) -> dict[str, Any]:
        summary: dict[str, int] = {}
        with engine.connect() as conn:
            for name, config in XinlanScheduleInputPreviewService.SECTION_CONFIGS.items():
                result = conn.execute(
                    text(f"select count(*) from {config.table_name} where tenant_id = :tenant_id"),
                    {"tenant_id": tenant_id},
                )
                summary[name] = int(result.scalar_one())

        missing_required_sections = [
            section
            for section in XinlanScheduleInputDiagnosticsService.REQUIRED_SECTIONS
            if summary.get(section, 0) <= 0
        ]
        missing_optional_sections = [
            section
            for section in XinlanScheduleInputDiagnosticsService.OPTIONAL_SECTIONS
            if summary.get(section, 0) <= 0
        ]
        errors = [
            XinlanScheduleInputDiagnosticsService._issue(
                severity="error",
                section=section,
                message=f"Required scheduling input section '{section}' has no rows.",
            )
            for section in missing_required_sections
        ]
        warnings = [
            XinlanScheduleInputDiagnosticsService._issue(
                severity="warning",
                section=section,
                message=f"Optional scheduling input section '{section}' has no rows.",
            )
            for section in missing_optional_sections
        ]
        ready = not errors
        return {
            "ready": ready,
            "can_schedule": ready,
            "required_sections": list(XinlanScheduleInputDiagnosticsService.REQUIRED_SECTIONS),
            "optional_sections": list(XinlanScheduleInputDiagnosticsService.OPTIONAL_SECTIONS),
            "missing_required_sections": missing_required_sections,
            "missing_optional_sections": missing_optional_sections,
            "summary": summary,
            "errors": errors,
            "warnings": warnings,
            "source_tables": {
                name: config.table_name
                for name, config in XinlanScheduleInputPreviewService.SECTION_CONFIGS.items()
            },
        }

    @staticmethod
    def _earliest_start(conn, tenant_id: str) -> datetime:
        result = conn.execute(
            text(
                """
                select min(start_at)
                from xinlan_resource_calendar
                where tenant_id = :tenant_id
                  and calendar_type = 'WORK'
                  and status = 'ACTIVE'
                """
            ),
            {"tenant_id": tenant_id},
        )
        value = result.scalar_one()
        if isinstance(value, datetime):
            return value
        return datetime.now().astimezone().replace(microsecond=0)

    @staticmethod
    def _operations_for_product(conn, tenant_id: str, product_id: int) -> list[dict[str, Any]]:
        rows = conn.execute(
            text(
                """
                select
                    po.id as process_operation_id,
                    po.seq_no,
                    po.operation_id,
                    op.operation_code,
                    op.operation_name,
                    po.standard_qty,
                    po.standard_minutes,
                    po.setup_minutes,
                    po.changeover_minutes,
                    po.min_transfer_minutes,
                    prm.resource_type,
                    prm.resource_code,
                    m.id as machine_id
                from xinlan_process_route pr
                join xinlan_process_operation po on po.route_id = pr.id
                join xinlan_operation op on op.id = po.operation_id
                join xinlan_product_resource_mapping prm
                  on prm.product_id = pr.product_id
                 and prm.operation_id = po.operation_id
                 and prm.resource_type = po.resource_type
                 and prm.status = 'ACTIVE'
                left join xinlan_machine m
                  on m.tenant_id = prm.tenant_id
                 and m.machine_code = prm.resource_code
                 and m.status = 'AVAILABLE'
                where pr.tenant_id = :tenant_id
                  and po.tenant_id = :tenant_id
                  and op.tenant_id = :tenant_id
                  and prm.tenant_id = :tenant_id
                  and pr.product_id = :product_id
                  and pr.status = 'ACTIVE'
                  and po.status = 'ACTIVE'
                  and op.status = 'ACTIVE'
                order by po.seq_no asc, prm.mapping_type asc, prm.id asc
                """
            ),
            {"tenant_id": tenant_id, "product_id": product_id},
        ).mappings()
        return [dict(row) for row in rows]

    @staticmethod
    def _duration_minutes(
        quantity: Decimal,
        standard_qty: Decimal | None,
        standard_minutes: int,
        setup_minutes: int,
        changeover_minutes: int,
    ) -> int:
        if standard_qty and standard_qty > 0:
            run_minutes = ceil(float(quantity) / float(standard_qty) * standard_minutes)
        else:
            run_minutes = standard_minutes
        return int(setup_minutes + run_minutes + changeover_minutes)

    # The methods below are the batch-based solver implementation. They are kept
    # together at the end of this service while the earlier read-only services
    # remain unchanged.
    @classmethod
    def _get_preview_sync(
        cls,
        tenant_id: str,
        locked_tasks_override: list[LockedScheduleTask] | None = None,
    ) -> dict[str, Any]:
        config = XinlanAlgorithmConfigService._get_active_config_sync(tenant_id)
        diagnostics = cls._diagnostics_for_tenant(tenant_id)
        base_payload = {
            "tenant_id": tenant_id,
            "persisted": False,
            "diagnostics": diagnostics,
            "algorithm_config": config,
        }
        if not diagnostics["ready"]:
            return {
                **base_payload,
                "can_schedule": False,
                "solver": "none",
                "solver_status": "INPUT_NOT_READY",
                "objective_value": None,
                "task_count": 0,
                "tasks": [],
            }

        with engine.connect() as conn:
            horizon_start = cls._earliest_start(conn, tenant_id)
            locked_tasks = (
                locked_tasks_override
                if locked_tasks_override is not None
                else cls._active_locked_tasks(conn, tenant_id)
            )
            if locked_tasks:
                horizon_start = min(
                    horizon_start,
                    min(task.planned_start for task in locked_tasks),
                )
            candidates = cls._schedule_candidates(conn, tenant_id, horizon_start)
            required_operation_keys = cls._required_operation_keys(conn, tenant_id)
            precedences = cls._schedule_precedences(conn, tenant_id, candidates)

        if not required_operation_keys:
            return {
                **base_payload,
                "can_schedule": False,
                "solver": "none",
                "solver_status": "NO_READY_BATCHES",
                "objective_value": None,
                "task_count": 0,
                "tasks": [],
            }

        candidate_operation_keys = {
            (candidate.production_batch_id, candidate.process_operation_id)
            for candidate in candidates
        }
        if required_operation_keys - candidate_operation_keys:
            return {
                **base_payload,
                "can_schedule": False,
                "solver": "cp_sat",
                "solver_status": "NO_ELIGIBLE_RESOURCES",
                "objective_value": None,
                "task_count": 0,
                "tasks": [],
            }

        locked_task_by_key = {
            (task.production_batch_id, task.process_operation_id): task
            for task in locked_tasks
            if (task.production_batch_id, task.process_operation_id) in candidate_operation_keys
        }

        with engine.connect() as conn:
            horizon_minutes = cls._horizon_minutes(horizon_start, candidates)
            if locked_task_by_key:
                latest_locked_end = max(task.planned_end for task in locked_task_by_key.values())
                horizon_minutes = max(
                    horizon_minutes,
                    cls._minutes_between(horizon_start, latest_locked_end) + 60,
                )
            resource_windows = cls._resource_windows(
                conn,
                tenant_id,
                horizon_start,
                horizon_start + timedelta(minutes=horizon_minutes),
                {candidate.resource_code for candidate in candidates},
            )

        return cls._cp_sat_preview(
            tenant_id=tenant_id,
            diagnostics=diagnostics,
            horizon_start=horizon_start,
            candidates=candidates,
            precedences=precedences,
            resource_windows=resource_windows,
            required_operation_keys=required_operation_keys,
            locked_task_by_key=locked_task_by_key,
            config=config,
        )

    @classmethod
    def _cp_sat_preview(
        cls,
        tenant_id: str,
        diagnostics: dict[str, Any],
        horizon_start: datetime,
        candidates: list[ScheduleCandidate],
        precedences: list[SchedulePrecedence],
        resource_windows: dict[str, list[tuple[int, int]]],
        required_operation_keys: set[tuple[int, int]],
        locked_task_by_key: dict[tuple[int, int], LockedScheduleTask] | None = None,
        config: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        base_payload = {
            "tenant_id": tenant_id,
            "persisted": False,
            "diagnostics": diagnostics,
            "algorithm_config": config or {
                "config_version": "built-in-default",
                "values": dict(XinlanAlgorithmConfigService.DEFAULT_CONFIG),
            },
        }
        if cp_model is None:
            return {
                **base_payload,
                "can_schedule": False,
                "solver": "none",
                "solver_status": "SOLVER_UNAVAILABLE",
                "objective_value": None,
                "task_count": 0,
                "tasks": [],
            }

        model = cp_model.CpModel()
        config_values = (config or {"values": XinlanAlgorithmConfigService.DEFAULT_CONFIG})["values"]
        locked_task_by_key = locked_task_by_key or {}
        horizon_minutes = cls._horizon_minutes(horizon_start, candidates)
        candidates_by_task: dict[tuple[int, int], list[ScheduleCandidate]] = {}
        for candidate in candidates:
            candidates_by_task.setdefault(
                (candidate.production_batch_id, candidate.process_operation_id), []
            ).append(candidate)

        task_variables: dict[tuple[int, int], dict[str, Any]] = {}
        alternatives_by_task: dict[tuple[int, int], list[dict[str, Any]]] = {}
        intervals_by_resource: dict[str, list[Any]] = {}

        for task_key in sorted(candidates_by_task):
            task_candidates = candidates_by_task[task_key]
            task_start = model.NewIntVar(0, horizon_minutes, f"task_start_{task_key[0]}_{task_key[1]}")
            task_end = model.NewIntVar(0, horizon_minutes, f"task_end_{task_key[0]}_{task_key[1]}")
            alternatives: list[dict[str, Any]] = []
            for candidate in sorted(task_candidates, key=lambda item: item.candidate_rank):
                for window_index, (window_start, window_end) in enumerate(
                    resource_windows.get(candidate.resource_code, [])
                ):
                    if window_end - window_start < candidate.duration_minutes:
                        continue
                    presence = model.NewBoolVar(
                        f"present_{candidate.production_batch_id}_{candidate.process_operation_id}_"
                        f"{candidate.resource_code}_{window_index}"
                    )
                    start = model.NewIntVar(
                        window_start,
                        window_end - candidate.duration_minutes,
                        f"start_{candidate.production_batch_id}_{candidate.process_operation_id}_"
                        f"{candidate.resource_code}_{window_index}",
                    )
                    end = model.NewIntVar(
                        window_start + candidate.duration_minutes,
                        window_end,
                        f"end_{candidate.production_batch_id}_{candidate.process_operation_id}_"
                        f"{candidate.resource_code}_{window_index}",
                    )
                    interval = model.NewOptionalIntervalVar(
                        start,
                        candidate.duration_minutes,
                        end,
                        presence,
                        f"interval_{candidate.production_batch_id}_{candidate.process_operation_id}_"
                        f"{candidate.resource_code}_{window_index}",
                    )
                    model.Add(task_start == start).OnlyEnforceIf(presence)
                    model.Add(task_end == end).OnlyEnforceIf(presence)
                    model.Add(start >= window_start).OnlyEnforceIf(presence)
                    model.Add(end <= window_end).OnlyEnforceIf(presence)
                    alternatives.append(
                        {
                            "candidate": candidate,
                            "presence": presence,
                            "start": start,
                            "end": end,
                            "window": (window_start, window_end),
                        }
                    )
                    intervals_by_resource.setdefault(candidate.resource_code, []).append(interval)

            locked_task = locked_task_by_key.get(task_key)
            if locked_task is not None:
                locked_start = cls._minutes_between(horizon_start, locked_task.planned_start)
                locked_end = cls._minutes_between(horizon_start, locked_task.planned_end)
                matching_candidates = [
                    candidate
                    for candidate in task_candidates
                    if candidate.machine_id == locked_task.machine_id
                ]
                if not matching_candidates or locked_start < 0 or locked_end > horizon_minutes:
                    return {
                        **base_payload,
                        "can_schedule": False,
                        "solver": "cp_sat",
                        "solver_status": "LOCKED_TASK_INVALID",
                        "objective_value": None,
                        "task_count": 0,
                        "tasks": [],
                    }
                locked_presence = model.NewBoolVar(f"locked_{task_key[0]}_{task_key[1]}")
                locked_start_var = model.NewIntVar(
                    locked_start, locked_start, f"locked_start_{task_key[0]}_{task_key[1]}"
                )
                locked_end_var = model.NewIntVar(
                    locked_end, locked_end, f"locked_end_{task_key[0]}_{task_key[1]}"
                )
                locked_interval = model.NewOptionalIntervalVar(
                    locked_start_var,
                    locked_end - locked_start,
                    locked_end_var,
                    locked_presence,
                    f"locked_interval_{task_key[0]}_{task_key[1]}",
                )
                model.Add(task_start == locked_start_var).OnlyEnforceIf(locked_presence)
                model.Add(task_end == locked_end_var).OnlyEnforceIf(locked_presence)
                model.Add(locked_presence == 1)
                alternatives.append(
                    {
                        "candidate": matching_candidates[0],
                        "presence": locked_presence,
                        "start": locked_start_var,
                        "end": locked_end_var,
                        "window": (locked_start, locked_end),
                    }
                )
                intervals_by_resource.setdefault(locked_task.resource_code, []).append(locked_interval)
            if not alternatives:
                return {
                    **base_payload,
                    "can_schedule": False,
                    "solver": "cp_sat",
                    "solver_status": "INFEASIBLE",
                    "objective_value": None,
                    "task_count": 0,
                    "tasks": [],
                }
            model.AddExactlyOne([alternative["presence"] for alternative in alternatives])
            task_variables[task_key] = {"start": task_start, "end": task_end}
            alternatives_by_task[task_key] = alternatives

        for intervals in intervals_by_resource.values():
            if len(intervals) > 1:
                model.AddNoOverlap(intervals)

        for precedence in precedences:
            predecessor_key = (
                precedence.production_batch_id,
                precedence.predecessor_process_operation_id,
            )
            successor_key = (
                precedence.production_batch_id,
                precedence.successor_process_operation_id,
            )
            if predecessor_key not in task_variables or successor_key not in task_variables:
                continue
            predecessor_end = task_variables[predecessor_key]["end"]
            successor_start = task_variables[successor_key]["start"]
            model.Add(successor_start >= predecessor_end + precedence.min_lag_minutes)
            if precedence.max_lag_minutes is not None:
                model.Add(successor_start <= predecessor_end + precedence.max_lag_minutes)

        for task_key, variables in task_variables.items():
            material_ready_at = candidates_by_task[task_key][0].material_ready_at
            if material_ready_at is not None:
                model.Add(
                    variables["start"]
                    >= max(cls._minutes_between(horizon_start, material_ready_at), 0)
                )

        final_task_keys = cls._final_task_keys(candidates_by_task, precedences)
        tardiness_terms: list[Any] = []
        resource_rank_terms: list[Any] = []
        for _task_key, alternatives in alternatives_by_task.items():
            for alternative in alternatives:
                resource_rank_terms.append(
                    alternative["candidate"].candidate_rank * alternative["presence"]
                )

        for task_key in final_task_keys:
            candidate = candidates_by_task[task_key][0]
            if candidate.requested_due_at is None:
                continue
            due_offset = max(cls._minutes_between(horizon_start, candidate.requested_due_at), 0)
            tardiness = model.NewIntVar(0, horizon_minutes, f"tardiness_{task_key[0]}_{task_key[1]}")
            model.AddMaxEquality(
                tardiness,
                [task_variables[task_key]["end"] - due_offset, 0],
            )
            priority_weight = max(1, 11 - candidate.priority_level) * config_values["priority_weight"]
            tardiness_terms.append(priority_weight * tardiness)

        makespan = model.NewIntVar(0, horizon_minutes, "makespan")
        model.AddMaxEquality(makespan, [variables["end"] for variables in task_variables.values()])
        model.Minimize(
            sum(tardiness_terms) * config_values["tardiness_weight"]
            + makespan * config_values["makespan_weight"]
            + sum(resource_rank_terms) * config_values["resource_rank_weight"]
        )

        cls._add_cp_sat_seed_hints(
            model=model,
            candidates_by_task=candidates_by_task,
            alternatives_by_task=alternatives_by_task,
        )

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = float(config_values["solver_time_limit_seconds"])
        solver.parameters.num_search_workers = config_values["solver_workers"]
        solver.parameters.random_seed = config_values["random_seed"]
        status = solver.Solve(model)
        solver_status = solver.StatusName(status)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return {
                **base_payload,
                "can_schedule": False,
                "solver": "cp_sat",
                "solver_status": solver_status,
                "objective_value": None,
                "best_bound": solver.BestObjectiveBound(),
                "task_count": 0,
                "tasks": [],
            }

        tasks: list[dict[str, Any]] = []
        for _task_key, alternatives in alternatives_by_task.items():
            selected = next(
                alternative for alternative in alternatives if solver.BooleanValue(alternative["presence"])
            )
            candidate = selected["candidate"]
            planned_start = horizon_start + timedelta(minutes=int(solver.Value(selected["start"])))
            planned_end = horizon_start + timedelta(minutes=int(solver.Value(selected["end"])))
            tasks.append(
                cls._task_payload(
                    candidate,
                    planned_start,
                    planned_end,
                    locked=(_task_key in locked_task_by_key),
                )
            )

        tasks.sort(key=lambda task: (task["batch_no"], task["seq_no"]))
        validation_error = cls._validate_tasks(
            tasks=tasks,
            candidates_by_task=candidates_by_task,
            precedences=precedences,
            resource_windows=resource_windows,
            horizon_start=horizon_start,
            required_operation_keys=required_operation_keys,
        )
        if validation_error is not None:
            return {
                **base_payload,
                "can_schedule": False,
                "solver": "cp_sat",
                "solver_status": "VALIDATION_FAILED",
                "objective_value": None,
                "task_count": 0,
                "tasks": [],
                "validation_error": validation_error,
            }

        return {
            **base_payload,
            "can_schedule": True,
            "task_count": len(tasks),
            "solver": "cp_sat",
            "solver_status": solver_status,
            "objective_value": solver.ObjectiveValue(),
            "best_bound": solver.BestObjectiveBound(),
            "wall_time_seconds": solver.WallTime(),
            "locked_task_count": len(locked_task_by_key),
            "tasks": tasks,
        }

    @staticmethod
    def _active_locked_tasks(conn, tenant_id: str) -> list[LockedScheduleTask]:
        rows = conn.execute(
            text(
                """
                select tb.batch_id as production_batch_id, t.process_operation_id,
                       t.resource_id as machine_id, m.machine_code as resource_code,
                       t.planned_start, t.planned_end
                from xinlan_schedule_plan p
                join xinlan_schedule_task t on t.plan_id = p.id
                join xinlan_schedule_task_batch tb on tb.task_id = t.id and tb.is_primary = true
                join xinlan_machine m on m.id = t.resource_id
                where p.tenant_id = :tenant_id and p.is_active = true
                  and t.lock_state = 'LOCKED'
                """
            ),
            {"tenant_id": tenant_id},
        ).mappings()
        return [
            LockedScheduleTask(
                production_batch_id=row["production_batch_id"],
                process_operation_id=row["process_operation_id"],
                machine_id=row["machine_id"],
                resource_code=row["resource_code"],
                planned_start=XinlanScheduleSuggestionPreviewService._as_datetime(row["planned_start"]),
                planned_end=XinlanScheduleSuggestionPreviewService._as_datetime(row["planned_end"]),
            )
            for row in rows
        ]

    @classmethod
    def _schedule_candidates(
        cls,
        conn,
        tenant_id: str,
        horizon_start: datetime,
    ) -> list[ScheduleCandidate]:
        rows = conn.execute(
            text(
                """
                select
                    pb.id as production_batch_id,
                    pb.batch_no,
                    pb.route_id,
                    pb.quantity as batch_quantity,
                    pb.material_ready_at,
                    po.sales_order_line_id,
                    so.order_no,
                    sol.product_id,
                    sol.quantity_unit,
                    sol.requested_due_at,
                    least(sol.priority_level, so.priority_level) as priority_level,
                    pro.id as process_operation_id,
                    pro.seq_no,
                    pro.operation_id,
                    op.operation_code,
                    op.operation_name,
                    pro.standard_qty,
                    pro.standard_minutes,
                    pro.setup_minutes,
                    pro.changeover_minutes,
                    pro.min_transfer_minutes,
                    prm.resource_type,
                    prm.resource_code,
                    prm.mapping_type,
                    prm.efficiency_factor,
                    prm.min_batch_qty,
                    prm.max_batch_qty,
                    m.id as machine_id,
                    m.priority_no
                from xinlan_production_batch pb
                join xinlan_production_order po
                  on po.id = pb.production_order_id
                 and po.tenant_id = pb.tenant_id
                 and po.status = 'CONFIRMED'
                join xinlan_sales_order_line sol
                  on sol.id = po.sales_order_line_id
                 and sol.tenant_id = pb.tenant_id
                 and sol.status = 'APPROVED'
                join xinlan_sales_order so
                  on so.id = sol.sales_order_id
                 and so.tenant_id = pb.tenant_id
                 and so.status = 'APPROVED'
                join xinlan_process_route pr
                  on pr.id = pb.route_id
                 and pr.tenant_id = pb.tenant_id
                 and pr.product_id = sol.product_id
                 and pr.status = 'ACTIVE'
                 and pr.effective_from <= :horizon_start
                 and (pr.effective_to is null or pr.effective_to > :horizon_start)
                join xinlan_process_operation pro
                  on pro.route_id = pr.id
                 and pro.tenant_id = pb.tenant_id
                 and pro.status = 'ACTIVE'
                 and pro.resource_type = 'MACHINE'
                join xinlan_operation op
                  on op.id = pro.operation_id
                 and op.tenant_id = pb.tenant_id
                 and op.status = 'ACTIVE'
                join xinlan_product_resource_mapping prm
                  on prm.product_id = pr.product_id
                 and prm.operation_id = pro.operation_id
                 and prm.resource_type = 'MACHINE'
                 and prm.tenant_id = pb.tenant_id
                 and prm.status = 'ACTIVE'
                 and prm.effective_from <= :horizon_start
                 and (prm.effective_to is null or prm.effective_to > :horizon_start)
                 and (prm.min_batch_qty is null or prm.min_batch_qty <= pb.quantity)
                 and (prm.max_batch_qty is null or prm.max_batch_qty >= pb.quantity)
                join xinlan_machine m
                  on m.tenant_id = pb.tenant_id
                 and m.machine_code = prm.resource_code
                 and m.status = 'AVAILABLE'
                 and (m.batch_capacity is null or m.batch_capacity >= pb.quantity)
                where pb.tenant_id = :tenant_id
                  and pb.status = 'READY'
                order by pb.id, pro.seq_no,
                         case prm.mapping_type when 'FIXED' then 0 when 'PREFERRED' then 1 else 2 end,
                         m.priority_no, prm.id
                """
            ),
            {"tenant_id": tenant_id, "horizon_start": horizon_start},
        ).mappings().all()

        candidates: list[ScheduleCandidate] = []
        rank_by_task: dict[tuple[int, int], int] = {}
        for row in rows:
            task_key = (row["production_batch_id"], row["process_operation_id"])
            rank = rank_by_task.get(task_key, 0)
            rank_by_task[task_key] = rank + 1
            candidates.append(
                ScheduleCandidate(
                    task_no=f"PREVIEW-{row['batch_no']}-{row['seq_no']}",
                    production_batch_id=row["production_batch_id"],
                    batch_no=row["batch_no"],
                    route_id=row["route_id"],
                    sales_order_line_id=row["sales_order_line_id"],
                    order_no=row["order_no"],
                    product_id=row["product_id"],
                    process_operation_id=row["process_operation_id"],
                    operation_id=row["operation_id"],
                    operation_code=row["operation_code"],
                    operation_name=row["operation_name"],
                    seq_no=row["seq_no"],
                    resource_type=row["resource_type"],
                    resource_code=row["resource_code"],
                    machine_id=row["machine_id"],
                    planned_quantity=serialize_db_value(row["batch_quantity"]),
                    quantity_unit=row["quantity_unit"],
                    duration_minutes=cls._duration_minutes_with_efficiency(
                        quantity=row["batch_quantity"],
                        standard_qty=row["standard_qty"],
                        standard_minutes=row["standard_minutes"],
                        setup_minutes=row["setup_minutes"],
                        changeover_minutes=row["changeover_minutes"],
                        efficiency_factor=row["efficiency_factor"],
                    ),
                    min_transfer_minutes=row["min_transfer_minutes"],
                    requested_due_at=cls._as_datetime(row["requested_due_at"]),
                    material_ready_at=cls._as_datetime(row["material_ready_at"]),
                    priority_level=int(row["priority_level"]),
                    candidate_rank=rank,
                )
            )
        return candidates

    @staticmethod
    def _required_operation_keys(conn, tenant_id: str) -> set[tuple[int, int]]:
        rows = conn.execute(
            text(
                """
                select pb.id as production_batch_id, pro.id as process_operation_id
                from xinlan_production_batch pb
                join xinlan_production_order po
                  on po.id = pb.production_order_id
                 and po.tenant_id = pb.tenant_id
                 and po.status = 'CONFIRMED'
                join xinlan_process_operation pro
                  on pro.route_id = pb.route_id
                 and pro.tenant_id = pb.tenant_id
                 and pro.status = 'ACTIVE'
                where pb.tenant_id = :tenant_id
                  and pb.status = 'READY'
                """
            ),
            {"tenant_id": tenant_id},
        ).all()
        return {(row[0], row[1]) for row in rows}

    @staticmethod
    def _schedule_precedences(
        conn,
        tenant_id: str,
        candidates: list[ScheduleCandidate],
    ) -> list[SchedulePrecedence]:
        route_to_batches: dict[int, set[int]] = {}
        for candidate in candidates:
            route_to_batches.setdefault(candidate.route_id, set()).add(candidate.production_batch_id)
        if not route_to_batches:
            return []
        rows = conn.execute(
            text(
                """
                select route_id, predecessor_operation_id, successor_operation_id,
                       min_lag_minutes, max_lag_minutes
                from xinlan_process_operation_precedence
                where tenant_id = :tenant_id
                """
            ),
            {"tenant_id": tenant_id},
        ).mappings().all()
        precedences: list[SchedulePrecedence] = []
        for row in rows:
            for batch_id in route_to_batches.get(row["route_id"], set()):
                precedences.append(
                    SchedulePrecedence(
                        production_batch_id=batch_id,
                        predecessor_process_operation_id=row["predecessor_operation_id"],
                        successor_process_operation_id=row["successor_operation_id"],
                        min_lag_minutes=row["min_lag_minutes"],
                        max_lag_minutes=row["max_lag_minutes"],
                    )
                )
        return precedences

    @classmethod
    def _resource_windows(
        cls,
        conn,
        tenant_id: str,
        horizon_start: datetime,
        horizon_end: datetime,
        resource_codes: set[str],
    ) -> dict[str, list[tuple[int, int]]]:
        rows = conn.execute(
            text(
                """
                select resource_code, calendar_type, start_at, end_at
                from xinlan_resource_calendar
                where tenant_id = :tenant_id
                  and resource_type = 'MACHINE'
                  and status = 'ACTIVE'
                  and end_at > :horizon_start
                  and start_at < :horizon_end
                order by resource_code, start_at
                """
            ),
            {
                "tenant_id": tenant_id,
                "horizon_start": horizon_start,
                "horizon_end": horizon_end,
            },
        ).mappings().all()
        by_resource: dict[str, dict[str, list[tuple[datetime, datetime]]]] = {}
        for row in rows:
            if row["resource_code"] not in resource_codes:
                continue
            by_resource.setdefault(row["resource_code"], {}).setdefault(row["calendar_type"], []).append(
                (cls._as_datetime(row["start_at"]), cls._as_datetime(row["end_at"]))
            )

        fault_rows = conn.execute(
            text(
                """
                select m.machine_code, f.fault_at,
                       coalesce(f.actual_recover_at, f.expected_recover_at, :horizon_end) as recover_at
                from xinlan_equipment_fault f
                join xinlan_machine m
                  on m.id = f.machine_id
                 and m.tenant_id = f.tenant_id
                where f.tenant_id = :tenant_id
                  and f.status in ('REPORTED', 'ACCEPTED')
                  and f.fault_at < :horizon_end
                  and coalesce(f.actual_recover_at, f.expected_recover_at, :horizon_end)
                      > :horizon_start
                """
            ),
            {
                "tenant_id": tenant_id,
                "horizon_start": horizon_start,
                "horizon_end": horizon_end,
            },
        ).mappings().all()
        for row in fault_rows:
            if row["machine_code"] in resource_codes:
                by_resource.setdefault(row["machine_code"], {}).setdefault("FAULT", []).append(
                    (cls._as_datetime(row["fault_at"]), cls._as_datetime(row["recover_at"]))
                )

        windows: dict[str, list[tuple[int, int]]] = {}
        for resource_code, calendar in by_resource.items():
            work_windows = calendar.get("WORK", []) + calendar.get("OVERTIME", [])
            blocked_windows = [
                interval
                for calendar_type, intervals in calendar.items()
                if calendar_type not in {"WORK", "OVERTIME"}
                for interval in intervals
            ]
            available: list[tuple[int, int]] = []
            for work_start, work_end in work_windows:
                cursor = max(work_start, horizon_start)
                for blocked_start, blocked_end in sorted(blocked_windows):
                    if blocked_end <= cursor or blocked_start >= work_end:
                        continue
                    if blocked_start > cursor:
                        available.append(
                            (
                                max(cls._minutes_between(horizon_start, cursor), 0),
                                max(cls._minutes_between(horizon_start, min(blocked_start, work_end)), 0),
                            )
                        )
                    cursor = max(cursor, blocked_end)
                if cursor < work_end:
                    available.append(
                        (
                            max(cls._minutes_between(horizon_start, cursor), 0),
                            max(cls._minutes_between(horizon_start, work_end), 0),
                        )
                    )
            windows[resource_code] = [window for window in available if window[1] > window[0]]
        return windows

    @staticmethod
    def _duration_minutes_with_efficiency(
        quantity: Decimal,
        standard_qty: Decimal | None,
        standard_minutes: int,
        setup_minutes: int,
        changeover_minutes: int,
        efficiency_factor: Decimal,
    ) -> int:
        if standard_qty and standard_qty > 0:
            run_minutes = int(
                (quantity / standard_qty * Decimal(standard_minutes)).to_integral_value(
                    rounding=ROUND_CEILING
                )
            )
        else:
            run_minutes = standard_minutes
        base_minutes = Decimal(setup_minutes + changeover_minutes + run_minutes)
        return max(
            1,
            int((base_minutes / efficiency_factor).to_integral_value(rounding=ROUND_CEILING)),
        )

    @staticmethod
    def _final_task_keys(
        candidates_by_task: dict[tuple[int, int], list[ScheduleCandidate]],
        precedences: list[SchedulePrecedence],
    ) -> list[tuple[int, int]]:
        successors = {
            (edge.production_batch_id, edge.predecessor_process_operation_id)
            for edge in precedences
        }
        final_keys: list[tuple[int, int]] = []
        for batch_id in {key[0] for key in candidates_by_task}:
            batch_keys = [key for key in candidates_by_task if key[0] == batch_id]
            terminal_keys = [key for key in batch_keys if key not in successors]
            final_keys.append(
                max(terminal_keys or batch_keys, key=lambda key: candidates_by_task[key][0].seq_no)
            )
        return final_keys

    @classmethod
    def _add_cp_sat_seed_hints(
        cls,
        model,
        candidates_by_task: dict[tuple[int, int], list[ScheduleCandidate]],
        alternatives_by_task: dict[tuple[int, int], list[dict[str, Any]]],
    ) -> None:
        resource_available: dict[str, int] = {}
        batch_available: dict[int, int] = {}
        ordered_keys = sorted(
            candidates_by_task,
            key=lambda key: (
                candidates_by_task[key][0].requested_due_at or datetime.max.replace(tzinfo=timezone.utc),
                candidates_by_task[key][0].priority_level,
                key[0],
                candidates_by_task[key][0].seq_no,
            ),
        )
        for task_key in ordered_keys:
            chosen = None
            chosen_start = None
            earliest = batch_available.get(task_key[0], 0)
            for alternative in sorted(
                alternatives_by_task[task_key],
                key=lambda item: item["candidate"].candidate_rank,
            ):
                candidate = alternative["candidate"]
                window_start, window_end = alternative["window"]
                start = max(earliest, resource_available.get(candidate.resource_code, 0), window_start)
                if start + candidate.duration_minutes <= window_end:
                    chosen = alternative
                    chosen_start = start
                    break
            if chosen is None or chosen_start is None:
                continue
            for alternative in alternatives_by_task[task_key]:
                model.AddHint(alternative["presence"], int(alternative is chosen))
            model.AddHint(chosen["start"], chosen_start)
            model.AddHint(chosen["end"], chosen_start + chosen["candidate"].duration_minutes)
            resource_available[chosen["candidate"].resource_code] = (
                chosen_start + chosen["candidate"].duration_minutes
            )
            batch_available[task_key[0]] = chosen_start + chosen["candidate"].duration_minutes

    @staticmethod
    def _task_payload(
        candidate: ScheduleCandidate,
        planned_start: datetime,
        planned_end: datetime,
        locked: bool = False,
    ) -> dict[str, Any]:
        return {
            "task_no": candidate.task_no,
            "production_batch_id": candidate.production_batch_id,
            "batch_no": candidate.batch_no,
            "route_id": candidate.route_id,
            "sales_order_line_id": candidate.sales_order_line_id,
            "order_no": candidate.order_no,
            "product_id": candidate.product_id,
            "process_operation_id": candidate.process_operation_id,
            "operation_id": candidate.operation_id,
            "operation_code": candidate.operation_code,
            "operation_name": candidate.operation_name,
            "seq_no": candidate.seq_no,
            "resource_type": candidate.resource_type,
            "resource_code": candidate.resource_code,
            "machine_id": candidate.machine_id,
            "planned_quantity": candidate.planned_quantity,
            "quantity_unit": candidate.quantity_unit,
            "duration_minutes": candidate.duration_minutes,
            "priority_level": candidate.priority_level,
            "planned_start": serialize_db_value(planned_start),
            "planned_end": serialize_db_value(planned_end),
            "lock_state": "LOCKED" if locked else "UNLOCKED",
            "persisted": False,
        }

    @classmethod
    def _validate_tasks(
        cls,
        tasks: list[dict[str, Any]],
        candidates_by_task: dict[tuple[int, int], list[ScheduleCandidate]],
        precedences: list[SchedulePrecedence],
        resource_windows: dict[str, list[tuple[int, int]]],
        horizon_start: datetime,
        required_operation_keys: set[tuple[int, int]],
    ) -> str | None:
        task_keys = {(task["production_batch_id"], task["process_operation_id"]) for task in tasks}
        if task_keys != required_operation_keys:
            return "Returned task set does not match READY batch operations."
        by_resource: dict[str, list[dict[str, Any]]] = {}
        by_key = {(
            task["production_batch_id"],
            task["process_operation_id"],
        ): task for task in tasks}
        for task in tasks:
            start = cls._as_datetime(task["planned_start"])
            end = cls._as_datetime(task["planned_end"])
            if start is None or end is None or end <= start:
                return f"Invalid interval for {task['task_no']}."
            start_offset = cls._minutes_between(horizon_start, start)
            end_offset = cls._minutes_between(horizon_start, end)
            if not any(
                window_start <= start_offset and end_offset <= window_end
                for window_start, window_end in resource_windows.get(task["resource_code"], [])
            ):
                return f"Task {task['task_no']} is outside its resource calendar."
            by_resource.setdefault(task["resource_code"], []).append(task)
        for resource_tasks in by_resource.values():
            ordered = sorted(resource_tasks, key=lambda task: task["planned_start"])
            for previous, current in zip(ordered, ordered[1:], strict=False):
                if previous["planned_end"] > current["planned_start"]:
                    return f"Resource overlap between {previous['task_no']} and {current['task_no']}."
        for edge in precedences:
            predecessor = by_key.get((edge.production_batch_id, edge.predecessor_process_operation_id))
            successor = by_key.get((edge.production_batch_id, edge.successor_process_operation_id))
            if predecessor is None or successor is None:
                return "Missing task for a precedence edge."
            predecessor_end = cls._as_datetime(predecessor["planned_end"])
            successor_start = cls._as_datetime(successor["planned_start"])
            if successor_start < predecessor_end + timedelta(minutes=edge.min_lag_minutes):
                return "Precedence minimum lag was violated."
            if edge.max_lag_minutes is not None and successor_start > predecessor_end + timedelta(
                minutes=edge.max_lag_minutes
            ):
                return "Precedence maximum lag was violated."
        for task_key, task in by_key.items():
            candidate = candidates_by_task[task_key][0]
            material_ready_at = candidate.material_ready_at
            if material_ready_at is not None and cls._as_datetime(task["planned_start"]) < material_ready_at:
                return "Material-ready time was violated."
        return None

    @staticmethod
    def _normalize_datetime(value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @staticmethod
    def _earliest_start(conn, tenant_id: str) -> datetime:
        now_value = conn.execute(text("select now()"), {}).scalar_one()
        calendar_start = conn.execute(
            text(
                """
                select min(start_at)
                from xinlan_resource_calendar
                where tenant_id = :tenant_id
                  and resource_type = 'MACHINE'
                  and calendar_type in ('WORK', 'OVERTIME')
                  and status = 'ACTIVE'
                """
            ),
            {"tenant_id": tenant_id},
        ).scalar_one()
        start = max(
            XinlanScheduleSuggestionPreviewService._normalize_datetime(now_value),
            XinlanScheduleSuggestionPreviewService._normalize_datetime(calendar_start)
            if calendar_start is not None
            else XinlanScheduleSuggestionPreviewService._normalize_datetime(now_value),
        )
        if start.second or start.microsecond:
            start = start + timedelta(minutes=1)
        return start.replace(second=0, microsecond=0)


class XinlanSchedulePlanService:
    """Persist and retrieve draft plans produced from the formal Xinlan scheduler."""

    MOCK_TENANT_NAME = "模拟租户"
    CONFIG_VERSION = "mock-default-v1"

    @classmethod
    async def save_preview(
        cls,
        tenant_id: str = DEFAULT_PREVIEW_TENANT_ID,
        operator_id: int = 0,
        operator_name: str = "开发用户",
    ) -> dict[str, Any]:
        return await asyncio.to_thread(
            cls._save_preview_sync, tenant_id, None, None, operator_id, operator_name
        )

    @classmethod
    async def replan_from_plan(
        cls,
        tenant_id: str,
        plan_id: int,
        operator_id: int = 0,
        operator_name: str = "开发用户",
    ) -> dict[str, Any] | None:
        return await asyncio.to_thread(
            cls._replan_from_plan_sync, tenant_id, plan_id, operator_id, operator_name
        )

    @classmethod
    def _replan_from_plan_sync(
        cls, tenant_id: str, plan_id: int, operator_id: int, operator_name: str
    ) -> dict[str, Any] | None:
        if tenant_id != DEFAULT_PREVIEW_TENANT_ID:
            raise ValueError("Only the mock tenant can persist plans during development.")
        impact = cls._get_impact_analysis_sync(tenant_id, plan_id)
        if impact is None:
            return None
        if impact["replan_count"] == 0:
            raise ValueError("The plan has no replan-eligible exception impacts.")
        with engine.connect() as conn:
            locked_tasks = cls._plan_fixed_tasks(conn, tenant_id, plan_id)
        return cls._save_preview_sync(
            tenant_id,
            baseline_plan_id=plan_id,
            locked_tasks_override=locked_tasks,
            operator_id=operator_id,
            operator_name=operator_name,
        )

    @staticmethod
    def _plan_fixed_tasks(conn, tenant_id: str, plan_id: int) -> list[LockedScheduleTask]:
        rows = conn.execute(
            text(
                """
                select tb.batch_id as production_batch_id, t.process_operation_id,
                       t.resource_id as machine_id, m.machine_code as resource_code,
                       t.planned_start, t.planned_end
                from xinlan_schedule_task t
                join xinlan_schedule_task_batch tb on tb.task_id = t.id and tb.is_primary = true
                join xinlan_machine m on m.id = t.resource_id
                where t.tenant_id = :tenant_id and t.plan_id = :plan_id
                  and (t.lock_state = 'LOCKED' or t.execution_status in ('RUNNING', 'DONE'))
                  and t.process_operation_id is not null and t.resource_id is not null
                order by t.planned_start, t.id
                """
            ),
            {"tenant_id": tenant_id, "plan_id": plan_id},
        ).mappings()
        return [LockedScheduleTask(**dict(row)) for row in rows]

    @classmethod
    async def list_plans(cls, tenant_id: str, page_no: int = 1, page_size: int = 20) -> dict[str, Any]:
        return await asyncio.to_thread(cls._list_plans_sync, tenant_id, page_no, page_size)

    @classmethod
    async def cancel_plan(
        cls,
        tenant_id: str,
        plan_id: int,
        reason: str = "未采用该排程草稿",
        operator_id: int = 0,
        operator_name: str = "开发用户",
    ) -> dict[str, Any] | None:
        return await asyncio.to_thread(
            cls._cancel_plan_sync, tenant_id, plan_id, reason, operator_id, operator_name
        )

    @classmethod
    def _cancel_plan_sync(
        cls, tenant_id: str, plan_id: int, reason: str, operator_id: int, operator_name: str
    ) -> dict[str, Any] | None:
        if tenant_id != DEFAULT_PREVIEW_TENANT_ID:
            raise ValueError("Only the mock tenant can cancel plans during development.")
        now = datetime.now(timezone.utc)
        with engine.begin() as conn:
            conn.execute(text("select pg_advisory_xact_lock(hashtext(:key))"), {"key": tenant_id})
            plan = conn.execute(
                text(
                    """
                    select status, is_active from xinlan_schedule_plan
                    where tenant_id = :tenant_id and id = :plan_id for update
                    """
                ),
                {"tenant_id": tenant_id, "plan_id": plan_id},
            ).mappings().one_or_none()
            if plan is None:
                return None
            if plan["is_active"] or plan["status"] not in {"DRAFT", "FEASIBLE"}:
                raise ValueError("Only an inactive draft plan can be cancelled.")
            conn.execute(
                text(
                    """
                    update xinlan_schedule_plan
                    set status = 'CANCELLED', updated_time = :now, updated_id = :operator_id,
                        version = version + 1
                    where tenant_id = :tenant_id and id = :plan_id
                    """
                ),
                {"tenant_id": tenant_id, "plan_id": plan_id, "now": now, "operator_id": operator_id},
            )
            cls._insert_plan_audit(
                conn, tenant_id, plan_id, "PLAN_CANCELLED", dict(plan),
                {"status": "CANCELLED", "is_active": False}, reason, now, operator_id, operator_name,
            )
        return cls._get_plan_detail_sync(tenant_id, plan_id)

    @classmethod
    async def activate_plan(
        cls,
        tenant_id: str,
        plan_id: int,
        reason: str = "重新启用历史确认方案",
        operator_id: int = 0,
        operator_name: str = "开发用户",
    ) -> dict[str, Any] | None:
        return await asyncio.to_thread(
            cls._activate_plan_sync, tenant_id, plan_id, reason, operator_id, operator_name
        )

    @classmethod
    def _activate_plan_sync(
        cls, tenant_id: str, plan_id: int, reason: str, operator_id: int, operator_name: str
    ) -> dict[str, Any] | None:
        if tenant_id != DEFAULT_PREVIEW_TENANT_ID:
            raise ValueError("Only the mock tenant can activate plans during development.")
        now = datetime.now(timezone.utc)
        with engine.begin() as conn:
            conn.execute(text("select pg_advisory_xact_lock(hashtext(:key))"), {"key": tenant_id})
            plan = conn.execute(
                text(
                    """
                    select status, is_active from xinlan_schedule_plan
                    where tenant_id = :tenant_id and id = :plan_id for update
                    """
                ),
                {"tenant_id": tenant_id, "plan_id": plan_id},
            ).mappings().one_or_none()
            if plan is None:
                return None
            if plan["status"] != "CONFIRMED":
                raise ValueError("Only a confirmed historical plan can be activated.")
            if plan["is_active"]:
                raise ValueError("The selected plan is already active.")
            previous_active_ids = [
                row.id
                for row in conn.execute(
                    text("select id from xinlan_schedule_plan where tenant_id = :tenant_id and is_active = true"),
                    {"tenant_id": tenant_id},
                )
            ]
            conn.execute(
                text("update xinlan_schedule_plan set is_active = false where tenant_id = :tenant_id"),
                {"tenant_id": tenant_id},
            )
            conn.execute(
                text(
                    """
                    update xinlan_schedule_plan
                    set is_active = true, updated_time = :now, updated_id = :operator_id,
                        version = version + 1
                    where tenant_id = :tenant_id and id = :plan_id
                    """
                ),
                {"tenant_id": tenant_id, "plan_id": plan_id, "now": now, "operator_id": operator_id},
            )
            cls._insert_plan_audit(
                conn, tenant_id, plan_id, "PLAN_REACTIVATED",
                {"previous_active_plan_ids": previous_active_ids},
                {"active_plan_id": plan_id}, reason, now, operator_id, operator_name,
            )
        return cls._get_plan_detail_sync(tenant_id, plan_id)

    @classmethod
    def _insert_plan_audit(
        cls, conn, tenant_id: str, plan_id: int, change_type: str,
        before: dict[str, Any], after: dict[str, Any], reason: str, now: datetime,
        operator_id: int, operator_name: str, task_id: int | None = None,
    ) -> None:
        audit_id = cls._next_id(conn, "xinlan_schedule_change_audit")
        conn.execute(
            text(
                """
                insert into xinlan_schedule_change_audit (
                    id, tenant_id, tenant_name, plan_id, task_id, change_type, before_json, after_json,
                    reason, operator_id, operator_name, request_id, created_time, created_id
                ) values (
                    :id, :tenant_id, :tenant_name, :plan_id, :task_id, :change_type,
                    cast(:before_json as jsonb), cast(:after_json as jsonb), :reason,
                    :operator_id, :operator_name, :request_id, :created_time, :created_id
                )
                """
            ),
            {
                "id": audit_id, "tenant_id": tenant_id, "tenant_name": cls.MOCK_TENANT_NAME,
                "plan_id": plan_id, "task_id": task_id, "change_type": change_type,
                "before_json": json.dumps(before, default=serialize_db_value),
                "after_json": json.dumps(after, default=serialize_db_value),
                "reason": reason.strip() or change_type, "operator_id": operator_id,
                "operator_name": operator_name,
                "request_id": f"MOCK-PLAN-ACTION-{now:%Y%m%d%H%M%S}-{audit_id % 100000:05d}",
                "created_time": now, "created_id": operator_id,
            },
        )

    @classmethod
    async def get_plan_detail(cls, tenant_id: str, plan_id: int) -> dict[str, Any] | None:
        return await asyncio.to_thread(cls._get_plan_detail_sync, tenant_id, plan_id)

    @classmethod
    async def export_plan(cls, tenant_id: str, plan_id: int) -> bytes | None:
        return await asyncio.to_thread(cls._export_plan_sync, tenant_id, plan_id)

    @classmethod
    def _export_plan_sync(cls, tenant_id: str, plan_id: int) -> bytes | None:
        detail = cls._get_plan_detail_sync(tenant_id, plan_id)
        if detail is None:
            return None
        return cls._build_plan_workbook(detail)

    @staticmethod
    def _build_plan_workbook(detail: dict[str, Any]) -> bytes:
        plan = detail["plan"]
        tasks = detail["tasks"]
        status_labels = {
            "DRAFT": "草稿",
            "CONFIRMED": "已确认",
            "CANCELLED": "已取消",
            "PLANNED": "待执行",
            "LOCKED": "已暂停",
            "RUNNING": "执行中",
            "PAUSED": "已暂停",
            "DONE": "已完成",
            "UNLOCKED": "未锁定",
            "STARTED": "已开工锁定",
        }
        workbook = Workbook()
        overview = workbook.active
        if overview is None:
            raise ValueError("Unable to create schedule plan workbook.")
        overview.title = "方案概览"
        overview.append(["字段", "内容"])
        overview_rows = [
            ("方案编号", plan.get("plan_no")),
            ("方案状态", status_labels.get(plan.get("status"), plan.get("status"))),
            ("求解状态", plan.get("solver_status")),
            ("当前方案", "是" if plan.get("is_active") else "否"),
            ("来源方案ID", plan.get("baseline_plan_id") or "初始方案"),
            ("排程策略", plan.get("strategy_code")),
            ("目标值", plan.get("objective_value")),
            ("最优界", plan.get("best_bound")),
            ("任务数", len(tasks)),
            ("求解开始时间", plan.get("started_at")),
            ("求解结束时间", plan.get("finished_at")),
            ("方案生成时间", plan.get("created_time")),
        ]
        for label, value in overview_rows:
            overview.append([label, value if value is not None else ""])

        task_sheet = workbook.create_sheet("排程任务")
        task_headers = [
            "序号",
            "任务编号",
            "生产批次",
            "工序编码",
            "工序名称",
            "设备编码",
            "资源类型",
            "计划数量",
            "单位",
            "完成数量",
            "时长（分钟）",
            "计划开始时间",
            "计划结束时间",
            "实际开始时间",
            "实际结束时间",
            "执行状态",
            "锁定状态",
        ]
        task_sheet.append(task_headers)
        for index, task in enumerate(tasks, 1):
            execution_status = task.get("execution_display_status") or task.get("execution_status")
            lock_state = task.get("lock_state")
            task_sheet.append(
                [
                    index,
                    task.get("task_no") or "",
                    task.get("batch_no") or "",
                    task.get("operation_code") or "",
                    task.get("operation_name") or "",
                    task.get("resource_code") or "",
                    task.get("resource_type") or "",
                    task.get("planned_quantity"),
                    task.get("quantity_unit") or "",
                    task.get("completed_quantity") or 0,
                    task.get("duration_minutes"),
                    task.get("planned_start") or "",
                    task.get("planned_end") or "",
                    task.get("actual_started_at") or "",
                    task.get("actual_finished_at") or "",
                    status_labels.get(execution_status, execution_status or ""),
                    status_labels.get(lock_state, lock_state or ""),
                ]
            )

        header_fill = PatternFill("solid", fgColor="2563EB")
        for worksheet in (overview, task_sheet):
            for cell in worksheet[1]:
                cell.fill = header_fill
                cell.font = Font(color="FFFFFF", bold=True)
                cell.alignment = Alignment(horizontal="center", vertical="center")
            worksheet.freeze_panes = "A2"
            worksheet.auto_filter.ref = worksheet.dimensions
            worksheet.row_dimensions[1].height = 24
            for row in worksheet.iter_rows(min_row=2):
                for cell in row:
                    cell.alignment = Alignment(vertical="top", wrap_text=True)

        overview.column_dimensions["A"].width = 20
        overview.column_dimensions["B"].width = 32
        task_widths = [8, 26, 20, 16, 18, 18, 14, 14, 10, 14, 14, 22, 22, 22, 22, 14, 14]
        for column_index, width in enumerate(task_widths, 1):
            task_sheet.column_dimensions[task_sheet.cell(1, column_index).column_letter].width = width

        buffer = io.BytesIO()
        workbook.save(buffer)
        return buffer.getvalue()

    @classmethod
    async def get_plan_audit(
        cls,
        tenant_id: str,
        plan_id: int,
        page_no: int = 1,
        page_size: int = 50,
        change_type: str | None = None,
        task_no: str | None = None,
        operator_name: str | None = None,
        occurred_from: datetime | None = None,
        occurred_to: datetime | None = None,
    ) -> dict[str, Any] | None:
        return await asyncio.to_thread(
            cls._get_plan_audit_sync,
            tenant_id,
            plan_id,
            page_no,
            page_size,
            change_type,
            task_no,
            operator_name,
            occurred_from,
            occurred_to,
        )

    @classmethod
    async def export_plan_audit(
        cls,
        tenant_id: str,
        plan_id: int,
        change_type: str | None = None,
        task_no: str | None = None,
        operator_name: str | None = None,
        occurred_from: datetime | None = None,
        occurred_to: datetime | None = None,
    ) -> bytes | None:
        return await asyncio.to_thread(
            cls._export_plan_audit_sync,
            tenant_id,
            plan_id,
            change_type,
            task_no,
            operator_name,
            occurred_from,
            occurred_to,
        )

    @classmethod
    def _export_plan_audit_sync(
        cls,
        tenant_id: str,
        plan_id: int,
        change_type: str | None,
        task_no: str | None,
        operator_name: str | None,
        occurred_from: datetime | None,
        occurred_to: datetime | None,
    ) -> bytes | None:
        first_page = cls._get_plan_audit_sync(
            tenant_id,
            plan_id,
            1,
            100,
            change_type,
            task_no,
            operator_name,
            occurred_from,
            occurred_to,
        )
        if first_page is None:
            return None
        items = list(first_page["items"])
        page_count = ceil(first_page["total"] / 100)
        for page_no in range(2, page_count + 1):
            page = cls._get_plan_audit_sync(
                tenant_id,
                plan_id,
                page_no,
                100,
                change_type,
                task_no,
                operator_name,
                occurred_from,
                occurred_to,
            )
            if page is not None:
                items.extend(page["items"])
        return cls._build_plan_audit_workbook(items)

    @staticmethod
    def _build_plan_audit_workbook(items: list[dict[str, Any]]) -> bytes:
        change_type_labels = {
            "PLAN_GENERATED": "草稿方案生成",
            "PLAN_REPLANNED": "异常重排生成",
            "PLAN_CONFIRMED": "方案确认",
            "PLAN_CANCELLED": "方案取消",
            "PLAN_REACTIVATED": "方案重新启用",
            "MANUAL_TASK_ADJUSTMENT": "任务人工调整",
            "TASK_LOCKED": "任务锁定",
            "TASK_UNLOCKED": "任务解锁",
            "TASK_STARTED": "任务开始",
            "TASK_PAUSED": "任务暂停",
            "TASK_COMPLETED": "任务完成",
            "EXCEPTION_REGISTERED": "异常登记",
            "EXCEPTION_RESOLVED": "异常处理",
        }
        headers = [
            "序号",
            "操作类型",
            "任务编号",
            "操作人ID",
            "操作人",
            "操作时间",
            "原因",
            "变更前",
            "变更后",
            "事件来源",
        ]
        workbook = Workbook()
        worksheet = workbook.active
        if worksheet is None:
            raise ValueError("Unable to create audit workbook.")
        worksheet.title = "操作审计"
        worksheet.append(headers)
        header_fill = PatternFill("solid", fgColor="2563EB")
        for cell in worksheet[1]:
            cell.fill = header_fill
            cell.font = Font(color="FFFFFF", bold=True)
            cell.alignment = Alignment(horizontal="center", vertical="center")

        for index, item in enumerate(items, 1):
            before_json = (
                json.dumps(item["before_json"], ensure_ascii=False, indent=2, default=serialize_db_value)
                if item.get("before_json") is not None
                else ""
            )
            after_json = (
                json.dumps(item["after_json"], ensure_ascii=False, indent=2, default=serialize_db_value)
                if item.get("after_json") is not None
                else ""
            )
            worksheet.append(
                [
                    index,
                    change_type_labels.get(item.get("change_type"), item.get("change_type") or ""),
                    item.get("task_no") or "方案级操作",
                    item.get("operator_id"),
                    item.get("operator_name") or "系统",
                    item.get("occurred_at") or "",
                    item.get("reason") or "",
                    before_json[:32767],
                    after_json[:32767],
                    "变更记录" if item.get("event_source") == "CHANGE" else "锁定记录",
                ]
            )

        widths = [8, 18, 26, 12, 16, 24, 32, 48, 48, 14]
        for column_index, width in enumerate(widths, 1):
            worksheet.column_dimensions[worksheet.cell(1, column_index).column_letter].width = width
        for row in worksheet.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
        worksheet.freeze_panes = "A2"
        worksheet.auto_filter.ref = f"A1:J{max(worksheet.max_row, 1)}"
        worksheet.row_dimensions[1].height = 24

        buffer = io.BytesIO()
        workbook.save(buffer)
        return buffer.getvalue()

    @classmethod
    def _get_plan_audit_sync(
        cls,
        tenant_id: str,
        plan_id: int,
        page_no: int,
        page_size: int,
        change_type: str | None,
        task_no: str | None,
        operator_name: str | None,
        occurred_from: datetime | None,
        occurred_to: datetime | None,
    ) -> dict[str, Any] | None:
        page_no = max(page_no, 1)
        page_size = min(max(page_size, 1), 100)
        offset = (page_no - 1) * page_size
        change_type = change_type.strip() if change_type and change_type.strip() else None
        task_no = task_no.strip() if task_no and task_no.strip() else None
        operator_name = operator_name.strip() if operator_name and operator_name.strip() else None
        if occurred_from is not None:
            occurred_from = XinlanScheduleSuggestionPreviewService._normalize_datetime(occurred_from)
        if occurred_to is not None:
            occurred_to = XinlanScheduleSuggestionPreviewService._normalize_datetime(occurred_to)
        if occurred_from is not None and occurred_to is not None and occurred_from > occurred_to:
            raise ValueError("Audit start time cannot be later than end time.")

        filters: list[str] = []
        params: dict[str, Any] = {
            "tenant_id": tenant_id,
            "plan_id": plan_id,
            "limit": page_size,
            "offset": offset,
        }
        if change_type is not None:
            filters.append("change_type = :change_type")
            params["change_type"] = change_type
        if task_no is not None:
            filters.append("task_no ilike :task_no")
            params["task_no"] = f"%{task_no}%"
        if operator_name is not None:
            filters.append("operator_name ilike :operator_name")
            params["operator_name"] = f"%{operator_name}%"
        if occurred_from is not None:
            filters.append("occurred_at >= :occurred_from")
            params["occurred_from"] = occurred_from
        if occurred_to is not None:
            filters.append("occurred_at <= :occurred_to")
            params["occurred_to"] = occurred_to
        where_clause = f"where {' and '.join(filters)}" if filters else ""

        with engine.connect() as conn:
            if conn.execute(
                text("select 1 from xinlan_schedule_plan where tenant_id = :tenant_id and id = :plan_id"),
                {"tenant_id": tenant_id, "plan_id": plan_id},
            ).scalar_one_or_none() is None:
                return None
            rows = conn.execute(
                text(
                    """
                    with audit_events as (
                        select a.id, 'CHANGE'::varchar as event_source, a.change_type,
                               a.task_id, t.task_no, a.before_json, a.after_json,
                               a.reason, a.operator_id, a.operator_name,
                               a.created_time as occurred_at
                        from xinlan_schedule_change_audit a
                        left join xinlan_schedule_task t on t.id = a.task_id
                        where a.tenant_id = :tenant_id and a.plan_id = :plan_id
                        union all
                        select e.id, 'LOCK'::varchar as event_source,
                               case when e.action_type = 'LOCK' then 'TASK_LOCKED' else 'TASK_UNLOCKED' end,
                               e.task_id, t.task_no, null::jsonb, e.scope_json,
                               e.reason, e.operator_id, e.operator_name, e.occurred_at
                        from xinlan_schedule_lock_event e
                        join xinlan_schedule_task t on t.id = e.task_id
                        where e.tenant_id = :tenant_id and t.plan_id = :plan_id
                    )
                    select *, count(*) over() as total_count
                    from audit_events
                    {where_clause}
                    order by occurred_at desc, id desc
                    limit :limit offset :offset
                    """
                    .format(where_clause=where_clause)
                ),
                params,
            ).mappings().all()
        total = int(rows[0]["total_count"]) if rows else 0
        items = []
        for row in rows:
            item = XinlanEntityService._serialize_row(row)
            item.pop("total_count", None)
            items.append(item)
        return {"plan_id": plan_id, "page_no": page_no, "page_size": page_size, "total": total, "items": items}

    @classmethod
    async def get_plan_comparison(cls, tenant_id: str, plan_id: int) -> dict[str, Any] | None:
        return await asyncio.to_thread(cls._get_plan_comparison_sync, tenant_id, plan_id)

    @classmethod
    def _get_plan_comparison_sync(cls, tenant_id: str, plan_id: int) -> dict[str, Any] | None:
        with engine.connect() as conn:
            plans = conn.execute(
                text(
                    """
                    select current.id as plan_id, current.plan_no, current.status,
                           baseline.id as baseline_plan_id, baseline.plan_no as baseline_plan_no,
                           baseline.status as baseline_status
                    from xinlan_schedule_plan current
                    left join xinlan_schedule_plan baseline
                      on baseline.id = current.baseline_plan_id and baseline.tenant_id = current.tenant_id
                    where current.tenant_id = :tenant_id and current.id = :plan_id
                    """
                ),
                {"tenant_id": tenant_id, "plan_id": plan_id},
            ).mappings().one_or_none()
            if plans is None:
                return None
            if plans["baseline_plan_id"] is None:
                raise ValueError("The selected plan has no baseline plan to compare.")
            rows = conn.execute(
                text(
                    """
                    with baseline_tasks as (
                        select t.id, tb.batch_id as production_batch_id, b.batch_no,
                               t.process_operation_id, o.operation_name,
                               t.resource_id, m.machine_code as resource_code,
                               t.planned_start, t.planned_end, sol.requested_due_at
                        from xinlan_schedule_task t
                        join xinlan_schedule_task_batch tb on tb.task_id = t.id and tb.is_primary = true
                        join xinlan_production_batch b on b.id = tb.batch_id
                        join xinlan_production_order po on po.id = b.production_order_id
                        join xinlan_sales_order_line sol on sol.id = po.sales_order_line_id
                        join xinlan_operation o on o.id = t.operation_id
                        left join xinlan_machine m on m.id = t.resource_id
                        where t.tenant_id = :tenant_id and t.plan_id = :baseline_plan_id
                    ), current_tasks as (
                        select t.id, tb.batch_id as production_batch_id, b.batch_no,
                               t.process_operation_id, o.operation_name,
                               t.resource_id, m.machine_code as resource_code,
                               t.planned_start, t.planned_end, sol.requested_due_at,
                               t.lock_state, t.execution_status
                        from xinlan_schedule_task t
                        join xinlan_schedule_task_batch tb on tb.task_id = t.id and tb.is_primary = true
                        join xinlan_production_batch b on b.id = tb.batch_id
                        join xinlan_production_order po on po.id = b.production_order_id
                        join xinlan_sales_order_line sol on sol.id = po.sales_order_line_id
                        join xinlan_operation o on o.id = t.operation_id
                        left join xinlan_machine m on m.id = t.resource_id
                        where t.tenant_id = :tenant_id and t.plan_id = :plan_id
                    )
                    select coalesce(c.production_batch_id, b.production_batch_id) as production_batch_id,
                           coalesce(c.batch_no, b.batch_no) as batch_no,
                           coalesce(c.process_operation_id, b.process_operation_id) as process_operation_id,
                           coalesce(c.operation_name, b.operation_name) as operation_name,
                           b.id as baseline_task_id, b.resource_id as baseline_resource_id,
                           b.resource_code as baseline_resource_code,
                           b.planned_start as baseline_start, b.planned_end as baseline_end,
                           c.id as current_task_id, c.resource_id as current_resource_id,
                           c.resource_code as current_resource_code,
                           c.planned_start as current_start, c.planned_end as current_end,
                           coalesce(c.requested_due_at, b.requested_due_at) as requested_due_at,
                           c.lock_state, c.execution_status
                    from baseline_tasks b
                    full outer join current_tasks c
                      on c.production_batch_id = b.production_batch_id
                     and c.process_operation_id = b.process_operation_id
                    order by coalesce(c.batch_no, b.batch_no), coalesce(c.planned_start, b.planned_start)
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "plan_id": plan_id,
                    "baseline_plan_id": plans["baseline_plan_id"],
                },
            ).mappings()
            items: list[dict[str, Any]] = []
            for row in rows:
                item = XinlanEntityService._serialize_row(row)
                if row["baseline_task_id"] is None:
                    change_type = "ADDED"
                elif row["current_task_id"] is None:
                    change_type = "REMOVED"
                elif (
                    row["baseline_resource_id"] != row["current_resource_id"]
                    or row["baseline_start"] != row["current_start"]
                    or row["baseline_end"] != row["current_end"]
                ):
                    change_type = "ADJUSTED"
                else:
                    change_type = "UNCHANGED"
                item["change_type"] = change_type
                item["is_fixed"] = row["lock_state"] == "LOCKED" or row["execution_status"] in {"RUNNING", "DONE"}
                due_at = row["requested_due_at"]
                baseline_delay = (
                    max(int((row["baseline_end"] - due_at).total_seconds() // 60), 0)
                    if row["baseline_end"] is not None and due_at is not None
                    else None
                )
                current_delay = (
                    max(int((row["current_end"] - due_at).total_seconds() // 60), 0)
                    if row["current_end"] is not None and due_at is not None
                    else None
                )
                item["baseline_delay_minutes"] = baseline_delay
                item["current_delay_minutes"] = current_delay
                item["delivery_change_minutes"] = (
                    current_delay - baseline_delay
                    if current_delay is not None and baseline_delay is not None
                    else None
                )
                items.append(item)
        counts = {change_type: sum(item["change_type"] == change_type for item in items) for change_type in ("ADDED", "REMOVED", "ADJUSTED", "UNCHANGED")}
        return {
            **XinlanEntityService._serialize_row(plans),
            "task_count": len(items),
            "changed_count": counts["ADDED"] + counts["REMOVED"] + counts["ADJUSTED"],
            "counts": counts,
            "items": items,
        }

    @classmethod
    async def get_impact_analysis(cls, tenant_id: str, plan_id: int) -> dict[str, Any] | None:
        return await asyncio.to_thread(cls._get_impact_analysis_sync, tenant_id, plan_id)

    @classmethod
    async def register_exception(
        cls,
        tenant_id: str,
        plan_id: int,
        task_id: int,
        exception_type: str,
        reason: str,
        occurred_at: datetime | None = None,
        expected_recover_at: datetime | None = None,
        severity: str = "MEDIUM",
        shortage_qty: Decimal | None = None,
        due_at: datetime | None = None,
        operator_id: int = 0,
        operator_name: str = "开发用户",
    ) -> dict[str, Any] | None:
        return await asyncio.to_thread(
            cls._register_exception_sync,
            tenant_id,
            plan_id,
            task_id,
            exception_type,
            reason,
            occurred_at,
            expected_recover_at,
            severity,
            shortage_qty,
            due_at,
            operator_id,
            operator_name,
        )

    @classmethod
    async def resolve_exception(
        cls,
        tenant_id: str,
        plan_id: int,
        task_id: int,
        exception_type: str,
        exception_id: int | None = None,
        due_at: datetime | None = None,
        operator_id: int = 0,
        operator_name: str = "开发用户",
    ) -> dict[str, Any] | None:
        return await asyncio.to_thread(
            cls._resolve_exception_sync,
            tenant_id,
            plan_id,
            task_id,
            exception_type,
            exception_id,
            due_at,
            operator_id,
            operator_name,
        )

    @classmethod
    def _resolve_exception_sync(
        cls,
        tenant_id: str,
        plan_id: int,
        task_id: int,
        exception_type: str,
        exception_id: int | None,
        due_at: datetime | None,
        operator_id: int,
        operator_name: str,
    ) -> dict[str, Any] | None:
        if tenant_id != DEFAULT_PREVIEW_TENANT_ID:
            raise ValueError("Only the mock tenant can update source-data exceptions during development.")
        if exception_type not in {"equipment_fault", "material_shortage", "delivery_risk"}:
            raise ValueError("Unsupported exception type.")

        now = datetime.now(timezone.utc)
        with engine.begin() as conn:
            conn.execute(text("select pg_advisory_xact_lock(hashtext(:key))"), {"key": tenant_id})
            task = cls._get_adjustable_task(conn, tenant_id, plan_id, task_id, for_update=True)
            if task is None:
                return None
            source_id = exception_id or task["sales_order_line_id"]
            if exception_type == "equipment_fault":
                if exception_id is None:
                    raise ValueError("Equipment fault ID is required.")
                result = conn.execute(
                    text(
                        """
                        update xinlan_equipment_fault
                        set status = 'RESTORED', actual_recover_at = greatest(:now, fault_at),
                            updated_time = :now, updated_id = 0, version = version + 1
                        where id = :exception_id and tenant_id = :tenant_id
                          and machine_id = :machine_id and status in ('REPORTED', 'ACCEPTED')
                        """
                    ),
                    {"exception_id": exception_id, "tenant_id": tenant_id, "machine_id": task["resource_id"], "now": now},
                )
            elif exception_type == "material_shortage":
                if exception_id is None:
                    raise ValueError("Purchase shortage ID is required.")
                result = conn.execute(
                    text(
                        """
                        update xinlan_purchase_requirement
                        set status = 'CLOSED', confirmed_at = :now, confirmed_by = 0,
                            updated_time = :now, updated_id = 0, version = version + 1
                        where id = :exception_id and tenant_id = :tenant_id and batch_id = :batch_id
                          and status not in ('CLOSED', 'CANCELLED')
                        """
                    ),
                    {"exception_id": exception_id, "tenant_id": tenant_id, "batch_id": task["batch_id"], "now": now},
                )
            else:
                if due_at is None:
                    raise ValueError("Confirmed due date is required.")
                confirmed_due_at = XinlanScheduleSuggestionPreviewService._normalize_datetime(due_at)
                if confirmed_due_at < task["planned_end"]:
                    raise ValueError("Confirmed due date cannot be earlier than the task's planned end time.")
                result = conn.execute(
                    text(
                        """
                        update xinlan_sales_order_line
                        set requested_due_at = :requested_due_at, planned_due_at = :requested_due_at,
                            updated_time = :now, updated_id = 0, version = version + 1
                        where id = :sales_order_line_id and tenant_id = :tenant_id
                        """
                    ),
                    {
                        "requested_due_at": confirmed_due_at, "now": now,
                        "sales_order_line_id": task["sales_order_line_id"], "tenant_id": tenant_id,
                    },
                )
            if result.rowcount != 1:
                raise ValueError("The exception is no longer active or does not match the selected task.")
            cls._insert_plan_audit(
                conn, tenant_id, plan_id, "EXCEPTION_RESOLVED",
                {"exception_type": exception_type, "source_id": source_id, "status": "ACTIVE"},
                {"exception_type": exception_type, "source_id": source_id, "status": "RESOLVED"},
                "异常已处理", now, operator_id, operator_name, task_id=task_id,
            )
        return cls._get_impact_analysis_sync(tenant_id, plan_id)

    @classmethod
    def _register_exception_sync(
        cls,
        tenant_id: str,
        plan_id: int,
        task_id: int,
        exception_type: str,
        reason: str,
        occurred_at: datetime | None,
        expected_recover_at: datetime | None,
        severity: str,
        shortage_qty: Decimal | None,
        due_at: datetime | None,
        operator_id: int,
        operator_name: str,
    ) -> dict[str, Any] | None:
        if tenant_id != DEFAULT_PREVIEW_TENANT_ID:
            raise ValueError("Only the mock tenant can register source-data exceptions during development.")
        if exception_type not in {"equipment_fault", "material_shortage", "delivery_risk"}:
            raise ValueError("Unsupported exception type.")
        if not reason.strip():
            raise ValueError("An exception reason is required.")

        now = datetime.now(timezone.utc)
        event_at = XinlanScheduleSuggestionPreviewService._normalize_datetime(occurred_at or now)
        with engine.begin() as conn:
            conn.execute(text("select pg_advisory_xact_lock(hashtext(:key))"), {"key": tenant_id})
            task = cls._get_adjustable_task(conn, tenant_id, plan_id, task_id, for_update=True)
            if task is None:
                return None
            source_id: int

            if exception_type == "equipment_fault":
                if task["resource_id"] is None:
                    raise ValueError("The selected task has no assigned machine.")
                recover_at = XinlanScheduleSuggestionPreviewService._normalize_datetime(
                    expected_recover_at or task["planned_end"]
                )
                if recover_at <= event_at:
                    raise ValueError("Expected recovery time must be later than the fault time.")
                fault_id = cls._next_id(conn, "xinlan_equipment_fault")
                source_id = fault_id
                conn.execute(
                    text(
                        """
                        insert into xinlan_equipment_fault (
                            id, tenant_id, tenant_name, fault_no, machine_id, fault_at,
                            expected_recover_at, severity, status, fault_description,
                            created_time, updated_time, created_id, updated_id, version
                        ) values (
                            :id, :tenant_id, :tenant_name, :fault_no, :machine_id, :fault_at,
                            :expected_recover_at, :severity, 'REPORTED', :fault_description,
                            :now, :now, 0, 0, 1
                        )
                        """
                    ),
                    {
                        "id": fault_id, "tenant_id": tenant_id, "tenant_name": cls.MOCK_TENANT_NAME,
                        "fault_no": f"MOCK-FAULT-{now:%Y%m%d%H%M%S}-{fault_id % 100000:05d}",
                        "machine_id": task["resource_id"], "fault_at": event_at,
                        "expected_recover_at": recover_at, "severity": severity,
                        "fault_description": reason.strip(), "now": now,
                    },
                )
            elif exception_type == "material_shortage":
                quantity = Decimal(shortage_qty or 0)
                if quantity <= 0:
                    raise ValueError("Shortage quantity must be greater than zero.")
                material_id = conn.execute(
                    text(
                        """
                        select id from xinlan_material
                        where tenant_id = :tenant_id and status = 'ACTIVE'
                        order by id limit 1
                        """
                    ),
                    {"tenant_id": tenant_id},
                ).scalar_one_or_none()
                if material_id is None:
                    raise ValueError("No active material is available for shortage registration.")
                requirement_id = cls._next_id(conn, "xinlan_purchase_requirement")
                source_id = requirement_id
                conn.execute(
                    text(
                        """
                        insert into xinlan_purchase_requirement (
                            id, tenant_id, tenant_name, requirement_no, material_id, batch_id,
                            gross_required_qty, available_qty, shortage_qty, suggested_purchase_qty,
                            required_at, status, created_time, updated_time, created_id, updated_id, version
                        ) values (
                            :id, :tenant_id, :tenant_name, :requirement_no, :material_id, :batch_id,
                            :shortage_qty, 0, :shortage_qty, :shortage_qty,
                            :required_at, 'OPEN', :now, :now, 0, 0, 1
                        )
                        """
                    ),
                    {
                        "id": requirement_id, "tenant_id": tenant_id, "tenant_name": cls.MOCK_TENANT_NAME,
                        "requirement_no": f"MOCK-SHORT-{now:%Y%m%d%H%M%S}-{requirement_id % 100000:05d}",
                        "material_id": material_id, "batch_id": task["batch_id"], "shortage_qty": quantity,
                        "required_at": event_at, "now": now,
                    },
                )
            else:
                source_id = task["sales_order_line_id"]
                risk_due_at = XinlanScheduleSuggestionPreviewService._normalize_datetime(due_at or task["planned_start"])
                if risk_due_at >= task["planned_end"]:
                    raise ValueError("Risk due date must be earlier than the task's planned end time.")
                conn.execute(
                    text(
                        """
                        update xinlan_sales_order_line
                        set requested_due_at = :requested_due_at, updated_time = :updated_time,
                            updated_id = 0, version = version + 1
                        where tenant_id = :tenant_id and id = :sales_order_line_id
                        """
                    ),
                    {
                        "requested_due_at": risk_due_at, "updated_time": now,
                        "tenant_id": tenant_id, "sales_order_line_id": task["sales_order_line_id"],
                    },
                )
            cls._insert_plan_audit(
                conn, tenant_id, plan_id, "EXCEPTION_REGISTERED", {},
                {"exception_type": exception_type, "source_id": source_id, "occurred_at": event_at},
                reason, now, operator_id, operator_name, task_id=task_id,
            )
        return cls._get_impact_analysis_sync(tenant_id, plan_id)

    @classmethod
    def _get_impact_analysis_sync(cls, tenant_id: str, plan_id: int) -> dict[str, Any] | None:
        with engine.connect() as conn:
            plan_exists = conn.execute(
                text("select 1 from xinlan_schedule_plan where tenant_id = :tenant_id and id = :plan_id"),
                {"tenant_id": tenant_id, "plan_id": plan_id},
            ).scalar_one_or_none()
            if plan_exists is None:
                return None
            tasks = conn.execute(
                text(
                    """
                    select t.id, t.task_no, b.batch_no, o.operation_name, m.machine_code,
                           t.planned_start, t.planned_end, t.execution_status, t.lock_state,
                           sol.requested_due_at,
                           (
                               select f.id from xinlan_equipment_fault f
                               where f.tenant_id = t.tenant_id and f.machine_id = t.resource_id
                                 and f.status in ('REPORTED', 'ACCEPTED')
                                 and f.fault_at < t.planned_end
                                 and coalesce(f.actual_recover_at, f.expected_recover_at, t.planned_end) > t.planned_start
                               order by f.fault_at desc, f.id desc limit 1
                           ) as equipment_fault_id,
                           (
                               select pr.id from xinlan_purchase_requirement pr
                               where pr.tenant_id = t.tenant_id and pr.batch_id = tb.batch_id
                                 and pr.shortage_qty > 0 and pr.status not in ('CLOSED', 'CANCELLED')
                               order by pr.required_at desc, pr.id desc limit 1
                           ) as purchase_requirement_id
                    from xinlan_schedule_task t
                    join xinlan_schedule_task_batch tb on tb.task_id = t.id and tb.is_primary = true
                    join xinlan_production_batch b on b.id = tb.batch_id
                    join xinlan_production_order po on po.id = b.production_order_id
                    join xinlan_sales_order_line sol on sol.id = po.sales_order_line_id
                    join xinlan_operation o on o.id = t.operation_id
                    left join xinlan_machine m on m.id = t.resource_id
                    where t.tenant_id = :tenant_id and t.plan_id = :plan_id
                    order by t.planned_start, t.id
                    """
                ),
                {"tenant_id": tenant_id, "plan_id": plan_id},
            ).mappings()
            impacts: list[dict[str, Any]] = []
            for task in tasks:
                impact_types: list[tuple[str, str, str, str, int | None]] = []
                if task["equipment_fault_id"] is not None:
                    impact_types.append(("设备故障", "高", "设备故障与计划任务时间重叠", "equipment_fault", task["equipment_fault_id"]))
                if task["purchase_requirement_id"] is not None:
                    impact_types.append(("物料短缺", "高", "该生产批次存在未关闭的采购缺口", "material_shortage", task["purchase_requirement_id"]))
                if task["requested_due_at"] and task["planned_end"] > task["requested_due_at"]:
                    impact_types.append(("交期风险", "中", "计划结束时间晚于订单要求交期", "delivery_risk", None))
                for impact_type, severity, message, source_type, exception_id in impact_types:
                    fixed = task["lock_state"] == "LOCKED" or task["execution_status"] in {"RUNNING", "DONE"}
                    impacts.append(
                        {
                            "task_id": task["id"],
                            "task_no": task["task_no"],
                            "batch_no": task["batch_no"],
                            "operation_name": task["operation_name"],
                            "machine_code": task["machine_code"],
                            "planned_end": serialize_db_value(task["planned_end"]),
                            "impact_type": impact_type,
                            "source_type": source_type,
                            "exception_id": exception_id,
                            "severity": severity,
                            "message": message,
                            "recommendation": "需人工处理" if fixed else "可重新求解",
                        }
                    )
        return {
            "plan_id": plan_id,
            "impact_count": len(impacts),
            "replan_count": sum(item["recommendation"] == "可重新求解" for item in impacts),
            "manual_count": sum(item["recommendation"] == "需人工处理" for item in impacts),
            "impacts": impacts,
        }

    @classmethod
    def _save_preview_sync(
        cls,
        tenant_id: str,
        baseline_plan_id: int | None = None,
        locked_tasks_override: list[LockedScheduleTask] | None = None,
        operator_id: int = 0,
        operator_name: str = "开发用户",
    ) -> dict[str, Any]:
        if tenant_id != DEFAULT_PREVIEW_TENANT_ID:
            raise ValueError("Only the mock tenant can persist plans during development.")

        preview = XinlanScheduleSuggestionPreviewService._get_preview_sync(
            tenant_id,
            locked_tasks_override=locked_tasks_override,
        )
        if not preview["can_schedule"] or not preview["tasks"]:
            raise ValueError("Scheduling input is not ready; no plan was saved.")

        algorithm_config = preview.get("algorithm_config")
        if algorithm_config is None:
            algorithm_config = XinlanAlgorithmConfigService._get_active_config_sync(tenant_id)
            preview["algorithm_config"] = algorithm_config

        now = datetime.now(timezone.utc)
        with engine.begin() as conn:
            conn.execute(text("select pg_advisory_xact_lock(hashtext(:key))"), {"key": tenant_id})
            config_version_id = cls._get_or_create_config_version(
                conn, tenant_id, now, preview["algorithm_config"]
            )
            snapshot_id = cls._next_id(conn, "xinlan_schedule_snapshot")
            plan_id = cls._next_id(conn, "xinlan_schedule_plan")
            plan_no = f"MOCK-PLAN-{now:%Y%m%d%H%M%S}-{plan_id % 100000:05d}"
            snapshot_payload = {
                "tenant_id": tenant_id,
                "created_at": now.isoformat(),
                "input_summary": preview["diagnostics"]["summary"],
                "solver": preview["solver"],
                "algorithm_config": preview["algorithm_config"],
                "tasks": preview["tasks"],
            }
            snapshot_json = json.dumps(snapshot_payload, default=serialize_db_value, sort_keys=True)
            payload_hash = hashlib.sha256(snapshot_json.encode("utf-8")).hexdigest()

            conn.execute(
                text(
                    """
                    insert into xinlan_schedule_snapshot (
                        id, tenant_id, tenant_name, snapshot_uuid, config_version_id,
                        as_of_time, source_watermarks, snapshot_payload, payload_hash, status, created_id
                    ) values (
                        :id, :tenant_id, :tenant_name, :snapshot_uuid, :config_version_id,
                        :as_of_time, cast(:source_watermarks as jsonb), cast(:snapshot_payload as jsonb),
                        :payload_hash, 'VALID', 0
                    )
                    """
                ),
                {
                    "id": snapshot_id,
                    "tenant_id": tenant_id,
                    "tenant_name": cls.MOCK_TENANT_NAME,
                    "snapshot_uuid": uuid4(),
                    "config_version_id": config_version_id,
                    "as_of_time": now,
                    "source_watermarks": json.dumps(preview["diagnostics"]["summary"]),
                    "snapshot_payload": snapshot_json,
                    "payload_hash": payload_hash,
                },
            )
            conn.execute(
                text(
                    """
                    insert into xinlan_schedule_plan (
                        id, tenant_id, tenant_name, plan_no, snapshot_id, strategy_code, status,
                        solver_status, objective_value, best_bound, random_seed,
                        solver_time_limit_seconds, started_at, finished_at, is_active,
                        baseline_plan_id, created_id, updated_id
                    ) values (
                        :id, :tenant_id, :tenant_name, :plan_no, :snapshot_id, 'CP_SAT_MOCK', 'DRAFT',
                        :solver_status, :objective_value, :best_bound, :random_seed,
                        :solver_time_limit_seconds, :started_at, :finished_at, false, :baseline_plan_id, 0, 0
                    )
                    """
                ),
                {
                    "id": plan_id,
                    "tenant_id": tenant_id,
                    "tenant_name": cls.MOCK_TENANT_NAME,
                    "plan_no": plan_no,
                    "snapshot_id": snapshot_id,
                    "solver_status": preview["solver_status"],
                    "objective_value": preview["objective_value"],
                    "best_bound": preview.get("best_bound", preview["objective_value"]),
                    "random_seed": preview["algorithm_config"]["values"]["random_seed"],
                    "solver_time_limit_seconds": preview["algorithm_config"]["values"]["solver_time_limit_seconds"],
                    "started_at": now,
                    "finished_at": now + timedelta(seconds=preview.get("wall_time_seconds", 0)),
                    "baseline_plan_id": baseline_plan_id,
                },
            )
            cls._insert_tasks(conn, tenant_id, plan_id, plan_no, preview["tasks"])
            cls._insert_metrics(conn, tenant_id, plan_id, preview)
            change_type = "PLAN_REPLANNED" if baseline_plan_id is not None else "PLAN_GENERATED"
            cls._insert_plan_audit(
                conn,
                tenant_id,
                plan_id,
                change_type,
                {"baseline_plan_id": baseline_plan_id} if baseline_plan_id is not None else {},
                {
                    "plan_no": plan_no,
                    "status": "DRAFT",
                    "solver_status": preview["solver_status"],
                    "task_count": len(preview["tasks"]),
                    "baseline_plan_id": baseline_plan_id,
                },
                "异常影响重排生成新草稿" if baseline_plan_id is not None else "生成排程草稿",
                now,
                operator_id,
                operator_name,
            )

        return cls._get_plan_detail_sync(tenant_id, plan_id) or {}

    @classmethod
    def _get_or_create_config_version(
        cls, conn, tenant_id: str, now: datetime, config: dict[str, Any]
    ) -> int:
        existing = conn.execute(
            text(
                """
                select id from xinlan_algorithm_config_version
                where tenant_id = :tenant_id and config_version = :config_version
                """
            ),
            {"tenant_id": tenant_id, "config_version": config["config_version"]},
        ).scalar_one_or_none()
        if existing is not None:
            return int(existing)

        config_id = cls._next_id(conn, "xinlan_algorithm_config_version")
        conn.execute(
            text(
                """
                insert into xinlan_algorithm_config_version (
                    id, tenant_id, tenant_name, config_version, config_name, config_json,
                    status, effective_at, description, created_id, updated_id
                ) values (
                    :id, :tenant_id, :tenant_name, :config_version, :config_name,
                    cast(:config_json as jsonb), 'APPROVED', :effective_at,
                    '用于模拟数据开发的只读排程参数版本', 0, 0
                )
                """
            ),
            {
                "id": config_id,
                "tenant_id": tenant_id,
                "tenant_name": cls.MOCK_TENANT_NAME,
                "config_version": config["config_version"],
                "config_name": config["config_name"],
                "config_json": json.dumps(config["values"]),
                "effective_at": now,
            },
        )
        return config_id

    @classmethod
    def _insert_tasks(cls, conn, tenant_id: str, plan_id: int, plan_no: str, tasks: list[dict[str, Any]]) -> None:
        task_id = cls._next_id(conn, "xinlan_schedule_task")
        task_batch_id = cls._next_id(conn, "xinlan_schedule_task_batch")
        for index, task in enumerate(tasks, start=1):
            stored_task_id = task_id + index - 1
            conn.execute(
                text(
                    """
                    insert into xinlan_schedule_task (
                        id, tenant_id, tenant_name, task_no, plan_id, operation_id,
                        process_operation_id, task_type, planned_quantity, quantity_unit,
                        resource_type, resource_id, planned_start, planned_end, duration_minutes,
                        execution_status, lock_state, created_id, updated_id
                    ) values (
                        :id, :tenant_id, :tenant_name, :task_no, :plan_id, :operation_id,
                        :process_operation_id, 'NORMAL', :planned_quantity, :quantity_unit,
                        :resource_type, :resource_id, :planned_start, :planned_end, :duration_minutes,
                        :execution_status, :lock_state, 0, 0
                    )
                    """
                ),
                {
                    "id": stored_task_id,
                    "tenant_id": tenant_id,
                    "tenant_name": cls.MOCK_TENANT_NAME,
                    "task_no": f"{plan_no}-{index:03d}",
                    "plan_id": plan_id,
                    "operation_id": task["operation_id"],
                    "process_operation_id": task["process_operation_id"],
                    "planned_quantity": task["planned_quantity"],
                    "quantity_unit": task["quantity_unit"],
                    "resource_type": task["resource_type"],
                    "resource_id": task["machine_id"],
                    "planned_start": task["planned_start"],
                    "planned_end": task["planned_end"],
                    "duration_minutes": task["duration_minutes"],
                    "execution_status": "LOCKED" if task.get("lock_state") == "LOCKED" else "PLANNED",
                    "lock_state": task.get("lock_state", "UNLOCKED"),
                },
            )
            conn.execute(
                text(
                    """
                    insert into xinlan_schedule_task_batch (
                        id, tenant_id, tenant_name, task_id, batch_id, assigned_quantity, is_primary, created_id
                    ) values (
                        :id, :tenant_id, :tenant_name, :task_id, :batch_id, :assigned_quantity, true, 0
                    )
                    """
                ),
                {
                    "id": task_batch_id + index - 1,
                    "tenant_id": tenant_id,
                    "tenant_name": cls.MOCK_TENANT_NAME,
                    "task_id": stored_task_id,
                    "batch_id": task["production_batch_id"],
                    "assigned_quantity": task["planned_quantity"],
                },
            )

    @classmethod
    def _insert_metrics(cls, conn, tenant_id: str, plan_id: int, preview: dict[str, Any]) -> None:
        metric_id = cls._next_id(conn, "xinlan_schedule_plan_metric")
        values = (
            ("TASK_COUNT", preview["task_count"], "task"),
            ("OBJECTIVE_VALUE", preview["objective_value"] or 0, "score"),
            ("SOLVER_TIME", preview.get("wall_time_seconds", 0), "second"),
        )
        for index, (metric_code, metric_value, unit) in enumerate(values):
            conn.execute(
                text(
                    """
                    insert into xinlan_schedule_plan_metric (
                        id, tenant_id, tenant_name, plan_id, metric_code, metric_value, unit, created_id
                    ) values (:id, :tenant_id, :tenant_name, :plan_id, :metric_code, :metric_value, :unit, 0)
                    """
                ),
                {
                    "id": metric_id + index,
                    "tenant_id": tenant_id,
                    "tenant_name": cls.MOCK_TENANT_NAME,
                    "plan_id": plan_id,
                    "metric_code": metric_code,
                    "metric_value": metric_value,
                    "unit": unit,
                },
            )

    @classmethod
    async def confirm_plan(
        cls,
        tenant_id: str,
        plan_id: int,
        operator_id: int = 0,
        operator_name: str = "开发用户",
    ) -> dict[str, Any] | None:
        return await asyncio.to_thread(
            cls._confirm_plan_sync,
            tenant_id,
            plan_id,
            operator_id,
            operator_name,
        )

    @classmethod
    def _confirm_plan_sync(
        cls,
        tenant_id: str,
        plan_id: int,
        operator_id: int,
        operator_name: str,
    ) -> dict[str, Any] | None:
        if tenant_id != DEFAULT_PREVIEW_TENANT_ID:
            raise ValueError("Only the mock tenant can confirm plans during development.")
        now = datetime.now(timezone.utc)
        with engine.begin() as conn:
            conn.execute(text("select pg_advisory_xact_lock(hashtext(:key))"), {"key": tenant_id})
            current = conn.execute(
                text(
                    """
                    select status, solver_status
                    from xinlan_schedule_plan
                    where tenant_id = :tenant_id and id = :plan_id
                    for update
                    """
                ),
                {"tenant_id": tenant_id, "plan_id": plan_id},
            ).mappings().one_or_none()
            if current is None:
                return None
            if current["status"] not in {"DRAFT", "FEASIBLE", "CONFIRMED"}:
                raise ValueError(f"Plan cannot be confirmed from status {current['status']}.")
            if current["solver_status"] not in {"OPTIMAL", "FEASIBLE"}:
                raise ValueError("Only an optimal or feasible plan can be confirmed.")
            previous_active_ids = [
                row.id
                for row in conn.execute(
                    text("select id from xinlan_schedule_plan where tenant_id = :tenant_id and is_active = true"),
                    {"tenant_id": tenant_id},
                )
            ]
            conn.execute(
                text("update xinlan_schedule_plan set is_active = false where tenant_id = :tenant_id"),
                {"tenant_id": tenant_id},
            )
            conn.execute(
                text(
                    """
                    update xinlan_schedule_plan
                    set status = 'CONFIRMED', is_active = true,
                        confirmed_by = :operator_id, confirmed_at = :confirmed_at,
                        updated_time = :updated_time, updated_id = :operator_id,
                        version = version + 1
                    where tenant_id = :tenant_id and id = :plan_id
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "plan_id": plan_id,
                    "operator_id": operator_id,
                    "confirmed_at": now,
                    "updated_time": now,
                },
            )
            cls._insert_plan_audit(
                conn, tenant_id, plan_id, "PLAN_CONFIRMED", dict(current),
                {"status": "CONFIRMED", "is_active": True, "previous_active_plan_ids": previous_active_ids},
                "确认排程方案", now, operator_id, operator_name,
            )
        return cls._get_plan_detail_sync(tenant_id, plan_id)

    @classmethod
    async def set_task_lock(
        cls,
        tenant_id: str,
        plan_id: int,
        task_id: int,
        locked: bool,
        reason: str = "人工锁定排程任务",
        operator_id: int = 0,
        operator_name: str = "开发用户",
    ) -> dict[str, Any] | None:
        return await asyncio.to_thread(
            cls._set_task_lock_sync,
            tenant_id,
            plan_id,
            task_id,
            locked,
            reason,
            operator_id,
            operator_name,
        )

    @classmethod
    def _set_task_lock_sync(
        cls,
        tenant_id: str,
        plan_id: int,
        task_id: int,
        locked: bool,
        reason: str,
        operator_id: int,
        operator_name: str,
    ) -> dict[str, Any] | None:
        if tenant_id != DEFAULT_PREVIEW_TENANT_ID:
            raise ValueError("Only the mock tenant can lock tasks during development.")
        now = datetime.now(timezone.utc)
        action_type = "LOCK" if locked else "UNLOCK"
        with engine.begin() as conn:
            conn.execute(text("select pg_advisory_xact_lock(hashtext(:key))"), {"key": tenant_id})
            task = conn.execute(
                text(
                    """
                    select t.id, t.task_no, t.lock_state, t.execution_status,
                           p.status as plan_status, tb.batch_id
                    from xinlan_schedule_task t
                    join xinlan_schedule_plan p on p.id = t.plan_id
                    left join xinlan_schedule_task_batch tb on tb.task_id = t.id and tb.is_primary = true
                    where t.tenant_id = :tenant_id and t.plan_id = :plan_id and t.id = :task_id
                    for update of t
                    """
                ),
                {"tenant_id": tenant_id, "plan_id": plan_id, "task_id": task_id},
            ).mappings().one_or_none()
            if task is None:
                return None
            if task["plan_status"] not in {"DRAFT", "CONFIRMED"}:
                raise ValueError("Only draft or confirmed plans can change task locks.")
            if not locked and task["execution_status"] in {"RUNNING", "PAUSED", "DONE"}:
                raise ValueError("A running or completed task cannot be unlocked.")
            conn.execute(
                text(
                    """
                    update xinlan_schedule_task
                    set lock_state = :lock_state, execution_status = :execution_status,
                        updated_time = :updated_time, updated_id = :operator_id,
                        version = version + 1
                    where tenant_id = :tenant_id and id = :task_id and plan_id = :plan_id
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "plan_id": plan_id,
                    "task_id": task_id,
                    "lock_state": "LOCKED" if locked else "UNLOCKED",
                    "execution_status": "LOCKED" if locked else "PLANNED",
                    "updated_time": now,
                    "operator_id": operator_id,
                },
            )
            event_id = cls._next_id(conn, "xinlan_schedule_lock_event")
            conn.execute(
                text(
                    """
                    insert into xinlan_schedule_lock_event (
                        id, tenant_id, tenant_name, lock_event_no, batch_id, task_id,
                        trigger_source, action_type, reason, operator_id, operator_name,
                        occurred_at, scope_json, created_id
                    ) values (
                        :id, :tenant_id, :tenant_name, :lock_event_no, :batch_id, :task_id,
                        'MANUAL', :action_type, :reason, :operator_id, :operator_name,
                        :occurred_at, cast(:scope_json as jsonb), :operator_id
                    )
                    """
                ),
                {
                    "id": event_id,
                    "tenant_id": tenant_id,
                    "tenant_name": cls.MOCK_TENANT_NAME,
                    "lock_event_no": f"MOCK-LOCK-{now:%Y%m%d%H%M%S}-{event_id % 100000:05d}",
                    "batch_id": task["batch_id"],
                    "task_id": task_id,
                    "action_type": action_type,
                    "reason": reason.strip() or "人工锁定排程任务",
                    "operator_id": operator_id,
                    "operator_name": operator_name,
                    "occurred_at": now,
                    "scope_json": json.dumps({"plan_id": plan_id, "task_no": task["task_no"]}),
                },
            )
        return cls._get_plan_detail_sync(tenant_id, plan_id)

    @classmethod
    async def record_task_execution(
        cls,
        tenant_id: str,
        plan_id: int,
        task_id: int,
        action: str,
        good_qty: Decimal | None = None,
        operator_id: int = 0,
        operator_name: str = "开发用户",
    ) -> dict[str, Any] | None:
        return await asyncio.to_thread(
            cls._record_task_execution_sync,
            tenant_id,
            plan_id,
            task_id,
            action,
            good_qty,
            operator_id,
            operator_name,
        )

    @classmethod
    def _record_task_execution_sync(
        cls,
        tenant_id: str,
        plan_id: int,
        task_id: int,
        action: str,
        good_qty: Decimal | None,
        operator_id: int,
        operator_name: str,
    ) -> dict[str, Any] | None:
        if tenant_id != DEFAULT_PREVIEW_TENANT_ID:
            raise ValueError("Only the mock tenant can record execution feedback during development.")
        transitions = {
            "start": ({"PLANNED", "LOCKED"}, "RUNNING", "START"),
            "pause": ({"RUNNING"}, "LOCKED", "PROGRESS"),
            "complete": ({"RUNNING", "LOCKED"}, "DONE", "COMPLETE"),
        }
        if action not in transitions:
            raise ValueError("Unsupported task execution action.")
        allowed_states, execution_status, report_type = transitions[action]
        if action == "complete" and (good_qty is None or good_qty <= 0):
            raise ValueError("A positive completed quantity is required when completing a task.")

        now = datetime.now(timezone.utc)
        with engine.begin() as conn:
            conn.execute(text("select pg_advisory_xact_lock(hashtext(:key))"), {"key": tenant_id})
            task = conn.execute(
                text(
                    """
                    select t.id, t.execution_status, t.planned_quantity, t.quantity_unit, t.resource_id,
                           p.status as plan_status, tb.batch_id,
                           (
                               select report_type from xinlan_production_report
                               where task_id = t.id and is_valid = true
                               order by reported_at desc, id desc
                               limit 1
                           ) as latest_report_type
                    from xinlan_schedule_task t
                    join xinlan_schedule_plan p on p.id = t.plan_id
                    join xinlan_schedule_task_batch tb on tb.task_id = t.id and tb.is_primary = true
                    where t.tenant_id = :tenant_id and t.plan_id = :plan_id and t.id = :task_id
                    for update of t
                    """
                ),
                {"tenant_id": tenant_id, "plan_id": plan_id, "task_id": task_id},
            ).mappings().one_or_none()
            if task is None:
                return None
            if task["plan_status"] != "CONFIRMED":
                raise ValueError("Only tasks in a confirmed plan can report execution feedback.")
            if task["execution_status"] not in allowed_states:
                raise ValueError(
                    f"Task action {action} is not allowed from status {task['execution_status']}."
                )
            if action == "complete" and task["execution_status"] == "LOCKED" and task["latest_report_type"] != "PROGRESS":
                raise ValueError("A locked task must be started before it can be completed.")
            completed_qty = good_qty or Decimal("0")
            if completed_qty > task["planned_quantity"]:
                raise ValueError("Completed quantity cannot exceed the planned quantity.")

            conn.execute(
                text(
                    """
                    update xinlan_schedule_task
                    set execution_status = :execution_status, lock_state = 'LOCKED',
                        updated_time = :updated_time, updated_id = :operator_id, version = version + 1
                    where tenant_id = :tenant_id and id = :task_id
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "task_id": task_id,
                    "execution_status": execution_status,
                    "updated_time": now,
                    "operator_id": operator_id,
                },
            )
            report_id = cls._next_id(conn, "xinlan_production_report")
            conn.execute(
                text(
                    """
                    insert into xinlan_production_report (
                        id, tenant_id, tenant_name, report_no, task_id, batch_id, machine_id,
                        report_type, reported_at, good_qty, scrap_qty, quantity_unit, is_valid,
                        source_system, source_version, created_id
                    ) values (
                        :id, :tenant_id, :tenant_name, :report_no, :task_id, :batch_id, :machine_id,
                        :report_type, :reported_at, :good_qty, 0, :quantity_unit, true,
                        'XINLAN_SCHEDULE_UI', 'mock-v1', :created_id
                    )
                    """
                ),
                {
                    "id": report_id,
                    "tenant_id": tenant_id,
                    "tenant_name": cls.MOCK_TENANT_NAME,
                    "report_no": f"MOCK-REPORT-{now:%Y%m%d%H%M%S}-{report_id % 100000:05d}",
                    "task_id": task_id,
                    "batch_id": task["batch_id"],
                    "machine_id": task["resource_id"],
                    "report_type": report_type,
                    "reported_at": now,
                    "good_qty": completed_qty,
                    "quantity_unit": task["quantity_unit"],
                    "created_id": operator_id,
                },
            )
            if action == "start":
                conn.execute(
                    text(
                        """
                        update xinlan_production_batch
                        set actual_started_at = coalesce(actual_started_at, :occurred_at),
                            updated_time = :occurred_at, updated_id = :operator_id, version = version + 1
                        where tenant_id = :tenant_id and id = :batch_id
                        """
                    ),
                    {"tenant_id": tenant_id, "batch_id": task["batch_id"], "occurred_at": now, "operator_id": operator_id},
                )
            if action == "complete":
                remaining = conn.execute(
                    text(
                        """
                        select count(*) from xinlan_schedule_task t
                        join xinlan_schedule_task_batch tb on tb.task_id = t.id and tb.is_primary = true
                        where t.tenant_id = :tenant_id and t.plan_id = :plan_id and tb.batch_id = :batch_id
                          and t.execution_status <> 'DONE'
                        """
                    ),
                    {"tenant_id": tenant_id, "plan_id": plan_id, "batch_id": task["batch_id"]},
                ).scalar_one()
                if remaining == 0:
                    conn.execute(
                        text(
                            """
                            update xinlan_production_batch
                            set actual_finished_at = :occurred_at, updated_time = :occurred_at,
                                updated_id = :operator_id, version = version + 1
                            where tenant_id = :tenant_id and id = :batch_id
                            """
                        ),
                        {"tenant_id": tenant_id, "batch_id": task["batch_id"], "occurred_at": now, "operator_id": operator_id},
                    )
            audit_types = {
                "start": ("TASK_STARTED", "任务开始执行"),
                "pause": ("TASK_PAUSED", "任务暂停执行"),
                "complete": ("TASK_COMPLETED", "任务完成执行"),
            }
            audit_type, audit_reason = audit_types[action]
            cls._insert_plan_audit(
                conn,
                tenant_id,
                plan_id,
                audit_type,
                {
                    "execution_status": task["execution_status"],
                    "latest_report_type": task["latest_report_type"],
                },
                {
                    "execution_status": execution_status,
                    "report_type": report_type,
                    "good_qty": completed_qty,
                },
                audit_reason,
                now,
                operator_id,
                operator_name,
                task_id=task_id,
            )
        return cls._get_plan_detail_sync(tenant_id, plan_id)

    @classmethod
    async def get_task_adjustment_options(
        cls, tenant_id: str, plan_id: int, task_id: int
    ) -> dict[str, Any] | None:
        return await asyncio.to_thread(cls._get_task_adjustment_options_sync, tenant_id, plan_id, task_id)

    @classmethod
    def _get_task_adjustment_options_sync(
        cls, tenant_id: str, plan_id: int, task_id: int
    ) -> dict[str, Any] | None:
        with engine.connect() as conn:
            task = cls._get_adjustable_task(conn, tenant_id, plan_id, task_id)
            if task is None:
                return None
            machines = conn.execute(
                text(
                    """
                    select distinct m.id, m.machine_code, m.machine_name
                    from xinlan_product_resource_mapping prm
                    join xinlan_machine m
                      on m.tenant_id = prm.tenant_id
                     and m.machine_code = prm.resource_code
                     and m.status = 'AVAILABLE'
                    where prm.tenant_id = :tenant_id
                      and prm.product_id = :product_id
                      and prm.operation_id = :operation_id
                      and prm.resource_type = 'MACHINE'
                      and prm.status = 'ACTIVE'
                      and prm.effective_from <= :at_time
                      and (prm.effective_to is null or prm.effective_to > :at_time)
                      and (m.batch_capacity is null or m.batch_capacity >= :planned_quantity)
                    order by m.machine_code
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "product_id": task["product_id"],
                    "operation_id": task["operation_id"],
                    "at_time": task["planned_start"],
                    "planned_quantity": task["planned_quantity"],
                },
            ).mappings()
            return {
                "task_id": task_id,
                "machines": [XinlanEntityService._serialize_row(row) for row in machines],
            }

    @classmethod
    async def adjust_task(
        cls,
        tenant_id: str,
        plan_id: int,
        task_id: int,
        resource_id: int,
        planned_start: datetime,
        reason: str,
        operator_id: int = 0,
        operator_name: str = "开发用户",
    ) -> dict[str, Any] | None:
        return await asyncio.to_thread(
            cls._adjust_task_sync,
            tenant_id,
            plan_id,
            task_id,
            resource_id,
            planned_start,
            reason,
            operator_id,
            operator_name,
        )

    @classmethod
    def _adjust_task_sync(
        cls,
        tenant_id: str,
        plan_id: int,
        task_id: int,
        resource_id: int,
        planned_start: datetime,
        reason: str,
        operator_id: int,
        operator_name: str,
    ) -> dict[str, Any] | None:
        if tenant_id != DEFAULT_PREVIEW_TENANT_ID:
            raise ValueError("Only the mock tenant can adjust tasks during development.")
        if not reason.strip():
            raise ValueError("An adjustment reason is required.")
        planned_start = XinlanScheduleSuggestionPreviewService._normalize_datetime(planned_start)
        now = datetime.now(timezone.utc)
        with engine.begin() as conn:
            conn.execute(text("select pg_advisory_xact_lock(hashtext(:key))"), {"key": tenant_id})
            task = cls._get_adjustable_task(conn, tenant_id, plan_id, task_id, for_update=True)
            if task is None:
                return None
            if task["plan_status"] not in {"DRAFT", "CONFIRMED"}:
                raise ValueError("Only draft or confirmed plans can adjust tasks.")
            if task["lock_state"] != "UNLOCKED" or task["execution_status"] != "PLANNED":
                raise ValueError("Locked, running, or completed tasks cannot be adjusted.")

            machine = cls._get_eligible_machine(conn, task, resource_id, planned_start)
            if machine is None:
                raise ValueError("The selected machine is not eligible for this task.")
            planned_end = planned_start + timedelta(minutes=int(task["duration_minutes"]))
            if not cls._is_machine_calendar_available(conn, tenant_id, machine["machine_code"], planned_start, planned_end):
                raise ValueError("The selected time is outside the machine calendar or overlaps a blocked period.")
            if cls._has_resource_conflict(conn, tenant_id, plan_id, task_id, resource_id, planned_start, planned_end):
                raise ValueError("The selected machine has another task in this time range.")
            cls._validate_precedence(conn, tenant_id, plan_id, task, planned_start, planned_end)

            before = {
                "resource_id": task["resource_id"],
                "resource_code": task["resource_code"],
                "planned_start": task["planned_start"],
                "planned_end": task["planned_end"],
            }
            after = {
                "resource_id": resource_id,
                "resource_code": machine["machine_code"],
                "planned_start": planned_start,
                "planned_end": planned_end,
            }
            conn.execute(
                text(
                    """
                    update xinlan_schedule_task
                    set resource_id = :resource_id, planned_start = :planned_start, planned_end = :planned_end,
                        updated_time = :updated_time, updated_id = :operator_id, version = version + 1
                    where tenant_id = :tenant_id and plan_id = :plan_id and id = :task_id
                    """
                ),
                {**after, "tenant_id": tenant_id, "plan_id": plan_id, "task_id": task_id,
                 "updated_time": now, "operator_id": operator_id},
            )
            audit_id = cls._next_id(conn, "xinlan_schedule_change_audit")
            conn.execute(
                text(
                    """
                    insert into xinlan_schedule_change_audit (
                        id, tenant_id, tenant_name, plan_id, task_id, change_type,
                        before_json, after_json, reason, operator_id, operator_name,
                        request_id, config_version_id, created_id
                    ) values (
                        :id, :tenant_id, :tenant_name, :plan_id, :task_id, 'MANUAL_TASK_ADJUSTMENT',
                        cast(:before_json as jsonb), cast(:after_json as jsonb), :reason, :operator_id,
                        :operator_name, :request_id, :config_version_id, :created_id
                    )
                    """
                ),
                {
                    "id": audit_id, "tenant_id": tenant_id, "tenant_name": cls.MOCK_TENANT_NAME,
                    "plan_id": plan_id, "task_id": task_id,
                    "before_json": json.dumps(before, default=serialize_db_value),
                    "after_json": json.dumps(after, default=serialize_db_value),
                    "reason": reason.strip(), "operator_id": operator_id, "operator_name": operator_name,
                    "request_id": f"MOCK-ADJUST-{now:%Y%m%d%H%M%S}-{audit_id % 100000:05d}",
                    "config_version_id": task["config_version_id"], "created_id": operator_id,
                },
            )
        return cls._get_plan_detail_sync(tenant_id, plan_id)

    @staticmethod
    def _get_adjustable_task(conn, tenant_id: str, plan_id: int, task_id: int, for_update: bool = False):
        lock_clause = " for update of t" if for_update else ""
        return conn.execute(
            text(
                """
                select t.id, t.tenant_id, t.plan_id, t.operation_id, t.process_operation_id, t.resource_id,
                       t.planned_quantity, t.duration_minutes, t.planned_start, t.planned_end,
                       t.execution_status, t.lock_state, p.status as plan_status,
                       s.config_version_id, m.machine_code as resource_code, sol.product_id,
                       tb.batch_id, b.route_id, sol.id as sales_order_line_id
                from xinlan_schedule_task t
                join xinlan_schedule_plan p on p.id = t.plan_id
                join xinlan_schedule_snapshot s on s.id = p.snapshot_id
                join xinlan_schedule_task_batch tb on tb.task_id = t.id and tb.is_primary = true
                join xinlan_production_batch b on b.id = tb.batch_id
                join xinlan_production_order po on po.id = b.production_order_id
                join xinlan_sales_order_line sol on sol.id = po.sales_order_line_id
                left join xinlan_machine m on m.id = t.resource_id
                where t.tenant_id = :tenant_id and t.plan_id = :plan_id and t.id = :task_id
                """ + lock_clause
            ),
            {"tenant_id": tenant_id, "plan_id": plan_id, "task_id": task_id},
        ).mappings().one_or_none()

    @staticmethod
    def _get_eligible_machine(conn, task, resource_id: int, at_time: datetime):
        return conn.execute(
            text(
                """
                select m.id, m.machine_code
                from xinlan_product_resource_mapping prm
                join xinlan_machine m
                  on m.tenant_id = prm.tenant_id and m.machine_code = prm.resource_code
                where prm.tenant_id = :tenant_id and prm.product_id = :product_id
                  and prm.operation_id = :operation_id and prm.resource_type = 'MACHINE'
                  and prm.status = 'ACTIVE' and prm.effective_from <= :at_time
                  and (prm.effective_to is null or prm.effective_to > :at_time)
                  and m.status = 'AVAILABLE'
                  and (m.batch_capacity is null or m.batch_capacity >= :planned_quantity)
                  and m.id = :resource_id
                """
            ),
            {"tenant_id": task["tenant_id"], "product_id": task["product_id"],
             "operation_id": task["operation_id"], "at_time": at_time,
             "planned_quantity": task["planned_quantity"], "resource_id": resource_id},
        ).mappings().one_or_none()

    @staticmethod
    def _is_machine_calendar_available(conn, tenant_id: str, machine_code: str, start: datetime, end: datetime) -> bool:
        has_work_window = conn.execute(
            text(
                """
                select exists(
                    select 1 from xinlan_resource_calendar
                    where tenant_id = :tenant_id and resource_type = 'MACHINE'
                      and resource_code = :machine_code and calendar_type in ('WORK', 'OVERTIME')
                      and status = 'ACTIVE' and start_at <= :start_at and end_at >= :end_at
                )
                """
            ), {"tenant_id": tenant_id, "machine_code": machine_code, "start_at": start, "end_at": end},
        ).scalar_one()
        has_blocked_window = conn.execute(
            text(
                """
                select exists(
                    select 1 from xinlan_resource_calendar
                    where tenant_id = :tenant_id and resource_type = 'MACHINE'
                      and resource_code = :machine_code and calendar_type not in ('WORK', 'OVERTIME')
                      and status = 'ACTIVE' and start_at < :end_at and end_at > :start_at
                )
                """
            ), {"tenant_id": tenant_id, "machine_code": machine_code, "start_at": start, "end_at": end},
        ).scalar_one()
        return bool(has_work_window) and not bool(has_blocked_window)

    @staticmethod
    def _has_resource_conflict(conn, tenant_id: str, plan_id: int, task_id: int, resource_id: int, start: datetime, end: datetime) -> bool:
        return bool(conn.execute(
            text(
                """
                select exists(
                    select 1 from xinlan_schedule_task
                    where tenant_id = :tenant_id and plan_id = :plan_id and resource_id = :resource_id
                      and id <> :task_id and planned_start < :end_at and planned_end > :start_at
                )
                """
            ), {"tenant_id": tenant_id, "plan_id": plan_id, "task_id": task_id,
                "resource_id": resource_id, "start_at": start, "end_at": end}).scalar_one())

    @staticmethod
    def _validate_precedence(conn, tenant_id: str, plan_id: int, task, start: datetime, end: datetime) -> None:
        rows = conn.execute(
            text(
                """
                select pp.predecessor_operation_id, pp.successor_operation_id,
                       pp.min_lag_minutes, pp.max_lag_minutes,
                       predecessor.planned_end as predecessor_end,
                       successor.planned_start as successor_start
                from xinlan_process_operation_precedence pp
                join xinlan_schedule_task_batch current_batch on current_batch.task_id = :task_id and current_batch.is_primary = true
                left join xinlan_schedule_task_batch predecessor_batch on predecessor_batch.batch_id = current_batch.batch_id and predecessor_batch.is_primary = true
                left join xinlan_schedule_task predecessor on predecessor.id = predecessor_batch.task_id and predecessor.plan_id = :plan_id and predecessor.process_operation_id = pp.predecessor_operation_id
                left join xinlan_schedule_task_batch successor_batch on successor_batch.batch_id = current_batch.batch_id and successor_batch.is_primary = true
                left join xinlan_schedule_task successor on successor.id = successor_batch.task_id and successor.plan_id = :plan_id and successor.process_operation_id = pp.successor_operation_id
                where pp.tenant_id = :tenant_id and pp.route_id = :route_id
                  and (pp.predecessor_operation_id = :process_operation_id or pp.successor_operation_id = :process_operation_id)
                """
            ), {"tenant_id": tenant_id, "route_id": task["route_id"], "plan_id": plan_id, "task_id": task["id"],
                "process_operation_id": task["process_operation_id"]}).mappings()
        for row in rows:
            minimum = timedelta(minutes=int(row["min_lag_minutes"] or 0))
            maximum = timedelta(minutes=int(row["max_lag_minutes"])) if row["max_lag_minutes"] is not None else None
            if row["predecessor_operation_id"] == task["process_operation_id"] and row["successor_start"]:
                gap = XinlanScheduleSuggestionPreviewService._normalize_datetime(row["successor_start"]) - end
                if gap < minimum or (maximum is not None and gap > maximum):
                    raise ValueError("The adjusted time violates the next process constraint.")
            if row["successor_operation_id"] == task["process_operation_id"] and row["predecessor_end"]:
                gap = start - XinlanScheduleSuggestionPreviewService._normalize_datetime(row["predecessor_end"])
                if gap < minimum or (maximum is not None and gap > maximum):
                    raise ValueError("The adjusted time violates the previous process constraint.")

    @staticmethod
    def _next_id(conn, table_name: str) -> int:
        value = conn.execute(text(f"select coalesce(max(id), 0) + 1 from {table_name}")).scalar_one()
        return int(value)

    @classmethod
    def _list_plans_sync(cls, tenant_id: str, page_no: int, page_size: int) -> dict[str, Any]:
        page_no = max(page_no, 1)
        page_size = min(max(page_size, 1), 100)
        offset = (page_no - 1) * page_size
        with engine.connect() as conn:
            total = conn.execute(
                text("select count(*) from xinlan_schedule_plan where tenant_id = :tenant_id"),
                {"tenant_id": tenant_id},
            ).scalar_one()
            rows = conn.execute(
                text(
                    """
                    select p.id, p.plan_no, p.status, p.solver_status, p.objective_value,
                           p.is_active, p.baseline_plan_id, baseline.plan_no as baseline_plan_no,
                           p.started_at, p.finished_at, p.created_time,
                           count(t.id) as task_count
                    from xinlan_schedule_plan p
                    left join xinlan_schedule_plan baseline on baseline.id = p.baseline_plan_id
                    left join xinlan_schedule_task t on t.plan_id = p.id
                    where p.tenant_id = :tenant_id
                    group by p.id, baseline.plan_no
                    order by p.created_time desc, p.id desc
                    limit :limit offset :offset
                    """
                ),
                {"tenant_id": tenant_id, "limit": page_size, "offset": offset},
            ).mappings()
            items = [XinlanEntityService._serialize_row(row) for row in rows]
        return {"page_no": page_no, "page_size": page_size, "total": int(total), "items": items}

    @classmethod
    def _get_plan_detail_sync(cls, tenant_id: str, plan_id: int) -> dict[str, Any] | None:
        with engine.connect() as conn:
            plan = conn.execute(
                text(
                    """
                    select id, plan_no, status, solver_status, objective_value, best_bound,
                           strategy_code, baseline_plan_id, is_active,
                           started_at, finished_at, created_time
                    from xinlan_schedule_plan
                    where tenant_id = :tenant_id and id = :plan_id
                    """
                ),
                {"tenant_id": tenant_id, "plan_id": plan_id},
            ).mappings().one_or_none()
            if plan is None:
                return None
            tasks = conn.execute(
                text(
                    """
                    select t.id, t.task_no, tb.batch_id as production_batch_id, b.batch_no,
                           t.process_operation_id, o.operation_code, o.operation_name,
                           t.resource_id, m.machine_code as resource_code, t.resource_type, t.planned_quantity,
                           t.quantity_unit, t.duration_minutes, t.planned_start, t.planned_end,
                           t.execution_status, t.lock_state,
                           execution.actual_started_at, execution.actual_finished_at,
                           coalesce(execution.completed_quantity, 0) as completed_quantity,
                           execution.latest_report_type
                    from xinlan_schedule_task t
                    join xinlan_operation o on o.id = t.operation_id
                    left join xinlan_machine m on m.id = t.resource_id
                    left join xinlan_schedule_task_batch tb on tb.task_id = t.id and tb.is_primary = true
                    left join xinlan_production_batch b on b.id = tb.batch_id
                    left join lateral (
                        select
                            min(reported_at) filter (where report_type = 'START') as actual_started_at,
                            max(reported_at) filter (where report_type = 'COMPLETE') as actual_finished_at,
                            sum(good_qty) filter (where report_type = 'COMPLETE') as completed_quantity,
                            (array_agg(report_type order by reported_at desc, id desc))[1] as latest_report_type
                        from xinlan_production_report
                        where task_id = t.id and is_valid = true
                    ) execution on true
                    where t.tenant_id = :tenant_id and t.plan_id = :plan_id
                    order by t.planned_start, t.id
                    """
                ),
                {"tenant_id": tenant_id, "plan_id": plan_id},
            ).mappings()
            metrics = conn.execute(
                text(
                    """
                    select metric_code, metric_value, unit
                    from xinlan_schedule_plan_metric
                    where tenant_id = :tenant_id and plan_id = :plan_id
                    order by metric_code
                    """
                ),
                {"tenant_id": tenant_id, "plan_id": plan_id},
            ).mappings()
        return {
            "plan": XinlanEntityService._serialize_row(plan),
            "tasks": [cls._serialize_plan_task(row) for row in tasks],
            "metrics": [XinlanEntityService._serialize_row(row) for row in metrics],
            "persisted": True,
        }

    @staticmethod
    def _serialize_plan_task(row) -> dict[str, Any]:
        task = XinlanEntityService._serialize_row(row)
        task["execution_display_status"] = (
            "PAUSED"
            if task["execution_status"] == "LOCKED" and task.get("latest_report_type") == "PROGRESS"
            else task["execution_status"]
        )
        return task
