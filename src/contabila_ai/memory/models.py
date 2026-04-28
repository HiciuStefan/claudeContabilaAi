from dataclasses import dataclass


@dataclass(slots=True)
class BusinessFact:
    fact_type: str
    subject_name: str
    fact_value: str
    confidence: float = 1.0
    extra_json: str | None = None
