"""Protocol §5: hard constraints, then order objectives, then device objectives."""
import math


def device_cost_penalties(machines, durations, policy):
    rates = (policy or {}).get("deviceCosts") or {}
    try:
        weight = float(((policy or {}).get("deviceWeights") or {}).get("energy", 5))
    except (TypeError, ValueError):
        return {}
    if not math.isfinite(weight):
        return {}
    weight = min(100, max(0, weight))
    values = {}
    for machine in machines:
        raw = rates.get(str(machine.machine_code))
        if raw is None:
            return {}  # Missing is unknown, never pretend that a device is free.
        try:
            value = float(raw)
        except (TypeError, ValueError):
            return {}
        if not math.isfinite(value) or value < 0:
            return {}
        values[machine.id] = int(round(min(1_000_000_000, value * durations[machine.id] * weight)))
    return values


def solve_policy_stages(
    model,
    order_terms,
    device_objective,
    seconds,
    workers=8,
    tie_break_objective=None,
    capacity_objective=None,
    first_share=0.5,
):
    """按页面的决策层级逐段求最优，前一段最优值冻结后再解下一段。

    顺序固定为：订单侧目标 → 设备侧计划时间/预计完工目标 → 高产能设备优先（可选）
    → 同产能之后的比较口径。前一段结果写回模型当约束，后一段只能在前一段最优解里挑，
    不会为了设备偏好牺牲订单结果。

    first_share 是第一段的时间占比。贴交期倒排时第一段还要定时间（交期硬约束 +
    开工尽量靠后），实测要 35~45 秒才发现最优解、而它定完以后其余各段总共只要
    2 秒左右，所以调用方给 0.75；尽早开工的第一段只排序，维持默认的 0.5。
    """
    from ortools.sat.python import cp_model
    feasible = (cp_model.OPTIMAL, cp_model.FEASIBLE)
    stages = []
    if order_terms:
        stages.append(sum(order_terms))
    stages.append(device_objective)
    if capacity_objective is not None:
        stages.append(capacity_objective)
    if tie_break_objective is not None:
        stages.append(tie_break_objective)
    # 第一段（订单侧目标，贴交期时还含倒排定位）优先占大头，其余各段均分：
    # 它优先级最高，不能被设备侧的后续阶段挤掉求解时间。
    if order_terms and len(stages) > 1:
        share = min(0.9, max(0.2, first_share))
        budgets = [seconds * share] + [seconds * (1 - share) / (len(stages) - 1)] * (len(stages) - 1)
    else:
        budgets = [seconds / len(stages)] * len(stages)
    solver = None
    status = None
    for objective, budget in zip(stages, budgets, strict=True):
        stage_solver = cp_model.CpSolver()
        stage_solver.parameters.num_search_workers = workers
        stage_solver.parameters.max_time_in_seconds = budget
        model.Minimize(objective)
        stage_status = stage_solver.Solve(model)
        if stage_status not in feasible:
            # 当前段失败时保留上一段已求出的可行解。
            return (solver or stage_solver), (status if status is not None else stage_status)
        model.Add(objective <= stage_solver.Value(objective))
        solver, status = stage_solver, stage_status
    return solver, status
