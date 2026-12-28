# CI and monitoring

The same rubric code ([rubric.py](../examples/rubric.py) and the `grade` function in
[judge.py](../examples/judge.py)) runs in three places: a pytest gate, a promptfoo eval, and a job
that grades production traces. Keep one copy of the criteria and import it everywhere.

## pytest gate

[test_replies.py](../examples/test_replies.py), over saved cases in
[ci-cases.sample.jsonl](../examples/ci-cases.sample.jsonl) (`{"id", "input", "output"}` per line):

- `produce(case)` calls the bot; the sample returns the saved reply so the file runs as is.
- One test per case, parametrized: fails when a must-pass criterion clearly fails, or when it is
  unsure (the message says a person needs to grade it). A reply that asks for a card number blocks
  the merge, whatever the average.
- `test_pass_rate`: fails when the share of `pass` verdicts drops below `MIN_PASS_RATE`. Replies in
  `review` are printed and never counted as a pass.
- All cases are graded once per session, concurrently with a cap.

```sh
pip install pytest
pytest -q test_replies.py   # VAKYN_API_KEY from the CI secret store
```

Run on the sample with VAKYN v2: 6 passed, 1 failed. `c02` is unsure on `follows_rules` (0.31 on
one send, 0.34 on another), so its test fails and asks for a person. Stopping it is right: the
customer asks how to pause, and the reply says "next week's box is included at no charge". A
paused week sends no box and charges nothing; the rules offer no free box. The reply is wrong: fix
the bot, keep the case. `test_pass_rate` passes at 83% (5 of 6) against `MIN_PASS_RATE` 0.8.
`c01` (a full credit for the missing rice or a free replacement box) passes at 0.99, since
`state.rules` covers missing items; before that rule it went to a person.

In CI, VAKYN is VAKYN Cloud: every run grades every case, so it spends balance on each push;
count cases × runs per day before turning it on. Pin `vakyn-2` in the cases' requests, so a new
VAKYN version does not move the gate unnoticed. The same request can come back with different
numbers: the [grounded answer](rubric-to-questions.md#example-support-replies) got
`answers_question` 0.67 on one send and 0.77 on another, on the same day. Keep the pass bars away
from the scores the cases sit on. The key comes from the CI secret store. Keep the cases file in the repo
and add every escaped bad output to it.

## promptfoo

promptfoo runs Python assertions: `type: python` with `value: file://vakyn_assert.py`, calling
`get_assert(output, context)`; `context["vars"]` holds the test's variables. The function may
return a bool, a number, or a grading result with `pass`, `score`, `reason`, `componentResults`
and `named_scores`. [vakyn_assert.py](../examples/vakyn_assert.py) returns the full result: one
component per criterion, the weighted score, the request id in the reason.

[promptfooconfig.yaml](../examples/promptfooconfig.yaml) uses the `echo` provider to grade saved
replies; point `providers` at the bot to grade live outputs.

```sh
PROMPTFOO_PYTHON=.venv/bin/python npx promptfoo@latest eval -c promptfooconfig.yaml
```

`PROMPTFOO_PYTHON` points at the Python to run the assertion with; it needs nothing installed. Run on the sample with VAKYN v2: 1
passed (the rice reply, `follows_rules` 0.99), 2 failed (the reply asking for card details; "We are
looking into it"). A reply in `review` would fail its test too.

## Langfuse: scores on every trace

[langfuse_scores.py](../examples/langfuse_scores.py) lists recent traces with
`langfuse.api.trace.list(from_timestamp=..., name=..., limit=..., page=...)`, grades each one,
and writes scores with `langfuse.create_score(...)`:

- one `NUMERIC` score per criterion (`vakyn.next_step`, value 0 to 1), the VAKYN request id in
  the comment;
- one `CATEGORICAL` score `vakyn.verdict` (`pass`, `fail`, `review`);
- `score_id` built from the trace id, so a rerun updates the scores instead of adding new ones;
- `langfuse.flush()` before exit.

Adapt `to_item(trace)` to how the app logs input and output. Run it on a schedule over a time
window (`--hours 1`), or call `grade` right after the reply is sent. `--dry-run` grades without
writing. Checked against a stub Langfuse client on the 8 [sample replies](../examples/replies.sample.jsonl):
48 scores written, one trace without a reply skipped.

## Every trace, not a 5% sample

Chat-model judges are often run on a few percent of traffic because each grade is a paid call.
One VAKYN request grades every criterion from one reading of the output, and VAKYN Cloud bills
input tokens only. Grade every trace when the budget (traces per day × input tokens × the price
from `GET /v1/models`) has room for it:

- a rare failure (a reply asking for a card number) shows up the day it starts, not weeks later;
- per-criterion rates can be tracked per day, per prompt version, per customer segment;
- the `review` share is a cost: every unsure grade goes to a person. Watch it next to the pass rate.

Size the job from the time measured in a pilot and the trace volume; put the grader's requests
behind the app's own traffic (a lower concurrency cap) if they share a key (60 requests per second
on VAKYN Cloud).
