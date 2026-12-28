"""Offline checks for the plugin: manifests, skills, links, voice, example requests.

Run with `make test` (python3 -m unittest discover tests).
"""

import json
import pathlib
import re
import unittest

from checklist import check, check_task

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILLS = sorted(p for p in (ROOT / "skills").iterdir() if p.is_dir())
EXPECTED_SKILLS = {"vakyn-" + n for n in (
    "get-started", "train-request", "research", "questions", "convert", "workflow", "check",
    "cascade", "batch", "judge", "migrate", "distill", "optimize", "share",
)}
SKILL_MAX_LINES = 150

# Public text: everything a user reads.
PUBLIC_TEXT = [ROOT / "README.md", *ROOT.glob("skills/**/*.md")]

# Voice rules for public text. Case-sensitive patterns are marked.
BANNED = [
    (r"\bVakyn\b", "write VAKYN (brand) or vakyn (typed)"),
    (r"(?i)\bAI-powered\b", "say what it decides"),
    (r"(?i)\bintelligent\b", "say what it decides"),
    (r"(?i)\bsmart\b", "say what it decides"),
    (r"(?i)\bclassifiers?\b", "say decision model"),
    (r"(?i)\brevolutionary\b|\bgame-changing\b|\bcutting-edge\b", "hype"),
    (r"(?i)\bSystem One\b", "say System 1"),
    (r"(?i)\bjev-compatible\b", "VAKYN is its own HTTP API, not Jev-compatible (owner, 2026-11-17)"),
    (r"(?i)\bcoming soon\b|\bin development\b", "no planning words"),
    (r"(?i)\bGGUF\b", "not public"),
    (r"(?i)\bfine-?tun", "no base model or fine-tune in public text"),
    (r"(?i)\bbeats GPT\b|\bbetter than GPT\b", "no vendor comparisons"),
    (r"/code/|/home/", "no local paths"),
    (r"(?i)\bRTX\b|\bGeForce\b|\bGB202\b", "no GPU names: VAKYN Cloud is the only target"),
    (r"(?i)\bvakyn-(fast|max)\b", "one model: vakyn-2, default vakyn-latest (owner, 2026-12-22)"),
    (r"(?i)\bopen-server\b|\bself-host|\bopen weights\b|\bhugging ?face\b|\bapache-2", "not public: own servers are set up with VAKYN (skills#2)"),
    (r"(?i)\bVAKYN[- ]?(0\.8|2|4|9)B\b|\bUQFF\b|\bQ8_0\b", "the hosted model is VAKYN v2 (vakyn-2); re-run old answers on it"),
]

# Internal names that must never appear in public text are kept out of the repo, in a
# git-ignored file (one "regex<TAB>reason" per line). Checked when the file is present.
LOCAL_BANNED = ROOT / "tests" / "banned-terms.local.txt"
if LOCAL_BANNED.exists():
    for line in LOCAL_BANNED.read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            pattern, _, why = line.partition("\t")
            BANNED.append((pattern, why or "internal term"))

LINK_RE = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")
# HTML images in markdown (<img src>, <source srcset>): the README banner.
HTML_SRC_RE = re.compile(r'\b(?:src|srcset)="([^"#\s]+)"')


def frontmatter(path):
    text = path.read_text()
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---", 4)
    fm = {}
    for line in text[4:end].splitlines():
        if ":" in line and not line.startswith(" "):
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip()
    return fm


class Manifests(unittest.TestCase):
    def test_plugin_json(self):
        p = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
        for field in ("name", "description", "version", "license"):
            self.assertIn(field, p)
        self.assertEqual(p["name"], "vakyn")
        self.assertRegex(p["version"], r"^\d+\.\d+\.\d+$")

    def test_marketplace_json(self):
        m = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
        self.assertEqual(m["name"], "vakyn-ai")
        self.assertEqual([p["name"] for p in m["plugins"]], ["vakyn"])


class Skills(unittest.TestCase):
    def test_only_known_skills(self):
        self.assertLessEqual({p.name for p in SKILLS}, EXPECTED_SKILLS)

    def test_frontmatter_and_length(self):
        for d in SKILLS:
            with self.subTest(skill=d.name):
                f = d / "SKILL.md"
                self.assertTrue(f.exists(), "missing SKILL.md")
                fm = frontmatter(f)
                self.assertIsNotNone(fm, "missing frontmatter")
                self.assertEqual(fm.get("name"), d.name)
                self.assertGreater(len(fm.get("description", "")), 40, "description too short to trigger")
                n = len(f.read_text().splitlines())
                self.assertLessEqual(n, SKILL_MAX_LINES, f"SKILL.md has {n} lines; move detail to references/")


