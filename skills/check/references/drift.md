# Drift check: did a change move the answers?

A drift check re-runs a fixed set of records after a change and compares the answers with the
ones stored before it. It catches silent changes: a new VAKYN version, a reworded question, a new
state builder. It needs no labels; it tells the person **what moved**, and the
labels (or a person reading the changed records) decide whether the move is better or worse.

## The reference batch (saved once)

- **100 to 300 records** that look like the real flow: every option, the hard cases, "none of
  these", long and short inputs. Redact personal data first. Keep the file in the repo or next to it.
- **The questions exactly as the app sends them**, in one request file, asked together as the app
  asks them.
- **Stored per record and question**: record id, question name, a hash of the question text, the
  pick, confidence, probabilities (or `noul`), request id, the version from the response's `model`
  field (such as `vakyn-2`), and the date.
- **Low concurrency: 1 or 2 in flight**, the same for the reference batch and every re-run. The same
  input gives the same answer, but confidences can move by about 0.01 between calls (see the
  [API reference](../../get-started/references/api.md)): never expect identical scores.

## When to re-run it

After any change to: the VAKYN version (`vakyn-latest` moving to a new version, or a pinned `vakyn-2`
switched to a newer one), a question's text, options or escape option, or the state builder. Run it
before moving to a new version, not after. Also on a schedule (for example weekly) to prove nothing
moved.

## What the report shows

Per question:

| Item | Meaning |
|---|---|
| Setup | model version, question text hash: reference vs now, changes marked |
| Picks changed | share of records whose pick changed by more than the noise tolerance |
| Mean absolute change | the largest probability move per record, averaged |
| Moved more than the tolerance | how many records really moved; smaller moves count as noise |
| Crossed the threshold | records that moved from acted-on to unsure, or back, or to another acted-on pick |
| Picks per option | count per option, reference vs now, and the share that shifted |
| Changed records | biggest move first, with old and new pick and confidence |

**Noise tolerance**: with the same pick and every probability within the tolerance (0.05 by
default; confidences can move by about 0.01 between calls), a record counts as unchanged. A pick that flips within the
tolerance is a near tie: listed apart, to check by hand.

**Pass or fail** against limits the person sets: share of picks changed, mean change, share
crossing the threshold. Placeholders in the script are 2%, 0.02 and 2%; ask what the person can
accept. A failed check exits 1, so it can stop a CI job.

## Steps

1. Agree the reference records, the limits and the threshold the app uses
   ([starting values](thresholds.md#starting-values-and-sample-sizes) until labels set it).
2. Save the reference batch on the setup they trust: `python3 drift.py save --request
   drift.request.json --records records.jsonl --out reference.jsonl` (concurrency 1).
3. Re-run it unchanged once. Expect no changes; if records move, find out why before trusting
   anything (moves above the tolerance, or a different version in the `model` field).
4. After a change, run `drift.py check`. Report the setup changes, the numbers, and the changed
   records biggest first.
5. A change that was meant to move answers (a reworded question) fails on purpose: a person reads
   the changed records, labels them, and re-checks the [threshold](thresholds.md) and
   [calibration](calibration.md). If it is better, save a new reference batch in the same change.
6. A change that was not meant to move answers (a scheduled re-run, a refactor of the code around
   the call) should pass. If it fails, do not ship it; look at the changed records first.

Script: [drift.py](../examples/drift.py) with [drift.request.json](../examples/drift.request.json)
(edit `build_state()` to match the app). CI: [drift-ci.yml](../examples/drift-ci.yml), a GitHub
Actions job that runs on pull requests touching questions, prompts or the state builder, against
VAKYN Cloud, and fails when a limit is broken. The key comes from a repo secret, never from the file.

## Example (live run on this repo's sample)

Reference batch: the 79 tickets in [labeled.sample.jsonl](../examples/labeled.sample.jsonl), two
questions (`team`, a `choice`; `wants_refund`, a `noul`), saved at concurrency 1 on VAKYN v2. Re-run
unchanged at concurrency 1 on the first 45 of them: 0 picks changed, mean change 0.008 for `team`
and 0.001 for `wants_refund`, check passed. One `team` record moved 0.06 (t024, unsure both times),
and one near tie flipped within the tolerance (t043, `product` 0.51 and `other` 0.45, then `other`
0.49 and `product` 0.47): that is the noise the tolerance is for.

Then the `product` option of `team` was narrowed from "How the product works, bugs, broken or
faulty items" to "Bugs and error messages in the app", and the check was run again:

```text
=== question: team ===
  question text: CHANGED (925c62f84451 -> a67dc5458a47)
  compared 79 records
  picks changed:              10/79 (12.7%)  [limit 2.0%]
  mean absolute change:       0.114  (largest probability move per record) [limit 0.020]
  moved more than 0.05:       22/79; at or below it counts as noise
  crossed the threshold:      9/79 (11.4%)  [limit 2.0%]
  near ties that flipped within noise: 1 (re-check these by hand)
  picks per option (reference -> now), shift 11.4%:
    access         13 -> 14  
    billing        15 -> 16  
    other          25 -> 32  
    product        13 -> 4   
    shipping       13 -> 13  
  changed records, biggest first:
    t048     product    0.96 -> other      0.85  move 0.92  product -> other
    t042     product    0.95 -> other      0.76  move 0.90  product -> unsure
    t045     product    0.89 -> other      0.87  move 0.84  product -> other
    t062     product    0.87 -> other      0.80  move 0.82  product -> other
    t041     product    0.82 -> other      0.75  move 0.73  product -> unsure
    ...
  result: FAIL (picks changed, mean change, threshold crossings)

=== question: wants_refund ===
  question text: same (054b8ee7b230 -> 054b8ee7b230)
  picks changed:              0/79 (0.0%)  [limit 2.0%]
  mean absolute change:       0.003  (largest probability move per record) [limit 0.020]
  result: pass

DRIFT CHECK FAILED: a limit is broken. Review the changed records before shipping.
```

How to read it: the edit moved broken items ("The zipper broke the first time I used the
backpack", t048; "The kettle I bought stopped heating after three days", t042) and product
questions ("How do I export my data to a spreadsheet?", t041) from `product` to `other`. That was
not the intent, so the old wording stays. The other question in the same request did not move
beyond noise.
