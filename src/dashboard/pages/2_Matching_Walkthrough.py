"""Step-by-step matching walkthrough — explains how transactions match to invoices."""

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

_project_root = str(Path(__file__).resolve().parents[3])
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from src.loaders import load_kyriba_transactions, load_netsuite_bills
from src.matching.engine import AMOUNT_TOLERANCE, DATE_WINDOW_DAYS, VENDOR_FUZZY_THRESHOLD
from src.models.data_models import MatchStatus
from src.dashboard.trace import run_matching_traced, MatchTrace

# ── Page Config ──────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="Matching Walkthrough",
    page_icon="🔍",
    layout="wide",
)

st.title("How Transactions Match to Invoices")

# ── Load Data ────────────────────────────────────────────────────────────────

with st.sidebar:
    st.header("Data Source")
    data_mode = st.radio(
        "Load data from:",
        ["Sample files", "Upload files"],
        index=0,
        key="walk_data_mode",
    )

    if data_mode == "Sample files":
        kyriba_path = "data/samples/Cash flow 260312.xlsx"
        netsuite_path = "data/samples/MIS 2603 H1 - format Split.xlsx"
        sheet_name = "SG&A"
        load_clicked = st.button("Run Walkthrough", type="primary", width="stretch")

        if load_clicked:
            with st.spinner("Running traced matching..."):
                txns = load_kyriba_transactions(kyriba_path)
                bills = load_netsuite_bills(netsuite_path, sheet_name=sheet_name)
                trace = run_matching_traced(txns, bills)
                st.session_state["trace"] = trace
                st.session_state["bills_data"] = bills
    else:
        kyriba_file = st.file_uploader("Kyriba Cash Block (.xlsx)", type=["xlsx"], key="walk_kyriba")
        netsuite_file = st.file_uploader("NetSuite MIS (.xlsx)", type=["xlsx"], key="walk_netsuite")
        sheet_name = st.text_input("NetSuite sheet name", value="SG&A", key="walk_sheet")
        load_clicked = st.button("Run Walkthrough", type="primary", width="stretch")

        if load_clicked and kyriba_file and netsuite_file:
            with st.spinner("Running traced matching..."):
                txns = load_kyriba_transactions(kyriba_file)
                bills = load_netsuite_bills(netsuite_file, sheet_name=sheet_name)
                trace = run_matching_traced(txns, bills)
                st.session_state["trace"] = trace
                st.session_state["bills_data"] = bills
        elif load_clicked:
            st.warning("Please upload both files.")


if "trace" not in st.session_state:
    st.info("Click **Run Walkthrough** in the sidebar to begin.")
    st.stop()

trace: MatchTrace = st.session_state["trace"]

# ═════════════════════════════════════════════════════════════════════════════
# THE BIG PICTURE
# ═════════════════════════════════════════════════════════════════════════════

st.header("The Big Picture")

st.markdown("""
We have **two data sources** and we need to figure out which bank payment corresponds to which vendor invoice:

| | **Kyriba (Bank Side)** | **NetSuite (Accounting Side)** |
|---|---|---|
| **What is it?** | A bank transaction — money leaving the account | An open vendor bill — an invoice waiting to be paid |
| **Key fields** | Amount, Currency, Description (free text) | Amount, Currency, Vendor Name, Invoice Number |
| **The problem** | The bank doesn't know which invoice this payment is for | NetSuite doesn't know which bank transaction paid this bill |

**The matching engine tries to connect the two** by comparing amounts, extracting vendor/invoice info from the bank's free-text narrative, and looking for matches in the bill list.
""")

st.markdown("""
#### How the 5-tier pipeline works

Each transaction goes through 5 tiers **in order**. If a tier matches it, it stops there. If not, it falls through to the next tier. Each tier is less strict (and less confident) than the previous one:

1. **Tier 1 — Invoice Reference**: Did the bank narrative contain an invoice number that matches a bill? (Highest confidence: 95%)
2. **Tier 2 — Amount + Vendor + Date**: Does the amount match AND does the vendor name in the narrative fuzzy-match a bill vendor? (85%)
3. **Tier 3 — Amount + Date**: Does the amount match a bill, ignoring vendor? (60%)
4. **Tier 4 — Combination**: Can we find 2+ bills whose amounts add up to this transaction? (55-75%)
5. **Tier 5 — Unmatched**: Nothing worked. Flag for manual review.

Once a bill is matched in any tier, it's **removed from the pool** so it can't be matched again.
""")

