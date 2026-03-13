from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base_model import ModelMixin


class ScheduleWorkshop(ModelMixin):
    """车间表"""

    __tablename__ = "schedule_workshop"
    __table_args__ = (
        Index("idx_workshop_code", "code", unique=True),
        {"comment": "车间表"},
    )

    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, comment="车间编码")
    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="车间名称")
    description: Mapped[str | None] = mapped_column(Text, nullable=True, comment="描述")


class ScheduleProductionLine(ModelMixin):
    """生产线表"""

    __tablename__ = "schedule_production_line"
    __table_args__ = (
        Index("idx_line_code", "code", unique=True),
        Index("idx_line_workshop", "workshop_code"),
        {"comment": "生产线表"},
    )

    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, comment="生产线编码")
    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="生产线名称")
    workshop_code: Mapped[str] = mapped_column(String(32), nullable=False, comment="所属车间编码")
    description: Mapped[str | None] = mapped_column(Text, nullable=True, comment="描述")


class ScheduleEquipment(ModelMixin):
    """设备表"""

    __tablename__ = "schedule_equipment"
    __table_args__ = (
        Index("idx_equipment_code", "code", unique=True),
        Index("idx_equipment_line", "line_code"),
        {"comment": "设备表"},
    )

    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, comment="设备编码")
    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="设备名称")
    line_code: Mapped[str] = mapped_column(String(32), nullable=False, comment="所属生产线编码")
    type: Mapped[str] = mapped_column(String(32), nullable=False, comment="设备类型: 染色/织造")
    fixed_product: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="固定产品编码")
    capacity_per_hour: Mapped[float] = mapped_column(Float, default=100.0, comment="每小时产能")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否启用")
    is_fault: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否故障")


class ScheduleProduct(ModelMixin):
    """产品表"""

    __tablename__ = "schedule_product"
    __table_args__ = (
        Index("idx_product_code", "code", unique=True),
        {"comment": "产品表"},
    )

    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, comment="产品编码")
    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="产品名称")
    spec: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="规格")
    unit: Mapped[str] = mapped_column(String(16), default="米", comment="单位")


class ScheduleMaterial(ModelMixin):
    """物料表"""

    __tablename__ = "schedule_material"
    __table_args__ = (
        Index("idx_material_code", "code", unique=True),
        {"comment": "物料表"},
    )

    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, comment="物料编码")
    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="物料名称")
    current_stock: Mapped[float] = mapped_column(Float, default=0.0, comment="当前库存")
    safety_stock: Mapped[float] = mapped_column(Float, default=0.0, comment="安全库存")
    in_transit: Mapped[float] = mapped_column(Float, default=0.0, comment="在途数量")
    eta_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, comment="预计到货日期")


class ScheduleCustomer(ModelMixin):
    """客户表"""

    __tablename__ = "schedule_customer"
    __table_args__ = (
        Index("idx_customer_code", "code", unique=True),
        {"comment": "客户表"},
    )

    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, comment="客户编码")
    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="客户名称")
    level: Mapped[str] = mapped_column(String(8), default="C", comment="客户等级: A/B/C")


class ScheduleOrder(ModelMixin):
    """订单表"""

    __tablename__ = "schedule_order"
    __table_args__ = (
        Index("idx_order_no", "order_no", unique=True),
        Index("idx_order_status", "status"),
        Index("idx_order_customer", "customer_code"),
        {"comment": "订单表"},
    )

    order_no: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, comment="订单编号")
    customer_code: Mapped[str] = mapped_column(String(32), nullable=False, comment="客户编码")
    customer_name: Mapped[str] = mapped_column(String(128), nullable=False, comment="客户名称")
    customer_level: Mapped[str] = mapped_column(String(8), default="C", comment="客户等级")
    product_code: Mapped[str] = mapped_column(String(32), nullable=False, comment="产品编码")
    product_name: Mapped[str] = mapped_column(String(128), nullable=False, comment="产品名称")
    quantity: Mapped[float] = mapped_column(Float, nullable=False, comment="订单数量")
    delivery_date: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="交货日期")
    amount: Mapped[float] = mapped_column(Float, default=0.0, comment="订单金额")
    priority_score: Mapped[float] = mapped_column(Float, default=0.0, comment="优先级得分")
    material_ready: Mapped[bool] = mapped_column(Boolean, default=False, comment="物料是否齐套")
    status: Mapped[str] = mapped_column(String(16), default="pending", comment="状态: pending/scheduled/completed")
    process_type: Mapped[str] = mapped_column(String(16), default="dyeing", comment="工序类型: dyeing/weaving")
    scheduled_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, comment="排程日期")


