# CP-SAT READY Batch Scheduling Design

## Goal

Replace the sales-order-line scheduling preview with a production-batch scheduling preview in which only `READY` production batches can create new tasks. CP-SAT remains the only algorithm allowed to return a schedule.

## Business Flow

The scheduling input follows this chain:

1. An approved sales order line is split and confirmed.
2. The confirmed split creates a confirmed production order.
3. The production order creates one or more production batches.
4. Material readiness changes an eligible batch to `READY`.
5. A scheduling snapshot selects `READY` batches and expands each batch's route into operations.
6. CP-SAT assigns every operation to one eligible resource and a feasible time interval.

Sales order lines remain the source of requested due time and priority, but are not themselves scheduled. Employee assignment is outside the model.

## Input Model

The preview reads `xinlan_production_batch` as its root and joins:

- `xinlan_production_order` for the sales order line relationship and confirmed status;
- `xinlan_sales_order_line` and `xinlan_sales_order` for due time and priority;
- `xinlan_process_route` and `xinlan_process_operation` using the batch's fixed `route_id`;
- `xinlan_process_operation_precedence` for the route DAG;
- `xinlan_product_resource_mapping` for eligible resources;
- `xinlan_machine` for available machine facts;
- `xinlan_resource_calendar` and `xinlan_equipment_fault` for resource availability.

Only batches with `status = 'READY'` and production orders with `status = 'CONFIRMED'` may create new preview tasks. `material_ready_at` is a hard earliest-start bound.

Mappings and routes must be active and effective at the scheduling start. Machine mappings require an `AVAILABLE` machine. Mapping batch limits and machine capacity must accept the batch quantity. Resource efficiency changes the operation duration.

## Composite Solver

CP-SAT is the sole schedule-producing solver. The pipeline has four stages:

1. Hard-filter resources and rank valid candidates by mapping type, machine priority, efficiency, and current load evidence.
2. Build a deterministic EDD/priority/resource-preference seed and pass it to CP-SAT through `AddHint`. The seed is not a fallback result.
3. Solve one global CP-SAT model with optional intervals, `ExactlyOne`, per-resource `NoOverlap`, route-DAG precedence, calendar exclusions, material-ready bounds, and a weighted objective.
4. Validate the returned incumbent independently against all modeled hard constraints before serializing it.

The first objective version minimizes weighted tardiness first, then makespan and resource preference penalties. Lower numeric `priority_level` means higher priority, matching current ordering behavior.

## Failure Semantics

- `OPTIMAL` and `FEASIBLE`: return the validated CP-SAT incumbent.
- `INFEASIBLE`: return no tasks and an explicit solver failure reason.
- `UNKNOWN`: return no tasks; never manufacture a heuristic schedule.
- OR-Tools unavailable: return no tasks with `SOLVER_UNAVAILABLE`.
- Post-solve hard-constraint validation failure: return no tasks with `VALIDATION_FAILED`.

The response removes `fallback_used`. `can_schedule` is true only when a validated incumbent is available. Preview remains read-only and never writes schedule plans, tasks, or batch statuses.

## Calendar Scope

Each candidate machine may run only inside its active `WORK` or `OVERTIME` windows. Active `REST`, `HOLIDAY`, `MAINTENANCE`, `FAULT`, and equipment-fault windows are unavailable. An operation must fit entirely inside one available window in this iteration; operation preemption is not supported.

## Mock Data

The isolated `mock_tenant` data set will include:

- two approved sales order lines with different due times and priorities;
- two confirmed production orders;
- two `READY` production batches tied to explicit routes;
- at least two eligible machines for a shared operation so CP-SAT makes a real assignment decision;
- route precedence rows instead of relying only on `seq_no`;
- competing tasks on a shared resource;
- work windows and a blocked interval suitable for calendar assertions.

Seed and clear remain repeatable and tenant-scoped. Child tables are deleted before their parents.

## API Compatibility

The existing read-only endpoint remains `GET /xinlan/schedule-suggestions/preview`. Task payloads gain `production_batch_id`, `batch_no`, and `process_operation_id`. The sales order identifiers remain for traceability. The obsolete `fallback_used` field is removed.

## Verification

Tests must prove:

- approved sales order lines without a `READY` batch are not scheduled;
- `READY` batches expand through their own route;
- every operation chooses exactly one eligible machine;
- tasks do not overlap on a machine;
- DAG precedence and minimum lag are respected;
- tasks stay inside available calendar windows and after material readiness;
- priority affects weighted tardiness;
- `UNKNOWN`, `INFEASIBLE`, and missing OR-Tools return no tasks;
- preview writes no schedule plans, schedule tasks, or batch-state changes;
- mock seed and clear are repeatable.

## Deferred Work

This change does not implement split-proposal generation, schedule persistence, locking, merged-vat tasks, material allocation, beams/combs, or local rescheduling. Those remain separate phases built on the batch-based solver input.

## Design Reconciliation

Feature-design ALG-17 currently describes a greedy fallback after CP-SAT `UNKNOWN`. The latest product decision supersedes that behavior: a heuristic may seed CP-SAT but may not return a schedule. The feature-design document should be updated before it becomes an acceptance baseline.
