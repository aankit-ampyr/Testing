"""Parser for Kyriba bank transaction description (narrative) fields.

Extracts vendor names, invoice references, IBANs, and payment references
from various bank narrative formats observed in real data:

  Format 1 - ABN AMRO SEPA:  /TRTP/.../IBAN/.../NAME/.../REMI/.../EREF/...
  Format 2 - NordLB domestic: ... EntityName IBAN EntityName CounterpartyName IBAN BIC ...
  Format 3 - NordLB DD:      RE.NR. 2026-3346-L04013 ... NORDLB ...
  Format 4 - Rabobank:       ... RABOBANK EntityName CounterpartyName IBAN ...
  Format 5 - Volksbank:      ... DK EntityName IBAN VendorName IBAN BIC ...
  Format 6 - NatWest UK:     simple free-text, reference = vendor hint
  Format 7 - NatWest/NordLB UK: ... EntityName ... CounterpartyName GB IBAN ... INV-ref
"""

import re
from src.models.data_models import KyribaTransaction


# ── SEPA tag extraction ──────────────────────────────────────────────────────

_SEPA_TAG_PATTERN = re.compile(
    r"/(?P<tag>TRTP|IBAN|BIC|NAME|REMI|EREF|PREF|NRTX|MARF|CSID|PURP)/"
)


def _extract_sepa_tags(description: str) -> dict[str, str]:
    """Extract /TAG/value pairs from a SEPA-formatted bank narrative."""
    tags = {}
    matches = list(_SEPA_TAG_PATTERN.finditer(description))
    for i, m in enumerate(matches):
        tag = m.group("tag")
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(description)
        value = description[start:end].strip()
        # Clean up trailing bank identifiers
        value = re.sub(r"\s+ABNAMRO\s+N\d+\s+\w+$", "", value).strip()
        tags[tag] = value
    return tags


# ── Invoice reference patterns ───────────────────────────────────────────────

_RENR_PATTERN = re.compile(r"RE\.NR\.\s*([\w\-]+)")
_INV_DASH_PATTERN = re.compile(r"(INV-[\w\-]+)")
_FINN_PATTERN = re.compile(r"FINN\d+")


# ── NordLB format: extract counterparty between two IBANs after entity ──────

