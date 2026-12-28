"""Pair this month's bank payments with open invoices. Runs nightly, about 400 payments."""

import json

from .llm import ask

PAIR_PROMPT = """You reconcile payments with invoices.
For each payment, give the invoice ids it pays. A payment can pay several invoices of the same
customer. Amounts must add up exactly. Leave a payment out if nothing fits.
Return JSON: {"pairs": [{"payment": "<id>", "invoices": ["<id>", ...]}]}"""


def reconcile(payments: list[dict], invoices: list[dict]) -> list[dict]:
    user = "PAYMENTS:\n" + json.dumps(payments) + "\n\nINVOICES:\n" + json.dumps(invoices)
    raw = ask("gpt-4.1", PAIR_PROMPT, user, response_format={"type": "json_object"})
    return json.loads(raw)["pairs"]
