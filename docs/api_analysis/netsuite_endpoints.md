# NetSuite API Analysis — Deep Dive Results

**Date:** March 13, 2026
**Source:** Oracle docs, REST API Browser, community guides, raw data analysis

---

## Authentication

### Token-Based Authentication (TBA) — OAuth 1.0 (Recommended for Phase 1)
- **Signature method:** HMAC-SHA256
- **Required credentials:**
  - Consumer Key + Consumer Secret (from Integration Record)
  - Token ID + Token Secret (from user token)
  - Account ID (NetSuite account identifier)
- **Header format:**
```
Authorization: OAuth realm="<accountId>",
  oauth_consumer_key="<consumerKey>",
  oauth_token="<tokenId>",
  oauth_nonce="<randomNonce>",
  oauth_timestamp="<unixTimestamp>",
  oauth_signature_method="HMAC-SHA256",
  oauth_version="1.0",
  oauth_signature="<calculatedSignature>"
```
- **Python library:** `requests_oauthlib` with `OAuth1` class

### Base URL
```
https://<accountID>.suitetalk.api.netsuite.com/services/rest
```

---

## Endpoint 1: SuiteQL — Open Vendor Bills (FR2)

**Endpoint:** `POST /services/rest/query/v1/suiteql?limit=1000&offset=0`
**Required Header:** `Prefer: transient`

### Query for Open Vendor Bills
```sql
SELECT
    T.id,
    T.tranid,
    T.trandate,
    T.type,
    T.status,
    T.entity,
    T.foreigntotal,
    T.memo,
    T.subsidiary,
    T.currency,
    T.duedate,
    T.externalid,
    E.entityid AS vendorId,
    E.altname AS vendorName,
    S.name AS subsidiaryName
FROM Transaction T
JOIN Entity E ON T.entity = E.id
JOIN Subsidiary S ON T.subsidiary = S.id
WHERE T.type = 'VendBill'
  AND T.status = 'VendBill:A'
  AND T.subsidiary IN (5, 12, 18, 22)
ORDER BY T.trandate DESC
```

### Field Notes
| SuiteQL Field | Type | Notes |
|--------------|------|-------|
| `T.id` | integer | NetSuite internal ID — primary key |
| `T.tranid` | string | **Transaction number / bill reference** (e.g., "07 9082 1101 2551") |
| `T.trandate` | date | Transaction/bill date |
| `T.type` | string | `VendBill` for vendor bills |
| `T.status` | string | **`VendBill:A` = Open, `VendBill:B` = Paid In Full** |
| `T.entity` | integer | Vendor internal ID (FK to Entity) |
| `T.foreigntotal` | decimal | Amount in transaction currency |
| `T.memo` | string | Memo/description field |
| `T.subsidiary` | integer | Subsidiary ID (FK to Subsidiary) |
| `T.currency` | integer | Currency ID (FK to Currency) |
| `T.duedate` | date | Payment due date |
| `T.externalid` | string | External ID (if set) |
| `E.entityid` | string | Vendor entity ID / code |
| `E.altname` | string | **Vendor display name** |
| `S.name` | string | **Subsidiary name** |

### Vendor Bill Status Values
| Status Code | Display Name |
|------------|-------------|
| `VendBill:A` | Open |
| `VendBill:B` | Paid In Full |
| `VendBill:C` | Cancelled |
| `VendBill:D` | Pending Approval |

### Pagination
- `limit=1000` and `offset=0` as URL parameters
- Response includes: `count`, `hasMore` (boolean), `totalResults`, `offset`
- Max 100,000 records per query result set
- Iterate: `offset=0`, `offset=1000`, `offset=2000`, ...

---

## Endpoint 2: Subsidiaries (Entity Mapping)

**Endpoint:** `GET /services/rest/record/v1/subsidiary?limit=100`

Or via SuiteQL:
```sql
SELECT id, name, legalname, currency, country
FROM Subsidiary
ORDER BY name
```

