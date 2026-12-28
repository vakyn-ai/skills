"""VAKYN v2 in the skills, checked against the server's own request models and parsers, and real responses.

Free and offline. Two parts:
- Guards (always run): retired model names, token limits, referenced files, no "VAKYN can't read values".
- Contract (local only): needs the server source (VAKYN_SERVER_DIR, default ../server) and the website's
  recorded responses (VAKYN_DOCS_EXAMPLES, default ../website/content/docs-examples.json). Both are private,
  so these tests skip on CI. Nothing is imported from them into the skills; they are read, never changed.
"""

import json
import os
import pathlib
import re
import subprocess
import sys
import typing
import unittest

from checklist import check, check_task

ROOT = pathlib.Path(__file__).resolve().parent.parent
API_MD = ROOT / "skills" / "vakyn-get-started" / "references" / "api.md"
SERVER = pathlib.Path(os.environ.get("VAKYN_SERVER_DIR", ROOT.parent / "server"))
DOCS_EXAMPLES = pathlib.Path(os.environ.get("VAKYN_DOCS_EXAMPLES",
                                            ROOT.parent / "website" / "content" / "docs-examples.json"))
HAVE_SERVER = (SERVER / "vakyn_server" / "contract.py").exists()
try:
    import pydantic  # noqa: F401
    HAVE_PYDANTIC = True
except ImportError:
    HAVE_PYDANTIC = False
HAVE_RECORDED = DOCS_EXAMPLES.exists()

QUESTION_TYPES = {"noul", "choice", "score", "span", "number", "integer", "datetime", "duration", "list", "estimate"}


def tracked_text_files():
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    if not out:  # not a git checkout (a copy): every file
        out = [str(p.relative_to(ROOT)) for p in ROOT.rglob("*") if p.is_file() and ".git" not in p.parts]
    for name in out:
        p = ROOT / name
        if p.suffix in {".png", ".jpg", ".gif", ".ico", ".pdf"} or not p.is_file():
            continue
        try:
            yield p, p.read_text()
        except UnicodeDecodeError:
            continue


def public_md():
    return [ROOT / "README.md", *sorted(ROOT.glob("skills/**/*.md"))]


def section(md: str, heading: str) -> str:
    """The text under '## heading' up to the next '## '."""
    m = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", md, re.S | re.M)
    if not m:
        raise AssertionError(f"api.md has no section '## {heading}'")
    return m.group(1)


def table_rows(text: str) -> list[list[str]]:
    rows = [[c.strip() for c in line.strip().strip("|").split("|")]
            for line in text.splitlines() if line.startswith("|")]
    return [r for r in rows if not set("".join(r)) <= set("-: ")][1:]  # drop the header and the rule


def ticked(cell: str) -> list[str]:
    return re.findall(r"`([^`]+)`", cell)


def json_blocks(md: str):
    """Every ```json block as a Python value; fragments ("a": {...}, "b": {...}) are wrapped in braces."""
    for block in re.findall(r"```json\n(.*?)```", md, re.S):
        for text in (block, "{" + block.strip().rstrip(",") + "}"):
            try:
                yield json.loads(text.replace('"…"', "null").replace("…", ""))
                break
            except json.JSONDecodeError:
                continue


def keys_in(value, out=None) -> set:
    out = set() if out is None else out
    if isinstance(value, dict):
        for k, v in value.items():
            out.add(k)
            keys_in(v, out)
    elif isinstance(value, list):
        for v in value:
            keys_in(v, out)
    return out


# ---------------------------------------------------------------- guards (always run)

RETIRED = re.compile(r"(?i)\bvakyn-" + r"(fa" + r"st|ma" + r"x)\b")  # split so this file does not match itself


