"""Offline unit tests for shipped example scripts and live/eval runners."""

import contextlib
import http.server
import importlib.util
import io
import json
import os
import pathlib
import sqlite3
import sys
import tempfile
import threading
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


def load_module(name, rel_path):
    path = ROOT / rel_path
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(path.parent))
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.path.remove(str(path.parent))
    return mod


class FakeServer:
    def __init__(self, handler):
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("content-length") or 0)
                body = json.loads(self.rfile.read(n)) if n else {}
                status, data, headers = handler(self.path, body)
                raw = json.dumps(data).encode()
                self.send_response(status)
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *args):
                pass

        outer.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=outer.server.serve_forever, daemon=True).start()
        outer.url = f"http://127.0.0.1:{outer.server.server_port}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class CalibrationTests(unittest.TestCase):
    def test_uses_p_top_instead_of_rescaled_confidence(self):
        cal = load_module("calibration_test", "skills/vakyn-check/examples/calibration.py")
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
            # Perfectly calibrated 2-option choice: p_top=0.75 (confidence=0.50), accuracy=3/4=0.75
            for i in range(4):
                row = {
                    "id": f"c{i}",
                    "vakyn_pick": "a",
                    "vakyn_confidence": 0.50,
                    "vakyn_probabilities": {"a": 0.75, "b": 0.25},
                    "label": "a" if i < 3 else "b",
                }
                f.write(json.dumps(row) + "\n")
            path = f.name
        try:
            rows = cal.load(path)
            self.assertEqual([r["source"] for r in rows], ["p_top"] * 4)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                cal.report(rows, cal.DEFAULT_EDGES["conf"], 1, "conf")
            self.assertIn("mean p_top", out.getvalue())
            self.assertIn("0.000", out.getvalue())
        finally:
            os.unlink(path)


class SmokeTestTests(unittest.TestCase):
    def test_noul_boolean_and_v2_types(self):
        smoke = load_module("smoke_test_mod", "skills/vakyn-check/examples/smoke_test.py")

        def handler(_path, body):
            qid, q = next(iter(body["questions"].items()))
            if q["type"] == "noul":
                ans = {"type": "noul", "noul": 0.9}
            elif q["type"] == "list":
                ans = {"type": "list", "value": ["A"], "items": [{"value": "A", "confidence": 0.85, "citation": {"start": 0, "end": 1, "text": "A"}}]}
            elif q["type"] == "estimate":
                ans = {"type": "estimate", "value": 2.0, "low": 1.0, "high": 4.0, "unit": "hours", "open": True, "ranges": []}
            else:
                ans = {"type": "span", "value": "Acme", "confidence": 0.95, "citation": {"start": 0, "end": 4, "text": "Acme"}}
            return 200, {"answers": {qid: ans}, "usage": {"input_tokens": 10}}, {"x-vakyn-request-id": "r1"}

        srv = FakeServer(handler)
        old_url, old_key = smoke.BASE_URL, os.environ.get("VAKYN_API_KEY")
        smoke.BASE_URL = srv.url
        os.environ["VAKYN_API_KEY"] = "vk_test"
        try:
            r_noul = smoke.vakyn_answer("x", "q", {"type": "noul", "instructions": "Is it?"})
            self.assertIs(r_noul["vakyn_pick"], True)
            self.assertEqual(smoke._norm_label(r_noul["vakyn_pick"]), smoke._norm_label(True))
            self.assertEqual(smoke._norm_label("false"), False)
            r_list = smoke.vakyn_answer("A", "q", {"type": "list", "instructions": "Items"})
            self.assertEqual((r_list["vakyn_pick"], r_list["vakyn_confidence"]), (["A"], 0.85))
            r_est = smoke.vakyn_answer("x", "q", {"type": "estimate", "instructions": "Hours?", "unit": "hours"})
            self.assertIsNone(r_est["vakyn_confidence"])
            self.assertTrue(r_est["vakyn_open"])
            with self.assertRaises(ValueError):
                smoke.chat_answer("x", {"type": "span", "instructions": "Name"})
        finally:
            smoke.BASE_URL = old_url
            if old_key is None:
                os.environ.pop("VAKYN_API_KEY", None)
            else:
                os.environ["VAKYN_API_KEY"] = old_key
            srv.close()


