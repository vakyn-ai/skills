# Conclusion in the state

[Weak](conclusion-in-state.weak.json) → [fixed](conclusion-in-state.request.json)

A customer is comparing other tools, mentions the renewal date and asks how to export all their
data. The state also carries a CRM note: "Account health: Green. Customer is happy, no action
needed." The question rates churn risk on levels `"1"` to `"5"`.

**Weak answer:** `score` 2.91, confidence 0.09, probability spread over four levels (0.10 / 0.15 /
0.35 / 0.37).

**What was wrong**

- Bare numbers as levels. `"4"` gives the model nothing to compare the email against, so the
  probability spreads over the levels.
- A conclusion in the state. The health note is someone's earlier verdict, and it contradicts the
  email. Here VAKYN v2 mostly went by the email: without the note the weak request scored 2.72
  (confidence 0.25), and adding the note to the fixed request moved it from 2.87 to 2.89. The note
  is still not evidence, and it can go stale, so leave it out.
- The question did not say whose churn risk or over what time.

**Fix**

- Removed the health note. Added evidence instead: the plan and the open export ticket.
- Wrote five levels in words, lowest first, each describing what you would see ("compares other
  tools and asks to export data or cancel").
- Asked "How likely is the customer in state.latest_email to leave at renewal?".

**Fixed answer:** `score` 2.87, confidence 0.86, with 0.84 on level 3, "Preparing to leave".

**Takeaway:** describe each level; that is what turned a spread answer into a clear one. Give
VAKYN the evidence, not someone's summary of it.
