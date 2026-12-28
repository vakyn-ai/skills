# Thresholds from labeled examples

A threshold splits answers in two: at or above it the app acts on VAKYN's answer; below it the
record goes to a person, a chat model or a review queue. The right number depends on the
person's data and on what a mistake costs. It comes from records a person labeled, never from a
feeling or a default. What confidence means: [confidence](../../vakyn-questions/references/confidence.md).

## Starting values and sample sizes

This is the one place for these numbers; other pages link here. Use the starting values in code
until the person's labeled records give the real number, and say they are starting values.

| Decision | Starting value | Unsure (goes to the unsure path) |
|---|---|---|
| `noul` | act on yes at `noul >= 0.8`, on no at `noul <= 0.2` | the middle band between them (the same as `abs(2 * noul - 1) < 0.6`) |
| `choice` or `score` that only moves work around (routes, tags, sorts a queue) | `confidence >= 0.6` | below it, or the escape option |
| `choice` or `score` that is hard to undo or seen by customers (refunds, published claims) | `confidence >= 0.8` | below it, or the escape option |
| Tool pick in an existing app (`vakyn-convert`) | `confidence >= 0.8` | below it: the chat model picks with the full tool list, as before |
| Extract (scalar: `span`, `number`, `integer`, `datetime`, `duration`) | `confidence >= 0.8` (`>= 0.7` for internal or low-stakes fields) | below it, or `"value": null` on a required field (high confidence on `null` means sure the value is absent) |
| Extract (`list`) | every `items[].confidence >= 0.8` | any item below `0.8`, any `items[].value` is `null`, empty list when at least one is expected, or a sum/count check fails |
| `estimate` | No fixed starting value: set it from the decision, in the estimate's own unit. Either the widest range the decision can accept (`high - low <= 4` hours; days for `unit: "date"`), or a yes/no against your own limit (act when `high` is under the $1,000 budget) | `"open": true` (the range ran into `min` or `max`), a range wider than your limit, or a range that straddles your cut |

Labeled records needed:

- **50 to start.** Enough for a first threshold, not enough to prove it.
- **A few hundred to prove a low error rate.** With `n` answered records and no errors, the true
  rate could still be up to about `3 / n`. Proving 2% takes about 150 answered records with no errors.
- **About 100 per option** for any claim about one option: a per-option threshold, or "it is
  right on `billing`".

## What you need

