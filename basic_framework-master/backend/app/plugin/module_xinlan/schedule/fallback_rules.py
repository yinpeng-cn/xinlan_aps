"""Explicit compatibility defaults; malformed configuration never becomes zero."""
from decimal import Decimal, InvalidOperation
from app.core.exceptions import CustomException


def configured_minutes(value, default, label="工序缓冲"):
    if value is None or isinstance(value, str) and not value.strip():
        return default, "系统默认值"
    try:
        number=Decimal(str(value))
        if not number.is_finite() or number < 0 or number != number.to_integral_value():
            raise ValueError()
        return int(number), "配置值（产品排程参数）"
    except (InvalidOperation, ValueError, TypeError):
        raise CustomException(msg=f"{label}必须为非负整数分钟，不能用默认值掩盖无效配置", status_code=400)
