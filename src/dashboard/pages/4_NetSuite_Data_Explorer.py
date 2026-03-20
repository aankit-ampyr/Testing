"""NetSuite MIS data explorer — shows and describes every column."""

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

_project_root = str(Path(__file__).resolve().parents[3])
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

# ── Page Config ──────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="NetSuite Data Explorer",
    page_icon="📋",
    layout="wide",
)

st.title("NetSuite MIS — Data Explorer")
st.caption("Explore every column in the NetSuite MIS Excel export and understand what each field means.")

# ── Column Descriptions ─────────────────────────────────────────────────────

COLUMN_DOCS: dict[str, dict] = {
    "Subsidiary": {
        "description": "The AGP service company (legal entity) that owns this bill. This identifies which subsidiary the expense belongs to.",
        "examples": "Ampyr Solar Deutschland GmbH, ASE NL Service Center B.V., ASE Management Services Limited",
        "used_in_matching": True,
        "usage": "Will be used for entity filtering (Phase 1 priority) — transactions from a bank account belonging to one subsidiary should only match bills from the same subsidiary. Not yet implemented.",
    },
    "Vendor": {
        "description": "The supplier/vendor name as recorded in NetSuite. This is the counterparty who sent the invoice.",
        "examples": "Telekom Deutschland GmbH, Heravesta GmbH, Kanzlei Dr. Kramer",
        "used_in_matching": True,
        "usage": "Fuzzy-matched against the vendor name extracted from the Kyriba bank narrative in Tier 2. Uses rapidfuzz token_sort_ratio with a threshold of 70/100. Vendor names are normalized (legal suffixes like GmbH, B.V., Ltd are stripped before comparison).",
    },
    "Category": {
        "description": "Vendor classification category in NetSuite.",
        "examples": "External vendor, Intercompany, Related party",
        "used_in_matching": False,
        "usage": "Not used directly in matching. Intercompany transactions may behave differently (e.g., SEPA batch payments are flagged as unmatched).",
    },
    "Invoice Number": {
        "description": "The vendor's own invoice number (NetSuite field: otherrefnum). This is the primary reference for Tier 1 matching. Can be comma-separated if multiple invoices are grouped on one bill.",
        "examples": "07 9082 1101 2551, 961686546, 10001793188, RE 26020",
        "used_in_matching": True,
        "usage": "PRIMARY match target for Tier 1. The matching engine extracts invoice references from the Kyriba bank narrative and matches them against this field. Comma-separated values are split and each part is checked independently.",
    },
    "Memo": {
        "description": "Free-text memo field on the NetSuite bill. Often contains additional context about the expense.",
        "examples": "Mobile 2507 - Customer acc 00 6555 2003, Rent March 2026",
        "used_in_matching": False,
        "usage": "Display only. Could potentially be used for additional matching signals in the future.",
    },
    "Due Date": {
        "description": "The date the bill is due for payment. Bills can be paid well after this date.",
        "examples": "2025-07-04, 2025-11-26, 2026-03-15",
        "used_in_matching": True,
        "usage": "Compared against the Kyriba transaction value date in Tier 2 and Tier 3 matching. The date window is 180 days because bills can be months overdue when finally paid (e.g., due Nov 2025, paid Mar 2026).",
    },
    "Amount Due (Trans Curr)": {
        "description": "The outstanding bill amount in the transaction's original currency. This is the amount that needs to be paid.",
        "examples": "572.53, 5000.00, 178.50",
        "used_in_matching": True,
        "usage": "Core matching field. Compared against the Kyriba flow amount with a tolerance of 0.05. In Tier 4 combination matching, a subset of bill amounts must sum to the transaction amount.",
    },
    "Trans Currency": {
        "description": "The currency of the bill's transaction amount.",
        "examples": "EUR, GBP, USD",
        "used_in_matching": True,
        "usage": "Must exactly match the Kyriba transaction currency. EUR bills only match EUR transactions.",
    },
    "Amount Due (EUR)": {
        "description": "The bill amount converted to EUR (the group reporting currency). Used for consolidated reporting.",
        "examples": "572.53 (same as trans for EUR bills), 4250.00 (converted from GBP)",
        "used_in_matching": False,
        "usage": "Display only. The matching engine uses Amount Due (Trans Curr) since matching must be in the same currency.",
    },
    "Invoice Status": {
        "description": "Current status of the bill in NetSuite. Only 'Open' bills are candidates for matching.",
        "examples": "Open, Paid In Full, Cancelled",
        "used_in_matching": True,
        "usage": "Used as a filter: only Open bills are loaded. Paid or cancelled bills are excluded from the matching pool.",
    },
    "Payment Hold": {
        "description": "Whether the bill has a payment hold flag in NetSuite. Bills on hold should not be paid.",
        "examples": "No, Yes",
        "used_in_matching": False,
        "usage": "Not currently used in matching. Bills on hold could be excluded in a future enhancement.",
    },
    "IBV checked": {
        "description": "Whether the invoice has been verified through the IBV (Invoice Bank Verification) process.",
        "examples": "Yes, No",
        "used_in_matching": False,
        "usage": "Not used in matching. Internal approval workflow field.",
    },
    "EFT Payment (is not DD)": {
        "description": "Whether this bill should be paid via EFT (Electronic Funds Transfer) rather than Direct Debit.",
        "examples": "No, Yes",
        "used_in_matching": False,
        "usage": "Not used in matching. Payment method routing field.",
    },
    "Bill Date": {
        "description": "The date the bill was entered/created in NetSuite.",
        "examples": "2025-07-04, 2026-01-15",
        "used_in_matching": False,
        "usage": "Stored but not used for matching. Due Date is used instead since it reflects when payment was expected.",
    },
    "Unnamed: 14": {
        "description": "Empty/unused column in the Excel export. Likely a formatting artifact.",
        "examples": "(empty)",
        "used_in_matching": False,
        "usage": "Not used. Ignored during loading.",
    },
    "requested": {
        "description": "Payment request status. Indicates if payment has been requested for this bill.",
        "examples": "n.a., Yes, No",
        "used_in_matching": False,
        "usage": "Not used in matching. Internal workflow field.",
    },
    "Unnamed: 16": {
        "description": "Empty/unused column in the Excel export. Likely a formatting artifact.",
        "examples": "(empty)",
        "used_in_matching": False,
        "usage": "Not used. Ignored during loading.",
    },
    "approved": {
        "description": "Whether the bill has been approved for payment.",
        "examples": "Yes, No, n.a.",
        "used_in_matching": False,
        "usage": "Not used in matching. Could be used as a filter in a future enhancement (only match approved bills).",
    },
    "Country": {
        "description": "Country of the vendor or subsidiary.",
        "examples": "Germany, Netherlands, United Kingdom",
        "used_in_matching": False,
        "usage": "Not used in matching. Display/reporting field.",
    },
    "Expense type": {
        "description": "Expense classification for reporting. Determines which sheet the bill appears on.",
        "examples": "SG&A, DevEx, OpEx",
        "used_in_matching": False,
        "usage": "Not used in matching. Each sheet in the MIS file shows the same bills filtered by this category. The loader uses the SG&A sheet by default (all Open bills are present regardless of sheet).",
    },
    "Source of funds": {
        "description": "Funding source for the expense.",
        "examples": "Own Funds, Bank Funded",
        "used_in_matching": False,
        "usage": "Not used in matching. Financial reporting field.",
    },
}

