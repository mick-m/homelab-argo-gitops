"""Regression tests for the Paperless filing rules (rules.yaml) and post_consume.py.

Every text below is SYNTHETIC: invented names, numbers and amounts in the layout of a real
document (this repo is public). Each layout that broke silently once has a case here:
AIB's letter-spaced e-statements and Flogas's InvoiceGas download (2026-12-18).
When a supplier changes its layout, add the new layout here before fixing the rule.
Run: pip install pytest pyyaml && pytest base/productivity/paperless/rules/tests
"""
import datetime
import fnmatch
import importlib.util
import pathlib
import re
import sys
import types

import pytest
import yaml

sys.dont_write_bytecode = True        # a .pyc is tracked in the repo: don't rewrite it
RULES = pathlib.Path(__file__).resolve().parents[1]
_docs = types.ModuleType("documents")
_models = types.ModuleType("documents.models")
_models.Document = None               # post_consume.py imports it; the functions don't need it
sys.modules.setdefault("documents", _docs)
sys.modules.setdefault("documents.models", _models)
_spec = importlib.util.spec_from_file_location("post_consume", RULES / "post_consume.py")
pc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pc)
D = datetime.date

CFG = yaml.safe_load((RULES / "rules.yaml").read_text())
WF = {w["name"]: w for w in CFG["workflows"]}


def workflow_matches(name, content="", filename=""):
    """True if the workflow's text/filename conditions match (correspondent conditions ignored)."""
    when = WF[name]["when"]
    if "filename" in when and not fnmatch.fnmatch(filename.lower(), when["filename"].lower()):
        return False
    if "content_regex" in when and not re.search(when["content_regex"], content):
        return False
    if "content" in when and not re.search(r"\b" + re.escape(when["content"]) + r"\b", content):
        return False
    return True


# ---- Synthetic documents -------------------------------------------------------------
AIB_OLD = ("Personal Bank Account Statement of Account with Allied Irish Banks, p.l.c. Branch "
           "Date Details Debit € Credit € Balance € 3 Mar 2025 BALANCE FORWARD 100.00 "
           "5 Mar 2025 VDP-SHOP 10.00 90.00 D/D Pure Telecom L 40.00 50.00 2 Apr 2025 VDP-CAFE 5.00 45.00")
AIB_SPACED = ("Personal Bank Account St at ement of Account w it h Allied Irish Banks, p.l.c. Branch Nat ional "
              "Dat e Det ails Debit € Credit € Balance € 13 Nov 2026 BALANCE FORWARD 500.00 16 Nov 2026 "
              "VDP-Just Eat Irela 11.11 D/D Pure Telecom L 22.22 D/D GOMO 9.99 * M OBI SAVINGS-123 50.00 17 Dec 2026 x")
FLOGAS_GAS_OLD = ("Flogas Natural Gas Billing Period 01/08/2025 - 30/09/2025 "
                  "1234 A 1300 E 66 M 11.2 740 kWh Gas Used kWh 740 10.0000 cent/kWh 74.00 Current Bill €84.00")
FLOGAS_GAS_NEW = ("Natural Gas Customer Customer Service Service Billing Period 02/10/2026–08/12/2026 "
                  "02/10/2026—08/12/2026 Current Bill €111.11 €111.11 Meter No Previous Present E6S0000000 "
                  "1000 E 1100 A A 100 m3 11.5000 11.5000 1,150 kWh Gas Used kWh 1150 0.0800 9% €/kWh 92.00 "
                  "Standing Charge 60 0.4000 9% €/Day 24.00 Carbon Tax 500 0.01000 9% €/kWh 5.00")
FLOGAS_ELEC = ("Electricity Billing Period 01/10/2026 - 31/10/2026 24hr MPRN 01/10/2026 31/10/2026 5000 A 5300 A "
               "Units 300 0.2500 9% €/kWh 75.00 Current Bill €90.00")
PURE = "Pure Telecom Bill Amount € 40.00 Billing Period March 2026 Broadband"
GOMO = ("GoMo Your bill at a glance Find all the details of your usage on my.gomo.ie Billing date 02 Mar 26 "
        "Usage period 01 Feb 26 - 28 Feb 26 Monthly charge period 01 Mar 26 - 31 Mar 26 "
        "Your bill for this month € 10.00 Total amount to be paid by 10 Mar 26 € 10.00")
GOMO_FINAL = GOMO.replace("€ 10.00", "€ 0.00").replace("Mar 26", "Nov 26").replace("31 Nov 26", "30 Nov 26")
LIDL = ("Issued by TP Ireland Operations Limited t/a 1GLOBAL Operations (Ireland) PAYMENT RECEIPT "
        "PAYMENT DATE 02/12/2026 ISSUANCE DATE 02/12/2026 Total charges 10.00 € Discount -2.00 € "
        "Amount Paid 8.00 € Lidl Connect Unlimited 1 Valid 07/12/2026-06/01/2027 www.1global.com/legal/lidl/ireland")
