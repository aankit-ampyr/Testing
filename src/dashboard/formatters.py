"""Convert dataclasses to pandas DataFrames for Streamlit display.

Decimal -> float conversion happens ONLY here, at the presentation boundary.
"""

import pandas as pd

from src.models.data_models import (
    MatchBillLink,
    MatchMethod,
    MatchResult,
    MatchingSummary,
    NetsuiteBill,
)

TIER_LABELS: dict[str | None, str] = {
    "REFERENCE": "Tier 1: Invoice Ref",
    "AMOUNT_VENDOR_DATE": "Tier 2: Amt+Vendor+Date",
    "AMOUNT_DATE": "Tier 3: Amt+Date",
    "COMBINATION": "Tier 4: Combination",
    None: "N/A",
}

STATUS_ICONS: dict[str, str] = {
    "MATCHED": "MATCHED",
    "MULTI_MATCHED": "MULTI_MATCHED",
    "PARTIAL_MATCH": "PARTIAL_MATCH",
    "UNMATCHED_TXN": "UNMATCHED",
}


def results_to_dataframe(results: list[MatchResult]) -> pd.DataFrame:
    """Convert match results to a display DataFrame."""
    rows = []
    for r in results:
        txn = r.transaction
        method_val = r.method.value if r.method else None
        rows.append({
            "Txn #": txn.id,
            "Status": r.status.value,
            "Tier": TIER_LABELS.get(method_val, method_val or "N/A"),
            "Confidence": r.confidence,
            "Account": txn.account_code,
            "Currency": txn.currency,
            "Amount": float(txn.flow_amount),
            "Parsed Vendor": txn.parsed_vendor_name or "",
            "Parsed Refs": ", ".join(txn.parsed_invoice_refs) if txn.parsed_invoice_refs else "",
            "Bills Matched": r.bill_count,
            "Matched Amount": float(r.matched_amount),
            "Notes": r.notes or "",
        })
    return pd.DataFrame(rows)


def bills_to_dataframe(bills: list[NetsuiteBill]) -> pd.DataFrame:
    """Convert bill list to a display DataFrame."""
    rows = []
    for b in bills:
        rows.append({
            "Bill #": b.id,
            "Vendor": b.vendor_name or "",
            "Invoice #": b.otherrefnum or "",
            "Amount": float(b.amount),
            "Currency": b.currency,
            "Amount (EUR)": float(b.amount_eur),
            "Due Date": b.due_date,
            "Subsidiary": b.subsidiary_name or "",
            "Memo": b.memo or "",
        })
    return pd.DataFrame(rows)


def bill_links_to_dataframe(bill_links: list[MatchBillLink]) -> pd.DataFrame:
    """Convert matched bill links to a display DataFrame (for drill-down)."""
    rows = []
    for bl in bill_links:
        b = bl.bill
        rows.append({
            "Vendor": b.vendor_name or "",
            "Invoice #": b.otherrefnum or "",
            "Amount": float(b.amount),
            "Currency": b.currency,
            "Due Date": b.due_date,
            "Subsidiary": b.subsidiary_name or "",
            "Applied Amount": float(bl.applied_amount),
        })
    return pd.DataFrame(rows)


def compute_tier_summary(results: list[MatchResult]) -> pd.DataFrame:
    """Compute count and total value grouped by tier."""
    from collections import defaultdict
    from decimal import Decimal

    tier_data: dict[str, dict] = {}
    for label in TIER_LABELS.values():
        tier_data[label] = {"Count": 0, "Total Value": Decimal("0")}

    # Add rows for statuses not tied to a method
    tier_data["Partial Match"] = {"Count": 0, "Total Value": Decimal("0")}
    tier_data["Unmatched"] = {"Count": 0, "Total Value": Decimal("0")}

    for r in results:
        if r.status.value == "UNMATCHED_TXN":
            tier_data["Unmatched"]["Count"] += 1
            tier_data["Unmatched"]["Total Value"] += r.transaction.flow_amount
        elif r.status.value == "PARTIAL_MATCH":
            tier_data["Partial Match"]["Count"] += 1
            tier_data["Partial Match"]["Total Value"] += r.transaction.flow_amount
        else:
            method_val = r.method.value if r.method else None
            label = TIER_LABELS.get(method_val, "N/A")
            tier_data[label]["Count"] += 1
            tier_data[label]["Total Value"] += r.matched_amount

    rows = []
    for tier, data in tier_data.items():
        if data["Count"] > 0:
            rows.append({
                "Tier": tier,
                "Count": data["Count"],
                "Total Value": float(data["Total Value"]),
            })

    return pd.DataFrame(rows) if rows else pd.DataFrame(columns=["Tier", "Count", "Total Value"])
