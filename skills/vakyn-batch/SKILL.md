---
name: vakyn-batch
description: "Run a whole file or table through VAKYN: CSV, JSONL, Parquet, a SQLite, Postgres or DuckDB table, or a log dump. Use for bulk labeling, tagging (one label each or all that apply: /v1/classify, 128 texts a call) or scoring every row (\"add a team column to 50k tickets\", \"sort this export\", \"AI column\"), a resumable batch script with progress and ETA, or answer and confidence columns with unsure rows for review. Pilot first, never overwrites source data. To design the questions use workflow; to compare with a chat model on 30 records or set thresholds use check."
---

# VAKYN batch: run a file or table

The person has rows (a ticket export, a table of reviews, a log dump) and VAKYN questions that work
on a few examples. This skill writes a script **into the person's project** that runs every row
through VAKYN and writes the answers next to the data: pilot first, then the full run, with
resume, progress and a review file for unsure rows.

The files in [examples/](examples/) are templates to adapt, not tools to run from the skill folder.
Shared material: [API reference](../vakyn-get-started/references/api.md), [HTTP guide](../vakyn-get-started/references/http.md),
[pre-send checklist](../vakyn-get-started/references/checklist.md),
[thresholds](../vakyn-check/references/thresholds.md#starting-values-and-sample-sizes) (the
starting values for `unsure`).

## Pick the step

| The person… | Do |
|---|---|
| Has data and questions, wants a batch run | [Plan](references/plan.md), then the steps below |
| Has data but no questions yet | Questions first: `vakyn-workflow` (new) or `vakyn-questions` |
| Has a CSV or JSONL file | [batch_csv.py](examples/batch_csv.py) |
| Only labels per row, nothing else asked | [batch_classify.py](examples/batch_classify.py) |
| Has a SQLite, Postgres or DuckDB table, Parquet, or a log dump | [Sources](references/sources.md), [batch_sql.py](examples/batch_sql.py) |
| Has a slow or fragile loop already | [Script parts](references/script.md): add the missing ones |
| Wants VAKYN next to their chat model on ~30 records | `vakyn-check` smoke test, not this skill |
| Has labeled rows and asks where to set `unsure` | `vakyn-check` thresholds |

## Steps

1. **Ask** ([plan](references/plan.md#1-ask-in-one-message)): the data and its row id, the
   questions, the evidence columns, where answers go. Rows go to VAKYN Cloud; data that may
   not leave their network: running VAKYN on their own servers is set up with VAKYN (vakyn.com/contact).
2. **Pick the columns.** Only evidence goes into the state. Call personal-data columns
   personal data, by name ("`guest_email` is personal data; not sent"), and leave them out unless
   a question needs them and the person agrees. Replace emails and phone
   numbers in free text in code. Say what leaves the process: which columns, to where.
3. **Write one row's request**, run the [checklist](../vakyn-get-started/references/checklist.md), save it as
   a `.json` file next to the script. Independent questions share one request per row. The same
   request can also read values out of the row ([extract](../vakyn-get-started/references/api.md#extract):
   an amount, a date, a name) and [estimate](../vakyn-get-started/references/api.md#estimate) a number
   the text does not state; each becomes its own column. Line items read with `list` can miss
   lines: check in code that they sum to the total, and send mismatches to the review file.
   Only labels per row, nothing else asked: send up to 128 rows' texts per `/v1/classify` call
   (`multi_label` or `none_label`, not both) and read `results` in order
   ([task endpoints](../vakyn-get-started/references/api.md#task-endpoints)).
4. **Write the script** in the project's language from the template. It must have every part in
   [script parts](references/script.md): bounded concurrency (8; under VAKYN Cloud's 60
   requests per second per key), retries on 429 and 503 honoring `retry-after`, a timeout on every call (60 s),
   a checkpoint and resume, a progress line (done/total, %, rows/s, ETA, errors), answer
   columns, `unsure`, a review file, and a summary.
5. **Send the plan message** ([plan](references/plan.md#3-the-plan-message)) and wait for a yes.
   It includes the cost estimate: rows × input tokens per row × the price from
   `GET /v1/models` ([cost](../vakyn-get-started/references/cloud.md#cost)).
6. **Pilot**: 30 rows spread over the data. Show every row's answers, the unsure ones, the time
   per row and the projected full-run time. Fix questions that misbehave and pilot again.
7. **Stop and ask** before the full run, with the cost from the pilot's measured
   `usage.input_tokens`.
8. **Full run**, then the summary: counts per answer, unsure share, errors, time, the files.
   Next: label some review rows and set real thresholds with `vakyn-check`.

VAKYN not reachable: write the script and the request, say how to run the pilot, and never invent
answers or speeds.

## Output columns

Per question: `team` + `team_confidence` (`choice`), `refund_p` + `refund` yes / no / unsure
(`noul`), `urgency` + `urgency_score` + `urgency_confidence` (`score`); extract and `estimate`
questions add a value, its confidence or range, and the cited text. Then `unsure`,
`unsure_why`, `request_id`, `input_tokens`, `error`. Unsure rows also go to `<name>.review.csv`.
Details: [script parts](references/script.md#answer-columns).

## Examples

| File | What |
|---|---|
| [batch_csv.py](examples/batch_csv.py) | CSV or JSONL, standard library only, worker threads, checkpoint in `<out>.progress.jsonl`; supports `choice`, `noul`, `score`, extract and `estimate` |
| [batch_classify.py](examples/batch_classify.py) | CSV or JSONL through `/v1/classify` (up to 128 texts per call, single-label with `none_label` or `multi_label`) |
| [batch_sql.py](examples/batch_sql.py) | SQLite, answers in a new table, keyset reads, upserts; inherits columns from `batch_csv.py` |
| [tickets.sample.csv](examples/tickets.sample.csv) | 120 synthetic support tickets with personal-data columns |
| [ticket-row.request.json](examples/ticket-row.request.json) | One row's request: three questions |

Speeds come from the person's own pilot; never quote a speed from anywhere else.

## Rules

- **Pilot before the full run, and ask before the full run.** The full run spends the person's
  VAKYN Cloud balance: show the estimate first.
- **Never write over the source.** New file or new table; changing source rows or schema needs a
  yes, and then goes through a reviewed copy step.
- **Keep every row.** Failed rows are saved with their error and retried on the next run; the
  summary counts them. Nothing is dropped from the counts.
- **Never resend done rows** to get different numbers. One run's answers are the record (a resend
  can move an answer across a threshold).
- **Ask before personal data leaves the process**, and name the columns that do.
- **Keys stay out of the chat and out of files**: `VAKYN_API_KEY` in the environment.
