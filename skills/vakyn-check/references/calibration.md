# Calibration: does "0.9" mean right 9 times in 10?

Calibration asks one thing: on the person's own records, when VAKYN says 0.9, is it right about
9 times in 10? It is a check on what the confidence number means, so thresholds and the unsure
path rest on something real. What confidence is: [confidence](../../vakyn-questions/references/confidence.md).

## Only their own labeled records

- **Confidence is not accuracy on a different set of records.** A model can be well calibrated on
  one kind of text and too sure on another. Their tickets, their questions, their options: that is
  the only place the number means anything.
- **Never judge it with public benchmarks** or someone else's data. Only records from the real flow,
  labeled by a person (not by a chat model).
- **Calibration changes with the setup.** Redo it after any change to the question, the options,
  the state builder or the VAKYN version, and check those changes with a [drift check](drift.md).

## What you need

The same labeled file the [threshold page](thresholds.md#what-you-need) uses: one line per record,
`{"id", "vakyn_pick", "vakyn_confidence", "label"}` for `choice` and `score`, `{"id", "noul",
"label": true|false}` for `noul`, and `question` when one log holds several questions. How many
records: [sample sizes](thresholds.md#starting-values-and-sample-sizes). Calibration needs more than a
threshold does, because each group of the table needs enough records of its own.

## The reliability table

Group the records by the number VAKYN gave, then compare it with what happened:

| Column | `choice` / `score` | `noul` |
|---|---|---|
| Groups by | `p_top`, the top option's probability from `probabilities` (bands such as 0.5–0.7, …, 0.95–1.0) | the `noul` value itself, 0 to 1 (both sides) |
| Stated | mean `p_top` in the group | mean `noul` in the group |
| Observed | share VAKYN got right | share a person labeled true |
| Gap | stated minus observed: above 0 means too sure | above 0 means it says yes more readily than people do |

Use `p_top` (`max(probabilities.values())`), not `confidence`, when checking calibration for
`choice` and `score`: `choice` `confidence` is rescaled above an even split
(`(p_top - 1/n) / (1 - 1/n)`), and `score` `confidence` measures spread around the mode, so both
sit below the true predicted probability even on a perfectly calibrated model (for example, a
2-option choice at `p_top = 0.75` reports `confidence = 0.50`). `calibration.py` reads
`vakyn_probabilities` / `probabilities` when present and prints a note if it has to fall back to
rescaled `confidence` (as in older logs without probabilities).

Also show the count per group and a 95% range for the observed share. A group with few records has
a wide range; do not read calibration from it.

**Calibration error** is the gap of each group, weighted by its share of the records. Read it in
plain words: "stated confidence is off by about N points, on average, from how often VAKYN is right".
Say the direction too (too sure or too modest).

## Steps

1. Check there are enough labeled records ([sample sizes](thresholds.md#starting-values-and-sample-sizes)).
   With fewer than 50, show the table but say it cannot judge calibration.
2. Per question, build the table and the calibration error.
3. Mark every group with too few records (the script marks fewer than 30) and read nothing from it.
4. Say what it means for the threshold: a group that is too sure near the threshold means a higher
   threshold, or more labels there. Pick the threshold itself on the [threshold page](thresholds.md).
5. A chart is optional (when matplotlib is installed); the text table always comes first.

Script for their project: [calibration.py](../examples/calibration.py) (standard library only):
`python3 calibration.py labeled.jsonl [--question team] [--chart reliability.png]`.

## Example (sample file)

`python3 calibration.py labeled.sample.jsonl` on [labeled.sample.jsonl](../examples/labeled.sample.jsonl)
(79 support tickets, real VAKYN answers, one `choice` question):

```text
group         records       mean p_top         share right     gap  95% range of observed
[0.00, 0.50]        5             0.48                0.20   +0.28  0.04 to 0.62  too few
(0.50, 0.70]       13             0.61                0.77   -0.16  0.50 to 0.92  too few
(0.70, 0.80]        6             0.75                1.00   -0.25  0.61 to 1.00  too few
(0.80, 0.90]       16             0.87                1.00   -0.13  0.81 to 1.00  too few
(0.90, 0.95]       23             0.93                1.00   -0.07  0.86 to 1.00  too few
(0.95, 1.00]       16             0.97                1.00   -0.03  0.81 to 1.00  too few

Calibration error (weighted mean gap): 0.116 over 79 records.
Plain words: stated confidence is off by about 12 points, on average, from how often VAKYN is right; on balance confidence sits below accuracy (too modest by 8 points).
6 group(s) have fewer than 30 records: their share can move a lot with more labels (see the 95% range). Do not read calibration from those groups.
```

How to read it: the error is 0.116 over 79 records. The same script on answers to the same
tickets recorded on 22 December gave 0.051, so it is about double after one re-run of the same
questions: on a sample this small, calibration moves with the answers. Above 0.5 every group was
right more often than it said, and the five records under 0.5 were right once. But no group has
30 records, and every 95% range is wide: 1.00 right at 0.87 could be anything from 0.81 to 1.00.
The honest summary is "on this sample confidence does not look too high, but no group is big
enough to say how well it is calibrated; label more records". Set the threshold on the person's own
labeled records ([thresholds](thresholds.md)), not on what the number seems to promise.

## Mistakes to avoid

- Claiming "well calibrated" or "too sure" from a group of a handful of records.
- Calibrating on records that do not come from the real flow, or on labels a chat model made.
- Reading accuracy straight off confidence ("it says 0.9, so 90% right") without this table.
- Fixing a bad gap by reshaping the numbers in code. Fix the question first
  ([diagnose](../../vakyn-questions/references/diagnose.md)), then set the threshold from labels.