# ═════════════════════════════════════════════════════════════════════════════
# STEP 0: What data do we have?
# ═════════════════════════════════════════════════════════════════════════════

st.header("Step 1: Loading the Data")

col1, col2, col3, col4 = st.columns(4)
with col1:
    st.metric("Total Transactions", len(trace.all_txns))
with col2:
    st.metric("Debits (payments out)", len(trace.debit_txns))
with col3:
    st.metric("Credits (money in)", len(trace.credit_txns))
with col4:
    st.metric("Open Bills", trace.total_bills)

st.markdown(f"""
**Why only debits?** Credits are money coming *in* (e.g., refunds, interest). We're trying to match
*outgoing payments* to vendor invoices, so only the **{len(trace.debit_txns)} debit transactions** enter the pipeline.
The {len(trace.credit_txns)} credits are ignored.
""")

with st.expander("View the debit transactions"):
    rows = []
    for t in trace.debit_txns:
        rows.append({
            "Txn #": t.id,
            "Account": t.account_code,
            "Currency": t.currency,
            "Amount": float(t.flow_amount),
            "Value Date": str(t.value_date),
            "Description (first 100 chars)": (t.description or "")[:100],
        })
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

# ═════════════════════════════════════════════════════════════════════════════
# STEP 1: Narrative Parsing
# ═════════════════════════════════════════════════════════════════════════════

st.header("Step 2: Reading the Bank Narrative")

st.markdown("""
The bank **Description** field is free text that looks different depending on the bank. For example:

```
ABN AMRO (SEPA format):     /TRTP/SEPA Credit Transfer/IBAN/DE89.../NAME/Heravesta GmbH/REMI/INV-12345
NordLB (free text):         KANZLEI DR. KRAMER RE.NR. 26020 IBAN: DE12345...
NatWest (minimal):          JONES LANG LASALLE LTD
```

The parser reads each narrative and tries to extract:
- **Vendor name** — who was paid (e.g., "Heravesta GmbH", "Kanzlei Dr. Kramer")
- **Invoice references** — any invoice numbers mentioned (e.g., "INV-12345", "26020")

These extracted values are what the matching engine uses to find the right bill.
""")

total = len(trace.debit_txns)
with_vendor = sum(1 for t in trace.debit_txns if t.parsed_vendor_name)
with_refs = sum(1 for t in trace.debit_txns if t.parsed_invoice_refs)

col1, col2, col3 = st.columns(3)
with col1:
    st.metric("Vendor Extracted", f"{with_vendor}/{total}")
with col2:
    st.metric("Invoice Refs Extracted", f"{with_refs}/{total}")
with col3:
    st.metric("Parser Hit Rate (Vendor)", f"{with_vendor/total:.0%}" if total else "0%")

with st.expander("View what the parser extracted from each transaction"):
    parse_rows = []
    for t in trace.debit_txns:
        parse_rows.append({
            "Txn #": t.id,
            "Vendor Found?": "Yes" if t.parsed_vendor_name else "No",
            "Extracted Vendor": t.parsed_vendor_name or "(none)",
            "Refs Found?": "Yes" if t.parsed_invoice_refs else "No",
            "Extracted Invoice Refs": ", ".join(t.parsed_invoice_refs) if t.parsed_invoice_refs else "(none)",
            "Raw Narrative (first 80)": (t.description or "")[:80],
        })
    st.dataframe(pd.DataFrame(parse_rows), hide_index=True, width="stretch")

# ═════════════════════════════════════════════════════════════════════════════
# TIER 1: Reference Match
# ═════════════════════════════════════════════════════════════════════════════

tier1 = trace.tier_traces[0]

st.header("Step 3: Tier 1 — Invoice Reference Match")

