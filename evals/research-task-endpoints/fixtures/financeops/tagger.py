"""Tag supplier emails with every topic that applies, 100 at a time, for the weekly report."""

import json

from .llm import ask

TOPICS = ["late_payment", "price_change", "bank_details_change", "dispute", "new_contract"]

TAG_PROMPT = f"""For each email, list every topic that applies from: {", ".join(TOPICS)}.
An email can have no topic. Return JSON: {{"tags": {{"<email id>": ["<topic>", ...]}}}}"""


def tag_batch(emails: list[dict]) -> dict[str, list[str]]:
    raw = ask("gpt-4.1-mini", TAG_PROMPT, json.dumps(emails), response_format={"type": "json_object"})
    tags = json.loads(raw)["tags"]
    return {k: [t for t in v if t in TOPICS] for k, v in tags.items()}
