# Finishes Flogas/Oxigen bill, AIB/Revolut statement and Revenue titles after import (run by post_consume.sh through
# "manage.py shell", so it uses Paperless's own database access).
#
# - Date: Paperless dates a Flogas bill from the first date in its text, the start
#   of the billing period, about two months early. The issue date is in the file
#   name, so take it from there:
#     gas          FGNG_<account>_<invoice>_DD-MM-YYYY_..PDF
#     electricity  YYYYMMDD_CUS<account>_InvoiceElec_<invoice>_..PDF
# - Title: "Flogas Gas Bill 2026-10 (7 Aug–2 Oct)", the billing period read from
#   the bill's "Billing Period dd/mm/yyyy – dd/mm/yyyy" line. Without that line
#   the period is left off.
# AIB statements ("Statement of Account with Allied Irish Banks"): their
#   "Date of Statement" box does not come through in the text, so a statement is
#   dated by its last transaction and titled with the period from its "Balance
#   Forward" date: "AIB Statement 2025-04 (19 Mar–28 Apr)". The 17 statements in
#   prod (2026-11-27) chain end to end that way.
# Revolut statements: the period is in the file name
#   (account-statement_2017-05-01_2026-11-27_en-us_<id>.pdf), the currency opens
#   the text ("EUR Statement"): "Revolut EUR Statement 2026-11 (1 May 2017–27 Nov 2026)",
#   dated by the period's end.
# Revenue documents: kind and tax year from the file name
#   (Tax_Credit_Certificate_2021_<n>.pdf -> "Revenue Tax Credit Certificate 2021");
#   the date stays the issue date Paperless read from the letter.
# Oxigen bills: Paperless dates them from the bin calendar on the page; the real
#   date is the "Payment Request Date". Title "Oxigen Bill 2026-03", plus the
#   "Period Of Cover" when both of its dates read cleanly (OCR often garbles the end).
# Workday payslips from 2024 (<employee id>.IRL.MM.YYYY_<n>.pdf) say "payslip" nowhere, so
#   they are typed Payslip here, dated by the Payment Date and titled by the pay
#   period's month: "Workday Payslip 2026-06" (workday_payslip()).
# Pure Telecom bills: by billing period, not bill date (pure_title()).
# Manuals: Manufacturer field and upload date (finish_manual()).
# Allianz: "Allianz Home insurance 2026-11" by policy kind and receipt date (allianz_title()).
# Irish Life: yearly protection statements titled by year (irish_life_title()).
# Stripe receipts (Anthropic, Eight Sleep, Glossika): by payment date, Amount in its currency.
# PTSB mortgage statements: "Statement Year: 2025" in the transaction history; copies
#   requested online open with a cover letter dated the request day, so a past year is
#   dated 31 December and titled "PTSB Mortgage statement 2025"; the current year's is
#   year to date, dated by the letter (ptsb_title()).
# Morgan Stanley StockPlan Connect (Workday shares, 2014-2020): quarterly account
#   statements and plan summaries by their period, sale confirmations by trade date with
#   Amount = net USD, the W-8BEN by the date in its file name (morgan_stanley_title()).
# E*TRADE (Workday shares): dated by the MMDDYY in the file name (Paperless reads the
#   US dates in the text day-first); statements, the yearly cash recap and sale
#   confirmations titled apart; a sale's Amount is its Net Amount in USD (etrade_title()).
# Figures (custom fields): see bill_figures() below. Flogas bills read from an
#   estimated meter reading get the "Estimated read" tag (estimated_read()).
# Anything else is left untouched. Checked against all 24 Flogas bills in prod
# (2026-11-27): every one has the line, and the periods join up end to end.
import datetime
import os
import re

from documents.models import Document

MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
GAS = re.compile(r"^FGNG_\d+_\d+_(\d{2})-(\d{2})-(\d{4})_", re.I)
# Electricity, and gas from Dec 2026 on: "20261214_CUS…_InvoiceGas_INV…_flri.PDF" (gas used to be FGNG_…).
ELEC = re.compile(r"^(\d{4})(\d{2})(\d{2})_CUS\d+_Invoice(Elec|Gas)_", re.I)
D = r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})"
PERIOD = re.compile(r"Billing\s*Period[^0-9]{0,30}" + D + r"\s*(?:-|–|to)\s*" + D, re.I)


def flogas_title(original_filename, content):
    """Returns (issue_date, title) for a Flogas bill, or None if it is not one."""
    m = GAS.match(original_filename or "")
    if m:
        kind, issued = "Gas", datetime.date(int(m[3]), int(m[2]), int(m[1]))
    else:
        m = ELEC.match(original_filename or "")
        if not m:
            return None
        kind = "Gas" if m[4].lower() == "gas" else "Electricity"
        issued = datetime.date(int(m[1]), int(m[2]), int(m[3]))
    title = f"Flogas {kind} Bill {issued:%Y-%m}"
    p = PERIOD.search(content or "")
    if p and 1 <= int(p[2]) <= 12 and 1 <= int(p[5]) <= 12:
        y1 = p[3] if len(p[3]) == 4 else "20" + p[3]
        y2 = p[6] if len(p[6]) == 4 else "20" + p[6]
        a, b = f"{int(p[1])} {MON[int(p[2]) - 1]}", f"{int(p[4])} {MON[int(p[5]) - 1]}"
        title += f" ({a}–{b})" if y1 == y2 else f" ({a} {y1}–{b} {y2})"
    return issued, title


AIB_MARK = "statement of account with allied irish banks"
TEXT_DATE = re.compile(r"\b(\d{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* (\d{4})\b", re.I)


def aib_title(content):
    """Returns (statement_date, title) for an AIB statement, or None."""
    text = re.sub(r"\s+", " ", content or "")
    # Spaces removed: newer e-statements are letter-spaced ("St at ement of Account w it h").
    if AIB_MARK.replace(" ", "") not in text.lower().replace(" ", ""):
        return None
    dates = []
    for d, m, y in TEXT_DATE.findall(text):
        try:
            dates.append(datetime.date(int(y), MON.index(m[:3].title()) + 1, int(d)))
        except ValueError:
            continue
    if not dates:
        return None
    first, last = min(dates), max(dates)
    a, b = f"{first.day} {MON[first.month - 1]}", f"{last.day} {MON[last.month - 1]}"
    span = f"{a}–{b}" if first.year == last.year else f"{a} {first.year}–{b} {last.year}"
    return last, f"AIB Statement {last:%Y-%m} ({span})"


