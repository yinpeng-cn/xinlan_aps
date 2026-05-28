"""AI调用治理（cloud_ai 简化版）菜单/权限初始化脚本

按照 Qoder_AI 简化版规格文档第10节生成菜单和18个权限码。

用法:
    cd backend
    python -m app.scripts.init_cloud_ai_menu
"""

from __future__ import annotations

import os
from uuid import uuid4
from typing import Any

from sqlalchemy import create_engine, text

from app.config.setting import get_settings


def _scalar(conn: Any, sql: str, params: dict | None = None) -> Any:
    return conn.execute(text(sql), params or {}).scalar()


def _upsert_menu(conn: Any, tenant_id: str, item: dict) -> int:
    """如果同路径菜单已存在则更新，否则插入，返回 menu id"""
    existing = _scalar(
        conn,
        "select id from sys_menu where tenant_id=:tenant_id and route_path=:route_path",
        {"tenant_id": tenant_id, "route_path": item["route_path"]},
    )
    if existing:
        conn.execute(
            text("""
                update sys_menu
                set name=:name, title=:title, type=:type, "order"=:order,
                    permission=:permission, icon=:icon, route_name=:route_name,
                    component_path=:component_path, redirect=:redirect,
                    hidden=:hidden, keep_alive=:keep_alive, always_show=:always_show,
                    parent_id=:parent_id, status='0', updated_time=now()
                where id=:id
            """),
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
                "description": item.get("description", "AI调用治理菜单"),
            },
        )
    )


def _assign_menus(conn: Any, tenant_id: str, menu_ids: list[int]) -> None:
    """将菜单分配给该租户下的所有角色（含全局角色）"""
    role_ids = [
        row[0]
        for row in conn.execute(
            text("select id from sys_role where (tenant_id=:tenant_id or tenant_id is null) and status='0'"),
            {"tenant_id": tenant_id},
        ).all()
    ]
    cnt = 0
    for role_id in role_ids:
        for menu_id in menu_ids:
            # 先检查是否已存在
            exists = conn.execute(
                text("SELECT 1 FROM sys_role_menus WHERE tenant_id=:t AND role_id=:r AND menu_id=:m"),
                {"t": tenant_id, "r": role_id, "m": menu_id},
            ).scalar()
            if not exists:
                conn.execute(
                    text("INSERT INTO sys_role_menus(tenant_id, role_id, menu_id) VALUES(:t, :r, :m)"),
                    {"t": tenant_id, "r": role_id, "m": menu_id},
                )
                cnt += 1
    if cnt:
        print(f"    新分配 {cnt} 条角色-菜单关联")
    else:
        print(f"    角色-菜单已是最新")


