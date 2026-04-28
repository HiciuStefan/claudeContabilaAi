import re
import unicodedata


def _normalize_entity_name(name: str) -> str:
    name = name.upper().strip()
    name = unicodedata.normalize("NFKD", name)
    name = re.sub(r"\s+(SRL|SA|RA|PFA|II|IF)$", "", name)
    name = re.sub(r"[^A-Z0-9 ]", "", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name


_CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "motorina": ["motorina", "carburant", "petrom", "rompetrol", "mol ", "lukoil", "benzina"],
    "software": ["aws", "amazon web", "github", "digitalocean", "heroku", "vercel", "netlify", "atlassian", "jira"],
    "marketing": ["google ads", "facebook ads", "meta ads", "linkedin ads"],
    "echipamente": ["emag", "altex", "flanco", "apple store", "lenovo", "dell", "hp "],
    "casa": ["dedeman", "leroy merlin", "ikea", "bauhaus", "hornbach"],
}

_ENTITY_KEYWORDS: dict[str, list[str]] = {
    "bank": ["comision", "dobanda", "taxa administrare", "cash withdrawal", "atm"],
    "state": ["anaf", "dgfp", "trezorerie", "impozit", "taxa", "cas ", "cass", "contributie"],
}


def _classify_from_description(transaction: dict) -> dict:
    desc = (transaction.get("description") or "").lower()
    merchant = (transaction.get("merchant") or "").lower()
    text = f"{desc} {merchant}"

    category = None
    for cat, keywords in _CATEGORY_KEYWORDS.items():
        if any(kw in text for kw in keywords):
            category = cat
            break

    entity_type = None
    for etype, keywords in _ENTITY_KEYWORDS.items():
        if any(kw in text for kw in keywords):
            entity_type = etype
            break

    amount = transaction.get("amount") or 0
    confidence = 0.7 if category else 0.3

    return {
        "analysis_category": category,
        "entity_type": entity_type,
        "confidence": confidence,
    }


def _lookup_entity_override(
    transaction: dict, business_facts: list[dict]
) -> str | None:
    merchant_norm = _normalize_entity_name(
        str(transaction.get("merchant") or transaction.get("description") or "")
    )
    for fact in business_facts:
        if fact.get("fact_type") != "entity_type":
            continue
        subject_norm = _normalize_entity_name(str(fact.get("subject_name") or ""))
        if subject_norm and subject_norm in merchant_norm:
            return str(fact["fact_value"])
    return None


def classify_transaction(
    transaction: dict, business_facts: list[dict] | None = None
) -> dict:
    result = _classify_from_description(transaction)
    override = _lookup_entity_override(transaction, business_facts or [])
    if override:
        result["entity_type"] = override
        result["confidence"] = min(1.0, result["confidence"] + 0.3)
    return result


def classify_workspace_transactions(
    transactions: list[dict], business_facts: list[dict]
) -> list[dict]:
    return [
        {**tx, **classify_transaction(tx, business_facts)}
        for tx in transactions
    ]