REVOLUT_FILE = re.compile(r"^account-statement_(\d{4})-(\d{2})-(\d{2})_(\d{4})-(\d{2})-(\d{2})_", re.I)


def revolut_title(original_filename, content):
    """Returns (end_date, title) for a Revolut statement, or None."""
    m = REVOLUT_FILE.match(original_filename or "")
    if not m:
        return None
    first = datetime.date(int(m[1]), int(m[2]), int(m[3]))
    last = datetime.date(int(m[4]), int(m[5]), int(m[6]))
    cur = re.match(r"\s*([A-Z]{3}) Statement", content or "")
    a, b = f"{first.day} {MON[first.month - 1]}", f"{last.day} {MON[last.month - 1]}"
    span = f"{a}–{b}" if first.year == last.year else f"{a} {first.year}–{b} {last.year}"
    return last, f"Revolut {cur[1] + ' ' if cur else ''}Statement {last:%Y-%m} ({span})"


REVENUE_FILE = re.compile(r"^(.*)_((?:19|20)\d\d)_\d+(?:\.pdf)?$", re.I)
UPPER = {"lpt", "paye", "usc", "vht", "ppsn"}
SMALL = {"of", "and", "for", "to", "the"}


def revenue_title(original_filename):
    """Returns the title for a Revenue download, or None."""
    m = REVENUE_FILE.match(original_filename or "")
    if not m:
        return None
    words = [w for w in re.sub(r"_eng_.*$", "", m[1], flags=re.I).split("_") if w]
    kind = " ".join(w.upper() if w.lower() in UPPER else w.lower() if i and w.lower() in SMALL
                    else w[:1].upper() + w[1:].lower() for i, w in enumerate(words))
    return f"Revenue {kind} {m[2]}"


# The account number sits between the label and the date: allow anything short.
OX_DATE = re.compile(r"Payment\s*Request\s*Date.{0,60}?\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\s+(\d{4})", re.I)
# The period follows "Service Charge" ("1 Mar 2026 - 31 Aug 2026" or "01 Sep 2025 to
# 28 Feb 2026"), then the half-year's price ("Charge €219.00", "€219.00", "€204"); OCR of
# image-only requests can garble the period, so bill_figures reads the price on its own.
OX_PERIOD = re.compile(r"Service\s*Charge\s*(\d{1,2})\s+([A-Za-z]{3,9})\s+(\d{4})\s*(?:[-–]|to)\s*"
                       r"(\d{1,2})\s+([A-Za-z]{3,9})\s+(\d{4})\s*(?:Charge\s*)?€\s?(\d+(?:[.,]\d{2})?)", re.I)
# Payment receipts (paid online): "PAYMENT RECEIPT ... Payment Received: € 198.00 ...
# Date Received: 7 Mar 2024 19:12". Titled "Oxigen Receipt 2024-03", dated by payment.
OX_RECEIPT = re.compile(r"Date\s*Received:\s*(\d{1,2})\s+([A-Za-z]{3,9})\s+(\d{4})", re.I)


# Pure Telecom bills: dated and titled by their "Billing Period <Month> <yyyy>" line,
# not the bill date (the bill of 8 Apr is for March): "Pure Telecom Bill 2026-03",
# dated the 1st of that month.
PURE_PERIOD = re.compile(r"Billing Period ([A-Z][a-z]+) (\d{4})")


def pure_title(content):
    """Returns (first_of_billing_month, title) for a Pure Telecom bill, or None."""
    m = PURE_PERIOD.search(re.sub(r"\s+", " ", content or ""))
    if not m or m[1][:3].title() not in MON:
        return None
    start = datetime.date(int(m[2]), MON.index(m[1][:3].title()) + 1, 1)
    return start, f"Pure Telecom Bill {start:%Y-%m}"


# Allianz: "Date : 17th November 2026" (the receipt) and the policy kind from the policy
# number's prefix (DN DHR = home, DN PET = pet; the number itself is not used). The pet
# document also carries the schedule, but the receipt comes first.
ALLIANZ_KIND = {"DHR": "Home", "PET": "Pet", "MOT": "Car", "TRV": "Travel"}
ALLIANZ_DATE = re.compile(r"Date\s*:\s*(\d{1,2})(?:st|nd|rd|th)?\s+([A-Z][a-z]+)\s+(\d{4})")


def allianz_title(filename, content):
    """Returns (receipt_date, title) for an Allianz receipt/policy document, or None."""
    t = re.sub(r"\s+", " ", content or "")
    m = ALLIANZ_DATE.search(t)
    k = re.search(r"\bDN ?([A-Z]{3})\s?\d", t) or re.search(r"_DN([A-Z]{3})\d", filename or "")
    if not m or not k or m[2][:3] not in MON:
        return None
    day = _date(m[1], m[2][:3], m[3])
    if not day:
        return None
    kind = ALLIANZ_KIND.get(k[1], k[1].title())
    return day, f"Allianz {kind} insurance {day:%Y-%m}"


# Irish Life yearly protection statements: "Your 2026 protection statement" ->
# "Irish Life Mortgage life insurance - 2026 protection statement" (date as Paperless
# found it). Other Irish Life documents are one-offs, titled by hand.
def irish_life_title(created, content):
    m = re.search(r"Your (\d{4}) protection statement", re.sub(r"\s+", " ", content or ""), re.I)
    if not m:
        return None
    return created, f"Irish Life Mortgage life insurance - {m[1]} protection statement"


# Stripe receipts (mail rules import Receipt-*.pdf for these senders): "Date paid
# November 26, 2026" (or "Paid on ..."), "Amount paid €110.70". Titled
# "Anthropic Receipt 2026-11", dated by payment; Amount keeps its currency.
# Lidl Connect (mobile, operator 1GLOBAL): "PAYMENT DATE 02/12/2026", "Amount Paid 8.99 €"
# (after any discount), the plan's "Valid 07/12/2026-06/01/2027".
LIDL_PAID_ON = re.compile(r"PAYMENT DATE (\d{2})/(\d{2})/(\d{4})")
LIDL_PAID = re.compile(r"Amount Paid\s*(-?[\d,]+\.\d{2})\s*€")
LIDL_VALID = re.compile(r"Valid (\d{2})/(\d{2})/(\d{4})\s*-\s*(\d{2})/(\d{2})/(\d{4})")


