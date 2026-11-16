"""Idempotent RBAC seed for the Xinlan high-fidelity permission page.

This runs during application startup so a code deployment also brings the
required role/menu vocabulary to an existing migrated database. Existing role
links are preserved; only missing roles, menus and default links are added.
"""

import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.menu.model import MenuModel
from app.api.v1.module_system.role.model import RoleMenusModel, RoleModel
from app.api.v1.module_system.tenant.model import TenantModel
from app.api.v1.module_system.user.model import UserModel, UserRolesModel
from app.core.logger import log


TENANT_ID = "1"

ROLE_DEFINITIONS = (
    ("ADMIN", "系统管理员", 1, 4, "系统管理员：全部模块、全部数据与高风险操作"),
    ("PLAN_SUPERVISOR", "计划主管", 2, 4, "计划主管：排产审批、锁定解锁与计划规则维护"),
    ("PLANNER", "计划员", 3, 4, "计划员：辅助排程、正式排产与计划调整"),
    ("SALES", "销售员", 4, 2, "销售员：查看客户与订单相关排程数据"),
    ("WORKSHOP", "车间主任", 5, 3, "车间主任：查看本部门生产与资源排程"),
    ("MAINTENANCE", "维修员", 6, 3, "维修员：查看设备状态与维修相关数据"),
)

PERMISSION_DEFINITIONS = (
    ("module_xinlan:schedule:query", "查看全部排程", 3390),
    ("module_xinlan:schedule:generate", "执行辅助排程", 3391),
    ("module_xinlan:schedule:insert_analysis", "生成排产分析", 3392),
    ("module_xinlan:schedule:load", "加载排产方案", 3393),
    ("module_xinlan:schedule:confirm", "正式排产", 3394),
    ("module_xinlan:schedule:adjust", "异常事件处理/局部重排", 3395),
    ("module_xinlan:schedule:lock", "锁定计划", 3396),
    ("module_xinlan:schedule:unlock", "提交/审批解锁", 3397),
    ("module_xinlan:schedule:dispatch", "下发MES/导出派工", 3398),
    ("module_xinlan:customer:query", "查看客户主数据", 3399),
    ("module_xinlan:customer:update", "维护客户排产参数", 3400),
    # 钢筘页面首先调用 query；新增、修改、删除分别由对应接口校验。
    # 四项必须全部登记，否则页面能显示但打开或保存时会返回 403。
    ("module_xinlan:reed:query", "查询钢筘", 3400),
    ("module_xinlan:reed:create", "新增钢筘", 3401),
    ("module_xinlan:reed:update", "修改钢筘", 3402),
    ("module_xinlan:reed:delete", "删除钢筘", 3403),
    ("module_xinlan:sync:query", "执行数据同步", 3404),
    ("module_xinlan:process_route:update", "修改固定工艺映射", 3405),
    ("module_xinlan:process_route:create", "导入工艺路线", 3406),
    ("module_system:param:update", "修改系统设置", 3407),
    ("module_system:log:query", "查看审计日志", 3408),
    ("module_system:log:export", "导出审计日志", 3409),
    ("module_system:role:query", "查看角色", 3410),
    ("module_system:role:detail", "查看角色权限", 3411),
    ("module_system:role:create", "新增角色", 3412),
    ("module_system:role:update", "修改角色", 3413),
    ("module_system:role:delete", "删除角色", 3414),
    ("module_system:role:permission", "配置角色权限", 3415),
)

ROLE_GRANTS = {
    "PLAN_SUPERVISOR": {
        "module_xinlan:schedule:query",
        "module_xinlan:schedule:generate",
        "module_xinlan:schedule:insert_analysis",
        "module_xinlan:schedule:load",
        "module_xinlan:schedule:confirm",
        "module_xinlan:schedule:lock",
        "module_xinlan:schedule:unlock",
        "module_xinlan:schedule:dispatch",
        "module_xinlan:process_route:update",
        "module_system:log:query",
    },
    "PLANNER": {
        "module_xinlan:schedule:query",
        "module_xinlan:schedule:generate",
        "module_xinlan:schedule:insert_analysis",
        "module_xinlan:schedule:load",
        "module_xinlan:schedule:confirm",
        "module_xinlan:schedule:adjust",
        "module_xinlan:schedule:lock",
    },
    "SALES": {"module_xinlan:schedule:query", "module_xinlan:customer:query"},
    "WORKSHOP": {"module_xinlan:schedule:query", "module_xinlan:schedule:load"},
    "MAINTENANCE": {"module_xinlan:schedule:load"},
}

