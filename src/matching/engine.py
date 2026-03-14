"""5-tier matching engine for bank reconciliation.

Matches Kyriba bank transactions against NetSuite open vendor bills using:
  Tier 1: Invoice reference from bank narrative → otherrefnum
  Tier 2: Amount + vendor name (fuzzy) + date proximity
  Tier 3: Amount + date proximity (no vendor)
  Tier 4: Combination match (one transaction → multiple bills)
  Tier 5: Flag as unmatched
"""

from datetime import date, timedelta
from decimal import Decimal
from itertools import combinations

from rapidfuzz import fuzz

from src.models.data_models import (
    KyribaTransaction,
    MatchBillLink,
    MatchMethod,
    MatchResult,
    MatchStatus,
    MatchingSummary,
    NetsuiteBill,
)
from src.parsers.narrative_parser import parse_narrative


# ── Configuration ────────────────────────────────────────────────────────────

AMOUNT_TOLERANCE = Decimal("0.05")
DATE_WINDOW_DAYS = 180  # Bills can be months overdue when finally paid
VENDOR_FUZZY_THRESHOLD = 70  # rapidfuzz score 0-100
MAX_COMBINATION_SIZE = 10
MAX_CANDIDATES = 30  # max bills to consider for combination matching


# ── Tier 1: Invoice Reference Match ─────────────────────────────────────────

def _tier1_reference_match(
    txn: KyribaTransaction,
    bills: list[NetsuiteBill],
) -> MatchResult | None:
    """Match by invoice reference extracted from bank narrative against bill otherrefnum."""
    if not txn.parsed_invoice_refs:
        return None

    for ref in txn.parsed_invoice_refs:
        ref_lower = ref.lower().strip()
        if len(ref_lower) < 4:
            continue  # Skip very short refs to avoid false matches
        for bill in bills:
            if not bill.otherrefnum:
                continue
            # Handle comma-separated otherrefnums (e.g. "961686546, 10001793188")
            bill_refs = [r.strip().lower() for r in bill.otherrefnum.split(",")]
            bill_ref_full = bill.otherrefnum.lower().strip()
            matched = (
                ref_lower in bill_refs  # exact match against one of the parts
                or ref_lower == bill_ref_full  # exact match against whole string
                or ref_lower in bill_ref_full  # substring match
            )
            if matched:
                return MatchResult(
                    transaction=txn,
                    status=MatchStatus.MATCHED,
                    method=MatchMethod.REFERENCE,
                    confidence=0.95,
                    matched_bills=[MatchBillLink(bill=bill, applied_amount=bill.amount)],
                    matched_amount=bill.amount,
                    notes=f"Ref match: '{ref}' -> '{bill.otherrefnum}'",
                )
    return None


# ── Tier 2: Amount + Vendor + Date ──────────────────────────────────────────

def _tier2_amount_vendor_date(
    txn: KyribaTransaction,
    bills: list[NetsuiteBill],
) -> MatchResult | None:
    """Match by amount + fuzzy vendor name + date proximity."""
    if not txn.parsed_vendor_name:
        return None

    txn_amount = txn.flow_amount
    candidates = []

    for bill in bills:
        # Amount check
        if abs(txn_amount - bill.amount) > AMOUNT_TOLERANCE:
            continue

        # Currency check
        if txn.currency != bill.currency:
            continue

        # Vendor name fuzzy match
        if not bill.vendor_name:
            continue
        score = _vendor_similarity(txn.parsed_vendor_name, bill.vendor_name)
        if score < VENDOR_FUZZY_THRESHOLD:
            continue

        # Date proximity check
        if not _dates_within_window(txn.value_date, bill.due_date):
            continue

        candidates.append((bill, score))

    if len(candidates) == 1:
        bill, score = candidates[0]
        return MatchResult(
            transaction=txn,
            status=MatchStatus.MATCHED,
            method=MatchMethod.AMOUNT_VENDOR_DATE,
            confidence=0.85,
            matched_bills=[MatchBillLink(bill=bill, applied_amount=bill.amount)],
            matched_amount=bill.amount,
            notes=f"Amount+Vendor+Date: vendor score={score:.0f}",
        )
    elif len(candidates) > 1:
        # Multiple candidates — partial match for human review
        best_bill, best_score = max(candidates, key=lambda x: x[1])
        return MatchResult(
            transaction=txn,
            status=MatchStatus.PARTIAL_MATCH,
            method=MatchMethod.AMOUNT_VENDOR_DATE,
            confidence=0.50,
            matched_bills=[MatchBillLink(bill=b, applied_amount=b.amount) for b, _ in candidates],
            matched_amount=best_bill.amount,
            notes=f"Multiple candidates ({len(candidates)}), best vendor score={best_score:.0f}",
        )
    return None


# ── Tier 3: Amount + Date Only ──────────────────────────────────────────────

