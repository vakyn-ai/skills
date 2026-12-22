# No escape option

[Weak](no-escape.weak.json) → [fixed](no-escape.request.json)

A partnership pitch arrives through the support form. The request asks "Which team?" with three
teams and one-word descriptions.

**Weak answer:** `access` at confidence 0.54 (billing 0.04, access 0.69, product 0.27).

**What was wrong**

- No escape option. The message is not a support request, but VAKYN had to pick one of three
  teams. It sent a partnership pitch to the sign-in team, with 0.69 of the probability on it.
- Labels instead of descriptions. `"product": "Product"` says nothing about what belongs there.
- The question did not name its subject, and the state was a bare string.

**Fix**

- Added `other`, described as "anything that is not a support request for these teams: sales,
  partnerships, press, job applications, spam".
- Gave each team a one-line description of what it handles.
- Put the text under `state.message` and asked "Which support team should handle state.message?".

**Fixed answer:** `other` at confidence 0.99.

**Takeaway:** every option in the weak request was wrong, so no confidence could make its answer
right. Fix the options before you trust or threshold confidence. Route `other` to a person in
code.
