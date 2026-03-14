# Kyriba API — What We Need

**Date:** March 14, 2026
**Source:** developer.kyriba.com, Airbyte connector source code, raw data analysis

---

## Full Kyriba API Catalog (~25 APIs)

Kyriba offers the following APIs on their developer portal (developer.kyriba.com/apiCatalog/). Out of these, we only need **3** for the bank reconciliation project.

| # | API Product | Description | Need for Phase 1? |
|---|---|---|---|
| | **Authentication** | | |
| 1 | **GetToken** | OAuth 2.0 token generation | **YES — Required** |
| | **Banking & Accounts** | | |
| 2 | Banks | Bank institution master data | No |
| 3 | Bank Groups | Grouping of banks | No |
| 4 | Bank Branches | Bank branch data | No |
| 5 | **Bank Accounts** | Bank account master data (codes, IBANs, owning company) | **YES — Needed** |
| 6 | Bank Account Groups | Grouping of bank accounts | No |
| 7 | Bank Statement Balances | EOD opening/closing balances per statement | No |
| | **Cash & Liquidity** | | |
| 8 | Cash Balances | Computed balances based on cash flows | No |
| 9 | **Cash Flows** | Individual cash flow transactions (debits/credits) | **YES — Primary data source** |
| 10 | Cash Flow Codes | Business categories of cash movements (e.g., SEPA Credit Transfer) | No — flow code already embedded in cash flow records |
| 11 | Budget Codes | Budget categories for cash position worksheets | No |
| | **Data & Integration** | | |
| 12 | Data | General data import/export | No |
| 13 | Data Permissions | Data access permissions | No |
| 14 | Data Permission Profiles | Permission profile management | No |
| | **Organization** | | |
| 15 | Companies | Legal entity master data | No — covered by Bank Accounts → company.code |
| 16 | Company Groups | Grouping of companies | No |
| | **Counterparties** | | |
| 17 | Third Parties | Counterparty/vendor management | No |
| | **Process Automation** | | |
| 18 | Process Templates | Launch and monitor process template execution | No |
| | **Transfers & Payments** | | |
| 19 | Transfers Status | Payment/transfer execution status monitoring | No |
| | **Supply Chain Finance** | | |
| 20 | SCF Documents | Supply Chain Finance documents (POs, Invoices) | No |
| | **Risk Management** | | |
| 21 | Hedge Dedesignations | Hedge accounting dedesignation management | No |
| | **User & Access Management** | | |
| 22 | Users | User management | No |
| 23 | User Groups | User group management | No |
| 24 | Supplier Users | Supplier portal user management | No |
| 25 | Supplier Service Accesses | Supplier service access control | No |

---

## The 3 APIs We Need

### API 1: GetToken (Authentication)

| | |
|---|---|
| **Endpoint** | `POST {gateway_url}/gateway/oauth/token` |
| **Method** | OAuth 2.0 Client Credentials |
| **Priority** | Must have — every other call requires this |

**Request:**
```
POST /gateway/oauth/token
Content-Type: application/x-www-form-urlencoded

grant_type=client_credentials
&client_id={client_id}
&client_secret={client_secret}
```

**Response:**
```json
{
  "access_token": "eyJhbGciOiJSUzI1NiIs...",
  "token_type": "Bearer",
  "expires_in": 3600
}
```

**Usage:** All subsequent API calls include `Authorization: Bearer {access_token}`. Re-authenticate on 401 response.

---

### API 2: Cash Flows (Bank Transactions) — PRIMARY

