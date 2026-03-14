# 后端 API 测试用例说明

本文档介绍后端 API 接口测试用例的组织结构和使用方法。

## 测试目录结构

```
backend/tests/
├── __init__.py              # Pytest 配置文件
├── conftest.py              # 测试配置文件
├── utils.py                 # 测试工具类
├── test_user_management.py  # 用户管理模块测试
├── test_role_management.py  # 角色管理模块测试
├── test_menu_management.py  # 菜单管理模块测试
├── test_dept_management.py  # 部门管理模块测试
├── test_dict_management.py  # 字典管理模块测试
├── test_system_others.py    # 其他系统模块测试 (通知、日志、岗位、参数、认证)
├── test_schedule_module.py  # 辅助排程模块测试 (核心业务)
└── test_other_plugins.py    # 其他插件模块测试 (应用、监控、数据、推荐等)
```

## 测试用例覆盖的模块

### 1. 系统管理模块 (module_system)

#### 用户管理 (`test_user_management.py`)
- ✅ 获取用户列表
- ✅ 获取用户详情
- ✅ 创建用户
- ✅ 更新用户
- ✅ 删除用户
- ✅ 重置用户密码
- ✅ 修改用户状态
- ✅ 分配角色给用户
- ✅ 获取用户角色列表
- ✅ 批量导入用户
- ✅ 导出用户

#### 角色管理 (`test_role_management.py`)
- ✅ 获取角色列表
- ✅ 获取角色详情
- ✅ 创建角色
- ✅ 更新角色
- ✅ 删除角色
- ✅ 分配菜单权限
- ✅ 获取角色菜单列表
- ✅ 修改角色状态

#### 菜单管理 (`test_menu_management.py`)
- ✅ 获取菜单树
- ✅ 获取菜单列表
- ✅ 获取菜单详情
- ✅ 创建菜单
- ✅ 更新菜单
- ✅ 删除菜单
- ✅ 修改菜单状态

#### 部门管理 (`test_dept_management.py`)
- ✅ 获取部门树
- ✅ 获取部门列表
- ✅ 获取部门详情
- ✅ 创建部门
- ✅ 更新部门
- ✅ 删除部门
- ✅ 修改部门状态

#### 字典管理 (`test_dict_management.py`)
- ✅ 获取字典列表
- ✅ 获取字典详情
- ✅ 创建字典
- ✅ 更新字典
- ✅ 删除字典
- ✅ 修改字典状态

#### 其他系统功能 (`test_system_others.py`)
- **通知管理**: 获取列表、创建通知
- **日志管理**: 操作日志、登录日志
- **岗位管理**: 获取列表、创建岗位
- **参数管理**: 获取列表、创建参数
- **认证模块**: 登录、登出、获取用户信息、刷新 token

### 2. 辅助排程模块 (module_schedule)

`test_schedule_module.py` - 核心业务模块，包含以下子功能:

#### 仪表盘 (Dashboard)
- ✅ 获取统计数据
- ✅ 获取实时预警
- ✅ 获取设备负荷分布

#### 方案管理 (Scenario)
- ✅ 获取方案列表
- ✅ 创建方案
- ✅ 更新方案
- ✅ 删除方案
- ✅ 设置当前方案

#### 订单管理 (Order)
- ✅ 获取订单列表
- ✅ 获取订单详情
- ✅ 导入订单

#### 物料管理 (Material)
- ✅ 获取物料列表
- ✅ 创建物料

#### 主数据管理 (Master Data)
- ✅ 获取设备列表
- ✅ 获取工序列表
- ✅ 获取客户列表

#### 排程执行 (Schedule Execute)
- ✅ 开始排程
- ✅ 停止排程
- ✅ 获取排程状态

#### 甘特图 (Gantt)
- ✅ 获取甘特图数据
- ✅ 获取甘特图订单数据

#### 历史记录 (History)
- ✅ 获取历史列表
- ✅ 恢复历史记录
- ✅ 删除历史记录

#### 任务管理 (Task)
- ✅ 获取任务列表
- ✅ 获取任务详情
- ✅ 取消任务

#### 急单管理 (Rush Order)
- ✅ 获取急单列表
- ✅ 添加急单

#### 故障管理 (Fault)
- ✅ 获取故障列表
- ✅ 上报故障

#### 审核管理 (Audit)
- ✅ 获取审核列表
- ✅ 审核通过
- ✅ 审核拒绝

#### 配置管理 (Config)
- ✅ 获取配置
- ✅ 更新配置

### 3. 其他插件模块 (test_other_plugins.py)

#### 应用模块 (Application)
- AI 应用列表
- 任务列表
- 我的应用列表

#### 监控模块 (Monitor)
- 系统监控
- 服务器监控
- 数据库监控
- 缓存监控

#### 数据模块 (Data)
- 数据源管理
- 连接测试

#### 推荐模块 (Recommend)
- 推荐数据获取

#### 统计模块 (Statistics)
- 生产统计
- 订单统计
- 设备统计

#### 工艺模块 (Process)
- 工艺路线管理

#### 代码生成器 (Generator)
- 表列表获取
- 代码预览
- 代码生成

#### 示例模块 (Example)
- 示例管理

#### 仪表盘模块 (Dashboard)
- 数据获取
- 图表数据