class ScheduleTask(ModelMixin):
    """任务表"""

    __tablename__ = "schedule_task"
    __table_args__ = (
        Index("idx_task_order", "order_no"),
        Index("idx_task_equipment", "equipment_code"),
        Index("idx_task_scenario", "scenario_id"),
        {"comment": "任务表"},
    )

    order_no: Mapped[str] = mapped_column(String(32), nullable=False, comment="订单编号")
    order_id: Mapped[int] = mapped_column(Integer, nullable=False, comment="订单ID")
    equipment_code: Mapped[str] = mapped_column(String(32), nullable=False, comment="设备编码")
    equipment_name: Mapped[str] = mapped_column(String(128), nullable=False, comment="设备名称")
    process_type: Mapped[str] = mapped_column(String(16), nullable=False, comment="工序类型")
    planned_start: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="计划开始时间")
    planned_end: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="计划结束时间")
    quantity: Mapped[float] = mapped_column(Float, nullable=False, comment="任务数量")
    priority_score: Mapped[float] = mapped_column(Float, default=0.0, comment="优先级得分")
    conflict: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否有冲突")
    conflict_reason: Mapped[str | None] = mapped_column(Text, nullable=True, comment="冲突原因")
    violation: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否违规(固定匹配)")
    violation_reason: Mapped[str | None] = mapped_column(Text, nullable=True, comment="违规原因")
    scenario_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="所属方案ID")
    depends_on: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="依赖任务ID列表,逗号分隔")
    status: Mapped[str] = mapped_column(String(16), default="planned", comment="状态: planned/started/completed")


class ScheduleScenario(ModelMixin):
    """方案表"""

    __tablename__ = "schedule_scenario"
    __table_args__ = (
        Index("idx_scenario_name", "name"),
        {"comment": "方案表"},
    )

    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="方案名称")
    description: Mapped[str | None] = mapped_column(Text, nullable=True, comment="方案描述")
    params_json: Mapped[str | None] = mapped_column(Text, nullable=True, comment="排程参数JSON")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否启用")
    is_current: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否为当前方案")


class ScheduleAuditLog(ModelMixin):
    """审计日志表"""

    __tablename__ = "schedule_audit_log"
    __table_args__ = (
        Index("idx_audit_task", "task_id"),
        Index("idx_audit_user", "user_id"),
        Index("idx_audit_time", "created_time"),
        {"comment": "审计日志表"},
    )

    task_id: Mapped[int] = mapped_column(Integer, nullable=False, comment="任务ID")
    order_no: Mapped[str] = mapped_column(String(32), nullable=False, comment="订单编号")
    operation_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="操作类型")
    operation_desc: Mapped[str] = mapped_column(Text, nullable=False, comment="操作描述")
    old_value: Mapped[str | None] = mapped_column(Text, nullable=True, comment="旧值")
    new_value: Mapped[str | None] = mapped_column(Text, nullable=True, comment="新值")
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, comment="操作用户ID")
    user_name: Mapped[str] = mapped_column(String(64), nullable=False, comment="操作用户名")
    is_violation: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否违规操作")


class ScheduleEquipmentFault(ModelMixin):
    """设备故障表"""

    __tablename__ = "schedule_equipment_fault"
    __table_args__ = (
        Index("idx_fault_equipment", "equipment_code"),
        {"comment": "设备故障表"},
    )

    equipment_code: Mapped[str] = mapped_column(String(32), nullable=False, comment="设备编码")
    start_time: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="故障开始时间")
    end_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, comment="故障结束时间")
    reason: Mapped[str | None] = mapped_column(Text, nullable=True, comment="故障原因")
    is_resolved: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否已解决")


class ScheduleMaterialAlert(ModelMixin):
    """物料预警表"""

    __tablename__ = "schedule_material_alert"
    __table_args__ = (
        Index("idx_alert_order", "order_no"),
        {"comment": "物料预警表"},
    )

    order_no: Mapped[str] = mapped_column(String(32), nullable=False, comment="订单编号")
    product_code: Mapped[str] = mapped_column(String(32), nullable=False, comment="产品编码")
    material_code: Mapped[str] = mapped_column(String(32), nullable=False, comment="物料编码")
    material_name: Mapped[str] = mapped_column(String(128), nullable=False, comment="物料名称")
    required_qty: Mapped[float] = mapped_column(Float, nullable=False, comment="需求数量")
    available_qty: Mapped[float] = mapped_column(Float, nullable=False, comment="可用数量")
    gap_qty: Mapped[float] = mapped_column(Float, nullable=False, comment="缺口数量")
    eta_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, comment="预计齐套日期")


class ScheduleHistoryRecord(ModelMixin):
    """历史记录表"""

    __tablename__ = "schedule_history_record"
    __table_args__ = (
        Index("idx_history_product", "product_code"),
        {"comment": "历史排程记录表"},
    )

    scenario_id: Mapped[int] = mapped_column(Integer, nullable=False, comment="方案ID")
    product_code: Mapped[str] = mapped_column(String(32), nullable=False, comment="产品编码")
    product_name: Mapped[str] = mapped_column(String(128), nullable=False, comment="产品名称")
    order_scale: Mapped[str] = mapped_column(String(16), nullable=False, comment="订单规模: small/medium/large")
    scenario_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="场景类型")
    solution: Mapped[str] = mapped_column(Text, nullable=False, comment="处理方案")
    result: Mapped[str] = mapped_column(Text, nullable=False, comment="结果")
    success: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否成功")
    tags: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="标签,逗号分隔")


class ScheduleConfig(ModelMixin):
    """排程配置表"""

    __tablename__ = "schedule_config"
    __table_args__ = (
        Index("idx_config_key", "config_key", unique=True),
        {"comment": "排程配置表"},
    )

    config_key: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, comment="配置键")
    config_value: Mapped[str] = mapped_column(String(512), nullable=False, comment="配置值")
    config_type: Mapped[str] = mapped_column(String(16), default="string", comment="配置类型: string/number/json")
    description: Mapped[str | None] = mapped_column(Text, nullable=True, comment="描述")
