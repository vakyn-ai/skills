# Triage first, stop early: open only what could change the outcome

**Use when** a case comes with a list of items to investigate, each costly to open (fetch the
full article, run a research agent, pull a record), and one bad item settles the case: search hits
in supplier due diligence, alerts behind an incident, documents behind a claim.
**Not when** every item must be read anyway (a full audit), or opening is as cheap as asking.

The idea: **ask one `noul` per item, all in one request: "could this item change the outcome if
…?"**. Open the dangerous ones first, in parallel. Stop as soon as the outcome is settled, or
nothing left could change it. Record every item that was not opened, and why.

## The request

[examples/triage-first.request.json](../../examples/triage-first.request.json): the supplier, the
list of blockers and the 12 search hits (date and snippet) in the state; one `noul` per hit. Each
question **states its premise**, so identity is left to the next step: "Suppose search hit h01 in
state.hits is about the supplier in state.supplier, even if the name, place or company type
differs. Does the hit report one of the blockers in state.blockers?"

The premise matters. A first version asked "If hit h01 is about the supplier, could it stop the
onboarding?" and VAKYN v2 answered 0.47 for "Harlow Castings Inc. of Ohio fined for falsifying
safety test records" and 0.36 for a sanctions listing of "Harlow Trading LLC": it weighed the
name match, not the blocker, and left both unsure. With the premise stated, both answer 1.00.

## The code

[examples/triage_first.py](../../examples/triage_first.py)

1. One request for all hits. A hit below `COULD_STOP_AT` (0.2) cannot change the outcome: not
   opened, with its number as the reason. Unsure counts as dangerous.
2. Order the rest by the `noul`, highest first, and open them in waves of three in parallel.
   Opening is a stub here (`open_hit`); in the app it is a fetch or a research agent.
3. Each opened hit gets a second request: `same_company` (`noul`) and `blocker` (`choice` with
   `none`). Code applies the rules: the 3-year look-back on the source date, the cut-offs.
4. After each wave: a confirmed blocker stops the review; the hits still waiting are recorded as
   "outcome already decided". An unsettled hit goes to a person.

Run on the 12 hits (VAKYN v2): h01 (the Ohio fine), h03 (winding-up petition), h08 (sanctions,
another company) and h12 (an environmental fine) all answer 1.00; the first wave opens h01, h03
and h08. h03 is this supplier and a blocker, so the review stops. h12 was waiting and is recorded
as not opened, outcome decided; eight below 0.2 (h05 at 0.18, the rest 0.00) were never opened.
**3 of 12 opened.** The same search without h03: one wave of three (h01 and h08 another company,
h12 this supplier but too old to block), eight below 0.2 not opened, outcome clear. **3 of 11
opened.**

## Unsure path

- Triage: unsure is dangerous. The cut-off is low on purpose; set it from labeled cases with
  the cost of a missed blocker ([cost-based cut-offs](../../../vakyn-check/references/thresholds.md#when-one-kind-of-mistake-costs-more)).
- Confirm: `same_company` or `blocker` below its cut-off → a person, with the article.
- The record per case lists every item: its triage number, opened or not, why, and the verdict.
  That record is what a reviewer reads when asking "did you look at hit 7?".

## Common mistakes

- **Folding identity into the triage question.** "Is this about our supplier and bad?" lets a
  name mismatch hide a blocker. Triage asks about the blocker under a stated premise; identity is
  checked after opening.
- **Opening in list order.** The search engine's order is not the risk order.
- **Stopping without a record.** An item not opened must say why: below the cut-off, or the
  outcome was already decided.
- **Rules in the question.** "More than three years ago does not count" is a date rule: code.