st.markdown(f"""
**Logic:** If the parser found an invoice number in the bank narrative, check if any bill in NetSuite
has that same number in its **Invoice Number** field (`otherrefnum`).

**How the comparison works:**
```
Bank narrative says:     "...REMI/961686546..."  -->  parser extracts "961686546"
NetSuite bill has:       Invoice Number = "961686546, 10001793188"
                         Split by comma -->  ["961686546", "10001793188"]
                         "961686546" matches!  -->  MATCHED (confidence 95%)
```

**Rules:**
- Invoice refs shorter than 4 characters are skipped (too likely to be false matches)
- If the bill has comma-separated invoice numbers, each part is checked independently

**Result:** {sum(1 for r in tier1.results if r.is_matched)} matched,
{len(tier1.passed_txns)} passed to Tier 2.
""")

col1, col2, col3 = st.columns(3)
with col1:
    st.metric("Transactions In", len(tier1.input_txns))
with col2:
    matched_1 = sum(1 for r in tier1.results if r.is_matched)
    st.metric("Matched", matched_1)
with col3:
    st.metric("Passed to Tier 2", len(tier1.passed_txns))

with st.expander(f"See what happened to each transaction in Tier 1"):
    for detail in tier1.details:
        outcome = detail.get("outcome", "skipped")
        txn_id = detail["txn_id"]
        amount = float(detail["amount"])
        currency = detail["currency"]
        refs = detail.get("parsed_refs", [])

        if outcome == "skipped":
            st.markdown(
                f"**Txn #{txn_id}** ({currency} {amount:,.2f}) — :gray[SKIPPED] — "
                f"No invoice refs found in narrative"
            )
        elif outcome == "matched":
            st.markdown(
                f"**Txn #{txn_id}** ({currency} {amount:,.2f}) — :green[MATCHED] — "
                f"Ref `{', '.join(refs)}` matched bill `{detail.get('matched_bill', '')}` "
                f"from **{detail.get('matched_vendor', '')}**"
            )
        else:
            st.markdown(
                f"**Txn #{txn_id}** ({currency} {amount:,.2f}) — :red[NO MATCH] — "
                f"Refs `{', '.join(refs)}` not found in any bill"
            )

# ═════════════════════════════════════════════════════════════════════════════
# TIER 2: Amount + Vendor + Date
# ═════════════════════════════════════════════════════════════════════════════

tier2 = trace.tier_traces[1]

st.header("Step 4: Tier 2 — Amount + Vendor + Date")

st.markdown(f"""
**Logic:** For transactions that didn't match in Tier 1, try matching by **three criteria together**:

1. **Amount must match** — transaction amount equals bill amount (within {AMOUNT_TOLERANCE} tolerance)
2. **Currency must match** — EUR transaction only matches EUR bill
3. **Vendor name must be similar** — the vendor extracted from the bank narrative is compared
   to each bill's vendor name using "fuzzy matching" (handles typos, abbreviations, word order)
4. **Date must be in range** — transaction value date must be within {DATE_WINDOW_DAYS} days of bill due date

**How fuzzy vendor matching works:**
```
Bank narrative vendor:    "HERAVESTA"
NetSuite bill vendor:     "Heravesta GmbH"

Step 1: Normalize both  -->  strip "gmbh", lowercase  -->  "heravesta" vs "heravesta"
Step 2: Compare          -->  fuzzy score = 100 (perfect match)
Step 3: Threshold        -->  100 >= {VENDOR_FUZZY_THRESHOLD}?  Yes  -->  vendor matches!
```

**Outcomes:**
- If exactly **1 bill** matches all criteria -> **MATCHED** (confidence 85%)
- If **multiple bills** match -> **PARTIAL MATCH** (needs human review)
- If **no bills** match -> passed to Tier 3

**Result:** {sum(1 for r in tier2.results if r.is_matched)} matched,
{sum(1 for r in tier2.results if r.status == MatchStatus.PARTIAL_MATCH)} partial,
{len(tier2.passed_txns)} passed to Tier 3.
""")

col1, col2, col3, col4 = st.columns(4)
with col1:
    st.metric("Transactions In", len(tier2.input_txns))
with col2:
    st.metric("Matched", sum(1 for r in tier2.results if r.is_matched))
