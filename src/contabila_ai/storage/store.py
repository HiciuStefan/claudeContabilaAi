import sqlite3
from pathlib import Path

from contabila_ai.storage.schema import apply_schema


class LedgerStore:
    def __init__(self, db_path: str | Path) -> None:
        self._db_path = str(db_path)
        with self._connect() as conn:
            apply_schema(conn)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    # ------------------------------------------------------------------
    # Workspaces
    # ------------------------------------------------------------------

    def create_workspace(self, name: str) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO workspaces (name, status) VALUES (?, 'needs_import')",
                (name.strip(),),
            )
            return int(cursor.lastrowid)

    def list_workspaces(self) -> list[dict]:
        query = """
            SELECT
                w.id,
                w.name,
                w.created_at,
                COUNT(DISTINCT ib.id) AS import_count,
                COUNT(t.id) AS transaction_count,
                SUM(CASE WHEN t.review_severity = 'critical' AND t.review_status = 'pending' THEN 1 ELSE 0 END) AS critical_count,
                SUM(CASE WHEN t.review_severity = 'high' AND t.review_status = 'pending' THEN 1 ELSE 0 END) AS high_count
            FROM workspaces w
            LEFT JOIN import_batches ib ON ib.workspace_id = w.id
            LEFT JOIN transactions t ON t.import_batch_id = ib.id
            GROUP BY w.id, w.name, w.created_at
            ORDER BY w.created_at DESC, w.id DESC
        """
        with self._connect() as conn:
            rows = conn.execute(query).fetchall()
        result = []
        for row in rows:
            d = dict(row)
            if d["import_count"] == 0:
                d["status"] = "needs_import"
            elif (d["critical_count"] or 0) > 0 or (d["high_count"] or 0) > 0:
                d["status"] = "needs_review"
            else:
                d["status"] = "ready"
            result.append(d)
        return result

    def get_workspace(self, workspace_id: int) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM workspaces WHERE id = ?", (workspace_id,)
            ).fetchone()
        return dict(row) if row else None

    def set_workspace_status(self, workspace_id: int, status: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE workspaces SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (status, workspace_id),
            )

    def workspace_has_imports(self, workspace_id: int) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM import_batches WHERE workspace_id = ?",
                (workspace_id,),
            ).fetchone()
        return row["cnt"] > 0

    # ------------------------------------------------------------------
    # Import batches
    # ------------------------------------------------------------------

    def create_import_batch(
        self,
        source_name: str,
        workspace_id: int,
        source_type: str = "bank_statement",
    ) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO import_batches (source_name, source_type, workspace_id) VALUES (?, ?, ?)",
                (source_name, source_type, workspace_id),
            )
            return int(cursor.lastrowid)

    # ------------------------------------------------------------------
    # Transactions
    # ------------------------------------------------------------------

    def insert_transactions(
        self, import_batch_id: int, transactions: list[dict]
    ) -> None:
        rows = [
            (
                import_batch_id,
                t.get("posted_at"),
                t.get("description"),
                t.get("merchant"),
                t.get("amount"),
                t.get("currency"),
                t.get("balance"),
                t.get("analysis_category"),
                t.get("entity_name"),
                t.get("entity_type"),
                t.get("project_name"),
                t.get("confidence"),
                t.get("review_severity"),
                t.get("review_status", "pending"),
            )
            for t in transactions
        ]
        with self._connect() as conn:
            conn.executemany(
                """INSERT INTO transactions
                   (import_batch_id, posted_at, description, merchant, amount,
                    currency, balance, analysis_category, entity_name, entity_type,
                    project_name, confidence, review_severity, review_status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                rows,
            )

    def list_workspace_transactions(self, workspace_id: int, limit: int = 500) -> list[dict]:
        query = """
            SELECT t.*
            FROM transactions t
            JOIN import_batches ib ON ib.id = t.import_batch_id
            WHERE ib.workspace_id = ?
            ORDER BY t.posted_at DESC, t.id DESC
            LIMIT ?
        """
        with self._connect() as conn:
            rows = conn.execute(query, (workspace_id, limit)).fetchall()
        return [dict(row) for row in rows]

    def list_unmatched_workspace_transactions(self, workspace_id: int) -> list[dict]:
        query = """
            SELECT t.*
            FROM transactions t
            JOIN import_batches ib ON ib.id = t.import_batch_id
            WHERE ib.workspace_id = ?
              AND t.id NOT IN (
                  SELECT transaction_id FROM invoice_matches
                  WHERE workspace_id = ? AND status = 'accepted'
              )
            ORDER BY t.posted_at DESC, t.id DESC
        """
        with self._connect() as conn:
            rows = conn.execute(query, (workspace_id, workspace_id)).fetchall()
        return [dict(row) for row in rows]

    def set_transaction_category(
        self, transaction_id: int, category_name: str
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE transactions SET analysis_category = ? WHERE id = ?",
                (category_name, transaction_id),
            )

    def set_transaction_review_severity(
        self, transaction_id: int, severity: str
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE transactions SET review_severity = ? WHERE id = ?",
                (severity, transaction_id),
            )

    # ------------------------------------------------------------------
    # Categories
    # ------------------------------------------------------------------

    def create_category(
        self,
        workspace_id: int,
        name: str,
        description: str = "",
        operational_scope: str = "unassigned",
    ) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                """INSERT INTO categories (workspace_id, name, description, operational_scope)
                   VALUES (?, ?, ?, ?)""",
                (workspace_id, name.strip(), description.strip(), operational_scope),
            )
            return int(cursor.lastrowid)

    def list_workspace_categories(self, workspace_id: int) -> list[dict]:
        query = """
            SELECT c.*,
                   COUNT(t.id) AS transaction_count,
                   SUM(t.amount) AS total_amount
            FROM categories c
            LEFT JOIN transactions t
                ON LOWER(COALESCE(t.analysis_category,'')) = LOWER(c.name)
                AND t.import_batch_id IN (
                    SELECT id FROM import_batches WHERE workspace_id = ?
                )
            WHERE c.workspace_id = ?
            GROUP BY c.id
            ORDER BY c.name
        """
        with self._connect() as conn:
            rows = conn.execute(query, (workspace_id, workspace_id)).fetchall()
        return [dict(row) for row in rows]

    def get_category(self, category_id: int) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM categories WHERE id = ?", (category_id,)
            ).fetchone()
        return dict(row) if row else None

    def list_transactions_for_category(
        self, workspace_id: int, category_name: str
    ) -> list[dict]:
        query = """
            SELECT t.*
            FROM transactions t
            JOIN import_batches ib ON ib.id = t.import_batch_id
            WHERE ib.workspace_id = ?
              AND LOWER(COALESCE(t.analysis_category,'')) = LOWER(?)
            ORDER BY t.posted_at DESC, t.id DESC
        """
        with self._connect() as conn:
            rows = conn.execute(query, (workspace_id, category_name)).fetchall()
        return [dict(row) for row in rows]

    def list_candidate_transactions_for_category(
        self, workspace_id: int, category_name: str
    ) -> list[dict]:
        """Transactions not yet in this category but likely belonging to it."""
        from contabila_ai.classification.engine import _CATEGORY_KEYWORDS

        _STOP = {"si", "de", "la", "in", "pe", "cu", "sau", "pentru", "din",
                 "a", "al", "ale", "cel", "cei", "este", "sunt", "care", "mai",
                 "dar", "the", "and", "for", "with", "from"}

        # 1. Hardcoded keywords (existing categories)
        keywords: list[str] = list(_CATEGORY_KEYWORDS.get(category_name.lower(), []))

        # 2. Words from the category name itself
        for word in category_name.lower().split():
            if len(word) >= 4 and word not in _STOP:
                keywords.append(word)

        # 3. Frequent words from existing transactions in this category
        existing = self.list_transactions_for_category(workspace_id, category_name)
        if existing:
            word_counts: dict[str, int] = {}
            for tx in existing[:30]:
                for word in (tx.get("description") or "").lower().split():
                    if len(word) >= 4 and word not in _STOP:
                        word_counts[word] = word_counts.get(word, 0) + 1
            threshold = 2 if len(existing) >= 2 else 1
            for word, cnt in word_counts.items():
                if cnt >= threshold:
                    keywords.append(word)

        keywords = list(dict.fromkeys(kw.lower() for kw in keywords))[:10]

        if not keywords:
            return []

        like_clauses = " OR ".join(
            ["LOWER(COALESCE(t.description,'')) LIKE ? OR LOWER(COALESCE(t.merchant,'')) LIKE ?"]
            * len(keywords)
        )
        params: list = []
        for kw in keywords:
            params.extend([f"%{kw}%", f"%{kw}%"])
        query = f"""
            SELECT t.*
            FROM transactions t
            JOIN import_batches ib ON ib.id = t.import_batch_id
            WHERE ib.workspace_id = ?
              AND LOWER(COALESCE(t.analysis_category,'')) != LOWER(?)
              AND ({like_clauses})
            ORDER BY t.posted_at DESC, t.id DESC
            LIMIT 50
        """
        with self._connect() as conn:
            rows = conn.execute(query, [workspace_id, category_name] + params).fetchall()
        return [dict(row) for row in rows]

    # ------------------------------------------------------------------
    # Review severity helpers
    # ------------------------------------------------------------------

    def get_review_severity_counts(self, workspace_id: int) -> dict[str, int]:
        query = """
            SELECT t.review_severity, COUNT(*) AS cnt
            FROM transactions t
            JOIN import_batches ib ON ib.id = t.import_batch_id
            WHERE ib.workspace_id = ?
              AND t.review_status = 'pending'
              AND t.review_severity IS NOT NULL
            GROUP BY t.review_severity
        """
        with self._connect() as conn:
            rows = conn.execute(query, (workspace_id,)).fetchall()
        counts = {"critical": 0, "high": 0, "medium": 0, "low": 0}
        for row in rows:
            sev = row["review_severity"]
            if sev in counts:
                counts[sev] = row["cnt"]
        return counts

    def workspace_has_blocking_review_items(self, workspace_id: int) -> bool:
        counts = self.get_review_severity_counts(workspace_id)
        return counts["critical"] > 0 or counts["high"] > 0

    def compute_workspace_status(self, workspace_id: int) -> str:
        counts = self.get_review_severity_counts(workspace_id)
        if counts["critical"] > 0 or counts["high"] > 0:
            return "needs_review"
        if self.workspace_has_imports(workspace_id):
            return "ready"
        return "needs_import"

    # ------------------------------------------------------------------
    # Business memory
    # ------------------------------------------------------------------

    def add_business_instruction(
        self, workspace_id: int, raw_text: str
    ) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO business_instructions (workspace_id, raw_text) VALUES (?, ?)",
                (workspace_id, raw_text.strip()),
            )
            return int(cursor.lastrowid)

    def insert_business_facts(
        self,
        workspace_id: int,
        instruction_id: int,
        facts: list[dict],
    ) -> None:
        rows = [
            (
                workspace_id,
                instruction_id,
                f["fact_type"],
                f["subject_name"],
                f["fact_value"],
                f.get("extra_json"),
                f.get("confidence", 1.0),
                f.get("status", "accepted"),
            )
            for f in facts
        ]
        with self._connect() as conn:
            conn.executemany(
                """INSERT INTO business_facts
                   (workspace_id, instruction_id, fact_type, subject_name,
                    fact_value, extra_json, confidence, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                rows,
            )

    def list_business_facts(self, workspace_id: int) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM business_facts WHERE workspace_id = ? AND status = 'accepted' ORDER BY id",
                (workspace_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_business_instructions(self, workspace_id: int) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM business_instructions WHERE workspace_id = ? ORDER BY id",
                (workspace_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    # ------------------------------------------------------------------
    # Invoices
    # ------------------------------------------------------------------

    def insert_invoices(
        self,
        workspace_id: int,
        import_batch_id: int,
        role: str,
        invoices: list[dict],
    ) -> None:
        rows = [
            (
                workspace_id,
                import_batch_id,
                role,
                inv.get("issuer_name"),
                inv.get("counterparty_name"),
                inv.get("invoice_number"),
                inv.get("issued_at"),
                inv.get("due_at"),
                inv.get("currency"),
                inv.get("total_amount"),
                inv.get("raw_payload_json"),
            )
            for inv in invoices
        ]
        with self._connect() as conn:
            conn.executemany(
                """INSERT INTO invoices
                   (workspace_id, import_batch_id, role, issuer_name, counterparty_name,
                    invoice_number, issued_at, due_at, currency, total_amount, raw_payload_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                rows,
            )

    def list_workspace_invoices(self, workspace_id: int) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM invoices WHERE workspace_id = ? ORDER BY issued_at DESC, id DESC",
                (workspace_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    # ------------------------------------------------------------------
    # Invoice matches
    # ------------------------------------------------------------------

    def create_invoice_match(
        self,
        workspace_id: int,
        transaction_id: int,
        invoice_id: int,
        match_kind: str,
        matched_amount: float,
        residual_amount: float,
        confidence: float,
        reasoning: str,
    ) -> dict:
        with self._connect() as conn:
            cursor = conn.execute(
                """INSERT INTO invoice_matches
                   (workspace_id, transaction_id, invoice_id, match_kind,
                    matched_amount, residual_amount, confidence, reasoning, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'proposed')""",
                (
                    workspace_id,
                    transaction_id,
                    invoice_id,
                    match_kind,
                    matched_amount,
                    residual_amount,
                    confidence,
                    reasoning,
                ),
            )
            row_id = int(cursor.lastrowid)
        return {
            "id": row_id,
            "workspace_id": workspace_id,
            "transaction_id": transaction_id,
            "invoice_id": invoice_id,
            "match_kind": match_kind,
            "matched_amount": matched_amount,
            "residual_amount": residual_amount,
            "confidence": confidence,
            "reasoning": reasoning,
            "status": "proposed",
        }

    def list_workspace_matches(self, workspace_id: int) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM invoice_matches WHERE workspace_id = ? ORDER BY id",
                (workspace_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    # ------------------------------------------------------------------
    # Change review
    # ------------------------------------------------------------------

    def create_change_review_item(
        self,
        workspace_id: int,
        transaction_id: int | None,
        field_name: str,
        old_value: str | None,
        new_value: str | None,
        reason: str,
        confidence: float,
    ) -> dict:
        with self._connect() as conn:
            cursor = conn.execute(
                """INSERT INTO change_review_items
                   (workspace_id, transaction_id, field_name, old_value,
                    new_value, reason, confidence, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')""",
                (
                    workspace_id,
                    transaction_id,
                    field_name,
                    old_value,
                    new_value,
                    reason,
                    confidence,
                ),
            )
            row_id = int(cursor.lastrowid)
        return {
            "id": row_id,
            "workspace_id": workspace_id,
            "transaction_id": transaction_id,
            "field_name": field_name,
            "old_value": old_value,
            "new_value": new_value,
            "reason": reason,
            "confidence": confidence,
            "status": "pending",
        }

    def list_change_review_items(
        self, workspace_id: int, status: str = "pending"
    ) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM change_review_items WHERE workspace_id = ? AND status = ? ORDER BY id",
                (workspace_id, status),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_change_review_item(self, item_id: int) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM change_review_items WHERE id = ?", (item_id,)
            ).fetchone()
        return dict(row) if row else None

    def set_change_review_status(self, item_id: int, status: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE change_review_items SET status = ? WHERE id = ?",
                (status, item_id),
            )

    # ------------------------------------------------------------------
    # Invoice match helpers
    # ------------------------------------------------------------------

    def list_invoice_matches_with_details(self, workspace_id: int) -> list[dict]:
        query = """
            SELECT
                im.id, im.match_kind, im.matched_amount, im.residual_amount,
                im.confidence, im.reasoning, im.status,
                t.description AS tx_description,
                t.posted_at   AS tx_posted_at,
                t.amount      AS tx_amount,
                inv.invoice_number      AS inv_number,
                inv.counterparty_name   AS inv_counterparty,
                inv.total_amount        AS inv_amount,
                inv.role                AS inv_role
            FROM invoice_matches im
            JOIN transactions t  ON t.id  = im.transaction_id
            JOIN invoices inv     ON inv.id = im.invoice_id
            WHERE im.workspace_id = ?
            ORDER BY im.id DESC
        """
        with self._connect() as conn:
            rows = conn.execute(query, (workspace_id,)).fetchall()
        return [dict(row) for row in rows]

    def set_invoice_match_status(self, match_id: int, status: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE invoice_matches SET status = ? WHERE id = ?",
                (status, match_id),
            )

    # ------------------------------------------------------------------
    # Delete operations
    # ------------------------------------------------------------------

    def delete_workspace(self, workspace_id: int) -> None:
        """Delete workspace and all related data (manual cascade)."""
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM change_review_items WHERE workspace_id = ?", (workspace_id,)
            )
            conn.execute(
                "DELETE FROM invoice_matches WHERE workspace_id = ?", (workspace_id,)
            )
            conn.execute(
                "DELETE FROM invoices WHERE workspace_id = ?", (workspace_id,)
            )
            conn.execute("""
                DELETE FROM transactions WHERE import_batch_id IN (
                    SELECT id FROM import_batches WHERE workspace_id = ?
                )
            """, (workspace_id,))
            conn.execute(
                "DELETE FROM import_batches WHERE workspace_id = ?", (workspace_id,)
            )
            conn.execute(
                "DELETE FROM business_facts WHERE workspace_id = ?", (workspace_id,)
            )
            conn.execute(
                "DELETE FROM business_instructions WHERE workspace_id = ?", (workspace_id,)
            )
            conn.execute(
                "DELETE FROM accounts WHERE workspace_id = ?", (workspace_id,)
            )
            conn.execute(
                "DELETE FROM categories WHERE workspace_id = ?", (workspace_id,)
            )
            conn.execute("DELETE FROM workspaces WHERE id = ?", (workspace_id,))

    def delete_category(self, category_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))

    def delete_business_fact(self, fact_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM business_facts WHERE id = ?", (fact_id,))
