# Pre-send checklist

Run it on every request before sending it or writing it into code. Walk the list against the JSON
yourself; no script is needed. Fix every **must**; fix or consciously accept every **should**.
The first two sections cover `/v1/systemone`; [task endpoints](#task-endpoints) covers
`/v1/classify`, `/v1/match`, `/v1/rank`, `/v1/extract` and `/v1/compress`
([API reference](api.md#task-endpoints)).

## Must (VAKYN refuses, or ignores a misspelled field, otherwise)

1. Top level has `state`, `questions`, optionally `model`, `evidence`, and nothing else.
2. `state` is a string, object or array, not null.
3. `questions` is a non-empty object; each value has `type` and `instructions`. `instructions` is
   a non-empty string, or an object or list (see 9).
4. `type` is `noul`, `choice` or `score` (other field: `criteria`); an extract type `span`,
   `number`, `integer`, `datetime`, `duration` or `list` (optional fields: `minimum`/`maximum`
   for numbers, `format` for `datetime`, `item_type` for `list`); or `estimate` (**required:**
   `unit`; optional: `min`, `max`; `from` as `YYYY-MM-DD` required when `"unit": "date"`).
   Nothing else.
5. `choice`: `criteria` is an object with 1–255 options (use at least 2).
6. `score`: `criteria` is a list of 1–10 levels, lowest first (use at least 2).
7. `noul`: `criteria` is absent, or an object with only the keys `true` and `false`.
8. Size: state plus the longest question under 32,768 tokens; state plus all questions under 65,536
   (about 4 characters per token).

## Should (VAKYN accepts, the answers suffer)

9. **Every option has a description** that says what belongs in it, not just a label. A
   description, a score level and `instructions` may be a string, or an object or list when the
   boundary has parts (what it covers, what it includes, what it is not). The server shows an
   object as `key: value` lines and a list as `- item` lines. Never empty, never null.
10. **A `choice` has an escape option** (`none`, `other`, `not_enough_evidence`, `ask_user`) unless
    every possible case truly fits one of the options.
11. **Every score level is described in words.** `"1"`, `"2"`, `"3"` (or `1`, `2`, `3`) are not levels.
12. **One proposition per `noul`.** "Is it urgent and about billing?" is two questions, and so is
    "Does it break the rules?" when the rule is "personal information or insults".
13. **Questions name their subject in plain words**, not a position: "Does the agent's reply answer
    the question in the ticket?", not "Does the second text answer the first?". `state.reply` also
    works. Never refer to "option 2".
14. **The instructions carry the whole meaning.** Question names (`refund`, `team`) never reach
    the model; they are only for your code. A question named `refund` with the instructions "Is
    it?" asks nothing.
15. **The state holds evidence, not conclusions.** Put the ticket, the policy, the page; not a chat
    model's opinion of them.
16. **Rules and arithmetic are in code**, not in the question ("if the amount is over 100 and…").
17. **Snake_case question names** that the code reads answers by.
18. **Untrusted text is marked as data.** User-written text sits under a key such as `message` or
    `page_text`; instructions live only in `instructions`.
19. **Independent questions share one request; dependent ones do not.** If question B needs A's
    answer, send B in a second request with A's answer in the state, or ask B up front with its
    premise written into it ("Suppose the message is about billing…") and read it only when A
    makes the premise true ([fan-out](../../vakyn-workflow/references/patterns/fan-out.md)).

## Task endpoints

Check unknown top-level fields on every endpoint (a misspelled field is silently ignored by the
server otherwise). `model` is optional on all five; when given, it must be a non-empty string.

### `/v1/classify`

- **Must:** top-level keys are only `text` or `texts` (1–128 items, never both or neither),
  `labels`, and optional `multi_label`, `none_label`, `instructions`, `model`.
- **Must:** `labels` is a non-empty list of `{name, rubric?}` objects with unique, non-empty
  `name` values.
- **Must:** `none_label: true` cannot be combined with `multi_label: true`, forbids a label named
  `"none"`, and caps `labels` at 254 (255 without `none_label`).
- **Should:** give every label a non-empty `rubric` describing what belongs in it.

### `/v1/match`

- **Must:** top-level keys are only `left`, `right`, and optional `instructions`, `amount`,
  `tolerance` (`>= 0`), `floor` (`0–1`), `model`.
- **Must:** `left` and `right` are non-empty lists of `{id, text}` or `{id, fields}` (never both
  or neither on one item), with unique `id` values per side (strings or integers, not booleans).
- **Must:** `len(left) * len(right) <= 1,024` pairs. Narrow candidates in code first if larger.
- **Must:** when `amount` is set, every item on both sides must have a finite number under
  `fields[amount]` (`{id, text}` is refused).

### `/v1/rank`

- **Must:** top-level keys are only `instructions`, `items`, and optional `state`, `k` (integer
  `>= 1`), `levels`, `model`.
- **Must:** `instructions` is non-empty; `items` is a non-empty list of `{id, text}` or
  `{id, fields}` with unique `id` values.
- **Must:** `levels` (list of 2–10 items) cannot be combined with `k`.
- **Must:** with `k`, at most 255 items (fitting in 32,768 tokens with `state`); without `k`, at
  most 1,024 items (each item plus `state` under 32,768 tokens, total under 65,536 tokens).
- **Should:** describe custom `levels` in words rather than bare numbers.

### `/v1/extract`

- **Must:** top-level keys are only `document`, `schema`, and optional `evidence` (`true`, `false`
  or integer `1–20`), `model`.
- **Must:** `document` is a string, object or array (not null); `schema` has `"type": "object"`
  with non-empty `properties`.
- **Must:** stay within the supported JSON Schema subset: no `oneOf`, `anyOf`, `allOf`, `not`,
  `pattern`, `$ref`, `patternProperties` or `if`; objects nest at most one level; arrays hold
  scalar extract types only (never objects, booleans, enums, score-range integers or nested
  arrays); `enum` has 1–255 values.
- **Should:** give every schema field a non-empty `description`.

### `/v1/compress`

- **Must:** top-level keys are only `document`, `query`, and optional `keep` (number `> 0`),
  `context` (integer `0–5`), `model`.
- **Must:** `document` is a string, object or array (not null); `query` is non-empty.
- **Must:** `document` plus `query` stays under 32,768 tokens (about 4 characters per token).