class DriftTests(unittest.TestCase):
    def test_v2_types_and_429_retry(self):
        drift = load_module("drift_mod", "skills/vakyn-check/examples/drift.py")
        hits = [0]

        def handler(_path, body):
            hits[0] += 1
            if hits[0] == 1:
                return 429, {"detail": "rate limit"}, {"retry-after": "0"}
            return 200, {
                "model": "vakyn-2",
                "answers": {
                    "n": {"type": "noul", "noul": 0.8},
                    "c": {"type": "choice", "choice": "a", "confidence": 0.9, "probabilities": {"a": 0.95, "b": 0.05}},
                    "s": {"type": "score", "score": 1.8, "confidence": 0.7, "probabilities": {"0": 0.1, "1": 0.9}},
                    "x": {"type": "span", "value": "Acme", "confidence": 0.9, "citation": {"start": 0, "end": 4, "text": "Acme"}},
                    "l": {"type": "list", "value": [1.0], "items": [{"value": 1.0, "confidence": 0.8, "citation": {"start": 0, "end": 1, "text": "1"}}]},
                    "e": {"type": "estimate", "value": 3.0, "low": 1.0, "high": 5.0, "unit": "hours", "open": True},
                },
            }, {"x-vakyn-request-id": "r2"}

        srv = FakeServer(handler)
        old_url, old_key = drift.BASE_URL, os.environ.get("VAKYN_API_KEY")
        drift.BASE_URL = srv.url
        os.environ["VAKYN_API_KEY"] = "vk_test"
        try:
            template = {"questions": {
                "n": {"type": "noul", "instructions": "n?"},
                "c": {"type": "choice", "instructions": "c?", "criteria": {"a": "A", "b": "B"}},
                "s": {"type": "score", "instructions": "s?", "criteria": ["low", "high"]},
                "x": {"type": "span", "instructions": "x"},
                "l": {"type": "list", "instructions": "l"},
                "e": {"type": "estimate", "instructions": "e?", "unit": "hours"},
            }}
            rows = drift.ask(template, {"id": "1", "text": "Acme 1"})
            self.assertEqual(hits[0], 2)
            by_q = {r["question"]: r for r in rows}
            self.assertEqual(by_q["x"]["pick"], "Acme")
            self.assertEqual(by_q["l"]["confidence"], 0.8)
            self.assertTrue(by_q["e"]["open"])
        finally:
            drift.BASE_URL = old_url
            if old_key is None:
                os.environ.pop("VAKYN_API_KEY", None)
            else:
                os.environ["VAKYN_API_KEY"] = old_key
            srv.close()


