"""Published preparation rules and batch-scoped planning windows.

Published lead-time windows precede dyeing (business rule 2026-11-05).
They are calendar lead times, not measured machine processing or execution facts.
"""
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

RULE_VERSION = "PREPARATION_BEFORE_DYE_V2"
DYE_CODES = frozenset({"OP-101", "OP-102"})
DEFAULTS = {"yarn_prep_lead_days": 1, "warping_lead_days": 1}
TIMING_DEFAULTS = {
    "purchase_arrival_buffer_days": 2,
    "reed_threading_lead_hours": 2,
    "reed_turnaround_hours": 2,
}


def preparation_rules(document, *, require_explicit=False):
    document = {} if document is None else document
    if not isinstance(document, dict):
        raise ValueError("已发布排产规则必须为对象")
    # An explicit draft/published document never falls through to its draft.
    if "published" in document or ("draft" in document and "schedule" not in document):
        document = document.get("published", {})
    if not isinstance(document, dict):
        raise ValueError("已发布排产规则必须为对象")
    section = document.get("schedule", {})
    if not isinstance(section, dict):
        raise ValueError("领纱/整经规则必须为对象")
    result = {}
    for key, default in DEFAULTS.items():
        if require_explicit and key not in section:
            raise ValueError(f"已发布排产规则缺少 {key}，请维护提前天数，不能自动补默认值")
        raw = section.get(key, default)
        try:
            if isinstance(raw, bool):
                raise ValueError()
            value = Decimal(str(raw))
            if not value.is_finite() or not 0 <= value <= 15:
                raise ValueError()
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError(f"{key} 必须是0至15之间的天数") from None
        result[key] = float(value)
    return result


def schedule_timing_rules(document, *, require_explicit=False):
    """读取系统设置中的采购风险与钢筘占用时间参数。"""
    document = {} if document is None else document
    if not isinstance(document, dict):
        raise ValueError("已发布排产规则必须为对象")
    if "published" in document or ("draft" in document and "schedule" not in document):
        document = document.get("published", {})
    section = document.get("schedule", {})
    if not isinstance(section, dict):
        raise ValueError("采购/钢筘规则必须为对象")
    result = {}
    limits = {
        "purchase_arrival_buffer_days": 15,
        "reed_threading_lead_hours": 48,
        "reed_turnaround_hours": 48,
    }
    for key, default in TIMING_DEFAULTS.items():
        if require_explicit and key not in section:
            raise ValueError(f"已发布排产规则缺少 {key}")
        raw = section.get(key, default)
        try:
            if isinstance(raw, bool):
                raise ValueError()
            value = Decimal(str(raw))
            if not value.is_finite() or not 0 <= value <= limits[key]:
                raise ValueError()
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError(f"{key} 超出允许范围") from None
        result[key] = float(value)
    return result


def dye_changeover_minutes(document):
    """读取同一染线相邻任务的换色间隔；兼容发布前已存在的规则。"""
    if document is None:
        document = {}
    if not isinstance(document, dict):
        raise ValueError("排产规则必须为对象")
    if "published" in document:
        document = document["published"]
    resource = document.get("resource", {}) if isinstance(document, dict) else None
    if not isinstance(resource, dict):
        raise ValueError("资源与预警规则必须为对象")
    value = resource.get("dye_changeover_minutes", 150)
    if type(value) is not int or value < 0:
        raise ValueError("染线换装间隔必须为非负整数分钟")
    return value


def preparation_windows(steps, rules):
    """One window per dye task/member batch, including merged/split tasks."""
    windows, seen = [], set()
    for row in steps:
        if row.get("operation_code") not in DYE_CODES:
            continue
        identity = (row["batch_id"], row["task_id"])
        if identity in seen:
            continue
        seen.add(identity)
        start, end = row["start_at"], row["end_at"]
        if isinstance(start, str):
            start = datetime.fromisoformat(start.replace("Z", "+00:00"))
        if isinstance(end, str):
            end = datetime.fromisoformat(end.replace("Z", "+00:00"))
        if not start or not end or start.tzinfo is None or end.tzinfo is None or end < start:
            raise ValueError("染色计划窗口缺失、时区缺失或起止顺序错误")
        warp_start = start - timedelta(days=rules["warping_lead_days"])
        prep_start = warp_start - timedelta(days=rules["yarn_prep_lead_days"])
        windows.append({
            "batch_id": row["batch_id"], "dye_task_id": row["task_id"],
            "warping_start_at": warp_start.isoformat(), "warping_end_at": start.isoformat(),
            "preparation_start_at": prep_start.isoformat(),
            "preparation_end_at": warp_start.isoformat(),
            "yarn_latest_at": prep_start.isoformat(),
            "dye_start_at": start.isoformat(), "dye_end_at": end.isoformat(),
            "rules": dict(rules), "rule_version": RULE_VERSION,
            "source": "CONFIRMED_PREPARATION_WINDOW", "execution_status": None,
        })
    return windows
