# READY Batch CP-SAT Scheduling Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the read-only Xinlan scheduling preview consume `READY` production batches and produce only validated CP-SAT schedules with multi-resource assignment and no heuristic fallback.

**Architecture:** Keep the existing read-only service boundary, but replace its sales-order-line candidate builder with a production-batch builder. Candidate preprocessing filters active/effective resources and creates deterministic CP-SAT hints; the solver owns all schedule output through optional intervals, precedence, calendar constraints, and a weighted objective. Mock data remains tenant-scoped and removable.

**Tech Stack:** Python 3.10, FastAPI, SQLAlchemy, PostgreSQL, pytest/pytest-asyncio, OR-Tools CP-SAT 9.15.

---

### Task 1: Define the new scheduling contract in tests

**Files:**
- Modify: `tests/test_xinlan_module.py`
- Modify: `tests/test_xinlan_mock_seed.py`

- [ ] **Step 1: Add a failing READY-batch contract test**

Add tests that call `XinlanScheduleSuggestionPreviewService.get_preview("mock_tenant")` and assert:

```python
assert data["solver"] == "cp_sat"
assert data["solver_status"] in {"OPTIMAL", "FEASIBLE"}
assert "fallback_used" not in data
assert {task["batch_no"] for task in data["tasks"]} == {"MOCK-BATCH-001", "MOCK-BATCH-002"}
assert all(task["production_batch_id"] for task in data["tasks"])
```

Add a second test that changes only the mock batch status to `MATERIAL_WAIT`, calls the preview, and asserts `task_count == 0`, `can_schedule is False`, and `solver_status == "NO_READY_BATCHES"`.

- [ ] **Step 2: Add failing resource/calendar/precedence assertions**

Extend the preview assertions to require that every returned machine is in the mapping set, that intervals on the same resource do not overlap, that each successor starts at least its configured minimum lag after its predecessor, and that each interval is fully contained in an active work window.

Add a seed contract assertion that `xinlan_production_order`, `xinlan_production_batch`, and `xinlan_process_operation_precedence` are included in `SEED_TABLES`.

- [ ] **Step 3: Run the focused tests and verify the expected RED failure**

Run:

```powershell
$env:ENVIRONMENT='dev'
python -m pytest tests/test_xinlan_module.py tests/test_xinlan_mock_seed.py -q
```

Expected: failures because the current service returns sales-order-line tasks, still exposes `fallback_used`, and the seed has no production batches.

### Task 2: Expand isolated mock data to the batch scheduling input

**Files:**
- Modify: `app/scripts/seed_xinlan_mock_data.py`
- Modify: `tests/test_xinlan_mock_seed.py`

- [ ] **Step 1: Add stable mock identities and rows**

Add IDs and rows for two confirmed production orders, two `READY` batches, and two precedence records. Keep the existing mock tenant and source metadata. Make one operation eligible for two machines, give the second order a higher due-date pressure, and set `material_ready_at` no later than the plan start.

- [ ] **Step 2: Add a blocked calendar window and a second work window**

Seed two active work windows per shared machine with a short `MAINTENANCE` interval between them. Ensure the operation durations require the solver to move at least one task after the blocked interval.

- [ ] **Step 3: Extend child-first cleanup**

Delete schedule-independent child rows in this order before production parents:

```python
"xinlan_process_operation_precedence",
"xinlan_production_batch",
"xinlan_production_order",
"xinlan_sales_order_line",
"xinlan_sales_order",
```

Preserve the existing cleanup order for inventory, calendars, mappings, operations, and master data.

- [ ] **Step 4: Seed and run only the seed tests**

Run:

```powershell
$env:ENVIRONMENT='dev'
python -m pytest tests/test_xinlan_mock_seed.py -q
```

Expected: PASS after the seed tests describe the new table coverage and child-before-parent ordering.

### Task 3: Replace sales-order-line candidates with READY-batch candidates

**Files:**
- Modify: `app/plugin/module_xinlan/service.py`
- Modify: `tests/test_xinlan_module.py`

- [ ] **Step 1: Add batch fields to the candidate value object**

Extend `ScheduleCandidate` with `production_batch_id`, `batch_no`, `process_operation_id`, `priority_level`, `material_ready_at`, and `candidate_rank`. Keep sales order identifiers for traceability.

- [ ] **Step 2: Query only confirmed READY batches**

Replace `_schedule_candidates` with a query rooted at `xinlan_production_batch`, joined to confirmed production orders, approved sales order lines, and approved sales orders. Filter `batch.status = 'READY'`, `production_order.status = 'CONFIRMED'`, and all tenant IDs consistently.

- [ ] **Step 3: Use the batch route and precedence table**

