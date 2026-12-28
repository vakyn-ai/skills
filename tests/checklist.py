"""Pre-send checklist for VAKYN requests, as code.

Mirrors the checklist the skills teach (skills/vakyn-get-started/references/checklist.md). Used by the
repo's tests only; the plugin itself ships no scripts.
"""

import datetime
import json
import math
import re

EXTRACT_TYPES = {"span", "number", "integer", "datetime", "duration", "list"}
TYPES = {"noul", "choice", "score", "estimate"} | EXTRACT_TYPES
# Fields each type takes besides type and instructions.
FIELDS = {"noul": {"criteria"}, "choice": {"criteria"}, "score": {"criteria"},
          "estimate": {"unit", "min", "max", "from"},
          "span": set(), "duration": set(),
          "number": {"minimum", "maximum"}, "integer": {"minimum", "maximum"},
          "datetime": {"format"},
          "list": {"item_type", "format", "minimum", "maximum"}}
ESTIMATE_LARGEST = {"days": 3650, "hours": 87_600, "date": 3650}
ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
ESCAPE_WORDS = ("none", "other", "unknown", "unclear", "not_enough", "ask_user", "needs_", "no_match", "no_good", "cannot", "not_in_", "neither", "not_")
POSITIONAL_RE = re.compile(r"\b(option|item|candidate|choice)\s+\d+\b|\bthe (first|second|third|last) (option|item|one)\b", re.I)
# Rough token estimate: ~4 characters per token for English (matches api.md and checklist.md).
CHARS_PER_TOKEN = 4.0
MAX_STATE_PLUS_QUESTION = 32_768
MAX_TOTAL = 65_536
MAX_OPTIONS = 255
MAX_SCORE_LEVELS = 10
MAX_TEXTS = 128
MAX_PAIRS = 1024
MAX_RANK_ITEMS = 1024
TASK_ENDPOINTS = {"/v1/classify", "/v1/match", "/v1/rank", "/v1/extract", "/v1/compress"}
SCHEMA_UNSUPPORTED = ("oneOf", "anyOf", "allOf", "not", "pattern", "$ref", "patternProperties", "if")
DATE_FORMATS = {"date", "date-time", "time"}


NUMBER_RE = re.compile(r"\s*\d+(\.\d+)?\s*")


def described(v):
    """True when v says something in words: a non-blank string, or an object or list that holds one.

    The server renders objects as `key: value` lines and lists as `- item` lines, so structured
    instructions, option descriptions and score levels are fine as long as they are not empty.
    """
    if isinstance(v, str):
        return bool(v.strip())
    if isinstance(v, dict):
        return any(described(x) for x in v.values())
    if isinstance(v, list):
        return any(described(x) for x in v)
    return False


def bare_number(v):
    """A level written as a number ("3" or 3) gives the model nothing to compare against."""
    if isinstance(v, bool):
        return False
    return isinstance(v, (int, float)) or (isinstance(v, str) and NUMBER_RE.fullmatch(v) is not None)


def text_of(v):
    """All the words in a string, object or list, for the wording checks."""
    if isinstance(v, str):
        return v
    if isinstance(v, dict):
        return "\n".join(f"{k}: {text_of(x)}" for k, x in v.items())
    if isinstance(v, list):
        return "\n".join(text_of(x) for x in v)
    return "" if v is None else str(v)


def tokens(obj):
    text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)
    return int(len(text) / CHARS_PER_TOKEN) + 1


def _is_finite_number(v):
    return not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v)


def _check_model(req, errors):
    # model is optional: left out, vakyn-latest answers.
    if "model" in req and (not isinstance(req["model"], str) or not req["model"]):
        errors.append("model, when given, must be a non-empty string")


def _check_evidence(req, errors):
    ev = req.get("evidence", False)
    if not isinstance(ev, bool) and not (isinstance(ev, int) and 1 <= ev <= 20):
        errors.append("evidence must be true, false or a number of sentences from 1 to 20")


