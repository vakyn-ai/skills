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
subtotal 1243, tax 99.44, total 1342.44, all at 0.99 to 1.00; `charges_tax` 0.98. The lines came
back as 420, 358 and 430: the fourth line, "Delivery: $35.00", was missed.

**Known weak spot:** `list` can miss lines on invoices and tables. The sum check catches it.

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

- **Clean:** "3 lines sum to 1208.00, subtotal is 1243.00 ("$1,243.00" at 349-358)". The
  missed delivery line, caught by the sum.
- **Table with spaced columns** and an indented "weekend call-out surcharge" line with no
  quantity: all five lines read (225, 89.6, 390, 75, 49), sum right, but "line 4: read as 75 at
  0.73" is under the cut-off.
- **Total that does not add up** (services, "Sales tax: none", $664 subtotal, $684 due): tax
  read as no value (cited "none"), `charges_tax` 0.01, so tax is 0. Reasons: the lines sum to
  544.00 (the $120 rush delivery line was missed), and "subtotal 664.00 + tax 0.00 = 664.00,
  total is 684.00". The real error is reported next to the missed line, so the person sees both.

Before: "the amount charged on each line item" took a unit price ($42.00 at 0.57) and missed lines
on all three. Naming what counts as a line, "usually the last amount on the line", fixed the unit
price and the table, not the delivery lines.

## Unsure path

Any reason → a person, with the values read so far and the cited text for each failed check.
Set `MIN_CONFIDENCE` from labeled invoices with `vakyn-check`. A table that keeps failing: send it as
one cell per line or as a JSON array; columns lined up with spaces can run text and numbers together.

## Common mistakes

- **Trusting the list.** A missed line looks like a right answer. Always check the sum.
- **Asking the model to add.** "Is the total right?" as a question; sums and tax rates are code.
- **Treating no tax as 0 without asking.** "Tax not found" and "no tax charged" read the same
  as a `null`; the `noul` tells them apart.
- **Wrapping the text in an object.** Offsets count in the state as the model reads it; with
  `{"invoice": "..."}` they do not slice your invoice string. Send the document as the state
  string when code needs the offsets.
- **Auto-approving on confidence alone.** The clean invoice above had every value over the
  cut-off and was still missing a line.
