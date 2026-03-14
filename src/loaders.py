"""Data loaders for Kyriba cash flow and NetSuite MIS Excel exports."""

import pandas as pd
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from src.models.data_models import KyribaTransaction, NetsuiteBill


def load_kyriba_transactions(filepath: str | Path) -> list[KyribaTransaction]:
    """Load Kyriba Cash Block Excel export into KyribaTransaction objects.

    Expects columns: Account, Flow, Transaction date, Account description,
    Value date, Flow cur., Flow amount, Description, Flow status, Reference,
    Origin, Flow description.
    """
    df = pd.read_excel(filepath)

    transactions = []
    for idx, row in df.iterrows():
        flow_amount = Decimal(str(row["Flow amount"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        flow_code = str(row.get("Flow", ""))

        # Signed amount: negative if flow code starts with "-" (debit/outflow)
        if flow_code.startswith("-"):
            signed_amount = -flow_amount
        else:
            signed_amount = flow_amount

        txn = KyribaTransaction(
            id=idx,
            account_code=str(row["Account"]).strip(),
            account_description=str(row.get("Account description", "")).strip(),
            transaction_date=_to_date(row["Transaction date"]),
            value_date=_to_date(row["Value date"]),
            flow_amount=flow_amount,
            signed_amount=signed_amount,
            currency=str(row["Flow cur."]).strip(),
            reference=str(row.get("Reference", "")).strip().rstrip(";"),
            description=str(row.get("Description", "")).strip(),
            origin=_safe_str(row.get("Origin")),
            flow_code=flow_code,
            flow_description=_safe_str(row.get("Flow description")),
            status=_safe_str(row.get("Flow status")),
        )
        transactions.append(txn)

    return transactions


def load_netsuite_bills(filepath: str | Path, sheet_name: str = "SG&A") -> list[NetsuiteBill]:
    """Load NetSuite MIS Excel export into NetsuiteBill objects.

    Uses the SG&A sheet by default (all sheets have the same bills,
    just with different expense categorization).

    Expects columns: Subsidiary, Vendor, Invoice Number, Memo, Due Date,
    Amount Due (Trans Curr), Trans Currency, Amount Due (EUR), Invoice Status,
    Bill Date, Country.
    """
    df = pd.read_excel(filepath, sheet_name=sheet_name)

    # Filter to only Open bills
    df = df[df["Invoice Status"] == "Open"].copy()

    bills = []
    for idx, row in df.iterrows():
        amount_raw = row.get("Amount Due (Trans Curr)", 0)
        amount_eur_raw = row.get("Amount Due (EUR)", 0)

        try:
            amount = Decimal(str(amount_raw)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        except Exception:
            amount = Decimal("0")

        try:
            amount_eur = Decimal(str(amount_eur_raw)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        except Exception:
            amount_eur = Decimal("0")

        bill = NetsuiteBill(
            id=idx,
            otherrefnum=_safe_str(row.get("Invoice Number")),
            vendor_name=_safe_str(row.get("Vendor")),
            subsidiary_name=_safe_str(row.get("Subsidiary")),
            amount=amount,
            amount_eur=amount_eur,
            currency=str(row.get("Trans Currency", "EUR")).strip(),
            due_date=_to_date(row.get("Due Date")),
            bill_date=_to_date(row.get("Bill Date")),
            status=_safe_str(row.get("Invoice Status")),
            memo=_safe_str(row.get("Memo")),
        )
        bills.append(bill)

    return bills


def _to_date(val) -> date | None:
    """Convert various date representations to a Python date."""
    if pd.isna(val):
        return None
    if isinstance(val, pd.Timestamp):
        return val.date()
    if isinstance(val, date):
        return val
    try:
        return pd.to_datetime(val).date()
    except Exception:
        return None


def _safe_str(val) -> str | None:
    """Convert a value to string, returning None for NaN/None."""
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    s = str(val).strip()
    return s if s and s.lower() != "nan" else None
