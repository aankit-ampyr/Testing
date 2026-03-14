# Project Plan
# AGP Bank Reconciliation — Phase 1

**Timeline:** 2 weeks (March 14–28, 2026)
**Goal:** Working MVP for 4 service companies in sandbox environment

---

## Project Folder Structure

```
AGP-Bank-Rec/
├── docs/
│   ├── PRD.md                      # Product requirements
│   ├── PROJECT_PLAN.md             # This file
│   ├── discovery_notes.md          # Workflow call analysis
│   └── api_analysis/
│       ├── kyriba_endpoints.md     # Kyriba API test results
│       └── netsuite_endpoints.md   # NetSuite API test results
│
├── src/
│   ├── __init__.py
│   ├── main.py                     # FastAPI application entry point
│   ├── config.py                   # Configuration & environment variables
│   ├── scheduler.py                # APScheduler daily job setup
│   │
│   ├── api/
│   │   ├── __init__.py
│   │   ├── kyriba_client.py        # Kyriba API client (OAuth 2.0)
│   │   ├── netsuite_client.py      # NetSuite API client (TBA/OAuth 1.0)
│   │   └── mock_client.py          # Mock API client for testing
│   │
│   ├── models/
│   │   ├── __init__.py
│   │   ├── database.py             # SQLAlchemy engine & session
│   │   ├── kyriba_models.py        # Kyriba transaction model
│   │   ├── netsuite_models.py      # NetSuite vendor bill model
│   │   ├── match_models.py         # Match result & link models
│   │   └── reconciliation.py       # Reconciliation run model
│   │
│   ├── engine/
│   │   ├── __init__.py
│   │   ├── fetcher.py              # Orchestrates data fetching from both APIs
│   │   ├── matcher.py              # Core matching algorithm (3-tier)
│   │   ├── poster.py               # Posts approved matches to NetSuite
│   │   └── reconciler.py           # End-to-end reconciliation orchestrator
│   │
│   ├── dashboard/
│   │   ├── app.py                  # Streamlit dashboard entry point
│   │   ├── pages/
│   │   │   ├── summary.py          # Summary view (all entities)
│   │   │   ├── detail.py           # Detail view (per entity drilldown)
│   │   │   └── review.py           # Match review & approval page
│   │   └── components/
│   │       ├── match_table.py      # Reusable match results table
│   │       └── stats_cards.py      # Summary metric cards
│   │
│   └── utils/
│       ├── __init__.py
│       ├── reference_parser.py     # Extract reference numbers from narratives
│       ├── date_utils.py           # Business day calculations
│       └── entity_mapper.py        # Bank account code → subsidiary mapping
│
├── config/
│   ├── entity_mapping.json         # Kyriba bank codes → NetSuite subsidiary IDs
│   ├── cash_flow_codes.json        # Cash flow classification lookup
│   └── service_companies.json      # Phase 1 service company list
│
├── tests/
│   ├── __init__.py
│   ├── test_matcher.py             # Unit tests for matching engine
│   ├── test_reference_parser.py    # Unit tests for reference extraction
│   ├── test_poster.py              # Unit tests for NetSuite posting
│   ├── test_fetcher.py             # Integration tests for API fetching
│   └── sample_data/
│       ├── kyriba_cash_block.csv   # Sample Kyriba export (from Francine)
│       └── netsuite_open_bills.csv # Sample NetSuite export (from Francine)
│
├── .env.example                    # Template for environment variables
├── .gitignore
├── requirements.txt
├── README.md
└── pyproject.toml
```

---

## Tech Stack

| Layer | Technology | Purpose |
|-------|-----------|---------|
| Language | Python 3.11+ | Core application |
| Web Framework | FastAPI | REST API for dashboard backend |
| Scheduler | APScheduler | Daily automated runs |
| Data Processing | Pandas | DataFrame operations, matching logic |
| Database (Pilot) | SQLite | Local storage, zero setup |
| Database (Prod) | PostgreSQL | Scalable production database |
| ORM | SQLAlchemy | Database abstraction |
| Dashboard | Streamlit | Reconciliation review UI |
| HTTP Client | HTTPX | Async API calls to Kyriba & NetSuite |
| Auth (NetSuite) | requests-oauthlib | OAuth 1.0 TBA signature generation |
| Config | python-dotenv | Environment variable management |
| Testing | pytest | Unit and integration tests |

---

## Week 1: API Analysis & Core Engine

