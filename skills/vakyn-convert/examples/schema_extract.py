"""A whole Pydantic output schema read in one call: POST /v1/extract.

For a schema whose fields are mostly read from the text (an invoice, a form, a contract), not judged.
Code turns the Pydantic model into the JSON Schema subset /v1/extract takes, VAKYN reads every field with
the text it came from, and code rebuilds the same model. Free-text fields stay with the chat model.

    python3 schema_extract.py            # writes invoice-schema.extract.json, sends nothing
    python3 schema_extract.py --send     # also sends it (needs VAKYN_API_KEY) and rebuilds the Invoice

Needs pydantic 2. VAKYN_BASE_URL is optional (default https://api.vakyn.com).
Subset: https://vakyn.com/docs/extract/schema
"""

import json
import os
import pathlib
import sys
import urllib.request
from datetime import date, timedelta
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, ValidationError

HERE = pathlib.Path(__file__).parent
BASE_URL = os.environ.get("VAKYN_BASE_URL", "https://api.vakyn.com")
THRESHOLD = 0.8  # starting value; set it from labeled cases (check skill, thresholds)


# ---- the app's schema, unchanged --------------------------------------------------------------

class Currency(str, Enum):
    USD = "USD"
    EUR = "EUR"
    GBP = "GBP"


class Supplier(BaseModel):
    name: str = Field(description="The name of the supplier")
    vat_id: Optional[str] = Field(None, description="The supplier's VAT number")


class Invoice(BaseModel):
    invoice_number: str = Field(description="The invoice number")
    issued: date = Field(description="The date the invoice was issued")
    total: float = Field(description="The total amount due")
    currency: Currency = Field(description="The currency of the total")
    tax_charged: bool = Field(description="Does the invoice charge VAT or sales tax?")
    payment_terms: Optional[timedelta] = Field(None, description="How long the customer has to pay")
    supplier: Supplier
    line_amounts: list[float] = Field(description="The amount of every line item, in order")
    summary: str = Field(description="One sentence for the bookkeeper about what was bought")


# Fields a person reads: written by the chat model, never sent to /v1/extract (a string field is read
# as text copied from the document, so a summary would come back as a copied sentence).
KEEP_WITH_CHAT_MODEL = {"summary"}

DOCUMENT = (
    "INVOICE 2026-0417\n"
    "Northwind Joinery Ltd, VAT GB 284 1193 07\n"
    "Bill to: Alder Street Bakery\n"
    "Date: 3 December 2026\n"
    "Oak counter top, fitted: 1,840.00\n"
    "Shelving, 4 units: 360.00\n"
    "Delivery: 45.00\n"
    "Total due: GBP 2,245.00 (no VAT charged, supplier below threshold)\n"
    "Payment within 14 days of the invoice date."
)


# ---- schema → the /v1/extract subset ------------------------------------------------------------

KEYS = ("type", "description", "enum", "format", "minimum", "maximum")


def fit(node: dict, defs: dict, name: str, depth: int = 0) -> dict:
    """One field of a Pydantic JSON Schema → the subset. Raises ValueError on what the subset can't hold."""
    if "$ref" in node:  # Pydantic puts nested models and Enum classes in $defs
        node = {**defs[node["$ref"].rsplit("/", 1)[-1]], **{k: v for k, v in node.items() if k != "$ref"}}
    if isinstance(node.get("type"), list):  # JSON Schema nullable type list, e.g. ["string", "null"]
        non_null = [t for t in node["type"] if t != "null"]
        if len(non_null) != 1:
            raise ValueError(f"{name}: a union of several types; pick one type for this field")
        node = {**node, "type": non_null[0]}
    for bad in ("allOf", "oneOf", "not", "if", "patternProperties"):
        if bad in node:
            raise ValueError(f"{name}: {bad} is not supported by /v1/extract")
    if "anyOf" in node:  # Optional[X]: keep X; a value the document lacks comes back as null anyway
        kinds = [n for n in node["anyOf"] if n.get("type") != "null"]
        if len(kinds) == 2:
            # Pydantic's Decimal schema is number + string (with or without pattern); reject int|str, float|bool, etc.
            nums = [n for n in kinds if n.get("type") == "number"]
            strs = [n for n in kinds if n.get("type") == "string"]
            if len(nums) == 1 and len(strs) == 1:
                kinds = nums
        if len(kinds) != 1:
            raise ValueError(f"{name}: a union of several types; pick one type for this field")
        rest = {k: v for k, v in node.items() if k not in ("anyOf", "default")}
        return fit({**kinds[0], **rest}, defs, name, depth)
    out = {k: node[k] for k in KEYS if k in node}
    if node.get("type") == "object" or "properties" in node:
        if depth >= 1:
            raise ValueError(f"{name}: objects nest one level at most; flatten it")
        if not isinstance(node.get("properties"), dict):
            raise ValueError(f"{name}: objects must declare properties (dicts/maps are not supported)")
        out["type"] = "object"
        out["properties"] = {k: fit(v, defs, f"{name}.{k}", depth + 1) for k, v in node["properties"].items()}
    if node.get("type") == "array":
        items = node.get("items") or {"type": "string"}
        if "$ref" in items:
            items = {**defs[items["$ref"].rsplit("/", 1)[-1]], **{k: v for k, v in items.items() if k != "$ref"}}
        if items.get("type") == "object" or "properties" in items:
            raise ValueError(f"{name}: arrays of objects are not supported; send each row as its own document")
        item_fit = fit(items, defs, f"{name}[]", depth + 1)
        if item_fit.get("type") in ("object", "array", "boolean") or "enum" in item_fit:
            raise ValueError(f"{name}: arrays of {item_fit.get('type') or 'enum'} are not supported; "
                              "send each row as its own document")
        if item_fit.get("type") == "integer" and "minimum" in item_fit and "maximum" in item_fit:
            if 2 <= item_fit["maximum"] - item_fit["minimum"] + 1 <= 10:
                raise ValueError(f"{name}: arrays of bounded-score integers are not supported")
        out["items"] = item_fit
    return out


