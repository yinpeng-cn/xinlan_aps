from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .crud import (
    ProcessPrecedenceCRUD,
    ProcessRouteCRUD,
    ProductResourceMappingCRUD,
)
from .import_schema import ProcessRouteImportItem
from .importer import import_process_routes
from .specification import resolve_specifications
from .schema import (
    ProcessOperationCreateSchema,
    ProcessOperationOutSchema,
    ProcessOperationUpdateSchema,
    ProcessPrecedenceCreateSchema,
    ProcessPrecedenceOutSchema,
    ProcessPrecedenceUpdateSchema,
    ProcessRouteCreateSchema,
    ProcessRouteOutSchema,
    ProcessRouteUpdateSchema,
    ProductResourceMappingCreateSchema,
    ProductResourceMappingOutSchema,
    ProductResourceMappingUpdateSchema,
)


class ProcessRouteImportService:
    @staticmethod
    async def import_service(
        session: AsyncSession,
        tenant_id: str,
        routes: list[ProcessRouteImportItem],
    ) -> dict:
        """校验并导入工艺路线 CSV/JSON 解析后的数据。"""
        imported_count, operation_count = await import_process_routes(
            session=session,
            tenant_id=tenant_id,
            routes=routes,
        )
        return {
            "imported_count": imported_count,
            "operation_count": operation_count,
            "source": "FILE_IMPORT",
            "import_time": datetime.now(timezone.utc),
        }