### Use for Entity Mapping
Maps NetSuite subsidiary names to Kyriba bank account codes:
```
NetSuite: "ASE Holdings 1 B.V." (subsidiary_id: 5)
Kyriba: "3110000_ASE Holdings 1" (account code: EURABNA06467)
```

---

## Endpoint 3: Create Vendor Payment (FR7)

**Endpoint:** `POST /services/rest/record/v1/vendorPayment`

### Request Body
```json
{
  "entity": {"id": "220"},
  "tranDate": "2026-03-11",
  "account": {"id": "55"},
  "memo": "Auto-reconciled | Run #42 | INTCHIB00131",
  "apply": {
    "items": [
      {
        "doc": {"id": "12345"},
        "apply": true,
        "amount": 2000.00
      },
      {
        "doc": {"id": "12346"},
        "apply": true,
        "amount": 1500.00
      }
    ]
  }
}
```

### Required Fields
| Field | Required | Notes |
|-------|----------|-------|
| `entity` | YES | Vendor reference (`{"id": "<vendor_id>"}`) |
| `tranDate` | YES | Transaction date — use Kyriba value date |
| `account` | YES | Bank account reference (GL account for payment) |
| `apply.items` | YES | Bills to apply payment against |
| `apply.items[].doc` | YES | Bill reference (`{"id": "<bill_id>"}`) |
| `apply.items[].apply` | YES | Must be `true` |
| `apply.items[].amount` | YES | Amount to apply to this bill |

### Optional Fields
| Field | API Name | Notes |
|-------|----------|-------|
| Memo | `memo` | Free text |
| Check Number | `tranid` | **The `tranid` field on a payment IS the check number** |
| Currency | `currency` | Reference (`{"id": "<currency_id>"}`) |
| Department | `department` | Reference |
| Class | `class` | Reference — may map to cash flow classification |
| Custom Segment | `cseg_*` | Custom segments for project codes etc. |

### Response
- **Success:** HTTP 204 No Content with `Location` header containing the new record URL
- **Extract new ID:** Parse from Location header: `/services/rest/record/v1/vendorPayment/{newId}`
- **Error:** HTTP 4xx with JSON error body

### Multi-Bill Payment
YES — a single vendor payment can apply to multiple bills in one request via the `apply.items` array. Each item specifies `doc.id` (bill), `amount`, and `apply: true`.

---

## Endpoint 4: Verify Payment (Idempotency Check)

### Check if Bill Already Paid
```sql
SELECT
    TL.id,
    TL.transaction,
    T.type,
    T.trandate,
    T.status,
    T.foreigntotal
FROM TransactionLine TL
JOIN Transaction T ON TL.transaction = T.id
WHERE TL.appliedtotransaction = <bill_id>
  AND T.type = 'VendPymt'
```

If this returns results, the bill has already been paid — skip to prevent duplicates.

### Alternative: Check Bill Status
```sql
SELECT T.id, T.tranid, T.status
FROM Transaction T
WHERE T.id = <bill_id>
  AND T.type = 'VendBill'
```
If `T.status = 'VendBill:B'` (Paid In Full), skip.

---

## FR8: Auto-Assign Fields

### Cash Flow Classification
- NetSuite uses **"Class"** or custom segments for cash flow classification
- Field name on payment: `class` (reference) or custom segment `cseg_cashflow`
- The exact field depends on how AGP has configured their NetSuite instance
- **Need to confirm with Francine/Dinvya:** What field name stores the cash flow code?

### Project Code
- Typically a custom segment or the `class`/`department` field
- For service companies: set to empty/null or "Not Applicable"
- **Need to confirm:** What is the API field name for project code in their NetSuite?

### Transaction Date
- Field: `tranDate` — set to Kyriba `valueDate`

### Check Number
- Field: `tranid` on vendor payment record
- Format: `AUTORECON-{YYYYMMDD}-{seq}`

