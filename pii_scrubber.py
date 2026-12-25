"""PII scrubbing helpers (Vietnam PDP Law 91/2025/QH15 awareness).

* ``mask_customer`` / ``mask_staff`` -> deterministic SHA256-salted pseudonyms.
* ``scrub_payload`` -> recursively drops keys that look like personal contact fields
  and redacts Vietnamese mobile numbers / e-mails that slip into free-text values.
* ``scrub_xml_text`` -> redacts personal contact elements inside raw e-invoice XML.
* ``assert_no_raw_pii`` -> leak detector used by the test-suite.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Iterable

import config

# Keys whose *tokens* contain one of these words are treated as PII.
_PII_TOKENS = {
    "name", "fullname", "phone", "mobile", "email", "mail", "address", "addr",
    "cccd", "cmnd", "contact", "sdt", "sdthoai", "dchi", "tel", "telephone",
    "hvtnmhang", "dctdtu",
}

# Business / catalogue identifiers that legitimately contain "name"-like tokens.
SAFE_KEYS = {
    "product_name", "short_pos_name", "pos_name", "item_name", "xml_item_name",
    "po_item_name", "supplier_name", "seller_name", "branch_name", "store_name",
    "buyer_company", "display_name_safe", "category", "category_name",
    "tool_name", "server_name", "xml_filename", "file_name", "filename",
    "platform_name", "field_name", "sheet_name",
}

_PHONE_RE = re.compile(r"(?<!\d)(?:\+?84|0)(?:3|5|7|8|9)\d{8}(?!\d)")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")

REDACTED_PHONE = "[REDACTED_PHONE]"
REDACTED_EMAIL = "[REDACTED_EMAIL]"


def _digest(kind: str, *parts: Any) -> int:
    raw = "|".join("" if p is None else str(p).strip() for p in parts)
    h = hashlib.sha256(f"{config.PII_SALT}|{kind}|{raw}".encode("utf-8")).hexdigest()
    return int(h[:12], 16)


def _key_material(raw_id: Any, name: Any, phone: Any) -> Any:
    # Prefer the stable system id; fall back to phone, then name.
    for v in (raw_id, phone, name):
        if v not in (None, ""):
            return v
    return "anonymous"


def mask_customer(raw_id: Any = None, name: Any = None, phone: Any = None) -> str:
    """Deterministic pseudonym ``cust_XXXX`` (4 digits). Walk-in (no data) -> ``cust_walkin``."""
    if raw_id in (None, "") and name in (None, "") and phone in (None, ""):
        return "cust_walkin"
    return f"cust_{_digest('customer', _key_material(raw_id, name, phone)) % 10000:04d}"


def mask_staff(raw_id: Any = None, name: Any = None, phone: Any = None) -> str:
    """Deterministic pseudonym ``staff_XX`` (2 digits)."""
    return f"staff_{_digest('staff', _key_material(raw_id, name, phone)) % 100:02d}"


def _key_tokens(key: str) -> list[str]:
    k = _CAMEL_RE.sub("_", key).lower()
    return [t for t in re.split(r"[^a-z0-9]+", k) if t]


def is_pii_key(key: Any) -> bool:
    if not isinstance(key, str):
        return False
    low = key.lower()
    if low in SAFE_KEYS or low.endswith("_safe"):
        return False
    return any(t in _PII_TOKENS for t in _key_tokens(key))


def scrub_text(value: str) -> str:
    value = _PHONE_RE.sub(REDACTED_PHONE, value)
    return _EMAIL_RE.sub(REDACTED_EMAIL, value)


def scrub_payload(obj: Any) -> Any:
    """Return a deep copy of ``obj`` with PII keys removed and phone/e-mail values redacted."""
    if isinstance(obj, dict):
        return {k: scrub_payload(v) for k, v in obj.items() if not is_pii_key(k)}
    if isinstance(obj, (list, tuple)):
        return [scrub_payload(v) for v in obj]
    if isinstance(obj, str):
        return scrub_text(obj)
    return obj


# Personal contact elements inside Circular 78 XML (seller/buyer phone, e-mail, buyer person).
_XML_PII_TAGS = ("SDThoai", "DCTDTu", "HVTNMHang", "CCCDan", "Fax")


def scrub_xml_text(xml_text: str) -> str:
    """Redact personal contact elements in raw XML while keeping it well-formed."""
    out = xml_text
    for tag in _XML_PII_TAGS:
        out = re.sub(rf"<{tag}>[^<]*</{tag}>", f"<{tag}>[REDACTED]</{tag}>", out)
    return scrub_text(out)


def assert_no_raw_pii(payload: Any, known_phones: Iterable[str] = (), known_names: Iterable[str] = ()) -> None:
    """Raise ``AssertionError`` if any known raw phone/name appears in the serialised payload."""
    if isinstance(payload, (bytes, bytearray)):
        payload = payload.decode("utf-8", errors="replace")
    texts = [payload] if isinstance(payload, str) else [
        json.dumps(payload, ensure_ascii=False, default=str),
        json.dumps(payload, ensure_ascii=True, default=str),
    ]
    leaks = []
    for needle in list(known_phones) + list(known_names):
        if not needle:
            continue
        escaped = json.dumps(needle, ensure_ascii=True)[1:-1]
        for t in texts:
            if needle in t or escaped in t:
                leaks.append(needle)
                break
    if leaks:
        raise AssertionError(f"Raw PII leaked into payload: {sorted(set(leaks))[:10]}")
