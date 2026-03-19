"""NetSuite REST API client using OAuth 1.0 Token-Based Authentication.

Handles:
- SuiteQL queries (read open vendor bills, subsidiaries, etc.)
- Vendor payment creation (write)
- Pagination, retry with backoff, error handling
"""

import hashlib
import hmac
import json
import logging
import time
import urllib.parse
import uuid
from base64 import b64encode
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

import httpx

from src.models.data_models import NetsuiteBill

logger = logging.getLogger(__name__)


class NetSuiteAPIError(Exception):
    """Raised when a NetSuite API call fails."""

    def __init__(self, status_code: int, message: str, response_body: str = "") -> None:
        self.status_code = status_code
        self.response_body = response_body
        super().__init__(f"NetSuite API error {status_code}: {message}")


@dataclass(frozen=True)
class NetSuiteConfig:
    """Configuration for NetSuite API connection."""

    account_id: str  # e.g. "1234567_SB1" for sandbox
    consumer_key: str
    consumer_secret: str
    token_id: str
    token_secret: str
    base_url: str = ""  # auto-derived from account_id if empty

    @property
    def rest_url(self) -> str:
        if self.base_url:
            return self.base_url.rstrip("/")
        # Convert account_id: "1234567_SB1" → URL uses hyphen: "1234567-sb1"
        url_account = self.account_id.replace("_", "-").lower()
        return f"https://{url_account}.suitetalk.api.netsuite.com/services/rest"


class NetSuiteAuth:
    """Generates OAuth 1.0 TBA authorization headers for NetSuite REST API."""

    def __init__(self, config: NetSuiteConfig) -> None:
        self._config = config

    def build_auth_header(self, method: str, url: str) -> str:
        """Build the OAuth 1.0 Authorization header value.

        Args:
            method: HTTP method (GET, POST, etc.)
            url: Full request URL (without query params for signature base).

        Returns:
            The Authorization header string.
        """
        nonce = uuid.uuid4().hex
        timestamp = str(int(time.time()))

        # OAuth parameters (alphabetical for signature base string)
        oauth_params = {
            "oauth_consumer_key": self._config.consumer_key,
            "oauth_nonce": nonce,
            "oauth_signature_method": "HMAC-SHA256",
            "oauth_timestamp": timestamp,
            "oauth_token": self._config.token_id,
            "oauth_version": "1.0",
        }

        # Build signature base string
        # 1. Parameter string: percent-encode keys and values, sort, join with &
        param_string = "&".join(
            f"{urllib.parse.quote(k, safe='')}={urllib.parse.quote(v, safe='')}"
            for k, v in sorted(oauth_params.items())
        )

        # 2. Base URL (scheme + host + path, no query string)
        parsed = urllib.parse.urlparse(url)
        base_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"

        # 3. Signature base string: METHOD&url&params (all percent-encoded)
        signature_base = "&".join(
            urllib.parse.quote(part, safe="")
            for part in [method.upper(), base_url, param_string]
        )

        # 4. Signing key: consumer_secret&token_secret
        signing_key = (
            f"{urllib.parse.quote(self._config.consumer_secret, safe='')}"
            f"&{urllib.parse.quote(self._config.token_secret, safe='')}"
        )

        # 5. HMAC-SHA256 signature
        signature = b64encode(
            hmac.new(
                signing_key.encode("utf-8"),
                signature_base.encode("utf-8"),
                hashlib.sha256,
            ).digest()
        ).decode("utf-8")

        # Build header
        realm = self._config.account_id
        header_parts = [
            f'realm="{realm}"',
            f'oauth_consumer_key="{self._config.consumer_key}"',
            f'oauth_token="{self._config.token_id}"',
            f'oauth_nonce="{nonce}"',
            f'oauth_timestamp="{timestamp}"',
            'oauth_signature_method="HMAC-SHA256"',
            'oauth_version="1.0"',
            f'oauth_signature="{urllib.parse.quote(signature, safe="")}"',
        ]
        return "OAuth " + ", ".join(header_parts)