# ── Sidebar: Load Data ───────────────────────────────────────────────────────

with st.sidebar:
    st.header("Data Source")
    data_mode = st.radio(
        "Load data from:",
        ["Sample file", "Upload file"],
        index=0,
        key="ns_data_mode",
    )

    if data_mode == "Sample file":
        filepath = "data/samples/MIS 2603 H1 - format Split.xlsx"
        xls = pd.ExcelFile(filepath)
        sheet_names = xls.sheet_names
        selected_sheet = st.selectbox("Sheet", options=sheet_names, index=0, key="ns_sheet")
        st.caption(f"`{filepath}` (sheet: {selected_sheet})")
        load_clicked = st.button("Load NetSuite Data", type="primary", width="stretch")
        if load_clicked:
            st.session_state["ns_df"] = pd.read_excel(filepath, sheet_name=selected_sheet)
            st.session_state["ns_loaded_sheet"] = selected_sheet
            st.session_state["ns_all_sheets"] = sheet_names
    else:
        uploaded = st.file_uploader("NetSuite MIS (.xlsx)", type=["xlsx"], key="ns_upload")
        if uploaded:
            xls = pd.ExcelFile(uploaded)
            selected_sheet = st.selectbox("Sheet", options=xls.sheet_names, index=0, key="ns_sheet_upload")
        else:
            selected_sheet = "SG&A"
        load_clicked = st.button("Load NetSuite Data", type="primary", width="stretch")
        if load_clicked and uploaded:
            st.session_state["ns_df"] = pd.read_excel(uploaded, sheet_name=selected_sheet)
            st.session_state["ns_loaded_sheet"] = selected_sheet
        elif load_clicked:
            st.warning("Please upload a file.")

if "ns_df" not in st.session_state:
    st.info("Click **Load NetSuite Data** in the sidebar to begin.")
    st.stop()

df = st.session_state["ns_df"]
current_sheet = st.session_state.get("ns_loaded_sheet", "SG&A")

# ── Overview ─────────────────────────────────────────────────────────────────

st.header("File Overview")

col1, col2, col3, col4 = st.columns(4)
with col1:
    st.metric("Total Rows", len(df))
