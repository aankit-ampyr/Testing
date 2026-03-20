"""Kyriba Cash Block data explorer — shows and describes every column."""

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

_project_root = str(Path(__file__).resolve().parents[3])
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

# ── Page Config ──────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="Kyriba Data Explorer",
    page_icon="🏦",
    layout="wide",
)

st.title("Kyriba Cash Block — Data Explorer")
st.caption("Explore every column in the Kyriba Cash Block Excel export and understand what each field means.")

# ── Column Descriptions ─────────────────────────────────────────────────────

COLUMN_DOCS: dict[str, dict] = {
    "Account": {
        "description": "Kyriba bank account code. Identifies which bank account the transaction belongs to. Format is typically currency + bank abbreviation + account number.",
        "examples": "EURABNA06467, EURVOLK22801, GBPNATW58401",
        "used_in_matching": True,
        "usage": "Used to identify which service company (subsidiary) the transaction belongs to. Will be used for entity filtering.",
    },
    "Flow": {
        "description": "Flow type code. The prefix indicates direction: '-' = debit (money out), '+' = credit (money in). The suffix indicates payment type.",
        "examples": "-ESCT (SEPA Credit Transfer out), +ESCT (SEPA Credit Transfer in), -EDDT (SEPA Direct Debit out)",
        "used_in_matching": True,
        "usage": "The sign prefix determines if the transaction is a debit (outflow/payment) or credit (inflow). Only debits are matched against vendor bills.",
    },
    "Transaction date": {
        "description": "The date the transaction was recorded in the banking system.",
        "examples": "2026-03-11, 2026-03-12",
        "used_in_matching": False,
        "usage": "Informational. The Value date is used for matching instead.",
    },
    "Account description": {
        "description": "Human-readable name for the bank account, typically containing the account number and entity name.",
        "examples": "3110000_ASE Holdings 1, 3120084_Ampyr Solar Deutschland GmbH",
        "used_in_matching": False,
        "usage": "Display only. Helps identify which subsidiary owns the account.",
    },
    "Value date": {
        "description": "The date the funds actually moved (settlement date). This is the financially significant date.",
        "examples": "2026-03-11, 2026-03-12",
        "used_in_matching": True,
        "usage": "Compared against bill due dates in Tier 2 and Tier 3 matching. Date window is 180 days (bills can be months overdue).",
    },
    "Flow cur.": {
        "description": "Currency of the transaction flow.",
        "examples": "EUR, GBP",
        "used_in_matching": True,
        "usage": "Must match the bill's transaction currency. EUR transactions only match EUR bills, GBP only matches GBP.",
    },
    "Flow amount": {
        "description": "The unsigned amount of the transaction in the flow currency. Always positive regardless of direction.",
        "examples": "45883.00, 5000.00, 178.50",
        "used_in_matching": True,
        "usage": "Core matching field. Compared against bill amounts with a tolerance of 0.05. Also used in Tier 4 combination matching (sum of bill subset = flow amount).",
    },
    "Acct cur.": {
        "description": "Currency of the bank account itself. Usually the same as Flow cur. but can differ for multi-currency accounts.",
        "examples": "EUR, GBP",
        "used_in_matching": False,
        "usage": "Not used directly. Flow cur. is used for matching.",
    },
    "Description": {
        "description": "The bank narrative — free-text field containing payment details. This is the richest data source but format varies by bank. Can contain vendor names, invoice numbers, IBANs, payment references, and SEPA tags.",
        "examples": "SEPA format: '/TRTP/SEPA Credit Transfer/IBAN/DE89.../NAME/Heravesta.../REMI/961686546'\nFree text: 'Kanzlei Dr. Kramer RE.NR. 26020'",
        "used_in_matching": True,
        "usage": "PRIMARY matching field. The narrative parser extracts vendor names and invoice references from this text. Extracted vendor names are fuzzy-matched against NetSuite vendors. Extracted invoice refs are exact-matched against bill otherrefnum (Tier 1).",
    },
    "Account amount": {
        "description": "Transaction amount in the account's base currency. Same as Flow amount when currencies match.",
        "examples": "45883.00, 5000.00",
        "used_in_matching": False,
        "usage": "Not used. Flow amount is the matching field.",
    },
    "Flow status": {
        "description": "Status of the cash flow entry in Kyriba.",
        "examples": "Actual",
        "used_in_matching": False,
        "usage": "All transactions in the sample are 'Actual'. Forecast entries would be excluded.",
    },
    "Budget code": {
        "description": "Kyriba budget classification code. Typically empty in the sample data.",
        "examples": "(usually empty)",
        "used_in_matching": False,
        "usage": "Not used.",
    },
    "Reference": {
        "description": "Kyriba-internal payment reference. NOT the invoice number. This is Kyriba's own reference code for the transaction.",
        "examples": "INTCHIB00131;, 2IQMCH20261;",
        "used_in_matching": False,
        "usage": "NOT used for matching. Common mistake: this looks like it could be an invoice ref, but it's Kyriba-internal. The NatWest narrative parser may fall back to this field if no vendor is found in the Description.",
    },
    "Number": {
        "description": "Sequential transaction number within the cash flow export.",
        "examples": "1, 2, 3",
        "used_in_matching": False,
        "usage": "Not used. The row index is used as the transaction ID.",
    },
    "Fee amount": {
        "description": "Bank fee associated with the transaction. Usually 0.",
        "examples": "0",
        "used_in_matching": False,
        "usage": "Not used.",
    },
    "Accounting date": {
        "description": "Date the transaction was booked for accounting purposes.",
        "examples": "2026-03-11",
        "used_in_matching": False,
        "usage": "Not used. Value date is used instead.",
    },
    "Category": {
        "description": "Kyriba category classification. Typically empty.",
        "examples": "(usually empty)",
        "used_in_matching": False,
        "usage": "Not used.",
    },
    "User zone 2": {
        "description": "Custom Kyriba user-defined field. Empty in sample data.",
        "examples": "(empty)",
        "used_in_matching": False,
        "usage": "Not used.",
    },
    "User zone 3": {
        "description": "Custom Kyriba user-defined field. Empty in sample data.",
        "examples": "(empty)",
        "used_in_matching": False,
        "usage": "Not used.",
    },
    "User zone 4": {
        "description": "Custom Kyriba user-defined field. Empty in sample data.",
        "examples": "(empty)",
        "used_in_matching": False,
        "usage": "Not used.",
    },
    "User zone 5": {
        "description": "Custom Kyriba user-defined field. Empty in sample data.",
        "examples": "(empty)",
        "used_in_matching": False,
        "usage": "Not used.",
    },
    "Update date": {
        "description": "Date the record was last updated in Kyriba.",
        "examples": "2026-03-12",
        "used_in_matching": False,
        "usage": "Not used.",
    },
    "Update time": {
        "description": "Time the record was last updated in Kyriba.",
        "examples": "03:02:00",
        "used_in_matching": False,
        "usage": "Not used.",
    },
    "Origin": {
        "description": "Source identifier showing where the transaction came from in Kyriba (bank feed import batch).",
        "examples": "BK/26 03 120000001",
        "used_in_matching": False,
        "usage": "Stored on the transaction object but not used for matching.",
    },
    "GL status": {
        "description": "General ledger posting status. Typically empty.",
        "examples": "(usually empty)",
        "used_in_matching": False,
        "usage": "Not used.",
    },
    "Flow description": {
        "description": "Human-readable description of the flow type code.",
        "examples": "SEPA Credit Transfer, SEPA Direct Debit, Miscellaneous",
        "used_in_matching": False,
        "usage": "Display only. Helps understand the payment method.",
    },
    "Budget description": {
        "description": "Description for the budget code. Typically empty.",
        "examples": "(usually empty)",
        "used_in_matching": False,
        "usage": "Not used.",
    },
    "Comment": {
        "description": "Kyriba user comment field. Typically empty.",
        "examples": "(usually empty)",
        "used_in_matching": False,
        "usage": "Not used.",
    },
    "Export marker 1": {
        "description": "Kyriba export status marker.",
        "examples": "Not exported",
        "used_in_matching": False,
        "usage": "Not used.",
    },
    "Export marker 2": {
        "description": "Kyriba export status marker.",
        "examples": "Not exported",
        "used_in_matching": False,
        "usage": "Not used.",
    },
    "Export marker 3": {
        "description": "Kyriba export status marker.",
        "examples": "Not exported",
        "used_in_matching": False,
        "usage": "Not used.",
    },
}

