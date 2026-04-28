import re

from contabila_ai.planning.models import QueryPlan

# ------------------------------------------------------------------
# Intent extraction patterns
# ------------------------------------------------------------------

_DIRECTION_PAYMENTS = re.compile(
    r"\b(platit|platesc|platit|cheltuieli|cheltuia|cheltuit|iesiri)\b", re.IGNORECASE
)
_DIRECTION_RECEIPTS = re.compile(
    r"\b(incasat|incasari|intrari|primit|venituri|revenue)\b", re.IGNORECASE
)

_ENTITY_CATRE = re.compile(r"\bcatre\s+(.+?)(?:\s+in\b|\s+pe\b|\?|$)", re.IGNORECASE)
_ENTITY_DE_LA = re.compile(r"\bde\s+la\s+(.+?)(?:\s+in\b|\s+pe\b|\?|$)", re.IGNORECASE)
_ENTITY_CU = re.compile(r"\b(?:relatia?\s+cu|cu)\s+(.+?)(?:\s+in\b|\s+pe\b|\?|$)", re.IGNORECASE)

_PROJECT_RE = re.compile(r"\bproiectul\s+(.+?)(?:\s+in\b|\s+pe\b|\?|$)", re.IGNORECASE)

_CATEGORY_RE = re.compile(
    r"\b(motorina|software|marketing|casa|echipamente|motorina|salarii|servicii)\b",
    re.IGNORECASE,
)

_YEAR_RE = re.compile(r"\b(20\d{2})\b")
_MONTH_RE = re.compile(
    r"\b(ianuarie|februarie|martie|aprilie|mai|iunie|iulie|august|septembrie|octombrie|noiembrie|decembrie)\b",
    re.IGNORECASE,
)
_MONTH_MAP = {
    "ianuarie": 1, "februarie": 2, "martie": 3, "aprilie": 4,
    "mai": 5, "iunie": 6, "iulie": 7, "august": 8,
    "septembrie": 9, "octombrie": 10, "noiembrie": 11, "decembrie": 12,
}

_RELATIONSHIP_RE = re.compile(r"\b(relatia?|summary|rezumat)\b", re.IGNORECASE)


def build_query_plan(question: str, workspace_id: int | None = None) -> QueryPlan:
    plan = QueryPlan(question=question, workspace_id=workspace_id)

    # Direction
    if _DIRECTION_PAYMENTS.search(question):
        plan.direction = "payments"
    elif _DIRECTION_RECEIPTS.search(question):
        plan.direction = "receipts"

    # Entity
    for pattern in (_ENTITY_CATRE, _ENTITY_DE_LA, _ENTITY_CU):
        m = pattern.search(question)
        if m:
            plan.entity_name = m.group(1).strip(" ?.")
            break

    # Relationship intent → clarify
    if _RELATIONSHIP_RE.search(question) and plan.entity_name:
        plan.support_level = "clarify"

    # Project
    m = _PROJECT_RE.search(question)
    if m:
        plan.project_name = m.group(1).strip(" ?.")

    # Category
    m = _CATEGORY_RE.search(question)
    if m:
        plan.category_name = m.group(1).lower()

    # Year
    m = _YEAR_RE.search(question)
    if m:
        plan.year = int(m.group(1))

    # Month
    m = _MONTH_RE.search(question)
    if m:
        plan.month = _MONTH_MAP[m.group(1).lower()]

    return plan


# ------------------------------------------------------------------
# Execution
# ------------------------------------------------------------------

def execute_plan(plan: QueryPlan, store) -> dict:
    if plan.support_level == "blocked":
        return {
            "answer": "Workspace-ul are iteme critice nesolutionate.",
            "support_level": "blocked",
            "transactions": [],
        }

    if plan.support_level == "clarify":
        return {
            "answer": f"Poti clarifica ce vrei sa stii despre relatia cu {plan.entity_name}? (plati, incasari, total?)",
            "support_level": "clarify",
            "transactions": [],
        }

    # Build SQL query
    where_clauses = ["1=1"]
    params: list = []

    if plan.workspace_id:
        where_clauses.append("ib.workspace_id = ?")
        params.append(plan.workspace_id)

    if plan.direction == "payments":
        where_clauses.append("t.amount < 0")
    elif plan.direction == "receipts":
        where_clauses.append("t.amount > 0")

    if plan.entity_name:
        where_clauses.append(
            "(UPPER(t.description) LIKE ? OR UPPER(t.merchant) LIKE ? OR UPPER(t.entity_name) LIKE ?)"
        )
        pattern = f"%{plan.entity_name.upper()}%"
        params.extend([pattern, pattern, pattern])

    if plan.category_name:
        where_clauses.append("LOWER(COALESCE(t.analysis_category, '')) = ?")
        params.append(plan.category_name.lower())

    if plan.project_name:
        where_clauses.append("COALESCE(t.project_name, '') = ?")
        params.append(plan.project_name)

    if plan.year:
        where_clauses.append("strftime('%Y', t.posted_at) = ?")
        params.append(str(plan.year))

    if plan.month:
        where_clauses.append("strftime('%m', t.posted_at) = ?")
        params.append(f"{plan.month:02d}")

    where_sql = " AND ".join(where_clauses)
    query = f"""
        SELECT t.*
        FROM transactions t
        JOIN import_batches ib ON ib.id = t.import_batch_id
        WHERE {where_sql}
        ORDER BY t.posted_at DESC, t.id DESC
        LIMIT 200
    """

    with store._connect() as conn:
        rows = conn.execute(query, params).fetchall()

    transactions = [dict(row) for row in rows]
    total = sum(t.get("amount") or 0 for t in transactions)

    if not transactions:
        answer = "Nu am gasit tranzactii pentru aceasta interogare."
    else:
        direction_label = "platit" if plan.direction == "payments" else (
            "incasat" if plan.direction == "receipts" else "total"
        )
        entity_part = f" catre/de la {plan.entity_name}" if plan.entity_name else ""
        category_part = f" pe {plan.category_name}" if plan.category_name else ""
        answer = (
            f"Am gasit {len(transactions)} tranzactii{entity_part}{category_part}. "
            f"Total {direction_label}: {total:,.2f} RON."
        )

    return {
        "answer": answer,
        "support_level": "exact",
        "total": total,
        "count": len(transactions),
        "transactions": transactions[:20],
    }