with col3:
    st.metric("Partial", sum(1 for r in tier2.results if r.status == MatchStatus.PARTIAL_MATCH))
with col4:
    st.metric("Passed to Tier 3", len(tier2.passed_txns))

with st.expander("See what happened to each transaction in Tier 2"):
    for detail in tier2.details:
        outcome = detail.get("outcome", "skipped")
        txn_id = detail["txn_id"]
        amount = float(detail["amount"])
        currency = detail["currency"]
        vendor = detail.get("parsed_vendor") or "(none)"

        if outcome == "skipped":
            st.markdown(
                f"**Txn #{txn_id}** ({currency} {amount:,.2f}) — :gray[SKIPPED] — "
                f"No vendor name was extracted from narrative, so can't do vendor matching"
            )
        elif outcome == "matched":
            st.markdown(
                f"**Txn #{txn_id}** ({currency} {amount:,.2f}, vendor: **{vendor}**) — "
                f":green[MATCHED] — {detail.get('notes', '')}"
            )
        elif outcome == "partial":
            st.markdown(
                f"**Txn #{txn_id}** ({currency} {amount:,.2f}, vendor: **{vendor}**) — "
                f":orange[PARTIAL] — {detail.get('notes', '')}"
            )
        else:
            st.markdown(
                f"**Txn #{txn_id}** ({currency} {amount:,.2f}, vendor: **{vendor}**) — "
                f":red[NO MATCH] — {detail.get('reason', '')}"
            )

        # Show vendor similarity scores if any were computed
        if detail.get("candidate_scores"):
            st.caption("Vendor similarity scores computed for bills with matching amount:")
            score_df = pd.DataFrame(detail["candidate_scores"])
            score_df = score_df.rename(columns={
                "bill_vendor": "Bill Vendor",
                "score": "Fuzzy Score",
                "passed_threshold": f"Passed ({VENDOR_FUZZY_THRESHOLD})?",
                "bill_amount": "Bill Amount",
                "bill_invoice": "Invoice #",
            })
            st.dataframe(score_df, hide_index=True, width="stretch")
        st.markdown("---")

# ═════════════════════════════════════════════════════════════════════════════
# TIER 3: Amount + Date
# ═════════════════════════════════════════════════════════════════════════════

tier3 = trace.tier_traces[2]

st.header("Step 5: Tier 3 — Amount + Date Only")

st.markdown(f"""
**Logic:** Same as Tier 2 but **without vendor matching**. This catches cases where
the parser couldn't extract a vendor name from the narrative.

Just checks:
1. **Amount matches** (within {AMOUNT_TOLERANCE})
2. **Currency matches**
3. **Date in range** ({DATE_WINDOW_DAYS} days)

**Why lower confidence (60%)?** Without confirming the vendor, there's a higher risk of a
false match — two different vendors might have bills for the same amount.

**Outcomes:**
- Exactly 1 bill matches -> **MATCHED** (60%)
- Multiple bills match same amount -> **PARTIAL MATCH** (40%, needs review)
- No bills match -> passed to Tier 4

**Result:** {sum(1 for r in tier3.results if r.is_matched)} matched,
{sum(1 for r in tier3.results if r.status == MatchStatus.PARTIAL_MATCH)} partial,
{len(tier3.passed_txns)} passed to Tier 4.
""")

col1, col2, col3, col4 = st.columns(4)
with col1:
    st.metric("Transactions In", len(tier3.input_txns))
with col2:
    st.metric("Matched", sum(1 for r in tier3.results if r.is_matched))
with col3:
    st.metric("Partial", sum(1 for r in tier3.results if r.status == MatchStatus.PARTIAL_MATCH))
with col4:
    st.metric("Passed to Tier 4", len(tier3.passed_txns))

