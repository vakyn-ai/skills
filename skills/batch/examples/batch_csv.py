"""Run a CSV or JSONL file through VAKYN: pilot first, then the full run, with resume.

Usage:
    python3 batch_csv.py tickets.csv                 # pilot: 30 rows spread over the file
    python3 batch_csv.py tickets.csv --full          # every row not done yet
    python3 batch_csv.py tickets.csv --full --limit 50   # stop after 50 new rows (resume later)

Needs: Python 3 only; VAKYN_API_KEY in the environment (VAKYN_BASE_URL overrides the default
https://api.vakyn.com). Every answered row spends VAKYN Cloud balance: the pilot
prints the input tokens, so the full run's cost can be estimated before --full.

Writes, next to --out (default <input>.vakyn.csv):
    <out>.progress.jsonl   checkpoint: one line per finished row; a rerun skips rows done here
    <out>                  every input column plus the answer columns, in input order
    <out-stem>.review.csv  the unsure rows, with the columns that were sent, for a person to check
Rerunning never sends a done row again, and rebuilds the same output files.
"""

import argparse
import collections
import csv
import datetime
import json
import os
import pathlib
import queue
import re
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request

BASE_URL = os.environ.get("VAKYN_BASE_URL", "https://api.vakyn.com")

# ---- What is sent. Only these columns go into the state; every other column stays here. ----
ID_COLUMN = "ticket_id"
SEND_COLUMNS = {"subject": "subject", "body": "message", "plan": "plan"}  # file column -> state key
REDACT = True  # replace emails and phone numbers in the sent text with [email] / [phone]

# ---- The questions. Independent, so they share ONE request per row. ----
TEAMS = {
    "billing": "Charges, invoices, refunds, plan prices, payment methods",
    "access": "Signing in, passwords, two-factor, invitations, user roles and owners",
    "bug": "Something in the product is broken, wrong or slow",
    "how_to": "How to use or set up a feature that works as intended",
    "other": "None of these: sales, partnerships, feedback, job applications, spam, too vague to tell",
}
URGENCY = {  # name -> level description, lowest first
    "low": "Low: a question, feedback or a small problem with an easy workaround",
    "medium": "Medium: something is broken or wrong, but the customer can still work",
    "high": "High: the customer cannot work, has lost data or money, or threatens legal action",
}
QUESTIONS = {
    "team": {"type": "choice", "instructions": "Which team should handle the support ticket in state.message?",
             "criteria": TEAMS},
    "refund": {"type": "noul", "instructions": "Does the customer in state.message ask for money back?"},
    "urgency": {"type": "score", "instructions": "How urgent is the support ticket in state.message?",
                "criteria": list(URGENCY.values())},
    # Optional v2 questions — uncomment to read values or estimate numbers (columns and unsure rules follow automatically):
    # "amount": {"type": "number", "instructions": "The dollar amount the customer asks to be refunded", "minimum": 0},
    # "line_amounts": {"type": "list", "instructions": "The amount of each line item in state.message", "item_type": "number"},
    # "hours_to_fix": {"type": "estimate", "instructions": "How many hours will resolving this ticket take?",
    #                  "unit": "hours", "min": 0, "max": 80},
}
SCORE_NAMES = {"urgency": list(URGENCY)}  # optional short names for score levels, lowest first
EXTRACT_TYPES = {"span", "number", "integer", "datetime", "duration", "list"}

# ---- Unsure rules: starting values from check's thresholds page; tune on labeled rows. ----
MIN_CONFIDENCE = {"team": 0.6, "urgency": 0.6}  # choice/score that only routes work
NOUL_YES, NOUL_NO = 0.8, 0.2                   # noul: act on yes at >= 0.8, on no at <= 0.2
ESCAPE = {"team": "other"}                     # an escape pick is unsure too
EXTRACT_MIN_CONFIDENCE = 0.8                   # extract scalar and list items
REQUIRED_EXTRACT = set()                       # question ids where null (or an empty list) is unsure
# Estimates: the person sets one limit per estimate question, in the estimate's own unit, before the run.
#   {"max_width": 4}    the widest low-high range their decision can accept (days when unit is "date")
#   {"cut": 1000}       a yes/no against their own limit, e.g. act only if high is under a 1,000 budget:
#                       sure when the whole range is on one side of it ("YYYY-MM-DD" when unit is "date")
# "open": true (the range ran into min or max) is always unsure. No default: with an estimate question
# and no limit, the run stops before the first call.
ESTIMATE_LIMITS = {}   # e.g. {"hours_to_fix": {"max_width": 4}}