OXIGEN_BILL = ("Oxigen Payment Request Date 123456 5 Mar 2026 Service Charge 1 Mar 2026 - 31 Aug 2026 "
               "Charge €200.00 Amount Due €200.00")
OXIGEN_RECEIPT = "Oxigen PAYMENT RECEIPT Payment Received: € 190.00 Date Received: 7 Mar 2024 19:12"
STRIPE = "Receipt from Example Date paid November 26, 2026 Amount paid €20.00"


# ---- rules.yaml ----------------------------------------------------------------------
def test_workflow_names_unique_and_regexes_valid():
    names = [w["name"] for w in CFG["workflows"]]
    assert len(names) == len(set(names))
    for w in CFG["workflows"]:
        pat = w["when"].get("content_regex") or w["when"].get("content") or ""
        assert len(pat) <= 256, w["name"]            # WorkflowTrigger.match is varchar(256)
        if "content_regex" in w["when"]:
            re.compile(pat)
    for b in CFG["manufacturers"]:
        re.compile(b["match"])


def test_workflows_reference_defined_names():
    types_ = {t["name"] for t in CFG["document_types"]}
    corrs = {c["name"] for c in CFG["correspondents"]}
    tags = {t["name"] for t in CFG["tags"]}
    for w in CFG["workflows"]:
        s = w.get("set", {})
        assert s.get("document_type") in types_ | {None}, w["name"]
        assert s.get("correspondent") in corrs | {None}, w["name"]
        assert set(s.get("tags", [])) <= tags, w["name"]


@pytest.mark.parametrize("text", [AIB_OLD, AIB_SPACED])
def test_aib_workflow_matches_both_layouts(text):
    assert workflow_matches("Title: AIB statement", text)


def test_bill_workflows_skip_bank_statements():
    # statements list these suppliers' direct debits; only the AIB workflow may take them
    for name in ("Receipt: Lidl Connect", "Bill: GoMo"):
        assert not workflow_matches(name, AIB_SPACED), name


def test_new_workflows_match_their_documents():
    assert workflow_matches("Receipt: Lidl Connect", LIDL)
    assert workflow_matches("Bill: GoMo", GOMO)
    assert not workflow_matches("Bill: GoMo", "GoMo Contract Summary my.gomo.ie terms")
    assert workflow_matches("Title: Flogas gas bill", filename="FGNG_1_2_14-10-2025_x.pdf")
    assert workflow_matches("Title: Flogas gas bill (InvoiceGas)", filename="20261214_CUS1_InvoiceGas_INV2_flri.PDF")
    assert workflow_matches("Title: Flogas electricity bill", filename="20261101_CUS1_InvoiceElec_INV2_x.pdf")
    assert workflow_matches("Title: Oxigen bill", OXIGEN_BILL)


# ---- post_consume.py: titles and dates -------------------------------------------------
def test_aib_titles():
    assert pc.aib_title(AIB_OLD) == (D(2025, 4, 2), "AIB Statement 2025-04 (3 Mar–2 Apr)")
    assert pc.aib_title(AIB_SPACED) == (D(2026, 12, 17), "AIB Statement 2026-12 (13 Nov–17 Dec)")


@pytest.mark.parametrize("filename,text,expected", [
    ("FGNG_1_2_14-10-2025_x.pdf", FLOGAS_GAS_OLD, (D(2025, 10, 14), "Flogas Gas Bill 2025-10 (1 Aug–30 Sep)")),
    ("20261214_CUS1_InvoiceGas_INV2_flri.PDF", FLOGAS_GAS_NEW, (D(2026, 12, 14), "Flogas Gas Bill 2026-12 (2 Oct–8 Dec)")),
    ("20261101_CUS1_InvoiceElec_INV2_x.pdf", FLOGAS_ELEC, (D(2026, 11, 1), "Flogas Electricity Bill 2026-11 (1 Oct–31 Oct)")),
    ("estatement.pdf", FLOGAS_GAS_NEW, None),
])
def test_flogas_titles(filename, text, expected):
    assert pc.flogas_title(filename, text) == expected


def test_other_titles():
    assert pc.pure_title(PURE) == (D(2026, 3, 1), "Pure Telecom Bill 2026-03")
    assert pc.gomo_title(GOMO) == (D(2026, 3, 2), "GoMo Bill 2026-03")
    assert pc.lidl_title(LIDL) == (D(2026, 12, 2), "Lidl Connect Receipt 2026-12-02")
    assert pc.oxigen_title(OXIGEN_BILL) == (D(2026, 3, 5), "Oxigen Bill 2026-03 (1 Mar–31 Aug)")
    assert pc.oxigen_title(OXIGEN_RECEIPT) == (D(2024, 3, 7), "Oxigen Receipt 2024-03")
    assert pc.stripe_title("Anthropic", STRIPE) == (D(2026, 11, 26), "Anthropic Receipt 2026-11-26")
    assert pc.revenue_title("Tax_Credit_Certificate_2027_123456.pdf") == "Revenue Tax Credit Certificate 2027"
    assert pc.revolut_title("account-statement_2026-01-01_2026-01-31_en-ie_abc.pdf", "EUR Statement")[0] == D(2026, 1, 31)