class NetSuiteClient:
    """Async NetSuite REST API client.

    Usage:
        config = NetSuiteConfig(
            account_id="1234567_SB1",
            consumer_key="...",
            consumer_secret="...",
            token_id="...",
            token_secret="...",
        )
        async with NetSuiteClient(config) as client:
            rows = await client.suiteql("SELECT id, name FROM Subsidiary LIMIT 5")
    """

    MAX_RETRIES = 3
    PAGE_SIZE = 1000

    def __init__(self, config: NetSuiteConfig) -> None:
        self._config = config
        self._auth = NetSuiteAuth(config)
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "NetSuiteClient":
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(30.0))
        return self

    async def __aexit__(self, *args: Any) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    # ──────────────────────────────────────────────
    # SuiteQL queries
    # ──────────────────────────────────────────────

    async def suiteql(
        self, query: str, *, limit: int = PAGE_SIZE
    ) -> list[dict[str, Any]]:
        """Execute a SuiteQL query with automatic pagination.

        Args:
            query: The SuiteQL query string.
            limit: Page size per request (max 1000).

        Returns:
            List of all result rows across all pages.
        """
        all_items: list[dict[str, Any]] = []
        offset = 0

        while True:
            url = f"{self._config.rest_url}/query/v1/suiteql?limit={limit}&offset={offset}"
            data = await self._post_json(
                url, payload={"q": query}, extra_headers={"Prefer": "transient"}
            )

            items = data.get("items", [])
            all_items.extend(items)

            has_more = data.get("hasMore", False)
            if not has_more or not items:
                break

            offset += limit
            logger.debug(
                "Paginating SuiteQL: offset=%d, total so far=%d", offset, len(all_items)
            )

        logger.info("SuiteQL returned %d total rows", len(all_items))
        return all_items

    async def fetch_open_bills(self, subsidiary_ids: list[int]) -> list[NetsuiteBill]:
        """Fetch all open vendor bills for the given subsidiaries.

        Args:
            subsidiary_ids: List of NetSuite subsidiary internal IDs.

        Returns:
            List of NetsuiteBill dataclass instances.
        """
        if not subsidiary_ids:
            return []

        id_list = ", ".join(str(sid) for sid in subsidiary_ids)
        query = f"""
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
              AND T.subsidiary IN ({id_list})
              AND TL.mainline = 'T'
            ORDER BY T.trandate DESC
        """

        rows = await self.suiteql(query)
        return [self._row_to_bill(row) for row in rows]

    async def fetch_subsidiaries(self) -> list[dict[str, Any]]:
        """Fetch all subsidiaries. Useful for discovering subsidiary IDs."""
        query = "SELECT id, name, legalname, currency, country FROM Subsidiary ORDER BY name"
        return await self.suiteql(query)

    # ──────────────────────────────────────────────
    # Vendor payment creation
    # ──────────────────────────────────────────────

    async def create_vendor_payment(
        self,
        *,
        vendor_id: int,
        account_id: int,
        tran_date: date,
        bill_applications: list[dict[str, Any]],
        memo: str = "",
        tranid: str = "",
        subsidiary_id: int | None = None,
    ) -> str:
        """Create a vendor payment in NetSuite.

        Args:
            vendor_id: NetSuite internal ID of the vendor.
            account_id: NetSuite internal ID of the bank GL account.
            tran_date: Transaction date (use Kyriba value date).
            bill_applications: List of dicts with keys: bill_id (int), amount (Decimal).
            memo: Payment memo text.
            tranid: Check number / payment reference.
            subsidiary_id: Subsidiary internal ID (may be required).

        Returns:
            The new payment's internal ID (parsed from Location header).

        Raises:
            NetSuiteAPIError: If creation fails.
        """
        apply_items = [
            {
                "doc": {"id": str(app["bill_id"])},
                "apply": True,
                "amount": float(app["amount"]),  # NetSuite REST API expects JSON number
            }
            for app in bill_applications
        ]

        payload: dict[str, Any] = {
            "entity": {"id": str(vendor_id)},
            "tranDate": tran_date.isoformat(),
            "account": {"id": str(account_id)},
            "apply": {"items": apply_items},
        }
        if memo:
            payload["memo"] = memo
        if tranid:
            payload["tranid"] = tranid
        if subsidiary_id is not None:
            payload["subsidiary"] = {"id": str(subsidiary_id)}

        url = f"{self._config.rest_url}/record/v1/vendorPayment"
        response = await self._request("POST", url, json_payload=payload)

        # 204 No Content with Location header
        location = response.headers.get("location", "")
        payment_id = location.rstrip("/").split("/")[-1] if location else "unknown"
        logger.info("Created vendor payment: id=%s, tranid=%s", payment_id, tranid)
        return payment_id

    # ──────────────────────────────────────────────
    # Idempotency checks
    # ──────────────────────────────────────────────

    async def is_bill_paid(self, bill_id: int) -> bool:
        """Check if a vendor bill is already paid (status = VendBill:B)."""
        query = f"""
            SELECT T.id, T.status
            FROM Transaction T
            WHERE T.id = {bill_id} AND T.type = 'VendBill'
        """
        rows = await self.suiteql(query)
        if not rows:
            return False
        return rows[0].get("status") == "VendBill:B"

    async def payment_exists_for_date(
        self, tran_date: date, prefix: str = "AUTORECON"
    ) -> list[dict[str, Any]]:
        """Check for existing auto-reconciliation payments on a given date."""
        date_str = tran_date.strftime("%Y%m%d")
        query = f"""
            SELECT T.id, T.tranid, T.foreigntotal
            FROM Transaction T
            WHERE T.type = 'VendPymt'
              AND T.tranid LIKE '{prefix}-{date_str}%'
        """
        return await self.suiteql(query)

    # ──────────────────────────────────────────────
    # Metadata / discovery
    # ──────────────────────────────────────────────

    async def get_record_metadata(self, record_type: str) -> dict[str, Any]:
        """Fetch metadata catalog for a record type (e.g. 'vendorPayment').

        Useful for discovering custom field names.
        """
        url = f"{self._config.rest_url}/record/v1/metadata-catalog/{record_type}"
        return await self._get_json(url)

    # ──────────────────────────────────────────────
    # Internal HTTP methods
    # ──────────────────────────────────────────────

    async def _request(
        self,
        method: str,
        url: str,
        *,
        json_payload: dict[str, Any] | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        """Send an authenticated request with retry logic."""
        if not self._client:
            raise RuntimeError(
                "Client not initialized. Use 'async with NetSuiteClient(...) as client:'"
            )

        headers: dict[str, str] = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if extra_headers:
            headers.update(extra_headers)

        last_error: Exception | None = None
        for attempt in range(1, self.MAX_RETRIES + 1):
            # Regenerate auth header each attempt (nonce + timestamp must be fresh)
            headers["Authorization"] = self._auth.build_auth_header(method, url)

            try:
                response = await self._client.request(
                    method,
                    url,
                    headers=headers,
                    content=json.dumps(json_payload).encode("utf-8")
                    if json_payload
                    else None,
                )
            except httpx.RequestError as exc:
                last_error = exc
                logger.warning(
                    "Request error (attempt %d/%d): %s", attempt, self.MAX_RETRIES, exc
                )
                await self._backoff(attempt)
                continue

            if response.status_code in (429, 500, 502, 503, 504):
                last_error = NetSuiteAPIError(
                    response.status_code, "Retryable server error"
                )
                logger.warning(
                    "HTTP %d (attempt %d/%d): retrying",
                    response.status_code,
                    attempt,
                    self.MAX_RETRIES,
                )
                await self._backoff(attempt)
                continue

            if response.status_code >= 400:
                body = response.text
                logger.error(
                    "NetSuite API error %d: %s", response.status_code, body[:500]
                )
                raise NetSuiteAPIError(
                    response.status_code, response.reason_phrase or "Error", body
                )

            return response

        raise last_error or RuntimeError("Max retries exceeded")

    async def _post_json(
        self,
        url: str,
        *,
        payload: dict[str, Any],
        extra_headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """POST JSON and return parsed response body."""
        response = await self._request(
            "POST", url, json_payload=payload, extra_headers=extra_headers
        )
        return response.json()

    async def _get_json(self, url: str) -> dict[str, Any]:
        """GET and return parsed response body."""
        response = await self._request("GET", url)
        return response.json()

    @staticmethod
    async def _backoff(attempt: int) -> None:
        """Exponential backoff: 1s, 2s, 4s."""
        import asyncio

        delay = 2 ** (attempt - 1)
        logger.debug("Backing off %ds before retry", delay)
        await asyncio.sleep(delay)

    # ──────────────────────────────────────────────
    # Data conversion
    # ──────────────────────────────────────────────

    @staticmethod
    def _row_to_bill(row: dict[str, Any]) -> NetsuiteBill:
        """Convert a SuiteQL result row to a NetsuiteBill dataclass."""

        def to_date(val: Any) -> date | None:
            if not val:
                return None
            if isinstance(val, str):
                return date.fromisoformat(val[:10])
            return val

        def to_decimal(val: Any) -> Decimal:
            if val is None:
                return Decimal("0.00")
            return Decimal(str(val)).quantize(Decimal("0.01"))

        return NetsuiteBill(
            id=int(row.get("id", 0)),
            netsuite_bill_id=str(row.get("id", "")),
            tranid=row.get("tranid"),
            otherrefnum=row.get("otherrefnum"),
            vendor_id=int(row["entity"]) if row.get("entity") else None,
            vendor_code=row.get("vendorCode"),
            vendor_name=row.get("vendorName"),
            subsidiary_id=int(row["subsidiary"]) if row.get("subsidiary") else None,
            subsidiary_name=row.get("subsidiaryName"),
            amount=to_decimal(row.get("foreigntotal")),
            currency=row.get("currencyCode", "EUR"),
            due_date=to_date(row.get("duedate")),
            bill_date=to_date(row.get("trandate")),
            status=row.get("status"),
            memo=row.get("memo"),
        )