def seed_cloud_ai_menus(conn: Any, tenant_id: str) -> list[int]:
    """创建AI调用治理菜单树，返回所有创建的菜单ID"""
    created: list[int] = []

    # ========== 顶级目录：AI调用治理 ==========
    root = _upsert_menu(
        conn, tenant_id, {
            "name": "AI调用治理",
            "title": "AI调用治理",
            "type": 1, "order": 14,
            "permission": None,
            "icon": "Bolt",
            "route_name": "CloudAiPlatform",
            "route_path": "/cloud-ai",
            "component_path": None,
            "redirect": "/cloud-ai/providers",
            "hidden": False, "keep_alive": True, "always_show": True,
            "parent_id": None,
        }
    )
    created.append(root)

    # 子菜单列表: (parent, name_zh, route_name, title, path, permission, order, component)
    children_defs = [
        (root, "模型供应商管理",   "CloudAiProviders",       "模型供应商管理",     "/cloud-ai/providers",           "cloud_ai:provider:query",      1, "cloudAi/ProviderList"),
        (root, "模型端点管理",     "CloudAiEndpoints",       "模型端点管理",       "/cloud-ai/endpoints",           "cloud_ai:endpoint:query",      2, "cloudAi/EndpointList"),
        (root, "租户模型配置",     "CloudAiTenantModelConfig","租户模型配置",       "/cloud-ai/tenant-model-configs","cloud_ai:tenant-model-config:query", 3, "cloudAi/TenantModelConfig"),
        (root, "调用日志",         "CloudAiCallLogs",        "调用日志",           "/cloud-ai/call-logs",           "cloud_ai:call-log:query",      4, "cloudAi/CallLogList"),
        (root, "调用日统计",       "CloudAiCallStat",        "调用日统计",         "/cloud-ai/stat",                "cloud_ai:call-stat:query",     5, "cloudAi/CallStatDashboard"),
        (root, "接口测试",         "CloudAiInvokeTest",      "接口测试",           "/cloud-ai/invoke",              "cloud_ai:invoke:test",         6, "cloudAi/InvokeTest"),
        (root, "AI使用充值",       "CloudAiRecharge",        "AI使用充值",         "/cloud-ai/recharge",            "cloud_ai:recharge:query",      7, "cloudAi/AiRechargePage"),
    ]
    for parent_id, name_zh, route_name, title, route_path, permission, order, component_path in children_defs:
        created.append(
            _upsert_menu(conn, tenant_id, {
                "name": name_zh, "title": title, "type": 2, "order": order,
                "permission": permission, "icon": "Menu",
                "route_name": route_name, "route_path": route_path,
                "component_path": component_path,
                "redirect": None, "hidden": False, "keep_alive": True, "always_show": False,
                "parent_id": parent_id,
            })
        )

    # ========== 按钮级权限（type=3, hidden） ==========
    # 每个子菜单的按钮权限映射（权限码必须与前端 v-hasPerm 指令严格一致）
    button_defs: dict[int, list[tuple[str, str]]] = {
        created[1]: [  # 模型供应商管理
            ("cloud_ai:provider:create", "新增供应商"),
            ("cloud_ai:provider:update", "修改供应商"),
            ("cloud_ai:provider:delete", "删除供应商"),
            ("cloud_ai:provider:export", "导出供应商"),
        ],
        created[2]: [  # 模型端点管理
            ("cloud_ai:endpoint:create", "新增端点"),
            ("cloud_ai:endpoint:update", "修改端点"),
            ("cloud_ai:endpoint:test", "测试端点"),
            ("cloud_ai:endpoint:delete", "删除端点"),
        ],
        created[3]: [  # 租户模型配置
            ("cloud_ai:tenant_model:create", "新增租户模型配置"),
            ("cloud_ai:tenant_model:update", "修改租户模型配置"),
            ("cloud_ai:tenant_model:delete", "删除租户模型配置"),
        ],
        created[7]: [  # AI使用充值
            ("cloud_ai:recharge:create", "创建充值订单"),
            ("cloud_ai:recharge:approve", "审核充值订单"),
        ],
    }
    for parent_id, perms in button_defs.items():
        for idx, (perm, cn_name) in enumerate(perms, 1):
            created.append(
                _upsert_menu(conn, tenant_id, {
                    "name": cn_name,
                    "title": cn_name,
                    "type": 3, "order": idx,
                    "permission": perm,
                    "icon": None,
                    "route_name": None, "route_path": f"/__permission/{perm}",
                    "component_path": None,
                    "redirect": None,
                    "hidden": True, "keep_alive": False, "always_show": False,
                    "parent_id": parent_id,
                })
            )

    return created


def seed_quota_alert_template(conn: Any) -> None:
    """创建AI配额不足预警通知模板（含假的SMTP配置）"""
    existing = _scalar(
        conn,
        "select id from sys_notice_template where name=:name",
        {"name": "ai_quota_alert"},
    )
    if existing:
        print(f"    通知模板 'ai_quota_alert' 已存在 (id={existing})，跳过创建")
        return

    conn.execute(
        text("""
            insert into sys_notice_template
            (tenant_id, uuid, status, description, created_time, updated_time,
             name, type, title, content,
             smtp_host, smtp_port, smtp_sender, smtp_passcode, smtp_ssl)
            values
            ('1', :uuid, '0', 'AI配额不足预警邮件模板', now(), now(),
             'ai_quota_alert', 'email',
             'AI用量预警 - {{tenant_name}}',
             '<p>尊敬的 {{tenant_name}}，您好！您的AI模型端点 [{{endpoint_name}}] 剩余 {{remaining}} 次（共 {{total_limit}} 次），已低于预警阈值，请及时前往平台充值续费。预警时间：{{alert_time}}</p>',
             'smtp.example.com', 465, 'noreply@example.com', 'fake_passcode_replace_me', true)
        """),
        {"uuid": uuid4().hex},
    )
    print("    通知模板 'ai_quota_alert' 创建成功（SMTP配置为假，请按需修改）")


