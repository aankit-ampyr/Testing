# Matching Engine - Technical Documentation

## Purpose

This document describes the bank reconciliation matching engine that pairs Kyriba bank transactions (debits/outflows) against NetSuite open vendor bills. It is designed for handoff to another developer and covers architecture, data flow, algorithms, configuration, known limitations, and test results.

---

## Architecture Overview

```
Raw Excel Files (or future API responses)
         |
         v
  ┌──────────────┐
  │  src/loaders  │  Normalize raw data into typed dataclasses
  └──────┬───────┘
         v
  ┌──────────────────────┐
  │  src/parsers/         │  Extract vendor names, invoice refs, IBANs
  │  narrative_parser     │  from unstructured bank narratives
  └──────┬───────────────┘
         v
  ┌──────────────────────┐
  │  src/matching/engine  │  5-tier matching: ref → amt+vendor+date
  │                       │  → amt+date → combination → unmatched
  └──────┬───────────────┘
         v
  list[MatchResult] + MatchingSummary
```

### File Map

| File | Purpose |
|------|---------|
| `src/models/data_models.py` | All dataclasses: `KyribaTransaction`, `NetsuiteBill`, `MatchResult`, `MatchBillLink`, `MatchingSummary`, enums |
| `src/loaders.py` | Excel-to-dataclass loaders for Kyriba Cash Block and NetSuite MIS exports |
| `src/parsers/narrative_parser.py` | Bank narrative parser — extracts vendor names and invoice refs from 7 different bank formats |
| `src/matching/engine.py` | 5-tier matching engine + orchestrator (`run_matching()`) |
| `run_matching.py` | CLI test runner — loads sample data, runs engine, prints detailed results |

---

## Data Flow

### Input 1: Kyriba Transactions

Source: Kyriba "Cash Block" report (Excel export, or future API `GET /api/v1/cash-flows/`)

Key fields used by the matching engine:

| Field | Type | Description |
|-------|------|-------------|
| `account_code` | str | Bank account identifier, e.g. `EURVOLK22801` — determines entity |
| `flow_amount` | Decimal | Unsigned transaction amount |
| `signed_amount` | Decimal | Negative = outflow (debit). Only debits are matched. |
| `currency` | str | `EUR`, `GBP`, `USD` |
| `value_date` | date | Effective payment date — used for date proximity matching |
| `description` | str | **The critical field.** Free-text bank narrative containing vendor names, IBANs, and sometimes invoice refs. Format varies by bank. |
| `reference` | str | Kyriba-internal payment reference (NOT the invoice number) |
| `flow_code` | str | e.g. `-ESCT` (SEPA Credit Transfer out), `+BAL` (balance). Sign prefix indicates direction. |

**Important:** Only transactions where `signed_amount < 0` (debits/outflows) are candidates for matching. Credits, balances, and inflows are skipped.

### Input 2: NetSuite Open Vendor Bills

Source: NetSuite MIS export (Excel, or future SuiteQL query)

Key fields used by the matching engine:

| Field | Type | Description |
|-------|------|-------------|
| `otherrefnum` | str | **Vendor's own invoice number** (e.g. `INV-OWC-LO-4018`, `961686546, 10001793188`). This is the primary key for Tier 1 reference matching. May be comma-separated if multiple refs. |
| `vendor_name` | str | Company name (e.g. `Offshore Wind Consultants Limited`) — used for fuzzy matching |
| `amount` | Decimal | Bill amount in transaction currency |
| `currency` | str | `EUR`, `GBP`, `USD` |
| `due_date` | date | Invoice due date — used for date proximity |
| `subsidiary_name` | str | NetSuite subsidiary (entity) this bill belongs to |

---

## Bank Narrative Parser

**File:** `src/parsers/narrative_parser.py`

The Kyriba `description` field is the richest source of matching data, but it is **unstructured free text** whose format varies by bank. The parser handles 7 observed formats:

### Format 1: ABN AMRO SEPA (structured tags)
```
/TRTP/SEPA OVERBOEKING/IBAN/DE82600501017469534505/BIC/SOLADEST600/NAME/Landesoberkasse Baden-Wurttemberg/REMI/2659930041191/EREF/HIBSEPA000101
```
**Extraction:** Regex splits on `/TAG/` delimiters. Extracts `NAME` (vendor), `REMI` (remittance info, may contain invoice ref), `EREF` (end-to-end ref), `IBAN`.

