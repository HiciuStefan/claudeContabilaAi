import re
import unicodedata

from contabila_ai.storage.store import LedgerStore
from contabila_ai.matching.models import MatchCandidate

_TOLERANCE = 0.02  # 2% tolerance for amount matching


def _normalize(name: str) -> str:
    name = name.upper().strip()
    name = unicodedata.normalize("NFKD", name)
    name = re.sub(r"\s+(SRL|SA|RA|PFA|II|IF)$", "", name)
    name = re.sub(r"[^A-Z0-9 ]", "", name)
    return re.sub(r"\s+", " ", name).strip()


def _amounts_match(tx_amount: float, inv_amount: float) -> bool:
    if inv_amount == 0:
        return False
    return abs(abs(tx_amount) - inv_amount) / inv_amount <= _TOLERANCE


def _partial_payment(tx_amount: float, inv_amount: float) -> bool:
    if inv_amount == 0:
        return False
    paid = abs(tx_amount)
    return paid < inv_amount and paid / inv_amount >= 0.1


def _pick_best_candidate(
    transaction: dict, invoices: list[dict]
) -> MatchCandidate | None:
    tx_amount = transaction.get("amount") or 0
    tx_desc = _normalize(transaction.get("description") or "")
    tx_merchant = _normalize(transaction.get("merchant") or "")

    best: MatchCandidate | None = None
    best_score = 0.0

    for inv in invoices:
        inv_amount = inv.get("total_amount") or 0
        inv_counterparty = _normalize(inv.get("counterparty_name") or "")
        inv_issuer = _normalize(inv.get("issuer_name") or "")
        inv_number = str(inv.get("invoice_number") or "")

        score = 0.0
        reasoning_parts = []

        # Name match
        for norm_name in (inv_counterparty, inv_issuer):
            if norm_name and (norm_name in tx_desc or norm_name in tx_merchant):
                score += 0.5
                reasoning_parts.append(f"name match: {norm_name}")
                break

        # Invoice number in description
        if inv_number and inv_number in (transaction.get("description") or ""):
            score += 0.3
            reasoning_parts.append(f"invoice number match: {inv_number}")

        # Amount match
        if _amounts_match(tx_amount, inv_amount):
            score += 0.5
            reasoning_parts.append("exact amount match")
            if score > best_score:
                best_score = score
                best = MatchCandidate(
                    invoice_id=inv["id"],
                    match_kind="one_to_one",
                    matched_amount=abs(tx_amount),
                    residual_amount=0.0,
                    confidence=min(1.0, score),
                    reasoning="; ".join(reasoning_parts),
                )
        elif _partial_payment(tx_amount, inv_amount) and score > 0:
            score += 0.2
            residual = inv_amount - abs(tx_amount)
            reasoning_parts.append(f"partial payment, residual {residual:.2f}")
            if score > best_score:
                best_score = score
                best = MatchCandidate(
                    invoice_id=inv["id"],
                    match_kind="partial",
                    matched_amount=abs(tx_amount),
                    residual_amount=residual,
                    confidence=min(1.0, score),
                    reasoning="; ".join(reasoning_parts),
                )

    # Only return candidates above a minimum confidence
    if best and best.confidence >= 0.5:
        return best
    return None


class MatchingService:
    def __init__(self, store: LedgerStore) -> None:
        self._store = store

    def match_workspace(self, workspace_id: int) -> list[dict]:
        transactions = self._store.list_unmatched_workspace_transactions(workspace_id)
        invoices = self._store.list_workspace_invoices(workspace_id)
        proposals = []
        for tx in transactions:
            candidate = _pick_best_candidate(tx, invoices)
            if candidate is None:
                continue
            match_record = self._store.create_invoice_match(
                workspace_id=workspace_id,
                transaction_id=tx["id"],
                invoice_id=candidate.invoice_id,
                match_kind=candidate.match_kind,
                matched_amount=candidate.matched_amount,
                residual_amount=candidate.residual_amount,
                confidence=candidate.confidence,
                reasoning=candidate.reasoning,
            )
            proposals.append(match_record)
        return proposals
