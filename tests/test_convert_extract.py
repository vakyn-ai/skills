"""convert/examples/schema_extract.py: the Pydantic → /v1/extract subset, and the rebuild.

Offline: no call is made. The answer below is a hand-written stand-in in the documented response shape,
used only to test the rebuild code; it is not a VAKYN answer and is never quoted.
"""

import importlib.util
import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "skills" / "vakyn-convert" / "examples"

try:
    import pydantic  # noqa: F401
    HAVE_PYDANTIC = True
except ImportError:
    HAVE_PYDANTIC = False

UNSUPPORTED = ("oneOf", "anyOf", "allOf", "not", "pattern", "$ref", "patternProperties", "if", "$defs")


def load():
    spec = importlib.util.spec_from_file_location("schema_extract", EXAMPLES / "schema_extract.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def walk(node, depth=0):
    yield node, depth
    for child in (node.get("properties") or {}).values():
        yield from walk(child, depth + 1)
    if isinstance(node.get("items"), dict):
        yield from walk(node["items"], depth + 1)


@unittest.skipUnless(HAVE_PYDANTIC, "pydantic not installed")
class SchemaExtract(unittest.TestCase):
    def setUp(self):
        self.mod = load()
        self.schema = self.mod.extract_schema(self.mod.Invoice, self.mod.KEEP_WITH_CHAT_MODEL)

    def test_saved_request_is_what_the_script_builds(self):
        saved = json.loads((EXAMPLES / "invoice-schema.extract.json").read_text())
        self.assertEqual(saved, {"document": self.mod.DOCUMENT, "schema": self.schema})

    def test_schema_fits_the_subset(self):
        self.assertNotIn("summary", self.schema["properties"])
        for node, depth in walk(self.schema):
            for key in UNSUPPORTED:
                self.assertNotIn(key, node)
            self.assertNotIsInstance(node.get("type"), list)
            if node.get("type") == "object" and node is not self.schema:
                self.assertLessEqual(depth, 1)
        self.assertEqual(self.schema["properties"]["issued"]["format"], "date")
        self.assertEqual(self.schema["properties"]["payment_terms"]["format"], "duration")
        self.assertEqual(self.schema["properties"]["currency"]["enum"], ["USD", "EUR", "GBP"])
        self.assertEqual(self.schema["properties"]["line_amounts"]["items"], {"type": "number"})

    def test_refuses_what_the_subset_cannot_hold(self):
        from pydantic import BaseModel

        class Row(BaseModel):
            sku: str

        class Order(BaseModel):
            rows: list[Row]

        with self.assertRaisesRegex(ValueError, "each row as its own document"):
            self.mod.extract_schema(Order, set())

    def test_decimal_and_optional_become_plain_types(self):
        from decimal import Decimal
        from typing import Optional

        from pydantic import BaseModel

        class Payment(BaseModel):
            amount: Decimal
            reference: Optional[str] = None

        props = self.mod.extract_schema(Payment, set())["properties"]
        self.assertEqual(props["amount"]["type"], "number")
        self.assertEqual(props["reference"]["type"], "string")

    def test_rebuild(self):
        cite = lambda t: {"start": 0, "end": len(t), "text": t}  # noqa: E731
        data = {"invoice_number": "2026-0417", "issued": "2026-12-03", "total": 2245.0, "currency": "GBP",
                "tax_charged": False, "payment_terms": "P14D",
                "supplier": {"name": "Northwind Joinery Ltd", "vat_id": "GB 284 1193 07"},
                "line_amounts": [1840.0, 360.0, 45.0]}
        fields = {k: {"confidence": 0.95, "citation": cite("x")} for k in
                  ("invoice_number", "issued", "total", "payment_terms", "supplier.name", "supplier.vat_id")}
        fields["currency"] = {"confidence": 0.97, "probabilities": {"USD": 0.01, "EUR": 0.02, "GBP": 0.97}}
        fields["tax_charged"] = {"confidence": 0.9, "probabilities": {"true": 0.1, "false": 0.9}}
        fields["line_amounts"] = {"items": [{"value": v, "confidence": 0.9, "citation": cite("x")}
                                            for v in data["line_amounts"]]}
        invoice, unsure = self.mod.rebuild({"data": data, "fields": fields}, self.mod.DOCUMENT)
        self.assertEqual(unsure, [])
        self.assertEqual(invoice.payment_terms.days, 14)
        self.assertEqual(invoice.currency.value, "GBP")

        data["line_amounts"] = [1840.0, 360.0]  # a missed line
        fields["supplier.vat_id"]["confidence"] = 0.4
        _, unsure = self.mod.rebuild({"data": data, "fields": fields}, self.mod.DOCUMENT)
        self.assertIn("supplier.vat_id", unsure)
        self.assertTrue(any(u.startswith("line_amounts") for u in unsure))

        # Taxed invoice must not trigger a false subtotal != total mismatch.
        taxed = {**data, "tax_charged": True, "line_amounts": [100.0], "total": 120.0}
        taxed_fields = {**fields, "supplier.vat_id": {"confidence": 0.95, "citation": cite("x")},
                        "line_amounts": {"items": [{"value": 100.0, "confidence": 0.95, "citation": cite("x")}]}}
        _, unsure = self.mod.rebuild({"data": taxed, "fields": taxed_fields}, self.mod.DOCUMENT)
        self.assertFalse(any(u.startswith("line_amounts") for u in unsure))

        # Nested required field missing must be reported in unsure.
        missing_nested = {**data, "line_amounts": [1840.0, 360.0, 45.0],
                          "supplier": {"name": None, "vat_id": "GB 1"}}
        _, unsure = self.mod.rebuild({"data": missing_nested, "fields": fields}, self.mod.DOCUMENT)
        self.assertIn("supplier.name", unsure)

        # Unparsed list item (value=None) must flag line_amounts as unsure even with high confidence.
        bad_item_fields = {**fields, "supplier.vat_id": {"confidence": 0.95, "citation": cite("x")},
                           "line_amounts": {"items": [{"value": None, "confidence": 0.95, "citation": cite("bad")}]}}
        _, unsure = self.mod.rebuild({"data": {**data, "line_amounts": []}, "fields": bad_item_fields}, self.mod.DOCUMENT)
        self.assertIn("line_amounts", unsure)

    def test_fit_rejects_unions_maps_bad_arrays_and_handles_type_list(self):
        from typing import Union

        from pydantic import BaseModel, Field

        class MixedUnion(BaseModel):
            code: Union[int, str]

        class DictModel(BaseModel):
            meta: dict[str, str]

        class EnumList(BaseModel):
            currencies: list[self.mod.Currency]

        class BoolList(BaseModel):
            flags: list[bool]

        class ScoreList(BaseModel):
            ratings: list[int] = Field(default_factory=list)

        for cls in (MixedUnion, DictModel, EnumList, BoolList):
            with self.subTest(model=cls.__name__):
                with self.assertRaises(ValueError):
                    self.mod.extract_schema(cls, set())

        # Direct JSON Schema checks: allOf rejected, nullable type list normalized, bounded int array rejected.
        with self.assertRaises(ValueError):
            self.mod.fit({"allOf": [{"type": "string"}]}, {}, "x")
        self.assertEqual(self.mod.fit({"type": ["string", "null"]}, {}, "x"), {"type": "string"})
        with self.assertRaises(ValueError):
            self.mod.fit({"type": "array", "items": {"type": "integer", "minimum": 1, "maximum": 5}}, {}, "scores")


if __name__ == "__main__":
    unittest.main()
