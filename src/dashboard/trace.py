"""Trace-enabled matching that captures per-tier decisions for the walkthrough page."""

from dataclasses import dataclass, field
from decimal import Decimal

from src.matching.engine import (
    AMOUNT_TOLERANCE,
    VENDOR_FUZZY_THRESHOLD,
    _dates_within_window,
    _find_combination,
    _tier1_reference_match,
    _tier2_amount_vendor_date,
    _tier3_amount_date,
    _tier4_combination,
    _vendor_similarity,
)
from src.models.data_models import (
    KyribaTransaction,
    MatchResult,
    MatchStatus,
    NetsuiteBill,
)
from src.parsers.narrative_parser import parse_narrative


@dataclass
class TierTrace:
    """Trace data for one tier's processing."""
    tier_name: str
    tier_number: int
    description: str
    input_txns: list[KyribaTransaction]
    input_bills_count: int
    results: list[MatchResult]
    passed_txns: list[KyribaTransaction]  # txns that didn't match, passed to next tier
    remaining_bills_count: int
    details: list[dict] = field(default_factory=list)  # per-txn detail dicts


@dataclass
class MatchTrace:
    """Full trace of the matching process."""
    all_txns: list[KyribaTransaction]
    debit_txns: list[KyribaTransaction]
    credit_txns: list[KyribaTransaction]
    total_bills: int
    tier_traces: list[TierTrace]


