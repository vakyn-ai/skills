"""Read an invoice's values with extract questions, then check them in code: the lines sum to the
subtotal, subtotal plus tax is the total, every value was read with enough confidence. A clean
invoice is approved; any other goes to a person with the reasons and the text each value came from.

Standard library only, nothing to install. Needs VAKYN_API_KEY; VAKYN_BASE_URL is optional (default
https://api.vakyn.com); VAKYN_MODEL is optional (left out, vakyn-latest answers).
"""

import json
import os
import urllib.request

MIN_CONFIDENCE = 0.8        # starting value; set yours with check
CENT = 0.01                 # rounding tolerance for the sums
TAX_YES, TAX_NO = 0.8, 0.2  # cut-offs for the charges_tax noul
BASE_URL = os.environ.get("VAKYN_BASE_URL", "https://api.vakyn.com")
MODEL = os.environ.get("VAKYN_MODEL")

QUESTIONS = {
    "supplier": {"type": "span", "instructions": "The name of the company that issued the invoice"},
    "invoice_number": {"type": "span", "instructions": "The invoice number"},
    "due_date": {"type": "datetime", "instructions": "The date the payment is due"},
    "line_amounts": {"type": "list", "item_type": "number",
                     "instructions": "Every charge on the invoice that has its own line (goods, services, fees, "
                                     "delivery): the amount that line adds to the subtotal, usually the last "
                                     "amount on the line. Not unit prices, not the subtotal, tax or total"},
    "subtotal": {"type": "number", "instructions": "The subtotal: the line items added up, before tax"},
    "tax": {"type": "number", "instructions": "The sales tax amount charged"},
    "total": {"type": "number", "instructions": "The total amount due"},
    "charges_tax": {"type": "noul", "instructions": "Does the invoice charge sales tax?"},
}


def decide(state, questions: dict, timeout: float = 60.0) -> dict:
    """POST /v1/systemone; returns the answers by question name."""
    body = {"state": state, "questions": questions}
    if MODEL:
        body["model"] = MODEL
    req = urllib.request.Request(
        f"{BASE_URL}/v1/systemone",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {os.environ['VAKYN_API_KEY']}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)["answers"]


def cited(invoice: str, a: dict) -> str:
    """The text a value was read from, checked against the invoice by its offsets."""
    c = a.get("citation")
    if not c:
        return "no text cited"
    where = f'"{c["text"]}" at {c["start"]}-{c["end"]}'
    return where if invoice[c["start"]:c["end"]] == c["text"] else where + " (offsets do not match the invoice)"


def review(invoice: str) -> tuple[str, dict, list[str]]:
    """Returns (route, values, reasons). The model reads the values; code adds them up."""
    a = decide(invoice, QUESTIONS)  # the invoice text is the state, so citations index into it
    values, reasons = {}, []

    def read(name, ans):
        if ans["value"] is None:
            reasons.append(f"{name}: not found")
        elif ans["confidence"] < MIN_CONFIDENCE:
            reasons.append(f"{name}: read as {ans['value']} at {ans['confidence']:.2f}, {cited(invoice, ans)}")
        return ans["value"]

    for name in ("supplier", "invoice_number", "due_date", "subtotal", "total"):
        values[name] = read(name, a[name])

    # No tax amount is right only when the invoice says it charges none.
    p, tax = a["charges_tax"]["noul"], a["tax"]
    if p <= TAX_NO and tax["value"] is None:
        values["tax"] = 0.0
    elif p >= TAX_YES and tax["value"] is not None:
        values["tax"] = read("tax", tax)
    else:
        values["tax"] = None
        reasons.append(f"tax: amount {tax['value']} but charges_tax {p:.2f}, {cited(invoice, tax)}")

    items = a["line_amounts"].get("items") or []
    values["lines"] = [read(f"line {i}", item) for i, item in enumerate(items, 1)]

    sub, total = values["subtotal"], values["total"]
    if sub is not None and None not in values["lines"]:
        lines_sum = sum(values["lines"])
        if abs(lines_sum - sub) > CENT:  # list can miss lines on invoices and tables: this catches it
            reasons.append(f"{len(items)} lines sum to {lines_sum:.2f}, subtotal is {sub:.2f} "
                           f"({cited(invoice, a['subtotal'])})")
    if None not in (sub, values["tax"], total) and abs(sub + values["tax"] - total) > CENT:
        reasons.append(f"subtotal {sub:.2f} + tax {values['tax']:.2f} = {sub + values['tax']:.2f}, "
                       f"total is {total:.2f} ({cited(invoice, a['total'])})")
    return ("auto_approve" if not reasons else "person"), values, reasons


INVOICES = {
    "clean": """INVOICE
Northwind Office Supply Co.
1200 Harbor Way, Springfield

Invoice number: NW-20417
Invoice date: December 1, 2026
Due date: December 31, 2026
Bill to: Lumen Dental Group, 48 Alder St, Springfield

Printer paper, 10 cases at $42.00: $420.00
Toner cartridge, 4 at $89.50: $358.00
Desk chairs, 2 at $215.00: $430.00
Delivery: $35.00

Subtotal: $1,243.00
Sales tax (8%): $99.44
Total due: $1,342.44

Payment terms: net 30.""",
    "table": """BRIGHTLINE ELECTRICAL LTD                    INVOICE INV-88213
Date issued: 2026-12-05                      Payment due: 2027-01-04
Bill to: Cedar Row Apartments

Description                       Qty   Unit price     Amount
Cable tray, 3 m                    12        18.75     225.00
Junction box IP65                   8        11.20      89.60
Labour (hours)                      6        65.00     390.00
  weekend call-out surcharge                            75.00
Cable glands M20 (pack of 50)       2        24.50      49.00

Subtotal                                               828.60
Sales tax 7%                                            58.00
TOTAL USD                                              886.60""",
    "wrong_total": """Kestrel Translation Services
Invoice #KT-2026-118
To: Harbor Legal LLP
Issued 10 December 2026. Payment due 9 January 2027.

Translation of lease agreement, German to English (4,200 words): $504.00
Certified copy fee: $40.00
Rush delivery (48 hours): $120.00

Subtotal: $664.00
Sales tax: none (translation services are not taxable)
Amount due: $684.00""",
}

if __name__ == "__main__":
    for name, invoice in INVOICES.items():
        route, values, reasons = review(invoice)
        print(f"{name}: {route} {values}")
        for reason in reasons:
            print(f"  - {reason}")
