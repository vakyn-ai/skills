# API reference

VAKYN Cloud's API. Full reference: [vakyn.com/docs/api](https://vakyn.com/docs/api).

| | |
|---|---|
| Base URL | `https://api.vakyn.com` (no `/v1`) |
| Key | from [vakyn.com/console/keys](https://vakyn.com/console/keys), starts with `vk_` |
| `model` | optional: `vakyn-latest` (the default, always the newest version) or `vakyn-2` (VAKYN v2, pinned) |
| Cost | per input token from a prepaid balance; output free; calls the API answers with an error cost nothing |
| Load | 60 requests per second per key, then `429` |

| Method | Path | Does |
|---|---|---|
| `POST` | `/v1/systemone` | Answer questions about a state: decide, extract, estimate |
| `POST` | `/v1/classify` | Sort 1–128 texts into labels ([tasks](#task-endpoints)) |
| `POST` | `/v1/match` | Pair the items of two lists, such as receipts and bank payments |
| `POST` | `/v1/rank` | Order items by how well they fit, such as CVs for a job |
| `POST` | `/v1/extract` | Fill a JSON Schema from a document |
| `POST` | `/v1/compress` | Keep only the sentences that answer a query |
| `GET` | `/v1/models` | List the models and aliases with live prices (no key needed) |

Auth: `Authorization: Bearer vk_...`. Decision answers carry a request id (the
`x-vakyn-request-id` header); log it. Refusals before the model runs (a bad key, a suspended
organization, too many requests, a body that is not JSON) come without one. Calling it from code: [HTTP guide](http.md).
There is no streaming and no general batch endpoint (only `/v1/classify` takes up to 128 texts at once): send independent requests concurrently instead.

## Request

```json
{
  "state": {"channel": "email",
            "customer": {"plan": "team", "seats": 12, "months_active": 14},
            "message": "Since this morning nobody on our team can sign in. We have a client demo at 3pm."},
  "questions": {
    "outage":  {"type": "noul", "instructions": "Is the customer unable to use the product?"},
    "team":    {"type": "choice", "instructions": "Which team should handle this?",
                "criteria": {"billing": "Invoices, charges and refunds",
                             "access": "Sign-in, passwords and permissions",
                             "product": "Bugs and how-to questions"}},
    "urgency": {"type": "score", "instructions": "How soon does this need a reply?",
                "criteria": ["Can wait", "Today", "Within the hour"]}
  }
}
```

- `model`: leave it out (`vakyn-latest` answers), or name `vakyn-2` to stay on v2 when a newer
  version comes out. A name the API does not know gets a `400`.
- `state`: a string, an object or an array; never null. Every question sees all of it.
- `questions`: an object; the key is the question's name and the key you read the answer by.
  - `type`: `noul`, `choice`, `score`, an [extract](#extract) type (`span`, `number`, `integer`,
    `datetime`, `duration`, `list`) or [`estimate`](#estimate).
  - `instructions`: the question, in words. A string, or an object or list (shown to the model
    as `key: value` and `- item` lines). It must carry the whole question: the question's name
    is never sent to the model.
  - `criteria`:
    - `choice`: required object `{option: description}`, 1–255 options (use at least 2). The
      option name is sent with its description; a description may be a string, object or list.
    - `score`: required list of level descriptions, lowest first, 1–10 levels (use at least 2).
      A level may be a string, object or list.
    - `noul`: optional `{"true": "...", "false": "..."}` to define what yes and no mean.
- `evidence`: optional, `true` or 1–20 ([evidence](#evidence)).
- Fields the server does not know are ignored, so check the spelling. Questions in one request cannot see each other's answers; the state is read
  once for all of them.

## Response

```json
{
  "model": "vakyn-2",
  "answers": {
    "outage":  {"type": "noul", "noul": 0.91, "stats": {}},
    "team":    {"type": "choice", "choice": "access", "confidence": 0.93,
                "probabilities": {"billing": 0, "access": 0.95, "product": 0.05}, "stats": {}},
    "urgency": {"type": "score", "score": 1.75, "legend": {"0": "Can wait", "1": "Today", "2": "Within the hour"},
                "probabilities": {"0": 0.01, "1": 0.22, "2": 0.77}, "confidence": 0.63, "stats": {}}
  },
  "usage": {"input_tokens": 127, "output_tokens": 0},
  "assets_used": null
}
```

(The answer VAKYN gave to the request above. `model` names the version that answered, also when
the request named `vakyn-latest` or left `model` out.)

- `noul`: probability that the answer is yes. There is no separate confidence: distance from 0.5
  is the confidence.
- `choice`: the top option, its `confidence`, and `probabilities` over every option.
- `score`: the probability-weighted level (fractional), the `legend`, and `probabilities` per level.
  Round or threshold it in code; the top level is `max(probabilities)`.
- `noul`, `choice` and `score` values are rounded to 2 decimals; estimates to 3 significant
  digits. The numbers can move between calls, more with several
  requests in flight. Keep thresholds away from knife-edges, and compare stored answers with a
  tolerance, never for exact equality.

## Extract

Reads a value the document states, with where it was read. Same call, same state, next to the
other questions. Full page: [vakyn.com/docs/extract](https://vakyn.com/docs/extract).

| Type | Reads | `value` |
|---|---|---|
| `span` | text as written: a name, a reference, an address | the text, trimmed |
| `number` | an amount, a price, a percentage | a number: `$4,990.00` → `4990.0` |
| `integer` | a count | an integer, or `null` if the text holds a fraction |
| `datetime` | a date or a time | text in `format`, `YYYY-MM-DD` by default |
| `duration` | a length of time | ISO 8601: `net 30 days` → `P30D` |
| `list` | every mention of a kind of thing | an array of `item_type` values (`span` by default) |

Optional fields: `minimum`, `maximum` (`number`, `integer`: a value outside is no value), `format`
(`datetime`), `item_type` (`list`).

```json
"total":  {"type": "number", "instructions": "The total amount due"},
"issued": {"type": "datetime", "instructions": "The date the invoice was issued"}
```
```json
"total":  {"type": "number", "value": 466.5, "confidence": 1.0,
           "citation": {"start": 176, "end": 183, "text": "$466.50"}, "stats": {}},
"issued": {"type": "datetime", "value": "2026-11-28", "confidence": 0.99,
           "citation": {"start": 66, "end": 83, "text": "November 28, 2026"}, "stats": {}}
```

- `citation`: character offsets in the state as the model reads it (`state[start:end]` in Python
  gives the text back when the state is a string). `span` answers also list up to 10
  `candidates`; `list` answers have **no top-level `confidence` or `citation`** — each entry in
  `items` carries its own `value`, `confidence` and `citation`, while top-level `value` drops any
  item whose value could not be read as the type (`null`).
- No value in the document: `"value": null`, `"citation": null`, and `confidence` is how sure the
  model is that the value is absent. Cited text that does not read as the type: `value` is
  `null` and the citation stays.
- Code checks what must add up. Read the lines, the tax and the total, and check the sum in code.
  `list` can miss lines on invoices and tables: when the lines do not sum to the total, send the
  document to a person.
- Ask for `list` items one by one ("The name of every product, one entry per product"): a
  comma-separated mention can come back as one item.
- Tables read best with one cell per line or as a JSON array; columns lined up with spaces can
  run a line's text and numbers together.

## Estimate

A number the document does not state: hours a job takes, what a repair costs, when work will be
done. Full page: [vakyn.com/docs/estimate](https://vakyn.com/docs/estimate).

```json
"hours": {"type": "estimate", "unit": "hours", "min": 0, "max": 24,
          "instructions": "How many hours of work will the job take?"}
```
```json
"hours": {"type": "estimate", "value": 1.36, "low": 0.571, "high": 2.9, "unit": "hours",
          "ranges": [{"from": 0.249, "to": 0.295, "probability": 0.01}, "…"], "stats": {}}
```

- `unit`: required (`1–40` characters): `hours`, `days`, `count`, a currency code such as `USD`, or
  `date` (then `from`, the day counting starts as `YYYY-MM-DD`, is required, and the answers come
  back as ISO dates).
- `min`, `max`: the values you would call impossible, not the ones you expect. When omitted, `min`
  defaults to `0` and `max` defaults to a large unit default.
- `value` is the middle of the distribution; `low` to `high` is the range holding 80% of the
  probability. When `low`, `value` or `high` falls outside the bounds, the server clamps it to the
  bound and adds `"open": true`. A wide range or `"open": true` means the text does not say enough:
  ask for more or send it to a person.
- Each estimate question reads 48 ranges, so it costs more input tokens than a `noul`.
- A number the document states is an extract question, not an estimate.

## Evidence

Add `"evidence": true` (3 sentences per answer) or a number from 1 to 20 to the request. Each
answer gains an `evidence` list, best first; nothing else changes. Works on noul, choice, score and extract questions. `true` can return weak sentences: drop low scores in code.
Full page: [vakyn.com/docs/evidence](https://vakyn.com/docs/evidence).

```json
"damaged": {"type": "noul", "noul": 0.97, "evidence": [
  {"start": 70, "end": 138, "text": "The box was dented and one of the legs is bent, so the desk wobbles.", "score": 0.99},
  "…"], "stats": {}}
```

`score` is how relevant the sentence is to the question, not whether the answer is right. Show the
sentences to the person who reviews an unsure answer, and keep them in the audit record.

## Task endpoints

Shortcuts for common jobs, on the same model and billing (input tokens). Each takes an optional
`model` and answers with `model` and `usage` like `/v1/systemone`. Use `/v1/systemone` when the
job needs several kinds of question about one record; use a task endpoint when it is exactly that
job. Full pages: [vakyn.com/docs](https://vakyn.com/docs).

| Endpoint | Request | Answer |
|---|---|---|
| `/v1/classify` | `text` or `texts` (1–128), `labels` `[{name, rubric}]` (1–255; 1–254 with `none_label`), optional `multi_label` or `none_label` (boolean, not both), `instructions` | `top_label`, `scores` per label (with `texts`: `results`, one `{top_label, scores}` per text) |
| `/v1/match` | `left`, `right`: items `{id, text}` or `{id, fields}`; optional `instructions`, `amount` (a field name), `tolerance` (default `0`), `floor` (default `0.5`) | `groups` (`left`, `right`, `confidence`, `pairs` with `left`, `right`, `probability`, plus `left_total`, `right_total` with `amount`), `unmatched` (`left`, `right`) |
| `/v1/rank` | `instructions`, `items` `{id, text}` or `{id, fields}` (up to 1,024); optional `state`, `levels` (2–10 level descriptions, lowest first; default five, from "does not fit at all" to "fits perfectly", scores 0–4), `k` (best k only, up to 255 items) | without `k`: `ranking` (`id`, `score`, `probabilities` per level); with `k`: `ranking` (`id`, `probability`); best first |
| `/v1/extract` | `document`, `schema` (JSON Schema, `"type": "object"`); optional `evidence` | `data` in the shape of the schema; `fields` with `confidence` and `citation`, `probabilities`, or `items` (for arrays) per field (nested names joined with a dot) |
| `/v1/compress` | `document`, `query`; optional `keep` (share up to 1, or a token budget above 1, default 0.4), `context` (0–5): neighbouring sentences kept on each side, default `0` | `compressed` text, `kept` (`start`, `end`, `text`, `score`), `tokens` (`before`, `after`) |

- `classify`: `none_label` (`true`) works only without `multi_label`, adds the escape label `"none"`
  (so your own labels cannot be named `"none"`, and at most 254 are allowed). With
  `multi_label: true`, every label is a yes or no of its own; `top_label` is still returned even
  when every score is low, so check each `scores[label]` against your cut-off.
- `match` with `amount` keeps a group only when its totals agree, so one payment can match a
  receipt paid in two pieces (a group of two on the left). With `amount`, every item needs a number
  in `fields` under that name (`{id, text}` is refused). Left × right is at most 1,024 pairs, and
  tokens grow with it: filter candidates in code first (by amount, date or reference).
- `rank`: `levels` works only without `k`. With `k`, all items go into one choice (at most 255
  items and within the 32,768-token limit), and each `ranking` entry has `id` and `probability`
  (no `score` or `probabilities`). Without `k`, each item becomes one score question (at most 1,024
  items and within the 65,536-token total), and each entry has `id`, `score` and `probabilities`.
  Split or pre-filter long items in code so the packed request fits.
- `extract`: array (`list`) fields return `{"items": [...]}` in `fields` with no top-level
  `confidence` or `citation`.
- `compress`: enforces the same 32,768-token limit on `document + query` as `/v1/systemone` (over
  it returns `400`). Use it to trim a document that fits under 32,768 tokens before a chat-model
  call or before a multi-question `/v1/systemone` call that would pass 65,536 total tokens. A
  document over 32,768 tokens must be narrowed or split in code first.

Example bodies:

`/v1/classify` (single-label with `none_label`; drop `none_label` and add `"multi_label": true` for
all that apply, or pass `"texts": [...]` for up to 128 texts):

```json
{
  "text": "I was charged twice for my April invoice.",
  "labels": [
    {"name": "billing", "rubric": "Invoices, charges and refunds"},
    {"name": "access", "rubric": "Sign-in, passwords and permissions"}
  ],
  "none_label": true
}
```

Answer: `{"top_label": "billing", "scores": {"billing": 0.95, "access": 0, "none": 0.05}}`, plus
`model` and `usage` (48 input tokens).

`/v1/match` (with `amount` and `tolerance`):

```json
{
  "left": [{"id": "rc-1", "fields": {"vendor": "Hilltop Cafe", "amount": 14.8}}],
  "right": [{"id": "bk-1", "fields": {"merchant": "SQ *HILLTOP", "amount": 14.8}}],
  "amount": "amount",
  "tolerance": 0.01
}
```

Answer: one group, `{"left": ["rc-1"], "right": ["bk-1"], "confidence": 0.99, "pairs": [{"left":
"rc-1", "right": "bk-1", "probability": 0.99}], "left_total": 14.8, "right_total": 14.8}`, and
nothing in `unmatched`.

`/v1/rank` (with `k`, each `ranking` entry has `id` and `probability`; without `k`, `id`,
`score` and `probabilities`):

```json
{
  "instructions": "Rank candidates for a night-shift warehouse lead role.",
  "items": [
    {"id": "cv-1", "text": "4 years night-shift hub lead, forklift licence."},
    {"id": "cv-2", "text": "Retail store manager, 6 years."}
  ],
  "k": 1
}
```

Answer: `{"ranking": [{"id": "cv-1", "probability": 0.86}]}`.

`/v1/compress`:

```json
{
  "document": "Returns policy. You can return any item within 30 days of delivery. Items must be unused and in the original box. Refunds are issued to the original payment method within 14 days of us receiving the item. Shipping costs are not refunded unless the item arrived damaged. Gift cards cannot be returned.",
  "query": "How long do refunds take?",
  "keep": 0.4
}
```

Answer: `compressed` is "Refunds are issued to the original payment method within 14 days of
us receiving the item.", one `kept` entry (`start` 114, `end` 204, `score` 1), `tokens`
`{"before": 63, "after": 20}`. With `"context": 1` the sentences on each side are kept too.

## Limits

| Limit | Value |
|---|---|
| State plus the longest question | 32,768 tokens |
| State plus all questions | 65,536 tokens |
| Options per `choice` | 1–255 |
| Levels per `score` | 1–10 |
| Input | text: a string, a JSON object or a JSON array |
| Language | English; other languages untested: measure on your own cases first |
| Requests per second | 60 per key |

Over a limit → `400`; nothing is cut. Rough size: 1 token ≈ 4 characters of English.

## Errors

| Status | Means | Do |
|---|---|---|
| `400` | over a limit (`max_tokens_exceeded`, or a message such as "Too many texts"), an unknown model, or a body that is not JSON | shrink the state, split questions, check `model` and the JSON |
| `401` | missing, wrong or revoked key | check the env variable |
| `402` | no balance left (costs nothing) | top up or redeem a code at [vakyn.com/console/billing](https://vakyn.com/console/billing) |
| `403` | the organization is suspended (`organization_suspended`) | write to support@vakyn.com |
| `422` | body does not match the schema | run the pre-send checklist |
| `429` | over 60 requests per second per key (`retry-after`) | wait and retry; lower concurrency |
| `502` | the model service sent an answer that could not be read | log the request id; retry once |
| `503` | model service not available | wait and retry |
| `500` | server error | log the request id; retry once |

Error bodies have a `detail` field: a plain message, or an object with an `error_type` and
usually a `message`. Read both shapes. Calls the API answers with an error cost nothing.