def run_matching_traced(
    transactions: list[KyribaTransaction],
    bills: list[NetsuiteBill],
) -> MatchTrace:
    """Run matching with full per-tier tracing."""
    # Parse narratives
    for txn in transactions:
        parse_narrative(txn)

    debit_txns = [t for t in transactions if t.signed_amount < 0]
    credit_txns = [t for t in transactions if t.signed_amount >= 0]
    remaining_bills = list(bills)
    tier_traces: list[TierTrace] = []

    # ── Tier 1: Reference Match ──
    tier1_results: list[MatchResult] = []
    tier1_details: list[dict] = []
    tier1_passed: list[KyribaTransaction] = []

    for txn in debit_txns:
        detail: dict = {
            "txn_id": txn.id,
            "amount": txn.flow_amount,
            "currency": txn.currency,
            "parsed_refs": txn.parsed_invoice_refs,
            "outcome": "skipped",
            "reason": "",
        }
        if not txn.parsed_invoice_refs:
            detail["reason"] = "No invoice refs parsed from narrative"
            tier1_passed.append(txn)
        else:
            result = _tier1_reference_match(txn, remaining_bills)
            if result and result.is_matched:
                detail["outcome"] = "matched"
                detail["matched_bill"] = result.matched_bills[0].bill.otherrefnum
                detail["matched_vendor"] = result.matched_bills[0].bill.vendor_name
                detail["notes"] = result.notes
                tier1_results.append(result)
                matched_ids = {bl.bill.id for bl in result.matched_bills}
                remaining_bills = [b for b in remaining_bills if b.id not in matched_ids]
            else:
                detail["outcome"] = "no_match"
                detail["reason"] = "Refs not found in any bill otherrefnum"
                tier1_passed.append(txn)
        tier1_details.append(detail)

    tier_traces.append(TierTrace(
        tier_name="Invoice Reference Match",
        tier_number=1,
        description="Matches parsed invoice references from bank narratives against NetSuite bill otherrefnum. Confidence: 0.95.",
        input_txns=list(debit_txns),
        input_bills_count=len(bills),
        results=tier1_results,
        passed_txns=tier1_passed,
        remaining_bills_count=len(remaining_bills),
        details=tier1_details,
    ))

    # ── Tier 2: Amount + Vendor + Date ──
    tier2_results: list[MatchResult] = []
    tier2_details: list[dict] = []
    tier2_passed: list[KyribaTransaction] = []

    for txn in tier1_passed:
        detail = {
            "txn_id": txn.id,
            "amount": txn.flow_amount,
            "currency": txn.currency,
            "parsed_vendor": txn.parsed_vendor_name,
            "outcome": "skipped",
            "reason": "",
            "candidate_scores": [],
        }
        if not txn.parsed_vendor_name:
            detail["reason"] = "No vendor name parsed from narrative"
            tier2_passed.append(txn)
        else:
            # Compute vendor scores for visibility
            for bill in remaining_bills:
                if bill.vendor_name and abs(txn.flow_amount - bill.amount) <= AMOUNT_TOLERANCE and txn.currency == bill.currency:
                    score = _vendor_similarity(txn.parsed_vendor_name, bill.vendor_name)
                    if score >= 30:  # Show anything remotely close
                        detail["candidate_scores"].append({
                            "bill_vendor": bill.vendor_name,
                            "score": score,
                            "passed_threshold": score >= VENDOR_FUZZY_THRESHOLD,
                            "bill_amount": float(bill.amount),
                            "bill_invoice": bill.otherrefnum,
                        })

            result = _tier2_amount_vendor_date(txn, remaining_bills)
            if result and result.is_matched:
                detail["outcome"] = "matched"
                detail["notes"] = result.notes
                tier2_results.append(result)
                matched_ids = {bl.bill.id for bl in result.matched_bills}
                remaining_bills = [b for b in remaining_bills if b.id not in matched_ids]
            elif result and result.status == MatchStatus.PARTIAL_MATCH:
                detail["outcome"] = "partial"
                detail["notes"] = result.notes
                tier2_results.append(result)
                tier2_passed.append(txn)
            else:
                detail["outcome"] = "no_match"
                if not detail["candidate_scores"]:
                    detail["reason"] = "No bills matched amount+currency, or vendor scores too low"
                else:
                    detail["reason"] = f"Vendor scores below threshold ({VENDOR_FUZZY_THRESHOLD})"
                tier2_passed.append(txn)
        tier2_details.append(detail)

    tier_traces.append(TierTrace(
        tier_name="Amount + Vendor + Date",
        tier_number=2,
        description=f"Matches by amount (tolerance {AMOUNT_TOLERANCE}), fuzzy vendor name (threshold {VENDOR_FUZZY_THRESHOLD}/100), and date within window. Confidence: 0.85.",
        input_txns=tier1_passed,
        input_bills_count=len(remaining_bills) + len(tier2_results),
        results=tier2_results,
        passed_txns=tier2_passed,
        remaining_bills_count=len(remaining_bills),
        details=tier2_details,
    ))

    # ── Tier 3: Amount + Date ──
    tier3_results: list[MatchResult] = []
    tier3_details: list[dict] = []
    tier3_passed: list[KyribaTransaction] = []

    for txn in tier2_passed:
        detail = {
            "txn_id": txn.id,
            "amount": txn.flow_amount,
            "currency": txn.currency,
            "outcome": "skipped",
            "reason": "",
            "amount_matches": [],
        }
        # Find bills matching amount+currency
        for bill in remaining_bills:
            if abs(txn.flow_amount - bill.amount) <= AMOUNT_TOLERANCE and txn.currency == bill.currency:
                in_window = _dates_within_window(txn.value_date, bill.due_date)
                detail["amount_matches"].append({
                    "bill_vendor": bill.vendor_name,
                    "bill_amount": float(bill.amount),
                    "bill_invoice": bill.otherrefnum,
                    "bill_due_date": str(bill.due_date) if bill.due_date else "N/A",
                    "in_date_window": in_window,
                })

        result = _tier3_amount_date(txn, remaining_bills)
        if result and result.is_matched:
            detail["outcome"] = "matched"
            detail["notes"] = result.notes
            tier3_results.append(result)
            matched_ids = {bl.bill.id for bl in result.matched_bills}
            remaining_bills = [b for b in remaining_bills if b.id not in matched_ids]
        elif result and result.status == MatchStatus.PARTIAL_MATCH:
            detail["outcome"] = "partial"
            detail["notes"] = result.notes
            tier3_results.append(result)
            tier3_passed.append(txn)
        else:
            detail["outcome"] = "no_match"
            detail["reason"] = "No bills matched amount+currency+date"
            tier3_passed.append(txn)
        tier3_details.append(detail)

    tier_traces.append(TierTrace(
        tier_name="Amount + Date Only",
        tier_number=3,
        description="Matches by amount and date proximity only (no vendor name needed). Lower confidence: 0.60.",
        input_txns=tier2_passed,
        input_bills_count=len(remaining_bills) + len(tier3_results),
        results=tier3_results,
        passed_txns=tier3_passed,
        remaining_bills_count=len(remaining_bills),
        details=tier3_details,
    ))

    # ── Tier 4: Combination ──
    tier4_results: list[MatchResult] = []
    tier4_details: list[dict] = []
    tier4_passed: list[KyribaTransaction] = []

    for txn in tier3_passed:
        detail = {
            "txn_id": txn.id,
            "amount": txn.flow_amount,
            "currency": txn.currency,
            "outcome": "skipped",
            "reason": "",
            "pool_size": 0,
        }
        same_currency = [b for b in remaining_bills if b.currency == txn.currency]
        detail["pool_size"] = len(same_currency)

        result = _tier4_combination(txn, remaining_bills)
        if result and result.status in (MatchStatus.MULTI_MATCHED, MatchStatus.MATCHED):
            detail["outcome"] = "matched"
            detail["notes"] = result.notes
            detail["combo_size"] = len(result.matched_bills)
            tier4_results.append(result)
            matched_ids = {bl.bill.id for bl in result.matched_bills}
            remaining_bills = [b for b in remaining_bills if b.id not in matched_ids]
        elif result and result.status == MatchStatus.PARTIAL_MATCH:
            detail["outcome"] = "partial"
            detail["notes"] = result.notes
            tier4_results.append(result)
            tier4_passed.append(txn)
        else:
            detail["outcome"] = "no_match"
            if len(same_currency) == 0:
                detail["reason"] = "No same-currency bills available"
            else:
                detail["reason"] = "No bill combination sums to transaction amount"
            tier4_passed.append(txn)
        tier4_details.append(detail)

    tier_traces.append(TierTrace(
        tier_name="Combination Match",
        tier_number=4,
        description="Finds a subset of bills whose amounts sum to the transaction amount (one-to-many). Confidence: 0.55-0.75.",
        input_txns=tier3_passed,
        input_bills_count=len(remaining_bills) + len(tier4_results),
        results=tier4_results,
        passed_txns=tier4_passed,
        remaining_bills_count=len(remaining_bills),
        details=tier4_details,
    ))

    # ── Tier 5: Unmatched ──
    tier5_results: list[MatchResult] = []
    for txn in tier4_passed:
        tier5_results.append(MatchResult(
            transaction=txn,
            status=MatchStatus.UNMATCHED_TXN,
            confidence=0.0,
            notes="No match found in any tier",
        ))

    tier_traces.append(TierTrace(
        tier_name="Unmatched",
        tier_number=5,
        description="Transactions that could not be matched in any previous tier. Flagged for manual review.",
        input_txns=tier4_passed,
        input_bills_count=len(remaining_bills),
        results=tier5_results,
        passed_txns=[],
        remaining_bills_count=len(remaining_bills),
    ))

    return MatchTrace(
        all_txns=transactions,
        debit_txns=debit_txns,
        credit_txns=credit_txns,
        total_bills=len(bills),
        tier_traces=tier_traces,
    )
