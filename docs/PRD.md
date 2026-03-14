# Product Requirements Document
# AGP Bank Reconciliation System — Phase 1

**Version:** 2.0
**Date:** March 13, 2026
**Author:** Ankit Agarwal
**Status:** Draft

---

## 1. Executive Summary

Build an internal middle-layer system that connects Kyriba (treasury/banking) and NetSuite (ERP/accounting) to automate the daily bank reconciliation process for AGP's service companies. The system downloads bank transactions from Kyriba, matches them against open vendor invoices in NetSuite, presents matches for human review, and posts approved payments back to NetSuite.

Phase 1 targets the **4 service companies only** — high-volume, low-value vendor payments with no project code complexity. This covers approximately **212 out of 300 daily payments** (~70%) and eliminates the most time-consuming manual work.

---

## 2. Problem Statement

### Current State
- **Francine** (finance team) spends **3 hours every morning** manually reconciling bank transactions
- On a typical day, **300+ payments** are processed across all entities
- ~212 of these are service company payments (small amounts: €2 to €4,000) for routine expenses (coffee machines, postage, rent, electricity)
- The remaining ~88 are large project-related payments (€2M–€5M) requiring manual oversight

### Manual Process Today
1. Open Kyriba portal → check for new bank transactions
2. Open NetSuite → find corresponding open vendor invoices
3. Manually match each bank transaction to one or more invoices
4. Enter payment details in NetSuite: bank account, project code, cash flow classification, contact info, check number, date
5. Save each payment record individually
6. Repeat 200+ times

### Impact
- 3 hours/day × 5 days/week = **15 hours/week** of manual data entry
- High error risk on repetitive small-value transactions
- Delays in financial reporting and cash position accuracy
- Finance team capacity consumed by low-value reconciliation work

### Target State
- Automate 60–70% of the reconciliation workflow
- Reduce Francine's daily reconciliation time from 3 hours to under 30 minutes
- Human remains in the loop for approval — system handles matching and data entry

---

## 3. Users & Stakeholders

| Person | Role | Interaction with System |
|--------|------|------------------------|
| **Francine** | Finance Team / Daily Operator | Reviews matches, approves/rejects, handles exceptions |
| **Anke Rasi** | Treasury Manager | Oversees Kyriba, monitors cash positions, system owner |
| **Dinvya** | Head of Finance | Provides API credentials, final sign-off on production deployment |
| **Ankit** | Developer | Builds, tests, and maintains the system |

---

## 4. System Context

```
┌─────────────┐         ┌──────────────────────┐         ┌─────────────┐
│   KYRIBA    │         │   AGP BANK REC       │         │  NETSUITE   │
│  (Treasury) │ ──API──>│   (Middle Layer)      │<──API──>│   (ERP)     │
│             │         │                      │         │             │
│ • Bank txns │         │ • Fetch transactions │         │ • Vendor    │
│ • Cash flows│         │ • Fetch invoices     │         │   bills     │
│ • Balances  │         │ • Match engine       │         │ • Payments  │
│ • Accounts  │         │ • Review dashboard   │         │ • Journals  │
│             │         │ • Post payments      │         │ • Subsidiar-│
│             │         │                      │         │   ies       │
└─────────────┘         └──────────────────────┘         └─────────────┘
```

| System | Role | Data Owned |
|--------|------|-----------|
| **Kyriba** | Treasury management — bank connectivity, payment execution, cash positions | Bank transactions, bank balances, cash flows, bank account master data |
| **NetSuite** | ERP / Accounting — invoices, bills, journal entries, general ledger | Vendor bills, customer invoices, payment records, subsidiaries, project codes |
| **AGP Bank Rec** | Middle layer — reconciliation engine, review interface | Match results, reconciliation history, exception logs |

### Kyriba-Bank Connectivity
- Kyriba integrates directly with **9,900+ banks globally**
- Receives electronic bank statements (MT940, CAMT.053, BAI2) automatically
- Bank transactions typically arrive **same day or next business day**
- Payments executed through Kyriba are reflected immediately on the Kyriba side