class Links(unittest.TestCase):
    def test_relative_links_resolve(self):
        for f in PUBLIC_TEXT:
            for target in LINK_RE.findall(f.read_text()):
                if re.match(r"^[a-z]+:", target):
                    continue
                with self.subTest(file=str(f.relative_to(ROOT)), link=target):
                    self.assertTrue((f.parent / target).exists(), "broken link")
            for target in HTML_SRC_RE.findall(f.read_text()):
                if re.match(r"^[a-z]+:", target):
                    continue
                with self.subTest(file=str(f.relative_to(ROOT)), src=target):
                    self.assertTrue((f.parent / target).exists(), "broken image path")


class Voice(unittest.TestCase):
    def test_banned_words(self):
        for f in PUBLIC_TEXT:
            text = f.read_text()
            for pattern, why in BANNED:
                for m in re.finditer(pattern, text):
                    line = text.count("\n", 0, m.start()) + 1
                    self.fail(f"{f.relative_to(ROOT)}:{line}: '{m.group(0)}' ({why})")


# Public text and code must not assume a server on the reader's machine: VAKYN Cloud is the only
# target. Add a file here only if it must name the local address.
LOCAL_ADDRESS_ALLOWED: set = set()
TEXT_SUFFIXES = {".md", ".py", ".ts", ".go", ".rs", ".sh", ".yml", ".yaml", ".json", ".jsonl", ".csv", ".txt"}


class CloudFirst(unittest.TestCase):
    def test_no_local_address(self):
        files = [ROOT / "README.md", ROOT / "docs" / "install-other-agents.md",
                 *(p for p in (ROOT / "skills").rglob("*") if p.is_file() and p.suffix in TEXT_SUFFIXES)]
        for f in files:
            if f in LOCAL_ADDRESS_ALLOWED or "__pycache__" in f.parts:
                continue
            text = f.read_text()
            for m in re.finditer(r"127\.0\.0\.1|localhost:8080", text):
                line = text.count("\n", 0, m.start()) + 1
                self.fail(f"{f.relative_to(ROOT)}:{line}: '{m.group(0)}': default to https://api.vakyn.com")

    def test_allowlist_is_current(self):
        for f in LOCAL_ADDRESS_ALLOWED:
            with self.subTest(file=str(f.relative_to(ROOT))):
                self.assertTrue(f.exists(), "allowlisted file is gone: remove it from LOCAL_ADDRESS_ALLOWED")

    def test_no_prices_in_public_text(self):
        # Prices live only on vakyn.com/docs/models and in GET /v1/models.
        for f in PUBLIC_TEXT:
            text = f.read_text()
            for m in re.finditer(r"(?i)\$\s?\d[\d.,]*\s*(per|/)\s*(a )?billion\b", text):
                line = text.count("\n", 0, m.start()) + 1
                self.fail(f"{f.relative_to(ROOT)}:{line}: a price ('{m.group(0)}'); link vakyn.com/docs/models")

    def test_prices_are_per_million(self):
        # GET /v1/models gives price_per_million_input_tokens; the billion fields are gone.
        for f in [*PUBLIC_TEXT, *ROOT.glob("skills/**/*.py")]:
            text = f.read_text()
            for m in re.finditer(r"price_per_billion|(?i:per billion input tokens)", text):
                line = text.count("\n", 0, m.start()) + 1
                self.fail(f"{f.relative_to(ROOT)}:{line}: '{m.group(0)}'; prices are per million input tokens")

    def test_plain_http_no_typesafe_sdk(self):
        # No TypeSafe SDK and no Jev compatibility (owner, 2026-11-17): examples call the API over HTTP with
        # VAKYN_API_KEY. Only migrate may name the source APIs it moves code away from.
        files = [ROOT / "README.md", ROOT / "docs" / "install-other-agents.md",
                 *(p for p in (ROOT / "skills").rglob("*") if p.is_file() and p.suffix in TEXT_SUFFIXES),
                 *(p for p in (ROOT / "evals").rglob("*") if p.is_file() and p.suffix in TEXT_SUFFIXES)]
        for f in files:
            if "__pycache__" in f.parts:
                continue
            rel = f.relative_to(ROOT)
            migrate = rel.parts[:2] == ("skills", "vakyn-migrate") or (rel.parts[0] == "evals" and rel.parts[1].startswith("migrate-"))
            pattern = r"(?i)jev-compatible" if migrate else r"(?i)typesafe|jev-latest|jev-compatible|\bjev\b"
            text = f.read_text()
            for m in re.finditer(pattern, text):
                line = text.count("\n", 0, m.start()) + 1
                self.fail(f"{rel}:{line}: '{m.group(0)}'; call VAKYN over HTTP with VAKYN_API_KEY")

    def test_no_free_tier_promise(self):
        for f in PUBLIC_TEXT:
            text = f.read_text()
            for m in re.finditer(r"(?i)\bfree (tier|plan|trial|credits?)\b", text):
                before = text[max(0, m.start() - 20):m.start()].lower()
                if "no " in before or "never" in before:
                    continue
                line = text.count("\n", 0, m.start()) + 1
                self.fail(f"{f.relative_to(ROOT)}:{line}: '{m.group(0)}' (VAKYN Cloud has no free tier)")


