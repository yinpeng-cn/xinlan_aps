"""
测试工具类
提供通用的测试辅助方法
"""
import random
import string
from datetime import datetime, timedelta
from typing import Any


def generate_random_string(length: int = 10) -> str:
    """生成随机字符串"""
    return "".join(random.choices(string.ascii_letters + string.digits, k=length))


def generate_random_email() -> str:
    """生成随机邮箱"""
    return f"{generate_random_string(8)}@test.com"


def generate_random_phone() -> str:
    """生成随机手机号"""
    return f"1{random.randint(1000000000, 9999999999)}"


def generate_test_password() -> str:
    """生成测试密码"""
    return "Test@123456"


def create_future_datetime(days: int = 7) -> datetime:
    """创建未来时间"""
    return datetime.now() + timedelta(days=days)


def create_past_datetime(days: int = 7) -> datetime:
    """创建过去时间"""
    return datetime.now() - timedelta(days=days)


def create_test_data(model_class: type | None = None, **kwargs) -> dict[str, Any]:
    """
    创建测试数据
    
    Args:
        model_class: 模型类
        **kwargs: 额外的数据
        
    Returns:
        测试数据字典
    """
    # 基础的测试数据模板
    test_data = {
        "created_at": datetime.now(),
        "updated_at": datetime.now(),
    }
    
    # 更新额外数据
    test_data.update(kwargs)
    
    return test_data


class TestDataFactory:
    """测试数据工厂"""
    
    @staticmethod
    def create_user_data(
        username: str | None = None,
        email: str | None = None,
        phone: str | None = None,
        **kwargs
    ) -> dict:
        """创建用户测试数据"""
        return create_test_data(
            username=username or f"user_{generate_random_string(6)}",
            email=email or generate_random_email(),
            phone=phone or generate_random_phone(),
            password=generate_test_password(),
            status=1,
            **kwargs
        )
    
    @staticmethod
    def create_role_data(
        name: str | None = None,
        **kwargs
    ) -> dict:
        """创建角色测试数据"""
        return create_test_data(
            name=name or f"role_{generate_random_string(6)}",
            description="测试角色",
            status=1,
            **kwargs
        )
    
    @staticmethod
    def create_dept_data(
        name: str | None = None,
        **kwargs
    ) -> dict:
        """创建部门测试数据"""
        return create_test_data(
            name=name or f"dept_{generate_random_string(6)}",
            description="测试部门",
            status=1,
            **kwargs
        )
    
    @staticmethod
    def create_menu_data(
        title: str | None = None,
        path: str | None = None,
        **kwargs
    ) -> dict:
        """创建菜单测试数据"""
        return create_test_data(
            title=title or f"menu_{generate_random_string(6)}",
            path=path or f"/test/{generate_random_string(6)}",
            type=1,
            status=1,
            **kwargs
        )
    
    @staticmethod
    def create_dict_data(
        label: str | None = None,
        value: str | None = None,
        **kwargs
    ) -> dict:
        """创建字典测试数据"""
        return create_test_data(
            label=label or f"label_{generate_random_string(6)}",
            value=value or generate_random_string(6),
            status=1,
            **kwargs
        )
    
    @staticmethod
    def create_notice_data(
        title: str | None = None,
        **kwargs
    ) -> dict:
        """创建通知测试数据"""
        return create_test_data(
            title=title or f"notice_{generate_random_string(6)}",
            content="测试通知内容",
            status=1,
            notice_type=1,
            **kwargs
        )