### Day 1–2 (March 14–15): API Sandbox Analysis

**Objective:** Validate every API endpoint we plan to use. Document request/response shapes. Confirm authentication works.

#### Kyriba API Analysis

| # | Task | Endpoint | Acceptance Criteria |
|---|------|----------|-------------------|
| K1 | Test OAuth token generation | `POST /gateway/oauth/token` | Receive valid `access_token` with `client_credentials` grant |
| K2 | Fetch bank accounts list | `GET /accounts/` | Get list of accounts with UUIDs and bank codes |
| K3 | Fetch cash flows for one account | `GET /cash-flows/?accountId={uuid}` | Receive transaction list with: amount, date, reference, direction |
| K4 | Test date range filtering | `GET /cash-flows/?dateFrom=...&dateTo=...` | Only transactions within range returned |
| K5 | Fetch bank statement balances | `GET /bank-statement-balances/` | Get EOD opening/closing balances per account |
| K6 | Test pagination | Multiple pages of cash flows | Confirm next-page token pattern works |
| K7 | Document response schemas | All endpoints above | Save sample JSON responses to `docs/api_analysis/` |

**If sandbox unavailable:** Build mock API server based on OpenAPI specs. Use Airbyte connector source code as reference for response shapes.

#### NetSuite API Analysis

| # | Task | Endpoint | Acceptance Criteria |
|---|------|----------|-------------------|
| N1 | Test TBA authentication | Any GET endpoint | Receive 200 response with valid OAuth 1.0 header |
| N2 | List subsidiaries | `GET /record/v1/subsidiary` | Get subsidiary list with IDs and names |
| N3 | Query open vendor bills (SuiteQL) | `POST /query/v1/suiteql` | Receive bill records filtered by subsidiary and status |
| N4 | Get single vendor bill detail | `GET /record/v1/vendorBill/{id}` | Full bill record with line items |
| N5 | Test vendor payment creation | `POST /record/v1/vendorPayment` | Successfully create payment applying to a bill (in sandbox) |
| N6 | Verify payment was created | `GET /record/v1/vendorPayment/{id}` | Confirm created payment matches input |
| N7 | Test SuiteQL pagination | Query with `limit=10&offset=0` | Confirm `hasMore` and offset pagination works |
| N8 | Document response schemas | All endpoints above | Save sample JSON responses to `docs/api_analysis/` |

**If sandbox unavailable:** Use NetSuite SDN developer account (free) or build mock responses from API documentation.

#### Deliverables — Day 2
- [ ] `docs/api_analysis/kyriba_endpoints.md` — all tested endpoints with sample responses
- [ ] `docs/api_analysis/netsuite_endpoints.md` — all tested endpoints with sample responses
- [ ] `src/api/mock_client.py` — mock API client returning realistic test data
- [ ] Decision: which endpoints work, which need workarounds

---

### Day 3–4 (March 17–18): Data Models & Matching Engine

**Objective:** Build the core matching algorithm and test it against sample data.

| # | Task | Files | Details |
|---|------|-------|---------|
| 1 | Set up project scaffold | All `__init__.py`, `requirements.txt`, `pyproject.toml` | Install dependencies, configure project |
| 2 | Create database models | `src/models/*.py` | SQLAlchemy models for all 5 tables (see PRD Section 8) |
| 3 | Build entity mapper | `src/utils/entity_mapper.py`, `config/entity_mapping.json` | Bank account code → subsidiary lookup |
| 4 | Build narrative parser | `src/utils/narrative_parser.py` | Parse SEPA bank narratives: extract /NAME/, /REMI/, /EREF/, RE.NR. patterns for vendor names and invoice refs |
| 5 | Build matching engine | `src/engine/matcher.py` | 5-tier algorithm: invoice ref parsing → amount+vendor+date → amount+date → combination → manual |
| 6 | Build date utilities | `src/utils/date_utils.py` | Business day proximity checker |
| 7 | Write unit tests | `tests/test_matcher.py`, `tests/test_reference_parser.py` | Test all matching scenarios against sample data |
| 8 | Test with sample CSVs | Load Francine's exports | Verify matching accuracy on real data shapes |

#### Matching Engine Test Scenarios
```
Test 1: Exact reference match — single invoice
Test 2: Amount match — single invoice, same vendor
Test 3: Amount match — ambiguous (multiple bills, same amount)
Test 4: One-to-many — 3 bills sum to 1 transaction
Test 5: No match — orphan transaction
Test 6: No match — orphan bill
Test 7: Duplicate transaction amounts — different vendors
Test 8: Near-match — €0.03 rounding difference
Test 9: Date proximity — bill due 2 days before transaction
Test 10: Large batch — 200 transactions vs 500 bills
```

