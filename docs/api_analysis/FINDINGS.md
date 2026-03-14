# API Analysis — Combined Findings & Impact on Requirements

**Date:** March 13, 2026

---

## Executive Summary

After deep-diving into both APIs and analyzing Francine's raw data exports, here are the key findings that change our approach:

### What Works
1. Kyriba API provides all transaction data we need (amounts, dates, accounts, references)
2. NetSuite SuiteQL gives us flexible queries for open bills by subsidiary
3. NetSuite vendor payment creation supports multi-bill apply in one request
4. Entity identification via bank account code is confirmed feasible
5. Incremental sync is supported on Kyriba (via updateDateTime cursor)

### What Doesn't Work as Expected
1. **Reference matching is unreliable** — Kyriba references are internal IDs, not vendor invoice numbers
2. **Entity names don't match between systems** — requires manual mapping table
3. **No counterparty field in Kyriba** — vendor name must be parsed from description
4. **Cash flow classification and project code fields are unknown** — need confirmation from finance team

### What Changes in Our Approach
1. **Primary matching strategy changes from Reference → Amount+Vendor+Date**
2. **Entity mapping must be a curated config file, not automated**
3. **Need to build a description parser to extract vendor names from bank narratives**
4. **Some NetSuite field names need confirmation before we can build the poster**

---

## Detailed Findings

### 1. MATCHING STRATEGY — Major Revision Needed

**Original plan:** Tier 1 = Reference number match, Tier 2 = Amount+Date fallback

**Reality from data:**
- Kyriba `reference` field contains: `INTCHIB00131`, `HIBSEPA000101`, `ABSTSEP000020` (Kyriba internal payment IDs)
- NetSuite has TWO reference fields:
  - `T.tranid` = NetSuite's internal bill number (e.g., `BILL#12345`)
  - `T.otherrefnum` = **vendor's own invoice number** (e.g., `07 9082 1101 2551`) — this is what vendors print on their invoices
- The MIS export `Invoice Number` column likely maps to `otherrefnum`
- Kyriba bank narratives sometimes contain invoice references (e.g., `RE.NR. 2026-3346-L04013`)
- **Direct reference matching between Kyriba `reference` and NetSuite `tranid`/`otherrefnum` is unlikely to work. But parsing Kyriba `description` for vendor invoice numbers and matching against `otherrefnum` is worth attempting.**

**Revised strategy:**
```
Tier 1: Invoice Reference Match (BEST CASE)
  - Parse Kyriba `description` for vendor invoice numbers
  - Match against NetSuite `otherrefnum` (vendor's invoice number)
  - e.g., "RE.NR. 2026-3346-L04013" in description → match against otherrefnum
  - Confidence: VERY HIGH (0.95) if found
  - Note: Will NOT work for all transactions — many narratives lack invoice refs

Tier 2: Amount + Vendor + Date (PRIMARY)
  - Match transaction amount against bill amount (±€0.05)
  - Extract vendor name from Kyriba description (/NAME/ tag), match against NetSuite vendor
  - Date proximity: value date within ±5 business days of due date
  - Confidence: HIGH (0.85) if all three match

Tier 3: Amount + Date only (FALLBACK)
  - When vendor name can't be extracted from description
  - Confidence: MEDIUM (0.60)

Tier 4: Combination match (MULTI-INVOICE)
  - One transaction covers multiple bills from same vendor
  - Sum of bills = transaction amount
  - Confidence: MEDIUM-HIGH (0.75) if vendor matches

Tier 5: Manual review
  - Everything that doesn't match above
  - Presented in dashboard for Francine
```

### 2. ENTITY MAPPING — Configuration Required

Names differ significantly between systems. The Kyriba account description format is:
```
{internal_code}_{abbreviated_name}
e.g., 3110000_ASE Holdings 1
```

While NetSuite subsidiary names are:
```
{full_legal_name}
e.g., ASE Holdings 1 B.V.
```

**Solution:** Static JSON mapping file maintained manually:
```json
{
  "EURABNA06467": {
    "kyriba_description": "3110000_ASE Holdings 1",
    "netsuite_subsidiary_id": 5,
    "netsuite_subsidiary_name": "ASE Holdings 1 B.V.",
    "is_service_company": false,
    "country": "Netherlands",
    "currency": "EUR"
  }
}
```

**18 entities visible in sample data.** Full mapping needs all 200+ SPVs — can be built incrementally.