def extract_schema(model: type[BaseModel], keep: set[str]) -> dict:
    raw = model.model_json_schema()
    defs = raw.get("$defs", {})
    props = {k: fit(v, defs, k) for k, v in raw["properties"].items() if k not in keep}
    return {"type": "object", "properties": props}


# ---- the call and the rebuild -------------------------------------------------------------------

def send(body: dict) -> dict:
    req = urllib.request.Request(
        f"{BASE_URL}/v1/extract",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {os.environ['VAKYN_API_KEY']}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def write_summary(document: str) -> str:
    """Stub: the app's existing chat-model call writes the free-text field, as before."""
    return "Oak counter top, shelving and delivery from Northwind Joinery."


def confidence(field: dict) -> float:
    """A field's confidence; for a list, the lowest of its items (no items: 0)."""
    if "confidence" in field:
        return field["confidence"]
    return min((i.get("confidence", 0) for i in field.get("items") or []), default=0)


def _missing_required(model_cls: type[BaseModel], data: dict, prefix: str = "") -> list[str]:
    missing = []
    for name, finfo in model_cls.model_fields.items():
        if name in KEEP_WITH_CHAT_MODEL and not prefix:
            continue
        path = f"{prefix}{name}"
        val = data.get(name) if isinstance(data, dict) else None
        ann = finfo.annotation
        if isinstance(val, dict) and isinstance(ann, type) and issubclass(ann, BaseModel):
            missing.extend(_missing_required(ann, val, f"{path}."))
        elif val is None and finfo.is_required():
            missing.append(path)
    return missing


def rebuild(answer: dict, document: str) -> tuple[Optional[Invoice], list[str]]:
    data, fields = answer["data"], answer["fields"]
    unsure = [name for name, f in fields.items() if confidence(f) < THRESHOLD]
    unsure += [
        name for name, f in fields.items()
        if any(i.get("value") is None for i in (f.get("items") or []))
    ]
    unsure += _missing_required(Invoice, data)
    # Code checks what must add up: a missed or misread line shows here.
    # For taxed invoices, add subtotal/tax fields and check sum(lines) + tax == total.
    lines = data.get("line_amounts") or []
    if data.get("total") is not None and not data.get("tax_charged") and abs(sum(lines) - data["total"]) > 0.005:
        unsure.append("line_amounts (lines do not sum to the total)")
    try:
        invoice = Invoice.model_validate({**data, "summary": write_summary(document)})
    except ValidationError as e:
        return None, sorted(set(unsure + [f"schema: {err['loc']}" for err in e.errors()]))
    return invoice, sorted(set(unsure))


def main() -> None:
    body = {"document": DOCUMENT, "schema": extract_schema(Invoice, KEEP_WITH_CHAT_MODEL)}
    out = HERE / "invoice-schema.extract.json"
    out.write_text(json.dumps(body, indent=2) + "\n")
    print(f"wrote {out.name}: {len(body['schema']['properties'])} fields, kept with the chat model: "
          f"{', '.join(sorted(KEEP_WITH_CHAT_MODEL))}")
    if "--send" not in sys.argv:
        return
    answer = send(body)
    for name, f in answer["fields"].items():
        where = (f.get("citation") or {}).get("text") or f.get("probabilities") or f.get("items")
        print(f"  {name:16} {confidence(f):<5} {where}")
    invoice, unsure = rebuild(answer, DOCUMENT)
    print("model  :", answer.get("model"))
    print("invoice:", invoice.model_dump(mode="json") if invoice else None)
    print("to a person or the chat model:", unsure or "nothing")


if __name__ == "__main__":
    main()
