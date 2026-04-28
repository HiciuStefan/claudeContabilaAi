from dataclasses import dataclass, field


@dataclass(slots=True)
class QueryPlan:
    question: str
    metric: str = "total"
    direction: str | None = None       # "payments" | "receipts" | None
    entity_name: str | None = None
    project_name: str | None = None
    category_name: str | None = None
    workspace_id: int | None = None
    year: int | None = None
    month: int | None = None
    support_level: str = "exact"       # "exact" | "estimated" | "blocked" | "clarify"
