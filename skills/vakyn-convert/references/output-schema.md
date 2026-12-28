# Convert an output schema into VAKYN questions

Many apps ask a chat model to fill a typed object: OpenAI structured outputs (`response_format`),
`instructor` (`response_model`), Zod with the Vercel AI SDK (`generateObject`), an Anthropic tool
used only as a schema, or JSON mode with the shape written in the prompt. The schema already
lists the questions: every enum, boolean and rating is a judgment VAKYN answers, and every value
copied from the text (a name, an ID, an amount, a date) is an extract question VAKYN reads, with
the text it came from. The free text stays with the chat model. Code rebuilds the same typed object, so the code after the
call does not change.

Worked examples, both with the chat model stubbed; their requests were run on VAKYN v2:

| Before | After | Request |
|---|---|---|
| [schema-pydantic-before.py](../examples/schema-pydantic-before.py): OpenAI + Pydantic ticket triage | [schema_pydantic_after.py](../examples/schema_pydantic_after.py) | [schema-pydantic.request.json](../examples/schema-pydantic.request.json) |
| [schema-zod-before.ts](../examples/schema-zod-before.ts): Zod + `generateObject` listing review | [schema_zod_after.ts](../examples/schema_zod_after.ts) | [schema-zod.request.json](../examples/schema-zod.request.json) |

