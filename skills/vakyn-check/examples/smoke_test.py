"""Smoke test: VAKYN and your current chat model on the same ~30 records, side by side.

Usage:
    python3 smoke_test.py records.jsonl --request smoke-test.request.json [--n 30]
        [--chat-answers chat.jsonl | --ask-chat-model] [--threshold 0.8]
        [--price-in 0.15 --price-out 0.60] [--out smoke-results.jsonl]

records.jsonl: one record per line, {"id": "...", "text": "..."} or {"id": "...", "state": {...}},
plus "label" when a person has said what is right.
The request file holds the question (only its first question is compared); each record's
state replaces the example state.

VAKYN side: Python 3 only; VAKYN_API_KEY (VAKYN_BASE_URL overrides https://api.vakyn.com). The ~30
requests spend a little VAKYN Cloud balance; input tokens are printed.
Chat-model side, one of:
  --chat-answers FILE   picks the chat model already made ({"id": ..., "chat_pick": ...}); nothing is sent
  --ask-chat-model      sends the records to an OpenAI-compatible chat API (CHAT_BASE_URL,
                        CHAT_API_KEY, CHAT_MODEL). Only after the data owner agreed: this leaves
                        the machine and may cost money.
  neither               VAKYN only.
Every answer is written to --out. Nothing is rerun.
"""

import argparse
import collections
import json
import os
import re
import statistics
import time
import urllib.request

BASE_URL = os.environ.get("VAKYN_BASE_URL", "https://api.vakyn.com")

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"\+?\d[\d\s().-]{7,}\d")


def redact(value):
    if isinstance(value, str):
        return PHONE.sub("[phone]", EMAIL.sub("[email]", value))
    if isinstance(value, dict):
        return {k: redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def pick_sample(records, n):
    """Round-robin over labels so every class shows up; first n when there are no labels."""
    groups = collections.defaultdict(list)
    for r in records:
        groups[r.get("label")].append(r)
    if len(groups) == 1:
        return records[:n]
    out, queues = [], [list(g) for g in groups.values()]
    while len(out) < n and any(queues):
        for q in queues:
            if q and len(out) < n:
                out.append(q.pop(0))
    return out


def _norm_label(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, str) and v.strip().lower() in ("true", "false"):
        return v.strip().lower() == "true"
    return v


def vakyn_answer(state, qid, q):
    req = urllib.request.Request(
        f"{BASE_URL}/v1/systemone", data=json.dumps({"state": state, "questions": {qid: q}}).encode(),
        headers={"Authorization": f"Bearer {os.environ['VAKYN_API_KEY']}", "Content-Type": "application/json"})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=30) as r:
        res, request_id = json.load(r), r.headers.get("x-vakyn-request-id")
    ms = (time.perf_counter() - t0) * 1000
    a = res["answers"][qid]
    qt = q["type"]
    extra = {}
    if qt == "noul":
        pick, conf = (a["noul"] >= 0.5), abs(2 * a["noul"] - 1)
        probs = {"true": a["noul"], "false": round(1 - a["noul"], 2)}
    elif qt == "score":
        top = max(a["probabilities"], key=a["probabilities"].get)
        pick, conf, probs = q["criteria"][int(top)], a["confidence"], a["probabilities"]
    elif qt == "choice":
        pick, conf, probs = a["choice"], a["confidence"], a["probabilities"]
    elif qt == "list":
        items = a.get("items") or []
        pick, conf, probs = a.get("value"), min((i.get("confidence", 0) for i in items), default=0.0), None
    elif qt in ("span", "number", "integer", "datetime", "duration"):
        pick, conf, probs = a.get("value"), a.get("confidence"), None
    elif qt == "estimate":
        pick, conf, probs = a.get("value"), None, None
        extra = {"vakyn_low": a.get("low"), "vakyn_high": a.get("high"), "vakyn_open": bool(a.get("open"))}
    else:
        raise ValueError(f"Unsupported question type: {qt!r}")
    return {"vakyn_pick": pick, "vakyn_confidence": conf, "vakyn_probabilities": probs, **extra,
            "request_id": request_id, "vakyn_ms": round(ms),
            "vakyn_tokens_in": (res.get("usage") or {}).get("input_tokens") or 0}