# 权限完整性清单。
#
# 这些权限来自后端 AuthPermission 装饰器以及前端实际调用的资源接口。
# 只在 sys_menu 中登记权限并不会自动给普通角色授权；ADMIN 会在下面统一获得
# 全部启用的按钮权限。把清单放在代码中，是为了让服务器部署时能够自动发现并
# 补齐“代码有接口、数据库没有权限菜单”的迁移缺口。
CODE_REQUIRED_PERMISSION_CODES = frozenset(
    {
        # system module
        "module_system:dept:create",
        "module_system:dept:delete",
        "module_system:dept:detail",
        "module_system:dept:patch",
        "module_system:dept:query",
        "module_system:dept:update",
        "module_system:dict_data:create",
        "module_system:dict_data:delete",
        "module_system:dict_data:detail",
        "module_system:dict_data:export",
        "module_system:dict_data:patch",
        "module_system:dict_data:query",
        "module_system:dict_data:update",
        "module_system:dict_type:create",
        "module_system:dict_type:delete",
        "module_system:dict_type:detail",
        "module_system:dict_type:export",
        "module_system:dict_type:patch",
        "module_system:dict_type:query",
        "module_system:dict_type:update",
        "module_system:log:delete",
        "module_system:log:detail",
        "module_system:log:export",
        "module_system:log:query",
        "module_system:menu:create",
        "module_system:menu:delete",
        "module_system:menu:detail",
        "module_system:menu:patch",
        "module_system:menu:update",
        "module_system:notice:create",
        "module_system:notice:delete",
        "module_system:notice:detail",
        "module_system:notice:export",
        "module_system:notice:patch",
        "module_system:notice:query",
        "module_system:notice:update",
        "module_system:notice_template:create",
        "module_system:notice_template:delete",
        "module_system:notice_template:detail",
        "module_system:notice_template:patch",
        "module_system:notice_template:query",
        "module_system:notice_template:update",
        "module_system:oauth:create",
        "module_system:oauth:delete",
        "module_system:oauth:detail",
        "module_system:oauth:patch",
        "module_system:oauth:query",
        "module_system:oauth:update",
        "module_system:param:create",
        "module_system:param:delete",
        "module_system:param:detail",
        "module_system:param:export",
        "module_system:param:query",
        "module_system:param:update",
        "module_system:param:upload",
        "module_system:position:create",
        "module_system:position:delete",
        "module_system:position:detail",
        "module_system:position:export",
        "module_system:position:patch",
        "module_system:position:query",
        "module_system:position:update",
        "module_system:role:create",
        "module_system:role:delete",
        "module_system:role:detail",
        "module_system:role:export",
        "module_system:role:patch",
        "module_system:role:permission",
        "module_system:role:query",
        "module_system:role:update",
        "module_system:task:query",
        "module_system:tenant:create",
        "module_system:tenant:delete",
        "module_system:tenant:detail",
        "module_system:tenant:patch",
        "module_system:tenant:query",
        "module_system:tenant:update",
        "module_system:user:create",
        "module_system:user:delete",
        "module_system:user:detail",
        "module_system:user:download",
        "module_system:user:export",
        "module_system:user:import",
        "module_system:user:patch",
        "module_system:user:query",
        "module_system:user:update",
        # Xinlan module
        "module_xinlan:backup:create",
        "module_xinlan:backup:download",
        "module_xinlan:backup:query",
        "module_xinlan:backup:verify",
        "module_xinlan:beam:create",
        "module_xinlan:beam:delete",
        "module_xinlan:beam:query",
        "module_xinlan:beam:update",
        "module_xinlan:calendar:create",
        "module_xinlan:calendar:delete",
        "module_xinlan:calendar:query",
        "module_xinlan:calendar:update",
        "module_xinlan:customer:create",
        "module_xinlan:customer:delete",
        "module_xinlan:customer:query",
        "module_xinlan:customer:update",
        "module_xinlan:equipment_fault:query",
        "module_xinlan:operation:create",
        "module_xinlan:operation:delete",
        "module_xinlan:operation:query",
        "module_xinlan:operation:update",
        "module_xinlan:order:create",
        "module_xinlan:order:delete",
        "module_xinlan:order:query",
        "module_xinlan:order:update",
        "module_xinlan:process_operation:create",
        "module_xinlan:process_operation:delete",
        "module_xinlan:process_operation:query",
        "module_xinlan:process_operation:update",
        "module_xinlan:process_precedence:create",
        "module_xinlan:process_precedence:delete",
        "module_xinlan:process_precedence:query",
        "module_xinlan:process_precedence:update",
        "module_xinlan:process_route:create",
        "module_xinlan:process_route:delete",
        "module_xinlan:process_route:query",
        "module_xinlan:process_route:update",
        "module_xinlan:reed:create",
        "module_xinlan:reed:delete",
        "module_xinlan:reed:query",
        "module_xinlan:reed:update",
        "module_xinlan:resource_mapping:create",
        "module_xinlan:resource_mapping:delete",
        "module_xinlan:resource_mapping:query",
        "module_xinlan:resource_mapping:update",
        "module_xinlan:yarn:create",
        "module_xinlan:yarn:query",
        "module_xinlan:yarn:update",
        "module_xinlan:schedule:dispatch",
    }
)