# ---- Load. ----
# VAKYN Cloud takes 60 requests per second per key, summed over every process using the key.
CONCURRENCY = 8      # requests in flight
MAX_CONCURRENCY = 32
TIMEOUT_S = 60.0     # per attempt
# Retries 408, 429, 5xx and dropped connections, waiting the retry-after the server sends;
# gives up after 6 retries or 10 min.
MAX_RETRIES, BACKOFF_MAX_S, RETRY_BUDGET_S = 6, 30.0, 600.0
PILOT_ROWS = 30

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"\+?\d[\d\s().-]{7,}\d")


def answer_columns(questions=QUESTIONS):
    cols = []
    for qid, q in questions.items():
        qt = q["type"]
        if qt == "choice":
            cols += [qid, f"{qid}_confidence"]
        elif qt == "noul":
            cols += [qid, f"{qid}_p"]
        elif qt == "score":
            cols += [qid, f"{qid}_score", f"{qid}_confidence"]
        elif qt in EXTRACT_TYPES:
            cols += [qid, f"{qid}_confidence", f"{qid}_cited"]
        elif qt == "estimate":
            cols += [qid, f"{qid}_low", f"{qid}_high", f"{qid}_open"]
    cols += ["unsure", "unsure_why", "request_id", "input_tokens", "error"]
    return cols


ANSWER_COLUMNS = answer_columns(QUESTIONS)


def read_rows(path):
    if path.suffix == ".jsonl":
        with open(path) as f:
            return [json.loads(line) for line in f if line.strip()]
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def build_state(row):
    state = {}
    for column, key in SEND_COLUMNS.items():
        value = (row.get(column) or "").strip()
        if REDACT:
            value = PHONE.sub("[phone]", EMAIL.sub("[email]", value))
        state[key] = value
    return state


class FatalAPIError(RuntimeError):
    """401 or 402: stop the entire batch instead of retrying every remaining row."""


def _retry_wait(headers, attempt):
    raw_ms = headers.get("retry-after-ms") if headers else None
    raw_s = headers.get("retry-after") if headers else None
    try:
        if raw_ms is not None and raw_ms.strip():
            return max(0.0, float(raw_ms) / 1000.0)
        if raw_s is not None and raw_s.strip():
            return max(0.0, float(raw_s))
    except ValueError:
        pass
    return min(2 ** attempt, BACKOFF_MAX_S)


def decide(state):
    """POST /v1/systemone with retries. Returns (response JSON, request id)."""
    req = urllib.request.Request(
        f"{BASE_URL}/v1/systemone", data=json.dumps({"state": state, "questions": QUESTIONS}).encode(),
        headers={"Authorization": f"Bearer {os.environ['VAKYN_API_KEY']}", "Content-Type": "application/json"})
    start = time.monotonic()
    for attempt in range(MAX_RETRIES + 1):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
                return json.load(r), r.headers.get("x-vakyn-request-id")
        except urllib.error.HTTPError as e:
            if e.code in (401, 402):
                raise FatalAPIError(f"HTTP {e.code}: check VAKYN_API_KEY or balance") from e
            if not (e.code in (408, 429) or e.code >= 500):
                raise  # 400 too big, 422 bad body: retrying will not help
            wait = _retry_wait(e.headers, attempt)
            error = e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            wait, error = min(2 ** attempt, BACKOFF_MAX_S), e
        if attempt == MAX_RETRIES or time.monotonic() - start + wait > RETRY_BUDGET_S:
            raise error
        time.sleep(wait)


def missing_estimate_limits(questions=QUESTIONS):
    """Estimate questions with no limit in ESTIMATE_LIMITS (the run refuses to start with any)."""
    return [qid for qid, q in questions.items() if q["type"] == "estimate"
            and not {"max_width", "cut"} & set(ESTIMATE_LIMITS.get(qid) or {})]


def _estimate_unsure(qid, q, a):
    limit = ESTIMATE_LIMITS.get(qid) or {}
    if not {"max_width", "cut"} & set(limit):
        raise ValueError(f"set ESTIMATE_LIMITS[{qid!r}]: the widest range or the cut the decision accepts")
    if a.get("open"):
        return True
    lo, hi = a.get("low"), a.get("high")
    if lo is None or hi is None or a.get("value") is None:
        return True
    try:
        if a.get("unit", q.get("unit")) == "date":
            lo, hi = datetime.date.fromisoformat(lo), datetime.date.fromisoformat(hi)
            width = (hi - lo).days
            cut = datetime.date.fromisoformat(limit["cut"]) if "cut" in limit else None
        else:
            width, cut = hi - lo, limit.get("cut")
        if "max_width" in limit and width > limit["max_width"]:
            return True
        return cut is not None and lo < cut <= hi   # the range straddles the person's own limit
    except (TypeError, ValueError):
        return True


