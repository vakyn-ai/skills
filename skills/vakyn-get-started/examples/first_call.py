"""First call over plain HTTP, Python standard library only (nothing to install).

Needs VAKYN_API_KEY (vk_...). VAKYN_BASE_URL is optional (default https://api.vakyn.com); VAKYN_MODEL is
optional (left out, vakyn-latest answers).
"""

import json
import os
import sys
import urllib.request

BASE_URL = os.environ.get("VAKYN_BASE_URL", "https://api.vakyn.com")
MODEL = os.environ.get("VAKYN_MODEL")
if not os.environ.get("VAKYN_API_KEY"):
    sys.exit("VAKYN_API_KEY is not set: load ~/.config/vakyn/env first (see the vakyn-get-started skill)")

body = {
    "state": {
        "channel": "email",
        "customer": {"plan": "team", "seats": 12},
        "message": "Since this morning nobody on our team can sign in. We have a client demo at 3pm.",
    },
    "questions": {
        "outage": {
            "type": "noul",
            "instructions": "Does the customer's message say they cannot use the product right now?",
        },
        "team": {
            "type": "choice",
            "instructions": "Which team should handle the customer's message?",
            "criteria": {
                "billing": "Invoices, charges and refunds",
                "access": "Sign-in, passwords and permissions",
                "product": "Bugs and how-to questions",
                "other": "A topic outside billing, sign-in and the product, such as sales or partnerships",
            },
        },
        "urgency": {
            "type": "score",
            "instructions": "How soon does the customer's message need a reply?",
            "criteria": ["Can wait a few days", "Today", "Within the hour"],
        },
        "demo_time": {
            "type": "span",
            "instructions": "The time of the customer's client demo",
        },
        "people_affected": {
            "type": "estimate",
            "unit": "count",
            "min": 0,
            "max": 1000,
            "instructions": "How many people on the customer's team cannot sign in?",
        },
    },
}
if MODEL:
    body["model"] = MODEL

req = urllib.request.Request(
    f"{BASE_URL}/v1/systemone",
    data=json.dumps(body).encode(),
    headers={"Authorization": f"Bearer {os.environ['VAKYN_API_KEY']}", "Content-Type": "application/json"},
)
with urllib.request.urlopen(req, timeout=30) as r:
    request_id = r.headers.get("x-vakyn-request-id")
    answers = json.load(r)["answers"]

team = answers["team"]
print("outage :", answers["outage"]["noul"])
print("team   :", team["choice"], team["confidence"])
print("urgency:", answers["urgency"]["score"])
demo = answers["demo_time"]  # extract: the value and the text it was read from
print("demo   :", demo["value"], demo["confidence"], "cited:", (demo["citation"] or {}).get("text"))
people = answers["people_affected"]  # estimate: the middle value and the 80% range
print("people :", people["value"], f"(80% range {people['low']} to {people['high']} {people['unit']})")
print("request:", request_id)
