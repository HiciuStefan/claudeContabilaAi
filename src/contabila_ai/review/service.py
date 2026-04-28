from contabila_ai.storage.store import LedgerStore


def derive_review_severity(
    amount_abs: float,
    category_name: str | None,
    confidence: float | None,
) -> str:
    conf = confidence if confidence is not None else 1.0
    if amount_abs >= 10000 and not category_name:
        return "critical"
    if amount_abs >= 2500 or conf < 0.4:
        return "high"
    if amount_abs >= 500:
        return "medium"
    return "low"


class ReviewService:
    def __init__(self, store: LedgerStore) -> None:
        self._store = store

    def list_review_groups(self, workspace_id: int) -> list[dict]:
        transactions = self._store.list_workspace_transactions(workspace_id)
        facts = self._store.list_business_facts(workspace_id)
        groups: dict[str, list[dict]] = {
            "critical": [], "high": [], "medium": [], "low": []
        }
        for tx in transactions:
            if tx.get("review_status") != "pending":
                continue
            sev = tx.get("review_severity") or derive_review_severity(
                abs(tx.get("amount") or 0),
                tx.get("analysis_category"),
                tx.get("confidence"),
            )
            if sev in groups:
                groups[sev].append(tx)

        result = []
        for sev in ("critical", "high", "medium", "low"):
            if groups[sev]:
                result.append({"severity": sev, "items": groups[sev]})
        return result

    def stamp_severity_on_workspace(self, workspace_id: int) -> None:
        transactions = self._store.list_workspace_transactions(workspace_id)
        facts = self._store.list_business_facts(workspace_id)
        for tx in transactions:
            if tx.get("review_severity"):
                continue
            sev = derive_review_severity(
                abs(tx.get("amount") or 0),
                tx.get("analysis_category"),
                tx.get("confidence"),
            )
            self._store.set_transaction_review_severity(tx["id"], sev)