### Format 2: NordLB Domestic Transfer
```
... ASE Brger-Solarstrom I GmbH DE34250500000151318706 ASE Brger-Solarstrom I GmbH Connect-IT Recruitment Limited EUR BE49905186139771 NOLADE2HXXX ...
```
**Extraction:** Finds all IBANs (any country), takes text between first and second IBAN, looks for company names with legal suffixes (GmbH, Limited, B.V., etc.). The **last** company name is the counterparty.

### Format 3: NordLB Direct Debit (RE.NR.)
```
... RE.NR. 2026-3346-L04013   NORDLB   VOM 04.03.2026   BETRAG EUR 302,52 ...
```
**Extraction:** Regex `RE\.NR\.\s*([\w\-]+)` captures the German invoice reference. No vendor name is typically available in this format.

### Format 4: Rabobank
```
... RABOBANK ASE Community Solar I B.V. Energiecooperatie Groensebos UA NL93RABO0348033702 ...
```
**Extraction:** Splits on `RABOBANK`, finds company names with legal suffixes in the first segment. Last company = counterparty.

### Format 5: Volksbank (DK prefix)
```
... DK Ampyr Solar Deutschland GmbH DE62513900000020522801 Supun K Arachchilage DE28100110012620924178 ...
```
**Extraction:** Text between first and second DE-IBAN is the counterparty name.

### Format 6: NatWest UK (simple)
```
HMRC E VAT HMRC E VAT HMRC E VAT0000551322 1
```
**Extraction:** Looks for company names with legal suffixes (Limited, Ltd, etc.). Falls back to using the transaction `reference` field as vendor name.

### Format 7: NatWest/NordLB UK with invoice refs
```
... Offshore Wind Consultants Limited GB 51658816 NWBKGB2L ... INV-OWC-LO-4018 ...
```
**Extraction:** `INV-` pattern regex captures invoice references. Company names extracted same as Format 6.

### Format-specific free-text reference extraction

When no SEPA tags or RE.NR. patterns are found, `_extract_freetext_refs()` tries targeted patterns:
- **BIC-followed numbers:** 9-11 digit numbers appearing after a BIC code (e.g. `HELADEF1822 961686546`)
- **Dash-separated ref pairs:** `961686546 - 10001793188`
- **FINN refs:** `FINN26031029507M3001`
- **Rabobank refs:** Numbers after `RABONL2U`

### Parser Hit Rate (from 24 sample transactions)

| Metric | Count | Rate |
|--------|-------|------|
| Vendor name extracted | 15/24 | 62% |
| Invoice refs extracted | 6/24 | 25% |
| No data extracted | 6/24 | 25% |

The 6 with no data are: 1 batch payment (SEPA Batch with no /NAME/), 2 inbound credits, 3 NordLB direct debits (RE.NR. gives ref but no vendor).

---

## Matching Engine

**File:** `src/matching/engine.py`

**Entry point:** `run_matching(transactions, bills) -> (list[MatchResult], MatchingSummary)`

The engine runs tiers **sequentially**. When a transaction matches in an earlier tier, it is removed from the pool — later tiers never see it. Matched bills are also removed from the pool to prevent double-matching.

### Configuration Constants

| Constant | Value | Purpose |
|----------|-------|---------|
| `AMOUNT_TOLERANCE` | 0.05 | Max EUR/GBP difference for amount matching (rounding tolerance) |
| `DATE_WINDOW_DAYS` | 180 | Max days between transaction date and bill due date. Set wide because invoices can be months overdue. |
| `VENDOR_FUZZY_THRESHOLD` | 70 | Minimum rapidfuzz `token_sort_ratio` score (0-100) for vendor name match |
| `MAX_COMBINATION_SIZE` | 10 | Max number of bills in a Tier 4 combination |
| `MAX_CANDIDATES` | 30 | Max bills to consider for combination search (performance guard) |

### Tier 1: Invoice Reference Match (confidence: 0.95)

**Logic:** Compare parsed invoice refs from bank narrative against `otherrefnum` on bills.

```
FOR each parsed_invoice_ref on the transaction (min 4 chars):
  FOR each bill:
    Split bill.otherrefnum on commas (handles "ref1, ref2" format)
    IF ref matches any part (exact or substring):
      RETURN MATCHED
```

