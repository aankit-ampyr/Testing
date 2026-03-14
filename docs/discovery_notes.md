# Discovery Notes — Workflow Call Transcript Analysis

## Date: March 13, 2026

## People
- **Anke Rasi** — Treasury Manager at Ambesla Euro / AGP
- **Francine** — Finance team member who does the daily reconciliation (3 hours every morning)
- **Dinvya** — Head of Finance (will provide API credentials)

## Current Pain
- Francine spends **3 hours every morning** manually reconciling bank transactions
- On a typical day: **300+ payments** went out across all entities
- Of those 300, **~212 are service company payments** (small amounts: €2 to €4,000)
- The remaining ~88 are large project-related payments (€2M–€5M) — these stay manual for now
- Manual process: open Kyriba → see bank transactions → open NetSuite → find matching invoices → post payment with correct codes → save

## Refined Workflow (From Call)

### Step 1: Download from Kyriba
- Kyriba shows bank transactions per entity via unique **bank account codes**
- Each entity has a unique bank account code — this is the **trigger for entity identification**
- Data comes as **CSV export** (report called "Cash Block")
- Shows: payment amounts, dates, bank account codes, transaction references

### Step 2: Get Open Invoices from NetSuite
- Pull open (unpaid) vendor bills from NetSuite
- Filter by service center entities initially
- Each vendor typically has a single project code tied to their contract

### Step 3: Match
- Match bank transactions (debits from Kyriba) against open vendor invoices (from NetSuite)
- One bank transaction may cover **one OR multiple invoices**
- Goal: get to zero (sum of payments = sum of matched invoices)

### Step 4: Post Back to NetSuite
- This is the HARD part
- Must post with correct:
  - **Project code** (for service centers: "Not Applicable" or empty)
  - **Cash flow classification** ("Vendor Payment" for bill payments)
  - **Contact information** (randomly assigned, from latest communication)
  - **Check number** (used to track which payments were made on which day)
  - **Date** (actual transaction date, NOT today's date)
- If entity has multiple projects → auto-select "Not Applicable"
- If transaction is a bill payment → auto-classify as "Vendor Payment"

### Step 5: Human Review
- Francine reviews the matches
- Clicks "Yes" to confirm
- Then data is sent back to NetSuite

## Scope — Phase 1 (Pilot)

### IN SCOPE
- **Service companies only** (4 entities, 4 offices including India)
- **Vendor payments only** (no project-linked payments)
- These have NO project codes — simplifies posting
- High volume, low value (40–60 invoices, amounts like coffee, post, rent, electricity)
- ~212 out of 300 daily payments

### OUT OF SCOPE (Phase 1)
- Project companies (need project code logic)
- Salary payments
- Large payments (€2M–€5M range — manual oversight required)
- Revenue recognition
- Intercompany transfers

## Key Technical Findings

### Entity Identification
- Each SPV/entity has a **unique bank account code** in Kyriba
- This code appears in both systems — it's the primary key for entity mapping
- Service companies have specific names, bank accounts, and prefixes

### Data Format
- Kyriba exports: **CSV** (Cash Block report)
- NetSuite: open invoices queryable via API

### Matching Logic (Service Centers)
- No project code needed
- Cash flow classification: always "Vendor Payment" for bill payments
- One-to-many matching: 1 bank transaction → potentially multiple invoices
- Match by: amount (sum of invoices = bank transaction amount) + vendor reference

### Posting Rules (Service Centers)
- Project code: "Not Applicable" / empty
- Cash flow: "Vendor Payment"
- Date: actual transaction date from Kyriba
- Check number: custom tracking number for daily batches

## Architecture Decision
- **No AI needed for Phase 1** — this is straightforward number crunching
- Build a **middle layer system** connecting both APIs with read/write access
- Matching engine is simple: debits vs credits → match to zero
- Intelligence/AI layer deferred to Phase 2+ (project companies with complex rules)

## Data Samples Requested
- CSV export from Kyriba (Cash Block report for service centers)
- Open invoices export from NetSuite (filtered to service centers)
- These will be used to build and test the matching engine offline

## Development Plan
- Build against sandbox APIs first (no production credentials yet)
- Test matching engine against sample CSV/invoice data
- Once validated by Francine/Dinvya → connect to production
