# Kyriba API Analysis — Deep Dive Results

**Date:** March 13, 2026
**Source:** Airbyte connector source code, developer.kyriba.com, raw data analysis

---

## Authentication

- **Method:** OAuth 2.0 Client Credentials
- **Token Endpoint:** `POST {gateway_url}/gateway/oauth/token`
- **Credentials:** `client_id` + `client_secret`
- **Token Usage:** `Authorization: Bearer <access_token>`
- **Auto-refresh:** Re-authenticate on 401 response

---

## Endpoint 1: Cash Flows (Bank Transactions)

**Endpoint:** `GET {gateway_url}/api/v1/cash-flows`

### Query Parameters
| Parameter | Value | Notes |
|-----------|-------|-------|
| `dateType` | `UPDATE` | Use update date for incremental sync |
| `startDate` | `YYYY-MM-DD` | Start of date range |
| `endDate` | `YYYY-MM-DD` | End of date range |
| `page.limit` | `1000` | Max records per page |
| `page.offset` | `0` | Pagination offset |
| `sort` | `updateDateTime` | Sort field |
| `filter` | RSQL string | e.g. `updateDateTime=gt='2024-01-01T00:00:00'` |

### Response Structure
```json
{
  "results": [
    {
      "uuid": "abc-123",
      "transactionDate": "2026-03-11",
      "valueDate": "2026-03-11",
      "accountingDate": "2026-03-11",
      "updateDateTime": "2026-03-12T03:02:00",
      "account": {"code": "EURABNA06467", "uuid": "..."},
      "flowCode": {"code": "-ESCT", "uuid": "..."},
      "budgetCode": {"code": "...", "uuid": "..."},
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
      "description": "GB025001933846270AE INTCHIB0013...",
      "reference": "INTCHIB00131;",
      "origin": "BK/26 03 120000001",
      "number": 1,
      "glStatus": null,
      "userZones": {"userZone1": null, ..., "userZone5": null},
      "actualMode": "..."
    }
  ],
  "links": [
    {"rel": "next", "href": "/api/v1/cash-flows?page.offset=1000&page.limit=1000&..."}
  ]
}
```

### Complete Field List
| Field | Type | Matching Use |
|-------|------|-------------|
| `uuid` | string | Unique transaction ID |
| `transactionDate` | date | Booking date |
| `valueDate` | date | Value/effective date — **use for matching** |
| `accountingDate` | date | Accounting date |
| `updateDateTime` | datetime | Last update — cursor for incremental sync |
| `account.code` | string | **Bank account code — entity identifier** |
| `account.uuid` | string | Bank account UUID |
| `flowCode.code` | string | Flow type (e.g., `-ESCT`, `+BAL`, `-NTRF`) |
| `budgetCode.code` | string | Budget classification |
| `status` | string | `Actual`, etc. |
| `flowAmount.currency.code` | string | Currency (EUR, GBP) |
| `flowAmount.amount` | decimal | Absolute amount |
| `flowAmount.signedAmount` | decimal | **Signed amount — negative=debit, positive=credit** |
| `accountAmount.*` | same | Amount in account currency |
| `description` | string | **Bank narrative — contains vendor names, IBANs, invoice refs** |
| `reference` | string | **Kyriba payment reference** (NOT vendor invoice number) |
| `origin` | string | Source identifier (BK=bank statement, PY=Kyriba payment) |
| `number` | integer | Transaction sequence number |
| `glStatus` | string | GL posting status |
| `userZones.userZone1-5` | string | Custom fields (configurable per tenant) |

### Pagination
- Offset-based: `page.limit=1000` + `page.offset=N`
- Response includes `links[].rel="next"` with href containing next offset
- Parse offset from next link URL

### Incremental Sync
- Cursor: `updateDateTime`
- Filter: `filter=updateDateTime=gt='{last_sync}'`
- Date type: `dateType=UPDATE`
- Checkpoint every 100 records

---

## Endpoint 2: Accounts (Bank Account Master Data)

**Endpoint:** `GET {gateway_url}/api/v1/accounts`

