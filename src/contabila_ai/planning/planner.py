from contabila_ai.planning.models import QueryPlan


def build_query_plan(
    question: str,
    workspace_id: int | None = None,
    business_facts: list[dict] | None = None,
) -> QueryPlan:
    from contabila_ai.llm.client import get_llm_client

    plan = QueryPlan(question=question, workspace_id=workspace_id)

    if business_facts:
        lines = [
            f"- {f['fact_type']}: {f['subject_name']} → {f['fact_value']}"
            for f in business_facts
        ]
        full_question = "[Context business]\n" + "\n".join(lines) + "\n\nÎntrebare: " + question
    else:
        full_question = question

    try:
        intent = get_llm_client().extract_query_intent(full_question)
    except Exception:
        plan.support_level = "clarify"
        plan.clarification_question = "Serviciul de interpretare nu e disponibil. Incearca din nou."
        return plan

    if intent.get("needs_clarification"):
        plan.support_level = "clarify"
        plan.clarification_question = intent.get("clarification_question") or ""
        return plan

    plan.direction = intent.get("direction") or None
    plan.entity_name = intent.get("entity_name") or None
    plan.category_name = intent.get("category_name") or None
    plan.project_name = intent.get("project_name") or None
    plan.year = intent.get("year") or None
    plan.month = intent.get("month") or None
    plan.month_end = intent.get("month_end") or None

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
        msg = plan.clarification_question or (
            f"Poti clarifica ce vrei sa stii"
            + (f" despre {plan.entity_name}" if plan.entity_name else "")
            + "? (plati, incasari, total?)"
        )
        return {
            "answer": msg,
            "support_level": "clarify",
            "transactions": [],
        }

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

    if plan.month and plan.month_end:
        where_clauses.append(
            "CAST(strftime('%m', t.posted_at) AS INTEGER) BETWEEN ? AND ?"
        )
        params.extend([plan.month, plan.month_end])
    elif plan.month:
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
        direction_label = (
            "platit" if plan.direction == "payments"
            else "incasat" if plan.direction == "receipts"
            else "total"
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
