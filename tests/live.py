"""Send every example request to a running VAKYN server and check the answers.

Usage: VAKYN_API_KEY=vk_... python3 tests/live.py
Base URL from VAKYN_BASE_URL, default VAKYN Cloud (https://api.vakyn.com): it spends real balance.
The example requests leave `model` out (vakyn-latest answers); set VAKYN_MODEL (e.g. vakyn-2) to add
it to every request without one.
Exits 0 and prints SKIP when no server answers, so it is safe in CI without a server.
"""

import json
import os
import pathlib
import sys
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
BASE = os.environ.get("VAKYN_BASE_URL", "https://api.vakyn.com").rstrip("/")
KEY = os.environ.get("VAKYN_API_KEY", "")
MODEL = os.environ.get("VAKYN_MODEL", "")


def detect_endpoint(body):
    """Return the VAKYN endpoint path for a JSON request body, or None if not a known request."""
    if not isinstance(body, dict):
        return None
    if "questions" in body:
        return "/v1/systemone"
    if "labels" in body and ("text" in body or "texts" in body):
        return "/v1/classify"
    if "left" in body and "right" in body:
        return "/v1/match"
    if "items" in body and "instructions" in body:
        return "/v1/rank"
    if "document" in body and "schema" in body:
        return "/v1/extract"
    if "document" in body and "query" in body:
        return "/v1/compress"
    return None