class Proposals(unittest.TestCase):
    def test_sample_proposals_fit_the_contact_form(self):
        # train-request writes vakyn-proposal.md for the vakyn.com/contact form (5,000 characters).
        files = sorted(ROOT.glob("skills/**/*proposal*.sample.md"))
        self.assertTrue(files)
        for f in files:
            with self.subTest(file=str(f.relative_to(ROOT))):
                self.assertLessEqual(len(f.read_text()), 5000)


def example_requests():
    return sorted(ROOT.glob("skills/**/*.request.json"))


class ExampleRequests(unittest.TestCase):
    def test_examples_pass_checklist(self):
        for f in example_requests():
            with self.subTest(file=str(f.relative_to(ROOT))):
                errors, _ = check(json.loads(f.read_text()))
                self.assertEqual(errors, [])

    def test_go_and_rust_first_calls_send_the_request_file(self):
        examples = ROOT / "skills" / "vakyn-get-started" / "examples"
        want = json.loads((examples / "first-call.request.json").read_text())
        go = (examples / "first_call.go").read_text()
        rs = (examples / "first_call.rs").read_text()
        bodies = {
            "first_call.go": go.split("const request = `", 1)[1].split("`", 1)[0],
            "first_call.rs": rs.split("let mut body = json!(", 1)[1].split("\n    });", 1)[0] + "}",
        }
        for name, text in bodies.items():
            with self.subTest(file=name):
                self.assertEqual(json.loads(text), want)

    def test_weak_examples_are_caught(self):
        # *.weak.json files are deliberate bad requests (questions before/after pairs):
        # the checklist must flag each one, or the pair teaches nothing the check can see.
        for f in sorted(ROOT.glob("skills/**/*.weak.json")):
            with self.subTest(file=str(f.relative_to(ROOT))):
                errors, warnings = check(json.loads(f.read_text()))
                self.assertTrue(errors or warnings, "weak example passes the checklist cleanly")