A schema whose fields are mostly read from the text (an invoice, a form, a contract) can go whole
to `/v1/extract`: [section 5](#5-a-whole-schema-in-one-call-v1extract).

## 1. Find the schema and its descriptions

| The app uses | The schema is | Descriptions live in |
|---|---|---|
| OpenAI `chat.completions.parse(response_format=Model)` or `responses.parse(text_format=Model)` | the Pydantic model | `Field(description=...)`, the class docstring, comments |
| OpenAI `response_format={"type": "json_schema", ...}` | the JSON Schema under `json_schema.schema` | `description` on each property |
| OpenAI JSON mode (`{"type": "json_object"}`) | the prompt text | the prompt: use the [sort table](prompt-sort.md) |
| `instructor` (`response_model=Model`) | the Pydantic model | as for Pydantic |
| Zod with `generateObject({schema})` or `generateText` with `Output.object` | the Zod object | `.describe(...)`, comments |
| Anthropic, one tool forced with `tool_choice: {"type": "tool", "name": ...}` | that tool's `input_schema` | `description` on each property |
| TypeScript types passed to a schema generator | the type | `/** ... */` comments |

An Anthropic tool forced by name is a schema, not a tool pick: compile its fields here. A
tool list where the chat model chooses is a [tool pick](tool-pick.md).

## 2. Map each field

| Field shape | Becomes | How |
|---|---|---|
| `Enum`, `Literal["a", "b"]`, `z.enum`, a union of string literals, JSON Schema `enum` | **`choice`** | one option per value, named exactly as the value; add an escape option |
| `bool`, `z.boolean()`, `"type": "boolean"` | **`noul`** | `true` and `false` described from the field description |
| an ordered enum (`low`, `medium`, `high`) or a 1–N rating (`Field(ge=1, le=5)`, `z.number().min(1).max(4)`) | **`score`** | one level per step, lowest first, each described in words |
| a list of enum values (`list[Tag]`, `z.array(z.enum(...))`) | one **`noul` per value** | each label is its own yes/no question; code builds the list |
| a nested object | its fields, **flattened** | named questions such as `seller_looks_like_business`; code nests them again |
| a free-text string the model writes (summary, reply, title, reason) | **keep** with the chat model | the chat model writes it, as before |
| a string copied from the text: a name, an ID, an order number, an address | **extract `span`** | the text as written, with its citation |
| an amount, a price, a percentage (`float`, `Decimal`, `z.number()`) | **extract `number`** | `minimum`, `maximum` from the field's bounds |
| a count the text states (`int` that is not a rating) | **extract `integer`** | as `number` |
| a date or time (`date`, `datetime`, `z.iso.date()`) | **extract `datetime`** | `format` in the field's format; `YYYY-MM-DD` by default |
| a length of time (`timedelta`, an ISO duration) | **extract `duration`** | ISO 8601 back (`P14D`), which Pydantic's `timedelta` reads |
| a list of values copied from the text (`list[str]`, `list[float]`) | **extract `list`** with `item_type` | can miss lines on tables: check counts and sums in code |
| a value computed from other fields (a total, a priority from rules) | **code** | after the answers come back |

Notes:

- **Option names are the enum values.** Code maps an answer back with no lookup table. If a value
  is not a plain word (`"Account Access"`), name the option in snake_case and map it in code.
- **Escape option.** Add `other`, `none` or `cannot_tell` when the enum has none and a forced pick
  would be wrong (spam, an empty record, a case outside every value). An escape answer is not a
  valid enum value, so code treats it like an unsure answer (step 4).
- **Ratings need words.** "1 = angry, 5 = delighted" is two ends, not five levels. Write each
  level, or ask the person what 2 and 4 mean. Never send bare numbers: a level is a description
  ([score levels](../../vakyn-questions/references/options-and-levels.md#score-levels)).
- **A rating with no clear order** (`Field(ge=1, le=10)` with no description) gets a question to
  the person before it becomes a `score`: what does each step look like?
- **Copied or written?** A string the text states word for word is a `span`; a string the
  model composes (a reason, a summary) is kept. A number the text states is extracted; a number
  worked out from others (a total of lines, an age from a date) is code.
- **Extracted values carry their source.** Store the `citation` beside the value; a reviewer
  checks the cited text, not the whole document.
- **Fields that depend on each other** ("reason, only when rejected") stay separate questions;
  code applies the condition. Questions in one request cannot see each other's answers.

## 3. Write the questions

- **The field description is the criteria.** Split it into option descriptions, `true`/`false`
  descriptions or level descriptions. Use the docstring and comments too. When a field has no
  description, write one from how the app uses the value and **ask the person to confirm it**.
- **The question text carries the meaning.** The question's name (`urgent`) is never sent to
  the model. Write the whole question: "Is the problem in state.ticket urgent for the support
  team?", with `true` and `false` saying what urgent means.
- **One request for the whole object.** All questions see the same state: the record the chat
  model got, under its own key (`ticket`, `listing`), without the old system prompt.
- Follow the [question checklist](../../vakyn-get-started/references/checklist.md) and save the request as a
  `.json` file.

Show the person a field table, one row per field, every field accounted for:

```
| Field                       | Type             | Becomes                                  |
|-----------------------------|------------------|------------------------------------------|
| category                    | Category enum    | choice, 4 values + other                 |
| urgent                      | bool             | noul, true/false from the description    |
| sentiment                   | int 1–5          | score, 5 levels in words; level + 1      |
| order_id                    | str, copied      | extract span, with citation              |
| summary                     | str              | keep: chat model                         |
```

## 4. Rebuild the typed object in code

1. Call VAKYN once. Read each answer by question name.
2. Turn each answer into the field's value:
   - `choice` → the option name, if it is one of the enum values and its `confidence` is at or
     above the threshold;
   - `noul` → `True` at or above the yes cut-off, `False` at or below the no cut-off, unsure
     between them;
   - `score` → the level mapped to the field's scale (level 0 is rating 1), if its `confidence`
     is at or above the threshold;
   - extract → its `value`, if it is not `null` and its `confidence` is at or above the
     threshold; keep the `citation` beside it;
   - a list → built from its nouls, only when every label is answered;
   - a nested object → built from its flattened answers.

   Threshold and cut-off starting values: [thresholds](../../vakyn-check/references/thresholds.md).
3. **Unsure fields go to the chat model**, in the same call that writes the free text: narrow the
   old schema to the kept fields plus the unsure ones (Pydantic `create_model` from the model's
   own fields, Zod `.pick(...)`), so their types and descriptions stay the same. Or send the
   record to a review queue; say which.
4. **Validate with the original schema** (`TicketTriage(**values)`, `ListingReview.parse(...)`).
   The caller gets the same type as before.
5. **Return the confidence beside each field** and where each field came from (`vakyn` or
   `chat`), next to the object, not inside it: a small wrapper such as `Triaged(value,
   confidence, source, request_id)`.

Run it **side by side first**: the old structured-output call is used, as before; VAKYN's answer
for each field is logged next to the chat model's as JSON lines. Switch with an environment
variable (`VAKYN_SCHEMA_MODE=vakyn`) once the `vakyn-check` skill shows the two agree where it
matters. Check the code parses (`python3 -m py_compile`, `npx tsc --noEmit`).

## 5. A whole schema in one call: /v1/extract

When most fields are read from the text, not judged, send the schema itself: `POST /v1/extract`
with `document` and `schema` asks every field in one read and answers in the schema's shape
(subset and answer: [vakyn.com/docs/extract/schema](https://vakyn.com/docs/extract/schema)).
Example: [schema_extract.py](../examples/schema_extract.py), a Pydantic invoice model, and the body
it writes, [invoice-schema.extract.json](../examples/invoice-schema.extract.json).

1. **Get the JSON Schema** from the app's own model: `Model.model_json_schema()` (Pydantic),
   `z.toJSONSchema(schema)` (Zod 4; `zod-to-json-schema` for Zod 3), or the `json_schema` the app
   already passes.
2. **Fit it to the subset** in code, never by hand: inline `$ref` and `$defs` (Pydantic writes
   nested models and `Enum` classes there); turn `Optional[X]` and `.nullable()` (`anyOf` with
   `null`, or a type list) into `X`, since any field can come back `null`; drop `pattern`. Objects
   nest one level; arrays hold strings, numbers, integers or dates, not objects (send each row as
   its own document). The request is refused with `422` naming the field otherwise.
3. **Take the free-text fields out** and keep them with the chat model: a `string` field is read as
   text copied from the document, so a summary would come back as a copied sentence.
4. **Descriptions are the questions.** A field without one is asked by its name: write one and ask
   the person to confirm it. An `enum` is a `choice` with no escape option, and an integer with
   2 to 10 values is a `score` with no level words: when those fields need an escape option or
   described levels, ask them as `choice` or `score` questions on `/v1/systemone` instead.
5. **Rebuild as in section 4.** `data` holds the values in the schema's shape; `fields` holds each
   field's `confidence` with its `citation` (or `probabilities` for enums and booleans, `items` for
   arrays), nested names joined with a dot. Fields below the threshold or `null` where the model
   requires a value go to the chat model or a person; sums are checked in code; the original model
   validates the result.

A real run of the example (`--send`, 2026-12-28) read every scalar at 0.94 to 1 (`total` 2245.0,
`issued` 2026-12-03, `payment_terms` P14D, `currency` GBP at 0.96) but returned only two of the
three line amounts, 1840 and 360, each at 0.94: "Delivery: 45.00" was missed. The sum check
(2,200 against a total of 2,245) sent the invoice to a person. Keep that check on every `list`
field: item confidence does not show a missing item.

A schema of judgments (categories, flags, ratings) stays on `/v1/systemone` (sections 2 to 4):
there each option gets a description and an escape option.
