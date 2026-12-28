"""Help-centre search: keyword search finds 50 articles, the model puts the best first."""

import json

from .llm import ask

RERANK_PROMPT = """Order these help articles by how well they answer the user's question.
Return a JSON list of article ids, best first."""


def rerank(query: str, hits: list[dict]) -> list[str]:
    user = f"QUESTION: {query}\n\nARTICLES:\n" + json.dumps(hits)
    raw = ask("gpt-4.1-mini", RERANK_PROMPT, user, response_format={"type": "json_object"})
    return json.loads(raw)["ids"]