- **Labeled records**: VAKYN's answer plus what a person says is right, as many as the
  [list above](#starting-values-and-sample-sizes) says. A side-by-side log with a `label` field
  added works as it is.
- **A target error rate** on the answers VAKYN handles alone, from the person: "at most 2% wrong".
- Records from the real flow, including hard and "none" cases. Labels made by a person, not by a
  chat model.

Format (one per line): `{"id", "vakyn_pick", "vakyn_confidence", "label"}` for `choice` and
`score`; `{"id", "noul", "label": true|false}` for `noul`. A side-by-side log from a converted
prompt has one line per question with a `question` field
([log format](log-summary.md#log-format)); set one threshold per question, with
`--question <name>`. Sample:
[labeled.sample.jsonl](../examples/labeled.sample.jsonl) (79 support tickets, real VAKYN answers).

## Which number to threshold

| Type | Confidence | Note |
|---|---|---|
| `choice` | `confidence` | One cut-off for all options, or one per option if some cost more when wrong |
| `score` | `confidence` | Also decide in code how to round the weighted `score` |
| `noul` | distance from 0.5: `abs(2 * noul - 1)` | Or separate cut-offs: act on yes at `noul >= hi`, on no at `noul <= lo`, when a wrong yes costs more than a wrong no |
| extract (scalar) | `confidence` | Check absent (`"value": null`) separately: high confidence on `null` means VAKYN is sure the value is missing |
| extract (`list`) | lowest `items[].confidence` | No top-level `confidence` on `list`; also flag any `items[].value is None` and failed sum checks |
| `estimate` | range width (`high - low`, or `high / low` when `low > 0`) and `open` | No `confidence` field; treat `"open": true` as unsure (clamped at a bound) and compare dates in days |

## Steps

1. **Hold out part of the labels** (about 30%, picked at random) before looking at any number.
2. **On the rest, for each candidate threshold**, count: answered (confidence at or above it),
   coverage (answered / all), errors among answered, error rate on answered.
3. **Pick the lowest threshold where it and every higher one meet the target.** That answers the
   most records automatically within the error rate. A threshold no record reaches says nothing
   either way: skip it, do not let it stop the search.
4. **Check it on the held-out part.** If it misses the target there, the number is not stable:
   label more or pick the next higher threshold.
5. **Say how sure the number is.** With few answered records, zero errors does not prove a low
   rate: with `n` answered and no errors, the true rate could still be up to about `3 / n` (95%).
   Proving 2% needs about 150 answered records with no errors.
6. **List confident mistakes** (wrong answers at or above the threshold). A threshold cannot catch
   them; they usually mean a vague option or a missing escape option. Fix the question
   ([diagnose](../../vakyn-questions/references/diagnose.md)), then redo this page.

Script for their project: [thresholds.py](../examples/thresholds.py) (standard library only):
`python3 thresholds.py labeled.jsonl --target 0.02`.

## Example (sample file, target 2%)

Tuning part, 56 records:

| Threshold | Answered | Coverage | Errors | Error rate | Could be up to (95%) |
|---|---|---|---|---|---|
| ≥ 0.60 | 43 | 77% | 1 | 2.3% | 10.6% |
| ≥ 0.70 | 40 | 71% | 0 | 0.0% | 7.2% |
| ≥ 0.80 | 37 | 66% | 0 | 0.0% | 7.8% |
| ≥ 0.90 | 25 | 45% | 0 | 0.0% | 11.3% |

Chosen: ≥ 0.70, so 71% go through automatically and 29% go to the unsure path. No record reaches
0.99, so that row is skipped. The held-out 23 records: 18 answered, 0 wrong. But 40 answered
records cannot prove 2%; the true rate could be up to 7.2%. Say so, and ask for more labels before
relying on it.

## When one kind of mistake costs more

Some decisions are lopsided: clearing a real safety report, a real sanctions match or a real fraud
case costs far more than flagging a harmless one for a second look. One error target for both
sides hides that. Choose the two cut-offs of a `noul` separately, from the labeled records and the
costs the person states:

1. **Ask for three costs per case**, in any unit (money, minutes, a ratio): clearing a case that was
   really yes, flagging a case that was no, and a person reading a case in the middle band.
   Write them down with the threshold; they are part of the policy version.
2. **On the tuning part, try every pair** of cut-offs: act on yes at `noul >= hi`, on no at
   `noul <= lo`, a person in between. Total the cost of each pair and pick the cheapest; on a tie,
   fewer reviews, then the lower `lo` (the safer side).
3. **Check the pair on the held-out part**, next to the [starting values](#starting-values-and-sample-sizes).
4. **Say how far the sample proves the costly side.** The `lo` cut-off rests on the real yes cases
   with a low `noul`, the rarest records there are; with `n` real yes cases and none cleared, the
   miss rate could still be up to about `3 / n`.

The same idea works for `choice`: one cut-off per option, from the cost of a wrong pick of that
option ([which number](#which-number-to-threshold)).

### Example (safety reports, live answers)

[safety-labeled.sample.jsonl](../examples/safety-labeled.sample.jsonl): 60 product messages, one
`noul` ("Does the customer's message in state.message describe a product that could hurt
someone?") answered by VAKYN v2, labeled by a person; 34 are real safety issues. The person's
costs: clearing a real safety issue 50, a false flag to the safety team 2, a person reading one
message 1. `python3 thresholds.py safety-labeled.sample.jsonl --cost-missed 50 --cost-false-flag 2 --cost-review 1`:

```text
noul, cut-offs by cost (clearing a real yes 50, a false flag 2, a review 1); tuning part, 42 records
  clear at <=  flag at >=  cleared but yes  flagged but no  to a person  total cost
        0.02        0.5                0               1           14          16
        0.02        0.6                0               1           14          16
        0.01        0.5                0               1           15          17
        0.01        0.6                0               1           15          17
        0.02        0.7                0               1           16          18
         0.2        0.8                1               0            9          59  <- starting values
Chosen: clear at noul <= 0.02, flag at noul >= 0.5, a person in between.
Held-out check (18 records): 0 cleared but yes, 0 flagged but no, 7 to a person; cost 7 (starting values 0.2 / 0.8: 54).
Only 24 real yes cases in the tuning part: the low cut-off rests on very few of them. Label more.
```

How to read it: a false flag is cheap, so the flag side drops to 0.5 and the safety team sees a
few harmless messages ("The headphones hurt my ears after a few hours", 0.78). Clearing is the
costly side, and a real safety issue sits as low as 0.05 on the tuning part ("The garden lights
flicker during rain"), so the clear side drops to 0.02 and 14 of the 42 messages go to a person. On the held-out part the starting values would have cleared "Hair dryer
cuts out after five minutes and then comes back on" (0.11, a real safety issue); the chosen pair
sends it to a person. Above the cost table the script also prints the 2% answer: a single
cut-off at confidence 0.95, which acts on 17% of the messages and rests on 7 answered records, and
one cut-off per side (yes at 0.8 or more, no at 0.01 or less). With costs this lopsided, the costs
pick the pair. With 24 real yes cases, the miss rate on the clear
side could still be up to about 12%: label more real safety reports before trusting it.

## In code

Keep the threshold as a named setting, not a literal. Log every answer with its confidence, so the
share below the threshold can be watched after go-live. When a case goes to a person, ask for
[evidence](../../vakyn-get-started/references/api.md#evidence) (`"evidence": true`) and show the cited
sentences next to the answer, so the person reads the parts VAKYN weighed first. Re-run this page
after any change to the question, the options, the state builder or the VAKYN version: confidence
moves when they change.