def _permission_definitions_with_integrity_manifest() -> tuple[tuple[str, str, int], ...]:
    """合并高保真页面定义与后端接口清单，且保持顺序稳定。"""
    definitions = {permission: (permission, title, order) for permission, title, order in PERMISSION_DEFINITIONS}
    next_order = max(order for _, _, order in PERMISSION_DEFINITIONS) + 1
    for permission in sorted(CODE_REQUIRED_PERMISSION_CODES):
        if permission not in definitions:
            definitions[permission] = (
                permission,
                f"权限：{permission}",
                next_order,
            )
            next_order += 1
    return tuple(definitions.values())


async def _ensure_page_menu_tree(db: AsyncSession) -> dict[str, MenuModel]:
    """补齐页面菜单树，避免迁移库已有少量菜单时跳过整份 sys_menu 种子。"""
    data_path = Path(__file__).parent / "data" / "sys_menu.json"
    if not data_path.exists():
        return {}
    source = json.loads(data_path.read_text(encoding="utf-8"))
    result = await db.execute(
        select(MenuModel).where(MenuModel.tenant_id == TENANT_ID)
    )
    existing = {
        str(menu.route_path): menu
        for menu in result.scalars().all()
        if menu.route_path
    }

    async def ensure(items: list[dict], parent: MenuModel | None = None) -> None:
        for item in items:
            if item.get("type") not in (1, 2, 4) or not item.get("route_path"):
                continue
            route_path = str(item["route_path"])
            menu = existing.get(route_path)
            if menu is None:
                menu = MenuModel(
                    tenant_id=TENANT_ID,
                    uuid=f"system-page-{route_path.strip('/').replace('/', '-') or 'root'}",
                    name=item.get("name") or item.get("title") or route_path,
                    type=item.get("type", 2),
                    order=item.get("order", 999),
                    permission=item.get("permission"),
                    icon=item.get("icon"),
                    route_name=item.get("route_name"),
                    route_path=route_path,
                    component_path=item.get("component_path"),
                    redirect=item.get("redirect"),
                    hidden=bool(item.get("hidden", False)),
                    keep_alive=bool(item.get("keep_alive", True)),
                    always_show=bool(item.get("always_show", False)),
                    title=item.get("title"),
                    params=item.get("params"),
                    affix=bool(item.get("affix", False)),
                    status=item.get("status", "0"),
                    description="初始化页面菜单（幂等补齐）",
                    parent_id=parent.id if parent else None,
                )
                db.add(menu)
                await db.flush()
                existing[route_path] = menu
            else:
                # 迁移库中部分带路由的页面被错误初始化成按钮(type=3)，
                # 前端会过滤按钮，导致页面菜单消失。按代码拥有的页面种子
                # 恢复页面类型和展示字段；不删除、不覆盖业务权限授予。
                menu.type = item.get("type", menu.type)
                if item.get("name"):
                    menu.name = item["name"]
                if item.get("title"):
                    menu.title = item["title"]
                if item.get("icon") is not None:
                    menu.icon = item["icon"]
                if item.get("route_name"):
                    menu.route_name = item["route_name"]
                if item.get("component_path"):
                    menu.component_path = item["component_path"]
                if item.get("redirect") is not None:
                    menu.redirect = item["redirect"]
                menu.hidden = bool(item.get("hidden", menu.hidden))
                menu.keep_alive = bool(item.get("keep_alive", menu.keep_alive))
                menu.always_show = bool(item.get("always_show", menu.always_show))
                menu.affix = bool(item.get("affix", menu.affix))
                if parent and menu.parent_id != parent.id:
                    menu.parent_id = parent.id
            await ensure(item.get("children") or [], menu)

    await ensure(source)
    return existing