class BatchTests(unittest.TestCase):
    def test_batch_csv_and_sql_fail_fast_on_401_402(self):
        bcsv = load_module("batch_csv_mod", "skills/vakyn-batch/examples/batch_csv.py")
        sys.modules["batch_csv"] = bcsv
        try:
            bsql = load_module("batch_sql_mod", "skills/vakyn-batch/examples/batch_sql.py")
        finally:
            sys.modules.pop("batch_csv", None)
        self.assertIn("input_tokens", bsql.COLUMNS)
        self.assertIn("input_tokens", bsql.CREATE_RESULTS)

        for code in (401, 402):
            hits = [0]

            def handler(_path, _body, c=code):
                hits[0] += 1
                return c, {"detail": "stop"}, {}

            srv = FakeServer(handler)
            old_url, old_key = bcsv.BASE_URL, os.environ.get("VAKYN_API_KEY")
            bcsv.BASE_URL = srv.url
            os.environ["VAKYN_API_KEY"] = "vk_test"
            try:
                rows = [{"ticket_id": f"t{i}", "subject": "hi", "body": "help"} for i in range(10)]
                with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
                    prog = pathlib.Path(f.name)
                try:
                    with self.assertRaises(bcsv.FatalAPIError):
                        bcsv.run(rows, rows, prog, concurrency=1)
                    self.assertEqual(hits[0], 1, f"HTTP {code} should stop after first failure")
                finally:
                    prog.unlink(missing_ok=True)
            finally:
                bcsv.BASE_URL = old_url
                if old_key is None:
                    os.environ.pop("VAKYN_API_KEY", None)
                else:
                    os.environ["VAKYN_API_KEY"] = old_key
                srv.close()

        # batch_sql.answer re-raises FatalAPIError and schema stores input_tokens.
        db = sqlite3.connect(":memory:")
        db.execute(bsql.CREATE_RESULTS)
        cols = {r[1] for r in db.execute(f"PRAGMA table_info({bsql.RESULTS})")}
        self.assertIn("input_tokens", cols)
        db.close()

    def test_batch_csv_and_sql_v2_extract_and_estimate(self):
        bcsv = load_module("batch_csv_v2_mod", "skills/vakyn-batch/examples/batch_csv.py")
        sys.modules["batch_csv"] = bcsv
        try:
            bsql = load_module("batch_sql_v2_mod", "skills/vakyn-batch/examples/batch_sql.py")
        finally:
            sys.modules.pop("batch_csv", None)

        qs = {
            "supplier": {"type": "span", "instructions": "Supplier name"},
            "total": {"type": "number", "instructions": "Total amount"},
            "lines": {"type": "list", "instructions": "Line amounts", "item_type": "number"},
            "hours": {"type": "estimate", "instructions": "Hours?", "unit": "hours", "min": 0, "max": 80},
            "eta": {"type": "estimate", "instructions": "ETA?", "unit": "date", "from": "2026-12-01"},
        }
        cols = bcsv.answer_columns(qs)
        for want in ("supplier", "supplier_confidence", "supplier_cited",
                     "total", "total_confidence", "total_cited",
                     "lines", "lines_confidence", "lines_cited",
                     "hours", "hours_low", "hours_high", "hours_open",
                     "eta", "eta_low", "eta_high", "eta_open"):
            self.assertIn(want, cols)

        old_req, old_limits = bcsv.REQUIRED_EXTRACT, bcsv.ESTIMATE_LIMITS
        bcsv.REQUIRED_EXTRACT = {"total"}
        bcsv.ESTIMATE_LIMITS = {}
        self.assertEqual(bcsv.missing_estimate_limits(qs), ["hours", "eta"])
        bcsv.ESTIMATE_LIMITS = {"hours": {"max_width": 3}, "eta": {"max_width": 2}}
        self.assertEqual(bcsv.missing_estimate_limits(qs), [])
        try:
            res_ok = {
                "answers": {
                    "supplier": {"type": "span", "value": "Acme", "confidence": 0.95, "citation": {"text": "Acme"}},
                    "total": {"type": "number", "value": 42.0, "confidence": 0.9, "citation": {"text": "$42"}},
                    "lines": {"type": "list", "value": [20.0, 22.0], "items": [
                        {"value": 20.0, "confidence": 0.9, "citation": {"text": "$20"}},
                        {"value": 22.0, "confidence": 0.85, "citation": {"text": "$22"}},
                    ]},
                    "hours": {"type": "estimate", "value": 4.0, "low": 3.0, "high": 5.0, "unit": "hours"},
                    "eta": {"type": "estimate", "value": "2026-12-03", "low": "2026-12-02", "high": "2026-12-04", "unit": "date"},
                },
                "usage": {"input_tokens": 50},
            }
            out = bcsv.to_columns(res_ok, "r1", questions=qs)
            self.assertFalse(out["unsure"])
            self.assertEqual((out["supplier"], out["supplier_cited"]), ("Acme", "Acme"))
            self.assertEqual((out["lines"], out["lines_confidence"]), ("[20.0, 22.0]", 0.85))
            self.assertFalse(out["hours_open"])

            res_unsure = {
                "answers": {
                    "supplier": {"type": "span", "value": "Acme", "confidence": 0.5, "citation": {"text": "Acme"}},
                    "total": {"type": "number", "value": None, "confidence": 0.95, "citation": None},
                    "lines": {"type": "list", "value": [20.0], "items": [
                        {"value": 20.0, "confidence": 0.9, "citation": {"text": "$20"}},
                        {"value": None, "confidence": 0.9, "citation": {"text": "bad"}},
                    ]},
                    "hours": {"type": "estimate", "value": 4.0, "low": 1.0, "high": 8.0, "unit": "hours", "open": True},
                    "eta": {"type": "estimate", "value": "2026-12-05", "low": "2026-12-02", "high": "2026-12-10", "unit": "date"},
                },
                "usage": {"input_tokens": 50},
            }
            out2 = bcsv.to_columns(res_unsure, "r2", questions=qs)
            self.assertTrue(out2["unsure"])
            self.assertEqual(set(out2["unsure_why"].split()), {"supplier", "total", "lines", "hours", "eta"})
            self.assertTrue(out2["hours_open"])

            # Dynamic column types for SQLite schema generation.
            self.assertEqual(bsql._col_type("total_confidence"), "REAL")
            self.assertEqual(bsql._col_type("hours_open"), "INTEGER")
            self.assertEqual(bsql._col_type("lines"), "TEXT")
            self.assertEqual(bsql._col_type("eta"), "TEXT")
            # A cut: sure when the whole range is on one side of the person's own limit.
            hours_q = qs["hours"]
            bcsv.ESTIMATE_LIMITS = {"hours": {"cut": 10}, "eta": {"cut": "2026-12-05"}}
            est = lambda lo, v, hi: {"type": "estimate", "value": v, "low": lo, "high": hi, "unit": "hours"}  # noqa: E731
            self.assertFalse(bcsv._estimate_unsure("hours", hours_q, est(2.0, 4.0, 8.0)))    # all under 10
            self.assertFalse(bcsv._estimate_unsure("hours", hours_q, est(12.0, 15.0, 30.0)))  # all over 10
            self.assertTrue(bcsv._estimate_unsure("hours", hours_q, est(6.0, 9.0, 14.0)))     # straddles 10
            eta = {"type": "estimate", "value": "2026-12-03", "low": "2026-12-02", "high": "2026-12-04", "unit": "date"}
            self.assertFalse(bcsv._estimate_unsure("eta", qs["eta"], eta))
            self.assertTrue(bcsv._estimate_unsure("eta", qs["eta"], {**eta, "high": "2026-12-09"}))
            self.assertTrue(bcsv._estimate_unsure("hours", hours_q, {**est(2.0, 4.0, 8.0), "open": True}))
            bcsv.ESTIMATE_LIMITS = {}
            with self.assertRaises(ValueError):
                bcsv._estimate_unsure("hours", hours_q, est(2.0, 4.0, 8.0))
        finally:
            bcsv.REQUIRED_EXTRACT, bcsv.ESTIMATE_LIMITS = old_req, old_limits

    def test_batch_classify_single_multi_retry_and_fail_fast(self):
        bcls = load_module("batch_classify_mod", "skills/vakyn-batch/examples/batch_classify.py")
        with self.assertRaises(ValueError):
            bcls.classify_batch(["hi"], multi_label=True, none_label=True)

        # Single-label batch with 429 retry and none_label unsure check
        hits = [0]

        def handler_single(path, body):
            assert path == "/v1/classify"
            hits[0] += 1
            if hits[0] == 1:
                return 429, {"detail": "slow down"}, {"retry-after": "0"}
            return 200, {
                "results": [
                    {"top_label": "billing", "scores": {"billing": 0.9, "none": 0.1}},
                    {"top_label": "none", "scores": {"billing": 0.2, "none": 0.8}},
                ],
                "usage": {"input_tokens": 20},
            }, {"x-vakyn-request-id": "cls1"}

        srv = FakeServer(handler_single)
        old_url, old_key = bcls.BASE_URL, os.environ.get("VAKYN_API_KEY")
        bcls.BASE_URL = srv.url
        os.environ["VAKYN_API_KEY"] = "vk_test"
        try:
            rows = [
                {"ticket_id": "t1", "subject": "invoice", "body": "charged twice"},
                {"ticket_id": "t2", "subject": "hi", "body": "partnership"},
            ]
            with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
                prog = pathlib.Path(f.name)
            try:
                bcls.run_batches(rows, prog, batch_size=2, concurrency=1, multi_label=False, none_label=True)
                done = bcls.load_done(prog)
                self.assertEqual(hits[0], 2)
                self.assertEqual((done["t1"]["label"], done["t1"]["unsure"]), ("billing", False))
                self.assertEqual((done["t2"]["label"], done["t2"]["unsure"]), ("none", True))
            finally:
                prog.unlink(missing_ok=True)
        finally:
            bcls.BASE_URL = old_url
            if old_key is None:
                os.environ.pop("VAKYN_API_KEY", None)
            else:
                os.environ["VAKYN_API_KEY"] = old_key
            srv.close()

        # Multi-label middle-band unsure check
        ml_row = bcls.to_row_result(
            {"top_label": "billing", "scores": {"billing": 0.9, "bug": 0.5, "access": 0.05}},
            "cls2", input_tokens=10, multi_label=True,
        )
        self.assertEqual(json.loads(ml_row["labels"]), ["billing"])
        self.assertTrue(ml_row["unsure"])
        self.assertEqual(ml_row["unsure_why"], "bug")

        # Fail-fast on 401 and 402
        for code in (401, 402):
            hits_f = [0]

            def handler_fail(_path, _body, c=code):
                hits_f[0] += 1
                return c, {"detail": "stop"}, {}

            srv2 = FakeServer(handler_fail)
            old_url2, old_key2 = bcls.BASE_URL, os.environ.get("VAKYN_API_KEY")
            bcls.BASE_URL = srv2.url
            os.environ["VAKYN_API_KEY"] = "vk_test"
            try:
                rows = [{"ticket_id": f"t{i}", "subject": "s", "body": "b"} for i in range(4)]
                with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
                    prog = pathlib.Path(f.name)
                try:
                    with self.assertRaises(bcls.FatalAPIError):
                        bcls.run_batches(rows, prog, batch_size=2, concurrency=1)
                    self.assertEqual(hits_f[0], 1)
                finally:
                    prog.unlink(missing_ok=True)
            finally:
                bcls.BASE_URL = old_url2
                if old_key2 is None:
                    os.environ.pop("VAKYN_API_KEY", None)
                else:
                    os.environ["VAKYN_API_KEY"] = old_key2
                srv2.close()