with st.expander("See what happened to each transaction in Tier 3"):
    for detail in tier3.details:
        outcome = detail.get("outcome", "skipped")
        txn_id = detail["txn_id"]
        amount = float(detail["amount"])
        currency = detail["currency"]

        if outcome == "matched":
            st.markdown(
                f"**Txn #{txn_id}** ({currency} {amount:,.2f}) — :green[MATCHED] — "
                f"Found exactly 1 bill with this amount"
            )
        elif outcome == "partial":
            st.markdown(
                f"**Txn #{txn_id}** ({currency} {amount:,.2f}) — :orange[PARTIAL] — "
                f"{detail.get('notes', '')}"
            )
        else:
            st.markdown(
                f"**Txn #{txn_id}** ({currency} {amount:,.2f}) — :red[NO MATCH] — "
                f"No bills in the pool have this amount"
            )

        # Show bills with matching amounts
        if detail.get("amount_matches"):
            st.caption("Bills found with matching amount + currency:")
            match_df = pd.DataFrame(detail["amount_matches"])
            match_df = match_df.rename(columns={
                "bill_vendor": "Bill Vendor",
                "bill_amount": "Bill Amount",
                "bill_invoice": "Invoice #",
                "bill_due_date": "Due Date",
                "in_date_window": "In Date Window?",
            })
            st.dataframe(match_df, hide_index=True, width="stretch")
        st.markdown("---")

# ═════════════════════════════════════════════════════════════════════════════
# TIER 4: Combination Match
# ═════════════════════════════════════════════════════════════════════════════

tier4 = trace.tier_traces[3]

st.header("Step 6: Tier 4 — Combination Match (One-to-Many)")

st.markdown(f"""
**Logic:** Sometimes one bank payment covers **multiple invoices**. For example, a company
might pay 3 invoices at once in a single bank transfer:

```
Bank transaction:     EUR 15,000.00
Bill 1:               EUR  5,000.00   (Invoice A)
Bill 2:               EUR  7,500.00   (Invoice B)
Bill 3:               EUR  2,500.00   (Invoice C)
                      ─────────────
Sum:                  EUR 15,000.00   -->  Matches!
```

The engine tries all combinations of 2-10 bills to find a subset that sums to the
transaction amount.

**Performance safeguard:** With 347 bills, trying all combinations would take forever
(trillions of possibilities). So:
- If a vendor was parsed, only try bills from that vendor first (small pool)
- Cap the candidate pool at 30 bills maximum
- Only try bills whose individual amount is smaller than the transaction amount

**Outcomes:**
- Exactly 1 valid combination -> **MULTI-MATCHED** (55-75%)
- Multiple possible combinations -> **PARTIAL MATCH** (ambiguous)
- No combination found -> passed to Tier 5

**Result:** {sum(1 for r in tier4.results if r.is_matched or r.status == MatchStatus.MULTI_MATCHED)} matched,
{sum(1 for r in tier4.results if r.status == MatchStatus.PARTIAL_MATCH)} partial,
{len(tier4.passed_txns)} passed to Tier 5.
""")

col1, col2, col3, col4 = st.columns(4)
with col1:
    st.metric("Transactions In", len(tier4.input_txns))
with col2:
    matched_4 = sum(1 for r in tier4.results if r.is_matched or r.status == MatchStatus.MULTI_MATCHED)
    st.metric("Matched", matched_4)
with col3:
    st.metric("Partial", sum(1 for r in tier4.results if r.status == MatchStatus.PARTIAL_MATCH))
with col4:
    st.metric("Passed to Tier 5", len(tier4.passed_txns))

with st.expander("See what happened to each transaction in Tier 4"):
    for detail in tier4.details:
        outcome = detail.get("outcome", "skipped")
        txn_id = detail["txn_id"]
        amount = float(detail["amount"])
        currency = detail["currency"]
        pool_size = detail.get("pool_size", 0)

        if outcome == "matched":
            combo_size = detail.get("combo_size", "?")
            st.markdown(
                f"**Txn #{txn_id}** ({currency} {amount:,.2f}) — :green[MATCHED] — "
                f"Found {combo_size} bills that sum to this amount (pool: {pool_size} bills)"
            )
        elif outcome == "partial":
            st.markdown(
                f"**Txn #{txn_id}** ({currency} {amount:,.2f}) — :orange[PARTIAL] — "
                f"Multiple possible combinations found (pool: {pool_size} bills)"
            )
        else:
            st.markdown(
                f"**Txn #{txn_id}** ({currency} {amount:,.2f}) — :red[NO MATCH] — "
                f"{detail.get('reason', '')} (pool: {pool_size} bills)"
            )
        st.markdown("---")