class Checklist(unittest.TestCase):
    def base(self, **q):
        return {"model": "vakyn-2", "state": "x", "questions": {"q": q}}

    def test_model_is_optional(self):
        req = {"state": "x", "questions": {"q": {"type": "noul", "instructions": "Is it a refund request?"}}}
        self.assertEqual(check(req)[0], [])
        self.assertNotEqual(check({**req, "model": ""})[0], [])

    def test_good_request(self):
        req = self.base(type="choice", instructions="Which team handles state?",
                        criteria={"billing": "Charges", "other": "None of these fits"})
        self.assertEqual(check(req), ([], []))

    def test_errors(self):
        cases = [
            {"model": "vakyn-2", "state": None, "questions": {"q": {"type": "noul", "instructions": "x?"}}},
            self.base(type="choice", instructions="Which?", criteria={"a": "", "none": "n"}),
            self.base(type="choice", instructions="Which?", criteria={}),
            self.base(type="score", instructions="How?", criteria=["1", "2", "3"]),
            self.base(type="score", instructions="How?", criteria=[]),
            self.base(type="noul", instructions="Is it?", criteria={"yes": "y"}),
            self.base(type="rank", instructions="x"),
            self.base(type="number", instructions="The total", criteria={"a": "A"}),
            self.base(type="estimate", instructions="When?", unit="date"),
            self.base(type="estimate", instructions="When?", unit="date", **{"from": "tomorrow"}),
            self.base(type="estimate", instructions="How long?"),
            self.base(type="estimate", instructions="How long?", unit="hours", max=-5),
            self.base(type="span", instructions="The name", unit="hours"),
            self.base(type="choice", instructions="Which?", criteria={"a": None, "none": "n"}),
            self.base(type="choice", instructions="Which?", criteria={"a": {}, "none": "n"}),
            self.base(type="choice", instructions="Which?", criteria={"a": [], "none": "n"}),
            self.base(type="score", instructions="How?", criteria=[1, 2, 3]),
            self.base(type="score", instructions="How?", criteria=["none", {"level": ""}]),
            self.base(type="noul", instructions={}),
            self.base(type="noul", instructions=None),
            {"model": "vakyn-2", "state": "x", "questions": {}, "stream": True},
        ]
        for req in cases:
            with self.subTest(req=req):
                self.assertNotEqual(check(req)[0], [])

    def test_v2_types(self):
        req = {"state": "x", "evidence": True, "questions": {
            "total": {"type": "number", "instructions": "The total amount due", "minimum": 0},
            "issued": {"type": "datetime", "instructions": "The date the invoice was issued", "format": "YYYY-MM-DD"},
            "lines": {"type": "list", "instructions": "Every line item", "item_type": "span"},
            "hours": {"type": "estimate", "instructions": "How many hours will the job take?", "unit": "hours", "min": 0, "max": 24},
            "done": {"type": "estimate", "instructions": "When will the work be done?", "unit": "date", "from": "2026-12-14"},
        }}
        self.assertEqual(check(req)[0], [])

    def test_structured_fields(self):
        # The server renders objects as `key: value` lines and lists as `- item` lines.
        req = self.base(
            type="choice",
            instructions={"question": "Which team should handle the customer's message?",
                          "note": "A refund for a broken product still goes to billing."},
            criteria={
                "billing": {"handles": "money already charged", "includes": ["refunds", "invoices"],
                            "not": "prices before buying (sales)"},
                "sales": ["prices", "plans", "trials"],
                "other": "Anything none of the teams above handle",
            })
        self.assertEqual(check(req), ([], []))
        req = self.base(type="score", instructions="How angry is the customer's message?",
                        criteria=["Calm: no complaint", {"level": "annoyed", "signs": ["sighs", "again"]},
                                  ["furious", "threatens to leave"]])
        self.assertEqual(check(req), ([], []))

    def test_warnings(self):
        cases = [
            self.base(type="choice", instructions="Which team?", criteria={"billing": "B", "access": "A"}),
            self.base(type="choice", instructions="Which?", criteria={"a": "A"}),
            self.base(type="score", instructions="How?", criteria=["only one"]),
            self.base(type="noul", instructions="Is it urgent and about billing?"),
            self.base(type="choice", instructions="Is option 2 right?", criteria={"a": "A", "none": "N"}),
        ]
        for req in cases:
            with self.subTest(req=req):
                errors, warnings = check(req)
                self.assertEqual(errors, [])
                self.assertNotEqual(warnings, [])

    def test_size_limit(self):
        req = self.base(type="noul", instructions="Is it?")
        req["state"] = "word " * 40_000
        self.assertNotEqual(check(req)[0], [])

    def test_extract_examples_pass_task_checklist(self):
        files = sorted(ROOT.glob("skills/**/*.extract.json"))
        self.assertTrue(files)
        for f in files:
            with self.subTest(file=str(f.relative_to(ROOT))):
                errors, _ = check_task("/v1/extract", json.loads(f.read_text()))
                self.assertEqual(errors, [])

    def test_check_task_endpoints(self):
        # /v1/classify: valid, warnings, and errors
        cls_ok = {"text": "charged twice", "labels": [{"name": "billing", "rubric": "Invoices and charges"}], "none_label": True}
        self.assertEqual(check(cls_ok, "/v1/classify"), ([], []))
        _, cls_warn = check_task("/v1/classify", {"text": "hi", "labels": [{"name": "billing"}]})
        self.assertTrue(cls_warn)
        for bad in (
            {"text": "hi", "texts": ["hi"], "labels": [{"name": "a"}]},
            {"labels": [{"name": "a"}]},
            {"text": "hi", "labels": [{"name": "a"}], "multi_label": True, "none_label": True},
            {"text": "hi", "labels": [{"name": "none"}], "none_label": True},
            {"text": "hi", "labels": [{"name": "a"}, {"name": "a"}]},
            {"texts": ["x"] * 129, "labels": [{"name": "a"}]},
            {"text": "hi", "labels": [{"name": "a"}], "extra": 1},
        ):
            with self.subTest(endpoint="/v1/classify", body=bad):
                self.assertNotEqual(check_task("/v1/classify", bad)[0], [])

        # /v1/match
        match_ok = {
            "left": [{"id": "l1", "fields": {"vendor": "Cafe", "amount": 12.5}}],
            "right": [{"id": "r1", "fields": {"merchant": "SQ CAFE", "amount": 12.5}}],
            "amount": "amount", "tolerance": 0.01, "floor": 0.5,
        }
        self.assertEqual(check_task("/v1/match", match_ok), ([], []))
        for bad in (
            {"left": [{"id": "l1", "text": "a"}], "right": [{"id": "r1", "fields": {"amount": 1}}], "amount": "amount"},
            {"left": [{"id": "l1", "text": "a", "fields": {"x": 1}}], "right": [{"id": "r1", "text": "b"}]},
            {"left": [{"id": "l1", "text": "a"}] * 33, "right": [{"id": "r1", "text": "b"}] * 32},
            {"left": [{"id": "l1", "text": "a"}], "right": [{"id": "r1", "text": "b"}], "tolerance": -1},
            {"left": [{"id": "l1", "text": "a"}], "right": [{"id": "r1", "text": "b"}], "floor": 1.5},
            {"left": [{"id": "l1", "text": "a"}], "right": [{"id": "r1", "text": "b"}], "bogus": True},
        ):
            with self.subTest(endpoint="/v1/match", body=bad):
                self.assertNotEqual(check_task("/v1/match", bad)[0], [])

        # /v1/rank
        rank_ok = {"instructions": "Best first", "items": [{"id": "a", "text": "one"}, {"id": "b", "text": "two"}], "k": 1}
        self.assertEqual(check_task("/v1/rank", rank_ok), ([], []))
        _, rank_warn = check_task("/v1/rank", {"instructions": "Best first", "items": [{"id": "a", "text": "one"}], "levels": ["1", "2"]})
        self.assertTrue(rank_warn)
        for bad in (
            {"instructions": "Best first", "items": [{"id": "a", "text": "one"}], "k": 1, "levels": ["low", "high"]},
            {"instructions": "Best first", "items": [{"id": str(i), "text": "x"} for i in range(256)], "k": 1},
            {"instructions": "Best first", "items": [{"id": "a", "text": "x"}], "state": "word " * 40_000, "k": 1},
            {"instructions": "Best first", "items": [{"id": "a", "text": "x"}], "extra": 1},
        ):
            with self.subTest(endpoint="/v1/rank", body=bad):
                self.assertNotEqual(check_task("/v1/rank", bad)[0], [])

        # /v1/extract
        ext_ok = {"document": "Total $10", "schema": {"type": "object", "properties": {"total": {"type": "number", "description": "Total due"}}}}
        self.assertEqual(check_task("/v1/extract", ext_ok), ([], []))
        _, ext_warn = check_task("/v1/extract", {"document": "Total $10", "schema": {"type": "object", "properties": {"total": {"type": "number"}}}})
        self.assertTrue(ext_warn)
        for bad in (
            {"document": None, "schema": {"type": "object", "properties": {"a": {"type": "string"}}}},
            {"document": "x", "schema": {"type": "object", "properties": {}}},
            {"document": "x", "schema": {"type": "object", "properties": {"rows": {"type": "array", "items": {"type": "object"}}}}},
            {"document": "x", "schema": {"type": "object", "properties": {"a": {"anyOf": [{"type": "string"}]}}}},
            {"document": "x", "schema": {"type": "object", "properties": {"a": {"type": "string"}}}, "evidence": 21},
            {"document": "x", "schema": {"type": "object", "properties": {"a": {"type": "string"}}}, "extra": 1},
        ):
            with self.subTest(endpoint="/v1/extract", body=bad):
                self.assertNotEqual(check_task("/v1/extract", bad)[0], [])

        # /v1/compress
        cmp_ok = {"document": "a. b. c.", "query": "find b", "keep": 0.4, "context": 1}
        self.assertEqual(check_task("/v1/compress", cmp_ok), ([], []))
        for bad in (
            {"document": "a", "query": ""},
            {"document": "a", "query": "q", "keep": 0},
            {"document": "a", "query": "q", "context": 6},
            {"document": "word " * 40_000, "query": "q"},
            {"document": "a", "query": "q", "extra": 1},
        ):
            with self.subTest(endpoint="/v1/compress", body=bad):
                self.assertNotEqual(check_task("/v1/compress", bad)[0], [])

        self.assertNotEqual(check_task("/v1/unknown", {})[0], [])


if __name__ == "__main__":
    unittest.main()