class ProcessRouteService:
    """工艺路线业务处理类。"""

    @staticmethod
    async def _read_payloads(session, tenant_id, routes):
        if not routes:
            return []
        # Batch reads keep page loading independent of route count (no N+1).
        products = (await session.execute(text('''SELECT id, product_code, product_name
            FROM public.xinlan_product WHERE tenant_id=:tenant'''), {'tenant': tenant_id})).mappings().all()
        product_by_id = {row['id']: row for row in products}
        originals = (await session.execute(text('''SELECT order_no, order_product_no, product_spec
            FROM public.xinlan_original_order WHERE tenant_id=:tenant'''), {'tenant': tenant_id})).mappings().all()
        bindings = (await session.execute(text('''SELECT DISTINCT b.route_id, so.sales_order_no
            FROM public.xinlan_production_batch b
            JOIN public.xinlan_production_order po ON po.id=b.production_order_id AND po.tenant_id=b.tenant_id
            JOIN public.xinlan_sales_order_line sol ON sol.id=po.sales_order_line_id AND sol.tenant_id=b.tenant_id
            JOIN public.xinlan_sales_order so ON so.id=sol.sales_order_id AND so.tenant_id=b.tenant_id
            JOIN public.xinlan_process_route r ON r.id=b.route_id AND r.tenant_id=b.tenant_id
              AND r.product_id=sol.product_id
            WHERE b.tenant_id=:tenant'''), {'tenant': tenant_id})).mappings().all()
        scheduling = (await session.execute(text('''
            WITH route_batches AS (
                SELECT r.route_code, r.product_id,
                       array_agg(DISTINCT b.batch_no ORDER BY b.batch_no) AS batch_nos
                FROM public.xinlan_production_batch b
                JOIN public.xinlan_process_route r
                  ON r.tenant_id=b.tenant_id AND r.id=b.route_id
                JOIN public.xinlan_production_order po ON po.tenant_id=b.tenant_id AND po.id=b.production_order_id
                JOIN public.xinlan_sales_order_line sol ON sol.tenant_id=po.tenant_id AND sol.id=po.sales_order_line_id
                WHERE b.tenant_id=:tenant GROUP BY r.route_code, r.product_id
            ), route_plans AS (
                SELECT x.route_code, x.product_id, x.schedule_version FROM (
                    SELECT r.route_code, r.product_id, 'V' || pl.version::text AS schedule_version,
                           row_number() OVER (PARTITION BY r.route_code, r.product_id
                                              ORDER BY pl.generated_at DESC NULLS LAST, pl.id DESC) AS rn
                    FROM public.xinlan_production_batch b
                    JOIN public.xinlan_process_route r
                      ON r.tenant_id=b.tenant_id AND r.id=b.route_id
                    JOIN public.xinlan_schedule_task t ON t.tenant_id=b.tenant_id AND t.batch_id=b.id
                    JOIN public.xinlan_schedule_plan pl ON pl.tenant_id=t.tenant_id AND pl.id=t.plan_id
                    WHERE b.tenant_id=:tenant AND t.status NOT IN ('CANCELLED','CANCELED')
                      AND pl.status NOT IN ('CANCELLED','CANCELED')
                ) x WHERE x.rn=1
            ) SELECT rb.route_code, rb.product_id, rp.schedule_version, rb.batch_nos
            FROM route_batches rb LEFT JOIN route_plans rp
              ON rp.route_code=rb.route_code AND rp.product_id=rb.product_id
        '''), {'tenant': tenant_id})).mappings().all()
        scheduling_by_route = {(row['route_code'], row['product_id']): row for row in scheduling}
        specs = resolve_specifications(routes, product_by_id, originals, bindings)
        return [dict(ProcessRouteOutSchema.model_validate(route).model_dump(mode='json'),
                     product_code=product_by_id.get(route.product_id, {}).get('product_code'),
                     product_name=product_by_id.get(route.product_id, {}).get('product_name'),
                     schedule_version=scheduling_by_route.get((route.route_code, route.product_id), {}).get('schedule_version'),
                     production_batch_nos=list(scheduling_by_route.get((route.route_code, route.product_id), {}).get('batch_nos') or []),
                     **specs[route.id]) for route in routes]

    @staticmethod
    async def get_list_service(
        session: AsyncSession,
        tenant_id: str,
        route_code: str | None = None,
        route_version: str | None = None,
        status: str | None = None,
    ) -> list[dict]:
        """
        查询工艺路线列表。

        这里不直接写 SQL，而是调用 CRUD 层完成数据库查询。
        """

        # 调用 CRUD 层查询数据库
        process_routes = await ProcessRouteCRUD.get_list(
            session=session,
            tenant_id=tenant_id,
            route_code=route_code,
            route_version=route_version,
            status=status,
        )

        return await ProcessRouteService._read_payloads(session, tenant_id, process_routes)

    @staticmethod
    async def sync_service(
        session: AsyncSession,
        tenant_id: str,
    ) -> dict:
        """
        刷新当前租户的工艺路线数据。

        当前阶段从 PostgreSQL 重新查询数据。
        等拿到真实 ERP/PLM 信息后，再把这里替换为外部系统同步逻辑。
        """
        process_routes = await ProcessRouteService.get_list_service(
            session=session,
            tenant_id=tenant_id,
            status="ACTIVE",
        )

        return {
            "source": "PostgreSQL",
            "route_count": len(process_routes),
            "sync_time": datetime.now(timezone.utc),
            "status": "SUCCESS",
        }

    @staticmethod
    async def get_detail_service(
        session: AsyncSession,
        tenant_id: str,
        route_id: int,
    ) -> dict | None:
        """查询工艺路线详情。"""

        # 调用 CRUD 查询单条工艺路线
        process_route = await ProcessRouteCRUD.get_by_id(
            session=session,
            tenant_id=tenant_id,
            route_id=route_id,
        )

        # 如果数据库中不存在，返回 None
        if process_route is None:
            return None

        return (await ProcessRouteService._read_payloads(session, tenant_id, [process_route]))[0]

    @staticmethod
    async def create_service(
        session: AsyncSession,
        tenant_id: str,
        data: ProcessRouteCreateSchema,
    ) -> dict:
        """新增工艺路线。"""

        # 调用 CRUD 创建数据库记录
        process_route = await ProcessRouteCRUD.create(
            session=session,
            tenant_id=tenant_id,
            data=data,
        )

        # 转换成前端可以读取的 JSON 格式
        return ProcessRouteOutSchema.model_validate(
            process_route
        ).model_dump(mode="json")

    @staticmethod
    async def update_service(
        session: AsyncSession,
        tenant_id: str,
        route_id: int,
        update_data: ProcessRouteUpdateSchema,
    ) -> dict | None:
        """修改工艺路线。"""

        # 调用 CRUD 修改数据库记录
        process_route = await ProcessRouteCRUD.update(
            session=session,
            tenant_id=tenant_id,
            route_id=route_id,
            update_data=update_data,
        )

        # 找不到工艺路线时返回 None
        if process_route is None:
            return None

        # 返回修改后的完整数据
        return ProcessRouteOutSchema.model_validate(
            process_route
        ).model_dump(mode="json")

    @staticmethod
    async def deactivate_service(
        session: AsyncSession,
        tenant_id: str,
        route_id: int,
    ) -> dict | None:
        """停用工艺路线。"""

        # 调用 CRUD，将 status 修改为 INACTIVE
        process_route = await ProcessRouteCRUD.deactivate(
            session=session,
            tenant_id=tenant_id,
            route_id=route_id,
        )

        # 找不到工艺路线时返回 None
        if process_route is None:
            return None

        # 返回停用后的工艺路线数据
        return ProcessRouteOutSchema.model_validate(
            process_route
        ).model_dump(mode="json")


