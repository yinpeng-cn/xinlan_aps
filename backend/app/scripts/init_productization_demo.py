"""Create productization tables, menus and demo data.

Run from backend:
    python -m app.scripts.init_productization_demo
"""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import create_engine, text

from app.config.setting import get_settings
from app.core.database import create_tables

# Import models so SQLAlchemy metadata includes the new productization tables.
from app.plugin.module_admin.alert import model as alert_model  # noqa: F401
from app.plugin.module_admin.audit import model as audit_model  # noqa: F401
from app.plugin.module_admin.product_modules import model as product_module_model  # noqa: F401
from app.plugin.module_admin.tasks import model as task_model  # noqa: F401
from app.plugin.module_package.extension import model as extension_model  # noqa: F401
from app.plugin.module_package.registry import model as package_model  # noqa: F401
from app.plugin.module_product.image_design import model as image_model  # noqa: F401
from app.plugin.module_product.scheduling import model as scheduling_model  # noqa: F401


PRODUCTIZATION_COMPONENT = "productization/index"


def _scalar(conn: Any, sql: str, params: dict | None = None) -> Any:
    return conn.execute(text(sql), params or {}).scalar()


def _upsert_menu(conn: Any, tenant_id: str, item: dict) -> int:
    existing = _scalar(
        conn,
        "select id from sys_menu where tenant_id=:tenant_id and route_path=:route_path",
        {"tenant_id": tenant_id, "route_path": item["route_path"]},
    )
    if existing:
        conn.execute(
            text(
                """
                update sys_menu
                set name=:name, title=:title, type=:type, "order"=:order,
                    permission=:permission, icon=:icon, route_name=:route_name,
                    component_path=:component_path, redirect=:redirect,
                    hidden=:hidden, keep_alive=:keep_alive, always_show=:always_show,
                    parent_id=:parent_id, status='0', updated_time=now()
                where id=:id
                """
            ),
            {**item, "tenant_id": tenant_id, "id": existing},
        )
        return int(existing)

    return int(
        _scalar(
            conn,
            """
            insert into sys_menu
            (tenant_id, uuid, status, description, created_time, updated_time, name, type,
             "order", permission, icon, route_name, route_path, component_path, redirect,
             hidden, keep_alive, always_show, title, params, affix, parent_id)
            values
             (:tenant_id, :uuid, '0', :description, now(), now(),
             :name, :type, :order, :permission, :icon, :route_name, :route_path,
             :component_path, :redirect, :hidden, :keep_alive, :always_show, :title,
             '[]'::json, false, :parent_id)
            returning id
            """,
            {
                **item,
                "tenant_id": tenant_id,
                "uuid": uuid4().hex,
                "description": item.get("description"),
            },
        )
    )


def _insert_if_missing(conn: Any, table: str, tenant_id: str, key: str, value: str, data: dict) -> None:
    if table in {"sys_product_module", "sys_extension_point", "sys_extension_impl"}:
        exists = _scalar(conn, f"select id from {table} where {key}=:value", {"value": value})
    else:
        exists = _scalar(
            conn,
            f"select id from {table} where tenant_id=:tenant_id and {key}=:value",
            {"tenant_id": tenant_id, "value": value},
        )
    if exists:
        return
    columns = ["tenant_id", "uuid", "status", "created_time", "updated_time", *data.keys()]
    values = [
        ":tenant_id",
        ":uuid",
        "'0'",
        "now()",
        "now()",
        *[f":{name}" for name in data.keys()],
    ]
    conn.execute(
        text(f"insert into {table} ({', '.join(columns)}) values ({', '.join(values)})"),
        {"tenant_id": tenant_id, "uuid": uuid4().hex, **data},
    )


