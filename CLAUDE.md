# AGP Bank Reconciliation System

## Project Overview

Middle-layer system connecting Kyriba (treasury/banking) and NetSuite (ERP) to automate daily bank reconciliation for AGP's 3 service companies. Downloads bank transactions from Kyriba, matches them against open vendor invoices in NetSuite, presents matches for human review, and posts approved payments back to NetSuite.

## Quick Start

```bash
pip install -r requirements.txt
python -X utf8 run_matching.py          # Run matching engine against sample data
```

The `-X utf8` flag is required on Windows for German bank narrative characters.

## Project Structure

```text
AGP-Bank-Rec/
├── CLAUDE.md                           # This file - project context for Claude
├── requirements.txt                    # Python dependencies
├── run_matching.py                     # CLI test runner
├── data/
│   └── samples/                        # Real sample Excel files (repo is private)
│       ├── Cash flow 260312.xlsx       # Kyriba bank transactions
│       └── MIS 2603 H1 - format Split.xlsx  # NetSuite open vendor bills
├── src/
│   ├── loaders.py                      # Excel data loaders (will be replaced by API clients)
│   ├── models/
│   │   └── data_models.py             # All dataclasses and enums
│   ├── parsers/
│   │   └── narrative_parser.py        # Bank narrative parser (7 bank formats)
│   └── matching/
│       └── engine.py                  # 5-tier matching engine (entry: run_matching())
├── tests/                              # Unit tests (empty - needs building)
├── docs/
│   ├── PRD.md                          # Product requirements
│   ├── MATCHING_ENGINE.md              # Full technical doc of matching logic
│   ├── discovery_notes.md              # Workflow call analysis
│   └── api_analysis/
│       ├── kyriba_api_catalog.md       # Full Kyriba API catalog (25 APIs, 3 needed)
│       ├── kyriba_endpoints.md         # Kyriba endpoint details
│       ├── netsuite_endpoints.md       # NetSuite endpoint details
│       ├── netsuite_testing_strategy.md # Sandbox testing approach
│       └── FINDINGS.md                 # Outstanding API questions
└── archive/                            # Superseded docs kept for reference
    └── PROJECT_PLAN.md                 # Original project plan (outdated)
```

## Architecture

The system has 4 parts (only Part 3 is built so far):

1. **Fetch transactions from Kyriba** (not built - API client needed)
2. **Fetch open invoices from NetSuite** (not built - SuiteQL client needed)
3. **Match payments to invoices** (BUILT - `src/matching/engine.py`)
4. **Post approved matches to NetSuite** (not built - payment poster needed)

## Code Conventions

- Python 3.12+ (uses `type | None` union syntax)
- Dataclasses for all models (no Pydantic yet)
- Decimal for all monetary amounts (never float)
- All amounts quantized to 2 decimal places
- Type hints on all function signatures

## Domain Knowledge

- **Kyriba `description` field** is unstructured free text from banks. Format varies by bank (ABN AMRO uses SEPA `/TAG/` format, NordLB uses free text with IBANs, NatWest is minimal). This is the primary source for vendor names and invoice refs.
- **Kyriba `reference` field** is NOT the invoice number - it's a Kyriba-internal payment reference.
- **NetSuite `otherrefnum`** is the vendor's own invoice number (what we match against). Can be comma-separated.
- **NetSuite `tranid`** is NetSuite's internal bill number (different from vendor's ref).
- **Service companies** have no project codes. Cash flow = "Vendor Payment" for all bill payments.
- **Entity identification** is via unique bank account code in Kyriba (e.g. `EURVOLK22801`).

## 3 Service Companies (Phase 1 Scope)

- Ampyr Solar Deutschland GmbH
- ASE NL Service Center B.V.
- ASE Management Services Limited

## Matching Engine Configuration

These constants in `src/matching/engine.py` affect matching behavior:

| Constant | Current Value | Notes |
|----------|---------------|-------|
| `AMOUNT_TOLERANCE` | 0.05 | EUR/GBP rounding tolerance |
| `DATE_WINDOW_DAYS` | 180 | Bills can be months overdue |
| `VENDOR_FUZZY_THRESHOLD` | 70 | rapidfuzz score 0-100 |
| `MAX_COMBINATION_SIZE` | 10 | Max bills per Tier 4 combo |
| `MAX_CANDIDATES` | 30 | Cap for combination search pool |

## Testing

No test framework set up yet. Currently validated via `run_matching.py` against real sample data. See `docs/MATCHING_ENGINE.md` "Test Results" section for detailed analysis.

## What Needs Building Next

1. Entity filtering (match only within same subsidiary)
2. Kyriba API client (OAuth 2.0, `GET /api/v1/cash-flows/`)
3. NetSuite API client (OAuth 1.0 TBA, SuiteQL queries)
4. Review dashboard (Francine approves/rejects matches)
5. NetSuite payment poster (`POST /record/v1/vendorPayment`)
6. Unit tests for parser and matching engine

## API Docs

- Kyriba API catalog: `docs/api_analysis/kyriba_api_catalog.md`
- Kyriba endpoints: `docs/api_analysis/kyriba_endpoints.md`
- NetSuite endpoints: `docs/api_analysis/netsuite_endpoints.md`
- NetSuite testing: `docs/api_analysis/netsuite_testing_strategy.md`
- Outstanding API questions: `docs/api_analysis/FINDINGS.md`
