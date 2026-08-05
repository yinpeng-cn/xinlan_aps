import asyncio
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_CEILING, Decimal
from math import ceil
from typing import Any
from uuid import UUID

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
DEFAULT_PREVIEW_TENANT_ID = "mock_tenant"


@dataclass(frozen=True)
class XinlanEntityConfig:
    domain: str
    table_name: str
    list_columns: tuple[str, ...]
    order_by: str = "id desc"


def serialize_db_value(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, UUID):
        return str(value)
    return value


class XinlanMetadataService:
    """Read-only database metadata for the formal Xinlan module."""

    @classmethod
    async def get_database_health(cls) -> dict[str, Any]:
        return await asyncio.to_thread(cls._get_database_health_sync)

    @classmethod
    async def list_xinlan_tables(cls) -> dict[str, Any]:
        return await asyncio.to_thread(cls._list_xinlan_tables_sync)

    @classmethod
    def _get_database_health_sync(cls) -> dict[str, Any]:
        with engine.connect() as conn:
            database = cls._scalar(conn, "select current_database()")
            current_user = cls._scalar(conn, "select current_user")
            version = cls._scalar(conn, "select version()")
            table_count = cls._scalar(
                conn,
                """
                select count(*)
                from information_schema.tables
                where table_schema = 'public'
                  and table_type = 'BASE TABLE'
                """,
            )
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
            legacy_demo_table_count = cls._legacy_demo_table_count(conn)

        return {
            "database": database,
            "user": current_user,
            "version": version,
            "table_count": table_count,
            "xinlan_table_count": xinlan_table_count,
            "legacy_demo_table_count": legacy_demo_table_count,
        }

    @classmethod
    def _list_xinlan_tables_sync(cls) -> dict[str, Any]:
        with engine.connect() as conn:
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

    @classmethod
    def _legacy_demo_table_count(cls, conn) -> int:
        return cls._scalar(
            conn,
            f"""
            select count(*)
            from information_schema.tables
            where table_schema = 'public'
              and table_type = 'BASE TABLE'
              and ({LEGACY_DEMO_TABLE_FILTER})
            """,
        )

    @staticmethod
    def _scalar(conn, sql: str) -> Any:
        result = conn.execute(text(sql))
        value = result.scalar_one()
        if isinstance(value, int):
            return value
        return value


class XinlanDashboardService:
    """Read-only overview metrics for the formal Xinlan business tables."""

    CORE_TABLES = {
        "sales_orders": "xinlan_sales_order",
        "sales_order_lines": "xinlan_sales_order_line",
        "production_orders": "xinlan_production_order",
        "machines": "xinlan_machine",
        "schedule_plans": "xinlan_schedule_plan",
        "schedule_tasks": "xinlan_schedule_task",
    }

    @classmethod
    async def get_overview(cls) -> dict[str, int]:
        return await asyncio.to_thread(cls._get_overview_sync)

    @staticmethod
    def _get_overview_sync() -> dict[str, int]:
        with engine.connect() as conn:
            overview: dict[str, int] = {}
            for key, table_name in XinlanDashboardService.CORE_TABLES.items():
                overview[key] = XinlanDashboardService._count_table_rows(conn, table_name)

            overview["legacy_demo_tables"] = XinlanMetadataService._legacy_demo_table_count(conn)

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


class XinlanScheduleInputDiagnosticsService:
    """Validate whether the current formal data can feed a scheduling run."""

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
        preview = await XinlanScheduleInputPreviewService.get_preview(sample_size=0)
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
                message=f"Required scheduling input section '{section}' has no rows.",
            )
            for section in missing_required_sections
        ]
        warnings = [
            cls._issue(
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
            "required_sections": list(cls.REQUIRED_SECTIONS),
            "optional_sections": list(cls.OPTIONAL_SECTIONS),
            "missing_required_sections": missing_required_sections,
            "missing_optional_sections": missing_optional_sections,
            "summary": summary,
            "errors": errors,
            "warnings": warnings,
            "source_tables": preview["source_tables"],
        }

    @staticmethod
    def _issue(severity: str, section: str, message: str) -> dict[str, str]:
        return {
            "severity": severity,
            "section": section,
            "message": message,
        }


class XinlanScheduleSuggestionPreviewService:
    """Generate a non-persistent first-pass scheduling suggestion."""

    @classmethod
    async def get_preview(cls, tenant_id: str = DEFAULT_PREVIEW_TENANT_ID) -> dict[str, Any]:
        return await asyncio.to_thread(cls._get_preview_sync, tenant_id)

    @classmethod
    def _get_preview_sync(cls, tenant_id: str) -> dict[str, Any]:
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
    def _get_preview_sync(cls, tenant_id: str) -> dict[str, Any]:
        diagnostics = cls._diagnostics_for_tenant(tenant_id)
        base_payload = {
            "tenant_id": tenant_id,
            "persisted": False,
            "diagnostics": diagnostics,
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

        with engine.connect() as conn:
            horizon_minutes = cls._horizon_minutes(horizon_start, candidates)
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
    ) -> dict[str, Any]:
        base_payload = {
            "tenant_id": tenant_id,
            "persisted": False,
            "diagnostics": diagnostics,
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
            priority_weight = max(1, 11 - candidate.priority_level)
            tardiness_terms.append(priority_weight * tardiness)

        makespan = model.NewIntVar(0, horizon_minutes, "makespan")
        model.AddMaxEquality(makespan, [variables["end"] for variables in task_variables.values()])
        model.Minimize(sum(tardiness_terms) * 10000 + makespan + sum(resource_rank_terms))

        cls._add_cp_sat_seed_hints(
            model=model,
            candidates_by_task=candidates_by_task,
            alternatives_by_task=alternatives_by_task,
        )

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = 30.0
        solver.parameters.num_search_workers = 8
        solver.parameters.random_seed = 17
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
            tasks.append(cls._task_payload(candidate, planned_start, planned_end))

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
            "tasks": tasks,
        }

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