#### GPU 推理模块
- 推理任务管理

## 使用方法

### 1. 安装测试依赖

确保已安装 pytest 和相关依赖:

```bash
cd backend
pip install pytest pytest-asyncio httpx fastapi
```

### 2. 运行测试

#### 运行所有测试
```bash
python run_tests.py -v
```

或直接使用 pytest:
```bash
pytest tests/ -v
```

#### 运行特定模块的测试
```bash
# 运行用户管理模块测试
python run_tests.py test_user_management.py -v

# 运行排程模块测试
python run_tests.py test_schedule_module.py -v

# 运行特定测试类
pytest tests/test_user_management.py::TestUserManagement -v

# 运行特定测试用例
pytest tests/test_user_management.py::TestUserManagement::test_create_user -v
```

#### 生成覆盖率报告
```bash
# 终端输出覆盖率
python run_tests.py --cov

# 生成 HTML 报告
python run_tests.py --cov --html
```

查看 HTML 报告：打开 `backend/htmlcov/index.html`

### 3. 自定义测试配置

编辑 `tests/conftest.py` 可以自定义:
- 数据库连接
- JWT 密钥
- Token 过期时间
- 管理员密码等

### 4. 测试工具类

`tests/utils.py` 提供了测试数据工厂:

```python
from tests.utils import TestDataFactory, generate_random_email

# 创建用户测试数据
user_data = TestDataFactory.create_user_data(
    username="test_user",
    email=generate_random_email()
)

# 创建角色测试数据
role_data = TestDataFactory.create_role_data(
    name="test_role"
)

# 创建菜单测试数据
menu_data = TestDataFactory.create_menu_data(
    title="test_menu"
)
```

## 测试前置条件

### 1. 数据库准备

测试需要连接到实际数据库或使用内存数据库。在 `tests/conftest.py` 中配置:

```python
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"
```

### 2. 认证 Token

大部分接口需要认证。需要在测试前获取 token:

```python
@pytest.fixture
async def auth_headers(client: AsyncClient) -> dict:
    """获取认证请求头"""
    login_data = {"username": "admin", "password": "admin123"}
    response = await client.post("/api/v1/system/auth/login", json=login_data)
    token = response.json()["data"]["token"]
    return {"Authorization": f"Bearer {token}"}
```

### 3. 测试数据清理

建议在每个测试用例执行后清理测试数据:

```python
@pytest.fixture
async def setup_test_data(db_session):
    """创建测试数据"""
    # 创建数据
    test_data = create_test_data()
    yield test_data
    # 清理数据
    await delete_test_data(test_data)
```

## 编写新的测试用例

### 测试用例模板

```python
"""
模块名称测试用例
"""
import pytest
from httpx import AsyncClient

from tests.utils import TestDataFactory


class TestModuleName:
    """模块测试类"""
    
    @pytest.mark.asyncio
    async def test_function_name(self, client: AsyncClient, auth_headers: dict):
        """测试功能描述"""
        # 准备测试数据
        test_data = TestDataFactory.create_xxx_data()
        
        # 发送请求
        response = await client.post(
            "/api/v1/module/endpoint",
            headers=auth_headers,
            json=test_data
        )
        
        # 断言响应状态码
        assert response.status_code == 200
        
        # 断言响应数据
        data = response.json()
        assert data["code"] == 200
        assert "expected_field" in data["data"]
```

### 最佳实践

1. **测试隔离**: 每个测试用例应该独立，不依赖其他测试的结果
2. **数据清理**: 测试完成后清理创建的测试数据
3. **明确断言**: 使用清晰的断言语句
4. **测试命名**: 使用描述性的测试函数名
5. **异常测试**: 同时测试正常和异常情况

## 常见问题

### Q1: 测试失败提示找不到数据库
**解决方案**: 检查 `tests/conftest.py` 中的数据库配置，确保使用测试数据库。

### Q2: 认证失败 401
**解决方案**: 确保 `auth_headers` fixture 正确获取了 token。

### Q3: 异步测试警告
**解决方案**: 确保所有测试函数都使用了 `@pytest.mark.asyncio` 装饰器。

### Q4: 如何测试文件上传接口
**解决方案**: 使用 `files` 参数:

```python
with open("test_file.xlsx", "rb") as f:
    response = await client.post(
        "/api/v1/upload",
        headers=auth_headers,
        files={"file": f}
    )
```

## 持续集成

可以在 CI/CD 流程中运行测试:

```yaml
# GitHub Actions 示例
name: Tests

on: [push, pull_request]

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v2
      
      - name: Set up Python
        uses: actions/setup-python@v2
        with:
          python-version: 3.10
      
      - name: Install dependencies
        run: |
          cd backend
          pip install -r requirements.txt
      
      - name: Run tests
        run: |
          cd backend
          python run_tests.py --cov
```

## 测试覆盖率目标

建议覆盖率达到:
- 行覆盖率：≥ 80%
- 分支覆盖率：≥ 70%
- 关键业务逻辑：100%

## 更新日志

- 2026-03-14: 创建完整的测试用例集合
  - 系统管理模块：~60 个测试用例
  - 辅助排程模块：~50 个测试用例
  - 其他插件模块：~30 个测试用例
  - 总计：~140 个测试用例

## 联系方式

如有问题或建议，请联系开发团队。
