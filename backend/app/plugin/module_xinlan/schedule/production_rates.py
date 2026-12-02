"""Effective processing speeds for equipment tasks, in meters per minute."""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class ProductionRates:
    operation_labels: dict[int, str]
    by_operation: dict[int, dict[tuple[int, str], Decimal]]

    def for_machine(
        self, operation_id: int, product_id: int | None, machine_code: str
    ) -> Decimal | None:
        if product_id is None:
            return None
        return self.by_operation[operation_id].get((product_id, machine_code.strip().upper()))

    def allows(self, operation_id: int, product_id: int, machine_code: str) -> bool:
        return (
            operation_id not in self.operation_labels
            or self.for_machine(operation_id, product_id, machine_code) is not None
        )

    def missing_reason(self, operation_id: int) -> str:
        label = self.operation_labels[operation_id]
        if label == "织造":
            return "缺少该产品的有效车速或上机纬密"
        return f"缺少该产品的有效{label}车速，或车速记录不一致且缺少实际上机时间"
