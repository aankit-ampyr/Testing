# AGP Bank Reconciliation System

Middle-layer connecting Kyriba (treasury) and NetSuite (ERP) to automate daily bank reconciliation for 3 service companies. Matches bank transactions against open vendor invoices, presents for human review, posts approved payments to NetSuite.

## Development Rules

- ALWAYS add type hints to every function signature
- CRITICAL: All monetary amounts MUST use `Decimal`. NEVER cast to `float` — precision loss causes reconciliation errors. Quantize to 2 decimal places immediately after ingestion.
- NEVER modify files in `data/samples/` — these are real financial reference data
- NEVER log OAuth tokens, API secrets, or raw PII from bank narratives in plain text
- After modifying matching logic in `src/matching/engine.py` or `src/parsers/narrative_parser.py`, ALWAYS run `python -X utf8 run_matching.py` to verify tier resolution is intact
- When adding new features, update the relevant doc in `docs/`
- Use `httpx` (async-capable) for all new HTTP API clients
- Use `logging` module for all output in library code (`print` only in CLI scripts like `run_matching.py`)
- CRITICAL: Tier 4 combination matching is O(n^k). NEVER remove the `MAX_CANDIDATES=30` cap or the pre-filter guards in `_find_combination()` — without them, 347 bills causes an infinite hang

## Quick Start

```bash
pip install -r requirements.txt
python -X utf8 run_matching.py          # Run matching engine against sample data
```

The `-X utf8` flag is required on Windows for German bank narrative characters.

## Linting & Formatting

```bash
ruff check .                            # Lint
ruff format .                           # Format
```

Run both before finishing any code task.

## Testing

- Framework: `pytest`
- Tests mirror `src/` structure: `tests/test_loaders.py`, `tests/test_narrative_parser.py`, `tests/matching/test_engine.py`
- Parser tests: use real narrative samples from the "Bank Narrative Parser" section in `docs/MATCHING_ENGINE.md`
- Matching tests: use synthetic datasets, NOT real financial data from `data/samples/`
- Mock all external HTTP calls with `respx` (httpx-compatible mock library)
- Run: `pytest tests/ -v`

## Project Structure

```text
AGP-Bank-Rec/
├── CLAUDE.md                              # AI agent context and rules
├── requirements.txt                       # Python dependencies
├── run_matching.py                        # CLI test runner
├── data/samples/                          # Real sample Excel files (private repo)
├── src/
│   ├── loaders.py                         # Excel loaders (future: replaced by API clients)
│   ├── models/data_models.py              # Dataclasses and enums
│   ├── parsers/narrative_parser.py        # Bank narrative parser (7 formats)
│   └── matching/engine.py                 # 5-tier matching engine
├── tests/                                 # pytest tests (to be built)
├── docs/
│   ├── PRD.md                             # Product requirements
│   ├── MATCHING_ENGINE.md                 # Matching engine technical doc
│   ├── discovery_notes.md                 # Workflow call analysis
│   └── api_analysis/                      # Kyriba & NetSuite API research
└── archive/                               # Superseded docs
```

## Architecture

4 parts (only Part 3 is built):

1. **Fetch from Kyriba** — not built → `src/api/kyriba_client.py`
2. **Fetch from NetSuite** — not built → `src/api/netsuite_client.py`
3. **Match payments** — BUILT → `src/matching/engine.py`
4. **Post to NetSuite** — not built → `src/api/netsuite_poster.py`

## Environment Variables

Not yet needed (matching engine runs offline). When building API clients, create `.env`:

```bash
# Kyriba (OAuth 2.0 Client Credentials)
KYRIBA_BASE_URL=https://demo.kyriba.com
KYRIBA_CLIENT_ID=
KYRIBA_CLIENT_SECRET=

# NetSuite (OAuth 1.0 TBA)
NETSUITE_ACCOUNT_ID=
NETSUITE_CONSUMER_KEY=
NETSUITE_CONSUMER_SECRET=
NETSUITE_TOKEN_ID=
NETSUITE_TOKEN_SECRET=
NETSUITE_BASE_URL=https://{account_id}.suitetalk.api.netsuite.com/services/rest
```

## Error Handling Patterns

- Use `logging` module with `logger = logging.getLogger(__name__)`
- HTTP 429 (rate limit) and 5xx (server error): retry with exponential backoff (max 3 retries)
- Define custom exceptions in `src/models/exceptions.py`:
  - `KyribaAPIError`, `NetSuiteAPIError` — API call failures
  - `MatchingError` — matching engine errors
  - `PostingError` — NetSuite payment creation failures
- NEVER silently swallow exceptions in API or posting code

## Domain Knowledge (Critical Constraints)

- **Kyriba `description`** is unstructured free text. Format varies by bank (SEPA `/TAG/`, NordLB free text, NatWest minimal). This is the primary source for vendor names and invoice refs.
- **Kyriba `reference`** is NOT the invoice number — it's Kyriba-internal. Do not match against it.
- **NetSuite `otherrefnum`** = vendor's invoice number (match target). Can be comma-separated.
- **SEPA Batch payments** aggregate multiple payments into one line with no per-payment detail. These CANNOT be matched — flag as UNMATCHED.
- **Entity identification** is via bank account code (e.g. `EURVOLK22801`). Entity filtering (matching within same subsidiary) is not yet implemented.

## 3 Service Companies (Phase 1)

- Ampyr Solar Deutschland GmbH
- ASE NL Service Center B.V.
- ASE Management Services Limited

## Matching Engine Config

Constants in `src/matching/engine.py`:

| Constant | Value | Notes |
|----------|-------|-------|
| `AMOUNT_TOLERANCE` | 0.05 | Rounding tolerance in EUR/GBP |
| `DATE_WINDOW_DAYS` | 180 | Bills can be months overdue |
| `VENDOR_FUZZY_THRESHOLD` | 70 | rapidfuzz token_sort_ratio (0-100) |
| `MAX_COMBINATION_SIZE` | 10 | Max bills per Tier 4 combo |
| `MAX_CANDIDATES` | 30 | CRITICAL: cap for combination search pool |

## What Needs Building Next

| Priority | Task | Target File | Library |
|----------|------|-------------|---------|
| 1 | Entity filtering (match within subsidiary) | `src/matching/engine.py` | — |
| 2 | Kyriba API client | `src/api/kyriba_client.py` | `httpx` |
| 3 | NetSuite API client | `src/api/netsuite_client.py` | `httpx` |
| 4 | Review dashboard | `src/dashboard/` | TBD (Streamlit or FastAPI) |
| 5 | NetSuite payment poster | `src/api/netsuite_poster.py` | `httpx` |
| 6 | Unit tests | `tests/` | `pytest`, `respx` |

## Code Conventions

- Python 3.12+ (`type | None` union syntax)
- Dataclasses for models (no Pydantic yet)
- Type hints on all functions
- `Decimal` for all money, quantized to 2 decimal places

## API Docs

- `docs/api_analysis/kyriba_api_catalog.md` — full API catalog
- `docs/api_analysis/kyriba_endpoints.md` — endpoint details
- `docs/api_analysis/netsuite_endpoints.md` — endpoint details
- `docs/api_analysis/netsuite_testing_strategy.md` — sandbox approach
- `docs/api_analysis/FINDINGS.md` — outstanding questions
