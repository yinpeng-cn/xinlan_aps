"""Idempotent RBAC seed for the Xinlan high-fidelity permission page.

This runs during application startup so a code deployment also brings the
required role/menu vocabulary to an existing migrated database. Existing role
links are preserved; only missing roles, menus and default links are added.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.menu.model import MenuModel
from app.api.v1.module_system.role.model import RoleMenusModel, RoleModel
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
    ("module_xinlan:customer:query", "查看客户主数据", 3398),
    ("module_xinlan:customer:update", "维护客户排产参数", 3399),
    ("module_xinlan:reed:update", "维护钢筘", 3400),
    ("module_xinlan:sync:query", "执行数据同步", 3401),
    ("module_xinlan:process_route:update", "修改固定工艺映射", 3402),
    ("module_xinlan:process_route:create", "导入工艺路线", 3403),
    ("module_system:param:update", "修改系统设置", 3404),
    ("module_system:log:query", "查看审计日志", 3405),
    ("module_system:log:export", "导出审计日志", 3406),
    ("module_system:role:query", "查看角色", 3407),
    ("module_system:role:detail", "查看角色权限", 3408),
    ("module_system:role:create", "新增角色", 3409),
    ("module_system:role:update", "修改角色", 3410),
    ("module_system:role:delete", "删除角色", 3411),
    ("module_system:role:permission", "配置角色权限", 3412),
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


async def ensure_xinlan_rbac(db: AsyncSession) -> None:
    """Create/update the code-owned RBAC vocabulary without clearing grants."""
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
    for permission, title, order in PERMISSION_DEFINITIONS:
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
            menu.title = title
            menu.order = order
            menu.type = 3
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

    await db.flush()
    log.info("✅ 鑫兰角色与权限菜单已按代码幂等同步")
