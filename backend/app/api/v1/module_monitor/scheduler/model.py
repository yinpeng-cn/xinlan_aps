"""
任务调度模型 - 持久化任务配置
"""

from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import ModelMixin, UserMixin


class SysScheduler(ModelMixin, UserMixin):
    """
    系统定时任务模型

    用于管理定时任务的元数据，与 APScheduler 的 apscheduler_jobs 表配合使用：
    - apscheduler_jobs: APScheduler 内部使用，存储任务执行状态
    - sys_scheduler: 业务层使用，存储任务配置和描述信息
    """

    __tablename__ = "sys_scheduler"
    __table_args__ = {"comment": "系统定时任务表"}

    # 任务基本信息
    job_id: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        nullable=False,
        index=True,
        comment="任务ID(唯一标识)",
    )
    job_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="任务名称",
    )
    job_group: Mapped[str] = mapped_column(
        String(50),
        default="default",
        nullable=False,
        comment="任务分组",
    )

    # 任务执行配置
    job_type: Mapped[str] = mapped_column(
        String(20),
        default="cron",
        nullable=False,
        comment="任务类型(cron:定时执行, interval:间隔执行, once:一次性)",
    )
    cron_expression: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="Cron表达式(6位: 秒 分 时 日 月 周)",
    )
    interval_seconds: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="间隔秒数(interval类型使用)",
    )

    # 任务执行目标
    func_path: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
        comment="执行函数路径(如: app.tasks.example_task)",
    )
    func_args: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="函数参数(JSON格式)",
    )
    func_kwargs: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="函数关键字参数(JSON格式)",
    )

    # 任务状态
    job_status: Mapped[str] = mapped_column(
        String(10),
        default="0",
        nullable=False,
        comment="任务状态(0:正常 1:暂停)",
    )

    # 执行统计
    exec_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="执行次数",
    )
    exec_success_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="成功次数",
    )
    exec_fail_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="失败次数",
    )
    last_exec_time: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
        comment="最后执行时间",
    )
    last_exec_result: Mapped[str | None] = mapped_column(
        String(10),
        nullable=True,
        comment="最后执行结果(0:成功 1:失败)",
    )
    last_exec_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="最后执行消息",
    )

    def __repr__(self) -> str:
        return f"<SysScheduler {self.job_id}: {self.job_name}>"