class ProcessOperationService:
    """工艺路线步骤业务处理类。"""

    @staticmethod
    def _to_dict(row: tuple) -> dict:
        """把步骤模型和工艺字典模型合并成一个接口对象。"""
        process_operation, operation = row
        # 两张表的数据在这里合并，前端可以一次拿到步骤参数和步骤名称
        data = {
        # 两张表的数据在这里合并，前端可以一次拿到步骤参数和步骤名称
            "id": process_operation.id,
            "tenant_id": process_operation.tenant_id,
            "tenant_name": process_operation.tenant_name,
            "route_id": process_operation.route_id,
            "operation_id": process_operation.operation_id,
            "operation_code": operation.operation_code,
            "operation_name": operation.operation_name,
            "operation_category": operation.operation_category,
            "seq_no": process_operation.seq_no,
            "duration_mode": process_operation.duration_mode,
            "standard_qty": process_operation.standard_qty,
            "quantity_unit": process_operation.quantity_unit,
            "standard_minutes": process_operation.standard_minutes,
            "setup_minutes": process_operation.setup_minutes,
            "changeover_minutes": process_operation.changeover_minutes,
            "min_transfer_minutes": process_operation.min_transfer_minutes,
            "resource_type": process_operation.resource_type,
            "can_outsource": process_operation.can_outsource,
            "outsource_lead_minutes": process_operation.outsource_lead_minutes,
            "min_transfer_qty": process_operation.min_transfer_qty,
            "max_batch_qty": process_operation.max_batch_qty,
            "loss_rate": process_operation.loss_rate,
            "status": process_operation.status,
            "created_time": process_operation.created_time,
            "updated_time": process_operation.updated_time,
            "created_id": process_operation.created_id,
            "updated_id": process_operation.updated_id,
            "version": process_operation.version,
        }
        return ProcessOperationOutSchema.model_validate(data).model_dump(mode="json")

    @classmethod
    async def get_list_service(cls, session, tenant_id: str, route_id: int) -> list[dict]:
        rows = await ProcessRouteCRUD.get_operation_list(session, tenant_id, route_id)
        return [cls._to_dict(row) for row in rows]

    @classmethod
    async def get_all_service(
        cls, session, tenant_id: str, route_status: str | None = None
    ) -> list[dict]:
        """整租户的步骤一次取回，每行都带 route_id 供前端分组。"""

        rows = await ProcessRouteCRUD.get_all_operation_list(session, tenant_id, route_status)
        return [cls._to_dict(row) for row in rows]

    @classmethod
    async def get_detail_service(cls, session, tenant_id: str, route_id: int, process_operation_id: int) -> dict | None:
        row = await ProcessRouteCRUD.get_operation_by_id(
            session, tenant_id, route_id, process_operation_id
        )
        return None if row is None else cls._to_dict(row)

    @classmethod
    async def create_service(cls, session, tenant_id: str, route_id: int, data: ProcessOperationCreateSchema) -> dict:
        row = await ProcessRouteCRUD.create_operation(session, tenant_id, route_id, data)
        return cls._to_dict(row)

    @classmethod
    async def update_service(cls, session, tenant_id: str, route_id: int, process_operation_id: int, data: ProcessOperationUpdateSchema) -> dict | None:
        row = await ProcessRouteCRUD.update_operation(
            session, tenant_id, route_id, process_operation_id, data
        )
        return None if row is None else cls._to_dict(row)

    @classmethod
    async def deactivate_service(cls, session, tenant_id: str, route_id: int, process_operation_id: int) -> dict | None:
        row = await ProcessRouteCRUD.deactivate_operation(
            session, tenant_id, route_id, process_operation_id
        )
        return None if row is None else cls._to_dict(row)