def _check_items(items, side, errors):
    if not isinstance(items, list) or not items:
        errors.append(f"{side} must be a non-empty array of items")
        return False
    seen = set()
    ok = True
    for i, item in enumerate(items):
        where = f"{side}[{i}]"
        if not isinstance(item, dict):
            errors.append(f"{where}: must be an object")
            ok = False
            continue
        extra = set(item) - {"id", "text", "fields"}
        if extra:
            errors.append(f"{where}: unknown fields {sorted(extra)}")
            ok = False
        iid = item.get("id")
        if isinstance(iid, bool) or not isinstance(iid, (str, int)):
            errors.append(f"{where}: id must be a string or integer")
            ok = False
        else:
            key = str(iid)
            if key in seen:
                errors.append(f"{side} ids must be unique; {key!r} appears more than once")
                ok = False
            seen.add(key)
        has_text = item.get("text") is not None
        has_fields = item.get("fields") is not None
        if has_text == has_fields:
            errors.append(f"{where}: provide either text or fields (not both or neither)")
            ok = False
        elif has_fields and not isinstance(item["fields"], dict):
            errors.append(f"{where}: fields must be an object")
            ok = False
    return ok


def _check_schema_field(name, spec, depth, errors, warnings):
    """Mirror vakyn_server/extract.py:_field. Returns list of emitted question types."""
    if not isinstance(spec, dict):
        errors.append(f"schema.{name}: field spec must be an object")
        return []
    bad = [k for k in SCHEMA_UNSUPPORTED if k in spec]
    if bad:
        errors.append(f"schema.{name}: {bad[0]} is not supported")
        return []
    if not described(spec.get("description")):
        warnings.append(f"schema.{name}: add a description so the model knows what to read")
    t = spec.get("type")
    if "enum" in spec:
        enum = spec["enum"]
        if not isinstance(enum, list) or not (1 <= len(enum) <= MAX_OPTIONS):
            errors.append(f"schema.{name}: enum must be a list of 1 to {MAX_OPTIONS} values")
            return []
        return ["choice"]
    if t == "boolean":
        return ["noul"]
    if t == "integer":
        lo, hi = spec.get("minimum"), spec.get("maximum")
        if lo is not None and hi is not None and _is_finite_number(lo) and _is_finite_number(hi) and 2 <= hi - lo + 1 <= MAX_SCORE_LEVELS:
            return ["score"]
        return ["integer"]
    if t == "number":
        return ["number"]
    if t == "string":
        fmt = spec.get("format")
        if fmt in DATE_FORMATS:
            return ["datetime"]
        if fmt == "duration":
            return ["duration"]
        return ["span"]
    if t == "array":
        items = spec.get("items") or {}
        if not isinstance(items, dict):
            errors.append(f"schema.{name}: items must be an object")
            return []
        if items.get("type") == "object":
            errors.append(f"schema.{name}: arrays of objects (rows) are not supported")
            return []
        if not items:
            return ["list"]
        # Do not emit a missing-description warning for array item schemas.
        sub_warnings = []
        sub = _check_schema_field(name, items, depth + 1, errors, sub_warnings)
        if len(sub) != 1 or sub[0] not in (EXTRACT_TYPES - {"list"}):
            if sub:
                errors.append(f"schema.{name}: list items must be strings, numbers, integers or dates")
            return []
        return ["list"]
    if t == "object":
        if depth >= 1:
            errors.append(f"schema.{name}: objects nest one level at most")
            return []
        props = spec.get("properties") or {}
        if not isinstance(props, dict):
            errors.append(f"schema.{name}: properties must be an object")
            return []
        emitted = []
        for k, v in props.items():
            emitted.extend(_check_schema_field(f"{name}.{k}", v, depth + 1, errors, warnings))
        return emitted
    errors.append(f"schema.{name}: type {t!r} is not supported")
    return []


def _check_schema(schema, errors, warnings):
    if not isinstance(schema, dict) or schema.get("type") != "object" or not isinstance(schema.get("properties"), dict):
        errors.append("schema must be an object with properties")
        return
    emitted = []
    for k, v in schema["properties"].items():
        emitted.extend(_check_schema_field(k, v, 0, errors, warnings))
    if not emitted and not errors:
        errors.append("the schema has no fields")


