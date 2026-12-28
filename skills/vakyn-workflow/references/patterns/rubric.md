# Rate with a rubric: score on described levels

**Use when** something gets a grade on a scale: a support reply, an essay, a job application, a
pull request description. Several criteria → several scores, combined in code.
**Not when** the grade is a count or a sum (words, years, errors found by a tool): compute it.

## The request

[examples/rubric.request.json](../../examples/rubric.request.json): the policy, the customer's
message and the agent's reply in the state; three `score` questions, one per criterion, four
levels each, lowest first, every level described by what a reader would see. The policy levels
describe what the reply offers or promises against the rules that apply to this case, and each
policy rule says when it applies.

Answer from VAKYN v2 for a correct refund reply: `answers_question` 2.99 (confidence 0.99),
`follows_policy` 3.00 (confidence 1.00), `tone` 2.03 ("Friendly and polite", 0.96).

## The code

[examples/rubric.py](../../examples/rubric.py)

- One request holds every criterion (they are independent).
- Code turns each score into 0–1 (`score / (levels - 1)`), weighs them and adds them up.
- Code applies the hard rule: `follows_policy` below 1.5 goes to a lead, whatever the total.

Run on four replies (answers from VAKYN v2): a correct refund passes (total 0.94, policy 3.00,
confidence 1.00); "fixed by Friday, guaranteed" goes to a lead (policy 0.08, confidence 0.92, the
hard rule); "Refunds are not possible" after 3 months goes to a lead (policy 1.13, 0.87 on "leaves
out something the policy gives": store credit was due); store credit offered passes (total 0.93,
policy 3.00, confidence 1.00).

Before: with the levels "Breaks a rule in the policy" to "Fully within the policy" and the rule
"Agents may not promise dates for engineering fixes", the correct refund scored 1.60 (confidence
0.17) and three of the four replies went to a lead. "You will see it in 5 to 10 business days" read as a
promised date. New levels alone did not fix it; saying in the policy that refund timing is fine
did. Read `probabilities` on your own replies before you use a score as a gate.

## Unsure path

Any criterion below `MIN_CONFIDENCE` → a lead grades it. A score's confidence is low when the
probability is spread over levels far apart; read `probabilities` to see where.

## Common mistakes

- **Two things in one level.** "Follows the policy exactly and explains it clearly" asks about two
  things; a reply that does one and not the other has no level. Each criterion measures one thing;
  add a criterion for the other.
- **A policy rule with no edges.** "No dates for fixes" can also cover "you will see it in 5 to
  10 business days". Write each rule with when it applies and what it does not cover; the model judges
  the reply against the words it is given.
- **Levels about the policy, not the reply.** "Within the policy, with a small gap" leaves the
  model to guess what a gap is. Describe what the reply does: offers something forbidden, leaves
  out something due, gets a term wrong, offers what is allowed.
- **One overall score.** "How good is this reply?" hides why. One score per criterion, combined in
  code, can be explained and re-weighted.
- **Weights in the question.** "Policy counts double" belongs in code.
- **Bare levels** (`"1"`–`"5"`) or levels by adjective ("poor", "good") with nothing observable.
- **Reading `score` as a level.** It is a weighted average (2.45 is not a level). For a level,
  take the most likely one from `probabilities`.
