"""Processing speeds and workshop efficiency for equipment tasks."""

from dataclasses import dataclass, field
from decimal import Decimal

from .weaving_rates import (
    normalize_beam_type,
    normalize_workshop_name,
    weaving_rate_m_per_min,
)


@dataclass(frozen=True)
class ProductionRates:
    operation_labels: dict[int, str]
    by_operation: dict[int, dict[tuple[int, str], Decimal]]
    dye_by_operation: dict[int, dict[str, Decimal]] = field(default_factory=dict)
    workshop_efficiencies: dict[int, Decimal] = field(default_factory=dict)
    # ERP/APS weaving speed uses workshop + beam type, while density belongs to
    # the batch's product-route card. Keep those dimensions separate until the
    # actual candidate machine and matched beam type are known.
    weaving_speeds: dict[tuple[str, str], Decimal] = field(default_factory=dict)
    weaving_densities: dict[int, Decimal] = field(default_factory=dict)
    weaving_beam_types: dict[int, str] = field(default_factory=dict)
    workshop_names: dict[int, str] = field(default_factory=dict)

    def efficiency_factor(self, workshop_id: int | None) -> Decimal:
        return self.workshop_efficiencies.get(workshop_id, Decimal("100")) / 100

    def for_machine(
        self, operation_id: int, product_id: int | None, machine_code: str,
        *, batch_id: int | None = None, workshop_name: str | None = None,
        beam_type: str | None = None,
    ) -> Decimal | None:
        machine = machine_code.strip().upper()
        if operation_id in self.dye_by_operation:
            return self.dye_by_operation[operation_id].get(machine)
        if operation_id in self.operation_labels and self.operation_labels[operation_id] == "织造":
            # Legacy precomputed product/machine rates remain supported for
            # existing callers; new scheduling paths resolve the dimensions below.
            if batch_id is not None:
                density = self.weaving_densities.get(batch_id)
                workshop = normalize_workshop_name(workshop_name or "")
                configured = beam_type or self.weaving_beam_types.get(batch_id)
                beam = normalize_beam_type(configured or "")
                if not beam and density is not None and workshop:
                    # With no matched/fixed type, retain machines in this plant
                    # that have evidence for at least one selectable beam type.
                    # Use the slowest listed valid speed as a conservative trial
                    # estimate; confirmation recalculates with actual beam IDs.
                    candidates = sorted(
                        ((speed, kind) for (plant, kind), speed in self.weaving_speeds.items()
                         if plant == workshop and speed is not None and speed > 0),
                        key=lambda item: (item[0], item[1]),
                    )
                    if candidates:
                        beam = candidates[0][1]
                rpm = self.weaving_speeds.get((workshop, beam))
                rate = weaving_rate_m_per_min(rpm, density, 100) if rpm is not None else None
                if rate is not None:
                    return rate
        if product_id is None:
            return None
        return self.by_operation.get(operation_id, {}).get((product_id, machine))

    def weaving_minutes_for_allocations(
        self, *, batch_id: int, workshop_name: str, allocations: list[tuple[str, Decimal]],
        workshop_id: int | None = None,
    ) -> Decimal | None:
        density = self.weaving_densities.get(batch_id)
        workshop = normalize_workshop_name(workshop_name)
        if density is None or not workshop or not allocations:
            return None
        efficiency = self.efficiency_factor(workshop_id)
        total = Decimal("0")
        for beam_type, meters in allocations:
            rpm = self.weaving_speeds.get((workshop, normalize_beam_type(beam_type)))
            rate = weaving_rate_m_per_min(rpm, density, 100) if rpm is not None else None
            if rate is None or efficiency <= 0:
                return None
            try:
                meters = Decimal(str(meters))
            except Exception:
                return None
            if not meters.is_finite() or meters <= 0:
                return None
            total += meters / (rate * efficiency)
        return total

    def allows(self, operation_id: int, product_id: int, machine_code: str,
               *, batch_id: int | None = None, workshop_name: str | None = None,
               beam_type: str | None = None) -> bool:
        return (
            operation_id not in self.operation_labels
            or self.for_machine(operation_id, product_id, machine_code,
                batch_id=batch_id, workshop_name=workshop_name,
                beam_type=beam_type) is not None
        )

    def missing_reason(self, operation_id: int) -> str:
        label = self.operation_labels[operation_id]
        if label == "织造":
            return "缺少该产品的有效车速或上机纬密"
        return f"机台缺少有效{label}车速，或车速记录不一致且缺少实际上机时间"