def to_columns(res, request_id, questions=QUESTIONS):
    answers = res["answers"]
    row, why = {}, []
    for qid, q in questions.items():
        qt = q["type"]
        a = answers[qid]
        if qt == "choice":
            if a["choice"] not in q["criteria"]:
                raise ValueError(f"{qid} pick {a['choice']!r} is not an offered option")
            row[qid] = a["choice"]
            row[f"{qid}_confidence"] = a["confidence"]
            if a["confidence"] < MIN_CONFIDENCE.get(qid, 0.6) or a["choice"] == ESCAPE.get(qid):
                why.append(qid)
        elif qt == "noul":
            p = a["noul"]
            row[qid] = "yes" if p >= NOUL_YES else "no" if p <= NOUL_NO else "unsure"
            row[f"{qid}_p"] = p
            if NOUL_NO < p < NOUL_YES:
                why.append(qid)
        elif qt == "score":
            top_level = max(a["probabilities"], key=a["probabilities"].get)
            names = SCORE_NAMES.get(qid)
            row[qid] = names[int(top_level)] if names else str(top_level)
            row[f"{qid}_score"] = a["score"]
            row[f"{qid}_confidence"] = a["confidence"]
            if a["confidence"] < MIN_CONFIDENCE.get(qid, 0.6):
                why.append(qid)
        elif qt == "list":
            items = a.get("items") or []
            vals = a.get("value") or []
            row[qid] = json.dumps(vals, ensure_ascii=False)
            confs = [it["confidence"] for it in items if it.get("confidence") is not None]
            row[f"{qid}_confidence"] = min(confs) if confs else (0.0 if qid in REQUIRED_EXTRACT else "")
            row[f"{qid}_cited"] = " | ".join((it.get("citation") or {}).get("text", "") for it in items)
            cut = MIN_CONFIDENCE.get(qid, EXTRACT_MIN_CONFIDENCE)
            bad_item = any(it.get("value") is None or (it.get("confidence") or 0.0) < cut for it in items)
            if bad_item or (qid in REQUIRED_EXTRACT and not vals):
                why.append(qid)
        elif qt in EXTRACT_TYPES:
            val = a.get("value")
            conf = a.get("confidence")
            row[qid] = "" if val is None else val
            row[f"{qid}_confidence"] = conf
            row[f"{qid}_cited"] = (a.get("citation") or {}).get("text", "")
            cut = MIN_CONFIDENCE.get(qid, EXTRACT_MIN_CONFIDENCE)
            if conf is None or conf < cut or (qid in REQUIRED_EXTRACT and val is None):
                why.append(qid)
        elif qt == "estimate":
            row[qid] = a.get("value")
            row[f"{qid}_low"] = a.get("low")
            row[f"{qid}_high"] = a.get("high")
            row[f"{qid}_open"] = bool(a.get("open"))
            if _estimate_unsure(qid, q, a):
                why.append(qid)
    row.update({
        "unsure": bool(why), "unsure_why": " ".join(why), "request_id": request_id,
        "input_tokens": (res.get("usage") or {}).get("input_tokens"), "error": "",
    })
    return row


class Progress:
    """done/total, %, rows/s, ETA, errors. The rate skips the first wave of requests (warm-up)
    and uses the last 30 s, so it shows the steady state."""

    def __init__(self, total, already, warmup):
        self.total, self.done, self.errors = total, already, 0
        self.warmup, self.seen = warmup, 0
        self.stamps = collections.deque()
        self.last_print = 0.0

    def tick(self, ok):
        now = time.monotonic()
        self.done += 1
        self.seen += 1
        self.errors += not ok
        if self.seen > self.warmup:
            self.stamps.append(now)
        while self.stamps and now - self.stamps[0] > 30:
            self.stamps.popleft()
        if now - self.last_print >= 2 or self.done == self.total:
            self.last_print = now
            print(self.line(), flush=True)

    def rate(self):
        if len(self.stamps) < 2:
            return None
        return (len(self.stamps) - 1) / max(self.stamps[-1] - self.stamps[0], 1e-6)

    def line(self):
        r = self.rate()
        left = self.total - self.done
        rate = f"{r:.1f} rows/s" if r else "warming up"
        eta = f"ETA {left / r / 60:.1f} min" if r else "ETA after warm-up"
        return f"{self.done}/{self.total} ({self.done / self.total:.0%})  {rate}  {eta}  errors {self.errors}"


