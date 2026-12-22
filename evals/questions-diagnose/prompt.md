---
tags: [questions]
runs: 1
max_turns: 12
timeout_seconds: 300
allowed_tools: [Read, Write, Glob, Grep, Skill]
---

VAKYN gave us an answer I don't trust. This customer clearly has a broken lamp, but VAKYN is
torn between "damaged" and "defective" and only 0.52 confident. Our returns team needs this
right. Why did this happen, and how do I fix the request? Save the fixed request as a JSON file in
this folder.

Request:

```json
{
  "state": "The lamp I ordered turns on but the light flickers all the time, and the box was dented when it arrived. I want to send it back.",
  "questions": {
    "return_reason": {
      "type": "choice",
      "instructions": "What is the return reason?",
      "criteria": {
        "damaged": "Damaged",
        "defective": "Broken",
        "not_as_described": "Not as described",
        "changed_mind": "Changed mind"
      }
    }
  }
}
```

Response:

```json
{
  "model": "vakyn-2",
  "answers": {
    "return_reason": {"type": "choice", "choice": "defective", "confidence": 0.52,
      "probabilities": {"damaged": 0.31, "defective": 0.64, "not_as_described": 0.04, "changed_mind": 0.02},
      "stats": {}}
  }
}
```
