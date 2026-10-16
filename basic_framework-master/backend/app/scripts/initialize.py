import asyncio
import json
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.path_conf import SCRIPT_DIR, SQL_DIR
from app.config.setting import settings
from app.core.database import async_db_session, async_engine, create_tables
from app.core.logger import log
from app.api.v1.module_system.dept.model import DeptModel
from app.api.v1.module_system.menu.model import MenuModel
class InitializeData:
    """
    初始化数据库和基础数据
    """

    def __init__(self) -> None:
        """
        初始化数据库和基础数据
        """
        # 先导入所有模型以确保 SQLAlchemy 元数据包含所有表
        from app.api.v1.module_system.dept.model import DeptModel
        from app.api.v1.module_system.dict.model import DictDataModel, DictTypeModel
        from app.api.v1.module_system.menu.model import MenuModel
        from app.api.v1.module_system.params.model import ParamsModel
        from app.api.v1.module_system.position.model import PositionModel
        from app.api.v1.module_system.role.model import RoleModel
        from app.api.v1.module_system.tenant.model import TenantModel
        from app.api.v1.module_system.user.model import UserModel, UserRolesModel
        from app.core.file_model import FileRecordModel
        from app.plugin.module_admin.tasks.model import AsyncTaskModel

        # 按照依赖关系排序：先创建基础表，再创建关联表
        self.prepare_init_models = [
            MenuModel,
            ParamsModel,
            DeptModel,
            RoleModel,
            DictTypeModel,
            DictDataModel,
            PositionModel,
            TenantModel,
            UserModel,
            UserRolesModel,
            FileRecordModel,
            AsyncTaskModel,
        ]

    async def __init_create_table(self) -> None:
        """
        初始化表结构（第一阶段）
        """
        try:
            # 使用引擎创建所有表
            # await drop_tables()
            await create_tables()
        except asyncio.exceptions.TimeoutError:
            log.error("❌️ 数据库表结构初始化超时")
            raise
        except Exception as e:
            log.error(f"❌️ 数据库表结构初始化失败: {e!s}")
            raise

    async def __init_data(self, db: AsyncSession) -> None:
        """
        初始化基础数据

        参数:
        - db (AsyncSession): 异步数据库会话。
        """
        # 存储字典类型数据的映射，用于后续字典数据的初始化
        dict_type_mapping = {}

        for model in self.prepare_init_models:
            table_name = model.__tablename__

            # 检查表中是否已经有数据
            count_result = await db.execute(select(func.count()).select_from(model))
            existing_count = count_result.scalar()
            if existing_count and existing_count > 0:
                log.warning(
                    f"⚠️  跳过 {table_name} 表数据初始化（表已存在 {existing_count} 条记录）"
                )
                continue

            data = await self.__get_data(table_name)
            if not data:
                log.warning(f"⚠️  跳过 {table_name} 表，无初始化数据")
                continue

            try:
                # 特殊处理具有嵌套 children 数据的表
                if table_name in ["sys_dept", "sys_menu"]:
                    # 获取对应的模型类
                    model_class = DeptModel if table_name == "sys_dept" else MenuModel
                    objs = self.__create_objects_with_children(data, model_class)
                    # 递归添加对象及其子对象
                    await self.__add_objects_with_children(db, objs, model_class)
                    log.info(f"✅️ 已向 {table_name} 表写入初始化数据")
                # 处理字典类型表，保存类型映射
                elif table_name == "sys_dict_type":
                    objs = []
                    for item in data:
                        obj = model(**item)
                        objs.append(obj)
                        dict_type_mapping[item["dict_type"]] = obj
                    # 添加字典类型到数据库并flush以获取自增ID
                    db.add_all(objs)
                    await db.flush()
                    log.info(f"✅️ 已向 {table_name} 表写入初始化数据")
                # 处理字典数据表，添加dict_type_id关联
                elif table_name == "sys_dict_data":
                    objs = []
                    for item in data:
                        dict_type = item.get("dict_type")
                        if dict_type in dict_type_mapping:
                            # 添加dict_type_id关联
                            item["dict_type_id"] = dict_type_mapping[dict_type].id
                        else:
                            log.warning(f"⚠️  未找到字典类型 {dict_type}，跳过该字典数据")
                            continue
                        objs.append(model(**item))
                else:
                    # 表为空，直接插入全部数据
                    objs = [model(**item) for item in data]
                    db.add_all(objs)
                    await db.flush()
                    log.info(f"✅️ 已向 {table_name} 表写入初始化数据")

            except Exception as e:
                log.error(f"❌️ 初始化 {table_name} 表数据失败: {e!s}")
                raise

    async def __cleanup_removed_business_menus(self, db: AsyncSession) -> None:
        """
        Delete menus that belonged to removed business modules.

        Dynamic frontend menus are loaded from sys_menu, so stale database rows can
        keep showing entries whose frontend/backend code has already been removed.
        """
        from app.api.v1.module_system.menu.model import MenuModel
        from app.api.v1.module_system.role.model import RoleMenusModel

        removed_titles = [
            "AI调用治理",
            "AI 调用治理",
            "模型供应商管理",
            "模型端点管理",
            "租户模型配置",
            "调用日志",
            "日度统计报表",
            "API调试台",
            "API 调试台",
            "账户充值",
        ]

        result = await db.execute(
            select(MenuModel.id).where(
                or_(
                    MenuModel.route_path.like("/cloud-ai%"),
                    MenuModel.route_path.like("/cloudAi%"),
                    MenuModel.component_path.like("cloudAi%"),
                    MenuModel.component_path.like("%/cloudAi/%"),
                    MenuModel.permission.like("cloud_ai%"),
                    MenuModel.permission.like("cloud-ai%"),
                    MenuModel.permission.like("cloudAi%"),
                    MenuModel.name.in_(removed_titles),
                    MenuModel.title.in_(removed_titles),
                )
            )
        )
        menu_ids = set(result.scalars().all())
        if not menu_ids:
            return

        while True:
            child_result = await db.execute(
                select(MenuModel.id).where(MenuModel.parent_id.in_(menu_ids))
            )
            child_ids = set(child_result.scalars().all()) - menu_ids
            if not child_ids:
                break
            menu_ids.update(child_ids)

        await db.execute(delete(RoleMenusModel).where(RoleMenusModel.menu_id.in_(menu_ids)))
        await db.execute(delete(MenuModel).where(MenuModel.id.in_(menu_ids)))
        log.info(f"Removed stale business menus and role links: {len(menu_ids)}")

    def __create_objects_with_children(self, data: list[dict], model_class: type) -> list:
        """
        通用递归创建对象函数，处理嵌套的 children 数据

        参数:
        - data (list[dict]): 包含嵌套 children 数据的列表。
        - model_class: 对应的 SQLAlchemy 模型类。

        返回:
        - list: 包含创建的对象的列表（顶级对象，子对象通过 _children_data 属性关联）。
        """
        objs = []
        for item in data:
            children_data = item.pop("children", [])
            obj = model_class(**item)
            obj._children_data = children_data
            objs.append(obj)
        return objs

    async def __add_objects_with_children(
        self, db: AsyncSession, objs: list, model_class: type
    ) -> None:
        """
        递归添加对象及其子对象到数据库

        参数:
        - db: 数据库会话
        - objs: 对象列表
        - model_class: 模型类
        """
        for obj in objs:
            # 添加当前对象
            db.add(obj)
            await db.flush()  # flush 以获取自增 ID
            
            # 处理子对象
            children_data = getattr(obj, "_children_data", [])
            if children_data:
                # 递归处理子对象
                child_objs = []
                for child_data in children_data:
                    child_data["parent_id"] = obj.id
                    grand_children = child_data.pop("children", [])
                    child_obj = model_class(**child_data)
                    child_obj._children_data = grand_children
                    child_objs.append(child_obj)
                
                # 递归添加子对象
                await self.__add_objects_with_children(db, child_objs, model_class)

    async def __get_data(self, filename: str) -> list[dict]:
        """
        读取初始化数据文件

        参数:
        - filename (str): 文件名（不包含扩展名）。

        返回:
        - list[dict]: 解析后的 JSON 数据列表。
        """
        json_path = SCRIPT_DIR / f"{filename}.json"
        if not json_path.exists():
            return []

        try:
            with open(json_path, encoding="utf-8") as f:
                return json.loads(f.read())
        except json.JSONDecodeError as e:
            log.error(f"❌️ 解析 {json_path} 失败: {e!s}")
            raise
        except Exception as e:
            log.error(f"❌️ 读取 {json_path} 失败: {e!s}")
            raise

    async def __init_sql_scripts(self) -> None:
        """
        执行 SQL 初始化脚本

        从 backend/sql/{database_type}/ 目录读取所有 .sql 文件并依次执行。
        脚本按文件名字母序执行，建议使用数字前缀控制顺序（如 01_init.sql）。
        所有 DDL 应使用 IF NOT EXISTS 保证幂等性。
        """
        if not settings.SQL_SCRIPT_ENABLE:
            log.info("ℹ️  SQL 脚本初始化已禁用 (SQL_SCRIPT_ENABLE=False)，跳过")
            return

        db_type = settings.DATABASE_TYPE
        sql_dir: Path = SQL_DIR / db_type

        if not sql_dir.exists() or not sql_dir.is_dir():
            log.info(f"ℹ️  SQL 脚本目录不存在: {sql_dir}，跳过 SQL 脚本初始化")
            return

        sql_files = sorted(sql_dir.glob("*.sql"))
        if not sql_files:
            log.info(f"ℹ️  SQL 脚本目录为空: {sql_dir}，跳过 SQL 脚本初始化")
            return

        for sql_file in sql_files:
            log.info(f"⚙️  正在执行 SQL 脚本: {sql_file.name}")
            try:
                content = sql_file.read_text(encoding="utf-8")
                if not content.strip():
                    log.warning(f"⚠️  SQL 脚本为空: {sql_file.name}，跳过")
                    continue

                # 使用同步引擎执行 DDL（避免 asyncpg 事务块问题）
                # 使用 exec_driver_sql 直接将 SQL 传递给驱动，支持多语句执行
                sync_engine = async_engine.sync_engine
                with sync_engine.connect() as conn:
                    conn.exec_driver_sql(content)
                    conn.commit()

                log.info(f"✅ SQL 脚本执行成功: {sql_file.name}")
            except Exception as e:
                # SQL 脚本执行失败不阻塞启动，仅记录警告
                log.warning(f"⚠️  SQL 脚本执行失败 [{sql_file.name}]: {e!s}")

    async def init_db(self) -> None:
        """
        执行完整初始化流程
        """
        # 1. 先通过 ORM 创建表结构
        await self.__init_create_table()

        # 2. 执行 SQL 初始化脚本（DDL 补充 + 种子数据）
        await self.__init_sql_scripts()

        # 3. 通过 JSON 初始化基础数据
        async with async_db_session() as session:
            async with session.begin():
                await self.__init_data(session)
                await self.__cleanup_removed_business_menus(session)
                # 代码维护的鑫兰 RBAC 词汇和默认授权：幂等补齐迁移库，
                # 不删除已有账号、角色授权或业务数据。
                from app.scripts.xinlan_rbac_seed import ensure_xinlan_rbac

                await ensure_xinlan_rbac(session)
                # 确保提交事务
                await session.commit()