class MigrateCompareTests(unittest.TestCase):
    def test_check_row_and_compare_extract_and_estimate(self):
        cmp_mod = load_module("compare_mod", "skills/vakyn-migrate/examples/compare.py")
        req = {"id": "r1", "request": {"state": "x", "questions": {
            "s": {"type": "span"}, "n": {"type": "number"}, "i": {"type": "integer"},
            "d": {"type": "datetime"}, "dur": {"type": "duration"}, "l": {"type": "list", "item_type": "number"},
            "e": {"type": "estimate", "unit": "hours"},
        }}}
        self.assertEqual(cmp_mod.check_row(req), [])
        self.assertTrue(cmp_mod.check_row({"id": "bad", "request": {"state": "x", "questions": {"q": {"type": "bogus"}}}}))

        # span normalization, mismatch, null
        self.assertTrue(cmp_mod.compare_answer({"type": "span"}, {"value": "  Acme  Corp "}, {"value": "acme corp"})[0])
        self.assertFalse(cmp_mod.compare_answer({"type": "span"}, {"value": "Acme"}, {"value": "Other"})[0])
        self.assertTrue(cmp_mod.compare_answer({"type": "span"}, {"value": None}, {"value": None})[0])
        self.assertFalse(cmp_mod.compare_answer({"type": "span"}, {"value": "Acme"}, {"value": None})[0])

        # number, integer, datetime, duration, list
        self.assertTrue(cmp_mod.compare_answer({"type": "number"}, {"value": 100}, {"value": 100.0})[0])
        self.assertFalse(cmp_mod.compare_answer({"type": "number"}, {"value": 100}, {"value": 101})[0])
        self.assertTrue(cmp_mod.compare_answer({"type": "integer"}, {"value": 3}, {"value": 3})[0])
        self.assertTrue(cmp_mod.compare_answer({"type": "datetime"}, {"value": "2026-12-01"}, {"value": "2026-12-01"})[0])
        self.assertTrue(cmp_mod.compare_answer({"type": "duration"}, {"value": "P30D"}, {"value": "P30D"})[0])
        self.assertTrue(cmp_mod.compare_answer({"type": "list", "item_type": "number"}, {"value": [1, 2.0]}, {"value": [1.0, 2]})[0])
        self.assertFalse(cmp_mod.compare_answer({"type": "list", "item_type": "number"}, {"value": [1, 2]}, {"value": [1]})[0])

        # estimate numeric & date overlap vs disjoint
        self.assertTrue(cmp_mod.compare_answer(
            {"type": "estimate"}, {"value": 5, "low": 3, "high": 7}, {"value": 6, "low": 4, "high": 8},
        )[0])
        self.assertFalse(cmp_mod.compare_answer(
            {"type": "estimate"}, {"value": 2, "low": 1, "high": 3}, {"value": 10, "low": 8, "high": 12},
        )[0])
        self.assertTrue(cmp_mod.compare_answer(
            {"type": "estimate"},
            {"value": "2026-12-05", "low": "2026-12-04", "high": "2026-12-07"},
            {"value": "2026-12-06", "low": "2026-12-04", "high": "2026-12-08"},
        )[0])
        self.assertFalse(cmp_mod.compare_answer(
            {"type": "estimate"},
            {"value": "2026-12-01", "low": "2026-12-01", "high": "2026-12-02"},
            {"value": "2026-12-10", "low": "2026-12-09", "high": "2026-12-11"},
        )[0])


