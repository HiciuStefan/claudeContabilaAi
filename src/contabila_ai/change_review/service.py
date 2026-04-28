from contabila_ai.storage.store import LedgerStore
from contabila_ai.classification.engine import classify_transaction
from contabila_ai.review.service import derive_review_severity


class ChangeReviewService:
    def __init__(self, store: LedgerStore) -> None:
        self._store = store

    def refresh_for_workspace(self, workspace_id: int) -> list[dict]:
        transactions = self._store.list_workspace_transactions(workspace_id)
        facts = self._store.list_business_facts(workspace_id)
        proposals = []

        for tx in transactions:
            new_classification = classify_transaction(tx, facts)

            # Check category change
            old_category = tx.get("analysis_category")
            new_category = new_classification.get("analysis_category")
            if new_category and new_category != old_category:
                proposal = self._store.create_change_review_item(
                    workspace_id=workspace_id,
                    transaction_id=tx["id"],
                    field_name="analysis_category",
                    old_value=old_category or "fara categorie",
                    new_value=new_category,
                    reason="New invoice or business memory changed category",
                    confidence=new_classification.get("confidence", 0.7),
                )
                proposals.append(proposal)

            # Check entity type change
            old_entity_type = tx.get("entity_type")
            new_entity_type = new_classification.get("entity_type")
            if new_entity_type and new_entity_type != old_entity_type:
                proposal = self._store.create_change_review_item(
                    workspace_id=workspace_id,
                    transaction_id=tx["id"],
                    field_name="entity_type",
                    old_value=old_entity_type or "necunoscut",
                    new_value=new_entity_type,
                    reason="Business memory rule matched entity",
                    confidence=new_classification.get("confidence", 0.8),
                )
                proposals.append(proposal)

        return proposals

    def apply_decision(self, item_id: int, decision: str) -> dict:
        item = self._store.get_change_review_item(item_id)
        if item is None:
            return {"ok": False, "error": "Item not found"}

        if decision == "accept":
            if item["field_name"] == "analysis_category" and item["transaction_id"]:
                self._store.set_transaction_category(
                    item["transaction_id"], item["new_value"]
                )

        self._store.set_change_review_status(item_id, decision)
        return {"ok": True, "decision": decision, "item_id": item_id}