**Why substring matching?** Some bank refs are truncated or bills have composite refs like `"961686546, 10001793188"`.

**Edge case handled:** Bills with comma-separated otherrefnums (seen in real data).

### Tier 2: Amount + Vendor Name + Date (confidence: 0.85)

**Requires:** Vendor name was extracted from narrative.

```
FOR each bill:
  IF abs(txn.amount - bill.amount) <= 0.05
  AND txn.currency == bill.currency
  AND fuzzy_match(txn.vendor, bill.vendor) >= 70
  AND abs(txn.date - bill.due_date) <= 180 days:
    ADD to candidates

IF 1 candidate: MATCHED (0.85)
IF >1 candidates: PARTIAL_MATCH (0.50) — human review
```

**Vendor normalization:** Before fuzzy matching, both names are lowercased and legal suffixes (GmbH, B.V., Limited, etc.) are stripped. Uses `rapidfuzz.fuzz.token_sort_ratio` for word-order independence (e.g. "Solar Deutschland Ampyr" still matches "Ampyr Solar Deutschland").

### Tier 3: Amount + Date Only (confidence: 0.60)

Same as Tier 2 but **without** vendor name check. Used when parser couldn't extract a vendor name.

```
IF 1 candidate: MATCHED (0.60)
IF >1 candidates: PARTIAL_MATCH (0.40) — human review
```

### Tier 4: Combination Match (confidence: 0.55-0.75)

**Purpose:** One bank transaction pays multiple invoices from the same vendor.

```
1. Filter bills to same currency
2. If vendor name available:
   a. Filter to bills matching vendor (fuzzy >= 70)
   b. Try combinations of 2..10 bills summing to txn amount (+-0.05)
   c. If found: MULTI_MATCHED (0.75)
3. If no vendor or vendor combo fails:
   a. Only try if total bill pool <= 30 (performance guard)
   b. Same combination search
   c. If found: MULTI_MATCHED (0.55)
```

**Performance guards (critical — learned the hard way):**
- Pre-filter: only bills with `amount <= target_amount`
- Cap candidate pool at 30 bills
- Early exit if `sum(all eligible) < target`
- Stop after finding 2 combinations (ambiguous = partial match)
- Without vendor name, skip entirely if pool > 30 bills

**Why these guards matter:** `combinations(347, 10)` is ~2.3 trillion iterations. The original implementation without guards caused an infinite hang on real data.

### Tier 5: Flag Remainders

Everything not matched becomes `UNMATCHED_TXN`. Bills not consumed become `UNMATCHED_BILL` (count only, not individual results).

### Match Statuses

| Status | Meaning | Action |
|--------|---------|--------|
| `MATCHED` | Single bill matched with confidence >= 0.60 | Ready for human approval |
| `MULTI_MATCHED` | Multiple bills sum to transaction amount | Ready for approval (shows all bills) |
| `PARTIAL_MATCH` | Multiple candidates, ambiguous | Must be resolved by human |
| `UNMATCHED_TXN` | No matching bill found | Investigate — may be non-vendor payment, bank fee, or bill not yet entered |
| `UNMATCHED_BILL` | Open bill with no bank transaction | Bill not yet paid, or payment outside date range |

---

## Data Loaders

**File:** `src/loaders.py`

### `load_kyriba_transactions(filepath)`

Reads the Kyriba "Cash Block" Excel export. Key transformations:
- `Flow amount` is always positive in the file; sign comes from `Flow` column prefix (`-` = debit, `+` = credit)
- `Reference` has trailing `;` stripped
- Amounts quantized to 2 decimal places

### `load_netsuite_bills(filepath, sheet_name="SG&A")`

Reads the NetSuite MIS Excel export. Key transformations:
- Filters to `Invoice Status == "Open"` only
- Uses "SG&A" sheet by default (all sheets contain the same 347 bills with identical amounts — sheets represent expense categorization, not different bill sets)
- Amounts quantized to 2 decimal places

**When replacing with API data:** These loaders will be swapped for Kyriba API client and NetSuite SuiteQL client. The dataclass structure stays the same — just populate from API responses instead of Excel rows.

---

## Test Results (Sample Data)

Run against real data: 24 Kyriba transactions from `data/samples/Cash flow 260312.xlsx` matched against 347 NetSuite bills from `data/samples/MIS 2603 H1 - format Split.xlsx`.

