# Paperless conventions

How documents in this Paperless instance are filed, for people and for language models
answering questions from it. Give this file to a model as instructions (system prompt,
tool description or knowledge document) before it reads any documents: a model will not
find or infer these rules on its own.

The rules themselves live next to this file: `rules.yaml` (types, tags, fields, workflows,
mail rules) and `post_consume.py` (titles, dates and fields set after import).

## How to answer from these documents

- Use the **metadata first** (correspondent, document type, tags, custom fields, created
  date). Read the document text only for detail the metadata does not hold.
- **Never add up figures yourself.** Fetch the values (for example the `Amount` field of
  every Bill from one correspondent in a period) and total them with code or a tool.
- **Leave out** documents tagged **Superseded** from any total, and treat documents tagged
  **Working record** as calculations, not as originals from the sender.
- An untyped document has not been classified yet: say so rather than guessing its type.
- Monetary fields carry their currency. Do not add EUR, USD and GBP values together.

## Dates

- `created` is the document's own date: a bill's issue date, a statement's closing date,
  a payslip's payment date, a sale's trade date. It is not the upload date.
- `Period start` / `Period end` (custom fields) give the span a statement, bill or payslip
  covers. Use them, not `created`, for "what did I pay for X in 2025": a bill issued in
  January can cover December.
- `Tax year` (custom field) is set on payslips, share sale confirmations and Revenue
  documents.
- Dates in titles are ISO (`2026-10`, `2026-10-05`); periods in titles read
  `(18 Sep–13 Nov)`, with years only when the span crosses a year.

## Titles

| Kind | Title format | Example |
|---|---|---|
| Bank statement | `<Bank> Statement YYYY-MM (<period>)` | AIB Statement 2026-11 (18 Sep–13 Nov) |
| Utility bill | `<Supplier> <Gas/Electricity> Bill YYYY-MM (<period>)` | Flogas Gas Bill 2026-10 (7 Aug–2 Oct) |
| Broadband bill | `Pure Telecom Bill YYYY-MM` (billing month) | Pure Telecom Bill 2026-10 |
| Bin service | `Oxigen Bill YYYY-MM (<period of cover>)`, `Oxigen Receipt YYYY-MM` | Oxigen Bill 2026-09 (1 Sep 2026–28 Feb 2027) |
| Payslip | `<Employer> Payslip YYYY-MM` (pay period month) | Workday Payslip 2026-11 |
| Receipt (subscriptions) | `<Sender> Receipt YYYY-MM-DD` (date paid) | Anthropic Receipt 2026-11-26 |
| Mobile phone bill | `GoMo Bill YYYY-MM` (billing month); Period start/end = the monthly charge period | GoMo Bill 2026-03 |
| Mobile phone (prepaid) | `Lidl Connect Receipt YYYY-MM-DD` (date paid); Period start/end = the plan period paid for | Lidl Connect Receipt 2026-12-02 |
| Insurance | `<Insurer> <Kind> insurance - <document> YYYY` | Allianz Home insurance 2026-11 |
| Mortgage statement | `PTSB Mortgage statement YYYY`, or `YYYY (year to date)` | PTSB Mortgage statement 2025 |
| Share account statement | `E*TRADE Statement YYYY-MM`, `Morgan Stanley Statement YYYY-Qn` | Morgan Stanley Statement 2016-Q4 |
| Share sale | `<Broker> Sale WDAY YYYY-MM-DD (<shares> @ $<price>)` | E*TRADE Sale WDAY 2026-06-05 (43 @ $144.955) |
| Revenue | `Revenue <Document kind> <tax year>` | Revenue Tax Credit Certificate 2026 |
| Manual | `<Category> - <Brand Model>` | Guitar amplifier - Fender Tone Master FR-12 |
| ID document | `<Document> - <Person> YYYY-MM` (issue month; none for birth certificates) | Passport - Jane Doe 2025-04 |
| Warranty | `Warranty - <Brand product> YYYY-MM` (start month) | Warranty - Acme kettle 2026-03 |
| One-off documents | `<Category> - <Firm and detail> <date>` | Windows - Senator Windows contract 2023-09 |

## Document types

