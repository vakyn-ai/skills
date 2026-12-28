# Tuning: change a version only when it is better

Every change to a VAKYN setup is a new version: a reworded question, a new option, a new threshold,
a new rule in the decision code. This page is the discipline for deciding whether the new version
replaces the one in use. Thresholds themselves: [thresholds](thresholds.md); stored answers to
compare versions without model calls: [replay](replay.md).

## Two sets of labeled cases

- **Dev set** (about 70%): the cases you look at while tuning. Read the mistakes, change the
  question or the rule, try again.
- **Reserved set** (about 30%): cases the author never looks at, case by case, while tuning. Only
  their counts are read, once per candidate. A version tuned until it is perfect on the dev set can
  fit those cases and not the flow; the reserved set catches that.
- **Split by a hash of the case id**, not by hand and not by date order, so the split never changes
  between runs and new cases fall on either side.
- Every look at the reserved counts leaks a little. Add fresh labeled cases to it from the live flow
  over time ([sample sizes](thresholds.md#starting-values-and-sample-sizes) say how many are needed
  to prove a rate).

Labels come from a person, from the real flow, as for [thresholds](thresholds.md#what-you-need).

## The promotion rule

Promote a candidate only if **it beats the current version on the dev set and is not worse on the
reserved set**. Say up front what "better" means, in the person's terms: here, fewer cases decided
wrongly (an automatic outcome that is not the label), then fewer sent to a person. Better on dev
but worse on reserved: do not promote; the change fits the dev cases.

Keep the evidence behind each promotion: both version hashes, both scores on both sets, the
verdict, the date. One JSON line per decision to promote, in the repo next to the policy files.

## Which question to rewrite first

On the dev cases the version decides wrongly, take each question's mean confidence (for a `noul`,
`abs(2 * noul - 1)`). **The question with the lowest confidence on the wrongly decided cases is the
one to rewrite first**: its answers are the least settled where it matters. Compare with the same
mean on the cases decided right. If every question is confident on the wrong cases, they are
confident mistakes: a threshold will not catch them, and the fix is in the options of the question
whose answer drove the outcome ([diagnose](../../vakyn-questions/references/diagnose.md)).

## Each judging step gets the whole rubric

When a policy is split into several questions or steps, each step must receive every part of the
policy its decision depends on: the criteria, the exceptions, the blockers, the scoring. A split
can leave a step with half the policy: "refund within 30 days" in one question, "except sale
items" nowhere. Check it on **the request each step really sends**, not on the code that builds it:

1. Log or print one real request body per step (the JSON sent to `/v1/systemone`).
2. For each question in it, list the policy clauses it decides.
3. Check that each clause, with its exceptions, is in that question's `instructions` or criteria,
   or in the state it reads. A clause found only in another step's request is missing here.

## Steps

1. Store answers and outcomes per case ([audit record](go-live.md#audit-record)) and get labels.
2. Split the labeled cases into dev and reserved by a hash of the id.
3. Write the candidate as a new versioned file (or a new question version). Read its requests.
4. Score both versions on both sets; for rules and thresholds, from the stored answers with no
   model calls ([promote.py](../examples/promote.py)); for a changed question, after a
   [drift check](drift.md) re-asks it.
5. Promote only by the rule above; append the result to the promotion log.
6. Rewrite the lowest-confidence question next, and repeat. To rewrite its wording in a measured
   loop from labeled cases (one rule per kind of mistake, kept only if better), use the `vakyn-optimize`
   skill ([the loop](../../vakyn-optimize/references/loop.md)); it uses this split and this rule.

Script for their project: [promote.py](../examples/promote.py) (standard library, plus
[replay.py](../examples/replay.py)).

## Example (sample files)

[answers.sample.jsonl](../examples/answers.sample.jsonl) with person labels in
[labels.sample.jsonl](../examples/labels.sample.jsonl) (the right outcome per ticket). First the
candidate with both edits from the [replay example](replay.md#example-sample-file):

```text
$ python3 promote.py --answers answers.sample.jsonl --labels labels.sample.jsonl \
    --current routing-policy.v1.json --candidate routing-policy.v2.json
100 labeled cases: 71 dev, 29 reserved (split by a hash of the case id).

Dev set (71 cases)
  routing-v1   wrong   3   to a person  23   right  45 of 71
  routing-v2   wrong   5   to a person  15   right  51 of 71
    t060: triage -> refunds  (label refunds)
    ...
    t089: triage -> refunds  (label billing)
    ...
    t097: triage -> billing  (label triage)
    ...
Better on dev: no. Not worse on reserved: no.
Verdict: KEEP routing-v1
```

`routing-v2` decides 8 more dev cases without a person, 6 of them right. Two are wrong:
"How much do I get back if I return only one item from a set?" (t089, a billing question) goes to
the refunds desk, because `wants_refund` says 0.88, and "Please stop emailing me about refunds, I
already got mine." (t097, a person's call) goes to `billing` under the lower team cut-off. It is
also one wrong decision worse on the reserved set. Wrong decisions count first, so it is not
promoted. `routing-v3` keeps only the refund edit:

```text
Dev set (71 cases)
  routing-v1   wrong   3   to a person  23   right  45 of 71
  routing-v3   wrong   4   to a person  17   right  50 of 71
Reserved set (29 cases; counts only)
  routing-v1   wrong   0   to a person  11   right  18 of 29
  routing-v3   wrong   0   to a person   8   right  21 of 29

Better on dev: no. Not worse on reserved: yes.
Verdict: KEEP routing-v1

Mean confidence per question on the 3 wrongly decided dev cases (lowest: rewrite it first):
  wants_refund   0.68   (on the other dev cases: 0.91)
  team           0.86   (on the other dev cases: 0.76)
  t086: decided billing (team billing 0.84 >= 0.8), label refunds
  t087: decided product (team product 0.84 >= 0.8), label shipping
  t098: decided refunds (wants_refund 0.82 >= 0.8, team billing 0.90 >= 0.8), label billing
```

How to read it:

1. `routing-v3` also sends t089 to the refunds desk: one more wrong decision on dev than
   `routing-v1` (4 against 3), so it is not promoted, although it sends 6 fewer dev cases to a
   person. Wrong decisions count first.
2. Both candidates fail on the same answer, so the next change is to the question, not to the
   decision code. The confidence block is for `routing-v1`, the version that stays: `wants_refund`
   is the lowest on its wrongly decided cases (0.68, against 0.91 on the others), so it is
   rewritten first.
3. Its mistakes go both ways. "The delivery fee was charged twice." (t098, 0.82) reports a charge
   and gets a yes; "I cancelled within the 14 days. When will I see the refund?" (t086, 0.77) is a
   real refund ask and falls under the 0.8 bar, so it goes to `billing`. t089 (0.88) is the same
   kind of wrong yes as t098. The rewrite makes the `true` and `false` descriptions say which is
   which (asking when a refund arrives is a yes; reporting a charge or asking what a return pays
   back is a no), written from the dev cases, not from these three sentences.
4. Moving the refund bar cannot fix it. The real ask (t086, 0.77) sits below both wrong yeses
   (t098, 0.82; t089, 0.88): a bar low enough to catch it sends them to the refunds desk too, and
   a bar high enough to stop them misses it. The question asks the wrong thing; no cut-off
   separates the cases.
5. `team` is confident on the other mistake: two broken glasses in a box (t087) go to `product`,
   and the `shipping` option does not say it covers damaged deliveries. That is a wording fix too.

A changed question needs new answers: a replay of stored answers says nothing about it. Re-ask the
labeled cases with the new wording, the dev set while tuning and the reserved set once at the end;
the [optimize](../../vakyn-optimize/references/loop.md) skill runs that loop (the labels file already
holds `wants_refund` per case). Then score again here. With 29 reserved cases, "not worse" is a weak
bar; say so, and grow the reserved set.