### Summary

| Metric | Value |
|--------|-------|
| Debit transactions | 18 |
| Open bills | 347 |
| Tier 1 matches | 2 |
| Tier 2 matches | 0 |
| Tier 3 matches | 0 |
| Tier 4 matches | 0 |
| Partial matches | 1 |
| Unmatched txns | 15 |

### Why the match rate is low (and why that's correct)

The sample data contains transactions from **all entities** (9+ bank accounts across Germany, Netherlands, UK) but the MIS file bills are from a subset. Most unmatched transactions are:

| Category | Count | Examples |
|----------|-------|---------|
| Vendor not in bills | 5 | Landesoberkasse, HMRC, Supun K Arachchilage |
| Amount mismatch (different invoice) | 3 | Enexis 264 vs 273, FINN 1000 vs 401 |
| Bank fees / direct debits | 3 | NordLB RE.NR. (360 EUR each) — bank charges, not vendor bills |
| Intercompany transfers | 2 | ASE Holdings transfers |
| Batch payment (no detail) | 1 | SEPA Batch 45,883 |
| Bill already paid | 1 | INV-OWC-LO-4019 not in open bills |

**In production** with entity-filtered data (only service company transactions matched against only that subsidiary's bills), the match rate will be significantly higher.

### Confirmed Matches

1. **Txn #17** (EUR 180, Volksbank) -> Bill `961686546, 10001793188` (Industrie- und Handelskammer) via **Tier 1** reference match. Parser extracted ref `961686546` from free text after BIC code.

2. **Txn #20** (GBP 24,570, NatWest) -> Bill `INV-OWC-LO-4018` (Offshore Wind Consultants) via **Tier 1** reference match. Parser extracted `INV-OWC-LO-4018` pattern from narrative.

3. **Txn #4** (EUR 5,000, NordLB) -> 4 candidates at EUR 5,000 from Heravesta (different due dates). Correctly flagged as **Partial Match** for human review since vendor names don't match (NaGa Solar vs Heravesta).

---

## Known Limitations & Future Work

### Parser Limitations
- **SEPA Batch payments** (row 0): These aggregate multiple payments into one line with no per-payment detail. The narrative only says "SEPA Batch" with a count. Cannot be matched without disaggregating.
- **NordLB direct debits** (rows 6-8): Have invoice refs (RE.NR.) but no vendor name in the narrative. If the ref isn't in NetSuite, there's no fallback.
- **Truncated names** in NatWest/NordLB UK format (e.g. "OFFSHORE WIND CONSULTANTS L" cut off). The parser handles this for names with legal suffixes but may miss truncated names without them.

### Matching Limitations
- **No entity/subsidiary filtering yet.** Currently matches all transactions against all bills. In production, transactions should be matched only against bills from the same subsidiary (via `account_code` -> subsidiary mapping).
- **No FX handling.** Transactions and bills must be in the same currency to match. Cross-currency matching is Phase 2.
- **Tier 4 performance.** Capped at 30 candidates. If a vendor has 30+ small open bills, the engine may miss valid combinations.
- **No partial payment support.** If a bill is partially paid (amount_remaining < amount), the engine won't know. Needs `amountremaining` field from NetSuite API.

### Recommended Next Steps
1. **Add entity filtering** — map `account_code` to `subsidiary_name` and filter both sides before matching
2. **Wire up API clients** — replace Excel loaders with Kyriba REST API and NetSuite SuiteQL
3. **Build review dashboard** — present MatchResults for human approval
4. **Build NetSuite poster** — create vendorPayment records for approved matches
5. **Add unit tests** — especially for the narrative parser edge cases

---

## How to Run

```bash
# Install dependencies
pip install pandas openpyxl rapidfuzz

# Run against sample data
python -X utf8 run_matching.py
```

The `-X utf8` flag is needed on Windows to handle Unicode characters in German bank narratives.

---

## Dependencies

| Package | Version | Purpose |
|---------|---------|---------|
| `pandas` | any | Excel file reading and data manipulation |
| `openpyxl` | any | Excel .xlsx format support for pandas |
| `rapidfuzz` | 3.x | Fuzzy string matching for vendor names (faster than fuzzywuzzy) |

Python 3.12+ required (uses `type | None` union syntax).