class Guards(unittest.TestCase):
    def test_no_retired_model_names_in_any_tracked_file(self):
        for path, text in tracked_text_files():
            for m in RETIRED.finditer(text):
                line = text.count("\n", 0, m.start()) + 1
                self.fail(f"{path.relative_to(ROOT)}:{line}: '{m.group(0)}': one model, vakyn-2 (vakyn-latest)")

    def test_token_limits_are_the_documented_ones(self):
        # Any number that looks like a context limit must be one of the two real ones.
        near_limit = re.compile(r"\b(?:16|24|32|48|64|65|96|128|131|256),\d{3}\b|\b(?:8|16|32|64|128|256)[kK]\b")
        allowed = {"32,768", "65,536", "24,000"}  # 24,000: cascade's source budget, under the 32,768 limit
        for f in public_md():
            text = f.read_text()
            for m in near_limit.finditer(text):
                line = text.count("\n", 0, m.start()) + 1
                with self.subTest(file=str(f.relative_to(ROOT)), line=line):
                    self.assertIn(m.group(0), allowed, "token limits are 32,768 (state + longest question) "
                                                       "and 65,536 (state + all questions)")
        limits = section(API_MD.read_text(), "Limits")
        self.assertRegex(limits, r"State plus the longest question \| 32,768 tokens")
        self.assertRegex(limits, r"State plus all questions \| 65,536 tokens")

    def test_referenced_files_exist(self):
        # Paths written in backticks (`examples/x.py`, `references/y.md`) resolve from the file or its skill.
        path_re = re.compile(r"`((?:\.\./)*(?:examples|references|tests|evals)/[\w./-]+\.[a-z]{1,5})`")
        for f in public_md():
            rel = f.relative_to(ROOT).parts
            skill_dir = ROOT / "skills" / rel[1] if rel[0] == "skills" else ROOT
            for target in path_re.findall(f.read_text()):
                with self.subTest(file=str(f.relative_to(ROOT)), path=target):
                    self.assertTrue(any((base / target).exists() for base in (f.parent, skill_dir, ROOT)),
                                    "referenced file does not exist")

    def test_no_text_says_vakyn_cannot_read_values(self):
        # v2 reads names, numbers, dates, durations and lists out of a document, with citations.
        wrong = [
            r"(?i)\b(taken|copied|read) (from|out of) the text\b[^\n]{0,40}\bnot VAKYN\b",
            r"(?i)\b(numbers?|amounts?|dates?|IDs?)\b[^\n|]{0,60}\|\s*\**not VAKYN",
            r"(?i)\bVAKYN (can't|cannot|can not|does not|doesn't|won't|never) (read|extract|pull|copy|return)s?\b"
            r"[^\n]{0,40}\b(values?|numbers?|dates?|amounts?|text)\b",
            r"(?i)\bnumbers, dates and IDs\s*→\s*keep",
            r"(?i)extract by choosing",
        ]
        for f in public_md():
            text = f.read_text()
            for pattern in wrong:
                for m in re.finditer(pattern, text):
                    line = text.count("\n", 0, m.start()) + 1
                    self.fail(f"{f.relative_to(ROOT)}:{line}: '{m.group(0)}': VAKYN v2 reads values (extract)")

    def test_v2_functions_are_documented(self):
        api = API_MD.read_text()
        for heading in ("Extract", "Estimate", "Evidence", "Task endpoints", "Limits"):
            section(api, heading)
        tasks = section(api, "Task endpoints")
        for endpoint in ("/v1/classify", "/v1/match", "/v1/rank", "/v1/extract", "/v1/compress"):
            self.assertIn(f"`{endpoint}`", tasks)


# ---------------------------------------------------------------- contract (local, against the server)