class RunnerTests(unittest.TestCase):
    def test_detect_endpoint_and_validators(self):
        live = load_module("live_mod", "tests/live.py")
        self.assertEqual(live.detect_endpoint({"state": "x", "questions": {}}), "/v1/systemone")
        self.assertEqual(live.detect_endpoint({"text": "x", "labels": []}), "/v1/classify")
        self.assertEqual(live.detect_endpoint({"left": [], "right": []}), "/v1/match")
        self.assertEqual(live.detect_endpoint({"instructions": "x", "items": []}), "/v1/rank")
        self.assertEqual(live.detect_endpoint({"document": "x", "schema": {}}), "/v1/extract")
        self.assertEqual(live.detect_endpoint({"document": "x", "query": "q"}), "/v1/compress")
        self.assertIsNone(live.detect_endpoint({"foo": "bar"}))

        # estimate with evidence=True must require evidence list.
        est_q = {"type": "estimate", "instructions": "How long?", "unit": "hours", "min": None}
        est_a = {"type": "estimate", "value": 2.0, "low": 1.0, "high": 4.0, "unit": "hours", "ranges": [{"from": 1, "to": 4, "probability": 0.8}]}
        self.assertIsNotNone(live.answer_ok(est_q, est_a, evidence=True))
        self.assertIsNone(live.answer_ok(est_q, {**est_a, "evidence": [{"start": 0, "end": 1, "text": "x", "score": 0.9}]}, evidence=True))

        # /v1/rank k-mode expects probability, full-mode expects score + probabilities.
        self.assertIsNone(live.task_response_ok("/v1/rank", {"k": 1}, {"ranking": [{"id": "a", "probability": 0.9}]}))
        self.assertIsNotNone(live.task_response_ok("/v1/rank", {"k": 1}, {"ranking": [{"id": "a", "score": 2.0, "probabilities": {"0": 0.1}}]}))
        self.assertIsNone(live.task_response_ok("/v1/rank", {}, {"ranking": [{"id": "a", "score": 2.0, "probabilities": {"0": 0.1}}]}))
        self.assertIsNotNone(live.task_response_ok("/v1/rank", {}, {"ranking": [{"id": "a", "probability": 0.9}]}))

        # Other task endpoints.
        self.assertIsNone(live.task_response_ok("/v1/classify", {"texts": ["a"]}, {"results": [{"top_label": "x", "scores": {"x": 0.9}}]}))
        self.assertIsNone(live.task_response_ok("/v1/match", {}, {"groups": [], "unmatched": {"left": [], "right": []}}))
        self.assertIsNone(live.task_response_ok("/v1/extract", {}, {"data": {}, "fields": {}}))
        self.assertIsNone(live.task_response_ok("/v1/compress", {}, {"compressed": "a", "kept": [], "tokens": {"before": 2, "after": 1}}))


if __name__ == "__main__":
    unittest.main()
