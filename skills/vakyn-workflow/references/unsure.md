# The unsure path

Every decision in a design says what happens when VAKYN is unsure. Pick the path by what a wrong
answer costs and who can fix it.

## Where unsure answers go

| Path | Use when | Examples |
|---|---|---|
| A person | a mistake is costly or visible to customers | refunds, legal, safety, published claims |
| A chat model | the old chat-model flow still works and is good enough as a fallback | tool pick, best match |
| A review queue | the work can wait and someone checks a list daily | triage, rubric grades |
| A fixed default | a plain safe next step exists | ask form fields in a fixed order |

## When an answer is unsure

| Type | Unsure when | Code |
|---|---|---|
| `choice` | the pick is the escape option, or `confidence` is below the setting | `pick.choice == "other" or pick.confidence < MIN_CONFIDENCE` |
| `noul` | between two settings (the middle band) | `CLEAR < p < FLAG` |
| `score` | `confidence` below the setting, or a risky level has real probability | `s.confidence < MIN_CONFIDENCE or s.probabilities["3"] > 0.2` |
| extract (scalar) | `confidence` below the setting, or `value` is `null` on a required field | `a.confidence < MIN_CONFIDENCE or a.value is None` |
| extract (`list`) | any `items[].confidence` below the setting, `items[].value` is `None`, or a sum check fails | `min((i["confidence"] for i in a["items"]), default=0) < MIN_CONFIDENCE` |
| `estimate` | range wider than the decision accepts, the range straddles your own cut, or `"open": true` (bound hit) | `a.get("open") or a["high"] - a["low"] > MAX_WIDTH` or `a["low"] < BUDGET <= a["high"]` |

Starting values for `MIN_CONFIDENCE` live on one page; `MAX_WIDTH` and `BUDGET` come from the
decision itself, in the estimate's unit:
[thresholds](../../vakyn-check/references/thresholds.md#starting-values-and-sample-sizes).

Escape options (`other`, `none`, `no_good_match`, `not_enough_evidence`, `needs_person`) are
answers, not errors: each has its own path in code.

When the path is a person, add `"evidence": true` to the request and show the cited sentences
next to the answer ([evidence](../../vakyn-get-started/references/api.md#evidence)); their score is
relevance, not correctness — drop low-scoring sentences in code.

## Settings, not guesses

- Write each threshold as a named setting with a comment that it is tuned on the person's data.
- Starting values, by what a mistake costs, and how many labeled records you need:
  [thresholds](../../vakyn-check/references/thresholds.md#starting-values-and-sample-sizes).
  Mark them in code as starting values.
- Confidence is not accuracy ([confidence](../../vakyn-questions/references/confidence.md)).
  The real numbers come from records where the right answer is known: the `vakyn-check` skill.
- Many unsure answers usually mean a weak question, not a hard input. Read
  [diagnose](../../vakyn-questions/references/diagnose.md) before lowering a threshold.

## Log it

Log the request id, the full probabilities and the path taken for every answer. That log is what
`vakyn-check` reads to set thresholds and find weak options.