def check_task(endpoint, req):
    """Return (errors, warnings) for one task-endpoint request body."""
    errors, warnings = [], []
    if endpoint not in TASK_ENDPOINTS:
        return [f"unknown endpoint: {endpoint}"], warnings
    if not isinstance(req, dict):
        return ["request is not a JSON object"], warnings
    _check_model(req, errors)

    if endpoint == "/v1/classify":
        extra = set(req) - {"model", "text", "texts", "labels", "multi_label", "none_label", "instructions"}
        if extra:
            errors.append(f"unknown top-level fields: {sorted(extra)}")
        has_text = req.get("text") is not None
        has_texts = req.get("texts") is not None
        if has_text == has_texts:
            errors.append("send either text or texts (not both or neither)")
        if has_texts:
            texts = req["texts"]
            if not isinstance(texts, list) or not texts:
                errors.append("texts must be a non-empty array")
            elif len(texts) > MAX_TEXTS:
                errors.append(f"texts must have at most {MAX_TEXTS} items, has {len(texts)}")
        multi_label = req.get("multi_label", False)
        none_label = req.get("none_label", False)
        if not isinstance(multi_label, bool):
            errors.append("multi_label must be a boolean")
            multi_label = False
        if not isinstance(none_label, bool):
            errors.append("none_label must be a boolean")
            none_label = False
        if none_label and multi_label:
            errors.append("none_label cannot be combined with multi_label")
        labels = req.get("labels")
        if not isinstance(labels, list) or not labels:
            errors.append("labels must be a non-empty array")
        else:
            names = []
            for i, lab in enumerate(labels):
                if not isinstance(lab, dict):
                    errors.append(f"labels[{i}]: must be an object")
                    continue
                extra_l = set(lab) - {"name", "rubric"}
                if extra_l:
                    errors.append(f"labels[{i}]: unknown fields {sorted(extra_l)}")
                name = lab.get("name")
                if not isinstance(name, str) or not name:
                    errors.append(f"labels[{i}]: name must be a non-empty string")
                    continue
                names.append(name)
                if not described(lab.get("rubric")):
                    warnings.append(f"labels[{i}] ({name}): add a rubric describing what belongs in this label")
            if len(set(names)) != len(names):
                errors.append("label names must be unique")
            if none_label and "none" in names:
                errors.append('"none" is the escape label when none_label is true; rename that label')
            if len(names) + (1 if none_label else 0) > MAX_OPTIONS:
                cap = MAX_OPTIONS - 1 if none_label else MAX_OPTIONS
                errors.append(f"labels must have at most {cap} entries{' (with none_label)' if none_label else ''}")
        return errors, warnings

    if endpoint == "/v1/match":
        extra = set(req) - {"model", "left", "right", "instructions", "amount", "tolerance", "floor"}
        if extra:
            errors.append(f"unknown top-level fields: {sorted(extra)}")
        left_ok = _check_items(req.get("left"), "left", errors)
        right_ok = _check_items(req.get("right"), "right", errors)
        if left_ok and right_ok:
            n_pairs = len(req["left"]) * len(req["right"])
            if n_pairs > MAX_PAIRS:
                errors.append(f"left x right is {n_pairs} pairs; must be at most {MAX_PAIRS}")
        if "tolerance" in req and (not _is_finite_number(req["tolerance"]) or req["tolerance"] < 0):
            errors.append("tolerance must be a finite number >= 0")
        if "floor" in req and (not _is_finite_number(req["floor"]) or not (0 <= req["floor"] <= 1)):
            errors.append("floor must be a finite number between 0 and 1")
        amount = req.get("amount")
        if amount is not None:
            if not isinstance(amount, str):
                errors.append("amount must be a field name string")
            else:
                for side in ("left", "right"):
                    items = req.get(side)
                    if not isinstance(items, list):
                        continue
                    for i, it in enumerate(items):
                        if not isinstance(it, dict):
                            continue
                        val = (it.get("fields") or {}).get(amount) if isinstance(it.get("fields"), dict) else None
                        if not _is_finite_number(val):
                            errors.append(f"{side}[{i}]: needs a finite number in fields.{amount}")
        return errors, warnings

    if endpoint == "/v1/rank":
        extra = set(req) - {"model", "instructions", "items", "k", "state", "levels"}
        if extra:
            errors.append(f"unknown top-level fields: {sorted(extra)}")
        if not described(req.get("instructions")):
            errors.append("instructions must be a non-empty string, object or list")
        items_ok = _check_items(req.get("items"), "items", errors)
        k = req.get("k")
        if k is not None and (isinstance(k, bool) or not isinstance(k, int) or k < 1):
            errors.append("k must be an integer >= 1")
            k = None
        levels = req.get("levels")
        if levels is not None:
            if not isinstance(levels, list):
                errors.append("levels must be an array")
            else:
                if len(levels) < 2 or len(levels) > MAX_SCORE_LEVELS:
                    errors.append(f"levels must have 2 to {MAX_SCORE_LEVELS} items")
                for i, v in enumerate(levels):
                    if bare_number(v) or not described(v):
                        warnings.append(f"levels[{i}]: describe every level in words")
            if k is not None:
                errors.append("levels cannot be combined with k")
        if items_ok:
            n_items = len(req["items"])
            if k is not None and n_items > MAX_OPTIONS:
                errors.append(f"with k, items must have at most {MAX_OPTIONS} entries, has {n_items}")
            elif k is None and n_items > MAX_RANK_ITEMS:
                errors.append(f"items must have at most {MAX_RANK_ITEMS} entries, has {n_items}")
            state_tok = tokens(req.get("state") if req.get("state") is not None else "")
            if k is not None:
                total_tok = state_tok + tokens(req.get("instructions", "")) + tokens(req["items"])
                if total_tok > MAX_STATE_PLUS_QUESTION:
                    errors.append(f"rank with k (~{total_tok} tokens) > {MAX_STATE_PLUS_QUESTION}")
            else:
                longest = max(tokens(it) for it in req["items"]) + tokens(req.get("instructions", ""))
                if state_tok + longest > MAX_STATE_PLUS_QUESTION:
                    errors.append(f"state plus longest item ~{state_tok + longest} tokens > {MAX_STATE_PLUS_QUESTION}")
                total_tok = state_tok + tokens(req["items"]) + len(req["items"]) * tokens(req.get("instructions", ""))
                if total_tok > MAX_TOTAL:
                    errors.append(f"rank total ~{total_tok} tokens > {MAX_TOTAL}")
        return errors, warnings

    if endpoint == "/v1/extract":
        extra = set(req) - {"model", "document", "schema", "evidence"}
        if extra:
            errors.append(f"unknown top-level fields: {sorted(extra)}")
        _check_evidence(req, errors)
        if "document" not in req or req["document"] is None:
            errors.append("document is required and cannot be null")
        elif not isinstance(req["document"], (str, dict, list)):
            errors.append("document must be a string, object or array")
        _check_schema(req.get("schema"), errors, warnings)
        return errors, warnings

    # /v1/compress
    extra = set(req) - {"model", "document", "query", "keep", "context"}
    if extra:
        errors.append(f"unknown top-level fields: {sorted(extra)}")
    if "document" not in req or req["document"] is None:
        errors.append("document is required and cannot be null")
    elif not isinstance(req["document"], (str, dict, list)):
        errors.append("document must be a string, object or array")
    if not described(req.get("query")):
        errors.append("query must be a non-empty string, object or list")
    if "keep" in req and (not _is_finite_number(req["keep"]) or req["keep"] <= 0):
        errors.append("keep must be a finite number > 0")
    if "context" in req and (isinstance(req["context"], bool) or not isinstance(req["context"], int) or not (0 <= req["context"] <= 5)):
        errors.append("context must be an integer from 0 to 5")
    if req.get("document") is not None and req.get("query") is not None:
        total_tok = tokens(req["document"]) + tokens(req["query"])
        if total_tok > MAX_STATE_PLUS_QUESTION:
            errors.append(f"document plus query ~{total_tok} tokens > {MAX_STATE_PLUS_QUESTION}")
    return errors, warnings


