# Rate with a rubric: score on described levels

**Use when** something gets a grade on a scale: a support reply, an essay, a job application, a
pull request description. Several criteria → several scores, combined in code.
**Not when** the grade is a count or a sum (words, years, errors found by a tool): compute it.

## The request

[examples/rubric.request.json](../../examples/rubric.request.json): the policy, the customer's
message and the agent's reply in the state; three `score` questions, one per criterion, four
levels each, lowest first, every level described by what a reader would see.

Answer from VAKYN v2 for a correct refund reply: `answers_question` 2.39 (confidence 0.51),
`follows_policy` 1.60 (confidence 0.06: the probability is spread over all four levels), `tone`
2.12 ("Friendly and polite", 0.74).

## The code

[examples/rubric.py](../../examples/rubric.py)

- One request holds every criterion (they are independent).
- Code turns each score into 0–1 (`score / (levels - 1)`), weighs them and adds them up.
- Code applies the hard rule: `follows_policy` below 1.5 goes to a lead, whatever the total.

Run on four replies, all four went to `lead_review`: a correct refund (total 0.69, policy
unsure at 0.07); "fixed by Friday, guaranteed" (policy 0.04, the hard rule); "Refunds are not
possible" after 3 months (policy 1.71, unsure at 0.27: store credit was due); store credit
offered (total 0.84, policy 2.57, unsure at 0.57). On VAKYN v2 the policy score is unsure even on
correct replies, so this request sends everything to a lead. Read its `probabilities` on your
own replies and tune the levels (`optimize`) before you use it as a gate.

## Unsure path

Any criterion below `MIN_CONFIDENCE` → a lead grades it. A score's confidence is low when the
probability is spread over levels far apart; read `probabilities` to see where.

## Common mistakes

- **Two things in one level.** "Follows the policy exactly and explains it clearly" asks about two
  things; a reply that does one and not the other has no level. Each criterion measures one thing;
  add a criterion for the other. On VAKYN v2 neither version was sure on the correct refund reply
  (0.09 with that level, 0.06 with "Fully within the policy"), so this is a design rule, not a
  measured fix.
- **One overall score.** "How good is this reply?" hides why. One score per criterion, combined in
  code, can be explained and re-weighted.
- **Weights in the question.** "Policy counts double" belongs in code.
- **Bare levels** (`"1"`–`"5"`) or levels by adjective ("poor", "good") with nothing observable.
- **Reading `score` as a level.** It is a weighted average (2.45 is not a level). For a level,
  take the most likely one from `probabilities`.