def lidl_title(content):
    """Returns (payment_date, title) for a Lidl Connect receipt, or None."""
    m = LIDL_PAID_ON.search(re.sub(r"\s+", " ", content or ""))
    if not m:
        return None
    paid = datetime.date(int(m[3]), int(m[2]), int(m[1]))
    return paid, f"Lidl Connect Receipt {paid:%Y-%m-%d}"


# GoMo mobile bills: "Billing date 02 Mar 26", "Monthly charge period 01 Mar 26 - 31 Mar 26",
# "Your bill for this month € 12.99" (2-digit years).
_GD = r"(\d{1,2}) ([A-Z][a-z]{2}) (\d{2})"
GOMO_BILLED = re.compile(r"Billing date " + _GD)
GOMO_PERIOD = re.compile(r"Monthly charge period " + _GD + r"\s*-\s*" + _GD)
GOMO_AMOUNT = re.compile(r"Your bill for this month\s*€\s*(-?[\d,]+\.\d{2})")


def _gd(d, m, y):
    return datetime.date(2000 + int(y), MON.index(m) + 1, int(d)) if m in MON else None


def gomo_title(content):
    """Returns (billing_date, title) for a GoMo bill, or None."""
    m = GOMO_BILLED.search(re.sub(r"\s+", " ", content or ""))
    billed = m and _gd(*m.groups())
    return (billed, f"GoMo Bill {billed:%Y-%m}") if billed else None


STRIPE = ("Anthropic", "Eight Sleep", "Glossika")
STRIPE_DATE = re.compile(r"(?:Date paid|Paid on|Paid)\s+([A-Z][a-z]+)\s+(\d{1,2}),\s+(\d{4})")
STRIPE_PAID = re.compile(r"Amount paid\s*([€£$])\s?([\d,]+\.\d{2})")
CURRENCY = {"€": "EUR", "£": "GBP", "$": "USD"}


def stripe_title(name, content):
    m = STRIPE_DATE.search(re.sub(r"\s+", " ", content or ""))
    paid = _date(m[2], m[1][:3], m[3]) if m else None
    return (paid, f"{name} Receipt {paid:%Y-%m-%d}") if paid else None


# E*TRADE downloads: ClientStatements_<acct>_MMDDYY[_n].pdf (statement or, at 12/31,
# the yearly "Recap of Cash Management Activity"), TradeConfirmations_<acct>_MMDDYY.pdf
# (one sale, figures here are placeholders: "Trade Date ... 06/05/2026 06/08/2026 10 100.00
# ... Transaction Type: Sold ... Net Amount $995.00"; dates are MM/DD/YYYY).
ETRADE_FILE = re.compile(r"^(ClientStatements|TradeConfirmations)_\d+_(\d{2})(\d{2})(\d{2})(?:_\d+)?\.pdf$", re.I)
ETRADE_PERIOD = re.compile(r"For the Period ([A-Z][a-z]+) \d{1,2}\s*-\s*(?:([A-Z][a-z]+) )?\d{1,2}, \d{4}")
# From 2026-09 the confirmation has a Currency column and no "$": "Quantity Currency Price
# ... 10 USD 100.00 ... Net Amount 995.00".
ETRADE_TRADE = re.compile(r"Settlement Amount \d{2}/\d{2}/\d{4} \d{2}/\d{2}/\d{4} ([\d,]+) (?:USD )?\$?([\d.]+)")
ETRADE_KIND = re.compile(r"Transaction Type:\s*(\w+)")
ETRADE_NET = re.compile(r"Net Amount (?:USD )?\$?([\d,]+\.\d{2})")


def etrade_title(original_filename, content):
    """Returns (date, title) for an E*TRADE statement, cash recap or trade confirmation, or None."""
    m = ETRADE_FILE.match(original_filename or "")
    if not m:
        return None
    try:
        day = datetime.date(2000 + int(m[4]), int(m[2]), int(m[3]))
    except ValueError:
        return None
    t = re.sub(r"\s+", " ", content or "")
    if m[1].lower() == "tradeconfirmations":
        q, k = ETRADE_TRADE.search(t), ETRADE_KIND.search(t)
        kind = {"Sold": "Sale", "Bought": "Purchase"}.get(k[1], k[1]) if k else "Trade"
        detail = f" ({q[1]} @ ${q[2]})" if q else ""
        return day, f"E*TRADE {kind} WDAY {day:%Y-%m-%d}{detail}"
    # The December statement includes the recap too; only the recap alone has no period.
    p = ETRADE_PERIOD.search(t)
    if not p and "pleased to enclose your Recap of Cash Management Activity" in t:
        return day, f"E*TRADE Cash management recap {day:%Y}"
    span = f" ({p[1][:3]}–{p[2][:3]})" if p and p[2] and p[2] != p[1] else ""
    return day, f"E*TRADE Statement {day:%Y-%m}{span}"


PTSB_YEAR = re.compile(r"Statement Year:\s*((?:19|20)\d\d)")


def ptsb_title(created, added, content):
    """Returns (date, title) for a PTSB mortgage statement, or None for other PTSB letters.
    `added` (upload day) decides whether the year was complete, so a rerun gives the same result."""
    m = PTSB_YEAR.search(content or "")
    if not m:
        return None
    year = int(m[1])
    if year >= added.year:  # this year's: up to the request date (the cover letter's)
        return (created if created and created.year == year else added), f"PTSB Mortgage statement {year} (year to date)"
    return datetime.date(year, 12, 31), f"PTSB Mortgage statement {year}"