### Key Fields
| Field | Type | Use |
|-------|------|-----|
| `uuid` | string | Primary key |
| `code` | string | **Account code — matches cash flow `account.code`** |
| `ibanCode` | string | IBAN |
| `banCode` | string | Bank account number |
| `internalAccountCode` | string | Internal reference |
| `statementIdentifier` | string | Statement ID |
| `company.code` | string | **Owning legal entity code** |
| `company.uuid` | string | Entity UUID |
| `bank.code` | string | Bank institution code |
| `branch.code` | string | Branch code |
| `accountCategory1-10` | ReferenceModel | Up to 10 category levels |

### Entity Identification Flow
```
Cash Flow record
  → account.code = "EURABNA06467"
  → Accounts endpoint lookup
  → company.code = "ASE_HOLDINGS_1"
  → Maps to NetSuite subsidiary "ASE Holdings 1 B.V."
```

---

## Endpoint 3: Bank Statement Balances

**Endpoint:** `GET {gateway_url}/api/v1/bank-statement-balances`
- Sub-stream pattern: iterate per account UUID
- One day at a time per account
- Returns opening/closing balances per statement

---

## Limitations Confirmed

| Limitation | Detail | Workaround |
|-----------|--------|------------|
| **No counterparty field** | Cash flows have no dedicated vendor/payee field | Parse `description` for vendor names |
| **No company on cash flows** | Entity requires join through `account` → accounts | Cache accounts lookup table |
| **No direct account filter** | Must filter client-side or test RSQL `account.code==` | Fetch all, filter by account.code |
| **API described as "unreliable"** | Airbyte uses single-day slices defensively | Use small date ranges, retry logic |
| **Rate limits undocumented** | No public numbers | Implement exponential backoff for 429 |
| **Max 1000 per page** | Practical safe maximum | Paginate with offset |
| **Max 31 days per balance request** | Hard limit on balance endpoints | Split into 31-day chunks |

---

## Raw Data Validation (from Cash flow 260312.xlsx)

Mapped Kyriba export columns to API fields:

| CSV Column | API Field | Confirmed |
|-----------|-----------|-----------|
| `Account` | `account.code` | YES — `EURABNA06467` format |
| `Flow` | `flowCode.code` | YES — `-ESCT`, `+BAL`, `-NTRF` |
| `Transaction date` | `transactionDate` | YES |
| `Account description` | Derived from accounts endpoint | YES — `3110000_ASE Holdings 1` |
| `Value date` | `valueDate` | YES |
| `Flow cur.` | `flowAmount.currency.code` | YES — `EUR`, `GBP` |
| `Flow amount` | `flowAmount.amount` | YES |
| `Acct cur.` | `accountAmount.currency.code` | YES |
| `Description` | `description` | YES — long bank narrative |
| `Account amount` | `accountAmount.amount` | YES |
| `Flow status` | `status` | YES — `Actual` |
| `Budget code` | `budgetCode.code` | YES |
| `Reference` | `reference` | YES — `INTCHIB00131;` |
| `Number` | `number` | YES |
| `Fee amount` | Not in schema | May be custom |
| `Origin` | `origin` | YES — `BK/...` or `PY-...` |
| `GL status` | `glStatus` | YES |
| `Flow description` | Derived from flowCode | YES |
| `Budget description` | Derived from budgetCode | YES |
| `User zone 2-5` | `userZones.userZone2-5` | YES |

**All critical fields confirmed available via API.**

---

## Critical Finding: Matching Strategy Impact

The `reference` field in Kyriba contains **Kyriba-generated payment references** (e.g., `INTCHIB00131`, `HIBSEPA000101`), NOT vendor invoice numbers.

The `description` field contains the full bank narrative which MAY contain:
- Vendor names (e.g., "Landesoberkasse Baden-Wurttemberg")
- IBANs
- Sometimes invoice references (e.g., "RE.NR. 2026-3346-L04013")
- Kyriba payment IDs (e.g., "HIBSEPA000101")

**Implication:** Tier 1 matching (direct reference number match) requires parsing the `description` field for embedded invoice numbers, which is unreliable. **Tier 2 (amount + vendor + date) should be the primary matching strategy.**
