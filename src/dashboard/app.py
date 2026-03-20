"""AGP Bank Reconciliation Dashboard — Streamlit app."""

import sys
from pathlib import Path

import streamlit as st

# Ensure project root is on sys.path so src imports work
_project_root = str(Path(__file__).resolve().parents[2])
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from src.loaders import load_kyriba_transactions, load_netsuite_bills
from src.matching.engine import run_matching
from src.dashboard.formatters import (
    bills_to_dataframe,
    bill_links_to_dataframe,
    compute_tier_summary,
    results_to_dataframe,
)

# ── Page Config ──────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="AGP Bank Reconciliation",
    page_icon="🏦",
    layout="wide",
)

st.title("AGP Bank Reconciliation Dashboard")

# ── Sidebar: Data Loading ────────────────────────────────────────────────────

with st.sidebar:
    st.header("Data Source")

    data_mode = st.radio(
        "Load data from:",
        ["Sample files", "Upload files"],
        index=0,
    )

    if data_mode == "Sample files":
        kyriba_path = "data/samples/Cash flow 260312.xlsx"
        netsuite_path = "data/samples/MIS 2603 H1 - format Split.xlsx"
        sheet_name = "SG&A"
        st.caption(f"Kyriba: `{kyriba_path}`")
        st.caption(f"NetSuite: `{netsuite_path}` (sheet: {sheet_name})")
        load_clicked = st.button("Load & Run Matching", type="primary", width="stretch")

        if load_clicked:
            with st.spinner("Loading data and running matching engine..."):
                txns = load_kyriba_transactions(kyriba_path)
                bills = load_netsuite_bills(netsuite_path, sheet_name=sheet_name)
                results, summary = run_matching(txns, bills)
                # Collect unmatched bill IDs
                matched_bill_ids = set()
                for r in results:
                    if r.is_matched or r.status.value == "MULTI_MATCHED":
                        for bl in r.matched_bills:
                            matched_bill_ids.add(bl.bill.id)
                unmatched_bills = [b for b in bills if b.id not in matched_bill_ids]

                st.session_state["txns"] = txns
                st.session_state["bills"] = bills
                st.session_state["results"] = results
                st.session_state["summary"] = summary
                st.session_state["unmatched_bills"] = unmatched_bills

    else:
        kyriba_file = st.file_uploader("Kyriba Cash Block (.xlsx)", type=["xlsx"])
        netsuite_file = st.file_uploader("NetSuite MIS (.xlsx)", type=["xlsx"])
        sheet_name = st.text_input("NetSuite sheet name", value="SG&A")
        load_clicked = st.button("Load & Run Matching", type="primary", width="stretch")

        if load_clicked and kyriba_file and netsuite_file:
            with st.spinner("Loading data and running matching engine..."):
                txns = load_kyriba_transactions(kyriba_file)
                bills = load_netsuite_bills(netsuite_file, sheet_name=sheet_name)
                results, summary = run_matching(txns, bills)
                matched_bill_ids = set()
                for r in results:
                    if r.is_matched or r.status.value == "MULTI_MATCHED":
                        for bl in r.matched_bills:
                            matched_bill_ids.add(bl.bill.id)
                unmatched_bills = [b for b in bills if b.id not in matched_bill_ids]

                st.session_state["txns"] = txns
                st.session_state["bills"] = bills
                st.session_state["results"] = results
                st.session_state["summary"] = summary
                st.session_state["unmatched_bills"] = unmatched_bills
        elif load_clicked:
            st.warning("Please upload both files.")

    # Sidebar quick stats
    if "summary" in st.session_state:
        st.divider()
        s = st.session_state["summary"]
        st.metric("Transactions (debits)", s.total_transactions)
        st.metric("Open Bills", s.total_bills)
        st.metric("Match Rate", f"{s.match_rate:.1%}")

# ── Main Content ─────────────────────────────────────────────────────────────

if "results" not in st.session_state:
    st.info("Load data from the sidebar to begin.")
    st.stop()

results = st.session_state["results"]
summary = st.session_state["summary"]
unmatched_bills = st.session_state["unmatched_bills"]

# ── Tabs ─────────────────────────────────────────────────────────────────────

tab_summary, tab_results, tab_unmatched, tab_narrative = st.tabs([
    "Summary",
    "Match Results",
    "Unmatched Bills",
    "Narrative Parser",
])

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 1: Summary
# ═══════════════════════════════════════════════════════════════════════════════

