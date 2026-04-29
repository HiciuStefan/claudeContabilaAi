import os
from abc import ABC, abstractmethod
from datetime import date

QUERY_INTENT_TOOL = {
    "name": "execute_finance_query",
    "description": (
        "Extract structured query intent from a Romanian finance question. "
        "Always call this tool."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "direction": {
                "type": ["string", "null"],
                "enum": ["payments", "receipts", "net", None],
                "description": "payments=iesiri/plati (amount<0), receipts=incasari/intrari (amount>0), net=ambele, null=orice directie",
            },
            "entity_name": {
                "type": ["string", "null"],
                "description": "Firma sau persoana mentionata (ex: 'Rompetrol', 'Andrei'). null daca nu e specificata.",
            },
            "category_name": {
                "type": ["string", "null"],
                "description": "Categoria tranzactiei (ex: 'motorina', 'software', 'salarii'). null daca nu e specificata.",
            },
            "year": {
                "type": ["integer", "null"],
                "description": "Anul (ex: 2026). null daca nu e specificat.",
            },
            "month": {
                "type": ["integer", "null"],
                "description": "Luna de start 1-12. Pentru trimestre: T1=1, T2=4, T3=7, T4=10. null daca nu e specificata.",
            },
            "month_end": {
                "type": ["integer", "null"],
                "description": "Luna de sfarsit pentru range 1-12. Ex T1: month=1, month_end=3. null pentru luna singulara.",
            },
            "project_name": {
                "type": ["string", "null"],
                "description": "Proiect specific mentionat. null daca nu e specificat.",
            },
            "needs_clarification": {
                "type": "boolean",
                "description": "true daca intrebarea e prea vaga pentru o interogare utila.",
            },
            "clarification_question": {
                "type": ["string", "null"],
                "description": "Intrebarea de clarificare in romana daca needs_clarification=true. null altfel.",
            },
        },
        "required": [
            "direction", "entity_name", "category_name",
            "year", "month", "month_end", "project_name",
            "needs_clarification", "clarification_question",
        ],
    },
}

_STATIC_SYSTEM_PROMPT = """Esti un asistent financiar-contabil pentru firme romanesti.

Sarcina ta: extrage intent structurat din intrebari despre tranzactii bancare, facturi si cheltuieli. Intotdeauna apeleaza tool-ul execute_finance_query.

Reguli de interpretare a directiei:
- "platit / cheltuieli / iesiri / cost / cheltuit" → direction="payments" (amount < 0)
- "incasat / intrari / venituri / primit / revenue" → direction="receipts" (amount > 0)
- Fara directie specificata → direction=null

Reguli pentru date relative (foloseste contextul din mesaj):
- "luna asta" → luna si anul curent
- "luna trecuta" → luna anterioara
- "anul asta" → anul curent
- "trimestrul 1 / T1" → month=1, month_end=3
- "trimestrul 2 / T2" → month=4, month_end=6
- "trimestrul 3 / T3" → month=7, month_end=9
- "trimestrul 4 / T4" → month=10, month_end=12
- "primul semestru" → month=1, month_end=6
- "al doilea semestru" → month=7, month_end=12

Cand sa ceri clarificari (needs_clarification=true):
- Intrebarea e prea vaga si nu exista nicio constrangere utila (ex: "arata tot")
- Ambiguitate reala care schimba fundamental rezultatul

Nu cere clarificari pentru intrebari normale chiar daca lipsesc unele filtre."""


def _date_context() -> str:
    today = date.today()
    return (
        f"Context temporal: azi este {today.strftime('%d %B %Y')} "
        f"(ziua={today.day}, luna={today.month}, anul={today.year})."
    )


class BaseLLMClient(ABC):
    @abstractmethod
    def extract_query_intent(self, question: str) -> dict:
        """Return the tool input dict from execute_finance_query."""


class AnthropicLLMClient(BaseLLMClient):
    def __init__(self, model: str | None = None, api_key: str | None = None):
        import anthropic
        self._model = model or os.environ.get("LLM_MODEL", "claude-haiku-4-5")
        self._client = anthropic.Anthropic(
            api_key=api_key or os.environ.get("ANTHROPIC_API_KEY")
        )

    def extract_query_intent(self, question: str) -> dict:
        response = self._client.messages.create(
            model=self._model,
            max_tokens=512,
            system=[
                {
                    "type": "text",
                    "text": _STATIC_SYSTEM_PROMPT,
                    "cache_control": {"type": "ephemeral"},
                },
                {
                    "type": "text",
                    "text": _date_context(),
                },
            ],
            tools=[QUERY_INTENT_TOOL],
            tool_choice={"type": "any"},
            messages=[{"role": "user", "content": question}],
        )
        for block in response.content:
            if block.type == "tool_use" and block.name == "execute_finance_query":
                return block.input
        return {
            "needs_clarification": True,
            "clarification_question": "Nu am putut interpreta intrebarea. Te rog reformuleaza.",
        }


class OpenAICompatibleLLMClient(BaseLLMClient):
    """Works with Ollama, vLLM, LM Studio, or any OpenAI-compatible server."""

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
    ):
        from openai import OpenAI
        self._model = model or os.environ.get("LLM_MODEL", "llama3")
        self._client = OpenAI(
            base_url=base_url or os.environ.get("LLM_BASE_URL", "http://localhost:11434/v1"),
            api_key=api_key or os.environ.get("LLM_API_KEY", "ollama"),
        )

    def extract_query_intent(self, question: str) -> dict:
        import json

        tool_def = {
            "type": "function",
            "function": {
                "name": QUERY_INTENT_TOOL["name"],
                "description": QUERY_INTENT_TOOL["description"],
                "parameters": QUERY_INTENT_TOOL["input_schema"],
            },
        }
        response = self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": _STATIC_SYSTEM_PROMPT + "\n\n" + _date_context()},
                {"role": "user", "content": question},
            ],
            tools=[tool_def],
            tool_choice={"type": "function", "function": {"name": "execute_finance_query"}},
            max_tokens=512,
        )
        msg = response.choices[0].message
        if msg.tool_calls:
            return json.loads(msg.tool_calls[0].function.arguments)
        return {
            "needs_clarification": True,
            "clarification_question": "Nu am putut interpreta intrebarea. Te rog reformuleaza.",
        }


_CLIENT_INSTANCE: BaseLLMClient | None = None


def get_llm_client() -> BaseLLMClient:
    global _CLIENT_INSTANCE
    if _CLIENT_INSTANCE is None:
        provider = os.environ.get("LLM_PROVIDER", "anthropic").lower()
        if provider == "openai_compatible":
            _CLIENT_INSTANCE = OpenAICompatibleLLMClient()
        else:
            _CLIENT_INSTANCE = AnthropicLLMClient()
    return _CLIENT_INSTANCE


def reset_llm_client() -> None:
    """Reset cached singleton — for testing only."""
    global _CLIENT_INSTANCE
    _CLIENT_INSTANCE = None
