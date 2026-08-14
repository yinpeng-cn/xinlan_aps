from datetime import datetime

from fastapi import Query
from pydantic import BaseModel, ConfigDict

class CustomerOutSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: str | None = None
    tenant_name: str | None = None

    customer_code: str
    customer_name: str
    customer_level: str | None = None
    region_code: str | None = None
    priority_score: int | None = None

    status: str | None = None
    source_system: str | None = None
    source_version: str | None = None

    created_time: datetime | None = None
    updated_time: datetime | None = None
    created_id: int | None = None
    updated_id: int | None = None
    version: int | None = None

class CustomerQueryParam:
    def __init__(
        self,
        customer_name: str | None = Query(None, description="客户名称"),
        customer_level: str | None = Query(None, description="客户等级，例如 A 或 B"),
    ) -> None:
        self.customer_name = customer_name
        self.customer_level = customer_level    