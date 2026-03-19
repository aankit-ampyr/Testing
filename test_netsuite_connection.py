"""NetSuite sandbox connectivity test script.

Runs a series of read-only queries against the NetSuite sandbox to verify:
1. OAuth 1.0 TBA authentication works
2. SuiteQL query execution works
3. Key record types are accessible (subsidiaries, vendor bills)
4. Answers outstanding questions from the testing strategy doc

Usage:
    python -X utf8 test_netsuite_connection.py

Requires .env file with NetSuite credentials (see .env.example).
"""

import asyncio
import logging
import os
import sys
from pathlib import Path

# Load .env before importing anything that needs config
try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).parent / ".env")
except ImportError:
    print("python-dotenv not installed — reading from environment variables directly")

from src.api.netsuite_client import NetSuiteClient, NetSuiteConfig

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s — %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("netsuite_test")


def load_config() -> NetSuiteConfig:
    """Load NetSuite config from environment variables."""
    required = [
        "NETSUITE_ACCOUNT_ID",
        "NETSUITE_CONSUMER_KEY",
        "NETSUITE_CONSUMER_SECRET",
        "NETSUITE_TOKEN_ID",
        "NETSUITE_TOKEN_SECRET",
    ]
    missing = [k for k in required if not os.environ.get(k)]
    if missing:
        logger.error("Missing environment variables: %s", ", ".join(missing))
        logger.error(
            "Create a .env file from .env.example and fill in your sandbox credentials."
        )
        sys.exit(1)

    return NetSuiteConfig(
        account_id=os.environ["NETSUITE_ACCOUNT_ID"],
        consumer_key=os.environ["NETSUITE_CONSUMER_KEY"],
        consumer_secret=os.environ["NETSUITE_CONSUMER_SECRET"],
        token_id=os.environ["NETSUITE_TOKEN_ID"],
        token_secret=os.environ["NETSUITE_TOKEN_SECRET"],
        base_url=os.environ.get("NETSUITE_BASE_URL", ""),
    )