# StockPlan Connect downloads: "Holdings Account Statement MM_DD_YYYY.pdf" (spaces or
# underscores; the date is the issue date), "Quarterly Stock Plan Summary MM_DD_YYYY.pdf",
# "Consolidated Confirm MM_DD_YYYY.pdf", "User Certified W-8BEN MM_DD_YYYY.pdf".
MS_FILE = re.compile(r"^(Holdings[ _]Account[ _]Statement|Quarterly[ _]Stock[ _]Plan[ _]Summary|Consolidated[ _]Confirm|User[ _]Certified[ _]W-8BEN)"
                     r"[ _](\d{2})_(\d{2})_(\d{4})", re.I)
MS_PERIOD = re.compile(r"(Quarterly|Year-End)? ?(?:Stock Plan Summary|For the Period) ([A-Z][a-z]+ \d{1,2}, \d{4}) - ([A-Z][a-z]+ \d{1,2}, \d{4})")
MS_SALE = re.compile(r"You sold ([\d,]+)(?:\.\d+)? at a price of ([\d.]+) on Trade Date (\d{2})/(\d{2})/(\d{2})")
MS_NET = re.compile(r"Net Amount \$([\d,]+\.\d{2})")


def _month_day_year(text):
    return datetime.datetime.strptime(text, "%B %d, %Y").date()


def morgan_stanley_title(original_filename, content):
    """Returns (date, title) for a StockPlan Connect download, or None."""
    m = MS_FILE.match(original_filename or "")
    if not m:
        return None
    kind = m[1].lower().replace("_", " ")
    t = re.sub(r"\s+", " ", content or "")
    try:
        named = datetime.date(int(m[4]), int(m[2]), int(m[3]))
    except ValueError:
        named = None
    if kind.startswith("consolidated"):
        s = MS_SALE.search(t)
        if not s:
            return None
        day = datetime.date(2000 + int(s[5]), int(s[3]), int(s[4]))
        price = s[2].rstrip("0").rstrip(".") if "." in s[2] else s[2]  # 145.7100 -> 145.71
        return day, f"Morgan Stanley Sale WDAY {day:%Y-%m-%d} ({s[1]} @ ${price})"
    if kind.startswith("user"):
        return (named, f"Morgan Stanley W-8BEN {named:%Y-%m-%d}") if named else None
    p = MS_PERIOD.search(t)
    if not p:
        return None
    start, end = _month_day_year(p[2]), _month_day_year(p[3])
    if kind.startswith("holdings"):
        return end, f"Morgan Stanley Statement {end:%Y}-Q{(end.month - 1) // 3 + 1}"
    if (end - start).days > 120:
        return end, f"Morgan Stanley Plan summary {end:%Y} (year-end)"
    return end, f"Morgan Stanley Plan summary {end:%Y}-Q{(end.month - 1) // 3 + 1}"


def _date(d, m, y):
    try:
        return datetime.date(int(y), MON.index(m[:3].title()) + 1, int(d))
    except ValueError:
        return None


def oxigen_title(content):
    """Returns (date, title) for an Oxigen payment request or receipt, or None."""
    text = re.sub(r"\s+", " ", content or "")
    if "PAYMENT RECEIPT" in text:
        m = OX_RECEIPT.search(text)
        paid = _date(*m.groups()) if m else None
        return (paid, f"Oxigen Receipt {paid:%Y-%m}") if paid else None
    m = OX_DATE.search(text)
    issued = _date(*m.groups()) if m else None
    if not issued:
        return None
    title = f"Oxigen Bill {issued:%Y-%m}"
    p = OX_PERIOD.search(text)
    if p:
        a, b = _date(*p.groups()[:3]), _date(*p.groups()[3:6])
        if a and b and a <= b:
            sa, sb = f"{a.day} {MON[a.month - 1]}", f"{b.day} {MON[b.month - 1]}"
            title += f" ({sa}–{sb})" if a.year == b.year else f" ({sa} {a.year}–{sb} {b.year})"
    return issued, title


# ---- Figures, saved as custom fields (rules.yaml: custom_fields) ------------
# Only for documents that keep arriving in the same layout; one-off documents
# (invoices, quotes, old payslips, Statements of Liability) were filled in once.
# Unit rates are stored in cent/kWh: gas bills print cent, electricity bills €.
MONEY = r"(-?[\d,]+\.\d{2})"


def _m(x):
    return float(x.replace(",", ""))


def bill_figures(name, title, content):
    """Returns {custom field name: value} for a recurring bill or payslip."""
    t = re.sub(r"\s+", " ", content or "")
    out = {}
    if name == "Flogas":
        # Units can be pro-rated (320.71, when a price change splits a bill) and a
        # correction after an estimated read prints its minus sign AFTER the number
        # ("Gas Used kWh 385- 10.3082 cent/kWh -39.69"): stored as negative kWh.
        units = r"([\d,]+(?:\.\d+)?)(-?) "
        if title.startswith("Flogas Gas"):
            lines = re.findall(r"Gas Used kWh " + units + r"([\d.]+) [A-Z]? ?cent/kWh " + MONEY, t)
            # Layout from Dec 2026: "Gas Used kWh 2909 0.0839 9% €/kWh 244.07" (euro rate, VAT %).
            # Its text layer repeats some lines, so a line read twice counts once.
            lines += list(dict.fromkeys(re.findall(r"Gas Used kWh " + units + r"([\d.]+) \d+% €/kWh " + MONEY, t)))
        else:
            lines = re.findall(r"Units " + units + r"([\d.]+) \d+% €/kWh " + MONEY, t)
        kwh = sum((-1 if neg else 1) * float(k.replace(",", "")) for k, neg, _, _ in lines)
        cost = sum(_m(c) for _, _, _, c in lines)
        if lines and round(kwh):
            out["kWh"] = round(kwh)
            out["Unit rate (c/kWh)"] = round(cost / kwh * 100, 2)   # weighted if the rate changed
        m = re.search(r"Current Bill €?\s?" + MONEY, t)
        if m:
            out["Amount"] = _m(m[1])
    elif name == "Pure Telecom":
        m = re.search(r"Bill Amount €\s?" + MONEY, t)
        if m:
            out["Amount"] = _m(m[1])
    elif name == "Oxigen":
        # Receipt: the payment. Payment request: the half-year's service charge (not
        # "Balance on account", which is credit carried over, nor "Amount Due").
        if "PAYMENT RECEIPT" in t:
            m = re.search(r"Payment\s*Received:\s*€\s?" + MONEY, t)
            if m:
                out["Amount"] = _m(m[1])
        else:  # the price follows "Service Charge", after the period when OCR reads it
            p = re.search(r"Service\s*Charge.{0,40}?€\s?(\d+(?:[.,]\d{2})?)", t, re.I)
            if p:
                out["Amount"] = float(p[1].replace(",", "."))
    elif name == "GoMo":
        m = GOMO_AMOUNT.search(t)
        if m:
            out["Amount"] = _m(m[1])
    elif name == "Lidl Connect":
        m = LIDL_PAID.search(t)
        if m:
            out["Amount"] = _m(m[1])
    elif name in STRIPE:
        m = STRIPE_PAID.search(t)
        if m:
            out["Amount"] = (CURRENCY[m[1]], _m(m[2]))
    elif name == "Allianz":
        m = re.search(r"Total Paid\s*€\s*" + MONEY, t)
        if m:
            out = {"Amount": _m(m[1])}
    elif name == "Morgan Stanley" and "Sale WDAY" in title:  # a sale: its Net Amount, in USD
        m = MS_NET.search(t)
        if m:
            out["Amount"] = ("USD", _m(m[1]))
    elif name == "E*TRADE" and "WDAY" in title:  # a sale: its Net Amount, in USD
        m = ETRADE_NET.search(t)
        if m:
            out["Amount"] = ("USD", _m(m[1]))
    elif name == "Workday" and "Payslip" in title:
        out = workday_figures(t)
    return out


