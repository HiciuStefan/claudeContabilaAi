import re

from contabila_ai.storage.store import LedgerStore


# ------------------------------------------------------------------
# Deterministic instruction parser
# ------------------------------------------------------------------

_ENTITY_TYPES = {
    "partener": "partner",
    "colaborator": "collaborator",
    "asociat": "associate",
    "furnizor": "general_vendor",
    "banca": "bank",
    "stat": "state",
}

# Pattern: "<Name> e <entity_type>" or "<Name> este <entity_type>"
_IS_ENTITY_RE = re.compile(
    r"^(.+?)\s+(?:e|este)\s+(" + "|".join(_ENTITY_TYPES.keys()) + r")\s*$",
    re.IGNORECASE,
)

# Pattern: "<Name1> si <Name2> lucreaza pe proiectul <Project>"
_PROJECT_ASSIGN_RE = re.compile(
    r"^(.+?)\s+lucreaza pe proiectul\s+(.+)$",
    re.IGNORECASE,
)

# Pattern: "am facut o <category> intre <year1>-<year2>"
_CATEGORY_PERIOD_RE = re.compile(
    r"^am facut (?:o |un )?(.+?)\s+intre\s+(\d{4})[–\-](\d{4})\s*.*$",
    re.IGNORECASE,
)


def parse_instruction_to_facts(raw_text: str) -> list[dict]:
    text = raw_text.strip()

    # Entity type assertion
    m = _IS_ENTITY_RE.match(text)
    if m:
        subject = m.group(1).strip()
        entity_type = _ENTITY_TYPES[m.group(2).lower()]
        return [{"fact_type": "entity_type", "subject_name": subject, "fact_value": entity_type}]

    # Project assignment (supports multiple names separated by "si")
    m = _PROJECT_ASSIGN_RE.match(text)
    if m:
        names_raw = m.group(1)
        project_name = m.group(2).strip(" ?.")
        names = [n.strip() for n in re.split(r"\s+si\s+", names_raw, flags=re.IGNORECASE) if n.strip()]
        return [
            {"fact_type": "project_assignment", "subject_name": name, "fact_value": project_name}
            for name in names
        ]

    # Category period
    m = _CATEGORY_PERIOD_RE.match(text)
    if m:
        category = m.group(1).strip().lower()
        year_start = m.group(2)
        year_end = m.group(3)
        return [{
            "fact_type": "category_period",
            "subject_name": category,
            "fact_value": f"{year_start}-{year_end}",
        }]

    # Fallback: store as a generic note
    return [{"fact_type": "note", "subject_name": "workspace", "fact_value": text}]


# ------------------------------------------------------------------
# Service
# ------------------------------------------------------------------

class MemoryService:
    def __init__(self, store: LedgerStore) -> None:
        self._store = store

    def add_instruction(self, workspace_id: int, raw_text: str) -> dict:
        instruction_id = self._store.add_business_instruction(workspace_id, raw_text)
        facts = parse_instruction_to_facts(raw_text)
        self._store.insert_business_facts(workspace_id, instruction_id, facts)
        return {
            "instruction_id": instruction_id,
            "facts_count": len(facts),
            "facts": facts,
        }

    def get_workspace_facts(self, workspace_id: int) -> list[dict]:
        return self._store.list_business_facts(workspace_id)