#### Deliverables — Day 4
- [ ] All database models created and tested
- [ ] Matching engine passing all 10 test scenarios
- [ ] Reference parser handling common formats
- [ ] Performance: 200 txns × 500 bills matched in < 5 seconds

---

### Day 5 (March 19): Kyriba API Integration

**Objective:** Connect real (or mock) Kyriba API to the matching engine.

| # | Task | Files |
|---|------|-------|
| 1 | Build Kyriba client | `src/api/kyriba_client.py` |
| 2 | Implement OAuth 2.0 auth | Token generation, auto-refresh on 401 |
| 3 | Build fetcher for cash flows | `src/engine/fetcher.py` — Kyriba portion |
| 4 | Handle pagination | Iterate through all pages of results |
| 5 | Store fetched transactions | Save to SQLite via SQLAlchemy |
| 6 | Integration test | Fetch → Store → Verify data in DB |

#### Deliverables — Day 5
- [ ] Kyriba client fetches transactions for all 4 service companies
- [ ] Data stored in `kyriba_transactions` table
- [ ] Handles auth, pagination, and error retry

---

## Week 2: NetSuite Integration & Dashboard

### Day 6–7 (March 20–21): NetSuite API Integration

**Objective:** Connect NetSuite for both reading bills and writing payments.

| # | Task | Files |
|---|------|-------|
| 1 | Build NetSuite client | `src/api/netsuite_client.py` |
| 2 | Implement TBA auth | OAuth 1.0 HMAC-SHA256 signature generation |
| 3 | Build SuiteQL query for open bills | Parameterized by subsidiary IDs and date range |
| 4 | Build fetcher for vendor bills | `src/engine/fetcher.py` — NetSuite portion |
| 5 | Build payment poster | `src/engine/poster.py` |
| 6 | Implement posting rules | Cash flow = "Vendor Payment", Project = N/A, Date = txn date |
| 7 | Idempotency check | Query existing payments before creating to prevent duplicates |
| 8 | Integration test (read) | Fetch bills → Store → Verify |
| 9 | Integration test (write) | Post test payment → Verify in NetSuite → Delete test data |

#### Deliverables — Day 7
- [ ] NetSuite client reads open bills via SuiteQL
- [ ] Poster creates vendor payment records with correct field mapping
- [ ] Idempotency prevents duplicate payments
- [ ] All posting rules applied correctly

---

### Day 8–9 (March 24–25): Reconciliation Dashboard

**Objective:** Build the Streamlit review interface for Francine.

| # | Task | Files |
|---|------|-------|
| 1 | Build reconciliation orchestrator | `src/engine/reconciler.py` |
| 2 | Build Streamlit summary page | `src/dashboard/pages/summary.py` |
| 3 | Build entity detail page | `src/dashboard/pages/detail.py` |
| 4 | Build match review page | `src/dashboard/pages/review.py` |
| 5 | Build approval workflow | Approve → Post → Confirm cycle |
| 6 | Add stats cards component | `src/dashboard/components/stats_cards.py` |
| 7 | Add match table component | `src/dashboard/components/match_table.py` |
| 8 | Configure scheduler | `src/scheduler.py` — daily run at 7:00 AM |

#### Dashboard Screens

**Screen 1: Summary**
```
┌─────────────────────────────────────────────────────┐
│  AGP Bank Reconciliation — March 25, 2026           │
├──────────┬──────────┬──────────┬───────────────────┤
│ Fetched  │ Matched  │ Unmatched│ Ready to Post     │
│   212    │   195    │    17    │     180           │
├──────────┴──────────┴──────────┴───────────────────┤
│                                                     │
│  Service Center 1    ██████████████░░  92% matched  │
│  Service Center 2    █████████████░░░  88% matched  │
│  Service Center 3    ████████████████  100% matched │
│  Service Center 4    ██████████░░░░░░  75% matched  │
│                                                     │
│  [Run Reconciliation]  [Post All Approved]          │
└─────────────────────────────────────────────────────┘
```