def _assign_menus(conn: Any, tenant_id: str, menu_ids: list[int]) -> None:
    role_ids = [
        row[0]
        for row in conn.execute(
            text("select id from sys_role where tenant_id=:tenant_id or tenant_id is null"),
            {"tenant_id": tenant_id},
        ).all()
    ]
    for role_id in role_ids:
        for menu_id in menu_ids:
            exists = _scalar(
                conn,
                "select 1 from sys_role_menus where tenant_id=:tenant_id and role_id=:role_id and menu_id=:menu_id",
                {"tenant_id": tenant_id, "role_id": role_id, "menu_id": menu_id},
            )
            if not exists:
                conn.execute(
                    text(
                        """
                        insert into sys_role_menus (tenant_id, role_id, menu_id)
                        values (:tenant_id, :role_id, :menu_id)
                        """
                    ),
                    {"tenant_id": tenant_id, "role_id": role_id, "menu_id": menu_id},
                )


def ensure_legacy_columns(conn: Any) -> None:
    """Add columns required by the productization layer to reused legacy tables."""

    statements = [
        "alter table sys_product_module add column if not exists tenant_id varchar(32)",
        "alter table sys_product_module add column if not exists uuid varchar(64)",
        "alter table sys_product_module add column if not exists category varchar(50)",
        "alter table sys_product_module add column if not exists entry_route varchar(200)",
        "alter table sys_product_module add column if not exists icon varchar(50)",
        "alter table sys_product_module add column if not exists version varchar(32)",
        "alter table sys_product_module add column if not exists module_status varchar(20)",
        "alter table sys_product_module add column if not exists owner_team varchar(100)",
        "alter table sys_product_module add column if not exists config json",
        "alter table sys_product_module add column if not exists frontend_module varchar(200)",
        "alter table sys_product_module add column if not exists api_prefix varchar(200)",
        "alter table sys_extension_point add column if not exists tenant_id varchar(32)",
        "alter table sys_extension_point add column if not exists uuid varchar(64)",
        "alter table sys_extension_point add column if not exists created_time timestamp",
        "alter table sys_extension_point add column if not exists updated_time timestamp",
        "alter table sys_extension_point add column if not exists point_code varchar(100)",
        "alter table sys_extension_point add column if not exists point_name varchar(120)",
        "alter table sys_extension_point add column if not exists module_code varchar(64)",
        "alter table sys_extension_point add column if not exists contract_name varchar(160)",
        "alter table sys_extension_point add column if not exists point_status varchar(20)",
        "alter table sys_extension_point add column if not exists fallback_policy varchar(20)",
        "alter table sys_extension_point add column if not exists input_schema json",
        "alter table sys_extension_point add column if not exists output_schema json",
        "alter table sys_extension_impl add column if not exists tenant_id varchar(32)",
        "alter table sys_extension_impl add column if not exists uuid varchar(64)",
        "alter table sys_extension_impl add column if not exists updated_time timestamp",
        "alter table sys_extension_impl add column if not exists point_code varchar(100)",
        "alter table sys_extension_impl add column if not exists package_code varchar(80)",
        "alter table sys_extension_impl add column if not exists impl_code varchar(120)",
        "alter table sys_extension_impl add column if not exists impl_status varchar(20)",
        "alter table sys_extension_impl add column if not exists tenant_override json",
        "alter table sch_work_order add column if not exists uuid varchar(64)",
        "alter table sch_work_order add column if not exists description text",
        "alter table sch_work_order add column if not exists created_id integer",
        "alter table sch_work_order add column if not exists updated_id integer",
        "alter table sch_work_order add column if not exists project_id integer",
        "alter table sch_work_order add column if not exists module_code varchar(64)",
        "alter table sch_work_order add column if not exists work_order_no varchar(80)",
        "alter table sch_work_order add column if not exists unit varchar(20)",
        "alter table sch_work_order add column if not exists due_time timestamp",
        "alter table sch_work_order add column if not exists business_status varchar(20)",
        "alter table sch_work_order add column if not exists dept_id integer",
        "alter table sch_work_order add column if not exists route_snapshot json",
        "alter table sys_alert_event add column if not exists uuid varchar(64)",
        "alter table sys_alert_event add column if not exists updated_time timestamp",
        "alter table sys_alert_event add column if not exists description text",
        "alter table sys_alert_event add column if not exists created_id integer",
        "alter table sys_alert_event add column if not exists updated_id integer",
        "alter table sys_alert_event add column if not exists content varchar(500)",
        "alter table sys_alert_event add column if not exists source_object varchar(120)",
        "alter table sys_alert_event add column if not exists handle_status varchar(20)",
        "alter table sys_alert_event add column if not exists trace_id varchar(64)",
        "alter table sys_alert_event add column if not exists alert_code varchar(64)",
        "alter table sys_alert_event add column if not exists message varchar(500)",
        "alter table sys_alert_event add column if not exists source varchar(50)",
        "alter table sys_alert_event add column if not exists payload json",
    ]
    for statement in statements:
        conn.execute(text(statement))