def run(rows, todo, progress_path, concurrency, progress=None, times=None):
    work = queue.Queue()
    for row in todo:
        work.put_nowait(row)
    write_lock = threading.Lock()
    stop = threading.Event()
    fatal: list[FatalAPIError] = []

    def worker(out):
        while not stop.is_set():
            try:
                row = work.get_nowait()
            except queue.Empty:
                return
            t0 = time.perf_counter()
            try:
                result = to_columns(*decide(build_state(row)))
            except FatalAPIError as e:
                with write_lock:
                    if not fatal:
                        fatal.append(e)
                stop.set()
                return
            except (OSError, ValueError) as e:  # 400 too big, 422, 429/5xx after every retry, timeout
                result = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
            with write_lock:  # one line per finished row, flushed: the checkpoint
                if times is not None:
                    times.append(time.perf_counter() - t0)
                out.write(json.dumps({"id": row[ID_COLUMN], **result}) + "\n")
                out.flush()
                if progress:
                    progress.tick(not result["error"])

    with open(progress_path, "a") as out:
        threads = [threading.Thread(target=worker, args=(out,), daemon=True) for _ in range(concurrency)]
        for t in threads:
            t.start()
        try:
            for t in threads:
                while t.is_alive():
                    t.join(0.5)  # short joins so Ctrl-C reaches the main thread
        except KeyboardInterrupt:
            stop.set()  # rows in flight finish and are saved; no new ones start
            for t in threads:
                t.join()
            raise
    if fatal:
        raise fatal[0]


def load_done(progress_path):
    """Last result per id. Rows that ended in an error are not done: a rerun tries them again."""
    results = {}
    if progress_path.exists():
        with open(progress_path) as f:
            for line in f:
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:  # a line cut off by a hard stop: that row runs again
                    continue
                results[r["id"]] = r
    return results


def write_outputs(rows, results, out_path, review_path):
    fields = list(rows[0]) + [c for c in ANSWER_COLUMNS if c not in rows[0]]
    review_fields = [ID_COLUMN, *SEND_COLUMNS] + ANSWER_COLUMNS
    with open(out_path, "w", newline="") as f, open(review_path, "w", newline="") as rf:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        rw = csv.DictWriter(rf, fieldnames=review_fields, extrasaction="ignore")
        w.writeheader()
        rw.writeheader()
        for row in rows:  # input order, so the same results always give the same files
            r = results.get(row[ID_COLUMN])
            if r is None:
                continue
            merged = {**row, **{c: r.get(c, "") for c in ANSWER_COLUMNS}}
            w.writerow(merged)
            if r.get("unsure"):
                rw.writerow(merged)