**Screen 2: Review**
```
┌─────────────────────────────────────────────────────┐
│  Service Center 1 — Match Review                    │
├─────────────────────────────────────────────────────┤
│                                                     │
│  ✅ HIGH CONFIDENCE (Auto-approve candidates)       │
│  ┌─────────┬──────────┬──────────┬────────┬──────┐ │
│  │ Bank Txn│ Amount   │ Invoice  │ Vendor │ Conf │ │
│  │ REF-001 │ €2,350   │ INV-4421 │ Rent Co│ 0.95 │ │
│  │ REF-002 │ €   45   │ INV-4430 │ PostNL │ 0.95 │ │
│  └─────────┴──────────┴──────────┴────────┴──────┘ │
│  [✅ Approve All High Confidence]                   │
│                                                     │
│  ⚠️ NEEDS REVIEW                                    │
│  ┌─────────┬──────────┬──────────┬────────┬──────┐ │
│  │ Bank Txn│ Amount   │ Invoices │ Vendor │ Conf │ │
│  │ REF-003 │ €5,000   │ INV-4440 │ ElecCo │ 0.50 │ │
│  │         │          │ INV-4441 │        │      │ │
│  │         │          │ INV-4442 │        │      │ │
│  └─────────┴──────────┴──────────┴────────┴──────┘ │
│  [✅ Approve] [❌ Reject] [🔗 Re-match Manually]   │
│                                                     │
│  ❌ UNMATCHED TRANSACTIONS                          │
│  ┌─────────┬──────────┬──────────────────────────┐ │
│  │ Bank Txn│ Amount   │ Narrative                │ │
│  │ REF-004 │ €   12   │ COFFEE MACHINE MONTHLY   │ │
│  └─────────┴──────────┴──────────────────────────┘ │
│  [🔗 Match Manually]                               │
└─────────────────────────────────────────────────────┘
```

#### Deliverables — Day 9
- [ ] Full reconciliation orchestrator: fetch → match → store → display
- [ ] Streamlit dashboard with summary, detail, and review pages
- [ ] Approve/reject workflow connected to poster
- [ ] Scheduler configured for daily runs

---

### Day 10 (March 26): End-to-End Testing & Handoff

**Objective:** Full system test in sandbox. Prepare for Francine's validation.

| # | Task | Details |
|---|------|---------|
| 1 | End-to-end sandbox test | Run full cycle: fetch → match → review → post |
| 2 | Verify posted payments in NetSuite | Confirm payments appear correctly in sandbox |
| 3 | Test idempotency | Re-run for same date — no duplicates created |
| 4 | Test error handling | Simulate API failures, verify retry and logging |
| 5 | Load test | Run with 300 transactions to verify performance |
| 6 | Write user guide | Brief doc for Francine: how to review and approve |
| 7 | Demo preparation | Prepare walkthrough for Francine/Anke/Dinvya |
| 8 | Handoff to Francine | Francine runs the system on real sandbox data |

#### Deliverables — Day 10
- [ ] System completes full reconciliation cycle without errors
- [ ] No duplicate payments on re-run
- [ ] Performance target met (< 60 seconds for 300 transactions)
- [ ] User guide document created
- [ ] System ready for Francine to validate

---

## Dependencies & Blockers

| Dependency | Owner | Needed By | Status |
|-----------|-------|-----------|--------|
| Kyriba API credentials (sandbox) | Dinvya | Day 1 | ⏳ Pending |
| NetSuite API credentials (sandbox) | Dinvya | Day 1 | ⏳ Pending |
| Sample CSV — Kyriba Cash Block export | Francine | Day 3 | ✅ Received (`Raw/Cash flow 260312.xlsx` — 24 txns, 18 entities) |
| Sample CSV — NetSuite open invoices | Francine | Day 3 | ✅ Received (`Raw/MIS 2603 H1 - format Split.xlsx` — 354 bills, 80+ entities) |
| Service company names and bank codes | Francine/Anke | Day 3 | ⏳ Pending — need the 4 specific service company names + Kyriba codes |
| NetSuite cash flow classification codes | Francine | Day 6 | ⏳ Pending |
| NetSuite project code for "N/A" | Francine | Day 6 | ⏳ Pending |

**Mitigation if credentials delayed:**
- Days 1–4 proceed with mock APIs and sample CSVs
- Matching engine is fully testable offline
- Real API integration can be swapped in when credentials arrive

---

## Milestones

