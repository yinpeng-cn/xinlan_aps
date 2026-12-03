from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import bindparam, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import CustomException
from app.plugin.module_xinlan.customer.model import CustomerModel

from .crud import SalesOrderCRUD
from .marketing_client import MarketingClient
from .schema import (
    MarketingImportRequestSchema,
    MarketingImportResultItemSchema,
    MarketingImportResultSchema,
    SalesOrderCreateSchema,
    SalesOrderLineCreateSchema,
    SalesOrderLineOutSchema,
    SalesOrderLineUpdateSchema,
    SalesOrderOutSchema,
    SalesOrderUpdateSchema,
)


class SalesOrderService:
    """订单业务层，负责组织订单主表、明细和客户名称。"""

    @staticmethod
    async def _customer_name(
        session: AsyncSession,
        tenant_id: str,
        customer_id: int,
    ) -> str | None:
        return await session.scalar(
            select(CustomerModel.customer_name).where(
                CustomerModel.id == customer_id,
                CustomerModel.tenant_id == tenant_id,
            )
        )

    @classmethod
    async def _to_dict(
        cls,
        session: AsyncSession,
        tenant_id: str,
        order,
        include_lines: bool = True,
    ) -> dict:
        data = SalesOrderOutSchema.model_validate(order).model_dump(mode="json")
        data["customer_name"] = await cls._customer_name(
            session, tenant_id, order.customer_id
        )
        # 列表和详情都返回有效明细数量；已取消明细保留历史，但不再计数。
        data["line_count"] = await SalesOrderCRUD.get_active_line_count(
            session, tenant_id, order.id
        )
        if include_lines:
            lines = await SalesOrderCRUD.get_lines(session, tenant_id, order.id)
            data["lines"] = [
                SalesOrderLineOutSchema.model_validate(line).model_dump(mode="json")
                for line in lines
            ]
        return data

    @staticmethod
    def _line_to_dict(line) -> dict:
        return SalesOrderLineOutSchema.model_validate(line).model_dump(mode="json")

    @classmethod
    async def get_list_service(
        cls,
        session: AsyncSession,
        tenant_id: str,
        sales_order_no: str | None = None,
        customer_id: int | None = None,
        status: str | None = None,
    ) -> list[dict]:
        orders = await SalesOrderCRUD.get_list(
            session,
            tenant_id,
            sales_order_no,
            customer_id,
            status,
        )
        return [
            await cls._to_dict(session, tenant_id, order, include_lines=False)
            for order in orders
        ]

    @classmethod
    async def get_detail_service(
        cls,
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
    ) -> dict | None:
        order = await SalesOrderCRUD.get_by_id(session, tenant_id, order_id)
        if order is None:
            return None
        return await cls._to_dict(session, tenant_id, order)

    @staticmethod
    async def create_service(
        session: AsyncSession,
        tenant_id: str,
        data: SalesOrderCreateSchema,
    ) -> dict:
        order = await SalesOrderCRUD.create(session, tenant_id, data)
        return await SalesOrderService._to_dict(session, tenant_id, order)

    @classmethod
    async def update_service(
        cls,
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
        data: SalesOrderUpdateSchema,
    ) -> dict | None:
        order = await SalesOrderCRUD.update(session, tenant_id, order_id, data)
        if order is None:
            return None
        return await cls._to_dict(session, tenant_id, order)

    @classmethod
    async def deactivate_service(
        cls,
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
    ) -> dict | None:
        order = await SalesOrderCRUD.deactivate(session, tenant_id, order_id)
        if order is None:
            return None
        return await cls._to_dict(session, tenant_id, order)

    @staticmethod
    async def get_lines_service(
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
    ) -> list[dict] | None:
        if await SalesOrderCRUD.get_by_id(session, tenant_id, order_id) is None:
            return None
        lines = await SalesOrderCRUD.get_lines(session, tenant_id, order_id)
        return [SalesOrderService._line_to_dict(line) for line in lines]

    @staticmethod
    async def create_line_service(
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
        data: SalesOrderLineCreateSchema,
    ) -> dict:
        line = await SalesOrderCRUD.create_line(session, tenant_id, order_id, data)
        return SalesOrderService._line_to_dict(line)

    @staticmethod
    async def update_line_service(
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
        line_id: int,
        data: SalesOrderLineUpdateSchema,
    ) -> dict | None:
        line = await SalesOrderCRUD.update_line(
            session, tenant_id, order_id, line_id, data
        )
        return None if line is None else SalesOrderService._line_to_dict(line)

    @staticmethod
    async def deactivate_line_service(
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
        line_id: int,
    ) -> dict | None:
        line = await SalesOrderCRUD.deactivate_line(
            session, tenant_id, order_id, line_id
        )
        return None if line is None else SalesOrderService._line_to_dict(line)

    # ========================================================
    # 营销智能推荐系统对接
    # ========================================================

    @staticmethod
    def _normalize_order_nos(request: MarketingImportRequestSchema) -> list[str]:
        """归一化请求体里的订单号列表。"""
        if request.order_nos:
            return [n.strip() for n in request.order_nos if n and n.strip()]
        if request.sales_order_no:
            return [request.sales_order_no.strip()]
        return []

    @classmethod
    async def import_from_marketing_service(
        cls,
        session: AsyncSession,
        tenant_id: str,
        request: MarketingImportRequestSchema,
        user_id: int | None,
        user_name: str | None = None,
    ) -> MarketingImportResultSchema:
        """从营销智能推荐系统拉取拆单结果，upsert 落库到本地订单链路表。

        简化语义：单事务首个订单失败即终止（不实现逐单 savepoint），
        保证不会出现部分成功部分失败的脏状态。后续可演进为逐单 savepoint。
        """
        order_nos = cls._normalize_order_nos(request)
        if not order_nos:
            raise CustomException(
                msg="请求体未提供任何订单号", status_code=400
            )

        items: list[MarketingImportResultItemSchema] = []
        is_mock = MarketingClient._is_mock_mode()

        for order_no in order_nos:
            # 单订单处理：遇异常直接抛（简化语义，整体回滚）
            item = await cls._import_one_order(
                session, tenant_id, order_no, request.force, user_id, user_name, is_mock
            )
            items.append(item)

        success_count = sum(1 for i in items if i.success)
        failed_count = len(items) - success_count
        return MarketingImportResultSchema(
            items=items,
            total=len(items),
            success_count=success_count,
            failed_count=failed_count,
        )

    @classmethod
    async def _import_one_order(
        cls,
        session: AsyncSession,
        tenant_id: str,
        sales_order_no: str,
        force: bool,
        user_id: int | None,
        user_name: str | None,
        is_mock: bool,
    ) -> MarketingImportResultItemSchema:
        """处理单个订单的拉取 + 落库。"""
        mode = "MOCK" if is_mock else "LIVE"
        try:
            # 1. 拉取
            result = await MarketingClient.fetch_split_result(sales_order_no)

            # 2. 客户校验（复用现有 _check_customer）
            await SalesOrderCRUD._check_customer(
                session, tenant_id, result.customer_id
            )

            # 3. 已有批次拦截
            batch_count = await SalesOrderCRUD.marketing_count_active_batches(
                session, tenant_id, sales_order_no
            )
            if batch_count > 0 and not force:
                return MarketingImportResultItemSchema(
                    sales_order_no=sales_order_no,
                    success=False,
                    mode=mode,
                    message=(
                        f"订单已存在 {batch_count} 条未取消批次，"
                        f"请先取消已有批次或加 force=true 重新拉取"
                    ),
                )

            # 4. 查本地已有 sales_order
            existing = await SalesOrderCRUD.marketing_find_existing_order(
                session, tenant_id, sales_order_no
            )

            now = datetime.now(timezone.utc)
            tenant_name = await SalesOrderCRUD._tenant_name(session, tenant_id)

            # 5. 覆盖前删旧子表
            ignored_batch_warning = ""
            if existing is not None:
                try:
                    await SalesOrderCRUD.marketing_delete_children(
                        session, tenant_id, existing.id
                    )
                except Exception as e:
                    if batch_count > 0 and "foreign key" in str(e).lower():
                        # FK 阻止删除被批次引用的 production_order，
                        # 改为简化处理：放弃此订单覆盖，提示用户
                        return MarketingImportResultItemSchema(
                            sales_order_no=sales_order_no,
                            success=False,
                            mode=mode,
                            message=(
                                f"订单已有批次引用了生产订单，删除被外键阻止；"
                                f"请先在拆合缸界面取消相关批次后再拉取"
                            ),
                        )
                    raise

            # 6. upsert sales_order
            order = await SalesOrderCRUD.marketing_upsert_order(
                session, tenant_id, tenant_name, existing, result, user_id, now
            )

            # 7. insert lines
            line_no_to_id = await SalesOrderCRUD.marketing_insert_lines(
                session,
                tenant_id,
                tenant_name,
                order.id,
                result.lines,
                user_id,
                now,
            )

            # 8. insert production_orders
            po_id_map, po_count = (
                await SalesOrderCRUD.marketing_insert_production_orders(
                    session,
                    tenant_id,
                    tenant_name,
                    line_no_to_id,
                    result.lines,
                    user_id,
                    now,
                )
            )

            # 9. upsert route_bindings
            await SalesOrderCRUD.marketing_upsert_route_bindings(
                session,
                tenant_id,
                tenant_name,
                line_no_to_id,
                po_id_map,
                result.lines,
                user_id,
                user_name,
                now,
            )

            if batch_count > 0 and force:
                ignored_batch_warning = (
                    f"（已忽略 {batch_count} 条已存在批次）"
                )

            return MarketingImportResultItemSchema(
                sales_order_no=sales_order_no,
                success=True,
                mode=mode,
                message=(
                    f"导入成功{ignored_batch_warning}: "
                    f"sales_order_id={order.id}, "
                    f"line_count={len(result.lines)}, "
                    f"production_order_count={po_count}"
                ),
                sales_order_id=order.id,
                line_count=len(result.lines),
                production_order_count=po_count,
            )
        except CustomException as e:
            return MarketingImportResultItemSchema(
                sales_order_no=sales_order_no,
                success=False,
                mode=mode,
                message=f"{e.msg}",
            )
        except Exception as e:
            return MarketingImportResultItemSchema(
                sales_order_no=sales_order_no,
                success=False,
                mode=mode,
                message=f"导入失败: {type(e).__name__}: {e}",
            )