def check(req, endpoint="/v1/systemone"):
    """Return (errors, warnings) for one request body."""
    if endpoint != "/v1/systemone":
        return check_task(endpoint, req)
    errors, warnings = [], []
    if not isinstance(req, dict):
        return ["request is not a JSON object"], warnings
    extra = set(req) - {"model", "state", "questions", "evidence"}
    if extra:
        errors.append(f"unknown top-level fields: {sorted(extra)}")
    _check_model(req, errors)
    if "state" not in req or req["state"] is None:
        errors.append("state is required and cannot be null")
    elif not isinstance(req["state"], (str, dict, list)):
        errors.append("state must be a string, object or array")
    _check_evidence(req, errors)
    qs = req.get("questions")
    if not isinstance(qs, dict) or not qs:
        errors.append("questions must be a non-empty object")
        return errors, warnings

    state_tokens = tokens(req.get("state", ""))
    longest = 0
    for qid, q in qs.items():
        where = f"questions.{qid}"
        if not ID_RE.match(qid):
            warnings.append(f"{where}: use a snake_case name, so answers are read by name")
        if not isinstance(q, dict):
            errors.append(f"{where}: must be an object")
            continue
        t = q.get("type")
        if t not in TYPES:
            errors.append(f"{where}: type must be one of {', '.join(sorted(TYPES))}")
            continue
        extra = set(q) - {"type", "instructions"} - FIELDS[t]
        if extra:
            errors.append(f"{where}: unknown fields {sorted(extra)}")
        if t == "estimate":
            unit = q.get("unit")
            if not isinstance(unit, str) or not (1 <= len(unit) <= 40):
                errors.append(f"{where}: estimate requires unit (non-empty string, up to 40 chars)")
                unit = None
            if unit == "date":
                start = q.get("from")
                try:
                    datetime.date.fromisoformat(start if isinstance(start, str) else "")
                except ValueError:
                    errors.append(f"{where}: an estimate with unit date needs from as YYYY-MM-DD")
            lo, hi = q.get("min"), q.get("max")
            bad_bound = False
            for bname, bval in (("min", lo), ("max", hi)):
                if bval is not None:
                    if isinstance(bval, bool) or not isinstance(bval, (int, float)) or not math.isfinite(bval):
                        errors.append(f"{where}: estimate {bname} must be a finite number")
                        bad_bound = True
            if not bad_bound and unit is not None:
                eff_lo = 0 if lo is None else lo
                eff_hi = ESTIMATE_LARGEST.get(unit, 10_000_000) if hi is None else hi
                if eff_hi <= eff_lo:
                    errors.append(f"{where}: an estimate's max must be above its min")
        if "item_type" in q and q["item_type"] is not None and q["item_type"] not in EXTRACT_TYPES - {"list"}:
            errors.append(f"{where}: item_type must be span, number, integer, datetime or duration")
        raw = q.get("instructions")
        if not described(raw):
            errors.append(f"{where}: instructions must be a non-empty string, object or list")
        ins = text_of(raw)
        if POSITIONAL_RE.search(ins):
            warnings.append(f"{where}: refers to options by position; name them instead")
        c = q.get("criteria")
        if t == "choice":
            if not isinstance(c, dict):
                errors.append(f"{where}: choice needs criteria as an object of options")
            else:
                if len(c) < 1 or len(c) > 255:
                    errors.append(f"{where}: choice needs 1 to 255 options, has {len(c)}")
                elif len(c) == 1:
                    warnings.append(f"{where}: choice has only 1 option; use at least 2")
                for k, v in c.items():
                    if not described(v):
                        errors.append(f"{where}.criteria.{k}: give every option a description (text, object or list)")
                if not any(any(w in k.lower() for w in ESCAPE_WORDS) for k in c):
                    warnings.append(f"{where}: no escape option (none / other / not enough evidence)")
        elif t == "score":
            if not isinstance(c, list):
                errors.append(f"{where}: score needs criteria as an ordered list, lowest first")
            else:
                if len(c) < 1 or len(c) > 10:
                    errors.append(f"{where}: score needs 1 to 10 levels, has {len(c)}")
                elif len(c) == 1:
                    warnings.append(f"{where}: score has only 1 level; use at least 2")
                for i, v in enumerate(c):
                    if bare_number(v):
                        errors.append(f"{where}.criteria[{i}]: a bare number is not a level; describe it")
                    elif not described(v):
                        errors.append(f"{where}.criteria[{i}]: describe every level in words")
        elif t == "noul":
            if c is not None:
                if not isinstance(c, dict) or not set(c) <= {"true", "false"} or not c:
                    errors.append(f"{where}: noul criteria may only have the keys true and false")
            # Only plain-string questions: structured instructions list includes and contrasts with "and".
            if isinstance(raw, str) and re.search(r"\b(and|or)\b", ins) and ins.count("?") <= 1 and len(ins) < 160:
                warnings.append(f"{where}: noul may hold two propositions (and/or); ask one thing")
        longest = max(longest, tokens(q))

    if state_tokens + longest > MAX_STATE_PLUS_QUESTION:
        errors.append(f"state plus longest question ~{state_tokens + longest} tokens > {MAX_STATE_PLUS_QUESTION}")
    if state_tokens + tokens(qs) > MAX_TOTAL:
        errors.append(f"state plus all questions ~{state_tokens + tokens(qs)} tokens > {MAX_TOTAL}")
    return errors, warnings