| Milestone | Date | Deliverable | Success Criteria |
|-----------|------|-------------|-----------------|
| **M1: API Validated** | March 15 | API analysis docs | All endpoints tested, schemas documented |
| **M2: Matching Engine** | March 18 | Core algorithm | 10/10 test scenarios passing, < 5s performance |
| **M3: Kyriba Connected** | March 19 | Live data fetch | Transactions fetched and stored for 4 entities |
| **M4: NetSuite Connected** | March 21 | Read + write | Bills fetched, test payment posted and verified |
| **M5: Dashboard Live** | March 25 | Review interface | Full approve/reject/post workflow functional |
| **M6: MVP Complete** | March 26 | End-to-end working | Francine can run a full reconciliation cycle |

---

## Risk Register

| # | Risk | Impact | Probability | Mitigation | Owner |
|---|------|--------|------------|------------|-------|
| R1 | API credentials not received by Day 1 | Delays integration testing | Medium | Build with mocks first; matching engine doesn't need real APIs | Ankit |
| R2 | Kyriba sandbox not available | Can't test real Kyriba integration | Medium | Use mock server based on OpenAPI specs + Airbyte connector reference | Ankit |
| R3 | Sample CSVs not received by Day 3 | Can't validate matching against real data | Low | Generate synthetic test data based on transcript descriptions | Ankit |
| R4 | NetSuite posting rules more complex than expected | Posting fails or creates incorrect records | Medium | Start with read-only mode; add posting after Francine validates matches | Ankit |
| R5 | Reference numbers don't match between systems | Tier 1 matching ineffective | **Confirmed** | Kyriba `reference` ≠ invoice number. Primary match is Tier 2 (amount+vendor+date). Tier 1 is opportunistic via narrative parsing | Ankit |
| R6 | Timeline too aggressive | MVP incomplete by March 28 | Medium | Prioritize: matching engine > dashboard > posting. Dashboard can be minimal | Ankit |

---

## Communication Plan

| What | When | Who | Format |
|------|------|-----|--------|
| Daily progress update | End of each day | Ankit → Anke | Slack/Teams message |
| Blocker escalation | As needed | Ankit → Dinvya | Email for credentials/access |
| Milestone demo | M2 (matching), M5 (dashboard) | Ankit → Francine, Anke | Screen share call |
| Final handoff | M6 | Ankit → Francine | Live walkthrough + user guide |

---

## Raw Data Analysis Results (March 13, 2026)

### What we confirmed from sample data:

**Kyriba Cash Block (`Cash flow 260312.xlsx`):**
- 24 transactions, 18 unique bank accounts, single day (March 11, 2026)
- Bank account codes like `EURVOLK22801` uniquely identify entities
- Account description contains entity code prefix: `3120084_Ampyr Solar Deutschland GmbH`
- `Reference` field = Kyriba internal payment ID (NOT invoice number)
- `Description` field = rich SEPA bank narrative with `/NAME/`, `/IBAN/`, `/REMI/`, `/EREF/` tags
- Some descriptions contain invoice refs: `RE.NR. 2026-3346-L04013`
- 2 currencies: EUR (18), GBP (6)
- Amount range: €90 to €189,554

**NetSuite MIS (`MIS 2603 H1 - format Split.xlsx`):**
- 354 open bills across 6 sheets (SG&A, DevEx, Construction, OpEx, Summary)
- 80+ unique subsidiaries (far more than 4 service companies)
- Key fields: Subsidiary, Vendor, Invoice Number, Amount Due, Currency, Due Date
- 3 currencies: EUR (276), GBP (60), USD (11)
- 3 countries: Netherlands (128), Germany (126), UK (93)
- Amount range: €0.01 to €2,104,013

**Cross-Reference Challenges:**
- Entity names differ: Kyriba `3110000_ASE Holdings 1` vs NetSuite `ASE Holdings 1 B.V.`
- Need manual mapping table between Kyriba bank codes and NetSuite subsidiary IDs
- Invoice numbers in MIS (e.g., `07 9082 1101 2551`) don't appear in Kyriba `Reference` field
- Matching must rely primarily on amount + vendor name + date proximity

---

## Post-MVP: Production Deployment Checklist

After Francine validates the sandbox MVP:
- [ ] Switch from SQLite to PostgreSQL
- [ ] Configure production API credentials
- [ ] Set up scheduled daily run (server/cloud deployment)
- [ ] Enable audit logging
- [ ] Run parallel: system + manual reconciliation for 1 week
- [ ] Francine sign-off → go live
- [ ] Monitor for 2 weeks → Phase 1 complete
