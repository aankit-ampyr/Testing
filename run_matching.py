"""Run the matching engine against real sample data and print results."""

from src.loaders import load_kyriba_transactions, load_netsuite_bills
from src.matching.engine import run_matching


def main():
    # Load data
    print("Loading data...")
    txns = load_kyriba_transactions("data/samples/Cash flow 260312.xlsx")
    bills = load_netsuite_bills("data/samples/MIS 2603 H1 - format Split.xlsx", sheet_name="SG&A")
    print(f"  Kyriba transactions: {len(txns)}")
    print(f"  NetSuite open bills: {len(bills)}")

    debit_txns = [t for t in txns if t.flow_code and t.flow_code.startswith("-")]
    credit_txns = [t for t in txns if not (t.flow_code and t.flow_code.startswith("-"))]
    print(f"  Debit (outflow) transactions: {len(debit_txns)}")
    print(f"  Credit (inflow) transactions: {len(credit_txns)}")
    print()

    # Run matching
    print("Running matching engine...")
    results, summary = run_matching(txns, bills)
    print()

    # ── Summary ──
    print("=" * 80)
    print("MATCHING SUMMARY")
    print("=" * 80)
    print(f"  Total debit transactions:  {summary.total_transactions}")
    print(f"  Total open bills:          {summary.total_bills}")
    print(f"  Match rate:                {summary.match_rate:.1%}")
    print()
    print(f"  Tier 1 (Invoice Ref):      {summary.tier1_matches}")
    print(f"  Tier 2 (Amt+Vendor+Date):  {summary.tier2_matches}")
    print(f"  Tier 3 (Amt+Date):         {summary.tier3_matches}")
    print(f"  Tier 4 (Combination):      {summary.tier4_matches}")
    print(f"  Partial (needs review):    {summary.partial_matches}")
    print(f"  Unmatched transactions:    {summary.unmatched_txns}")
    print(f"  Unmatched bills:           {summary.unmatched_bills}")
    print()
    print(f"  Total matched value:       {summary.total_matched_value:>12,.2f}")
    print(f"  Total unmatched value:     {summary.total_unmatched_value:>12,.2f}")
    print()

    # ── Detailed Results ──
    print("=" * 80)
    print("DETAILED MATCH RESULTS")
    print("=" * 80)
    for r in results:
        txn = r.transaction
        status_icon = {
            "MATCHED": "[OK]",
            "MULTI_MATCHED": "[OK*]",
            "PARTIAL_MATCH": "[??]",
            "UNMATCHED_TXN": "[XX]",
            "UNMATCHED_BILL": "[--]",
        }.get(r.status.value, "[  ]")

        method_str = r.method.value if r.method else "N/A"
        print(f"\n{status_icon} Txn #{txn.id:2d} | {txn.account_code:14s} | {txn.currency} {txn.signed_amount:>12} | {method_str:20s} | conf={r.confidence:.2f}")
        print(f"      Vendor (parsed): {txn.parsed_vendor_name or '---'}")
        print(f"      Refs (parsed):   {txn.parsed_invoice_refs or '---'}")

        if r.matched_bills:
            for bl in r.matched_bills:
                b = bl.bill
                print(f"      -> Bill: {b.vendor_name or '?':40s} | {b.currency} {b.amount:>10} | Inv# {b.otherrefnum or '?':25s} | Due: {b.due_date}")
        if r.notes:
            print(f"      Note: {r.notes}")

    # ── Unmatched Bills Sample ──
    print()
    print("=" * 80)
    print(f"UNMATCHED BILLS: {summary.unmatched_bills} remaining")
    print("=" * 80)


if __name__ == "__main__":
    main()