| | |
|---|---|
| **Endpoint** | `GET {gateway_url}/api/v1/cash-flows` |
| **Priority** | Must have — this is THE core data source for matching |
| **Frequency** | Daily (fetch previous day's transactions) |

This endpoint provides every bank transaction (debit/credit) across all entities. We filter to the 3 service company bank accounts and match these against NetSuite open vendor bills.

**Query Parameters:**

| Parameter | Value | Notes |
|-----------|-------|-------|
| `dateType` | `UPDATE` | Use update date for incremental sync |
| `startDate` | `YYYY-MM-DD` | Start of date range |
| `endDate` | `YYYY-MM-DD` | End of date range |
| `page.limit` | `1000` | Max records per page |
| `page.offset` | `0` | Pagination offset (increment by page.limit) |
| `sort` | `updateDateTime` | Sort field |
| `filter` | RSQL string | e.g., `updateDateTime=gt='2026-03-13T00:00:00'` |

**Response Structure:**
```json
{
  "results": [
    {
      "uuid": "abc-123-def-456",
      "transactionDate": "2026-03-11",
      "valueDate": "2026-03-11",
      "accountingDate": "2026-03-11",
      "updateDateTime": "2026-03-12T03:02:00",
      "account": {
        "code": "EURABNA06467",
        "uuid": "..."
      },
      "flowCode": {
        "code": "-ESCT",
        "uuid": "..."
      },
      "budgetCode": {
        "code": "...",
        "uuid": "..."
      },
      "status": "Actual",
      "flowAmount": {
        "currency": {"code": "EUR", "uuid": "..."},
        "amount": 45883.00,
        "signedAmount": -45883.00
      },
      "accountAmount": {
        "currency": {"code": "EUR", "uuid": "..."},
        "amount": 45883.00,
        "signedAmount": -45883.00
      },
      "description": "GT025045954567940AE INTTHIB0008; 7 HIBSEPA000101 90.00 Landesoberkasse Baden-Wurttemberg DE DE82600501017469534505 /TRTP/SEPA OVERBOEKING/IBAN/DE82600501017469534505/BIC/SOLADEST600/NAME/Landesoberkasse Baden-Wurttemberg/REMI/2659930041191/EREF/HIBSEPA000101",
      "reference": "INTCHIB00131;",
      "origin": "BK/26 03 120000001",
      "number": 1,
      "glStatus": null,
      "userZones": {
        "userZone1": null,
        "userZone2": null,
        "userZone3": null,
        "userZone4": null,
        "userZone5": null
      },
      "actualMode": "..."
    }
  ],
  "links": [
    {"rel": "next", "href": "/api/v1/cash-flows?page.offset=1000&page.limit=1000&..."}
  ]
}
```

**Fields We Use:**

| Field | Type | How We Use It |
|-------|------|---------------|
| `uuid` | string | Unique transaction ID — stored for idempotency |
| `account.code` | string | **Entity identifier** — maps to NetSuite subsidiary via config |
| `transactionDate` | date | Booking date — used as payment date when posting to NetSuite |
| `valueDate` | date | Effective date — **primary date for matching** (±5 business days of bill due date) |
| `flowAmount.amount` | decimal | Absolute amount — **primary amount for matching** (±€0.05 tolerance) |
| `flowAmount.signedAmount` | decimal | Signed amount — negative = debit/outflow, positive = credit/inflow |
| `flowAmount.currency.code` | string | Currency code (EUR, GBP) — must match bill currency |
| `description` | string | **Bank narrative** — parsed for vendor name (`/NAME/` tag) and invoice refs (`/REMI/`, `RE.NR.`) |
| `reference` | string | Kyriba internal payment ref (e.g., `INTCHIB00131`) — NOT the vendor invoice number |
| `flowCode.code` | string | Transaction type (e.g., `-ESCT` = SEPA Credit Transfer, `-NTRF` = internal transfer) |
| `status` | string | Transaction status — we only process `Actual` |
| `origin` | string | Source: `BK/...` = bank statement, `PY-...` = Kyriba-originated payment |

**Pagination:**
- Offset-based: `page.limit=1000`, `page.offset=0`, then `page.offset=1000`, etc.
- Response includes `links[].rel="next"` with href for next page
- Stop when no `next` link is present

**Incremental Sync:**
- Use `dateType=UPDATE` and `filter=updateDateTime=gt='{last_sync_timestamp}'`
- Checkpoint `updateDateTime` of last processed record

---

### API 3: Bank Accounts (Entity Mapping) — SUPPORTING

| | |
|---|---|
| **Endpoint** | `GET {gateway_url}/api/v1/accounts` |
| **Priority** | Should have — helps build/validate entity mapping config |
| **Frequency** | One-time or weekly cache (reference data, rarely changes) |

Maps bank account codes to owning legal entities. Used to verify our static entity mapping config.

**Fields We Use:**

| Field | Type | How We Use It |
|-------|------|---------------|
| `code` | string | Account code — matches `account.code` on cash flow records |
| `company.code` | string | Owning legal entity code — maps to NetSuite subsidiary |
| `company.uuid` | string | Entity UUID |
| `ibanCode` | string | IBAN — could be used for vendor matching as fallback |

**Entity Identification Flow:**
```
Cash Flow record
  → account.code = "EURABNA06467"
  → Bank Accounts lookup
  → company.code = "ASE_HOLDINGS_1"
  → Static config maps to NetSuite subsidiary "ASE Holdings 1 B.V."
```

**Note:** Since entity names differ between Kyriba and NetSuite (e.g., `3110000_ASE Holdings 1` vs `ASE Holdings 1 B.V.`), we maintain a manual mapping config file regardless. This endpoint helps us discover and verify those mappings.

---

## What We Need From Dinvya

Three values to connect to the Kyriba sandbox:

| Item | Example | Notes |
|------|---------|-------|
| **Gateway URL** | `https://agp.kyriba.com` | Customer-specific domain |
| **Client ID** | `abc123...` | OAuth 2.0 credential |
| **Client Secret** | `xyz789...` | OAuth 2.0 credential |

Access required to only 2 API endpoints (read-only):
- `GET /api/v1/cash-flows` — daily bank transactions
- `GET /api/v1/accounts` — bank account reference data

---

## Known Limitations

| Limitation | Impact | Our Workaround |
|-----------|--------|----------------|
| **No counterparty/vendor field** on cash flows | Can't directly identify who was paid | Parse `description` field for `/NAME/` SEPA tags |
| **No company field** on cash flows | Can't directly identify which entity | Join through `account.code` → Bank Accounts → `company.code` |
| **`reference` ≠ invoice number** | Kyriba refs are internal IDs like `INTCHIB00131` | Match via amount+vendor+date (Tier 2), not reference (Tier 1) |
| **No direct account filter** on cash flows | Can't request only service company transactions | Fetch all, filter client-side by `account.code` |
| **Rate limits undocumented** | Risk of throttling | Exponential backoff on HTTP 429 |
| **API described as "unreliable"** (per Airbyte) | Timeouts on large date ranges | Use small date ranges (1 day), retry logic |
| **Max 1000 records per page** | Must paginate | Follow `links[].rel="next"` |

---

## Description Field Parsing (Critical for Matching)

The `description` field contains raw SEPA bank narratives. This is our primary source for vendor identification since no dedicated vendor field exists.

**Example narrative:**
```
GT025045954567940AE INTTHIB0008; 7 HIBSEPA000101 90.00
Landesoberkasse Baden-Wurttemberg DE DE82600501017469534505
ABNANL2A SOLADEST600 2659930041191
/TRTP/SEPA OVERBOEKING/IBAN/DE82600501017469534505
/BIC/SOLADEST600/NAME/Landesoberkasse Baden-Wurttemberg
/REMI/2659930041191/EREF/HIBSEPA000101
```

**Extractable data:**

| SEPA Tag | Contains | Matching Use |
|----------|----------|-------------|
| `/NAME/` | Vendor/payee name | Fuzzy match against NetSuite `vendor.companyname` |
| `/IBAN/` | Counterparty IBAN | Secondary vendor identification |
| `/REMI/` | Remittance info (may contain invoice ref) | Tier 1 reference matching |
| `/EREF/` | End-to-end reference | Cross-reference with Kyriba payment ID |
| `RE.NR.` | German invoice reference pattern | Tier 1 reference matching |

**Not all narratives are structured.** Some contain free-text only. The narrative parser must handle both structured (SEPA tagged) and unstructured formats gracefully.