def post(body, endpoint="/v1/systemone"):
    if MODEL and "model" not in body:
        body = {"model": MODEL, **body}
    req = urllib.request.Request(
        f"{BASE}{endpoint}",
        data=json.dumps(body).encode(),
        headers={"content-type": "application/json", "authorization": f"Bearer {KEY}"},
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


EXTRACT_TYPES = {"span", "number", "integer", "datetime", "duration", "list"}


def citation_problem(c):
    if c is None:
        return None
    if not (isinstance(c, dict) and isinstance(c.get("text"), str)
            and isinstance(c.get("start"), int) and isinstance(c.get("end"), int) and 0 <= c["start"] <= c["end"]):
        return f"citation is not {{start, end, text}}: {c!r}"
    return None


def evidence_problem(a, want):
    if not want:
        return None
    ev = a.get("evidence")
    if not isinstance(ev, list):
        return "evidence was asked for but is missing"
    limit = 3 if want is True else want
    if len(ev) > limit:
        return f"{len(ev)} evidence sentences, asked for at most {limit}"
    for e in ev:
        if citation_problem(e) or not 0 <= e.get("score", -1) <= 1:
            return f"evidence entry is not {{start, end, text, score}}: {e!r}"
    return None


def extract_problem(q, a):
    if q["type"] == "list":  # value is the array; each item carries its own confidence and citation
        if not isinstance(a.get("value"), list) or not isinstance(a.get("items"), list):
            return "list answer without a value array and items"
        for item in a["items"]:
            item_q = {"type": q.get("item_type", "span"), **{k: q[k] for k in ("minimum", "maximum") if k in q}}
            p = extract_problem(item_q, {"type": item_q["type"], **item})
            if p:
                return f"list item: {p}"
        return None
    if not isinstance(a.get("confidence"), (int, float)) or not 0 <= a["confidence"] <= 1:
        return "confidence not between 0 and 1"
    if "value" not in a or "citation" not in a:
        return "extract answer without value or citation"
    if a["value"] is None:
        return citation_problem(a["citation"])  # no value: the citation may be null or kept
    if a["citation"] is None:
        return "a value with no citation"
    item_type, v = q["type"], a["value"]
    if item_type in ("number", "integer") and not (isinstance(v, (int, float)) and not isinstance(v, bool)):
        return f"{item_type} value {v!r} is not a number"
    if item_type == "integer" and v != int(v):
        return f"integer value {v!r} has a fraction"
    if item_type in ("number", "integer") and not q.get("minimum", v) <= v <= q.get("maximum", v):
        return f"value {v!r} outside minimum/maximum"
    if item_type in ("span", "datetime", "duration") and not isinstance(v, str):
        return f"{item_type} value {v!r} is not text"
    return citation_problem(a["citation"])


def estimate_problem(q, a):
    try:
        if q.get("unit") == "date":
            ok = a["low"] <= a["value"] <= a["high"]  # ISO dates compare as text
        else:
            ok = all(isinstance(a[k], (int, float)) for k in ("value", "low", "high")) and a["low"] <= a["value"] <= a["high"]
            lo = a["low"] if q.get("min") is None else q["min"]
            hi = a["high"] if q.get("max") is None else q["max"]
            ok = ok and lo <= a["low"] and a["high"] <= hi
    except (KeyError, TypeError):
        return "estimate answer without value, low and high"
    if not ok:
        return f"estimate not low <= value <= high within min/max: {a.get('low')}, {a.get('value')}, {a.get('high')}"
    if a.get("unit") != q.get("unit"):
        return f"unit {a.get('unit')!r}, asked for {q.get('unit')!r}"
    ranges = a.get("ranges")
    if not ranges or not all(0 <= r.get("probability", -1) <= 1 for r in ranges):
        return "estimate ranges missing or not probabilities"
    return None


def answer_ok(q, a, evidence=None):
    if a.get("type") != q["type"]:
        return "wrong answer type"
    if q["type"] == "noul":
        p = None if 0 <= a.get("noul", -1) <= 1 else "noul not a probability"
    elif q["type"] == "choice":
        if a.get("choice") not in q["criteria"]:
            return f"choice {a.get('choice')!r} is not an offered option"
        p = "probabilities name options that were not offered" if set(a.get("probabilities", {})) - set(q["criteria"]) else None
    elif q["type"] == "score":
        p = None if 0 <= a.get("score", -1) <= len(q["criteria"]) - 1 else "score out of range"
    elif q["type"] in EXTRACT_TYPES:
        p = extract_problem(q, a)
    elif q["type"] == "estimate":
        p = estimate_problem(q, a)
    else:
        return f"unknown question type {q['type']!r}"
    return p or evidence_problem(a, evidence)


def task_response_ok(endpoint, body, res):
    """Validate a task-endpoint response dict; returns a problem string or None."""
    if not isinstance(res, dict):
        return "response is not a JSON object"
    if endpoint == "/v1/classify":
        if "texts" in body:
            results = res.get("results")
            if not isinstance(results, list) or len(results) != len(body["texts"]):
                return "classify batch response missing matching results list"
            for r in results:
                if "top_label" not in r or not isinstance(r.get("scores"), dict):
                    return f"classify result missing top_label/scores: {r!r}"
            return None
        if "top_label" not in res or not isinstance(res.get("scores"), dict):
            return "classify response missing top_label/scores"
        return None
    if endpoint == "/v1/match":
        if not isinstance(res.get("groups"), list) or not isinstance(res.get("unmatched"), dict):
            return "match response missing groups/unmatched"
        return None
    if endpoint == "/v1/rank":
        ranking = res.get("ranking")
        if not isinstance(ranking, list):
            return "rank response missing ranking list"
        if body.get("k") is not None:
            for item in ranking:
                if "id" not in item or not isinstance(item.get("probability"), (int, float)):
                    return f"rank-k item missing id/probability: {item!r}"
        else:
            for item in ranking:
                if "id" not in item or not isinstance(item.get("score"), (int, float)) or not isinstance(item.get("probabilities"), dict):
                    return f"rank item missing id/score/probabilities: {item!r}"
        return None
    if endpoint == "/v1/extract":
        if not isinstance(res.get("data"), dict) or not isinstance(res.get("fields"), dict):
            return "extract response missing data/fields"
        return None
    if endpoint == "/v1/compress":
        if not isinstance(res.get("compressed"), str) or not isinstance(res.get("kept"), list) or not isinstance(res.get("tokens"), dict):
            return "compress response missing compressed/kept/tokens"
        return None
    return f"unknown task endpoint {endpoint!r}"


def main():
    try:
        urllib.request.urlopen(f"{BASE}/v1/models", timeout=5)
    except urllib.error.HTTPError:
        pass  # 401 still means a server is there
    except (urllib.error.URLError, OSError):
        print(f"SKIP: no server at {BASE}")
        return 0
    if not KEY:
        print("FAIL: set VAKYN_API_KEY")
        return 1

    files = sorted({*ROOT.glob("skills/**/*.request.json"), *ROOT.glob("skills/**/*.extract.json")})
    failed = 0
    for f in files:
        rel = f.relative_to(ROOT)
        body = json.loads(f.read_text())
        endpoint = detect_endpoint(body) or "/v1/systemone"
        try:
            res = post(body, endpoint=endpoint)
        except urllib.error.HTTPError as e:
            print(f"FAIL {rel}: HTTP {e.code} {e.read()[:200]!r}")
            failed += 1
            continue
        problems = []
        if endpoint == "/v1/systemone":
            for qid, q in body["questions"].items():
                a = res.get("answers", {}).get(qid)
                p = "missing answer" if a is None else answer_ok(q, a, body.get("evidence"))
                if p:
                    problems.append(f"{qid}: {p}")
        else:
            p = task_response_ok(endpoint, body, res)
            if p:
                problems.append(p)
        if problems:
            failed += 1
            print(f"FAIL {rel}: " + "; ".join(problems))
        else:
            if endpoint == "/v1/systemone":
                short = {k: next((v[f] for f in ("choice", "noul", "score", "value") if f in v), None)
                         for k, v in res["answers"].items()}
            else:
                short = endpoint
            print(f"ok   {rel} {short}")
    print(f"{len(files) - failed}/{len(files)} example requests answered")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