# Workday payslips come in two layouts (figures below are placeholders). 2020:
# "+ Gross Pay 1234.56 ... NETT PAY 1234.56", "BIK - VHI 12.34", "PENSION 123.45
# <ytd> 0.00 0.00", "Pension ER contributio 0.00 0.00 123.45 <ytd>", "AVC 123.45".
# 2024 on (<employee id>.IRL.MM.YYYY_n.pdf): "Current <gross> <pre-tax ded.> <taxes>
# <post-tax ded.> <net>", then one line per item, amount before YTD: "On Call
# 1,234.56", "BIK Health 123.45", "BIK Health - Dental 12.34", "Travel Ticket
# 123.45", "Employee Pension 123.45", "Avc 1,234.56", "Employer Pension 123.45".
# Items missing from a payslip are left unset, except On-call pay (0).
# Pension total = employee + employer + AVC. Bonus: "Workday Bonus Plan <amount>
# <ytd>" (newer), "Bonus <amount>" (2020); paid twice a year, other months print
# 0.00 or nothing, so set only when paid.
def workday_figures(t):
    def one(pattern, flags=0):
        m = re.search(pattern + " " + MONEY, t, flags)
        return _m(m[1]) if m else None
    cur = re.search(r"\bCurrent " + " ".join([MONEY] * 5), t)
    if cur:
        out = {"Gross pay": _m(cur[1]), "Net pay": _m(cur[5])}
        # Labels are Title Case from 2024, CAPITALS on some 2023 payslips.
        items = {"Health": one(r"BIK Health", re.I), "Dental": one(r"BIK Health - Dental", re.I),
                 "Travel": one(r"Travel Ticket", re.I), "EE": one(r"Employee Pension", re.I),
                 "ER": one(r"Employer Pension", re.I), "AVC": one(r"\bAvc", re.I),
                 "Bonus": one(r"Workday Bonus Plan", re.I)}
    else:
        g, n = re.search(r"\+ Gross Pay " + MONEY, t), re.search(r"NETT PAY " + MONEY, t)
        if not (g and n):
            return {}
        out = {"Gross pay": _m(g[1]), "Net pay": _m(n[1])}
        er = re.search(r"Pension ER contributio\w* " + MONEY + " " + MONEY + " " + MONEY, t)
        items = {"Health": one(r"BIK - VHI"), "Dental": None, "Travel": None,
                 "EE": one(r"\bPENSION"), "ER": _m(er[3]) if er else None, "AVC": one(r"\bAVC"),
                 "Bonus": one(r"\bBonus")}
    out["On-call pay"] = one(r"\bON CALL", re.I) or 0.0
    bonus = items.pop("Bonus")
    if bonus:  # newer layout prints 0.00 in months without one: set only when paid
        out["Bonus"] = bonus
    names = {"Health": "BIK health", "Dental": "BIK dental", "Travel": "Travel ticket",
             "EE": "Employee pension", "ER": "Employer pension", "AVC": "AVC"}
    out.update({names[k]: v for k, v in items.items() if v is not None})
    parts = [items[k] for k in ("EE", "ER", "AVC") if items[k] is not None]
    if parts:
        out["Pension total"] = round(sum(parts), 2)
    return out


# 2024-on Workday payslips have no "payslip" in their text, so the Payslip type
# and title come from here: "... Pay Period Begin Pay Period End Payment Date" then
# "<name> ... <begin dd Mon yyyy> <end> <payment date>". Titled by the period's month.
WD_DATES = re.compile(r"Pay Period Begin Pay Period End Payment Date .*? (\d{1,2}) ([A-Z][a-z]{2}) (\d{4}) "
                      r"\d{1,2} [A-Z][a-z]{2} \d{4} (\d{1,2}) ([A-Z][a-z]{2}) (\d{4})")


# 2019-2020 Workday payslips (Emp<id>Payslip...pdf): "Company Workday Limited Monthly",
# "Date dd/mm/yyyy" (the payment date), "NETT PAY". Titled by that date's month.
WD_OLD_DATE = re.compile(r"\bDate (\d{1,2})/(\d{1,2})/(\d{4})\b")


def workday_payslip(content):
    """Returns (payment_date, title) for a Workday payslip, or None."""
    t = re.sub(r"\s+", " ", content or "")
    if "Company Workday Limited" in t and "NETT PAY" in t:
        d = WD_OLD_DATE.search(t)
        try:
            paid = datetime.date(int(d[3]), int(d[2]), int(d[1])) if d else None
        except ValueError:
            paid = None
        return (paid, f"Workday Payslip {paid:%Y-%m}") if paid else None
    m = WD_DATES.search(t)
    if not m or "Gross Pay Pre Tax Deductions" not in t:
        return None
    begin, paid = _date(*m.groups()[:3]), _date(*m.groups()[3:])
    if not (begin and paid):
        return None
    return paid, f"Workday Payslip {begin:%Y-%m}"