@unittest.skipUnless(HAVE_SERVER and HAVE_PYDANTIC, f"server source or pydantic not available ({SERVER})")
class ServerContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(SERVER))
        try:
            import tokenizers  # noqa: F401  (the server's tokenizer; only its request models are used here)
        except ImportError:
            import types
            sys.modules["tokenizers"] = types.SimpleNamespace(Tokenizer=object)
        from pydantic import TypeAdapter, ValidationError
        from vakyn_server import contract, encoding, extract, tasks, v2
        cls.contract, cls.encoding, cls.extract, cls.tasks, cls.v2 = contract, encoding, extract, tasks, v2
        cls.ValidationError = ValidationError
        cls.question = TypeAdapter(contract.Question)
        cls.api = API_MD.read_text()

    def accepts(self, model, body) -> bool:
        try:
            model.model_validate(body)
            return True
        except (self.ValidationError, ValueError):
            return False

    # -- request bodies the skills ship

    def test_example_requests_parse_on_the_server(self):
        files = sorted(ROOT.glob("skills/**/*.request.json"))
        self.assertGreater(len(files), 20)
        for f in files:
            with self.subTest(file=str(f.relative_to(ROOT))):
                self.v2.SystemOneV2Request.model_validate(json.loads(f.read_text()))

    def test_extract_bodies_parse_on_the_server(self):
        files = sorted(ROOT.glob("skills/**/*.extract.json"))
        self.assertTrue(files)
        for f in files:
            with self.subTest(file=str(f.relative_to(ROOT))):
                self.v2.ExtractRequest.model_validate(json.loads(f.read_text()))

    def test_questions_written_in_the_docs_parse_on_the_server(self):
        # Every question object in a ```json block (has "type" and "instructions") is a valid question.
        seen = 0
        for f in public_md():
            for value in json_blocks(f.read_text()):
                stack = [value]
                while stack:
                    v = stack.pop()
                    if isinstance(v, dict):
                        if v.get("type") in QUESTION_TYPES and "instructions" in v:
                            seen += 1
                            with self.subTest(file=str(f.relative_to(ROOT)), question=json.dumps(v)[:80]):
                                self.question.validate_python(v)
                        stack.extend(v.values())
                    elif isinstance(v, list):
                        stack.extend(v)
        self.assertGreater(seen, 10, "too few questions found in the docs: is the json-block parser broken?")

    # -- what api.md says, against the server

    def test_extract_types_and_fields(self):
        rows = table_rows(section(self.api, "Extract"))
        documented = {ticked(r[0])[0] for r in rows if ticked(r[0])}
        server = set(typing.get_args(self.contract.Extract.model_fields["type"].annotation))
        self.assertEqual(documented, server)
        optional = re.search(r"Optional fields: (.*?)\n\n", section(self.api, "Extract"), re.S).group(1)
        extract_types = set(typing.get_args(self.contract.Extract.model_fields["type"].annotation))
        documented_opt = {t for t in ticked(optional) if t not in extract_types}
        self.assertEqual(documented_opt, set(self.contract.EXTRACT_FIELDS))

    def test_extract_value_examples_match_the_server_formatter(self):
        # The `value` column: `$4,990.00` → `4990.0`, `net 30 days` → `P30D`.
        rows = {ticked(r[0])[0]: r for r in table_rows(section(self.api, "Extract")) if ticked(r[0])}
        checked = 0
        for qtype, row in rows.items():
            m = re.search(r"`([^`]+)` → `([^`]+)`", row[-1])
            if not m:
                continue
            got = self.extract.format_value(qtype, m.group(1))
            with self.subTest(type=qtype):
                self.assertEqual(str(got), m.group(2))
            checked += 1
        self.assertGreaterEqual(checked, 2)

    def test_estimate_and_evidence_rules(self):
        q = {"type": "estimate", "instructions": "How many days until the delivery?", "unit": "date"}
        self.assertFalse(self.accepts_question(q), "unit date without from must be refused")
        self.assertTrue(self.accepts_question({**q, "from": "2026-12-01"}))
        self.assertFalse(self.accepts_question({**q, "unit": "hours", "min": 10, "max": 2}))
        self.assertIn("`from`", section(self.api, "Estimate"))
        body = {"state": "x", "questions": {"a": {"type": "noul", "instructions": "Is it x?"}}}
        evidence = section(self.api, "Evidence")
        top = int(re.search(r"`\"evidence\": true` \((\d+) sentences", evidence).group(1))
        low, high = map(int, re.search(r"a number from (\d+) to (\d+)", evidence).groups())
        self.assertEqual(top, self.v2.EVIDENCE_TOP if hasattr(self.v2, "EVIDENCE_TOP") else 3)
        self.assertEqual(high, self.v2.MAX_EVIDENCE)
        for value, ok in ((True, True), (low, True), (high, True), (low - 1, False), (high + 1, False)):
            with self.subTest(evidence=value):
                self.assertEqual(self.accepts(self.v2.SystemOneV2Request, {**body, "evidence": value}), ok)

    def accepts_question(self, q) -> bool:
        try:
            self.question.validate_python(q)
            return True
        except (self.ValidationError, ValueError):
            return False

    def test_task_endpoint_request_fields_exist(self):
        models = {"/v1/classify": self.tasks.ClassifyRequest, "/v1/match": self.tasks.MatchRequest,
                  "/v1/rank": self.tasks.RankRequest, "/v1/extract": self.v2.ExtractRequest,
                  "/v1/compress": self.v2.CompressRequest}
        nested_by_ep = {
            "/v1/classify": {"name", "rubric"},
            "/v1/match": {"id", "text", "fields"},
            "/v1/rank": {"id", "text", "fields"},
            "/v1/extract": {"type", "object"},
            "/v1/compress": set(),
        }
        for row in table_rows(section(self.api, "Task endpoints")):
            endpoint = ticked(row[0])[0]
            model = models[endpoint]
            names = {f.alias or k for k, f in model.model_fields.items()}
            for word in ticked(row[1]):
                for name in re.findall(r"[a-z_]+", word.split(":")[0]):
                    with self.subTest(endpoint=endpoint, field=name):
                        self.assertIn(name, names | nested_by_ep[endpoint], "not a request field")

    def test_task_endpoint_limits_match_the_server(self):
        tasks = section(self.api, "Task endpoints")
        self.assertIn(f"(1–{self.tasks.MAX_TEXTS})", tasks)
        self.assertIn(f"up to {self.tasks.MAX_RANK_ITEMS:,}", tasks)
        self.assertIn(f"up to {self.contract.MAX_OPTIONS} items", tasks)
        self.assertIn(f"default {self.v2.CompressRequest.model_fields['keep'].default}", tasks)
        context = [m.le for m in self.v2.CompressRequest.model_fields["context"].metadata if hasattr(m, "le")][0]
        self.assertIn(f"(0–{context})", tasks)
        self.assertIn(f"{self.tasks.MAX_PAIRS:,} pairs", tasks)
        # Defaults the docs name: compress context, match tolerance, rank levels.
        self.assertIn(f"on each side, default `{self.v2.CompressRequest.model_fields['context'].default}`", tasks)
        self.assertIn(f"`tolerance` (default `{self.tasks.MatchRequest.model_fields['tolerance'].default:g}`)", tasks)
        n = len(self.tasks.RANK_LEVELS)
        self.assertIn(f'from "{self.tasks.RANK_LEVELS[0]}" to "{self.tasks.RANK_LEVELS[-1]}", scores 0–{n - 1}', tasks)
        self.assertIn(f"`levels` (2–{self.contract.MAX_SCORE_LEVELS} level descriptions", tasks)

    def test_task_endpoint_rules_are_documented_and_enforced(self):
        tasks = section(self.api, "Task endpoints")
        label = [{"name": "a"}, {"name": "b"}]
        self.assertFalse(self.accepts(self.tasks.ClassifyRequest,
                                      {"text": "x", "labels": label, "multi_label": True, "none_label": True}))
        self.assertTrue(self.accepts(self.tasks.ClassifyRequest, {"texts": ["x", "y"], "labels": label,
                                                                  "multi_label": True}))
        self.assertRegex(tasks, r"`none_label` [^.\n]*without `multi_label`")
        side = [{"id": "1", "fields": {"amount": 10.0}}]
        self.assertTrue(self.accepts(self.tasks.MatchRequest, {"left": side, "right": side, "amount": "amount",
                                                               "tolerance": 0.01}))
        self.assertFalse(self.accepts(self.tasks.MatchRequest, {"left": [{"id": "1", "text": "x"}], "right": side,
                                                                "amount": "amount"}))
        self.assertFalse(self.accepts(self.tasks.MatchRequest, {"left": side, "right": side, "tolerance": -1}))
        self.assertRegex(tasks, r"`amount`[^.\n]*number")
        items = [{"id": str(i), "text": f"item {i}"} for i in range(3)]
        self.assertTrue(self.accepts(self.tasks.RankRequest, {"instructions": "Best first", "items": items}))
        self.assertTrue(self.accepts(self.tasks.RankRequest, {"instructions": "Best first", "items": items, "k": 2}))
        self.assertFalse(self.accepts(self.tasks.RankRequest, {"instructions": "Best first", "items": items, "k": 2,
                                                               "levels": ["low", "high"]}))
        self.assertRegex(tasks, r"`levels` [^.\n]*without `k`")
        self.assertTrue(self.accepts(self.v2.CompressRequest, {"document": "a. b.", "query": "a", "keep": 0.5}))
        self.assertFalse(self.accepts(self.v2.CompressRequest, {"document": "a", "query": "a", "context": 6}))

    def test_limits_match_the_server(self):
        limits = section(self.api, "Limits")
        self.assertIn(f"{self.encoding.MAX_STATE:,} tokens", limits)
        self.assertIn(f"{self.encoding.MAX_PACKED:,} tokens", limits)
        self.assertIn(f"1–{self.contract.MAX_OPTIONS}", limits)
        self.assertIn(f"1–{self.contract.MAX_SCORE_LEVELS}", limits)

    # -- the skills' own pre-send checklist agrees with the server

    def test_checklist_agrees_with_the_server(self):
        noul = {"type": "noul", "instructions": "Does the message ask for money back?"}
        cases = {
            "noul": noul,
            "estimate hours": {"type": "estimate", "instructions": "How many hours will the repair take?",
                               "unit": "hours", "min": 0, "max": 40},
            "estimate date with from": {"type": "estimate", "instructions": "When will the parcel arrive?",
                                        "unit": "date", "from": "2026-12-01"},
            "estimate date without from": {"type": "estimate", "instructions": "When will the parcel arrive?",
                                           "unit": "date"},
            "list of numbers": {"type": "list", "instructions": "The amount of every line item",
                                "item_type": "number"},
            "datetime with format": {"type": "datetime", "instructions": "The date the invoice was issued",
                                     "format": "YYYY-MM-DD"},
            "estimate max below min": {"type": "estimate", "instructions": "How many hours will the repair take?",
                                       "unit": "hours", "min": 40, "max": 2},
            "estimate missing unit": {"type": "estimate", "instructions": "How many hours will the repair take?"},
            "estimate bad from date": {"type": "estimate", "instructions": "When will the parcel arrive?",
                                       "unit": "date", "from": "tomorrow"},
            "estimate negative max": {"type": "estimate", "instructions": "How many hours will the repair take?",
                                      "unit": "hours", "max": -5},
            "one option choice": {"type": "choice", "instructions": "Which team?",
                                  "criteria": {"billing": "Charges and refunds"}},
            "one level score": {"type": "score", "instructions": "How urgent?",
                                "criteria": ["Urgent: act now"]},
            "unknown type": {"type": "email", "instructions": "The customer's email address"},
            "list of lists": {"type": "list", "instructions": "The line items", "item_type": "list"},
            "score with 11 levels": {"type": "score", "instructions": "How urgent is the message?",
                                     "criteria": [f"Level {i} of urgency" for i in range(11)]},
        }
        for name, q in cases.items():
            body = {"state": {"message": "I want my money back for order 4471."}, "questions": {"q": q}}
            server_ok = self.accepts(self.v2.SystemOneV2Request, body)
            errors, _ = check(body)
            with self.subTest(case=name):
                self.assertEqual(not errors, server_ok, f"checklist errors {errors}; server accepts: {server_ok}")
        for value in (True, 3, 0, 21):
            body = {"state": "x", "questions": {"q": noul}, "evidence": value}
            with self.subTest(evidence=value):
                self.assertEqual(not check(body)[0], self.accepts(self.v2.SystemOneV2Request, body))

    def test_task_checklist_agrees_with_the_server(self):
        models = {
            "/v1/classify": self.tasks.ClassifyRequest,
            "/v1/match": self.tasks.MatchRequest,
            "/v1/rank": self.tasks.RankRequest,
            "/v1/extract": self.v2.ExtractRequest,
            "/v1/compress": self.v2.CompressRequest,
        }
        labels = [{"name": "billing", "rubric": "Invoices"}, {"name": "access", "rubric": "Login"}]
        side = [{"id": "1", "fields": {"amount": 10.0}}]
        items = [{"id": "a", "text": "one"}, {"id": "b", "text": "two"}]
        cases = [
            ("/v1/classify", "single with none", {"text": "hi", "labels": labels, "none_label": True}),
            ("/v1/classify", "batch multi", {"texts": ["a", "b"], "labels": labels, "multi_label": True}),
            ("/v1/classify", "both text and texts", {"text": "a", "texts": ["a"], "labels": labels}),
            ("/v1/classify", "multi and none", {"text": "a", "labels": labels, "multi_label": True, "none_label": True}),
            ("/v1/classify", "reserved none", {"text": "a", "labels": [{"name": "none"}], "none_label": True}),
            ("/v1/classify", "duplicate labels", {"text": "a", "labels": [{"name": "a"}, {"name": "a"}]}),
            ("/v1/classify", "255 labels with none", {"text": "a", "labels": [{"name": f"l{i}"} for i in range(255)], "none_label": True}),
            ("/v1/classify", "129 texts", {"texts": ["x"] * 129, "labels": labels}),
            ("/v1/match", "amount valid", {"left": side, "right": side, "amount": "amount", "tolerance": 0.01}),
            ("/v1/match", "amount on text item", {"left": [{"id": "1", "text": "x"}], "right": side, "amount": "amount"}),
            ("/v1/match", "negative tolerance", {"left": side, "right": side, "tolerance": -0.5}),
            ("/v1/match", "floor out of range", {"left": side, "right": side, "floor": 1.1}),
            ("/v1/match", "duplicate ids", {"left": [side[0], side[0]], "right": side}),
            ("/v1/match", "too many pairs", {"left": [{"id": str(i), "text": "a"} for i in range(33)],
                                             "right": [{"id": str(i), "text": "b"} for i in range(32)]}),
            ("/v1/rank", "full order", {"instructions": "Best first", "items": items}),
            ("/v1/rank", "k mode", {"instructions": "Best first", "items": items, "k": 1}),
            ("/v1/rank", "k with levels", {"instructions": "Best first", "items": items, "k": 1, "levels": ["low", "high"]}),
            ("/v1/rank", "one level", {"instructions": "Best first", "items": items, "levels": ["only"]}),
            ("/v1/rank", "k too many items", {"instructions": "Best first", "items": [{"id": str(i), "text": "x"} for i in range(256)], "k": 1}),
            ("/v1/rank", "full too many items", {"instructions": "Best first", "items": [{"id": str(i), "text": "x"} for i in range(1025)]}),
            ("/v1/rank", "duplicate item id", {"instructions": "Best first", "items": [items[0], items[0]]}),
            ("/v1/extract", "valid schema", {"document": "Total $10", "schema": {"type": "object", "properties": {"total": {"type": "number"}}}}),
            ("/v1/extract", "empty schema", {"document": "x", "schema": {"type": "object", "properties": {}}}),
            ("/v1/extract", "array of objects", {"document": "x", "schema": {"type": "object", "properties": {"rows": {"type": "array", "items": {"type": "object"}}}}}),
            ("/v1/extract", "array of score ints", {"document": "x", "schema": {"type": "object", "properties": {"s": {"type": "array", "items": {"type": "integer", "minimum": 1, "maximum": 5}}}}}),
            ("/v1/extract", "array of bools", {"document": "x", "schema": {"type": "object", "properties": {"b": {"type": "array", "items": {"type": "boolean"}}}}}),
            ("/v1/extract", "nested too deep", {"document": "x", "schema": {"type": "object", "properties": {"a": {"type": "object", "properties": {"b": {"type": "object", "properties": {"c": {"type": "string"}}}}}}}}),
            ("/v1/extract", "unsupported anyOf", {"document": "x", "schema": {"type": "object", "properties": {"a": {"anyOf": [{"type": "string"}]}}}}),
            ("/v1/extract", "bad evidence", {"document": "x", "schema": {"type": "object", "properties": {"a": {"type": "string"}}}, "evidence": 0}),
            ("/v1/compress", "valid", {"document": "a. b.", "query": "b", "keep": 0.4, "context": 1}),
            ("/v1/compress", "zero keep", {"document": "a.", "query": "a", "keep": 0}),
            ("/v1/compress", "context too high", {"document": "a.", "query": "a", "context": 6}),
            # CompressRequest types document as JSONContent (which includes None); missing document is refused by both.
            ("/v1/compress", "missing document", {"query": "a"}),
        ]
        for ep, name, body in cases:
            server_ok = self.accepts(models[ep], body)
            errors, _ = check_task(ep, body)
            with self.subTest(endpoint=ep, case=name):
                self.assertEqual(not errors, server_ok, f"checklist errors {errors}; server accepts: {server_ok}")