with tab_summary:
    # KPI row
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Match Rate", f"{summary.match_rate:.1%}")
    with col2:
        st.metric("Matched Value", f"{float(summary.total_matched_value):,.2f}")
    with col3:
        st.metric("Unmatched Value", f"{float(summary.total_unmatched_value):,.2f}")
    with col4:
        matched_count = summary.tier1_matches + summary.tier2_matches + summary.tier3_matches + summary.tier4_matches
        st.metric("Matched / Total", f"{matched_count} / {summary.total_transactions}")

    st.divider()

    # Tier breakdown
    col_chart, col_table = st.columns([1, 1])

    tier_df = compute_tier_summary(results)

    with col_table:
        st.subheader("Breakdown by Tier")
        if not tier_df.empty:
            st.dataframe(
                tier_df,
                hide_index=True,
                width="stretch",
                column_config={
                    "Total Value": st.column_config.NumberColumn(format="%.2f"),
                },
            )

    with col_chart:
        st.subheader("Distribution")
        if not tier_df.empty:
            chart_df = tier_df.set_index("Tier")[["Count"]]
            st.bar_chart(chart_df)

    # Detailed counts
    st.divider()
    st.subheader("Tier Counts")
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    with c1:
        st.metric("Tier 1 (Ref)", summary.tier1_matches)
    with c2:
        st.metric("Tier 2 (Amt+Vndr+Dt)", summary.tier2_matches)
    with c3:
        st.metric("Tier 3 (Amt+Dt)", summary.tier3_matches)
    with c4:
        st.metric("Tier 4 (Combo)", summary.tier4_matches)
    with c5:
        st.metric("Partial", summary.partial_matches)
    with c6:
        st.metric("Unmatched", summary.unmatched_txns)


# ═══════════════════════════════════════════════════════════════════════════════
# TAB 2: Match Results
# ═══════════════════════════════════════════════════════════════════════════════

with tab_results:
    # Filters
    filter_col1, filter_col2, filter_col3 = st.columns(3)

    all_statuses = sorted(set(r.status.value for r in results))
    with filter_col1:
        selected_statuses = st.multiselect(
            "Status",
            options=all_statuses,
            default=all_statuses,
        )

    all_tiers = sorted(set(
        (r.method.value if r.method else "N/A") for r in results
    ))
    with filter_col2:
        selected_tiers = st.multiselect(
            "Method/Tier",
            options=all_tiers,
            default=all_tiers,
        )

    with filter_col3:
        conf_range = st.slider("Confidence", 0.0, 1.0, (0.0, 1.0), 0.05)

    # Filter results
    filtered = [
        r for r in results
        if r.status.value in selected_statuses
        and (r.method.value if r.method else "N/A") in selected_tiers
        and conf_range[0] <= r.confidence <= conf_range[1]
    ]

    st.caption(f"Showing {len(filtered)} of {len(results)} results")

    # Results table
    if filtered:
        df = results_to_dataframe(filtered)
        st.dataframe(
            df,
            hide_index=True,
            width="stretch",
            column_config={
                "Amount": st.column_config.NumberColumn(format="%.2f"),
                "Matched Amount": st.column_config.NumberColumn(format="%.2f"),
                "Confidence": st.column_config.NumberColumn(format="%.0%%"),
            },
        )

        # Drill-down
        st.divider()
        st.subheader("Transaction Detail")

        txn_options = {
            f"Txn #{r.transaction.id} — {r.status.value} ({r.transaction.currency} {float(r.transaction.flow_amount):,.2f})": i
            for i, r in enumerate(filtered)
        }
        selected_label = st.selectbox("Select transaction to inspect", options=list(txn_options.keys()))

        if selected_label:
            idx = txn_options[selected_label]
            r = filtered[idx]
            txn = r.transaction

            detail_left, detail_right = st.columns(2)

            with detail_left:
                st.markdown("**Transaction**")
                st.markdown(f"**Account:** `{txn.account_code}` — {txn.account_description}")
                st.markdown(f"**Dates:** Txn: {txn.transaction_date} | Value: {txn.value_date}")
                st.markdown(f"**Amount:** {txn.currency} {float(txn.signed_amount):,.2f}")
                st.markdown(f"**Flow:** `{txn.flow_code}` — {txn.flow_description or ''}")
                st.markdown(f"**Reference:** `{txn.reference}`")

                st.markdown("**Parsed Fields**")
                st.markdown(f"- Vendor: **{txn.parsed_vendor_name or '—'}**")
                st.markdown(f"- Invoice Refs: **{', '.join(txn.parsed_invoice_refs) if txn.parsed_invoice_refs else '—'}**")
                st.markdown(f"- IBAN: `{txn.parsed_iban or '—'}`")
                st.markdown(f"- EREF: `{txn.parsed_eref or '—'}`")

                st.markdown("**Raw Narrative**")
                st.code(txn.description, language=None)

            with detail_right:
                st.markdown("**Match Result**")
                st.markdown(f"- Status: **{r.status.value}**")
                st.markdown(f"- Method: **{r.method.value if r.method else 'N/A'}**")
                st.markdown(f"- Confidence: **{r.confidence:.0%}**")
                if r.notes:
                    st.markdown(f"- Notes: {r.notes}")

                if r.matched_bills:
                    st.markdown("**Matched Bill(s)**")
                    bl_df = bill_links_to_dataframe(r.matched_bills)
                    st.dataframe(
                        bl_df,
                        hide_index=True,
                        width="stretch",
                        column_config={
                            "Amount": st.column_config.NumberColumn(format="%.2f"),
                            "Applied Amount": st.column_config.NumberColumn(format="%.2f"),
                        },
                    )
                else:
                    st.info("No bills matched for this transaction.")
    else:
        st.warning("No results match the current filters.")