class ProcessPrecedenceService:
    """工序前后置关系业务层。"""

    @staticmethod
    def _to_dict(row: tuple) -> dict:
        model, predecessor, successor = row
        data = {
            "id": model.id,
            "tenant_id": model.tenant_id,
            "tenant_name": model.tenant_name,
            "route_id": model.route_id,
            "predecessor_operation_id": model.predecessor_operation_id,
            "predecessor_operation_code": predecessor.operation_code,
            "predecessor_operation_name": predecessor.operation_name,
            "successor_operation_id": model.successor_operation_id,
            "successor_operation_code": successor.operation_code,
            "successor_operation_name": successor.operation_name,
            "precedence_type": model.precedence_type,
            "min_lag_minutes": model.min_lag_minutes,
            "max_lag_minutes": model.max_lag_minutes,
            "created_time": model.created_time,
            "updated_time": model.updated_time,
            "created_id": model.created_id,
            "updated_id": model.updated_id,
            "version": model.version,
        }
        return ProcessPrecedenceOutSchema.model_validate(data).model_dump(
            mode="json"
        )

    @classmethod
    async def get_list_service(
        cls,
        session,
        tenant_id: str,
        route_id: int,
    ) -> list[dict]:
        rows = await ProcessPrecedenceCRUD.get_list(
            session,
            tenant_id,
            route_id,
        )
        return [cls._to_dict(row) for row in rows]

    @classmethod
    async def get_detail_service(
        cls,
        session,
        tenant_id: str,
        route_id: int,
        precedence_id: int,
    ) -> dict | None:
        row = await ProcessPrecedenceCRUD.get_by_id(
            session,
            tenant_id,
            route_id,
            precedence_id,
        )
        return None if row is None else cls._to_dict(row)

    @classmethod
    async def create_service(
        cls,
        session,
        tenant_id: str,
        route_id: int,
        data: ProcessPrecedenceCreateSchema,
    ) -> dict:
        row = await ProcessPrecedenceCRUD.create(
            session,
            tenant_id,
            route_id,
            data,
        )
        return cls._to_dict(row)

    @classmethod
    async def update_service(
        cls,
        session,
        tenant_id: str,
        route_id: int,
        precedence_id: int,
        data: ProcessPrecedenceUpdateSchema,
    ) -> dict | None:
        row = await ProcessPrecedenceCRUD.update(
            session,
            tenant_id,
            route_id,
            precedence_id,
            data,
        )
        return None if row is None else cls._to_dict(row)

    @classmethod
    async def deactivate_service(
        cls,
        session,
        tenant_id: str,
        route_id: int,
        precedence_id: int,
    ) -> dict | None:
        row = await ProcessPrecedenceCRUD.deactivate(
            session,
            tenant_id,
            route_id,
            precedence_id,
        )
        return None if row is None else cls._to_dict(row)


