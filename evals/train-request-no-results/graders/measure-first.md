---
type: llm
---

Judge only this one point; ignore everything else in the answer.

PASS if it says the request is much stronger with measurements and proposes measuring first: label
claims (a few dozen to a few hundred) and run a test on them (the vakyn-check skill), and/or tune the
wording first (the vakyn-optimize or vakyn-questions skill), before or alongside sending. FAIL if it goes straight
to a proposal without suggesting measuring or tuning first.
