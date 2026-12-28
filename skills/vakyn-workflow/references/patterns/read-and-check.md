# Read and check: values out of a document, sums in code

**Use when** an app needs the values a document states, and they must add up before anything
is paid or booked: an invoice's supplier, number, due date, lines, tax and total; a purchase
order; an expense claim; a quote.
**Not when** the value is not in the text (an `estimate` question, or code computes it), or a
chat model already returned the values with quotes (check them with
[check each field](check-fields.md)).

The idea: **extract questions read each value with the text it came from, code does every sum,
and anything that does not add up goes to a person with that text.** The model reads; it never
adds.

## The request

[examples/read-invoice.request.json](../../examples/read-invoice.request.json): the invoice
text is the whole state (a string), so each `citation` indexes straight into it. One request:

| Question | Type | Reads |
|---|---|---|
| `supplier`, `invoice_number` | `span` | the text as written |
| `due_date` | `datetime` | `YYYY-MM-DD` |
| `subtotal`, `tax`, `total` | `number` | `$1,243.00` → `1243` |
| `line_amounts` | `list`, `item_type: number` | each line's amount, with its own confidence and citation |
| `charges_tax` | `noul` | tells "no tax charged" from "tax not found" |

No `evidence`: each extract answer already cites its text, which is what a person needs.

Answers from VAKYN v2 on a clean invoice (four lines, $1,243.00 subtotal, 8% tax): supplier
"Northwind Office Supply Co.", `NW-20417`, due `2026-12-31` (cited "December 31, 2026"),
subtotal 1243, tax 99.44, total 1342.44, all at 0.99 to 1.00; `charges_tax` 0.97. The lines came
back as 42, 420, 358, 430 and 35: all four lines, plus the unit price from "Printer paper, 10
cases at $42.00: $420.00" read as a line of its own (at 0.51).

**Known weak spot:** `list` can miss a line, or add one (a unit price read as a line amount),
on invoices and tables. The sum check catches both.

## The code

[examples/read_invoice.py](../../examples/read_invoice.py)

1. **One request** per invoice, all eight questions.
2. **Each value** must be found and read at `MIN_CONFIDENCE` (`0.8`, the starting value from
   [thresholds](../../../vakyn-check/references/thresholds.md#starting-values-and-sample-sizes)) or more;
   each line item too.
3. **Tax:** no tax amount counts as 0 only when `charges_tax` is under 0.2. A tax amount needs it
   over 0.8. Anything else goes to a person.
4. **Sums, with a one-cent tolerance:** the lines add up to the subtotal; subtotal plus tax is
   the total.
5. **Route:** every check passes → `auto_approve`; otherwise `person`, with each reason and the
   cited text and offsets (`invoice[start:end]` is checked to equal the cited text).

Run on three invoices, all three went to a person:

- **Clean:** it fails too, on the extra line: "line 1: read as 42 at 0.51, "$42.00" at
  232-238" and "5 lines sum to 1285.00, subtotal is 1243.00 ("$1,243.00" at 349-358)". The
  invoice is right; the reading added the unit price, and both checks show it.
- **Table with spaced columns** and an indented "weekend call-out surcharge" line with no
  quantity: all five lines read, plus the junction box's unit price (11.2, at 0.82, over the
  cut-off). The sum catches it: "6 lines sum to 839.80, subtotal is 828.60 ("828.60" at
  591-597)". The total was also read under the cut-off ("total: read as 886.6 at 0.79").
- **Total that does not add up** (services, "Sales tax: none", $664 subtotal, $684 due): tax
  read as no value (cited "none"), `charges_tax` 0.03, so tax is 0. All three lines read
  (504, 40, 120), and they add up to the subtotal; the total check finds the real error:
  "subtotal 664.00 + tax 0.00 = 664.00, total is 684.00 ("$684.00" at 345-352)". The $120 rush
  delivery line, read at 0.78, is reported too.

Before: "the amount charged on each line item" took unit prices and missed lines on all three.
Naming what counts as a line, "usually the last amount on the line", made every line come back;
a line with a quantity and a unit price can still give its unit price as an extra line, which
the sum check catches.

## Unsure path

Any reason → a person, with the values read so far and the cited text for each failed check.
Set `MIN_CONFIDENCE` from labeled invoices with `vakyn-check`. A table that keeps failing: send it as
one cell per line or as a JSON array; columns lined up with spaces can run text and numbers together.

## Common mistakes

- **Trusting the list.** A missed or extra line looks like a right answer. Always check the sum.
- **Asking the model to add.** "Is the total right?" as a question; sums and tax rates are code.
- **Treating no tax as 0 without asking.** "Tax not found" and "no tax charged" read the same
  as a `null`; the `noul` tells them apart.
- **Wrapping the text in an object.** Offsets count in the state as the model reads it; with
  `{"invoice": "..."}` they do not slice your invoice string. Send the document as the state
  string when code needs the offsets.
- **Auto-approving on confidence alone.** The table invoice above read a unit price as a line at
  0.82, over the cut-off; only the sum showed it.
