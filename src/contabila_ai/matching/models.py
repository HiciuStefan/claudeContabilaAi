from dataclasses import dataclass


@dataclass(slots=True)
class MatchCandidate:
    invoice_id: int
    match_kind: str
    matched_amount: float
    residual_amount: float
    confidence: float
    reasoning: str