def _tier3_amount_date(
    txn: KyribaTransaction,
    bills: list[NetsuiteBill],
) -> MatchResult | None:
    """Match by amount + date proximity only (no vendor info)."""
    txn_amount = txn.flow_amount
    candidates = []

    for bill in bills:
        if abs(txn_amount - bill.amount) > AMOUNT_TOLERANCE:
            continue
        if txn.currency != bill.currency:
            continue
        if not _dates_within_window(txn.value_date, bill.due_date):
            continue
        candidates.append(bill)

    if len(candidates) == 1:
        bill = candidates[0]
        return MatchResult(
            transaction=txn,
            status=MatchStatus.MATCHED,
            method=MatchMethod.AMOUNT_DATE,
            confidence=0.60,
            matched_bills=[MatchBillLink(bill=bill, applied_amount=bill.amount)],
            matched_amount=bill.amount,
            notes="Amount+Date only (single match)",
        )
    elif len(candidates) > 1:
        return MatchResult(
            transaction=txn,
            status=MatchStatus.PARTIAL_MATCH,
            method=MatchMethod.AMOUNT_DATE,
            confidence=0.40,
            matched_bills=[MatchBillLink(bill=b, applied_amount=b.amount) for b in candidates],
            matched_amount=txn_amount,
            notes=f"Amount+Date: {len(candidates)} candidates, needs review",
        )
    return None


# ── Tier 4: Combination Match (one-to-many) ─────────────────────────────────

def _tier4_combination(
    txn: KyribaTransaction,
    bills: list[NetsuiteBill],
) -> MatchResult | None:
    """Find a subset of bills whose sum equals the transaction amount."""
    txn_amount = txn.flow_amount

    # Filter to same-currency bills
    same_currency_bills = [b for b in bills if b.currency == txn.currency]

    # If we have a vendor name, prefer same-vendor bills first
    if txn.parsed_vendor_name:
        vendor_bills = [
            b for b in same_currency_bills
            if b.vendor_name and _vendor_similarity(txn.parsed_vendor_name, b.vendor_name) >= VENDOR_FUZZY_THRESHOLD
        ]
        result = _find_combination(txn, vendor_bills, txn_amount, same_vendor=True)
        if result:
            return result

    # Without a vendor name, only try combination if we have a small pool
    # (e.g. same subsidiary). Don't try 300+ bills combinatorially.
    if len(same_currency_bills) <= MAX_CANDIDATES:
        result = _find_combination(txn, same_currency_bills, txn_amount, same_vendor=False)
        return result
    return None


def _find_combination(
    txn: KyribaTransaction,
    bills: list[NetsuiteBill],
    target_amount: Decimal,
    same_vendor: bool,
) -> MatchResult | None:
    """Find subset of bills summing to target_amount (±tolerance)."""
    if len(bills) < 2:
        return None

    # Pre-filter: only bills smaller than the target amount
    eligible = [b for b in bills if b.amount <= target_amount + AMOUNT_TOLERANCE]
    if len(eligible) < 2:
        return None

    # Sort by amount descending for early pruning
    eligible.sort(key=lambda b: b.amount, reverse=True)

    # Cap candidate pool to keep combinatorics tractable
    MAX_CANDIDATES = 30
    if len(eligible) > MAX_CANDIDATES:
        # Keep bills closest in amount to target / MAX_COMBINATION_SIZE
        eligible = eligible[:MAX_CANDIDATES]

    # Quick check: if sum of all eligible bills < target, no combination possible
    total_available = sum(b.amount for b in eligible)
    if total_available < target_amount - AMOUNT_TOLERANCE:
        return None

    max_size = min(len(eligible), MAX_COMBINATION_SIZE)
    found_combos = []

    for size in range(2, max_size + 1):
        for combo in combinations(eligible, size):
            total = sum(b.amount for b in combo)
            if abs(total - target_amount) <= AMOUNT_TOLERANCE:
                found_combos.append(combo)
                if len(found_combos) >= 2:
                    break
        if found_combos:
            break  # Use smallest combination size

    if len(found_combos) == 1:
        combo = found_combos[0]
        confidence = 0.75 if same_vendor else 0.55
        return MatchResult(
            transaction=txn,
            status=MatchStatus.MULTI_MATCHED,
            method=MatchMethod.COMBINATION,
            confidence=confidence,
            matched_bills=[MatchBillLink(bill=b, applied_amount=b.amount) for b in combo],
            matched_amount=sum(b.amount for b in combo),
            notes=f"Combo: {len(combo)} bills, same_vendor={same_vendor}",
        )
    elif len(found_combos) > 1:
        # Ambiguous — pick smallest combo for review
        combo = found_combos[0]
        return MatchResult(
            transaction=txn,
            status=MatchStatus.PARTIAL_MATCH,
            method=MatchMethod.COMBINATION,
            confidence=0.40,
            matched_bills=[MatchBillLink(bill=b, applied_amount=b.amount) for b in combo],
            matched_amount=sum(b.amount for b in combo),
            notes=f"Ambiguous combo: {len(found_combos)} possible combinations",
        )
    return None


# ── Helpers ──────────────────────────────────────────────────────────────────