# ---- post_consume.py: fields ---------------------------------------------------------
@pytest.mark.parametrize("title,text,expected", [
    ("Flogas Gas Bill 2025-10", FLOGAS_GAS_OLD, {"kWh": 740, "Unit rate (c/kWh)": 10.0, "Amount": 84.0}),
    # the new layout's text repeats lines: the usage line must count once
    ("Flogas Gas Bill 2026-12", FLOGAS_GAS_NEW + " Gas Used kWh 1150 0.0800 9% €/kWh 92.00",
     {"kWh": 1150, "Unit rate (c/kWh)": 8.0, "Amount": 111.11}),
    ("Flogas Electricity Bill 2026-11", FLOGAS_ELEC, {"kWh": 300, "Unit rate (c/kWh)": 25.0, "Amount": 90.0}),
])
def test_flogas_figures(title, text, expected):
    assert pc.bill_figures("Flogas", title, text) == expected


def test_other_amounts():
    assert pc.bill_figures("Pure Telecom", "Pure Telecom Bill 2026-03", PURE) == {"Amount": 40.0}
    assert pc.bill_figures("GoMo", "GoMo Bill 2026-03", GOMO) == {"Amount": 10.0}
    assert pc.bill_figures("GoMo", "GoMo Bill 2026-11", GOMO_FINAL) == {"Amount": 0.0}
    assert pc.bill_figures("Lidl Connect", "x", LIDL) == {"Amount": 8.0}        # after the discount
    assert pc.bill_figures("Oxigen", "x", OXIGEN_BILL) == {"Amount": 200.0}
    assert pc.bill_figures("Oxigen", "x", OXIGEN_RECEIPT) == {"Amount": 190.0}
    assert pc.bill_figures("Anthropic", "x", STRIPE) == {"Amount": ("EUR", 20.0)}


def test_estimated_read():
    assert pc.estimated_read("Flogas Gas Bill 2025-10", FLOGAS_GAS_OLD)                # present read E
    assert not pc.estimated_read("Flogas Gas Bill 2026-12", FLOGAS_GAS_NEW)            # present read A
    assert pc.estimated_read("Flogas Gas Bill 2026-12", FLOGAS_GAS_NEW.replace("1100 A A", "1100 E E"))
    assert not pc.estimated_read("Flogas Electricity Bill 2026-11", FLOGAS_ELEC)


@pytest.mark.parametrize("name,title,created,text,expected", [
    ("AIB", "AIB Statement 2026-12 (13 Nov–17 Dec)", D(2026, 12, 17), "", (D(2026, 11, 13), D(2026, 12, 17))),
    ("AIB", "AIB Statement 2026-01 (15 Dec 2025–14 Jan 2026)", D(2026, 1, 14), "", (D(2025, 12, 15), D(2026, 1, 14))),
    ("Pure Telecom", "Pure Telecom Bill 2026-03", D(2026, 3, 1), PURE, (D(2026, 3, 1), D(2026, 3, 31))),
    ("GoMo", "GoMo Bill 2026-03", D(2026, 3, 2), GOMO, (D(2026, 3, 1), D(2026, 3, 31))),
    ("Lidl Connect", "Lidl Connect Receipt 2026-12-02", D(2026, 12, 2), LIDL, (D(2026, 12, 7), D(2027, 1, 6))),
])
def test_periods(name, title, created, text, expected):
    f = pc.period_fields(name, "Bill", title, created, text)
    assert (f.get("Period start"), f.get("Period end")) == expected


def test_lidl_title_does_not_get_a_calendar_month_period():
    # "…Receipt 2026-12-02" must not be read as the whole of December
    f = pc.period_fields("Lidl Connect", "Receipt", "Lidl Connect Receipt 2026-12-02", D(2026, 12, 2), "")
    assert f == {}


# ---- manuals and renewals ------------------------------------------------------------
def test_manufacturers():
    brands = CFG["manufacturers"]
    assert pc.manufacturer("SDA0000_Ice_Maker_IM_Daewoo_14-11-2025", "", brands) == "Daewoo"
    assert pc.manufacturer("x", "12KG ICE MAKER DAEWOO Model No.", brands) == "Daewoo"
    assert pc.manufacturer("Amp - Fender Tone Master", "", brands) == "Fender"
    assert pc.manufacturer("Notes", "Nothing here", brands) is None


def test_valid_until():
    created = D(2026, 1, 10)
    assert pc.valid_until("X", "Certificate", "x", created, "Valid until 02/02/2033") == {"Valid until": D(2033, 2, 2)}
    assert pc.valid_until("X", "Insurance", "x", created,
                          "Period of insurance 18/11/2026 to 17/11/2027") == {"Valid until": D(2027, 11, 17)}
    assert pc.valid_until("Allianz", "Insurance", "Allianz Home insurance 2026-01", created, "") == {"Valid until": D(2027, 1, 9)}
    assert pc.valid_until("X", "Letter", "x", created, "Date of birth 01/01/1980") == {}