# ═══════════════════════════════════════════════════════════════════════════════
# TAB 3: Unmatched Bills
# ═══════════════════════════════════════════════════════════════════════════════

with tab_unmatched:
    st.subheader(f"Unmatched Bills ({len(unmatched_bills)})")

    if unmatched_bills:
        # Filters
        ub_col1, ub_col2 = st.columns(2)
        with ub_col1:
            vendor_search = st.text_input("Search vendor name", key="ub_vendor_search")
        with ub_col2:
            ub_currencies = sorted(set(b.currency for b in unmatched_bills))
            selected_currencies = st.multiselect(
                "Currency", options=ub_currencies, default=ub_currencies, key="ub_currency"
            )

        filtered_bills = unmatched_bills
        if vendor_search:
            filtered_bills = [
                b for b in filtered_bills
                if vendor_search.lower() in (b.vendor_name or "").lower()
            ]
        if selected_currencies:
            filtered_bills = [b for b in filtered_bills if b.currency in selected_currencies]

        st.caption(f"Showing {len(filtered_bills)} of {len(unmatched_bills)} unmatched bills")

        bills_df = bills_to_dataframe(filtered_bills)
        st.dataframe(
            bills_df,
            hide_index=True,
            width="stretch",
            column_config={
                "Amount": st.column_config.NumberColumn(format="%.2f"),
                "Amount (EUR)": st.column_config.NumberColumn(format="%.2f"),
            },
        )
    else:
        st.success("All bills have been matched!")


# ═══════════════════════════════════════════════════════════════════════════════
# TAB 4: Narrative Parser
# ═══════════════════════════════════════════════════════════════════════════════

with tab_narrative:
    st.subheader("Narrative Parser Results")
    st.caption("Shows what the parser extracted from each bank narrative — useful for validating parser accuracy.")

    txns = st.session_state.get("txns", [])
    if txns:
        parser_rows = []
        for t in txns:
            parser_rows.append({
                "Txn #": t.id,
                "Account": t.account_code,
                "Currency": t.currency,
                "Amount": float(t.flow_amount),
                "Flow Code": t.flow_code or "",
                "Parsed Vendor": t.parsed_vendor_name or "",
                "Parsed Refs": ", ".join(t.parsed_invoice_refs) if t.parsed_invoice_refs else "",
                "Parsed IBAN": t.parsed_iban or "",
                "Parsed EREF": t.parsed_eref or "",
                "Has Vendor": "Yes" if t.parsed_vendor_name else "No",
                "Has Refs": "Yes" if t.parsed_invoice_refs else "No",
            })
        # Summary metrics
        total = len(parser_rows)
        with_vendor = sum(1 for r in parser_rows if r["Has Vendor"] == "Yes")
        with_refs = sum(1 for r in parser_rows if r["Has Refs"] == "Yes")

        mc1, mc2, mc3 = st.columns(3)
        with mc1:
            st.metric("Total Transactions", total)
        with mc2:
            st.metric("Vendor Extracted", f"{with_vendor}/{total} ({with_vendor/total:.0%})" if total else "0")
        with mc3:
            st.metric("Refs Extracted", f"{with_refs}/{total} ({with_refs/total:.0%})" if total else "0")

        import pandas as pd
        parser_df = pd.DataFrame(parser_rows) if parser_rows else pd.DataFrame()
        st.dataframe(
            parser_df,
            hide_index=True,
            width="stretch",
            column_config={
                "Amount": st.column_config.NumberColumn(format="%.2f"),
            },
        )

        # Narrative viewer
        st.divider()
        st.subheader("Raw Narrative Viewer")
        txn_select = st.selectbox(
            "Select transaction",
            options=range(len(txns)),
            format_func=lambda i: f"Txn #{txns[i].id} — {txns[i].account_code} ({txns[i].currency} {float(txns[i].flow_amount):,.2f})",
            key="narrative_txn_select",
        )
        if txn_select is not None:
            t = txns[txn_select]
            st.code(t.description, language=None)
            if t.parsed_vendor_name:
                st.success(f"Vendor: **{t.parsed_vendor_name}**")
            else:
                st.warning("No vendor name extracted")
            if t.parsed_invoice_refs:
                st.success(f"Invoice refs: **{', '.join(t.parsed_invoice_refs)}**")
            else:
                st.warning("No invoice references extracted")
    else:
        st.info("Load data to see parser results.")