# Meter readings: <previous> <A|C|E|F> <present> <A|C|E|F>. Gas prints
# "<meter> 7391 A 7395 E 4 M 11.6028 46 kWh"; electricity
# "24hr <meter> 28/08/2026 27/10/2026 11750 A 12729 A".
GAS_READ = re.compile(r"\b\d{3,6} ([ACEF]) \d{3,6} ([ACEF]) -?\d+-? M [\d.]+ -?\d+-? kWh"
                      # Dec 2026 layout: "7395 E 7647 A A 252 m3" (the present read's letter can repeat)
                      r"|\b\d{3,6} ([ACEF]) \d{3,6} ([ACEF])(?: [ACEF])? -?[\d,]+-? m3\b")
ELEC_READ = re.compile(r"24hr \S+ \d{2}/\d{2}/\d{4}(?: \d{2}/\d{2}/\d{4})? \d+ ([ACEF]) \d+ ([ACEF])")


def estimated_read(title, content):
    """True if any present reading on a Flogas bill is an estimate (E)."""
    t = re.sub(r"\s+", " ", content or "")
    reads = (GAS_READ if title.startswith("Flogas Gas") else ELEC_READ).findall(t)
    # GAS_READ has two layouts: each match fills one (previous, present) pair, the other is empty.
    return any("E" == (r[1] or r[3]) if len(r) == 4 else r[1] == "E" for r in reads)


# Manuals: Manufacturer from the manufacturers list in rules.yaml (title first, then
# the start of the text), and the upload date instead of a print date from the text.
RULES_FILE = os.environ.get("PAPERLESS_RULES_FILE", "/usr/src/paperless/scripts/rules.yaml")


def manufacturer(title, content, brands=None):
    """Returns the brand name for a manual, or None."""
    if brands is None:
        import yaml
        with open(RULES_FILE) as f:
            brands = yaml.safe_load(f).get("manufacturers", [])
    for text in (title or "", (content or "")[:4000]):
        for b in brands:
            if re.search(b["match"], text, re.I):
                return b["name"]
    return None


def finish_manual(doc):
    from django.utils import timezone
    added = timezone.localtime(doc.added).date()
    if doc.created != added:
        doc.created = added
        doc.save()
        print(f"post_consume: manual {doc.pk} dated {added} (upload date)")
    brand = manufacturer(doc.title, doc.content)
    if brand:
        set_fields(doc, {"Manufacturer": brand})
    else:
        print(f"post_consume: manual {doc.pk} '{doc.title}': no manufacturer matched")


# Period start / Period end / Tax year / Closing balance: read back from the titles this
# script writes (their formats are fixed, see CONVENTIONS.md) rather than from the PDF
# text, so they stay in step with the title. Closing balance only where the statement
# labels it (E*TRADE "Ending Total Value", Morgan Stanley "Total Account Value"); not
# for AIB (the closing figure is not labelled; side text interleaves with it). PTSB
# statements get Loan balance instead (a prepayment credit column sits beside it).
MONTH_NUM = {m: i for i, m in enumerate(("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"), 1)}  # not MON: that name is taken above
SPAN = re.compile(r"(\d{4})-(\d{2}) \((\d{1,2}) ([A-Z][a-z]{2})(?: (\d{4}))?–(\d{1,2}) ([A-Z][a-z]{2})(?: (\d{4}))?\)")
YEAR_MONTH = re.compile(r"(?:Payslip|Pure Telecom Bill|E\*TRADE Statement) (\d{4})-(\d{2})(?!-)")
QUARTER = re.compile(r"Morgan Stanley (?:Statement|Plan summary) (\d{4})-Q([1-4])")
WHOLE_YEAR = re.compile(r"(?:Morgan Stanley Plan summary (\d{4}) \(year-end\)|E\*TRADE Cash management recap (\d{4})|PTSB Mortgage statement (\d{4})$)")
ETRADE_PERIOD_TEXT = re.compile(r"For the Period ([A-Z][a-z]+) (\d{1,2})\s*-\s*(?:([A-Z][a-z]+) )?(\d{1,2}), (\d{4})")
ETRADE_END_VALUE = re.compile(r"Ending Total Value \(as of [\d/]+\)\s*\$([\d,]+\.\d{2})")
MS_ACCOUNT_VALUE = re.compile(r"Total Account Value:\s+(-|\$[\d,]+\.\d{2})\s+(-|\$[\d,]+\.\d{2})")
# PTSB: the loan balance column is the only one whose figures (over 1,000) are marked DR; the
# prepayment credit beside it is marked CR. The last one before the explanation page (which has
# made-up sample figures) is the balance at the end of the statement. Checked 2026-12-01: each
# year's figure equals the next statement's "Balance Carried Fwd."
PTSB_DR_BALANCE = re.compile(r"(\d{1,3}(?:,\d{3})+\.\d{2})[^\d]{0,15}?DR")


def ptsb_loan_balance(text):
    a = text.find("Statement Year:")
    if a < 0:
        return None
    b = text.find("Your Mortgage Statement Explained", a)
    found = PTSB_DR_BALANCE.findall(text[a:b if b > 0 else None])
    return _m(found[-1]) if found else None