async def ensure_xinlan_rbac(db: AsyncSession) -> None:
    """Create/update the code-owned RBAC vocabulary without clearing grants."""
    # 迁移库可能只有业务表，sys_tenant 却为空。所有登录、角色和菜单查询都
    # 依赖这个基础租户，因此不能只依赖一次性的 postgres_init.sql。
    tenant_result = await db.execute(
        select(TenantModel).where(TenantModel.tenant_id == TENANT_ID)
    )
    tenant = tenant_result.scalars().first()
    if tenant is None:
        tenant = TenantModel(
            id=1,
            tenant_id=TENANT_ID,
            status="0",
            description="默认租户",
            name="玖蕴智能",
            code="JIUYUN",
            order=1,
            contact_name="管理员",
            contact_phone="1582112620",
            email="admin@example.com",
            address="默认地址",
        )
        db.add(tenant)
        await db.flush()
        log.warning("⚠️ sys_tenant 缺失，已自动恢复默认租户 tenant_id=%s", TENANT_ID)
    elif tenant.status != "0":
        tenant.status = "0"

    # 先恢复目录/页面节点，再补权限按钮。这样迁移库即使已有一部分 sys_menu，
    # 也不会只剩“菜单管理”一个页面，动态路由树能够完整生成。
    await _ensure_page_menu_tree(db)

    roles: dict[str, RoleModel] = {}
    for code, name, order, data_scope, description in ROLE_DEFINITIONS:
        result = await db.execute(
            select(RoleModel).where(
                RoleModel.tenant_id == TENANT_ID,
                RoleModel.code == code,
            )
        )
        role = result.scalars().first()
        if role is None:
            role = RoleModel(
                tenant_id=TENANT_ID,
                name=name,
                code=code,
                order=order,
                data_scope=data_scope,
                status="0",
                description=description,
            )
            db.add(role)
            await db.flush()
        else:
            role.name = name
            role.order = order
            role.status = "0"
            if not role.description:
                role.description = description
        roles[code] = role

    menus: dict[str, MenuModel] = {}
    permission_definitions = _permission_definitions_with_integrity_manifest()
    for permission, title, order in permission_definitions:
        result = await db.execute(
            select(MenuModel)
            .where(
                MenuModel.tenant_id == TENANT_ID,
                MenuModel.permission == permission,
            )
            .order_by(MenuModel.id)
        )
        menu = result.scalars().first()
        if menu is None:
            menu = MenuModel(
                tenant_id=TENANT_ID,
                uuid=f"xinlan-rbac-{permission.replace(':', '-')}",
                name="Xinlan" + "".join(part.title() for part in permission.split(":")[-2:]),
                title=title,
                type=3,
                order=order,
                permission=permission,
                hidden=True,
                keep_alive=False,
                always_show=False,
                affix=False,
                status="0",
                description="代码维护的鑫兰高保真角色权限",
            )
            db.add(menu)
            await db.flush()
        else:
            # 页面菜单（type 1/2）自带同名 permission 时不能降级成按钮权限：
            # 一旦改成 type=3，动态路由就不再生成，页面会从侧边栏消失。
            if menu.type == 3:
                menu.title = title
                menu.order = order
                menu.status = "0"
        menus[permission] = menu

    # 系统管理员拥有全部启用的按钮权限；其他角色只补齐代码定义的默认权限。
    for role_code, role in roles.items():
        if role_code == "ADMIN":
            result = await db.execute(
                select(MenuModel.id).where(
                    MenuModel.tenant_id == TENANT_ID,
                    MenuModel.type == 3,
                    MenuModel.status == "0",
                )
            )
            menu_ids = set(result.scalars().all())
        else:
            menu_ids = {
                menus[permission].id
                for permission in ROLE_GRANTS.get(role_code, set())
                if permission in menus
            }
        if not menu_ids:
            continue
        result = await db.execute(
            select(RoleMenusModel.menu_id).where(
                RoleMenusModel.tenant_id == TENANT_ID,
                RoleMenusModel.role_id == role.id,
            )
        )
        existing = set(result.scalars().all())
        db.add_all(
            RoleMenusModel(tenant_id=TENANT_ID, role_id=role.id, menu_id=menu_id)
            for menu_id in sorted(menu_ids - existing)
        )

    # 迁移旧库时可能只保留了用户和角色，却丢失 sys_user_roles。
    # 仅针对默认管理员账号补回 ADMIN 绑定；不改变密码、不覆盖其他用户角色。
    admin_role = roles["ADMIN"]
    admin_result = await db.execute(
        select(UserModel).where(
            UserModel.tenant_id == TENANT_ID,
            UserModel.username == "admin",
        )
    )
    admin_user = admin_result.scalars().first()
    if admin_user is not None:
        # 默认管理员必须保持超级管理员身份；不修改密码及其他用户。
        admin_user.is_superuser = True
        role_result = await db.execute(
            select(UserRolesModel.role_id).where(
                UserRolesModel.tenant_id == TENANT_ID,
                UserRolesModel.user_id == admin_user.id,
            )
        )
        user_role_ids = set(role_result.scalars().all())
        if admin_role.id not in user_role_ids:
            db.add(
                UserRolesModel(
                    tenant_id=TENANT_ID,
                    user_id=admin_user.id,
                    role_id=admin_role.id,
                )
            )

    await db.flush()

    # 启动时做一次完整性审计。由于上面的补齐在同一事务中执行，正常情况下
    # 这里应全部为 0；如果以后有人新增接口权限却忘记更新菜单模型，日志会直接
    # 暴露缺失项，而不是等用户点击页面后才遇到 403。
    required_permissions = {permission for permission, _, _ in permission_definitions}
    menu_result = await db.execute(
        select(MenuModel.permission).where(
            MenuModel.tenant_id == TENANT_ID,
            MenuModel.permission.in_(required_permissions),
            MenuModel.status == "0",
        )
    )
    registered_permissions = {permission for permission in menu_result.scalars().all() if permission}
    missing_menu_permissions = sorted(required_permissions - registered_permissions)

    admin_grant_result = await db.execute(
        select(MenuModel.permission)
        .join(
            RoleMenusModel,
            (RoleMenusModel.menu_id == MenuModel.id)
            & (RoleMenusModel.tenant_id == TENANT_ID)
            & (RoleMenusModel.role_id == roles["ADMIN"].id),
        )
        .where(
            MenuModel.tenant_id == TENANT_ID,
            MenuModel.permission.in_(required_permissions),
            MenuModel.status == "0",
        )
    )
    admin_permissions = {permission for permission in admin_grant_result.scalars().all() if permission}
    missing_admin_permissions = sorted(required_permissions - admin_permissions)

    if missing_menu_permissions or missing_admin_permissions:
        log.error(
            "❌ 鑫兰 RBAC 完整性检查失败: missing_menu=%s missing_admin=%s",
            missing_menu_permissions,
            missing_admin_permissions,
        )
    else:
        log.info(
            "✅ 鑫兰 RBAC 已同步并通过完整性检查: required=%d admin_grants=%d",
            len(required_permissions),
            len(admin_permissions),
        )