### Memo
- Field: `memo`
- Format: `"Auto-reconciled | Run #{id} | {kyriba_reference}"`

---

## Raw Data Validation (from MIS 2603 H1.xlsx)

### MIS Fields → SuiteQL Mapping
| MIS Column | SuiteQL Field | Confirmed |
|-----------|--------------|-----------|
| `Subsidiary` | `S.name` (Subsidiary.name) | YES |
| `Vendor` | `E.altname` (Entity.altname) | YES |
| `Invoice Number` | `T.tranid` (Transaction.tranid) | YES |
| `Memo` | `T.memo` | YES |
| `Due Date` | `T.duedate` | YES |
| `Amount Due (Trans Curr)` | `T.foreigntotal` or remaining amount | PARTIAL — may need `amountremaining` |
| `Trans Currency` | Via Currency lookup | YES |
| `Amount Due (EUR)` | Calculated from exchange rate | DERIVED |
| `Invoice Status` | `T.status` decoded | YES |
| `Bill Date` | `T.trandate` | YES |
| `Country` | From Subsidiary or Address | DERIVED |
| `Expense type` | Custom field or class | NEED TO CONFIRM |
| `Source of funds` | Custom field | NEED TO CONFIRM |

### Entity Cross-Reference (Kyriba → NetSuite)

| Kyriba Account Code | Kyriba Description | NetSuite Subsidiary | Match Quality |
|---------------------|-------------------|---------------------|--------------|
| `EURABNA06467` | `3110000_ASE Holdings 1` | `ASE Holdings 1 B.V.` | Fuzzy — prefix + "B.V." |
| `EURABNA32467` | `3110014_Solarpark Schimmert` | `Solarpark Schimmert B.V.` | Fuzzy — prefix + "B.V." |
| `EURABNA82885` | `3110003_ASE NL Holdings` | `ASE NL Holdings B.V.` | Fuzzy — prefix + "B.V." |
| `EURNORD18706` | `3120070_ASE Bürger-Solarstrom I (...)` | `ASE Bürger-Solarstrom I GmbH` | Fuzzy — prefix + suffix |
| `EURNORD18979` | `3120060_NaGa Solarpark Gorgast GmbH` | `NaGa Solarpark Gorgast GmbH` | Exact after prefix strip |
| `EURNORD19043` | `3120058_NSpark Gorgast-Bahn GmbH` | `NaGa Solarpark Gorgast-Bahn GmbH` | Fuzzy — abbreviated |
| `EURNORD19183` | `3120056_N Solarpark Manschnow GmbH (...)` | `NaGa Solarpark Manschnow GmbH` | Fuzzy — abbreviated |
| `EURNORD31881` | `3120081_Photovoltaik-Solarpark...` | Not in MIS sample | N/A |
| `EURRABO33702` | `3110064_Energiecooperatie Groensebos UA` | `Energiecoöperatie Groensebos U.A.` | Fuzzy — diacritics |
| `EURRABO40557` | `3110034_ASE Com Solar I BV` | `ASE Community Solar I B.V.` | Fuzzy — abbreviated |
| `EURRABO63205` | `3110020_Solarpark Venray I` | `Solarpark Venray I B.V.` | Fuzzy — prefix + "B.V." |
| `EURVOLK22801` | `3120084_Ampyr Solar Deutschland GmbH` | `Ampyr Solar Deutschland GmbH` | Exact after prefix strip |
| `EURVOLK47003` | `3120073_ASE EEE III GmbH` | `ASE Europäische Erneuerbare Energien III GmbH` | Fuzzy — heavily abbreviated |
| `GBPNATW15782` | `3000022_Northwold Solar Farm` | `Northwold Solar Farm Limited` | Fuzzy — prefix + "Limited" |
| `GBPNATW55230` | `3000055_ASE UK Community Solar II Limited` | `ASE UK Community Solar II Limited` | Exact after prefix strip |
| `GBPNATW67742` | `3000002_ASE UK Holdings` | `ASE UK Holdings Limited` | Fuzzy — prefix + "Limited" |
| `GBPNATW74676` | `3000013_ASE-EA Solar` | `ASE-EA Solar Limited` | Fuzzy — prefix + "Limited" |
| `GBPNORD63241` | `3000031_Northwold Solar Farm PC Proceeds` | `Northwold Solar Farm Limited` | Different entity? |