async def run_tests(client: NetSuiteClient) -> None:
    """Run all connectivity tests sequentially."""
    passed = 0
    failed = 0

    # ── Test 1: Basic connectivity (simplest possible query) ──
    logger.info("=" * 60)
    logger.info("TEST 1: Basic connectivity — SELECT 1+1")
    logger.info("=" * 60)
    try:
        rows = await client.suiteql("SELECT 1+1 AS result FROM dual")
        logger.info("  Result: %s", rows)
        logger.info("  ✓ PASS — Authentication and SuiteQL working")
        passed += 1
    except Exception as e:
        logger.error("  ✗ FAIL — %s", e)
        logger.error("  Check your credentials and account ID.")
        failed += 1
        # If basic auth fails, skip remaining tests
        logger.error("Aborting remaining tests — fix auth first.")
        print(f"\n{'=' * 60}")
        print(f"Results: {passed} passed, {failed} failed")
        return

    # ── Test 2: Fetch subsidiaries ──
    logger.info("")
    logger.info("=" * 60)
    logger.info("TEST 2: Fetch subsidiaries")
    logger.info("=" * 60)
    try:
        subs = await client.fetch_subsidiaries()
        logger.info("  Found %d subsidiaries:", len(subs))
        for s in subs:
            logger.info(
                "    ID=%s  Name=%s  Country=%s",
                s.get("id"),
                s.get("name"),
                s.get("country"),
            )
        logger.info("  ✓ PASS")
        passed += 1

        # Look for our 3 service companies
        logger.info("")
        logger.info("  Searching for service companies...")
        targets = [
            "Ampyr Solar Deutschland",
            "ASE NL Service Center",
            "ASE Management Services",
        ]
        for target in targets:
            matches = [
                s for s in subs if target.lower() in str(s.get("name", "")).lower()
            ]
            if matches:
                for m in matches:
                    logger.info("    FOUND: ID=%s  Name=%s", m.get("id"), m.get("name"))
            else:
                logger.warning("    NOT FOUND: %s", target)
    except Exception as e:
        logger.error("  ✗ FAIL — %s", e)
        failed += 1

    # ── Test 3: Count open vendor bills ──
    logger.info("")
    logger.info("=" * 60)
    logger.info("TEST 3: Count open vendor bills")
    logger.info("=" * 60)
    try:
        rows = await client.suiteql("""
            SELECT COUNT(*) AS bill_count
            FROM Transaction T
            INNER JOIN TransactionLine TL ON TL.transaction = T.id
            WHERE T.type = 'VendBill'
              AND T.status = 'VendBill:A'
              AND TL.mainline = 'T'
        """)
        count = rows[0].get("bill_count", "?") if rows else "?"
        logger.info("  Open vendor bills: %s", count)
        logger.info("  ✓ PASS")
        passed += 1
    except Exception as e:
        logger.error("  ✗ FAIL — %s", e)
        failed += 1

    # ── Test 4: Sample open bills (first 5) ──
    logger.info("")
    logger.info("=" * 60)
    logger.info("TEST 4: Sample open bills (first 5)")
    logger.info("=" * 60)
    try:
        rows = await client.suiteql(
            """
            SELECT
                T.id,
                T.tranid,
                T.otherrefnum,
                T.trandate,
                T.duedate,
                T.foreigntotal,
                BUILTIN.DF(T.currency) AS currencyCode,
                E.companyname AS vendorName,
                S.name AS subsidiaryName
            FROM Transaction T
            INNER JOIN TransactionLine TL ON TL.transaction = T.id
            INNER JOIN Entity E ON E.id = T.entity
            INNER JOIN Subsidiary S ON S.id = T.subsidiary
            WHERE T.type = 'VendBill'
              AND T.status = 'VendBill:A'
              AND TL.mainline = 'T'
            ORDER BY T.trandate DESC
        """,
            limit=5,
        )
        logger.info("  Sample bills:")
        for r in rows[:5]:
            logger.info(
                "    ID=%s  tranid=%s  otherrefnum=%s  amount=%s %s  vendor=%s  subsidiary=%s",
                r.get("id"),
                r.get("tranid"),
                r.get("otherrefnum"),
                r.get("foreigntotal"),
                r.get("currencyCode"),
                r.get("vendorName"),
                r.get("subsidiaryName"),
            )
        logger.info("  ✓ PASS")
        passed += 1
    except Exception as e:
        logger.error("  ✗ FAIL — %s", e)
        failed += 1

    # ── Test 5: Check if amountremaining field exists ──
    logger.info("")
    logger.info("=" * 60)
    logger.info("TEST 5: Check amountremaining field availability")
    logger.info("=" * 60)
    try:
        rows = await client.suiteql(
            """
            SELECT T.id, T.foreigntotal, T.amountremaining
            FROM Transaction T
            WHERE T.type = 'VendBill' AND T.status = 'VendBill:A'
        """,
            limit=1,
        )
        if rows:
            logger.info(
                "  amountremaining IS available: %s", rows[0].get("amountremaining")
            )
        logger.info("  ✓ PASS — field exists")
        passed += 1
    except Exception as e:
        if "invalid" in str(e).lower() or "field" in str(e).lower():
            logger.warning(
                "  amountremaining NOT available in SuiteQL — will use foreigntotal only"
            )
        else:
            logger.error("  ✗ FAIL — %s", e)
        failed += 1

    # ── Test 6: Bank accounts ──
    logger.info("")
    logger.info("=" * 60)
    logger.info("TEST 6: Bank GL accounts")
    logger.info("=" * 60)
    try:
        rows = await client.suiteql("""
            SELECT id, acctnumber, acctname
            FROM Account
            WHERE accttype = 'Bank'
            ORDER BY acctname
        """)
        logger.info("  Found %d bank accounts:", len(rows))
        for r in rows:
            logger.info(
                "    ID=%s  Number=%s  Name=%s",
                r.get("id"),
                r.get("acctnumber"),
                r.get("acctname"),
            )
        logger.info("  ✓ PASS")
        passed += 1
    except Exception as e:
        logger.error("  ✗ FAIL — %s", e)
        failed += 1

    # ── Test 7: Custom segments ──
    logger.info("")
    logger.info("=" * 60)
    logger.info("TEST 7: Custom segments (project code, cash flow)")
    logger.info("=" * 60)
    try:
        rows = await client.suiteql("SELECT scriptid, name FROM customsegment")
        if rows:
            logger.info("  Found %d custom segments:", len(rows))
            for r in rows:
                logger.info(
                    "    scriptid=%s  name=%s", r.get("scriptid"), r.get("name")
                )
        else:
            logger.info("  No custom segments found")
        logger.info("  ✓ PASS")
        passed += 1
    except Exception as e:
        logger.error("  ✗ FAIL — %s", e)
        failed += 1

    # ── Summary ──
    print()
    print("=" * 60)
    print(f"RESULTS: {passed} passed, {failed} failed out of {passed + failed} tests")
    print("=" * 60)

    if failed == 0:
        print("\nAll tests passed! Your sandbox connection is working.")
        print("Next steps:")
        print("  1. Note down the subsidiary IDs for your 3 service companies")
        print("  2. Note down the bank GL account IDs")
        print("  3. Check custom segment names for cash flow / project code")
    else:
        print(f"\n{failed} test(s) failed. Check the logs above for details.")


async def main() -> None:
    config = load_config()
    logger.info("Connecting to NetSuite: %s", config.rest_url)

    async with NetSuiteClient(config) as client:
        await run_tests(client)


if __name__ == "__main__":
    asyncio.run(main())