def _vendor_similarity(name1: str, name2: str) -> float:
    """Fuzzy string similarity between two vendor names (0-100)."""
    # Normalize: lowercase, strip common suffixes
    n1 = _normalize_vendor(name1)
    n2 = _normalize_vendor(name2)
    # Use token_sort_ratio for word-order independence
    return fuzz.token_sort_ratio(n1, n2)


def _normalize_vendor(name: str) -> str:
    """Normalize a vendor name for comparison."""
    import re
    name = name.lower().strip()
    # Remove common legal entity suffixes
    for suffix in ["gmbh", "b.v.", "bv", "limited", "ltd", "co. kg", "s.r.l.", "ua", "llp", "plc"]:
        name = name.replace(suffix, "")
    # Remove extra whitespace
    name = re.sub(r"\s+", " ", name).strip()
    return name


def _dates_within_window(txn_date: date | None, bill_date: date | None) -> bool:
    """Check if two dates are within DATE_WINDOW_DAYS of each other.

    Returns True if either date is None (permissive when date is missing).
    """
    if txn_date is None or bill_date is None:
        return True
    delta = abs((txn_date - bill_date).days)
    return delta <= DATE_WINDOW_DAYS


# ── Main Orchestrator ────────────────────────────────────────────────────────

def run_matching(
    transactions: list[KyribaTransaction],
    bills: list[NetsuiteBill],
) -> tuple[list[MatchResult], MatchingSummary]:
    """Run the full 5-tier matching engine.

    Args:
        transactions: Kyriba bank transactions (already parsed with narrative parser)
        bills: NetSuite open vendor bills

    Returns:
        Tuple of (match_results, summary)
    """
    # Parse narratives for all transactions
    for txn in transactions:
        parse_narrative(txn)

    # Filter to only debit transactions (outflows = vendor payments)
    debit_txns = [t for t in transactions if t.signed_amount < 0]

    results: list[MatchResult] = []
    remaining_bills = list(bills)  # Mutable copy

    summary = MatchingSummary(
        total_transactions=len(debit_txns),
        total_bills=len(bills),
    )

    # ── Tier 1: Invoice Reference ──
    unmatched_txns = []
    for txn in debit_txns:
        result = _tier1_reference_match(txn, remaining_bills)
        if result and result.is_matched:
            results.append(result)
            summary.tier1_matches += 1
            summary.total_matched_value += result.matched_amount
            # Remove matched bills from pool
            matched_bill_ids = {bl.bill.id for bl in result.matched_bills}
            remaining_bills = [b for b in remaining_bills if b.id not in matched_bill_ids]
        else:
            unmatched_txns.append(txn)

    # ── Tier 2: Amount + Vendor + Date ──
    still_unmatched = []
    for txn in unmatched_txns:
        result = _tier2_amount_vendor_date(txn, remaining_bills)
        if result and result.is_matched:
            results.append(result)
            summary.tier2_matches += 1
            summary.total_matched_value += result.matched_amount
            matched_bill_ids = {bl.bill.id for bl in result.matched_bills}
            remaining_bills = [b for b in remaining_bills if b.id not in matched_bill_ids]
        elif result and result.status == MatchStatus.PARTIAL_MATCH:
            results.append(result)
            summary.partial_matches += 1
        else:
            still_unmatched.append(txn)
    unmatched_txns = still_unmatched

    # ── Tier 3: Amount + Date Only ──
    still_unmatched = []
    for txn in unmatched_txns:
        result = _tier3_amount_date(txn, remaining_bills)
        if result and result.is_matched:
            results.append(result)
            summary.tier3_matches += 1
            summary.total_matched_value += result.matched_amount
            matched_bill_ids = {bl.bill.id for bl in result.matched_bills}
            remaining_bills = [b for b in remaining_bills if b.id not in matched_bill_ids]
        elif result and result.status == MatchStatus.PARTIAL_MATCH:
            results.append(result)
            summary.partial_matches += 1
        else:
            still_unmatched.append(txn)
    unmatched_txns = still_unmatched

    # ── Tier 4: Combination Match ──
    still_unmatched = []
    for txn in unmatched_txns:
        result = _tier4_combination(txn, remaining_bills)
        if result and result.status in (MatchStatus.MULTI_MATCHED, MatchStatus.MATCHED):
            results.append(result)
            summary.tier4_matches += 1
            summary.total_matched_value += result.matched_amount
            matched_bill_ids = {bl.bill.id for bl in result.matched_bills}
            remaining_bills = [b for b in remaining_bills if b.id not in matched_bill_ids]
        elif result and result.status == MatchStatus.PARTIAL_MATCH:
            results.append(result)
            summary.partial_matches += 1
        else:
            still_unmatched.append(txn)
    unmatched_txns = still_unmatched

    # ── Tier 5: Flag Remainders ──
    for txn in unmatched_txns:
        results.append(MatchResult(
            transaction=txn,
            status=MatchStatus.UNMATCHED_TXN,
            confidence=0.0,
            notes="No match found in any tier",
        ))
        summary.unmatched_txns += 1
        summary.total_unmatched_value += txn.flow_amount

    # Mark remaining bills as unmatched
    summary.unmatched_bills = len(remaining_bills)

    return results, summary