# ── Sidebar: Load Data ───────────────────────────────────────────────────────

with st.sidebar:
    st.header("Data Source")
    data_mode = st.radio(
        "Load data from:",
        ["Sample file", "Upload file"],
        index=0,
        key="kyr_data_mode",
    )

    if data_mode == "Sample file":
        filepath = "data/samples/Cash flow 260312.xlsx"
        st.caption(f"`{filepath}`")
        load_clicked = st.button("Load Kyriba Data", type="primary", width="stretch")
        if load_clicked:
            st.session_state["kyr_df"] = pd.read_excel(filepath)
    else:
        uploaded = st.file_uploader("Kyriba Cash Block (.xlsx)", type=["xlsx"], key="kyr_upload")
        load_clicked = st.button("Load Kyriba Data", type="primary", width="stretch")
        if load_clicked and uploaded:
            st.session_state["kyr_df"] = pd.read_excel(uploaded)
        elif load_clicked:
            st.warning("Please upload a file.")

if "kyr_df" not in st.session_state:
    st.info("Click **Load Kyriba Data** in the sidebar to begin.")
    st.stop()

df = st.session_state["kyr_df"]

# ── Overview ─────────────────────────────────────────────────────────────────

st.header("File Overview")

col1, col2, col3 = st.columns(3)
with col1:
    st.metric("Rows", len(df))
