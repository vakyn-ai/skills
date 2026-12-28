# Question style tests on VAKYN v2 (2026-12-22)

Two questions about how to write VAKYN requests:

1. **Field references.** Does it matter how a question names the state field it is about:
   `state.x`, a backticked path, plain words ("Bob's message") or a position ("the second
   message")?
2. **Option descriptions.** Do structured option descriptions (an object with what the option
   handles, includes and is not) beat plain one-line descriptions, and beat the same words
   written as one long string?

## Conditions

VAKYN v2 (`vakyn-2`) on VAKYN Cloud (`https://api.vakyn.com`), requests sent one at a time.
First run 2026-12-22; the numbers below are from the re-run on 2026-12-28. All messages are synthetic and written for this test. The scripts and messages are the same as in
the first run of these tests on an earlier VAKYN version.

## Results

| Script | Test | Result |
|---|---|---|
| `ab.py` `test1` | 2 messages, flat and nested state, 8 propositions, 32 `noul` per row | Every style 32/32 right; lowest p(right) 0.92 to 0.96 |
| `ab2.py` | 4 similar messages in a thread, ask about one, 128 `noul` per style | plain name 128/128 (lowest p(right) 0.96), plain position 128/128 (0.96), backtick 128/128 (0.92), `state.` path 127/128 (0.03) |
| `ab.py` `test2` | 20 routing messages, 5 teams | All three styles 20/20; mean p(right) long string 0.958, structured 0.932, plain 0.931 |
| `ab3.py` | 20 harder routing messages, 5 teams | structured 18/20 (mean p(right) 0.786), long string 18/20 (0.824), plain 17/20 (0.774) |

Full output: `results.txt`.

The one path miss in `ab2.py` asked about `messages[3]` (the fourth message) when the matching
message was `messages[2]`, as if the index counted from 1. Plain words have no index to misread.

## What we take from it

- Plain words that name the field were never wrong and never gave the right answer less than
  0.96; a position ("the second message") did the same in this run. `state.x` and backticked
  paths mostly work, but can miss on list indexes.
- On the harder routing set the three styles were close: structured and long string 18/20, plain
  17/20, and the long string gave the right team the most probability on average. The two
  messages every style missed sit on a real boundary (a charge at the wrong price, deleting a
  user). The sample is small; it shows no clear winner between the formats.

## Re-run

Needs a key in `VAKYN_API_KEY`. The base URL comes from `VAKYN_BASE_URL` (default
`https://api.vakyn.com`) and the model from `VAKYN_MODEL` (default `vakyn-latest`). Set
`VAKYN_LOG` to a file path to keep every request and response as JSON lines.

```sh
python3 ab.py    # test 1 and test 2
python3 ab2.py   # test 1b
python3 ab3.py   # test 2b
```

The run sends 104 requests. Probabilities can move between calls, so a re-run will not
match these numbers exactly.