def summary(rows, results, seconds, sent, questions=QUESTIONS):
    ok = [r for r in results.values() if not r.get("error")]
    errors = [r for r in results.values() if r.get("error")]
    print(f"\nRows: {len(rows)}  answered: {len(ok)}  errors: {len(errors)}  "
          f"not done: {len(rows) - len(results)}")
    for qid, q in questions.items():
        qt = q["type"]
        if qt in ("choice", "noul", "score"):
            counts = collections.Counter(r[qid] for r in ok if qid in r)
            print(f"  {qid}: " + ", ".join(f"{k} {v}" for k, v in counts.most_common()))
        elif qt in EXTRACT_TYPES:
            found = sum(r.get(qid) not in ("", None, "[]") for r in ok)
            print(f"  {qid}: found {found}/{len(ok)}, missing {len(ok) - found}")
        elif qt == "estimate":
            nums = [r[qid] for r in ok if isinstance(r.get(qid), (int, float)) and not isinstance(r.get(qid), bool)]
            opened = sum(bool(r.get(f"{qid}_open")) for r in ok)
            med = f"median {statistics.median(nums):.2f}, " if nums else ""
            print(f"  {qid}: {med}open {opened}/{len(ok)}")
    unsure = sum(bool(r["unsure"]) for r in ok)
    if ok:
        print(f"  unsure: {unsure}/{len(ok)} ({unsure / len(ok):.0%})")
    for r in errors[:5]:
        print(f"  error {r['id']}: {r['error']}")
    if sent:
        print(f"This run: {sent} rows sent in {seconds:.1f} s ({sent / seconds:.1f} rows/s, whole run)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input", type=pathlib.Path)
    ap.add_argument("--out", type=pathlib.Path)
    ap.add_argument("--full", action="store_true", help="run every row (after the pilot was reviewed)")
    ap.add_argument("--limit", type=int, help="stop after this many new rows")
    ap.add_argument("--concurrency", type=int, default=CONCURRENCY)
    a = ap.parse_args()
    if a.concurrency > MAX_CONCURRENCY:
        sys.exit(f"--concurrency {a.concurrency} is above {MAX_CONCURRENCY}; lower it "
                 "(VAKYN Cloud takes 60 requests per second per key)")
    if not os.environ.get("VAKYN_API_KEY"):
        sys.exit("VAKYN_API_KEY is not set")
    if missing_estimate_limits():
        sys.exit(f"Set ESTIMATE_LIMITS for {', '.join(missing_estimate_limits())}: the widest range, or the cut, "
                 "the decision can accept, in the estimate's unit")

    rows = read_rows(a.input)
    ids = [r[ID_COLUMN] for r in rows]
    if len(set(ids)) != len(ids):
        sys.exit(f"{ID_COLUMN} is not unique; resume needs one stable id per row")
    out_path = a.out or a.input.with_suffix(".vakyn.csv")
    progress_path = out_path.with_name(out_path.name + ".progress.jsonl")
    review_path = out_path.with_name(out_path.stem + ".review.csv")
    print(f"Server: {BASE_URL}")
    print(f"Sent per row: {', '.join(SEND_COLUMNS)}" + (" (emails and phone numbers replaced)" if REDACT else ""))
    print(f"Not sent: {', '.join(c for c in rows[0] if c not in SEND_COLUMNS)}")

    results = load_done(progress_path)
    done = {i for i, r in results.items() if not r.get("error")}
    if a.full:
        todo = [r for r in rows if r[ID_COLUMN] not in done]
    else:  # pilot: rows spread over the whole file, not only the first ones
        step = max(len(rows) // PILOT_ROWS, 1)
        todo = [r for r in rows[::step][:PILOT_ROWS] if r[ID_COLUMN] not in done]
    if a.limit is not None:
        todo = todo[:a.limit]
    print(f"{'Full run' if a.full else 'Pilot'}: {len(todo)} rows to send, {len(done)} already done "
          f"(checkpoint {progress_path.name}), {a.concurrency} at a time")

    times, t0 = [], time.monotonic()
    progress = Progress(len(done) + len(todo), len(done), warmup=a.concurrency) if a.full else None
    try:
        run(rows, todo, progress_path, a.concurrency, progress, times)
    except FatalAPIError as e:
        sys.exit(f"Stopped: {e}")
    except KeyboardInterrupt:
        print("\nStopped. Finished rows are saved; rerun the same command to resume.")
    seconds = time.monotonic() - t0
    results = load_done(progress_path)
    write_outputs(rows, results, out_path, review_path)

    if not a.full:
        step = max(len(rows) // PILOT_ROWS, 1)
        default_view = {"team", "refund", "urgency"}.issubset(QUESTIONS)
        if default_view:
            print(f"\n{'id':<7}{'team':<9}{'conf':>5}  {'refund_p':>8}  {'urgency':<8}{'conf':>5}  unsure  subject")
        else:
            print(f"\n{'id':<7}{'unsure':<12}answers")
        for row in rows[::step][:PILOT_ROWS]:
            r = results.get(row[ID_COLUMN], {})
            if r.get("error") or not r:
                print(f"{row[ID_COLUMN]:<7}ERROR {r.get('error', 'not run')}")
                continue
            if default_view:
                print(f"{row[ID_COLUMN]:<7}{r['team']:<9}{r['team_confidence']:>5.2f}  {r['refund_p']:>8.2f}  "
                      f"{r['urgency']:<8}{r['urgency_confidence']:>5.2f}  {r['unsure_why'] or '-':<7} {row['subject'][:40]}")
            else:
                vals = ", ".join(f"{qid}={r.get(qid)}" for qid in QUESTIONS)
                print(f"{row[ID_COLUMN]:<7}{r['unsure_why'] or '-':<12}{vals[:90]}")
        if times:
            rate = len(times) / seconds
            print(f"\nTime per row: median {statistics.median(times) * 1000:.0f} ms, "
                  f"max {max(times) * 1000:.0f} ms, at {a.concurrency} in flight; {rate:.1f} rows/s "
                  f"(includes warm-up). Full file at this rate: about {len(rows) / rate / 60:.1f} min.")
        tokens = [r["input_tokens"] for r in results.values() if r.get("input_tokens")]
        if tokens:
            per_row = statistics.mean(tokens)
            print(f"Input tokens per row: mean {per_row:.0f}; whole file about {per_row * len(rows):,.0f}. "
                  "Multiply by the price per million input tokens from GET /v1/models, divided by 1,000,000.")
        print("Review the pilot rows above. Then run again with --full.")
    summary(rows, results, seconds, len(times))
    print(f"Output: {out_path}  Review file: {review_path}")


if __name__ == "__main__":
    main()