### Kyriba-NetSuite Existing Integration
- Kyriba already communicates with NetSuite via API
- Reports bank account transactions (e.g., "your NordLB account processed 10 transactions")
- However, the **matching and posting** is still manual

---

## 5. Phase 1 Scope

### In Scope
| Item | Detail |
|------|--------|
| **Entities** | 3 service companies: Ampyr Solar Deutschland GmbH, ASE NL Service Center B.V., ASE Management Services Limited |
| **Transaction type** | Vendor payments only (bill payments for operational expenses) |
| **Payment characteristics** | High volume (40–60 invoices per entity), low value (€2–€4,000) |
| **Project codes** | Not applicable — service companies have no projects |
| **Daily volume** | ~212 payments out of 300 total |
| **Expense types** | Coffee machines, postage, rent, electricity, office supplies |
| **Matching** | 5-tier strategy: invoice ref parsing → amount+vendor+date → amount+date → combination → manual |
| **Posting** | Auto-populate: cash flow = "Vendor Payment", project = N/A, date = transaction date |
| **Human review** | Francine reviews all matches before posting to NetSuite |

### Out of Scope (Phase 1)
| Item | Reason |
|------|--------|
| Project companies | Require project code logic — added complexity |
| Salary payments | Different workflow, outside reconciliation scope |
| Large payments (€2M+) | Require manual oversight due to materiality |
| Revenue recognition | Different accounting workflow |
| Intercompany transfers | Complex multi-entity logic |
| FX conversion handling | Deferred — needs currency mapping research |
| AI-assisted matching | Not needed — Phase 1 is straightforward number crunching |
| Automatic posting (no review) | Human must always verify before posting |

---

## 6. Functional Requirements

### FR1: Fetch Bank Transactions from Kyriba

**Description:** Pull daily cash flow transactions (debits/credits) from Kyriba for the 4 service company bank accounts.

**API Endpoint:** `GET /gateway/api/v1/cash-flows/`

**Data to Capture (confirmed from raw data + API schema):**
| Kyriba Field | API Field | Example | Use |
|-------------|-----------|---------|-----|
| Account Code | `account.code` | `EURVOLK22801` | Entity identifier — maps to NetSuite subsidiary |
| Account Description | (from accounts endpoint) | `3120084_Ampyr Solar Deutschland GmbH` | Entity name (prefix = internal code) |
| Transaction Date | `transactionDate` | `2026-03-11` | Booking date |
| Value Date | `valueDate` | `2026-03-11` | Effective date — use for matching |
| Amount | `flowAmount.signedAmount` | `-45883.00` | Signed amount (negative = debit/outflow) |
| Absolute Amount | `flowAmount.amount` | `45883.00` | Unsigned amount for matching |
| Currency | `flowAmount.currency.code` | `EUR` | Transaction currency |
| Reference | `reference` | `INTCHIB00131;` | Kyriba payment reference (NOT invoice number) |
| Description | `description` | Long bank narrative | Contains vendor names, IBANs, sometimes invoice refs |
| Origin | `origin` | `PY-HIBSEPA000101-Debit transfer` | Payment source identifier |
| Flow Code | `flowCode.code` | `-ESCT` | Transaction type + direction |
| Status | `status` | `Actual` | Transaction status |
| UUID | `uuid` | (API-generated) | Unique transaction ID |

**Critical finding:** No dedicated counterparty/vendor field exists. Vendor info must be parsed from the `description` field (bank narrative) which contains `/NAME/` tags in SEPA format.

**Acceptance Criteria:**
- System fetches all transactions for the 4 service company bank accounts
- Transactions are filtered by date range (yesterday or configurable)
- Each entity is identified by its unique bank account code
- Data is stored locally for matching

---

### FR2: Fetch Open Vendor Bills from NetSuite

**Description:** Pull all open (unpaid) vendor bills from NetSuite for the 4 service company subsidiaries.

**API Endpoint:** `POST /services/rest/query/v1/suiteql`

