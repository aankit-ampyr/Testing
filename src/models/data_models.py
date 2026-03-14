"""Data models for the bank reconciliation matching engine."""

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Optional


class MatchStatus(Enum):
    MATCHED = "MATCHED"
    MULTI_MATCHED = "MULTI_MATCHED"
    PARTIAL_MATCH = "PARTIAL_MATCH"
    UNMATCHED_TXN = "UNMATCHED_TXN"
    UNMATCHED_BILL = "UNMATCHED_BILL"


class MatchMethod(Enum):
    REFERENCE = "REFERENCE"
    AMOUNT_VENDOR_DATE = "AMOUNT_VENDOR_DATE"
    AMOUNT_DATE = "AMOUNT_DATE"
    COMBINATION = "COMBINATION"
    MANUAL = "MANUAL"


@dataclass
class KyribaTransaction:
    """A bank transaction from Kyriba (or Cash Block export)."""
    id: int
    account_code: str                       # e.g. "EURVOLK22801"
    account_description: str                # e.g. "3120084_Ampyr Solar Deutschland GmbH"
    transaction_date: date
    value_date: date
    flow_amount: Decimal                    # unsigned amount
    signed_amount: Decimal                  # negative = outflow
    currency: str                           # EUR, GBP, USD
    reference: str                          # Kyriba payment ref
    description: str                        # full bank narrative
    origin: Optional[str] = None
    flow_code: Optional[str] = None         # e.g. "-ESCT"
    flow_description: Optional[str] = None
    status: Optional[str] = None
    # Parsed fields (populated by narrative parser)
    parsed_vendor_name: Optional[str] = None
    parsed_invoice_refs: list[str] = field(default_factory=list)
    parsed_iban: Optional[str] = None
    parsed_eref: Optional[str] = None
    parsed_remi: Optional[str] = None


@dataclass
class NetsuiteBill:
    """An open vendor bill from NetSuite (or MIS export)."""
    id: int
    netsuite_bill_id: Optional[str] = None  # NetSuite internal ID
    tranid: Optional[str] = None            # NS bill number
    otherrefnum: Optional[str] = None       # vendor's invoice number
    vendor_id: Optional[int] = None
    vendor_code: Optional[str] = None
    vendor_name: Optional[str] = None
    subsidiary_id: Optional[int] = None
    subsidiary_name: Optional[str] = None
    amount: Decimal = Decimal("0")          # in transaction currency
    amount_eur: Decimal = Decimal("0")      # EUR equivalent
    currency: str = "EUR"
    due_date: Optional[date] = None
    bill_date: Optional[date] = None
    status: Optional[str] = None
    memo: Optional[str] = None


@dataclass
class MatchBillLink:
    """Links a match result to a specific bill (supports one-to-many)."""
    bill: NetsuiteBill
    applied_amount: Decimal


@dataclass
class MatchResult:
    """Result of matching a Kyriba transaction to one or more bills."""
    transaction: KyribaTransaction
    status: MatchStatus
    method: Optional[MatchMethod] = None
    confidence: float = 0.0
    matched_bills: list[MatchBillLink] = field(default_factory=list)
    matched_amount: Decimal = Decimal("0")
    notes: Optional[str] = None

    @property
    def bill_count(self) -> int:
        return len(self.matched_bills)

    @property
    def is_matched(self) -> bool:
        return self.status in (MatchStatus.MATCHED, MatchStatus.MULTI_MATCHED)


@dataclass
class MatchingSummary:
    """Summary statistics for a matching run."""
    total_transactions: int = 0
    total_bills: int = 0
    tier1_matches: int = 0
    tier2_matches: int = 0
    tier3_matches: int = 0
    tier4_matches: int = 0
    partial_matches: int = 0
    unmatched_txns: int = 0
    unmatched_bills: int = 0
    total_matched_value: Decimal = Decimal("0")
    total_unmatched_value: Decimal = Decimal("0")

    @property
    def match_rate(self) -> float:
        if self.total_transactions == 0:
            return 0.0
        matched = self.tier1_matches + self.tier2_matches + self.tier3_matches + self.tier4_matches
        return matched / self.total_transactions