with col2:
    open_count = len(df[df["Invoice Status"] == "Open"]) if "Invoice Status" in df.columns else "N/A"
    st.metric("Open Bills", open_count)
with col3:
    currencies = df["Trans Currency"].unique().tolist() if "Trans Currency" in df.columns else []
    st.metric("Currencies", ", ".join(str(c) for c in currencies))
with col4:
    subs = df["Subsidiary"].nunique() if "Subsidiary" in df.columns else 0
    st.metric("Subsidiaries", subs)

st.caption(f"Sheet: **{current_sheet}**")

# Subsidiary breakdown
if "Subsidiary" in df.columns:
    st.subheader("Bills by Subsidiary")
    sub_counts = df["Subsidiary"].value_counts()
    sub_df = sub_counts.reset_index()
    sub_df.columns = ["Subsidiary", "Bill Count"]
    col_table, col_chart = st.columns(2)
    with col_table:
        st.dataframe(sub_df, hide_index=True, width="stretch")
    with col_chart:
        st.bar_chart(sub_counts)

# ── Column Dictionary ────────────────────────────────────────────────────────

st.header("Column Dictionary")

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
    key="ns_col_select",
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

    col_dtype = str(df[selected_col].dtype)

    if col_dtype in ["float64", "int64"]:
        num_col1, num_col2 = st.columns(2)
        with num_col1:
            st.markdown("**Summary Statistics**")
            stats = df[selected_col].describe()
            st.dataframe(stats, width="stretch")
        with num_col2:
            non_null = df[selected_col].dropna()
            if len(non_null) > 0 and non_null.nunique() <= 50:
                st.markdown("**Distribution**")
                st.bar_chart(non_null.value_counts().sort_index())
    elif "date" in col_dtype.lower():
        st.markdown(f"**Range:** {df[selected_col].min()} to {df[selected_col].max()}")
        date_counts = df[selected_col].dt.to_period("M").value_counts().sort_index()
        st.markdown("**Bills by Month**")
        chart_data = date_counts.reset_index()
        chart_data.columns = ["Month", "Count"]
        chart_data["Month"] = chart_data["Month"].astype(str)
        st.bar_chart(chart_data.set_index("Month"))
    else:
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
        context_cols = ["Subsidiary", "Vendor"]
        display_cols = [c for c in context_cols if c in df.columns and c != selected_col]
        display_cols.append(selected_col)
        st.dataframe(df[display_cols], hide_index=True, width="stretch")

# ── Sheet Comparison ─────────────────────────────────────────────────────────

if st.session_state.get("ns_all_sheets"):
    st.header("Sheet Comparison")
    st.caption("All sheets contain the same bills, just filtered by Expense type.")

    sheet_data = []
    filepath = "data/samples/MIS 2603 H1 - format Split.xlsx"
    for sheet in st.session_state["ns_all_sheets"]:
        try:
            sdf = pd.read_excel(filepath, sheet_name=sheet)
            open_count = len(sdf[sdf.get("Invoice Status", pd.Series()) == "Open"]) if "Invoice Status" in sdf.columns else 0
            sheet_data.append({
                "Sheet": sheet,
                "Total Rows": len(sdf),
                "Open Bills": open_count,
                "Columns": len(sdf.columns),
            })
        except Exception:
            sheet_data.append({"Sheet": sheet, "Total Rows": "Error", "Open Bills": "N/A", "Columns": "N/A"})

    st.dataframe(pd.DataFrame(sheet_data), hide_index=True, width="stretch")

# ── Full Raw Data ────────────────────────────────────────────────────────────

st.header("Raw Data")

# Filter controls
filter_col1, filter_col2 = st.columns(2)
with filter_col1:
    if "Invoice Status" in df.columns:
        status_filter = st.multiselect(
            "Invoice Status",
            options=df["Invoice Status"].dropna().unique().tolist(),
            default=["Open"] if "Open" in df["Invoice Status"].values else df["Invoice Status"].dropna().unique().tolist(),
            key="ns_status_filter",
        )
    else:
        status_filter = None
with filter_col2:
    if "Subsidiary" in df.columns:
        sub_filter = st.multiselect(
            "Subsidiary",
            options=df["Subsidiary"].dropna().unique().tolist(),
            default=df["Subsidiary"].dropna().unique().tolist(),
            key="ns_sub_filter",
        )
    else:
        sub_filter = None

filtered = df.copy()
if status_filter is not None:
    filtered = filtered[filtered["Invoice Status"].isin(status_filter)]
if sub_filter is not None:
    filtered = filtered[filtered["Subsidiary"].isin(sub_filter)]

st.caption(f"Showing {len(filtered)} of {len(df)} rows")
st.dataframe(filtered, hide_index=True, width="stretch")