**SuiteQL Query (corrected from deep dive):**
```sql
SELECT
    T.id,
    T.tranid,
    T.otherrefnum,
    T.trandate,
    T.duedate,
    T.status,
    T.entity,
    T.foreigntotal,
    T.memo,
    T.subsidiary,
    BUILTIN.DF(T.currency) AS currencyCode,
    E.entityid AS vendorCode,
    E.companyname AS vendorName,
    S.name AS subsidiaryName
FROM Transaction T
INNER JOIN TransactionLine TL ON TL.transaction = T.id
INNER JOIN Entity E ON E.id = T.entity
INNER JOIN Subsidiary S ON S.id = T.subsidiary
WHERE T.type = 'VendBill'
  AND T.status = 'VendBill:A'
  AND T.subsidiary IN (<service_company_ids>)
  AND TL.mainline = 'T'
ORDER BY T.trandate DESC
```

**IMPORTANT corrections:**
- Status MUST be `'VendBill:A'` (NOT `'open'`) — compound format required
- `TL.mainline = 'T'` is MANDATORY — without it, every GL line returns as a duplicate row
- `T.otherrefnum` = vendor's own invoice number (what appears on the actual invoice)
- `T.tranid` = NetSuite's internal bill number (different from vendor's reference)
- `BUILTIN.DF(T.currency)` returns `"EUR"` instead of integer ID

**Data to Capture (confirmed from raw data):**
| NetSuite Field | API Field | MIS Column Equivalent | Use |
|---------------|-----------|----------------------|-----|
| Bill ID | `T.id` | — | Internal ID for payment posting |
| NS Bill Number | `T.tranid` | — | NetSuite's internal reference |
| Vendor Invoice Number | `T.otherrefnum` | `Invoice Number` | Vendor's own ref — key for matching |
| Vendor Code | `E.entityid` | — | Vendor identifier |
| Vendor Name | `E.companyname` | `Vendor` | For matching against bank narrative |
| Subsidiary | `S.name` | `Subsidiary` | Entity name |
| Amount | `T.foreigntotal` | `Amount Due (Trans Curr)` | Bill amount in transaction currency |
| Currency | `BUILTIN.DF(T.currency)` | `Trans Currency` | EUR/GBP/USD |
| Due Date | `T.duedate` | `Due Date` | For date proximity matching |
| Status | `T.status` | `Invoice Status` | Must be `VendBill:A` (open) |
| Memo | `T.memo` | `Memo` | Additional context |

**Acceptance Criteria:**
- System fetches all open vendor bills for the 4 service companies
- Handles pagination (1,000 records per page)
- Vendor details are included for matching purposes

---

### FR3: Entity Identification via Bank Account Code

**Description:** Map Kyriba bank accounts to NetSuite subsidiaries using the unique bank account code.

**Logic:**
- Each entity (SPV/service company) has a **unique bank account code** in Kyriba
- This same code appears in NetSuite (or can be mapped via a configuration table)
- When a Kyriba transaction is fetched, the bank account code determines which NetSuite subsidiary it belongs to

**Entity Mapping Challenge (from raw data analysis):**

Names differ between systems — Kyriba uses prefix codes, NetSuite uses full legal names:

| Kyriba Account | Kyriba Description | NetSuite Subsidiary |
|---------------|-------------------|-------------------|
| `EURVOLK22801` | `3120084_Ampyr Solar Deutschland GmbH` | `Ampyr Solar Deutschland GmbH` |
| `EURABNA06467` | `3110000_ASE Holdings 1` | `ASE Holdings 1 B.V.` |
| `EURABNA82885` | `3110003_ASE NL Holdings` | `ASE NL Holdings B.V.` |
| ... | ... | ... |

**Configuration (must be maintained manually for now):**
```json
{
  "entity_mapping": [
    {
      "kyriba_account_code": "TBD_SERVICE_CO_1",
      "kyriba_account_prefix": "TBD",
      "netsuite_subsidiary_id": "TBD",
      "netsuite_subsidiary_name": "TBD — need 4 service company names from Francine",
      "is_service_company": true
    }
  ]
}
```

