"""Run a CSV or JSONL file through POST /v1/classify (up to 128 texts per call).

Use when every row only needs labels from one label set (single-label or multi-label), with no
other questions. Pilot first, then the full run, with resume and a review file for unsure rows.

Usage:
    python3 batch_classify.py tickets.csv                # pilot: 30 rows spread over the file
    python3 batch_classify.py tickets.csv --full         # every row not done yet
    python3 batch_classify.py tickets.csv --full --batch-size 64 --limit 256

Needs: Python 3 only; VAKYN_API_KEY in the environment (VAKYN_BASE_URL overrides the default
https://api.vakyn.com). Every answered row spends VAKYN Cloud balance.

Writes, next to --out (default <input>.classify.csv):
    <out>.progress.jsonl   checkpoint: one line per finished row; a rerun skips rows done here
    <out>                  every input column plus the label columns, in input order
    <out-stem>.review.csv  the unsure rows, with the sent text, for a person to check
"""

import argparse
import collections
import concurrent.futures
import csv
import json
import os
import pathlib
import re
import sys
import threading
import time
import urllib.error
import urllib.request

BASE_URL = os.environ.get("VAKYN_BASE_URL", "https://api.vakyn.com")

# ---- What is sent. Only these columns form the text; every other column stays local. ----
ID_COLUMN = "ticket_id"
TEXT_COLUMNS = ("subject", "body")
REDACT = True

# ---- Labels and mode. Use either MULTI_LABEL=True or NONE_LABEL=True, never both. ----
LABELS = [
    {"name": "billing", "rubric": "Charges, invoices, refunds, plan prices, payment methods"},
    {"name": "access", "rubric": "Signing in, passwords, two-factor, invitations, user roles"},
    {"name": "bug", "rubric": "Something in the product is broken, wrong or slow"},
    {"name": "how_to", "rubric": "How to use or set up a feature that works as intended"},
]
INSTRUCTIONS = "Which team should handle the support ticket?"
MULTI_LABEL = False
NONE_LABEL = True

# ---- Unsure rules: starting values from check's thresholds page; tune on labeled rows. ----
MIN_SCORE = 0.6         # single-label: below this (or "none") goes to review
NOUL_YES, NOUL_NO = 0.8, 0.2  # multi-label: every label is yes/no; middle band goes to review

# ---- Load. ----
MAX_BATCH_SIZE = 128    # /v1/classify accepts 1 to 128 texts per call
BATCH_SIZE = 64
CONCURRENCY = 4         # batches in flight (keep under 60 requests/s per key)
MAX_CONCURRENCY = 32
TIMEOUT_S = 60.0
MAX_RETRIES, BACKOFF_MAX_S, RETRY_BUDGET_S = 6, 30.0, 600.0
PILOT_ROWS = 30

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"\+?\d[\d\s().-]{7,}\d")


def answer_columns(multi_label=MULTI_LABEL):
    cols = ["labels", "scores"] if multi_label else ["label", "label_score"]
    return cols + ["unsure", "unsure_why", "request_id", "input_tokens", "error"]


class FatalAPIError(RuntimeError):
    """401 or 402: stop the entire batch instead of retrying every remaining call."""


def read_rows(path):
    if path.suffix == ".jsonl":
        with open(path) as f:
            return [json.loads(line) for line in f if line.strip()]
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def row_text(row):
    parts = [(row.get(c) or "").strip() for c in TEXT_COLUMNS]
    text = "\n".join(p for p in parts if p)
    if REDACT:
        text = PHONE.sub("[phone]", EMAIL.sub("[email]", text))
    return text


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