def seed_recharge_notice_template(conn: Any) -> None:
    existing = _scalar(
        conn,
        "select id from sys_notice_template where name=:name",
        {"name": "ai_recharge_notify"},
    )
    if existing:
        print(f"    通知模板 'ai_recharge_notify' 已存在 (id={existing})，跳过创建")
        return

    conn.execute(
        text("""
            insert into sys_notice_template
            (tenant_id, uuid, status, description, created_time, updated_time,
             name, type, title, content,
             smtp_host, smtp_port, smtp_sender, smtp_passcode, smtp_ssl)
            values
            ('1', :uuid, '0', 'AI使用充值邮件通知模板', now(), now(),
             'ai_recharge_notify', 'email',
             'AI使用充值通知 - {{tenant_name}}',
             '{{tenant_name}}于{{purchase_time}}购买了{{purchase_count}}次{{endpoint_name}}模型端点的使用次数，请尽快去给该租户进行激活。',
             'smtp.example.com', 465, 'noreply@example.com', 'fake_passcode_replace_me', true)
        """),
        {"uuid": uuid4().hex},
    )
    print("    通知模板 'ai_recharge_notify' 创建成功（SMTP配置为假，请按需修改）")


def seed_recharge_success_template(conn: Any) -> None:
    """创建充值成功通知给租户的模板"""
    existing = _scalar(
        conn,
        "select id from sys_notice_template where name=:name",
        {"name": "ai_recharge_success"},
    )
    if existing:
        print(f"    通知模板 'ai_recharge_success' 已存在 (id={existing})，跳过创建")
        return

    conn.execute(
        text("""
            insert into sys_notice_template
            (tenant_id, uuid, status, description, created_time, updated_time,
             name, type, title, content,
             smtp_host, smtp_port, smtp_sender, smtp_passcode, smtp_ssl)
            values
            ('1', :uuid, '0', 'AI使用充值成功通知模板（发送给租户）', now(), now(),
             'ai_recharge_success', 'email',
             '充值成功通知 - {{endpoint_name}}',
             '您购买的{{endpoint_name}}已充值{{purchase_count}}次成功，请登录平台查看。',
             'smtp.example.com', 465, 'noreply@example.com', 'fake_passcode_replace_me', true)
        """),
        {"uuid": uuid4().hex},
    )
    print("    通知模板 'ai_recharge_success' 创建成功（SMTP配置为假，请按需修改）")


def seed_quota_alert_param(conn: Any) -> None:
    """创建AI配额预警阈值系统参数"""
    existing = _scalar(
        conn,
        "select id from sys_param where config_key=:key",
        {"key": "ai_quota_alert_threshold"},
    )
    if existing:
        print(f"    系统参数 'ai_quota_alert_threshold' 已存在 (id={existing})，跳过创建")
        return

    conn.execute(
        text("""
            insert into sys_param
            (uuid, status, description, created_time, updated_time,
             config_name, config_key, config_value, config_type)
            values
            (:uuid, '0', 'AI配额预警阈值：当剩余调用次数小于等于该值时发送预警邮件', now(), now(),
             'AI配额预警阈值', 'ai_quota_alert_threshold', '5', true)
        """),
        {"uuid": uuid4().hex},
    )
    print("    系统参数 'ai_quota_alert_threshold' 创建成功（默认值：5）")


def main() -> None:
    os.environ.setdefault("ENVIRONMENT", "dev")
    settings = get_settings()
    engine = create_engine(settings.DB_URI)
    with engine.begin() as conn:
        # 获取所有启用的租户
        tenant_rows = conn.execute(
            text("select tenant_id from sys_tenant where status='0' order by id")
        ).all()
        tenant_ids = [row[0] for row in tenant_rows] if tenant_rows else ["1"]

        for tenant_id in tenant_ids:
            print(f">>> 初始化租户 {tenant_id} 的 AI 调用治理菜单...")
            menu_ids = seed_cloud_ai_menus(conn, tenant_id)
            print(f"    创建/更新了 {len(menu_ids)} 个菜单项")
            _assign_menus(conn, tenant_id, menu_ids)
            print(f"    菜单已分配给角色")

        # 创建充值通知模板
        print(">>> 初始化充值通知模板...")
        seed_recharge_notice_template(conn)

        # 创建配额预警通知模板
        print(">>> 初始化配额预警通知模板...")
        seed_quota_alert_template(conn)

        # 创建充值成功通知模板
        print(">>> 初始化充值成功通知模板...")
        seed_recharge_success_template(conn)

        # 创建配额预警阈值参数
        print(">>> 初始化配额预警阈值参数...")
        seed_quota_alert_param(conn)

    print("=== AI 调用治理菜单初始化完成（所有租户）===")


if __name__ == "__main__":
    main()
