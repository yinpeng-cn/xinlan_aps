"""Pure calendar/resource search; never writes reservations or physical beam states."""
from datetime import timedelta


def select_joint_machines(tasks, options, replan, evaluate):
    """Repair resource-infeasible machine choices using full backward re-placement.

    options maps task object identity to (machine_id, processing_minutes, preference).
    evaluate returns (total missing beams, number of blocked tasks, per-task checks).
    Every alternative is evaluated against *all* tasks, not an isolated machine pool.
    A failed alternative restores the entire plan, including shared predecessor tasks.
    """
    def snapshot():
        return [(t, t.machine_id, t.start_at, t.end_at,
                 list(getattr(t, "_calendar_segments", None) or [])) for t in tasks]

    def restore(rows):
        for t, machine, start, end, segments in rows:
            t.machine_id, t.start_at, t.end_at = machine, start, end
            t._calendar_segments = list(segments)

    before = evaluate()
    # evaluate may refine conservative durations from the temporary selected
    # beam types and re-place the route before machine-choice comparison begins.
    initial = snapshot()
    score = before
    trials = 0
    # Coordinate search is bounded; committed resource validation is still mandatory.
    for _ in range(max(1, len(options))):
        improved = False
        for task in tasks:
            if id(task) not in options or not score[2].get(id(task), {}).get('shortage'):
                continue
            baseline = snapshot()
            best, best_score, best_rank = baseline, score, None
            for machine_id, minutes, preference in options[id(task)]:
                restore(baseline)
                task.machine_id = machine_id
                task.end_at = task.start_at + timedelta(minutes=minutes)
                task._calendar_segments = [(task.start_at, task.end_at)]
                trials += 1
                results = replan()
                # 锚点可能是尽早开工或贴交期倒排，两种都算可执行；只有失败才拒这个候选。
                if any(r['strategy'] == 'FAILED' for r in results):
                    continue
                candidate_score = evaluate()
                # Resource feasibility precedes all optimization preferences.
                rank = (candidate_score[0], candidate_score[1], preference, minutes)
                if candidate_score[:2] < score[:2] and (best_rank is None or rank < best_rank):
                    best, best_score, best_rank = snapshot(), candidate_score, rank
            restore(best)
            if best_score[:2] < score[:2]:
                score, improved = best_score, True
            if score[0] == 0:
                break
        if not improved or score[0] == 0:
            break
    changes = [dict(task_no=t.task_no, from_machine_id=machine, to_machine_id=t.machine_id)
               for t, machine, *_ in initial if machine != t.machine_id]
    warnings = list(dict.fromkeys(
        str(check["reason"]) for check in score[2].values() if check.get("reason")
    ))
    return dict(changes=changes, candidate_checks=trials,
                missing_before=before[0], missing_after=score[0],
                blocked_after=score[1], warnings=warnings)