def classify_batch(texts, labels=LABELS, multi_label=MULTI_LABEL, none_label=NONE_LABEL,
                   instructions=INSTRUCTIONS):
    """POST /v1/classify with up to 128 texts. Returns (response JSON, request id)."""
    if multi_label and none_label:
        raise ValueError("none_label cannot be combined with multi_label")
    if not (1 <= len(texts) <= MAX_BATCH_SIZE):
        raise ValueError(f"texts must have 1 to {MAX_BATCH_SIZE} items, got {len(texts)}")
    body = {"texts": texts, "labels": labels}
    if instructions:
        body["instructions"] = instructions
    if multi_label:
        body["multi_label"] = True
    if none_label:
        body["none_label"] = True
    req = urllib.request.Request(
        f"{BASE_URL}/v1/classify", data=json.dumps(body).encode(),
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
                raise
            wait = _retry_wait(e.headers, attempt)
            error = e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            wait, error = min(2 ** attempt, BACKOFF_MAX_S), e
        if attempt == MAX_RETRIES or time.monotonic() - start + wait > RETRY_BUDGET_S:
            raise error
        time.sleep(wait)


def to_row_result(item, request_id, input_tokens=None, multi_label=MULTI_LABEL,
                  min_score=MIN_SCORE, noul_yes=NOUL_YES, noul_no=NOUL_NO):
    scores = item.get("scores") or {}
    if multi_label:
        picked = [name for name, p in scores.items() if p >= noul_yes]
        mid = [name for name, p in scores.items() if noul_no < p < noul_yes]
        return {
            "labels": json.dumps(picked, ensure_ascii=False),
            "scores": json.dumps(scores, ensure_ascii=False),
            "unsure": bool(mid),
            "unsure_why": " ".join(mid),
            "request_id": request_id,
            "input_tokens": input_tokens,
            "error": "",
        }
    top = item.get("top_label")
    top_score = scores.get(top, 0.0)
    why = []
    if top == "none" or top_score < min_score:
        why.append("label")
    return {
        "label": top,
        "label_score": top_score,
        "unsure": bool(why),
        "unsure_why": " ".join(why),
        "request_id": request_id,
        "input_tokens": input_tokens,
        "error": "",
    }


def load_done(progress_path):
    results = {}
    if progress_path.exists():
        with open(progress_path) as f:
            for line in f:
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                results[r["id"]] = r
    return results


def run_batches(todo, progress_path, batch_size=BATCH_SIZE, concurrency=CONCURRENCY,
                labels=LABELS, multi_label=MULTI_LABEL, none_label=NONE_LABEL,
                instructions=INSTRUCTIONS):
    if multi_label and none_label:
        raise ValueError("none_label cannot be combined with multi_label")
    chunks = [todo[i:i + batch_size] for i in range(0, len(todo), batch_size)]
    lock = threading.Lock()
    stop = threading.Event()
    fatal = []

    def handle(chunk, out):
        if stop.is_set():
            return
        texts = [row_text(r) for r in chunk]
        try:
            res, rid = classify_batch(texts, labels=labels, multi_label=multi_label,
                                      none_label=none_label, instructions=instructions)
            items = res["results"]
            if len(items) != len(chunk):
                raise ValueError(f"expected {len(chunk)} results, got {len(items)}")
            tok = (res.get("usage") or {}).get("input_tokens")
            per_row_tok = round(tok / len(chunk), 1) if tok is not None else None
            lines = [{"id": row[ID_COLUMN], **to_row_result(item, rid, per_row_tok, multi_label=multi_label)}
                     for row, item in zip(chunk, items)]
        except FatalAPIError as e:
            with lock:
                if not fatal:
                    fatal.append(e)
            stop.set()
            return
        except (OSError, ValueError, KeyError) as e:
            err = f"{type(e).__name__}: {str(e)[:200]}"
            lines = [{"id": row[ID_COLUMN], "error": err} for row in chunk]
        with lock:
            for entry in lines:
                out.write(json.dumps(entry) + "\n")
            out.flush()

    with open(progress_path, "a") as out:
        with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
            futs = [pool.submit(handle, ch, out) for ch in chunks]
            for fut in concurrent.futures.as_completed(futs):
                fut.result()
    if fatal:
        raise fatal[0]


def write_outputs(rows, results, out_path, review_path, cols):
    fields = list(rows[0]) + [c for c in cols if c not in rows[0]]
    review_fields = [ID_COLUMN, *TEXT_COLUMNS] + cols
    with open(out_path, "w", newline="") as f, open(review_path, "w", newline="") as rf:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        rw = csv.DictWriter(rf, fieldnames=review_fields, extrasaction="ignore")
        w.writeheader()
        rw.writeheader()
        for row in rows:
            r = results.get(row[ID_COLUMN])
            if r is None:
                continue
            merged = {**row, **{c: r.get(c, "") for c in cols}}
            w.writerow(merged)
            if r.get("unsure"):
                rw.writerow(merged)


def summary(rows, results, seconds, sent, multi_label=MULTI_LABEL):
    ok = [r for r in results.values() if not r.get("error")]
    errors = [r for r in results.values() if r.get("error")]
    print(f"\nRows: {len(rows)}  answered: {len(ok)}  errors: {len(errors)}  "
          f"not done: {len(rows) - len(results)}")
    if multi_label:
        counts = collections.Counter()
        for r in ok:
            for name in json.loads(r.get("labels") or "[]"):
                counts[name] += 1
        print("  labels: " + ", ".join(f"{k} {v}" for k, v in counts.most_common()))
    else:
        counts = collections.Counter(r.get("label") for r in ok)
        print("  label: " + ", ".join(f"{k} {v}" for k, v in counts.most_common()))
    unsure = sum(bool(r.get("unsure")) for r in ok)
    if ok:
        print(f"  unsure: {unsure}/{len(ok)} ({unsure / len(ok):.0%})")
    for r in errors[:5]:
        print(f"  error {r['id']}: {r['error']}")
    if sent:
        print(f"This run: {sent} rows sent in {seconds:.1f} s")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input", type=pathlib.Path)
    ap.add_argument("--out", type=pathlib.Path)
    ap.add_argument("--full", action="store_true", help="run every row (after the pilot was reviewed)")
    ap.add_argument("--limit", type=int, help="stop after this many new rows")
    ap.add_argument("--batch-size", type=int, default=BATCH_SIZE)
    ap.add_argument("--concurrency", type=int, default=CONCURRENCY)
    a = ap.parse_args()
    if MULTI_LABEL and NONE_LABEL:
        sys.exit("MULTI_LABEL and NONE_LABEL cannot both be True")
    if not (1 <= a.batch_size <= MAX_BATCH_SIZE):
        sys.exit(f"--batch-size must be between 1 and {MAX_BATCH_SIZE}")
    if a.concurrency > MAX_CONCURRENCY:
        sys.exit(f"--concurrency {a.concurrency} is above {MAX_CONCURRENCY}; lower it "
                 "(VAKYN Cloud takes 60 requests per second per key)")
    if not os.environ.get("VAKYN_API_KEY"):
        sys.exit("VAKYN_API_KEY is not set")

    rows = read_rows(a.input)
    ids = [r[ID_COLUMN] for r in rows]
    if len(set(ids)) != len(ids):
        sys.exit(f"{ID_COLUMN} is not unique; resume needs one stable id per row")
    out_path = a.out or a.input.with_suffix(".classify.csv")
    progress_path = out_path.with_name(out_path.name + ".progress.jsonl")
    review_path = out_path.with_name(out_path.stem + ".review.csv")
    results = load_done(progress_path)
    done = {i for i, r in results.items() if not r.get("error")}
    if a.full:
        todo = [r for r in rows if r[ID_COLUMN] not in done]
    else:
        step = max(len(rows) // PILOT_ROWS, 1)
        todo = [r for r in rows[::step][:PILOT_ROWS] if r[ID_COLUMN] not in done]
    if a.limit is not None:
        todo = todo[:a.limit]

    print(f"Server: {BASE_URL}/v1/classify  mode={'multi_label' if MULTI_LABEL else 'single_label'}  "
          f"batch={a.batch_size}  concurrency={a.concurrency}")
    print(f"{'Full run' if a.full else 'Pilot'}: {len(todo)} rows to send, {len(done)} already done")

    t0 = time.monotonic()
    try:
        run_batches(todo, progress_path, batch_size=a.batch_size, concurrency=a.concurrency)
    except FatalAPIError as e:
        sys.exit(f"Stopped: {e}")
    seconds = time.monotonic() - t0
    results = load_done(progress_path)
    write_outputs(rows, results, out_path, review_path, answer_columns())
    summary(rows, results, seconds, len(todo))
    print(f"Output: {out_path}  Review file: {review_path}")


if __name__ == "__main__":
    main()