def _month_end(y, m):
    return (datetime.date(y + m // 12, m % 12 + 1, 1) - datetime.timedelta(days=1))


def period_fields(name, doctype, title, created, content):
    """Period start/end, Tax year and Closing balance for statements, bills and payslips."""
    out, t = {}, re.sub(r"\s+", " ", content or "")
    start = end = None
    m = SPAN.search(title)
    if name == "Lidl Connect" and (v := LIDL_VALID.search(t)):   # the plan period the payment buys
        start = datetime.date(int(v[3]), int(v[2]), int(v[1]))
        end = datetime.date(int(v[6]), int(v[5]), int(v[4]))
    elif name == "GoMo" and (v := GOMO_PERIOD.search(t)):        # the month the bill charges for
        start, end = _gd(*v.groups()[:3]), _gd(*v.groups()[3:])
    elif m:  # "AIB Statement 2025-04 (19 Mar–28 Apr)", years given only when the span crosses one
        ey = int(m[8]) if m[8] else int(m[1])
        end = datetime.date(ey, MONTH_NUM[m[7]], int(m[6]))
        sy = int(m[5]) if m[5] else (ey - 1 if MONTH_NUM[m[4]] > MONTH_NUM[m[7]] else ey)
        start = datetime.date(sy, MONTH_NUM[m[4]], int(m[3]))
    elif (m := YEAR_MONTH.search(title)):
        y, mo = int(m[1]), int(m[2])
        start, end = datetime.date(y, mo, 1), _month_end(y, mo)
        if name == "E*TRADE" and (p := ETRADE_PERIOD_TEXT.search(t)):  # "November 1- December 31, 2025"
            months = {n: i for i, n in enumerate(("January", "February", "March", "April", "May", "June", "July",
                                                  "August", "September", "October", "November", "December"), 1)}
            if p[1] in months and (p[3] or p[1]) in months:
                end = datetime.date(int(p[5]), months[p[3] or p[1]], int(p[4]))
                start = datetime.date(end.year - (months[p[1]] > end.month), months[p[1]], int(p[2]))
    elif (m := QUARTER.search(title)):
        y, q = int(m[1]), int(m[2])
        start, end = datetime.date(y, 3 * q - 2, 1), _month_end(y, 3 * q)
    elif (m := WHOLE_YEAR.search(title)):
        y = int(next(g for g in m.groups() if g))
        start, end = datetime.date(y, 1, 1), datetime.date(y, 12, 31)
    elif name == "PTSB" and (m := re.search(r"PTSB Mortgage statement (\d{4}) \(year to date\)", title)):
        start, end = datetime.date(int(m[1]), 1, 1), created
    if start and end and start <= end:
        out["Period start"], out["Period end"] = start, end
    if doctype in ("Payslip", "Trade confirmation"):
        out["Tax year"] = (end or created).year
    elif doctype == "Tax document" and name == "Revenue" and (y := re.findall(r"\b(20\d\d|19\d\d)\b", title)):
        out["Tax year"] = int(y[-1])
    if name == "E*TRADE" and "Statement" in title and (v := ETRADE_END_VALUE.search(t)):
        out["Closing balance"] = ("USD", _m(v[1]))
    elif name == "Morgan Stanley" and "Statement" in title and (v := MS_ACCOUNT_VALUE.search(t)):
        out["Closing balance"] = ("USD", 0.0 if v[2] == "-" else _m(v[2][1:]))
    elif name == "PTSB" and "Mortgage statement" in title and (v := ptsb_loan_balance(t)) is not None:
        out["Loan balance"] = v
    return out


# Valid until: the last day a policy, certificate or document covers, so "what do I need to
# renew soon?" has an answer (paperless-mcp renewals). From the text where it says so ("Valid
# until 02/02/2033", "Expiry date 17 Nov 2027", "Period of insurance 18/11/2026 to 17/11/2027"),
# else, for Allianz policies (yearly), the day before the receipt's anniversary.
_VD = (r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})|(\d{1,2})(?:st|nd|rd|th)?\s+([A-Z][a-z]{2})[a-z]*\.?\s+(\d{4})"
       r"|([A-Z][a-z]{2})[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})")   # 'Jul 12, 2028' (certifications)
VALID_UNTIL = re.compile(r"(?:valid\s*(?:until|to|till|through|thru)|expir(?:y|ation)\s*date|date\s*of\s*expir(?:y|ation)|"
                         r"expires?(?:\s*on)?|expiration|"
                         r"renewal\s*date|policy\s*end(?:\s*date)?|cover\s*ends?(?:\s*on)?)\s*[:\-]?\s*(?:" + _VD + ")", re.I)
PERIOD_OF_COVER = re.compile(r"period\s*of\s*(?:insurance|cover)[^0-9]{0,40}(?:" + _VD + r")\s*(?:to|-|–|until)\s*(?:" + _VD + ")", re.I)


def _vd(g):
    """A date from one _VD match's nine groups: d/m/y, d Mon y or Mon d, y."""
    try:
        if g[0]:
            return datetime.date(int(g[2]), int(g[1]), int(g[0]))
        if g[3] and g[4][:3].title() in MONTH_NUM:
            return datetime.date(int(g[5]), MONTH_NUM[g[4][:3].title()], int(g[3]))
        if g[6] and g[6][:3].title() in MONTH_NUM:
            return datetime.date(int(g[8]), MONTH_NUM[g[6][:3].title()], int(g[7]))
    except ValueError:
        return None
    return None


def valid_until(name, doctype, title, created, content):
    """{"Valid until": date} for insurance, certificates and the like, or {}."""
    t = re.sub(r"\s+", " ", content or "")
    found = [d for m in VALID_UNTIL.finditer(t) if (d := _vd(m.groups()))]
    found += [d for m in PERIOD_OF_COVER.finditer(t) if (d := _vd(m.groups()[9:]))]
    # after the document's date, and not absurdly far off (a date of birth, a mortgage term)
    found = [d for d in found if created < d <= created + datetime.timedelta(days=366 * 12)]
    if found:
        return {"Valid until": max(found)}
    # Allianz policy receipts only ('Allianz Home insurance 2026-11'), not its letters (2026-12-04)
    if name == "Allianz" and doctype == "Insurance" and re.fullmatch(r"Allianz \w+ insurance \d{4}-\d{2}", title or ""):
        try:
            return {"Valid until": created.replace(year=created.year + 1) - datetime.timedelta(days=1)}
        except ValueError:  # 29 February
            return {"Valid until": created.replace(year=created.year + 1, day=28)}
    return {}


def set_fields(doc, values):
    from documents.models import CustomField, CustomFieldInstance
    for fname, value in values.items():
        field = CustomField.objects.filter(name=fname).first()
        if not field:
            print(f"post_consume: custom field '{fname}' missing; skipped")
            continue
        store = {"monetary": "value_monetary", "integer": "value_int", "float": "value_float",
                 "string": "value_text", "date": "value_date"}[field.data_type]
        if field.data_type == "monetary":  # a number is euro; ("GBP", 264.0) keeps its currency
            cur, amount = value if isinstance(value, tuple) else ("EUR", value)
            value = f"{cur}{amount:.2f}"
        CustomFieldInstance.objects.update_or_create(document=doc, field=field, defaults={store: value})
    if values:
        print(f"post_consume: document {doc.pk} fields {values}")