### 3. VENDOR EXTRACTION — New Component Needed

The Kyriba `description` field is a raw bank narrative. Example:
```
GT025045954567940AE INTTHIB0008; 7 HIBSEPA000101 90.00
Landesoberkasse Baden-Wurttemberg DE DE82600501017469534505
ABNANL2A SOLADEST600 2659930041191
/TRTP/SEPA OVERBOEKING/IBAN/DE82600501017469534505
/BIC/SOLADEST600/NAME/Landesoberkasse Baden-Wurttemberg
/REMI/2659930041191/EREF/HIBSEPA000101
```

Key patterns to parse:
- `/NAME/{vendor_name}` — SEPA structured format
- Vendor name before `DE` (German IBAN prefix) or `NL` (Dutch)
- `RE.NR.` or `REMI/` — invoice/remittance reference

**Need to build: `reference_parser.py` that extracts:**
- Vendor name (from `/NAME/` tag or positional parsing)
- IBAN (for vendor matching)
- Remittance reference (from `/REMI/` or `RE.NR.`)

### 4. SERVICE COMPANIES — Need Identification

From the MIS data, likely service companies (high volume, small amounts, SG&A type):
1. **Ampyr Solar Deutschland GmbH** — 73 bills, Germany
2. **ASE Management Services Limited** — 60 bills, UK
3. **ASE NL Service Center B.V.** — 20 bills, Netherlands
4. **???** — Need to confirm the 4th (India office mentioned in call)

**Action:** Ask Anke/Francine to confirm the exact 4 service company names and their Kyriba bank account codes.

### 5. NETSUITE POSTING — Partially Confirmed

**What we know works:**
- Create vendor payment with multi-bill apply: YES
- Set transaction date: YES (`tranDate`)
- Set memo: YES (`memo`)
- Set check number: YES (`tranid` on vendor payment)
- Set bank account: YES (`account`)

**What we need to confirm:**
- Cash flow classification field name (likely `class` or custom segment)
- Project code field name (likely custom segment)
- The internal IDs for "Vendor Payment" cash flow code and "N/A" project code
- Whether `amountremaining` field exists in SuiteQL for partial payments

### 6. DATA VOLUME ASSESSMENT

From sample data:
- **Kyriba:** 24 transactions/day in sample (but Anke mentioned 300+ on busy days)
- **NetSuite:** 354 open bills across 80 subsidiaries
- **Service companies:** ~153 bills out of 354 (Ampyr: 73 + ASE Mgmt: 60 + ASE NL SC: 20)

At 1000 records/page, we're well within single-page territory for daily fetches. Performance is not a concern for Phase 1.

### 7. CURRENCY HANDLING

From raw data:
- Kyriba: EUR (18 txns), GBP (6 txns) in sample
- NetSuite: EUR (276 bills), GBP (60 bills), USD (11 bills)
- NetSuite provides both `Amount Due (Trans Curr)` and `Amount Due (EUR)`
- Kyriba provides both `flowAmount` and `accountAmount` (which may differ for FX)

**For Phase 1:** Match using transaction currency amounts only. If both are EUR, straightforward. GBP service companies may need the EUR equivalent column for comparison.

---

## Updated Risk Assessment

| Risk | Original | Revised | Notes |
|------|----------|---------|-------|
| Reference matching works | Medium | **HIGH — won't work** | Changed to amount+vendor matching |
| Entity mapping automated | Low | **HIGH — must be manual** | Config file needed |
| Vendor extraction reliable | N/A (new) | **MEDIUM** | SEPA narratives have structure |
| NetSuite posting fields known | Low | **MEDIUM** | Need 4 field confirmations |
| API credentials available | Medium | **Unchanged** | Still waiting on Dinvya |

---

## Action Items

### Immediate (before building)
- [ ] **Ask finance team:** Confirm 4 service company names + Kyriba bank account codes
- [ ] **Ask finance team:** What NetSuite field = cash flow classification?
- [ ] **Ask finance team:** What NetSuite field = project code?
- [ ] **Ask finance team:** Internal IDs for "Vendor Payment" and "N/A" codes

### Build priorities (revised order)
1. Entity mapping config (manual JSON file)
2. Kyriba description parser (vendor name + reference extraction)
3. Matching engine (amount + vendor + date as primary)
4. Combination matcher (one-to-many)
5. NetSuite poster (once field names confirmed)
6. Dashboard