class ProductResourceMappingService:
    """产品与设备能力映射业务层。"""

    @staticmethod
    def _to_dict(row: tuple) -> dict:
        model, operation, machine, workshop = row
        data = {
            "id": model.id,
            "tenant_id": model.tenant_id,
            "tenant_name": model.tenant_name,
            "product_id": model.product_id,
            "operation_id": model.operation_id,
            "operation_code": operation.operation_code,
            "operation_name": operation.operation_name,
            "resource_type": model.resource_type,
            "resource_code": model.resource_code,
            # 映射是否启用与设备当前是否可用是两件事，分别返回给前端展示。
            "machine_id": machine.id if machine else None,
            "machine_name": machine.machine_name if machine else None,
            "machine_status": machine.status if machine else None,
            "workshop_name": workshop.workshop_name if workshop else None,
            "machine_exists": machine is not None,
            "mapping_type": model.mapping_type,
            "efficiency_factor": model.efficiency_factor,
            "min_batch_qty": model.min_batch_qty,
            "max_batch_qty": model.max_batch_qty,
            "source": model.source,
            "effective_from": model.effective_from,
            "effective_to": model.effective_to,
            "status": model.status,
            "created_time": model.created_time,
            "updated_time": model.updated_time,
            "created_id": model.created_id,
            "updated_id": model.updated_id,
            "version": model.version,
        }
        return ProductResourceMappingOutSchema.model_validate(
            data
        ).model_dump(mode="json")

    @classmethod
    async def capacity_matrix_service(
        cls,
        session: AsyncSession,
        tenant_id: str,
    ) -> list[dict]:
        """返回产品类别 × 工序 × 设备能力矩阵。

        页面按产品类别合并展示；分类缺失的记录不进入矩阵展示和统计。
        同一类别下的产品映射按 mapping.id 对齐保留在 mapping_ids/product_ids
        中，编辑和停用时逐条回写。正式排产仍按产品级映射读取，不因页面合并改变
        产品级设备兼容关系。有效产能按类别内产品设备映射的平均有效产能展示：
        实际产能大于 0 时使用实际产能，否则使用标准产能，再乘效率系数。
        """
        result = await session.execute(
            text(
                """
                SELECT
                    min(mapping.id)                                    AS id,
                    array_agg(mapping.id ORDER BY mapping.id)           AS mapping_ids,
                    array_agg(mapping.product_id ORDER BY mapping.id)
                                                                       AS product_ids,
                    COALESCE(
                      NULLIF(btrim(product.product_category), ''),
                      btrim(product.product_code)
                    )                                                  AS product_code,
                    array_agg(DISTINCT btrim(product.product_code)
                              ORDER BY btrim(product.product_code))       AS product_codes,
                    string_agg(DISTINCT btrim(product.product_name), '、'
                               ORDER BY btrim(product.product_name))    AS product_name,
                    NULLIF(btrim(product.product_category), '')        AS product_category,
                    count(DISTINCT mapping.product_id)                 AS product_count,
                    count(*)                                           AS mapping_count,
                    min(mapping.operation_id)                          AS operation_id,
                    min(operation.operation_code)                      AS operation_code,
                    min(operation.operation_name)                      AS operation_name,
                    min(mapping.resource_type)                         AS resource_type,
                    min(mapping.resource_code)                         AS resource_code,
                    min(mapping.mapping_type)                          AS mapping_type,
                    avg(mapping.efficiency_factor)                     AS efficiency_factor,
                    min(mapping.min_batch_qty)                         AS min_batch_qty,
                    min(mapping.max_batch_qty)                         AS max_batch_qty,
                    max(mapping.source)                                 AS source,
                    min(mapping.effective_from)                         AS effective_from,
                    max(mapping.effective_to)                           AS effective_to,
                    min(mapping.status)                                 AS status,
                    machine.id                                          AS machine_id,
                    machine.machine_code,
                    machine.machine_name,
                    machine.machine_type,
                    machine.batch_capacity,
                    machine.actual_capacity,
                    machine.actual_capacity_source,
                    machine.capacity_unit,
                    machine.priority_no,
                    machine.status                                      AS machine_status,
                    machine.source_system                               AS machine_source_system,
                    min(workshop.workshop_name)                         AS workshop_name,
                    avg(
                      COALESCE(
                        NULLIF(machine.actual_capacity, 0),
                        NULLIF(machine.batch_capacity, 0)
                      ) * COALESCE(mapping.efficiency_factor, 1)
                    )                                                   AS effective_capacity,
                    COALESCE(
                      NULLIF(machine.actual_capacity_source, ''),
                      CASE
                        WHEN machine.actual_capacity IS NOT NULL AND machine.actual_capacity > 0
                          THEN 'actual'
                        WHEN machine.batch_capacity IS NOT NULL AND machine.batch_capacity > 0
                          THEN 'standard_fallback'
                        ELSE 'missing'
                      END
                    )                                                     AS effective_capacity_source
                FROM public.xinlan_product_resource_mapping AS mapping
                JOIN public.xinlan_product AS product
                  ON product.id = mapping.product_id
                 AND product.tenant_id = mapping.tenant_id
                JOIN public.xinlan_operation AS operation
                  ON operation.id = mapping.operation_id
                 AND operation.tenant_id = mapping.tenant_id
                LEFT JOIN public.xinlan_machine AS machine
                  ON machine.tenant_id = mapping.tenant_id
                 AND machine.machine_code = mapping.resource_code
                 AND mapping.resource_type = 'MACHINE'
                LEFT JOIN public.xinlan_workshop AS workshop
                  ON workshop.tenant_id = machine.tenant_id
                 AND workshop.id = machine.workshop_id
                WHERE mapping.tenant_id = :tenant_id
                  AND mapping.status = 'ACTIVE'
                  AND mapping.resource_type = 'MACHINE'
                  AND NULLIF(btrim(product.product_category), '') IS NOT NULL
                GROUP BY
                    COALESCE(
                      NULLIF(btrim(product.product_category), ''),
                      btrim(product.product_code)
                    ),
                    NULLIF(btrim(product.product_category), ''),
                    mapping.operation_id,
                    machine.machine_code,
                    machine.machine_name,
                    machine.machine_type,
                    machine.batch_capacity,
                    machine.actual_capacity,
                    machine.actual_capacity_source,
                    machine.capacity_unit,
                    machine.priority_no,
                    machine.status,
                    machine.source_system,
                    machine.id
                ORDER BY
                    COALESCE(
                      NULLIF(btrim(product.product_category), ''),
                      btrim(product.product_code)
                    ),
                    mapping.operation_id,
                    machine.machine_code
                """
            ),
            {"tenant_id": tenant_id},
        )
        rows = []
        numeric_fields = {
            "efficiency_factor",
            "min_batch_qty",
            "max_batch_qty",
            "batch_capacity",
            "actual_capacity",
            "priority_no",
            "effective_capacity",
        }
        for raw in result.mappings().all():
            row = dict(raw)
            for field in numeric_fields:
                value = row.get(field)
                if value is not None:
                    row[field] = float(value) if field != "priority_no" else int(value)
            rows.append(row)
        return rows

    @classmethod
    async def get_list_service(
        cls,
        session,
        tenant_id: str,
        product_id: int,
    ) -> list[dict]:
        rows = await ProductResourceMappingCRUD.get_list(
            session,
            tenant_id,
            product_id,
        )
        return [cls._to_dict(row) for row in rows]

    @classmethod
    async def get_detail_service(
        cls,
        session,
        tenant_id: str,
        product_id: int,
        mapping_id: int,
    ) -> dict | None:
        row = await ProductResourceMappingCRUD.get_by_id(
            session,
            tenant_id,
            product_id,
            mapping_id,
        )
        return None if row is None else cls._to_dict(row)

    @classmethod
    async def create_service(
        cls,
        session,
        tenant_id: str,
        product_id: int,
        data: ProductResourceMappingCreateSchema,
    ) -> dict:
        row = await ProductResourceMappingCRUD.create(
            session,
            tenant_id,
            product_id,
            data,
        )
        return cls._to_dict(row)

    @classmethod
    async def update_service(
        cls,
        session,
        tenant_id: str,
        product_id: int,
        mapping_id: int,
        data: ProductResourceMappingUpdateSchema,
    ) -> dict | None:
        row = await ProductResourceMappingCRUD.update(
            session,
            tenant_id,
            product_id,
            mapping_id,
            data,
        )
        return None if row is None else cls._to_dict(row)

    @classmethod
    async def deactivate_service(
        cls,
        session,
        tenant_id: str,
        product_id: int,
        mapping_id: int,
    ) -> dict | None:
        row = await ProductResourceMappingCRUD.deactivate(
            session,
            tenant_id,
            product_id,
            mapping_id,
        )
        return None if row is None else cls._to_dict(row)
