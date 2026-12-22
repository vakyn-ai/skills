# Compound noul

[Weak](compound-noul.weak.json) → [fixed](compound-noul.request.json)

A polite customer asks for their money back because a blender came in the wrong color. The
request asks one `noul`: "Is the customer angry and asking for a refund?"

**Weak answer:** `noul` 0.20. A low number, and no way to tell which half is false.

**What was wrong**

- Two propositions in one `noul`. The message clearly asks for a refund and is clearly not angry,
  so "angry and refund" is false, and VAKYN leaned that way. But 0.20 reads the same as "a calm
  message that asks for nothing": the clear refund request is hidden. Your code cannot send it to
  the refund queue.

**Fix**

- Split into two nouls, `angry` and `refund`, in the same request (they are independent).
- Added `true` / `false` descriptions where the line is a policy: a replacement or store credit is
  not a refund; a report of a problem is not anger.
- Put the text under `state.message` and named it in both questions.

**Fixed answer:** `angry` 0.01, `refund` 0.97.

**Takeaway:** combine facts in code (`angry > 0.8 and refund > 0.8`), not inside one question.
Code combines exactly; one compound question gives a blurred number.