READERS_GROUP = "Read only"  # rules.yaml "readers"; apply_rules.py sets it up


def share_with_readers(doc):
    """Anything with an owner is hidden from every other user: an uploaded document, and a
    sender, type or tag created in the UI. Let the read-only group (paperless-mcp) view this
    document and what it is filed under, and refresh the search index's viewers.
    apply_rules.py does the same on every sync for anything this missed."""
    from django.contrib.auth.models import Group, Permission
    from guardian.models import GroupObjectPermission
    from guardian.shortcuts import assign_perm
    group = Group.objects.filter(name=READERS_GROUP).first()
    if group is None:
        return
    objs = [doc, doc.correspondent, doc.document_type, *doc.tags.all()]
    for obj in objs:
        if obj is None or obj.owner_id is None:
            continue
        perm = Permission.objects.get(content_type__app_label="documents",
                                      codename=f"view_{obj._meta.model_name}")
        if GroupObjectPermission.objects.filter(group=group, permission=perm, object_pk=str(obj.pk)).exists():
            continue
        assign_perm(perm, group, obj)
        if obj is doc:
            # Full-text search counts only permissions given to a user directly: give the
            # group's members view of the document too, then refresh its index entry.
            for user in group.user_set.all():
                assign_perm(perm, user, doc)
            from documents.search import get_backend
            get_backend().add_or_update(doc.root_document if doc.root_document_id else doc)
        print(f"post_consume: {obj._meta.model_name} {obj.pk} visible to {READERS_GROUP}")


def main():
    doc = Document.objects.get(pk=int(os.environ["DOCUMENT_ID"]))
    try:
        share_with_readers(doc)
    except Exception as e:  # noqa: BLE001
        print(f"post_consume: {READERS_GROUP} not given view of {doc.pk}: {e}")
    name = doc.correspondent.name if doc.correspondent else ""
    try:  # any sender: certificates and policies come from one-offs too
        doctype0 = doc.document_type.name if doc.document_type else ""
        if doctype0 in ("Insurance", "Certificate", "ID document", "Warranty") or "valid until" in (doc.content or "").lower():
            set_fields(doc, valid_until(name, doctype0, doc.title, doc.created, doc.content))
    except Exception as e:  # noqa: BLE001
        print(f"post_consume: valid until not set for {doc.pk}: {e}")
    if doc.document_type and doc.document_type.name == "Manual":
        try:
            finish_manual(doc)
        except Exception as e:  # noqa: BLE001
            print(f"post_consume: manual {doc.pk} not finished: {e}")
        return
    found = None
    if name == "Revenue":
        title = revenue_title(doc.original_filename)
        found = (doc.created, title) if title else None
    elif name == "AIB":
        found = aib_title(doc.content)
    elif name == "Revolut":
        found = revolut_title(doc.original_filename, doc.content)
    elif name == "Oxigen":
        found = oxigen_title(doc.content)
    elif name == "Flogas":
        found = flogas_title(doc.original_filename, doc.content)
    elif name == "Pure Telecom":
        found = pure_title(doc.content)
    elif name == "Allianz":
        found = allianz_title(doc.original_filename, doc.content)
    elif name in STRIPE:
        found = stripe_title(name, doc.content)
    elif name == "Lidl Connect":
        found = lidl_title(doc.content)
    elif name == "GoMo":
        found = gomo_title(doc.content)
    elif name == "PTSB":
        found = ptsb_title(doc.created, doc.added.date(), doc.content)
    elif name == "E*TRADE":
        found = etrade_title(doc.original_filename, doc.content)
    elif name == "Morgan Stanley":
        found = morgan_stanley_title(doc.original_filename, doc.content)
    elif name == "Irish Life":
        found = irish_life_title(doc.created, doc.content)
    elif name == "Paddy Power Betfair":  # titled by hand; only the period fields below
        found = None
    elif name == "Workday":
        found = workday_payslip(doc.content)
        if found:
            from documents.models import DocumentType
            payslip = DocumentType.objects.filter(name="Payslip").first()
            if payslip and doc.document_type_id != payslip.pk:
                doc.document_type = payslip
                doc.save()
    else:
        return
    if found and (doc.created, doc.title) != found:
        doc.created, doc.title = found
        doc.save()
        try:  # keep search results in step with the new title (as Paperless's add_to_index)
            from documents.search import get_backend
            get_backend().add_or_update(doc.root_document if doc.root_document_id else doc)
        except Exception as e:  # noqa: BLE001
            print(f"post_consume: search index not updated for {doc.pk}: {e}")
        print(f"post_consume: document {doc.pk} -> {found[0]} '{found[1]}'")
    elif found is None and name in ("AIB", "Revolut", "Oxigen", "Flogas", "Pure Telecom", "Allianz", "E*TRADE", "Morgan Stanley", "Lidl Connect", "GoMo") + STRIPE:
        print(f"post_consume: {name} document {doc.pk} not recognised; title left as is")
    try:
        if name == "Flogas" and estimated_read(doc.title, doc.content):
            from documents.models import Tag
            tag = Tag.objects.filter(name="Estimated read").first()
            if tag:
                doc.tags.add(tag)
                print(f"post_consume: document {doc.pk} tagged Estimated read")
    except Exception as e:  # noqa: BLE001
        print(f"post_consume: estimated-read tag not set for {doc.pk}: {e}")
    try:
        set_fields(doc, bill_figures(name, doc.title, doc.content))
    except Exception as e:  # noqa: BLE001
        print(f"post_consume: fields not set for {doc.pk}: {e}")
    try:
        doctype = doc.document_type.name if doc.document_type else ""
        set_fields(doc, period_fields(name, doctype, doc.title, doc.created, doc.content))
    except Exception as e:  # noqa: BLE001
        print(f"post_consume: period fields not set for {doc.pk}: {e}")


if os.environ.get("DOCUMENT_ID"):
    try:
        main()
    except Exception as e:  # noqa: BLE001 - never fail an import
        print(f"post_consume: error, document left as is: {e}")