def seed_menus(conn: Any, tenant_id: str) -> list[int]:
    created: list[int] = []

    platform_root = _upsert_menu(
        conn,
        tenant_id,
        {
            "name": "ProductPlatform",
            "title": "产品化平台",
            "type": 1,
            "order": 30,
            "permission": None,
            "icon": "Monitor",
            "route_name": "ProductPlatform",
            "route_path": "/admin",
            "component_path": None,
            "redirect": "/admin/product-modules",
            "hidden": False,
            "keep_alive": True,
            "always_show": True,
            "parent_id": None,
        },
    )
    package_root = _upsert_menu(
        conn,
        tenant_id,
        {
            "name": "PackageCenter",
            "title": "定制包中心",
            "type": 1,
            "order": 40,
            "permission": None,
            "icon": "Box",
            "route_name": "PackageCenter",
            "route_path": "/package",
            "component_path": None,
            "redirect": "/package/list",
            "hidden": False,
            "keep_alive": True,
            "always_show": True,
            "parent_id": None,
        },
    )
    scheduling_root = _upsert_menu(
        conn,
        tenant_id,
        {
            "name": "Scheduling",
            "title": "智能排产",
            "type": 1,
            "order": 50,
            "permission": None,
            "icon": "Calendar",
            "route_name": "Scheduling",
            "route_path": "/product/scheduling",
            "component_path": None,
            "redirect": "/product/scheduling/index",
            "hidden": False,
            "keep_alive": True,
            "always_show": True,
            "parent_id": None,
        },
    )
    image_root = _upsert_menu(
        conn,
        tenant_id,
        {
            "name": "ImageDesign",
            "title": "印花自动生成",
            "type": 1,
            "order": 60,
            "permission": None,
            "icon": "Picture",
            "route_name": "ImageDesign",
            "route_path": "/product/image-design",
            "component_path": None,
            "redirect": "/product/image-design/index",
            "hidden": False,
            "keep_alive": True,
            "always_show": True,
            "parent_id": None,
        },
    )
    created.extend([platform_root, package_root, scheduling_root, image_root])

    children = [
        (platform_root, "ProductModules", "产品模块管理", "/admin/product-modules", "product:module:view", 1, "admin/product-modules/index"),
        (platform_root, "TaskCenter", "任务中心", "/admin/tasks", "product:module:view", 2, "admin/tasks/index"),
        (platform_root, "PlatformAudit", "审计日志", "/admin/audit", "product:module:view", 3, "admin/audit/index"),
        (platform_root, "AlertCenter", "告警事件", "/admin/alert", "product:module:view", 4, "admin/alert/index"),
        (package_root, "PackageList", "定制包管理", "/package/list", "package:registry:view", 1, "package/list/index"),
        (package_root, "ExtensionPoint", "扩展点管理", "/package/extension", "package:registry:view", 2, "package/extension/index"),
        (scheduling_root, "SchedulingIndex", "排产首页", "/product/scheduling/index", "scheduling:work_order:view", 1, "product/scheduling/index"),
        (scheduling_root, "SchedulingWorkOrders", "工单池", "/product/scheduling/work-orders", "scheduling:work_order:view", 2, "product/scheduling/index"),
        (scheduling_root, "SchedulingBatches", "排产批次", "/product/scheduling/plan-batches", "scheduling:plan:create", 3, "product/scheduling/index"),
        (scheduling_root, "SchedulingRun", "执行排产", "/product/scheduling/run", "scheduling:plan:solve", 4, "product/scheduling/index"),
        (scheduling_root, "SchedulingGantt", "甘特图", "/product/scheduling/gantt", "scheduling:work_order:view", 5, "product/scheduling/index"),
        (scheduling_root, "SchedulingReschedule", "动态重排", "/product/scheduling/reschedule", "scheduling:reschedule:execute", 6, "product/scheduling/index"),
        (scheduling_root, "SchedulingReport", "派工报工", "/product/scheduling/report-work", "scheduling:plan:confirm", 7, "product/scheduling/index"),
        (scheduling_root, "SchedulingAnalysis", "负荷分析", "/product/scheduling/analysis", "scheduling:work_order:view", 8, "product/scheduling/index"),
        (image_root, "ImageDesignIndex", "印花首页", "/product/image-design/index", "image_design:element:view", 1, "product/imageDesign/index"),
        (image_root, "ImageElements", "元素库", "/product/image-design/elements", "image_design:element:view", 2, "product/imageDesign/index"),
        (image_root, "ImageGenerate", "AI生成", "/product/image-design/generate", "image_design:generate:create", 3, "product/imageDesign/index"),
        (image_root, "ImageSchemes", "设计方案", "/product/image-design/schemes", "image_design:scheme:review", 4, "product/imageDesign/index"),
        (image_root, "ImageReview", "多版本评审", "/product/image-design/review", "image_design:scheme:review", 5, "product/imageDesign/index"),
        (image_root, "ImageOutput", "工艺输出", "/product/image-design/process-output", "image_design:process:export", 6, "product/imageDesign/index"),
        (image_root, "ImageHistory", "生成历史", "/product/image-design/history", "image_design:element:view", 7, "product/imageDesign/index"),
    ]
    for parent_id, name, title, route_path, permission, order, component_path in children:
        created.append(
            _upsert_menu(
                conn,
                tenant_id,
                {
                    "name": name,
                    "title": title,
                    "type": 2,
                    "order": order,
                    "permission": permission,
                    "icon": "Menu",
                    "route_name": name,
                    "route_path": route_path,
                    "component_path": component_path,
                    "redirect": None,
                    "hidden": False,
                    "keep_alive": True,
                    "always_show": False,
                    "parent_id": parent_id,
                },
            )
        )

    for permission in [
        "product:module:enable",
        "product:module:disable",
        "package:registry:enable",
        "package:registry:disable",
        "package:registry:rollback",
        "scheduling:plan:solve",
        "scheduling:plan:confirm",
        "scheduling:reschedule:execute",
        "image_design:element:upload",
        "image_design:generate:create",
        "image_design:scheme:review",
        "image_design:process:export",
    ]:
        created.append(
            _upsert_menu(
                conn,
                tenant_id,
                {
                    "name": permission.replace(":", "_"),
                    "title": permission,
                    "type": 3,
                    "order": 99,
                    "permission": permission,
                    "icon": None,
                    "route_name": None,
                    "route_path": f"/__permission/{permission}",
                    "component_path": None,
                    "redirect": None,
                    "hidden": True,
                    "keep_alive": False,
                    "always_show": False,
                    "parent_id": platform_root,
                },
            )
        )
    return created


