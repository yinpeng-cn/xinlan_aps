"""Xinlan 排产就绪性（资源齐套 + 设备完备）响应模型。

本模块只提供接口文档用的响应结构，判定逻辑全部在 ``service`` 里用裸 SQL 完成，
不引入任何 ORM model，避免和 ``schedule`` / ``production_batch`` 的模型定义耦合。
"""

from typing import Literal

from pydantic import BaseModel, Field

# 检查项状态：ok 通过、warn 警告（不阻断）、bad 阻断
CheckState = Literal["ok", "warn", "bad"]
# 检查项等级：hard 硬阻断、soft 仅提示（不阻断）
CheckLevel = Literal["hard", "soft"]
# 9 个检查项的 key 与中文名，供接口文档与前端对齐
CHECK_KEYS: tuple[tuple[str, str], ...] = (
    ("tech", "技术工艺卡"),
    ("task", "任务完整性"),
    ("yarn", "原纱供给"),
    ("dye_machine", "染色资源"),
    ("beam", "织轴需求"),
    ("reed", "钢筘资源"),
    ("material_weave", "经纬纱库存"),
    ("weave_machine", "织造资源"),
    ("machine_window", "设备时窗"),
    ("due", "交期基础"),
)


class ReadinessCheck(BaseModel):
    """单个检查项的判定结果。"""

    key: str = Field(description="检查项标识，如 tech / yarn / beam")
    label: str = Field(description="检查项中文名称")
    level: CheckLevel = Field(description="hard 表示不通过会阻断排产，soft 只提示")
    state: CheckState = Field(description="ok 通过、warn 警告、bad 阻断")
    status: str = Field(description="一句话结论，如 ROUTE-013 / V1")
    detail: str = Field(description="可读的计算说明或缺口原因")
    cascade: bool = Field(
        default=False,
        description="下游连带项：仅因任务链缺失而无法核算，不算独立阻断",
    )


class ReadinessChain(BaseModel):
    """一个生产批次（链路）的排产就绪性。"""

    production_order_no: str | None = Field(default=None, description="生产订单号")
    batch_id: int = Field(description="生产批次主键")
    batch_no: str | None = Field(default=None, description="生产批次号")
    quantity: float | None = Field(default=None, description="批次数量")
    ready: bool = Field(description="没有任何 hard 级 bad 检查项时为 True")
    blocked_by: list[str] = Field(default_factory=list, description="阻断本批次的检查项 key 列表")
    checks: list[ReadinessCheck] = Field(default_factory=list, description="9 项检查明细")
    plan_id: int | None = None
    plan_status: str | None = None
    formally_scheduled: bool = False
    yarn_task_id: int | None = None
    yarns: list[dict] = Field(default_factory=list, description="与检查结论同次读取的批次原纱供给")


class PlanReadiness(BaseModel):
    """指定排产方案下的就绪性汇总。"""

    plan_id: int = Field(description="排产方案主键")
    plan_status: str | None = None
    plan_no: str | None = Field(default=None, description="排产方案编号")
    chain_count: int = Field(default=0, description="批次链路总数")
    ready_count: int = Field(default=0, description="就绪批次数")
    blocked_count: int = Field(default=0, description="被阻断批次数")
    chains: list[ReadinessChain] = Field(default_factory=list, description="批次就绪性明细")


__all__ = [
    "CHECK_KEYS",
    "CheckLevel",
    "CheckState",
    "PlanReadiness",
    "ReadinessChain",
    "ReadinessCheck",
]