# ═════════════════════════════════════════════════════════════════════════════
# TIER 5: Unmatched
# ═════════════════════════════════════════════════════════════════════════════

tier5 = trace.tier_traces[4]

st.header("Step 7: Tier 5 — Unmatched (Manual Review)")

st.markdown(f"""
**{len(tier5.results)} transactions** could not be matched in any tier. Common reasons:

- **Vendor not in bill list** — the vendor might not have any open bills in NetSuite
  (e.g., bank fees, tax payments, intercompany transfers)
- **SEPA batch payment** — one bank line aggregates multiple payments with no detail
- **Already paid** — the corresponding bill was already marked as paid in NetSuite
- **Different subsidiary** — the bank account belongs to a different entity than the bills
  (entity filtering is not yet implemented)

These transactions need to be reviewed manually by the finance team.
""")

if tier5.results:
    unmatched_rows = []
    for r in tier5.results:
        t = r.transaction
        unmatched_rows.append({
            "Txn #": t.id,
            "Account": t.account_code,
            "Currency": t.currency,
            "Amount": float(t.flow_amount),
            "Parsed Vendor": t.parsed_vendor_name or "(none)",
            "Flow Type": t.flow_description or t.flow_code or "",
            "Narrative (first 120 chars)": (t.description or "")[:120],
        })
    st.dataframe(pd.DataFrame(unmatched_rows), hide_index=True, width="stretch")

# ═════════════════════════════════════════════════════════════════════════════
# PIPELINE SUMMARY
# ═════════════════════════════════════════════════════════════════════════════

st.header("Pipeline Summary")

st.markdown("How transactions flowed through the pipeline:")

funnel_data = []
for tt in trace.tier_traces:
    matched = sum(1 for r in tt.results if r.is_matched or r.status == MatchStatus.MULTI_MATCHED)
    partial = sum(1 for r in tt.results if r.status == MatchStatus.PARTIAL_MATCH)
    if tt.tier_number <= 4:
        funnel_data.append({
            "Tier": f"T{tt.tier_number}: {tt.tier_name}",
            "Txns Entering": len(tt.input_txns),
            "Matched": matched,
            "Partial (needs review)": partial,
            "Passed to Next Tier": len(tt.passed_txns),
            "Bills Remaining in Pool": tt.remaining_bills_count,
        })
    else:
        funnel_data.append({
            "Tier": f"T{tt.tier_number}: {tt.tier_name}",
            "Txns Entering": len(tt.input_txns),
            "Matched": 0,
            "Partial (needs review)": 0,
            "Passed to Next Tier": 0,
            "Bills Remaining in Pool": tt.remaining_bills_count,
        })

st.dataframe(pd.DataFrame(funnel_data), hide_index=True, width="stretch")

# Visual flow
total_debits = len(trace.debit_txns)
total_matched = sum(
    sum(1 for r in tt.results if r.is_matched or r.status == MatchStatus.MULTI_MATCHED)
    for tt in trace.tier_traces
)
total_partial = sum(
    sum(1 for r in tt.results if r.status == MatchStatus.PARTIAL_MATCH)
    for tt in trace.tier_traces
)
total_unmatched = len(tier5.results)

col1, col2, col3, col4 = st.columns(4)
with col1:
    st.metric("Total Debits", total_debits)
with col2:
    st.metric("Matched", total_matched, delta=f"{total_matched/total_debits:.0%}" if total_debits else None)
with col3:
    st.metric("Partial (review)", total_partial)
with col4:
    st.metric("Unmatched", total_unmatched)

st.markdown("""
---
**Key configuration values used:**
""")

config_cols = st.columns(5)
with config_cols[0]:
    st.code(f"Amount Tolerance: {AMOUNT_TOLERANCE}")
with config_cols[1]:
    st.code(f"Date Window: {DATE_WINDOW_DAYS} days")
with config_cols[2]:
    st.code(f"Vendor Threshold: {VENDOR_FUZZY_THRESHOLD}/100")
with config_cols[3]:
    st.code("Max Combo Size: 10")
with config_cols[4]:
    st.code("Max Candidates: 30")