def chat_answer(state, q):
    """Same question, same options, same evidence. Reply must be one option name."""
    if q["type"] == "choice":
        options = "\n".join(f"- {k}: {v}" for k, v in q["criteria"].items())
    elif q["type"] == "score":
        options = "\n".join(f"- {v}" for v in q["criteria"])
    elif q["type"] == "noul":
        options = "- true\n- false"
    else:
        raise ValueError(f"--ask-chat-model supports noul, choice and score; got {q['type']!r}")
    prompt = (f"{q['instructions']}\n\nAnswer with exactly one of these, and nothing else:\n{options}\n\n"
              f"state:\n{json.dumps(state, ensure_ascii=False)}")
    body = {"model": os.environ["CHAT_MODEL"], "temperature": 0,
            "messages": [{"role": "user", "content": prompt}]}
    req = urllib.request.Request(
        os.environ["CHAT_BASE_URL"].rstrip("/") + "/chat/completions", data=json.dumps(body).encode(),
        headers={"content-type": "application/json", "authorization": f"Bearer {os.environ['CHAT_API_KEY']}"})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=60) as r:
        res = json.loads(r.read())
    ms = (time.perf_counter() - t0) * 1000
    text = res["choices"][0]["message"]["content"].strip().strip("`\"' .").lower()
    usage = res.get("usage", {})
    return {"chat_pick": text, "chat_ms": round(ms),
            "chat_tokens_in": usage.get("prompt_tokens", 0), "chat_tokens_out": usage.get("completion_tokens", 0)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("records")
    ap.add_argument("--request", required=True)
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--chat-answers")
    ap.add_argument("--ask-chat-model", action="store_true")
    ap.add_argument("--threshold", type=float, default=0.8, help="below this VAKYN counts as unsure")
    ap.add_argument("--price-in", type=float, help="chat model price per million input tokens")
    ap.add_argument("--price-out", type=float, help="chat model price per million output tokens")
    ap.add_argument("--no-redact", action="store_true")
    ap.add_argument("--out", default="smoke-results.jsonl")
    a = ap.parse_args()

    template = json.load(open(a.request))
    qid, q = next(iter(template["questions"].items()))
    records = [json.loads(line) for line in open(a.records) if line.strip()]
    sample = pick_sample(records, a.n)
    chat_given = {}
    if a.chat_answers:
        chat_given = {r["id"]: r["chat_pick"] for r in map(json.loads, open(a.chat_answers)) if r.get("id")}

    results = []
    with open(a.out, "w") as out:
        for r in sample:
            state = r.get("state") or {"message": r["text"]}
            if not a.no_redact:
                state = redact(state)
            row = {"id": r.get("id"), "label": r.get("label"), **vakyn_answer(state, qid, q)}
            if r.get("id") in chat_given:
                row["chat_pick"] = chat_given[r["id"]]
            elif a.ask_chat_model:
                row.update(chat_answer(state, q))
            if "chat_pick" in row:
                row["agree"] = _norm_label(row["vakyn_pick"]) == _norm_label(row["chat_pick"])
            out.write(json.dumps(row) + "\n")  # keep every answer, good or bad
            results.append(row)
            conf_s = f"{row['vakyn_confidence']:.2f}" if row["vakyn_confidence"] is not None else "  - "
            lbl_s = "-" if row["label"] is None else row["label"]
            print(f"{row['id']:<6} VAKYN {str(row['vakyn_pick']):<16} {conf_s}"
                  f"  chat {str(row.get('chat_pick', '-')):<16} label {lbl_s}")

    n = len(results)
    print(f"\n{n} records (stopped here; run the full batch only after reviewing this).")
    both = [r for r in results if "chat_pick" in r]
    if both:
        ag = sum(r["agree"] for r in both)
        print(f"Agreement with the chat model: {ag}/{len(both)} ({ag / len(both):.0%}). Agreement is not accuracy.")
    labeled = [r for r in results if r["label"] is not None]
    if labeled:
        v = sum(_norm_label(r["vakyn_pick"]) == _norm_label(r["label"]) for r in labeled)
        line = f"Against person labels ({len(labeled)}): VAKYN right {v}"
        if both:
            c = sum(_norm_label(r.get("chat_pick")) == _norm_label(r["label"]) for r in labeled if "chat_pick" in r)
            line += f", chat model right {c}"
        print(line)
    unsure = [r for r in results if r["vakyn_confidence"] is not None and r["vakyn_confidence"] < a.threshold]
    print(f"VAKYN unsure (confidence < {a.threshold}): {len(unsure)}/{n}")
    for r in unsure:
        print(f"  {r['id']}: {r['vakyn_pick']} {r['vakyn_confidence']:.2f}  {r['vakyn_probabilities']}")
    dis = [r for r in both if not r["agree"]]
    if dis:
        print("Disagreements, side by side:")
        for r in dis:
            conf_s = f"{r['vakyn_confidence']:.2f}" if r["vakyn_confidence"] is not None else "-"
            lbl_s = "-" if r["label"] is None else r["label"]
            print(f"  {r['id']}: VAKYN {r['vakyn_pick']} ({conf_s})  chat {r['chat_pick']}"
                  f"  label {lbl_s}")
    vms = [r["vakyn_ms"] for r in results]
    where = BASE_URL
    print(f"VAKYN time per call: median {statistics.median(vms):.0f} ms, max {max(vms)} ms ({where}, one at a time)")
    vtin = sum(r.get("vakyn_tokens_in", 0) for r in results)
    print(f"VAKYN input tokens: {vtin} for {len(results)} calls (VAKYN Cloud cost: x the price per million "
          "input tokens from GET /v1/models / 1,000,000)")
    cms = [r["chat_ms"] for r in results if "chat_ms" in r]
    if cms:
        print(f"Chat model time per call: median {statistics.median(cms):.0f} ms, max {max(cms)} ms")
        tin = sum(r["chat_tokens_in"] for r in results if "chat_ms" in r)
        tout = sum(r["chat_tokens_out"] for r in results if "chat_ms" in r)
        if a.price_in is not None and a.price_out is not None:
            cost = (tin * a.price_in + tout * a.price_out) / 1e6
            print(f"Chat model cost: ${cost:.4f} for {len(cms)} calls ({tin} in, {tout} out tokens)")
        else:
            print(f"Chat model tokens: {tin} in, {tout} out (pass --price-in/--price-out for cost)")
    print(f"Every answer is in {a.out}.")


if __name__ == "__main__":
    main()