with col2:
    st.metric("Columns", len(df.columns))
with col3:
    currencies = df["Flow cur."].unique().tolist() if "Flow cur." in df.columns else []
    st.metric("Currencies", ", ".join(str(c) for c in currencies))

# ── Column-by-Column Explorer ────────────────────────────────────────────────

st.header("Column Dictionary")

# Summary table
summary_rows = []
for col_name in df.columns:
    doc = COLUMN_DOCS.get(col_name, {})
    non_null = df[col_name].notna().sum()
    unique = df[col_name].nunique()
    summary_rows.append({
        "Column": col_name,
        "Type": str(df[col_name].dtype),
        "Non-Null": f"{non_null}/{len(df)}",
        "Unique Values": unique,
        "Used in Matching": "Yes" if doc.get("used_in_matching") else "No",
        "Description": (doc.get("description", "No documentation") or "")[:80],
    })

st.dataframe(pd.DataFrame(summary_rows), hide_index=True, width="stretch")

# ── Detailed Column View ────────────────────────────────────────────────────

st.header("Column Detail")

selected_col = st.selectbox(
    "Select a column to inspect",
    options=list(df.columns),
    key="kyr_col_select",
)

if selected_col:
    doc = COLUMN_DOCS.get(selected_col, {})

    col_left, col_right = st.columns([2, 1])

    with col_left:
        st.subheader(f"`{selected_col}`")

        if doc.get("used_in_matching"):
            st.success("Used in matching engine")
        else:
            st.info("Not used in matching engine")

        st.markdown(f"**Description:** {doc.get('description', 'No documentation available.')}")
        st.markdown(f"**Examples:** `{doc.get('examples', 'N/A')}`")
        st.markdown(f"**How it's used:** {doc.get('usage', 'N/A')}")

    with col_right:
        st.markdown("**Column Stats**")
        st.markdown(f"- Data type: `{df[selected_col].dtype}`")
        st.markdown(f"- Non-null: {df[selected_col].notna().sum()}/{len(df)}")
        st.markdown(f"- Null: {df[selected_col].isna().sum()}/{len(df)}")
        st.markdown(f"- Unique values: {df[selected_col].nunique()}")

    st.divider()

    # Show actual values
    st.subheader("Values in Data")

    if df[selected_col].dtype in ["float64", "int64"]:
        # Numeric: show distribution
        num_col1, num_col2 = st.columns(2)
        with num_col1:
            st.markdown("**Summary Statistics**")
            stats = df[selected_col].describe()
            st.dataframe(stats, width="stretch")
        with num_col2:
            non_null = df[selected_col].dropna()
            if len(non_null) > 0:
                st.markdown("**Distribution**")
                st.bar_chart(non_null.value_counts().sort_index())
    elif "date" in str(df[selected_col].dtype).lower():
        # Dates: show range
        st.markdown(f"**Range:** {df[selected_col].min()} to {df[selected_col].max()}")
        st.dataframe(
            df[[selected_col]].dropna().drop_duplicates().sort_values(selected_col),
            hide_index=True,
            width="stretch",
        )
    else:
        # Categorical/text: show value counts
        vc = df[selected_col].value_counts(dropna=False)
        if len(vc) <= 30:
            st.dataframe(
                vc.reset_index().rename(columns={"index": selected_col, selected_col: "Value", "count": "Count"}),
                hide_index=True,
                width="stretch",
            )
        else:
            st.caption(f"Showing first 20 of {len(vc)} unique values")
            st.dataframe(
                vc.head(20).reset_index().rename(columns={"index": selected_col, selected_col: "Value", "count": "Count"}),
                hide_index=True,
                width="stretch",
            )

    # Show raw data for this column
    with st.expander("View all rows for this column"):
        display_df = df[["Account", "Flow", selected_col]].copy() if selected_col not in ["Account", "Flow"] else df[[selected_col]].copy()
        st.dataframe(display_df, hide_index=True, width="stretch")

# ── Full Raw Data ────────────────────────────────────────────────────────────

st.header("Raw Data")
with st.expander("View full Excel data"):
    st.dataframe(df, hide_index=True, width="stretch")
