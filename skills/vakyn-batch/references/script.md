# The batch script: what every part does

Write the script into the person's project (for example `scripts/vakyn_batch.py`), in their
language, with plain HTTP calls ([HTTP guide](../../vakyn-get-started/references/http.md)). Start from
[batch_csv.py](../examples/batch_csv.py) for files, [batch_classify.py](../examples/batch_classify.py)
for labels-only `/v1/classify` batches (up to 128 texts per call), and
[batch_sql.py](../examples/batch_sql.py) for tables. Each part below is in all three.

## One request per row, all questions in it

Independent questions about the same row (team, refund, urgency) share one request: the state is
read once. A question that needs another's answer goes in a second request for the rows that need
it. Never put several rows in one state. See [batching](../../vakyn-workflow/references/batching.md).
Run the [pre-send checklist](../../vakyn-get-started/references/checklist.md) on one row's request and save it
as a `.json` file next to the script ([ticket-row.request.json](../examples/ticket-row.request.json)).

## Bounded concurrency

- A fixed number of requests in flight: a pool of workers taking rows from a queue (Python
  threads over a `queue.Queue`, or a `ThreadPoolExecutor`; TypeScript: N workers over one list; Go: N
  goroutines over one channel). Never one task per row
  for the whole file at once.
- **Default 8.** Stay under VAKYN Cloud's 60 requests per second per key, summed over every
  process using the key. The examples refuse more than 32 in flight.
- More is not always faster: past some point requests wait or come back `429`. Measure the rate
  in the pilot at the chosen concurrency.

## Retries and timeouts

- Retry `408`, `429`, `5xx` and dropped connections, waiting the `retry-after` the server sends
  (read `retry-after` / `retry-after-ms`; no tight loops). The examples allow 6 retries, at most
  30 s between them and 10 min in all; 2 retries and 30 s is short for a long run.
- A timeout of 60 s per attempt. Raise it with long states or estimate questions.
- A row that still fails is **kept with its error** in the checkpoint and counted, never dropped.
  A rerun tries it again. `400` (too big) will fail again: trim the state in code
  ([long documents](../../vakyn-workflow/references/long-documents.md)).

## Checkpoint and resume

- After each row (file) or batch of rows (table), the result is saved with the row id:
  a sidecar `<out>.progress.jsonl`, one line per row, flushed; or the results table, committed.
- On start, rows already answered without an error are skipped. A rerun of the same command
  resumes; a stop (Ctrl-C, a crash, `--limit`) loses at most the requests in flight.
- The output file is rebuilt from the checkpoint in input order, so the same results always give
  the same file, however many runs it took. Tested on the sample: pilot, `--limit 40`, then the
  rest gave the same file as a second full rerun; a Ctrl-C in the middle of 1,440 rows resumed
  with no row sent twice.
- **Never resend done rows to "refresh" them.** With several requests in flight,
  numbers can move between calls (most on unsure answers), enough to move a row near a threshold.
  One run's answers are the record.

## Progress

Print a line every few seconds: `done/total (%)  rows/s  ETA  errors`. The rate skips the first
wave of requests (warm-up) and uses the last 30 seconds, so the ETA follows the steady rate, not
the slow start. Until the first wave is back, the line says `warming up` instead of a rate.

## Answer columns

Per question, named after the question:

| Type | Columns |
|---|---|
| `choice` | `team` (the pick, checked against the offered options), `team_confidence` |
| `noul` | `refund_p` (probability of yes), `refund` = `yes` / `no` / `unsure` from the cut-offs |
| `score` | `urgency` (top level's short name), `urgency_score` (weighted), `urgency_confidence` |
| extract (`span`, `number`, …) | `total` (the value, empty when `null`), `total_confidence`, `total_cited` (the cited text) |
| `estimate` | `hours` (the value), `hours_low`, `hours_high` (the 80% range), `hours_open` (true if clamped at a bound) |

An estimate is unsure by the person's own limit, set in `ESTIMATE_LIMITS` before the run, in the
estimate's unit: `{"hours": {"max_width": 4}}` (the widest range the decision accepts) or
`{"hours": {"cut": 8}}` (unsure when the range straddles 8). `"open": true` is always unsure. The
script refuses to start while an estimate question has no limit.

Plus `unsure` (true or false), `unsure_why` (which questions), `request_id`, `input_tokens` (from `usage`; the cost), `error`. Keep the
full probabilities only when the person asks; they are large and easy to recompute.

## Unsure rows and the review file

- `unsure` comes from the starting values on the
  [thresholds page](../../vakyn-check/references/thresholds.md#starting-values-and-sample-sizes),
  as named settings at the top of the script, plus any escape option pick (`other`, `none`).
  Say they are starting values until the person's labels set them (`vakyn-check`).
- Unsure rows also go to a separate review file with the columns that were sent, so a person can
  check them without the full output. Their labels are the input for real thresholds.

## Summary at the end

Rows, answered, errors, not done; counts per answer for each question; the unsure share; the first
few errors; this run's rows and time. Sample output of the script (sample file, 120 rows, recorded on an
earlier VAKYN version; it shows the layout, not results of VAKYN v2):

```text
Rows: 120  answered: 120  errors: 0  not done: 0
  team: billing 45, access 25, other 22, bug 18, how_to 10
  refund: no 96, yes 20, unsure 4
  urgency: low 49, high 42, medium 29
  unsure: 46/120 (38%)
```

Report it to the person with the measured time and where the files are.