**Note:** The 4 service company names and their Kyriba bank codes are still needed from the finance team. From the call: "Service companies have a specific code. There are four service companies, they have specific names and bank accounts and prefixes."

**Acceptance Criteria:**
- Configuration file maps all 4 service company bank accounts to NetSuite subsidiaries
- System correctly routes transactions to the right entity
- Unknown bank account codes are flagged as exceptions

---

### FR4: Match Transactions to Invoices

**Description:** Match Kyriba bank transactions against NetSuite open vendor bills using a 5-tier strategy.

**Matching Strategy (revised based on data analysis):**

**Tier 1 — Invoice Reference from Bank Narrative (BEST CASE)**
- Parse Kyriba `description` field for vendor invoice numbers
- SEPA narratives contain structured data: `/NAME/`, `/REMI/`, `/EREF/` tags
- Some contain explicit invoice refs (e.g., `RE.NR. 2026-3346-L04013`)
- Match extracted refs against NetSuite `T.otherrefnum` (vendor's invoice number)
- Confidence: **0.95**
- Note: Will NOT work for all transactions — many narratives lack invoice refs

**Tier 2 — Amount + Vendor Name + Date (PRIMARY)**
- Match transaction amount against bill amount (±€0.05 tolerance)
- Extract vendor name from Kyriba description (`/NAME/` tag) → match against `E.companyname`
- Date proximity: Kyriba value date within ±5 business days of bill due date
- Confidence: **0.85** if all three match

**Tier 3 — Amount + Date Only (FALLBACK)**
- When vendor name can't be extracted from description
- Same amount and date proximity rules
- Confidence: **0.60**

**Tier 4 — Combination Match (MULTI-INVOICE)**
- One bank transaction covers multiple bills from same vendor
- Find subset of bills whose sum equals transaction amount (±€0.05)
- Same vendor constraint required
- Confidence: **0.75** if vendor matches

**Tier 5 — Manual Review**
- Everything that doesn't match above tiers
- Presented in dashboard for Francine to manually match

**Match Statuses:**
| Status | Description |
|--------|-------------|
| `MATCHED` | Single invoice matched with high confidence (Tier 1, 2, or 3) |
| `MULTI_MATCHED` | Multiple invoices sum to bank transaction amount (Tier 4) |
| `PARTIAL_MATCH` | Possible match, needs human review (low confidence or ambiguous) |
| `UNMATCHED_TXN` | Bank transaction with no corresponding invoice |
| `UNMATCHED_BILL` | Open invoice with no corresponding bank transaction |

**Acceptance Criteria:**
- Bank narrative parsing extracts invoice refs from SEPA format
- Vendor name extraction works for `/NAME/` tagged narratives
- Amount matching handles exact matches and multi-invoice sums
- All transactions are classified into one of the 5 statuses
- Match results include confidence scores (0.0 to 1.0)

---

### FR5: Handle One-to-Many Matching

**Description:** A single bank transaction may cover multiple invoices from the same vendor.

**Logic:**
- If a bank debit of €5,000 exists and the same vendor has 3 open bills (€2,000 + €1,500 + €1,500 = €5,000), the system matches all 3 bills to the single transaction
- Uses combinatorial matching: find subset of invoices whose sum equals the transaction amount
- Prioritize: fewest invoices that sum to the amount (simplest explanation)

**Constraints:**
- Maximum combination size: 10 invoices per transaction (performance guard)
- Tolerance: ±€0.05 for rounding differences
- Same vendor required for multi-invoice matching

**Acceptance Criteria:**
- System correctly identifies one-to-many matches
- Combination search is performant (sub-second for typical volumes)
- Results clearly show which invoices compose the match

---

### FR6: Generate Reconciliation Report for Human Review

**Description:** Present match results in a dashboard for Francine to review before posting.

**Dashboard Views:**

**Summary View:**
- Total transactions fetched from Kyriba
- Total open bills fetched from NetSuite
- Matched count and value
- Unmatched count and value
- Exception count

**Detail View (per entity):**
- List of matched pairs with confidence indicator
- Unmatched transactions (bank side)
- Unmatched bills (NetSuite side)
- Ability to manually match/unmatch

**Actions Available:**
- ✅ Approve match → queues for posting to NetSuite
- ❌ Reject match → returns to unmatched pool
- 🔗 Manual match → user selects transaction + invoice(s) to pair
- 📤 Post approved → sends all approved matches to NetSuite

**Acceptance Criteria:**
- Dashboard loads within 5 seconds
- Francine can review and approve/reject individual matches
- Bulk approve option for high-confidence matches
- Clear visual distinction between confidence levels

---

### FR7: Post Approved Matches to NetSuite

**Description:** Create vendor payment records in NetSuite for approved matches.

**API Endpoint:** `POST /services/rest/record/v1/vendorPayment`

**Payment Record Structure (corrected from deep dive):**
```json
{
  "entity": {"id": "<vendor_internal_id>"},
  "trandate": "<kyriba_value_date_YYYY-MM-DD>",
  "account": {"id": "<bank_gl_account_id>"},
  "subsidiary": {"id": "<service_company_subsidiary_id>"},
  "currency": {"id": "<currency_internal_id>"},
  "tranid": "AUTORECON-20260313-001",
  "memo": "Auto-reconciled | Run #42 | REF: INTCHIB00131",
  "apply": {
    "items": [
      {"doc": "<bill_internal_id>", "apply": true, "amount": 2000.00},
      {"doc": "<bill_internal_id_2>", "apply": true, "amount": 1500.00}
    ]
  }
}
```

**IMPORTANT notes from deep dive:**
- `apply.items[].doc` format needs sandbox verification — may be `"doc": "5678"` (flat) or `"doc": {"id": "5678"}` (nested)
- Response is **HTTP 204 No Content** with `Location` header containing new payment ID
- `tranid` = check number field (used for tracking: `AUTORECON-{date}-{seq}`)
- `subsidiary` is REQUIRED in OneWorld accounts (AGP uses multiple subsidiaries)
- `account` is REQUIRED — the bank GL account the payment is drawn from

**Idempotency (3-layer protection):**
1. Check bill status first: `WHERE T.status = 'VendBill:A'` — skip already-paid bills
2. Check for existing payments: `WHERE T.tranid LIKE 'AUTORECON-20260313%'` — detect re-runs
3. Local DB tracking: store `{kyriba_txn_id, netsuite_bill_id, netsuite_payment_id}` after each post

**Acceptance Criteria:**
- Payment records are created with correct vendor, amount, date, and subsidiary
- Bills are correctly linked via the `apply` sublist
- One-to-many matches create a single payment applying to multiple bills
- System verifies successful creation (HTTP 204 + Location header)
- Idempotency prevents duplicate payments on re-run
- Failed posts are logged with error details and retryable

---

### FR8: Auto-Assign Fields for Service Companies

**Description:** Automatically populate required NetSuite fields based on service company rules.

**Rules:**
| Field | Auto-Assigned Value | Logic |
|-------|-------------------|-------|
| Project Code | N/A / Empty | Service companies have no projects |
| Cash Flow Classification | "Vendor Payment" | All bill payments use this code |
| Transaction Date | Kyriba transaction date | NOT today's date — actual bank movement date |
| Check Number | Daily batch identifier | Format: `AUTORECON-{YYYYMMDD}-{seq}` for tracking |
| Memo | Auto-reconciliation reference | Links back to reconciliation run ID |

**Special Rules:**
- If entity has multiple projects → select "Not Applicable"
- If transaction is a bill payment → cash flow = "Vendor Payment" (not any other code)

**Acceptance Criteria:**
- All required fields are populated without manual input
- Check number format allows Francine to identify auto-reconciled payments
- Date is always the actual transaction date from Kyriba

---

## 7. Non-Functional Requirements

| Requirement | Specification |
|-------------|---------------|
| **Scheduling** | Daily automated run via APScheduler (configurable time, default 7:00 AM) |
| **Performance** | Process 300 transactions + match against 500 open bills in under 60 seconds |
| **Error Handling** | Retry failed API calls with exponential backoff (max 3 retries) |
| **Audit Trail** | Log every match decision, approval, and NetSuite posting with timestamp and user |
| **Data Storage** | SQLite for pilot; PostgreSQL for production |
| **Idempotency** | Re-running for the same date does not create duplicate payments |
| **Security** | API credentials stored in environment variables (.env), never in code |
| **Availability** | System runs on-demand or scheduled; no 24/7 uptime requirement for Phase 1 |

---

## 8. Data Models

### 8.1 Kyriba Transaction (fetched)
```
kyriba_transactions
├── id                      (PK, auto-increment)
├── kyriba_uuid             (unique, Kyriba UUID)
├── account_code            (string, e.g., "EURVOLK22801" — maps to entity)
├── account_description     (string, e.g., "3120084_Ampyr Solar Deutschland GmbH")
├── transaction_date        (date, from transactionDate)
├── value_date              (date, from valueDate — use for matching)
├── flow_amount             (decimal, unsigned amount)
├── signed_amount           (decimal, signed — negative = outflow)
├── currency                (string, from flowAmount.currency.code, e.g., "EUR")
├── reference               (string, Kyriba payment ref, e.g., "INTCHIB00131")
├── description             (text, full bank narrative — contains vendor/invoice info)
├── origin                  (string, e.g., "PY-HIBSEPA000101-Debit transfer")
├── flow_code               (string, e.g., "-ESCT", "+BAL")
├── flow_description        (string, e.g., "SEPA Credit Transfer")
├── status                  (string, e.g., "Actual")
├── parsed_vendor_name      (string, nullable — extracted from description /NAME/ tag)
├── parsed_invoice_refs     (string, nullable — extracted refs, comma-separated)
├── fetch_date              (datetime, when we pulled it)
└── reconciliation_id       (FK to reconciliation_runs)
```

### 8.2 NetSuite Vendor Bill (fetched)
```
netsuite_bills
├── id                      (PK, auto-increment)
├── netsuite_bill_id        (unique, NetSuite internal ID — T.id)
├── tranid                  (string, NetSuite bill number — T.tranid)
├── otherrefnum             (string, vendor's own invoice number — T.otherrefnum)
├── vendor_id               (integer, NetSuite entity ID — T.entity)
├── vendor_code             (string, vendor code — E.entityid, e.g., "V-00123")
├── vendor_name             (string, vendor company name — E.companyname)
├── subsidiary_id           (integer, NetSuite subsidiary ID — T.subsidiary)
├── subsidiary_name         (string — S.name)
├── amount                  (decimal — T.foreigntotal, in transaction currency)
├── currency                (string — BUILTIN.DF(T.currency), e.g., "EUR")
├── due_date                (date — T.duedate)
├── bill_date               (date — T.trandate)
├── status                  (string, e.g., "VendBill:A" = open)
├── memo                    (string — T.memo)
├── fetch_date              (datetime)
└── reconciliation_id       (FK to reconciliation_runs)
```

### 8.3 Match Result
```
match_results
├── id                  (PK, auto-increment)
├── reconciliation_id   (FK to reconciliation_runs)
├── kyriba_txn_id       (FK to kyriba_transactions)
├── match_status        (enum: MATCHED, MULTI_MATCHED, PARTIAL_MATCH, UNMATCHED_TXN, UNMATCHED_BILL)
├── match_method        (enum: REFERENCE, AMOUNT_VENDOR_DATE, AMOUNT_DATE, COMBINATION, MANUAL)
├── confidence_score    (decimal, 0.0 to 1.0)
├── matched_amount      (decimal)
├── created_at          (datetime)
└── reviewed_by         (string, nullable)
```

### 8.4 Match-Bill Link (for one-to-many)
```
match_bill_links
├── id                  (PK, auto-increment)
├── match_result_id     (FK to match_results)
├── netsuite_bill_id    (FK to netsuite_bills)
└── applied_amount      (decimal)
```

### 8.5 Reconciliation Run
```
reconciliation_runs
├── id                  (PK, auto-increment)
├── run_date            (date)
├── entity_code         (string, bank account code)
├── entity_name         (string)
├── total_transactions  (integer)
├── total_bills         (integer)
├── matched_count       (integer)
├── unmatched_count     (integer)
├── total_matched_value (decimal)
├── status              (enum: RUNNING, REVIEW, APPROVED, POSTED, FAILED)
├── started_at          (datetime)
├── completed_at        (datetime, nullable)
└── posted_at           (datetime, nullable)
```

---

## 9. Matching Algorithm

```
INPUT:
  - List of Kyriba transactions (debits) for a service company
  - List of NetSuite open vendor bills for the same subsidiary

STEP 1: Parse Bank Narratives
  FOR each Kyriba transaction:
    Parse `description` field for SEPA tags:
      - /NAME/ → vendor name
      - /REMI/ → remittance info (may contain invoice ref)
      - /EREF/ → end-to-end reference
      - RE.NR. patterns → German invoice references
    Store extracted: vendor_name, invoice_refs[], payment_ref

STEP 2: Invoice Reference Match (Tier 1)
  FOR each Kyriba transaction with extracted invoice_refs:
    Search NetSuite bills WHERE otherrefnum IN (invoice_refs)
    IF exact match found:
      Mark as MATCHED (confidence: 0.95, method: REFERENCE)
      Remove both from unmatched pools

STEP 3: Amount + Vendor + Date Match (Tier 2)
  FOR each remaining unmatched Kyriba transaction:
    IF vendor_name was extracted:
      Search remaining bills WHERE:
        - abs(bill.amount - txn.amount) <= 0.05
        - fuzzy_match(vendor_name, bill.vendor_name) > 0.80
        - abs(txn.value_date - bill.due_date) <= 5 business days
      IF single match found:
        Mark as MATCHED (confidence: 0.85, method: AMOUNT_VENDOR_DATE)
      IF multiple matches:
        Mark as PARTIAL_MATCH (confidence: 0.50) — human review

STEP 4: Amount + Date Match (Tier 3)
  FOR each remaining unmatched Kyriba transaction:
    Search remaining bills WHERE:
      - abs(bill.amount - txn.amount) <= 0.05
      - abs(txn.value_date - bill.due_date) <= 5 business days
    IF single match found:
      Mark as MATCHED (confidence: 0.60, method: AMOUNT_DATE)
    IF multiple matches:
      Mark as PARTIAL_MATCH (confidence: 0.40) — human review

STEP 5: Combination Match (Tier 4)
  FOR each remaining unmatched Kyriba transaction:
    IF vendor_name was extracted:
      Find all bills from same vendor (fuzzy match)
    ELSE:
      Find all bills from same subsidiary
    Search for subset of bills whose sum = txn.amount (±€0.05)
    Constraint: max 10 bills per combination
    IF unique combination found:
      Mark as MULTI_MATCHED (confidence: 0.75, method: COMBINATION)
    IF multiple combinations possible:
      Mark as PARTIAL_MATCH (confidence: 0.40) — human review

STEP 6: Flag Remainders (Tier 5)
  Remaining Kyriba transactions → UNMATCHED_TXN
  Remaining NetSuite bills → UNMATCHED_BILL

OUTPUT:
  - List of match results with confidence scores and match method
  - Ready for human review in dashboard
```

---

## 10. Posting Rules — Service Companies

| Rule | Condition | Action |
|------|-----------|--------|
| Cash Flow | Transaction is a bill payment | Set to "Vendor Payment" |
| Project Code | Entity is a service company | Set to "Not Applicable" / leave empty |
| Transaction Date | Always | Use Kyriba transaction date (NOT today) |
| Check Number | Auto-reconciled payment | Format: `AUTORECON-{YYYYMMDD}-{seq}` |
| Memo | Always | `"Auto-reconciled | Run #{id} | {kyriba_txn_ref}"` |
| Apply to Bills | Matched bills identified | Link via `apply.items[].doc.id` |

---

## 11. Success Criteria

| Metric | Target | Measurement |
|--------|--------|-------------|
| Time saved | Reduce reconciliation from 3 hrs to < 30 min | Francine's daily log |
| Automation rate | 60%+ of service company payments auto-matched | System metrics |
| Accuracy | < 2% false matches (caught in review) | Review rejection rate |
| Coverage | All 4 service companies processed daily | System run logs |
| Uptime | System runs reliably every business day | No missed runs in first month |

From the call: *"I would be satisfied if just 60% of our current workflow were automated."* — Anke Rasi

---

## 12. Risks & Mitigations

| Risk | Impact | Likelihood | Mitigation |
|------|--------|-----------|------------|
| API credentials delayed | Can't connect to production | Medium | Build against sandbox/mock APIs first; test with sample CSVs |
| Kyriba API rate limits undocumented | Throttling during daily runs | Low | Implement exponential backoff; batch requests; run during off-peak |
| Kyriba reference ≠ invoice number | Tier 1 only works when invoice ref is in bank narrative | **Confirmed** | Primary matching via Tier 2 (amount+vendor+date); Tier 1 is opportunistic bonus |
| No vendor field in Kyriba cash flows | Must parse vendor from description | **Confirmed** | Parse SEPA `/NAME/` tags; fall back to amount-only matching |
| Entity names differ between systems | Kyriba uses prefix codes, NetSuite uses full legal names | **Confirmed** | Maintain manual entity mapping config file |
| One-to-many matching combinatorial explosion | Slow performance | Low | Cap at 10 invoices per combination; same-vendor constraint |
| NetSuite posting fails silently | Payments not recorded | Medium | Verify response codes; query back to confirm payment created |
| FX differences between systems | Amount mismatches | Medium (Phase 2) | Phase 1 limited to EUR service companies; FX handling in Phase 2 |
| Duplicate payments on re-run | Financial errors | High impact | Idempotency checks: skip if payment already exists for same txn+bills |

---

## 13. Phase 2 Preview (Future)

| Feature | Description |
|---------|-------------|
| Project companies | Add project code auto-assignment logic based on vendor-contract mapping |
| FX handling | Currency conversion matching when Kyriba and NetSuite amounts differ |
| AI-assisted matching | Use LLM to parse complex bank narratives and suggest matches |
| Full 200+ SPV coverage | Scale from 4 service companies to all entities |
| Intercompany transfers | Match transfers between two SPV entities |
| Partial payments | Handle invoices paid across multiple bank transactions |
| Historical trend dashboard | Track reconciliation metrics over time |
| Email notifications | Alert Francine when daily reconciliation is ready for review |

---

## Appendix A: API Reference Summary

### Kyriba API
| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/gateway/oauth/token` | POST | OAuth 2.0 authentication |
| `/gateway/api/v1/accounts/` | GET | Bank account master data |
| `/gateway/api/v1/cash-flows/` | GET | Bank transactions (debits/credits) |
| `/gateway/api/v1/bank-statement-balances/` | GET | EOD balances |
| `/gateway/api/v1/payments/` | GET | Payment records |
| `/gateway/api/v1/companies/` | GET | Legal entities |

### NetSuite API
| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/services/rest/query/v1/suiteql` | POST | Bulk data queries (transactions, bills) |
| `/services/rest/record/v1/vendorBill` | GET | Vendor bill details |
| `/services/rest/record/v1/vendorPayment` | POST | Create vendor payment |
| `/services/rest/record/v1/subsidiary` | GET | Subsidiary list (SPV mapping) |

### Authentication
| System | Method | Details |
|--------|--------|---------|
| Kyriba | OAuth 2.0 Client Credentials | `client_id` + `client_secret` → Bearer token |
| NetSuite | Token-Based Auth (OAuth 1.0) | Consumer Key/Secret + Token ID/Secret, HMAC-SHA256 |