Load operations from `batch.route_id`. Load precedence edges from `xinlan_process_operation_precedence`; use `seq_no` only as a deterministic ordering key when no explicit edge exists. Do not infer all precedence edges from sequence numbers.

- [ ] **Step 4: Apply effective-date and resource eligibility filters**

Require active route/operation/mapping records whose effective interval contains the plan start. Join available machines with an inner join for machine resources. Reject mappings whose min/max batch quantities cannot accept the batch. Adjust duration by `efficiency_factor` using integer ceiling arithmetic.

- [ ] **Step 5: Run the focused tests and verify the new input behavior**

Run:

```powershell
$env:ENVIRONMENT='dev'
python -m pytest tests/test_xinlan_module.py::test_schedule_suggestion_preview_returns_ready_batch_cp_sat_plan tests/test_xinlan_module.py::test_schedule_suggestion_preview_excludes_non_ready_batches -q
```

Expected: the two contract tests pass and old sales-order-line-only behavior is no longer accepted.

### Task 4: Implement strict CP-SAT multi-resource scheduling

**Files:**
- Modify: `app/plugin/module_xinlan/service.py`
- Modify: `tests/test_xinlan_module.py`

- [ ] **Step 1: Model optional resource intervals**

For every operation/resource candidate create a Boolean presence literal, start/end integer variables, and `NewOptionalIntervalVar`. Add `AddExactlyOne` for each operation and `AddNoOverlap` for every resource.

- [ ] **Step 2: Add hard temporal constraints**

Add batch material-ready bounds, explicit precedence edges with minimum lag, and calendar placement constraints. An interval must fit entirely within one active `WORK` or `OVERTIME` window; `REST`, `HOLIDAY`, `MAINTENANCE`, and `FAULT` windows are excluded.

- [ ] **Step 3: Add deterministic hints and weighted objective**

Build an EDD/priority/resource-rank seed only as `model.AddHint` values. Minimize integer weighted tardiness, late-order count, makespan, and resource rank. Do not materialize the seed if CP-SAT does not return a valid incumbent.

- [ ] **Step 4: Remove heuristic fallback behavior**

Delete `_heuristic_preview`. If OR-Tools is unavailable, return `SOLVER_UNAVAILABLE`. If CP-SAT returns `INFEASIBLE` or `UNKNOWN`, return no tasks and the exact solver status. Remove `fallback_used` from all success and failure payloads.

- [ ] **Step 5: Add independent post-solve validation**

Validate exactly-one resource assignment, resource non-overlap, precedence lag, material-ready time, calendar containment, and positive duration before returning tasks. Return `VALIDATION_FAILED` with no tasks if any invariant fails.

- [ ] **Step 6: Run the focused scheduling tests**

Run:

```powershell
$env:ENVIRONMENT='dev'
python -m pytest tests/test_xinlan_module.py -q
```

Expected: all Xinlan module tests pass, including multi-resource assignment, calendar avoidance, precedence, priority, and no-fallback failure semantics.

### Task 5: Fix time origin, diagnostics, and test isolation

**Files:**
- Modify: `app/plugin/module_xinlan/service.py`
- Modify: `tests/test_xinlan_module.py`
- Modify: `pytest.ini` or `requirements.txt` only if the timeout warning is intentionally fixed

- [ ] **Step 1: Make the plan origin current and deterministic**

Use the database `now()` or a passed plan-start value, rounded to the minute, and never schedule before the maximum of plan start, material readiness, and the first available calendar window.

- [ ] **Step 2: Distinguish input readiness from solution availability**

Keep diagnostics for missing input sections, but set `can_schedule` true only for a validated CP-SAT result. Return `NO_READY_BATCHES` separately from `INPUT_NOT_READY`.

- [ ] **Step 3: Verify read-only behavior and tenant isolation**

Assert that preview does not insert schedule plans/tasks or update production batch statuses, and that a missing tenant returns no tasks without reading another tenant's rows.

- [ ] **Step 4: Run the full validation suite**

Run:

```powershell
$env:ENVIRONMENT='dev'
python -m pytest tests/test_xinlan_mock_seed.py tests/test_xinlan_module.py tests/test_plugin_module_isolation.py tests/test_logger_console_encoding.py -q
python -m compileall app/plugin/module_xinlan tests/test_xinlan_module.py
```

Expected: zero test failures, zero compile errors, and no new warning other than any explicitly retained project warning.

### Self-review checklist

- [ ] Every design requirement maps to a task above.
- [ ] No step permits a heuristic schedule to be returned.
- [ ] The candidate root is `xinlan_production_batch`, not `xinlan_sales_order_line`.
- [ ] All candidate and task identifiers remain tenant-scoped.
- [ ] Every production code change has a preceding failing test.