| Type | Meaning |
|---|---|
| Bill | A request to pay (utilities, broadband, bins). The payment itself is a Receipt or a bank line. |
| Receipt | Proof that a payment was made. |
| Invoice | An invoice or account statement from a tradesperson or shop. |
| Quote | A price offered, not a price paid. |
| Bank statement | A current account or card account statement. |
| Investment statement | A share account statement, plan summary or cash recap (E*TRADE, Morgan Stanley). |
| Trade confirmation | One share sale. |
| Mortgage | PTSB mortgage statements and letters. |
| Payslip | One month's pay. |
| Tax document | Revenue letters and certificates; the broker's W-8BEN. |
| Insurance | Policies, schedules, renewals and premium receipts. |
| Warranty | A product warranty or guarantee; Valid until is the last day it covers. |
| Contract, Employment letter, Certificate, Reference, Lease / Tenancy, Report / Plans, Correspondence, ID document, Manual | As named. |

## Custom fields

| Field | Unit and meaning |
|---|---|
| Amount | Total of a bill, receipt, invoice or quote, including VAT; for a share sale, the net proceeds. Currency shown with the value. |
| kWh, Unit rate (c/kWh) | Energy used on a gas or electricity bill; the rate is cents per kWh. |
| Gross pay, Net pay, On-call pay, Bonus, Travel ticket, BIK health, BIK dental | Payslip figures for that pay period, EUR. |
| Employee pension, Employer pension, AVC, Pension total | Payslip pension contributions for that period, EUR; total = employee + employer + AVC. |
| Tax balance | Revenue Statement of Liability: positive = refund due, negative = tax owed. |
| Base salary | Annual base salary on an employment contract or offer letter, EUR. |
| Manufacturer | Manuals: the brand. |
| Period start, Period end | Span covered by a statement, bill or payslip. |
| Tax year | Year a payslip, share sale or Revenue document belongs to. |
| Closing balance | Share account value at the end of the period (E*TRADE, Morgan Stanley), USD. Not set on bank or mortgage statements. |
| Loan balance | PTSB mortgage balance at the end of the statement, EUR (already net of repayments; the prepayment credit is separate). |

## Tags

| Tag | Meaning |
|---|---|
| Utilities | A utility bill or receipt. |
| Estimated read | A Flogas bill based on an estimated meter reading; its kWh and cost are corrected by a later bill. |
| No claims bonus | Proof of no-claims history for insurance. |
| Kitchen extension | Everything about the 2025 kitchen extension. |
| Sunnyside | About the house at Sunnyside (the home). |
| Employment, Education, Rental history | As named. |
| Superseded | Replaced by a later document; leave out of totals. |
| Working record | Prepared from other documents (a calculation or summary); not an original. |

## Senders that need explaining

- **PTSB** = Permanent TSB, the mortgage lender. Its letters mention Irish Life (life cover
  partner); they are still PTSB documents.
- **E*TRADE** (from 2023) and **Morgan Stanley** (StockPlan Connect, 2014-2020) both hold
  Workday restricted stock (RSUs). Their documents mention Workday; the employer's own
  documents are under **Workday**.
- **Flogas** supplies gas and electricity; **Oxigen** collects bins; **Pure Telecom** is
  broadband; **GoMo** and **Lidl Connect** are mobile phone plans (receipts are issued by its operator,
  1GLOBAL; Amount is what was paid, after any discount).
- **Revenue** = the Irish tax authority.

## Pitfalls

- PTSB mortgage statements have a **Prepayment (CR)** column beside the **Current Loan
  Balance**; the `Loan balance` field holds the latter. Prepayments held as a credit do not
  reduce it. The statements do not print the interest rate: it is in a note on the loan
  details letter.
- E*TRADE's own Gains & Losses spreadsheet labels the proceeds column "Gain/Loss"; the
  real gain or loss is "Adjusted Gain/Loss".
- Flogas bills with the Estimated read tag overstate or understate use; the next actual
  read corrects it (sometimes with negative kWh).
- Several kitchen statements exist for one job: they are successive versions; only the
  last is current (earlier ones are tagged Superseded).

## Valid until (2026-12-04)

Date field: the last day a policy, certificate, ID document or warranty covers. Set by
`post_consume.py` for documents of type Insurance, Certificate, ID document or Warranty
(and any whose text says "valid until"): from the text ("Valid until", "Expiry date",
"Renewal date", "Period of insurance … to …"), else for Allianz policies the day before the
receipt's anniversary. Documents filed earlier: `backfill_valid_until.py` (dry run first).
Set it by hand where neither finds it. paperless-mcp's `renewals` lists what is due.

## Tests

`tests/test_rules.py` checks the workflows and post_consume.py against synthetic
documents in each supplier's layout (no real figures: this repo is public). It runs on
every pull request that touches `rules/`. When a supplier changes its layout or file
name, add the new layout there first, then fix the rule until it passes.
