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


def solve_policy_stages(model, order_terms, device_objective, seconds, workers=8, tie_break_objective=None):
    from ortools.sat.python import cp_model
    feasible = (cp_model.OPTIMAL, cp_model.FEASIBLE)
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = workers
    solver.parameters.max_time_in_seconds = seconds / 2 if order_terms else seconds
    if order_terms:
        order_objective = sum(order_terms)
        model.Minimize(order_objective)
        status = solver.Solve(model)
        if status not in feasible:
            return solver, status
        # A secondary preference cannot worsen the best order result found.
        model.Add(order_objective <= solver.Value(order_objective))
        secondary = cp_model.CpSolver()
        secondary.parameters.num_search_workers = workers
        secondary.parameters.max_time_in_seconds = seconds / 2
        model.Minimize(device_objective)
        secondary_status = secondary.Solve(model)
        if secondary_status not in feasible:
            return solver, status
        if tie_break_objective is None:
            return secondary, secondary_status
        model.Add(device_objective <= secondary.Value(device_objective))
        model.Minimize(tie_break_objective)
        tertiary = cp_model.CpSolver()
        tertiary.parameters.num_search_workers = workers
        tertiary.parameters.max_time_in_seconds = seconds / 2
        tertiary_status = tertiary.Solve(model)
        return (tertiary, tertiary_status) if tertiary_status in feasible else (secondary, secondary_status)
    model.Minimize(device_objective)
    status = solver.Solve(model)
    if status not in feasible or tie_break_objective is None:
        return solver, status
    model.Add(device_objective <= solver.Value(device_objective))
    model.Minimize(tie_break_objective)
    tertiary = cp_model.CpSolver()
    tertiary.parameters.num_search_workers = workers
    tertiary.parameters.max_time_in_seconds = seconds / 2
    tertiary_status = tertiary.Solve(model)
    return (tertiary, tertiary_status) if tertiary_status in feasible else (solver, status)