def _extract_nordlb_vendor(description: str) -> str | None:
    """Extract counterparty from NordLB-format narratives.

    Pattern observed:
      ... EntityName IBAN EntityAltName CounterpartyName IBAN BIC ...
    The counterparty is between the entity's alt-name and the counterparty IBAN.
    """
    # Find all IBANs (any country: 2 letters + 2 digits + 10-30 alphanumeric)
    ibans = list(re.finditer(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", description))
    if len(ibans) >= 2:
        between = description[ibans[0].end():ibans[1].start()].strip()
        # Find company names (with legal suffixes)
        company_pattern = re.findall(
            r"([A-Z][A-Za-z\-\.\s\&\(\)]+?(?:GmbH|Limited|B\.V\.|BV|Ltd|Co\.\s*KG|UA|S\.r\.l\.))",
            between,
        )
        if len(company_pattern) >= 2:
            return company_pattern[-1].strip()
        elif len(company_pattern) == 1:
            return company_pattern[0].strip()

        # Fallback: last name-like segment before currency or BIC code
        name_segments = re.findall(r"([A-Z][A-Za-z\-]+(?:\s+[A-Za-z\-]+)*)", between)
        if len(name_segments) >= 2:
            for seg in reversed(name_segments):
                if seg not in ("EUR", "GBP", "USD", "CHF") and len(seg) > 5:
                    return seg.strip()

    return None


# ── Rabobank format ──────────────────────────────────────────────────────────

def _extract_rabobank_vendor(description: str) -> str | None:
    """Extract counterparty from Rabobank-format narratives.

    Pattern observed:
      ... RABOBANK EntityName CounterpartyName NL-IBAN ...
    """
    # Find text between "RABOBANK" and NL-IBAN patterns
    rabo_parts = re.split(r"RABOBANK", description)
    if len(rabo_parts) >= 2:
        # The first segment after RABOBANK contains entity + counterparty
        segment = rabo_parts[1].strip()
        # Find company names
        company_pattern = re.findall(
            r"([A-Z][A-Za-z\-\.\s\&\(\)]+?(?:GmbH|Limited|B\.V\.|BV|Ltd|Co\.\s*KG|UA|S\.r\.l\.))",
            segment,
        )
        if len(company_pattern) >= 2:
            return company_pattern[-1].strip()
        # Also try: entity name followed by a different name before NL IBAN
        nl_ibans = list(re.finditer(r"NL\d{2}[A-Z]{4}\d{10}", segment))
        if nl_ibans:
            before_iban = segment[:nl_ibans[0].start()].strip()
            # Last word-group that looks like a name
            names = re.findall(r"([A-Z][A-Za-z\-\.\s]+(?:BV|UA|Ltd|GmbH)?)", before_iban)
            if len(names) >= 2:
                return names[-1].strip()

    return None


# ── Volksbank / domestic transfer ────────────────────────────────────────────

def _extract_volksbank_vendor(description: str) -> str | None:
    """Extract vendor from Volksbank-style domestic transfer narratives.

    Pattern: ... DK EntityName IBAN VendorName IBAN BIC description ...
    """
    ibans = list(re.finditer(r"DE\d{20}", description))
    if len(ibans) >= 2:
        between = description[ibans[0].end():ibans[1].start()].strip()
        # Filter out BIC codes and short tokens
        if len(between) > 3 and not re.match(r"^[A-Z]{6,}$", between):
            return between
    return None


# ── NatWest UK ───────────────────────────────────────────────────────────────

def _extract_natwest_vendor(description: str, reference: str) -> str | None:
    """Extract vendor from NatWest UK payment narratives."""
    # For NatWest, try to find counterparty company name in description
    company_pattern = re.findall(
        r"([A-Z][A-Za-z\-\.\s\&]+?(?:Limited|Ltd|LLP|PLC|Plc))",
        description,
    )
    if len(company_pattern) >= 2:
        # Second company is usually the counterparty (first is the entity)
        return company_pattern[-1].strip()

    # Fall back to reference as vendor hint
    if reference and not re.match(r"^[A-Z0-9]{10,}$", reference):
        clean = reference.strip().rstrip(";")
        if len(clean) > 3:
            return clean
    return None


# ── Main parser ──────────────────────────────────────────────────────────────

def parse_narrative(txn: KyribaTransaction) -> KyribaTransaction:
    """Parse the bank narrative and populate parsed fields on the transaction.

    Modifies the transaction in place and returns it.
    """
    desc = txn.description or ""

    # ── Try SEPA structured format first (/TAG/ format) ──
    sepa_tags = _extract_sepa_tags(desc)
    if sepa_tags.get("NAME"):
        txn.parsed_vendor_name = sepa_tags["NAME"]
        txn.parsed_iban = sepa_tags.get("IBAN")
        txn.parsed_eref = sepa_tags.get("EREF")
        txn.parsed_remi = sepa_tags.get("REMI")

        # REMI may contain invoice references
        remi = sepa_tags.get("REMI", "")
        if remi:
            _extract_invoice_refs_from_text(txn, remi)

    # ── German RE.NR. pattern (NordLB direct debits) ──
    renr_matches = _RENR_PATTERN.findall(desc)
    if renr_matches:
        txn.parsed_invoice_refs.extend(renr_matches)

    # ── INV- pattern (UK payments) ──
    inv_matches = _INV_DASH_PATTERN.findall(desc)
    if inv_matches:
        txn.parsed_invoice_refs.extend(inv_matches)

    # ── Vendor extraction fallbacks (if SEPA didn't give us a name) ──
    if not txn.parsed_vendor_name:
        acct = txn.account_code

        if acct.startswith("EURNORD"):
            txn.parsed_vendor_name = _extract_nordlb_vendor(desc)
        elif acct.startswith("EURRABO"):
            txn.parsed_vendor_name = _extract_rabobank_vendor(desc)
        elif acct.startswith("EURVOLK"):
            txn.parsed_vendor_name = _extract_volksbank_vendor(desc)
        elif acct.startswith("GBPNATW") or acct.startswith("GBPNORD"):
            txn.parsed_vendor_name = _extract_natwest_vendor(desc, txn.reference)

    # ── FINN (fintech direct debit) — override vendor if FINN ref found ──
    if _FINN_PATTERN.search(desc) and not txn.parsed_vendor_name:
        txn.parsed_vendor_name = "FINN GmbH"
        # FINN refs look like "FINN26031029507M3001"
        finn_refs = re.findall(r"(FINN\d+\w+)", desc)
        txn.parsed_invoice_refs.extend(finn_refs)

    # ── If no refs found yet, try to extract from free text after vendor/IBAN ──
    if not txn.parsed_invoice_refs:
        _extract_freetext_refs(txn, desc)

    # Deduplicate invoice refs
    txn.parsed_invoice_refs = list(dict.fromkeys(txn.parsed_invoice_refs))

    return txn


def _extract_invoice_refs_from_text(txn: KyribaTransaction, text: str) -> None:
    """Try to extract invoice references from free text (e.g. REMI field)."""
    # Numeric-only refs (7+ digits — common for German invoices)
    numeric_refs = re.findall(r"\b(\d{7,})\b", text)
    for ref in numeric_refs:
        if ref not in txn.parsed_invoice_refs:
            txn.parsed_invoice_refs.append(ref)

    # Alphanumeric refs with dashes (e.g. "INV-OWC-LO-4018")
    alpha_refs = re.findall(r"\b([A-Z]{2,}[\-/]\w[\w\-/]+)\b", text)
    for ref in alpha_refs:
        if ref not in txn.parsed_invoice_refs:
            txn.parsed_invoice_refs.append(ref)


def _extract_freetext_refs(txn: KyribaTransaction, desc: str) -> None:
    """Extract potential invoice refs from free-text narratives (no SEPA tags).

    Targeted patterns only — avoid grabbing timestamps, IBANs, etc.
    """
    # Pattern: 9-10 digit numbers that appear after a BIC code (likely invoice refs)
    # e.g. "HELADEF1822 961686546 - 10001793188"
    bic_followed = re.findall(r"[A-Z]{6}[A-Z0-9]{2,5}\s+(\d{9,11})", desc)
    for ref in bic_followed:
        txn.parsed_invoice_refs.append(ref)

    # Pattern: numbers appearing after a dash separator near BIC area
    # e.g. "961686546 - 10001793188"
    dash_refs = re.findall(r"(\d{9,13})\s*-\s*(\d{9,13})", desc)
    for ref1, ref2 in dash_refs:
        if ref1 not in txn.parsed_invoice_refs:
            txn.parsed_invoice_refs.append(ref1)
        if ref2 not in txn.parsed_invoice_refs:
            txn.parsed_invoice_refs.append(ref2)

    # FINN-style refs: FINN followed by digits and letters
    finn_refs = re.findall(r"(FINN\d{5,}\w+)", desc)
    txn.parsed_invoice_refs.extend(finn_refs)

    # Rabobank: numeric refs after RABONL2U (BIC)
    rabo_refs = re.findall(r"RABONL2U\w*\s+(\d{7,13})", desc)
    txn.parsed_invoice_refs.extend(rabo_refs)