@unittest.skipUnless(HAVE_RECORDED, f"recorded responses not found at {DOCS_EXAMPLES}")
class RecordedResponses(unittest.TestCase):
    """Field names the skills show in answers exist in real v2 responses (recorded by the website on v2)."""

    @classmethod
    def setUpClass(cls):
        cls.by_endpoint = {}
        cls.by_type = {}
        for e in json.loads(DOCS_EXAMPLES.read_text())["examples"]:
            curl = e["curl"] if isinstance(e["curl"], str) else " ".join(map(str, e["curl"]))
            m = re.search(r"/v1/[a-z]+", curl)
            r = e["response"]
            if isinstance(r, str):
                r = json.loads(r)
            if m and e.get("status") == 200:
                ep = m.group(0)
                cls.by_endpoint.setdefault(ep, set()).update(keys_in(r))
                if ep == "/v1/systemone" and isinstance(r, dict):
                    for ans in (r.get("answers") or {}).values():
                        if isinstance(ans, dict) and ans.get("type"):
                            cls.by_type.setdefault(ans["type"], set()).update(ans.keys())
        cls.api = API_MD.read_text()

    def test_task_endpoint_answer_fields_are_real(self):
        rows = table_rows(section(self.api, "Task endpoints"))
        expected_eps = {"/v1/classify", "/v1/match", "/v1/rank", "/v1/extract", "/v1/compress"}
        self.assertEqual({ticked(r[0])[0] for r in rows}, expected_eps)
        for ep in expected_eps:
            self.assertIn(ep, self.by_endpoint, f"{ep} missing from docs-examples.json")
        rank_row = next(r for r in rows if ticked(r[0])[0] == "/v1/rank")
        self.assertIn("`probability`", rank_row[2], "api.md must document rank k-mode probability field")
        extra_by_ep = {
            "/v1/extract": {"items"},  # array fields return {"items": [...]}, not in the single recorded extract example
        }
        for row in rows:
            endpoint = ticked(row[0])[0]
            real = self.by_endpoint[endpoint] | extra_by_ep.get(endpoint, set())
            request_words = {n for w in ticked(row[1]) for n in re.findall(r"[a-z_]+", w)}
            for word in ticked(row[2]):
                for name in set(re.findall(r"[a-z_]+", word)) - request_words:
                    with self.subTest(endpoint=endpoint, field=name):
                        self.assertIn(name, real | {"true", "false"}, "not in a real response")

    def test_answer_fields_in_the_docs_are_real(self):
        # Answer objects in api.md's ```json blocks: check keys against the same question type's real responses.
        seen = 0
        for value in json_blocks(self.api):
            stack = [value]
            while stack:
                v = stack.pop()
                if isinstance(v, dict):
                    qtype = v.get("type")
                    if qtype in QUESTION_TYPES and "instructions" not in v:
                        real = self.by_type.get(qtype) or self.by_endpoint["/v1/systemone"]
                        for k in set(v.keys()) - {"type"}:
                            seen += 1
                            with self.subTest(answer_type=qtype, field=k):
                                self.assertIn(k, real, f"{k!r} not in a real {qtype!r} answer")
                    stack.extend(v.values())
                elif isinstance(v, list):
                    stack.extend(v)
        self.assertGreater(seen, 10)


if __name__ == "__main__":
    unittest.main()
