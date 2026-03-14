# NetSuite API — Testing Strategy & Environment Options

**Date:** March 14, 2026
**Purpose:** How to develop and test the NetSuite integration (read + write) before production

---

## Testing Environment Options

### Option 1: AGP's Sandbox Account (RECOMMENDED)

AGP already has a NetSuite production account. Every NetSuite customer can request sandbox accounts.

**How it works:**
- Sandbox is a copy of the production environment (same data, config, customizations)
- URL format: `https://<accountId>-sb1.suitetalk.api.netsuite.com/services/rest`
- Account ID format: `XXXXXX_SB1` in OAuth headers (underscore), `XXXXXX-sb1` in URLs (hyphen)
- Same REST API endpoints, same SuiteQL, same record types
- All vendor bills, subsidiaries, and vendor records are cloned from production
- Payments created in sandbox do NOT affect production

**What we need from Dinvya/finance team:**
1. Request sandbox provisioning (if not already done)
2. Create an Integration Record in the sandbox → gives us Consumer Key + Consumer Secret
3. Create a Token for our integration → gives us Token ID + Token Secret
4. Provide the sandbox Account ID (e.g., `1234567_SB1`)

**Pros:** Real data, real config, exact same API behavior as production
**Cons:** Needs Dinvya to set up; sandbox refresh may overwrite test data

---

### Option 2: NetSuite Developer Account (FREE)

Oracle offers free development accounts through the SuiteCloud Developer Network (SDN).

**How to get one:**
- Register at https://www.netsuite.com/portal/developers/overview.shtml
- Or contact NetSuite's SDN program
- NetSuite customers can also request dev accounts through their account rep

**What's included:**
- Full NetSuite instance with all features
- REST API access (SuiteQL, Record API)
- All standard record types (vendor bills, payments, subsidiaries)
- Isolated from production — no real data

**Limitations:**
- Empty account — no AGP vendor bills, subsidiaries, or entity data
- Must manually create test vendors, bills, and subsidiaries
- May not have AGP's custom fields (cseg_project, cash flow class, etc.)
- SDN membership may require approval

**Pros:** Free, independent, no dependency on finance team
**Cons:** No real data, must build test fixtures, won't have custom field configuration

---

### Option 3: Mock API Server (IMMEDIATE — No Credentials Needed)

Build a local mock server that mimics NetSuite REST API responses.

**What we build:**
- FastAPI mock server returning realistic SuiteQL responses
- Vendor payment creation endpoint returning HTTP 204 + Location header
- Uses sample data from Francine's MIS export as seed data
- Validates request payloads against expected schema

**Pros:** Start immediately, no credentials, test all edge cases, fast iteration
**Cons:** May miss real API quirks, doesn't validate auth, no custom field discovery

---

## Recommended Approach: Layered Testing

```
Phase 1: Mock Server (NOW)
├── Build NetSuite client against mock API
├── Validate SuiteQL query construction
├── Validate vendor payment payload structure
├── Test pagination, error handling, retry logic
└── Test idempotency checks

Phase 2: Sandbox (When credentials arrive)
├── Swap mock URL → sandbox URL
├── Validate OAuth 1.0 TBA authentication
├── Run real SuiteQL queries — confirm field names
├── Discover actual custom field names (cseg_*, custbody_*)
├── Create test vendor payment → verify in NetSuite UI
├── Confirm apply.items[].doc format (nested vs flat)
└── Test multi-bill payment apply

Phase 3: Production (After Francine validates)
├── Swap sandbox URL → production URL
├── Swap sandbox credentials → production credentials
├── Run in read-only mode first (fetch only, no posting)
└── Enable posting after parallel-run validation
```

---

## NetSuite REST API Reference — Confirmed Details

### Base URL
```
Production:  https://<accountId>.suitetalk.api.netsuite.com/services/rest
Sandbox:     https://<accountId>-sb1.suitetalk.api.netsuite.com/services/rest
```

### Authentication — OAuth 1.0 TBA (Token-Based Auth)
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

Python implementation:
```python
from requests_oauthlib import OAuth1
import requests

auth = OAuth1(
    client_key=CONSUMER_KEY,
    client_secret=CONSUMER_SECRET,
    resource_owner_key=TOKEN_ID,
    resource_owner_secret=TOKEN_SECRET,
    realm=ACCOUNT_ID,
    signature_method='HMAC-SHA256',
    signature_type='auth_header'
)

response = requests.get(url, auth=auth, headers=headers)
```

### Endpoint: SuiteQL Query (Read)
```
POST /services/rest/query/v1/suiteql?limit=1000&offset=0
Header: Prefer: transient
Content-Type: application/json

Body:
{
  "q": "SELECT T.id, T.tranid, T.otherrefnum ... FROM Transaction T ..."
}
```

**Response:**
```json
{
  "count": 50,
  "hasMore": false,
  "totalResults": 50,
  "offset": 0,
  "items": [
    {
      "links": [],
      "id": "12345",
      "tranid": "BILL#001",
      "otherrefnum": "INV-2026-0042",
      "vendorName": "Deutsche Telekom",
      ...
    }
  ]
}
```

### Endpoint: Create Vendor Payment (Write)
```
POST /services/rest/record/v1/vendorPayment
Content-Type: application/json

Body:
{
  "entity": {"id": "<vendor_internal_id>"},
  "tranDate": "2026-03-11",
  "account": {"id": "<bank_gl_account_id>"},
  "subsidiary": {"id": "<subsidiary_id>"},
  "memo": "Auto-reconciled | Run #42 | INTCHIB00131",
  "tranid": "AUTORECON-20260311-001",
  "apply": {
    "items": [
      {
        "doc": {"id": "<bill_internal_id>"},
        "apply": true,
        "amount": 2000.00
      }
    ]
  }
}
```

**Response:** HTTP 204 No Content
**Location header:** `/services/rest/record/v1/vendorPayment/<new_payment_id>`

### Endpoint: Verify Payment (Idempotency)
```sql
-- Check if bill is already paid
SELECT T.id, T.status FROM Transaction T
WHERE T.id = <bill_id> AND T.type = 'VendBill'
-- If status = 'VendBill:B' → already paid, skip

-- Check for existing AUTORECON payments for today
SELECT T.id, T.tranid FROM Transaction T
WHERE T.type = 'VendPymt' AND T.tranid LIKE 'AUTORECON-20260311%'
```

---

## Outstanding Items to Confirm in Sandbox

| # | Question | How to Test |
|---|----------|-------------|
| 1 | `apply.items[].doc` format: `{"id": "5678"}` or `"5678"`? | POST a test payment, try both |
| 2 | Cash flow classification field name | `GET /record/v1/metadata-catalog/?select=vendorPayment` |
| 3 | Project code field name | Same metadata-catalog query |
| 4 | `E.companyname` vs `E.altname` — which is better for matching? | Run SuiteQL with both, compare |
| 5 | Is `amountremaining` available in SuiteQL? | `SELECT amountremaining FROM Transaction WHERE type='VendBill' LIMIT 1` |
| 6 | Bank GL account IDs for the 3 service companies | `SELECT id, name FROM Account WHERE accttype = 'Bank'` |
| 7 | Subsidiary IDs for the 3 service companies | `SELECT id, name FROM Subsidiary WHERE name LIKE '%Ampyr%' OR name LIKE '%ASE NL%' OR name LIKE '%Management%'` |
| 8 | `subsidiary` required on vendor payment? | POST without it, check error |
| 9 | Custom segments available | `SELECT scriptid, name FROM customsegment` |
