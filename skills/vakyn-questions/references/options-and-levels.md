# Options and levels

The model reads each option as `name: description` and each score level as written. These words
steer the answer more than anything else in the request.

## Choice options

- **Name:** a stable snake_case id your code reads (`billing`, `calmkettle_17`). Never a position
  (`option_1`, `"A"`).
- **Description:** what belongs in the option, including the cases people get wrong. One line
  is often enough: `"billing": "Invoices, charges, refunds and plan changes for an existing customer"`. A bare
  label (`"billing": "Billing"`) leaves the boundary to guesswork.
- **Exclusive:** two options should never both fit the same state. If they can, rewrite the
  boundary in the descriptions ("refund requests go to billing, even when the product is broken")
  or ask one `noul` per option.
- **Covering:** every state that can arrive fits some option. That is what the escape option is for.
- **Same level of detail:** do not mix broad options (`product`) with narrow ones
  (`export_timeout_bug`); the narrow one wins whatever it touches.

## Structured descriptions

A description, a score level and `instructions` can be an object or a list instead of a string.
The server shows the model an object as `key: value` lines and a list as `- item` lines, so the
keys are words the model reads: pick plain ones.

Use a structure when an option needs more than a label:

- **a definition**: what the option handles;
- **includes**: the cases that belong here, especially ones a reader would not guess;
- **not**: the nearest case that belongs elsewhere, and where it goes;
- **short examples**: two or three phrases a real input might use.

```json
"billing": {"handles": "money already charged or owed",
            "includes": ["charges", "invoices", "refunds", "failed payments"],
            "not": "prices of plans before buying (sales)"},
"sales":   {"handles": "buying decisions",
            "includes": ["prices", "plans and what they include", "discounts", "trials"],
            "not": "charges already made (billing)"}
```

Full request: [structured-options.request.json](../examples/structured-options.request.json).
In the test below, "The card on file expired, how do I update it?" went to `billing` with every
style: plain one-line descriptions ("Charges, invoices and refunds") 0.77, the same words as one
long string 0.87, structured 0.68. Naming "failed payments" under billing did not change the pick
here; it gives the boundary in words a reader can check.

Compared on 20 hard routing messages over 5 teams (VAKYN v2 on VAKYN Cloud, one request at a
time), the three styles came out close: structured and the long string each matched the expected
team on 18, plain one-line descriptions on 17. The long string put the most probability on the
expected team on average (0.82, against 0.79 structured and 0.77 plain). The set is small and the
styles differ by one message, so this shows no clear winner between the formats.
Write the information first; use a structure when it makes the boundary easier to read. Scripts and results:
[docs/experiments/2026-12-22-question-style-v2](https://github.com/vakyn-ai/skills/tree/main/docs/experiments/2026-12-22-question-style-v2) in the skills repository.

Never send an empty description (`""`, `null`, `{}`, `[]`): the model then sees only the name.

## The escape option

Without one, VAKYN must pick a real option even when none fits, and it may do so with high
confidence. Add one whenever an unexpected input is possible, which is almost always.

| Situation | Escape option | Description, for example |
|---|---|---|
| Input may be off-topic | `other` | "Anything that is not a support request for these teams: sales, partnerships, spam" |
| Nothing in a list may fit | `no_match` / `none` | "None of the candidates fits what the customer asked for" |
| The state may not say enough | `not_enough_evidence` | "The document does not say enough to decide" |
| The user's intent is unclear | `ask_user` | "The request is too vague to act on without asking" |

Describe what the escape option covers, like any other option. Code then routes it: a person, a
default queue, or a clarifying question. See [no-escape](../examples/no-escape.md).

A bare "none of these fits" pulls probability away from options that fit. On "Since this morning
nobody on our team can sign in. We have a client demo at 3pm.", with `access` described as
"Sign-in, passwords and permissions", VAKYN v2 answered:

| `other` described as | `access` | `other` |
|---|---|---|
| "None of these teams fits" | 0.75 | 0.21 |
| "A topic outside billing, sign-in and the product, such as sales or partnerships" | 0.91 | 0.04 |
| (no `other` option) | 0.96 | – |

Name what the escape option is for, and say which topics it leaves to the other options.

## Score levels

- **Lowest first.** Level 0 is the least. The `score` in the answer is the probability-weighted
  level, so the order is the meaning.
- **Describe what you would observe**, not a grade: "Mentions alternatives, renewal doubts or a
  budget review" beats `"3"` or `"medium"`. Bare numbers (`"1"`–`"5"`) give the model nothing to
  compare against.
- **3 to 5 levels.** More levels than you can describe apart only spread the probability. The
  maximum is 10.
- **One dimension.** "Polite and correct" is two scales; ask two scores and combine them in code.
- **Cover both ends.** Include a level for "none at all" so a clean input has somewhere to land.

See [conclusion-in-state](../examples/conclusion-in-state.md).

## `noul` criteria

Optional `{"true": "…", "false": "…"}`. Add them when where yes ends is a policy, not plain language:

```json
"refund": {"type": "noul", "instructions": "Does state.message ask for money back?",
  "criteria": {"true": "Asks for a refund, a chargeback or money returned",
               "false": "Asks for something else: a replacement, store credit, a repair, or nothing"}}
```

Only the keys `true` and `false` count. Do not write `yes` / `no` keys; the checklist flags them.

## Instructions

`instructions` is the question, written for a careful colleague: one question, its subject named
in plain words ("the customer's message"; `state.message` also works), and any reading rule that
matters ("store credit counts as a refund"). Keep it short. Rules that need counting or comparing
belong in code, not here.

The question's name (`refund`, `team`) is never sent to the model; it is only the key your code
reads. Everything the model needs to know about the question goes in `instructions`.

`instructions` may also be an object, such as `{"question": "…", "note": "store credit counts as
money back"}`, when a definition sits next to the question. For a `noul`, a reading rule that
moves the line between yes and no belongs in the `true` / `false` criteria: in this test it
moved the answer most. On "The kettle
leaks. I'd be happy with store credit instead of a new one.", "Does the customer's message ask
for money back?" got these answers from VAKYN v2:

| Where the rule "store credit counts as money back" was | `noul` |
|---|---|
| Nowhere | 0.07 |
| As a `note` in an `instructions` object | 0.19 |
| As a second sentence in the `instructions` string | 0.56 |
| In `criteria.true`: "Asks for money back in any form: a refund, a chargeback or store credit" | 0.92 |

A rule still serves one question: a rule that says "X or Y" makes it two.