class OriginalOrderService:
    """ERP 原始订单查询服务（供 node-red 定时调用）。

    表由同步侧（Node-RED）维护：
    - 表名：public.xinlan_original_order
    - sync_status：1=待推送；只有 ERP 生产状态为已下达的明细可推送
    - id：递增主键，返回顺序按 id
    原始订单字段按表结构原样返回，并尝试通过 order_no 关联本地销售订单和客户；
    客户关联不存在时 customer_id/customer_name 返回 null。本服务为只读，不修改任何数据。
    """

    TABLE = "public.xinlan_original_order"
    STATUS_PENDING = 1
    STATUS_PUSHED = 2

    @classmethod
    async def get_pending_service(
        cls,
        session: AsyncSession,
        tenant_id: str,
        limit: int,
    ) -> list[dict]:
        """查询满足 ERP 准入条件的待推送明细。"""
        has_erp_status = await session.scalar(text("""
            SELECT EXISTS (
                SELECT 1 FROM pg_attribute
                WHERE attrelid = to_regclass('stg.stg_raw_x_customorderdetail')
                  AND attname = 'status' AND attnum > 0 AND NOT attisdropped
            )
        """))
        if not has_erp_status:
            # ERP 镜像尚未就绪时，无法核对生产状态的明细继续待推送。
            return []

        stmt = text(
            f"""
            SELECT
                o.*,
                so.customer_id AS customer_id,
                c.customer_name AS customer_name
            FROM {cls.TABLE} AS o
            LEFT JOIN public.xinlan_sales_order AS so
                ON so.sales_order_no = o.order_no AND so.tenant_id = o.tenant_id
            LEFT JOIN public.xinlan_customer AS c
                ON c.id = so.customer_id AND c.tenant_id = so.tenant_id
            WHERE o.sync_status = :pending
              AND o.tenant_id = :tenant
              AND EXISTS (
                  SELECT 1 FROM stg.stg_raw_x_customorderdetail d
                  WHERE trim(d.idkey) = NULLIF(trim(o.source_detail_key), '')
                    AND upper(trim(d.orderid)) = upper(trim(o.order_no))
                    AND d.src_factory = 'ERPUSER'
                    AND trim(d.status) = '已下达'
              )
            ORDER BY o.id
            LIMIT :limit
            """
        )
        result = await session.execute(
            stmt,
            {"pending": cls.STATUS_PENDING, "tenant": tenant_id, "limit": limit},
        )
        return [
            {
                key: float(value) if isinstance(value, Decimal) else value
                for key, value in dict(row).items()
            }
            for row in result.mappings().all()
        ]

    @classmethod
    async def confirm_pushed_service(
        cls,
        session: AsyncSession,
        tenant_id: str,
        order_nos: list[str],
        row_ids: list[int] | None = None,
    ) -> dict:
        """优先按实际推送行ID确认；旧订单号调用只允许单明细订单。

        幂等：已是 2 的订单号重复传入不会报错、也不会重复计数；
        表里不存在的订单号单独返回，便于调用方核对。
        """
        if row_ids:
            result = await session.execute(text(f"""
                UPDATE {cls.TABLE} SET sync_status=:pushed
                WHERE id=ANY(:ids) AND tenant_id=:tenant AND sync_status=:pending RETURNING order_no
            """), {"ids": list(set(row_ids)), "tenant": tenant_id,
                   "pending": cls.STATUS_PENDING, "pushed": cls.STATUS_PUSHED})
            rows = list(result)
            return {"updated_count": len(rows), "updated_order_nos": list(dict.fromkeys(r[0] for r in rows)),
                    "not_found_order_nos": []}
        if not order_nos:
            raise CustomException(msg="请传入实际成功推送的 row_ids")
        # Legacy callers may confirm a single-detail order. Never mark unseen sibling rows.
        ambiguous = await session.scalar(text(f"""
            SELECT count(*) FROM (SELECT order_no FROM {cls.TABLE}
              WHERE tenant_id=:tenant AND order_no=ANY(:nos)
              GROUP BY order_no HAVING count(*)>1) x
        """), {"tenant": tenant_id, "nos": order_nos})
        if ambiguous:
            raise CustomException(msg="多明细订单必须按 row_ids 确认，禁止按订单号批量标记")
        update_stmt = text(
            f"""
            UPDATE {cls.TABLE}
            SET sync_status = :pushed
            WHERE tenant_id = :tenant AND order_no IN :order_nos AND sync_status = :pending
            RETURNING order_no
            """
        ).bindparams(bindparam("order_nos", expanding=True))
        result = await session.execute(
            update_stmt,
            {
                "pushed": cls.STATUS_PUSHED,
                "pending": cls.STATUS_PENDING,
                "tenant": tenant_id,
                "order_nos": order_nos,
            },
        )
        updated = list(dict.fromkeys(row[0] for row in result))

        exist_stmt = text(
            f"SELECT DISTINCT order_no FROM {cls.TABLE} WHERE tenant_id = :tenant AND order_no IN :order_nos"
        ).bindparams(bindparam("order_nos", expanding=True))
        exist_result = await session.execute(
            exist_stmt, {"tenant": tenant_id, "order_nos": order_nos}
        )
        exist = {row[0] for row in exist_result}

        return {
            "updated_count": len(updated),
            "updated_order_nos": updated,
            "not_found_order_nos": [no for no in order_nos if no not in exist],
        }