**Conclusion:** Entity mapping MUST be a manually curated configuration file. Fuzzy matching alone is unreliable due to abbreviations, diacritics, and legal suffix variations.

---

---

## Critical Corrections from Deep Dive (March 13 update)

### SuiteQL Query Corrections
The initial query needs these fixes:

1. **Add `T.otherrefnum`** — This is the **vendor's own invoice number** (e.g., what Telekom prints on their bill). This is different from `T.tranid` (NetSuite's internal bill number). `otherrefnum` is most likely what appears in bank narratives and is critical for matching.

2. **Add `TL.mainline = 'T'` filter** — Without this, every GL distribution line is returned as a separate row, causing duplicates. `mainline = 'T'` returns only the header summary line.

3. **Use `BUILTIN.DF(T.currency)` for currency** — `T.currency` returns an integer ID (e.g., `1`), not the code (`EUR`). Use the display function to get readable values.

4. **Use `E.companyname` for vendor name** — or `BUILTIN.DF(T.entity)` for the display name. `E.entityid` is the vendor code (e.g., `V-00123`).

### Corrected Query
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
  AND T.subsidiary IN (5, 12, 18, 22)
  AND TL.mainline = 'T'
ORDER BY T.trandate DESC
```

### Vendor Bill Status Values (Confirmed)
| Status Code | Meaning |
|------------|---------|
| `VendBill:A` | Open (Pending Payment) |
| `VendBill:B` | Paid In Full |
| `VendBill:D` | Cancelled / Voided |
| `VendBill:E` | Pending Approval |
| `VendBill:F` | Rejected |

Note: No separate "partially paid" status. A bill is `VendBill:A` until fully paid. Detect partial payments by comparing `T.foreigntotal` vs amounts already applied.

### Vendor Payment Creation — Corrections
- Response is **HTTP 204 No Content** with `Location` header (not 201)
- Extract new payment ID from Location header: `/services/rest/record/v1/vendorPayment/{newId}`
- `tranid` field = check number (this is confirmed)
- `apply.items[].doc` format needs sandbox verification — may be flat `"doc": "5678"` instead of `"doc": {"id": "5678"}`

### Idempotency Strategy (3 layers)
1. **Check bill status first:** `WHERE T.status = 'VendBill:A'` — skip already-paid bills
2. **Check for existing AUTORECON payments:** `WHERE T.tranid LIKE 'AUTORECON-20260313%'`
3. **Local DB tracking:** Store `{kyriba_txn_id, netsuite_bill_id, netsuite_payment_id}` after each post

### Custom Fields Access
- Custom body fields: `custbody_fieldname`
- Custom column fields: `custcol_fieldname`
- Custom segments: `cseg_segmentname`
- List/record fields use `{"id": "internalId"}` syntax
- Text/number fields use value directly

---

## Outstanding Questions (Need Answers from Finance Team)

1. **What NetSuite field stores the cash flow classification?** (Is it `class`, `department`, or a custom segment?)
2. **What NetSuite field stores the project code?** (Custom segment `cseg_project`? Or `class`?)
3. **What is the "Vendor Payment" cash flow code ID in NetSuite?** (Internal ID needed for API)
4. **What is the "Not Applicable" project code ID?** (Internal ID for service companies)
5. **Which 4 entities are the service companies?** (Likely: `Ampyr Solar Deutschland GmbH`, `ASE Management Services Limited`, `ASE NL Service Center B.V.`, and one more?)
6. **Is `amountremaining` available in SuiteQL?** (For partially paid bills)