def seed_business(conn: Any, tenant_id: str) -> None:
    now = datetime.now()
    tenant_suffix = "" if tenant_id == "756fd1bdbd9e414bb069dd67c8e296a1" else f"-{tenant_id[:4]}"
    modules = [
        ("scheduling", "智能排产", "/product/scheduling", "productization/index"),
        ("image_design", "印花自动生成", "/product/image-design", "productization/index"),
    ]
    for code, name, route, component in modules:
        _insert_if_missing(
            conn,
            "sys_product_module",
            tenant_id,
            "module_code",
            code,
            {
                "module_code": code,
                "module_name": name,
                "product_line": "ai_product",
                "category": "l1",
                "api_prefix": f"/product/{code.replace('_', '-')}",
                "menu_key": code,
                "frontend_module": component,
                "current_version": "1.0.0",
                "entry_route": f"{route}/index",
                "icon": "Menu",
                "version": "1.0.0",
                "module_status": "enabled",
                "tenant_enable_mode": "authorization",
                "dependencies": "{}",
                "owner_team": "产品化平台组",
                "config": "{}",
                "sort_order": 10,
            },
        )
        _insert_if_missing(
            conn,
            "sys_tenant_module_auth",
            tenant_id,
            "module_code",
            code,
            {
                "module_code": code,
                "auth_status": "enabled",
                "menu_root": route,
                "quota_config": '{"ai_monthly":500,"schedule_concurrency":3}',
            },
        )

    for code, module_code, name in [
        ("jingong_scheduling_strategy", "scheduling", "金工排产策略包"),
        ("printing_process_plugin", "image_design", "印花工艺参数包"),
        ("plm_adapter", "image_design", "PLM适配包"),
    ]:
        _insert_if_missing(
            conn,
            "sys_package_registry",
            tenant_id,
            "package_code",
            code,
            {
                "package_code": code,
                "package_name": name,
                "module_code": module_code,
                "version": "1.0.0",
                "package_status": "enabled",
                "file_name": f"{code}.zip",
                "deployed_version": "1.0.0",
                "rollback_version": "0.9.0",
                "config_schema": "{}",
                "runtime_config": "{}",
                "install_order": 10,
            },
        )

    for point_code, module_code, point_name in [
        ("scheduling.priority_rule", "scheduling", "排产优先级规则"),
        ("scheduling.resource_filter", "scheduling", "资源过滤规则"),
        ("image_design.prompt_builder", "image_design", "Prompt构建器"),
        ("image_design.plm_mapper", "image_design", "PLM字段映射"),
    ]:
        _insert_if_missing(
            conn,
            "sys_extension_point",
            tenant_id,
            "point_code",
            point_code,
            {
                "ep_code": point_code,
                "ep_name": point_name,
                "ep_description": point_name,
                "ep_interface": f"{point_code}.Contract",
                "ep_scope": "tenant",
                "product_line": module_code,
                "point_code": point_code,
                "point_name": point_name,
                "module_code": module_code,
                "contract_name": f"{point_code}.Contract",
                "default_impl": "standard",
                "point_status": "enabled",
                "fallback_policy": "standard",
                "input_schema": "{}",
                "output_schema": "{}",
                "sort_order": 10,
            },
        )
        point_id = _scalar(
            conn,
            "select id from sys_extension_point where point_code=:point_code",
            {"point_code": point_code},
        )
        _insert_if_missing(
            conn,
            "sys_extension_impl",
            tenant_id,
            "impl_code",
            f"{point_code}.demo",
            {
                "ep_id": point_id,
                "point_code": point_code,
                "package_id": None,
                "package_code": "jingong_scheduling_strategy"
                if module_code == "scheduling"
                else "printing_process_plugin",
                "impl_code": f"{point_code}.demo",
                "impl_name": f"{point_name}演示实现",
                "impl_class": f"plugins.{point_code}.DemoImpl",
                "impl_status": "enabled",
                "priority": "100",
                "config_json": "{}",
                "tenant_override": "{}",
            },
        )

    for idx in range(1, 4):
        _insert_if_missing(
            conn,
            "sys_project_instance",
            tenant_id,
            "project_code",
            f"PRJ-SCH-{idx:02d}{tenant_suffix}",
            {
                "project_code": f"PRJ-SCH-{idx:02d}{tenant_suffix}",
                "project_name": f"金工排产演示项目{idx}",
                "module_code": "scheduling",
                "owner_dept_id": None,
                "business_status": "running",
                "quota_config": '{"schedule_concurrency":3}',
                "started_time": now,
                "remark": "演示项目",
            },
        )

    for idx in range(1, 31):
        due = now + timedelta(days=idx % 12 + 1)
        work_order_no = f"WO-{idx:04d}{tenant_suffix}"
        _insert_if_missing(
            conn,
            "sch_work_order",
            tenant_id,
            "work_order_no",
            work_order_no,
            {
                "module_code": "scheduling",
                "order_no": work_order_no,
                "work_order_no": work_order_no,
                "product_code": f"P-{idx:04d}{tenant_suffix}",
                "product_name": f"精密结构件-{idx:02d}",
                "quantity": 80 + idx * 7,
                "unit": "件",
                "priority": 3 if idx % 9 == 0 else (2 if idx % 4 == 0 else 1),
                "due_date": due.date(),
                "due_time": due,
                "order_type": "standard",
                "source_system": "demo",
                "business_status": "pending" if idx % 5 else "released",
                "route_snapshot": '{"steps":["下料","机加工","检验"]}',
            },
        )

    for idx in range(1, 9):
        resource_code = f"MC-{idx:02d}{tenant_suffix}"
        _insert_if_missing(
            conn,
            "sch_resource",
            tenant_id,
            "resource_code",
            resource_code,
            {
                "module_code": "scheduling",
                "resource_code": resource_code,
                "resource_name": f"加工中心{idx}",
                "resource_type": "machine" if idx <= 5 else "worker",
                "capacity": 120 + idx * 10,
                "load_rate": 45 + idx * 5,
                "skill_tags": '{"skills":["cnc","inspection"]}',
            },
        )

    for idx in range(1, 7):
        task_id = f"task_seed_sch_{idx:02d}{tenant_suffix}"
        _insert_if_missing(
            conn,
            "sch_plan_batch",
            tenant_id,
            "batch_no",
            f"SCH-BATCH-{idx:03d}{tenant_suffix}",
            {
                "module_code": "scheduling",
                "batch_no": f"SCH-BATCH-{idx:03d}{tenant_suffix}",
                "batch_name": f"第{idx}批排产",
                "plan_status": "optimal" if idx % 2 else "feasible",
                "task_id": task_id,
                "algorithm_profile": '{"strategy":"standard"}',
            },
        )
        _insert_if_missing(
            conn,
            "sys_async_task",
            tenant_id,
            "task_id",
            task_id,
            {
                "task_id": task_id,
                "module_code": "scheduling",
                "task_type": "schedule_solve",
                "task_name": f"排产求解{idx}",
                "task_status": "success",
                "progress": 100,
                "trace_id": f"req_seed_sch_{idx:02d}",
                "request_payload": "{}",
                "result_payload": '{"status":"optimal"}',
            },
        )

    for idx in range(1, 21):
        start = now + timedelta(hours=idx * 2)
        gantt_work_order = f"WO-GT-{idx:04d}{tenant_suffix}"
        _insert_if_missing(
            conn,
            "sch_gantt_task",
            tenant_id,
            "work_order_no",
            gantt_work_order,
            {
                "module_code": "scheduling",
                "work_order_no": gantt_work_order,
                "operation_name": "机加工",
                "resource_code": f"MC-{idx % 5 + 1:02d}",
                "start_time": start,
                "end_time": start + timedelta(hours=2),
                "locked": "1" if idx % 6 == 0 else "0",
                "task_status": "planned",
            },
        )

    for idx in range(1, 26):
        element_code = f"EL-{idx:04d}{tenant_suffix}"
        _insert_if_missing(
            conn,
            "img_element",
            tenant_id,
            "element_code",
            element_code,
            {
                "module_code": "image_design",
                "element_code": element_code,
                "element_name": f"花型元素{idx}",
                "category": "flower" if idx % 2 else "geometry",
                "tags": '{"season":"SS","style":"modern"}',
                "object_path": f"tenant/{tenant_id}/module/image_design/elements/{element_code}.png",
                "feature_snapshot": '{"colors":["blue","green"],"embedding":"demo"}',
            },
        )

    for idx in range(1, 11):
        task_id = f"task_seed_img_{idx:02d}{tenant_suffix}"
        _insert_if_missing(
            conn,
            "img_generation_job",
            tenant_id,
            "task_id",
            task_id,
            {
                "module_code": "image_design",
                "task_id": task_id,
                "prompt": f"春夏花卉几何印花方案 {idx}",
                "model_version": "demo-diffusion-v1",
                "input_elements": '{"elements":["EL-0001","EL-0002"]}',
                "parameter_snapshot": '{"steps":20,"scale":7}',
                "job_status": "success",
                "result_object": f"tenant/{tenant_id}/module/image_design/generated/{task_id}.png",
            },
        )
        _insert_if_missing(
            conn,
            "sys_async_task",
            tenant_id,
            "task_id",
            task_id,
            {
                "task_id": task_id,
                "module_code": "image_design",
                "task_type": "ai_generate",
                "task_name": f"AI印花生成{idx}",
                "task_status": "success",
                "progress": 100,
                "trace_id": f"req_seed_img_{idx:02d}",
                "request_payload": "{}",
                "result_payload": '{"status":"generated"}',
            },
        )

    for idx in range(1, 13):
        scheme_code = f"SCM-{idx:04d}{tenant_suffix}"
        _insert_if_missing(
            conn,
            "img_design_scheme",
            tenant_id,
            "scheme_code",
            scheme_code,
            {
                "module_code": "image_design",
                "scheme_code": scheme_code,
                "scheme_name": f"印花方案{idx}",
                "current_version": f"v{idx % 3 + 1}",
                "scheme_status": "review" if idx % 4 == 0 else "approved",
                "preview_object": f"tenant/{tenant_id}/module/image_design/schemes/{scheme_code}.png",
                "review_summary": '{"score":88,"comments":2}',
            },
        )
        output_code = f"OUT-{idx:04d}{tenant_suffix}"
        _insert_if_missing(
            conn,
            "img_process_output",
            tenant_id,
            "output_code",
            output_code,
            {
                "module_code": "image_design",
                "scheme_code": scheme_code,
                "output_code": output_code,
                "colorway": "蓝绿套色",
                "output_object": f"tenant/{tenant_id}/module/image_design/output/{output_code}.zip",
                "plm_sync_status": "success" if idx % 5 else "failed",
                "plm_message": "同步完成" if idx % 5 else "字段映射缺失",
            },
        )

    for idx in range(1, 21):
        _insert_if_missing(
            conn,
            "sys_platform_audit_log",
            tenant_id,
            "trace_id",
            f"req_seed_audit_{idx:02d}{tenant_suffix}",
            {
                "module_code": "scheduling" if idx % 2 else "image_design",
                "user_id": 1,
                "action": "solve" if idx % 2 else "generate",
                "object_type": "task",
                "object_id": f"seed-{idx}",
                "result": "success",
                "trace_id": f"req_seed_audit_{idx:02d}{tenant_suffix}",
                "client_ip": "127.0.0.1",
                "duration_ms": 120 + idx,
                "detail": '{"source":"seed"}',
            },
        )

    for idx in range(1, 8):
        _insert_if_missing(
            conn,
            "sys_alert_event",
            tenant_id,
            "title",
            f"演示告警{idx}{tenant_suffix}",
            {
                "module_code": "scheduling" if idx % 2 else "image_design",
                "alert_code": f"ALERT-{idx:04d}{tenant_suffix}",
                "alert_level": "warning" if idx % 3 else "critical",
                "alert_type": "quota" if idx % 2 else "task_failed",
                "title": f"演示告警{idx}{tenant_suffix}",
                "message": "用于产品化平台首页和告警中心演示",
                "content": "用于产品化平台首页和告警中心演示",
                "source": "seed",
                "source_object": f"seed-{idx}",
                "handle_status": "open",
                "trace_id": f"req_seed_alert_{idx:02d}{tenant_suffix}",
                "payload": "{}",
            },
        )


async def main() -> None:
    os.environ.setdefault("ENVIRONMENT", "dev")
    await create_tables()
    settings = get_settings()
    engine = create_engine(settings.DB_URI)
    with engine.begin() as conn:
        ensure_legacy_columns(conn)
        tenant_ids = [
            row[0]
            for row in conn.execute(
                text("select tenant_id from sys_tenant where status='0' order by id")
            ).all()
        ]
        if not tenant_ids:
            raise RuntimeError("sys_tenant 中没有可用租户，无法初始化产品化演示数据")
        for tenant_id in tenant_ids:
            menu_ids = seed_menus(conn, tenant_id)
            _assign_menus(conn, tenant_id, menu_ids)
            seed_business(conn, tenant_id)

    print("产品化平台表、菜单和演示数据初始化完成")


if __name__ == "__main__":
    asyncio.run(main())
