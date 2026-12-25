"""Parser for Circular 78/2021 (as amended by Circular 32/2025) style Vietnamese e-invoice XML.

Structure handled (namespace-agnostic)::

    HDon
      DLHDon
        TTChung   (PBan, THDon, KHMSHDon, KHHDon, SHDon, NLap, DVTTe, TGia, GChu, TTKhac/TTin)
        NDHDon
          NBan    (Ten, MST, DChi, SDThoai, RiskStatus*)      *custom POC element
          NMua    (Ten, MST, DChi, HVTNMHang)
          DSHHDVu/HHDVu (STT, MHHDVu, THHDVu, DVTinh, SLuong, DGia, ThTien, TSuat, TThue)
          TToan   (TgTCThue, TgTThue, TgTTTBSo, TgTTTBChu)
      MCCQT

Only ``xml.etree.ElementTree`` from the stdlib is used.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

_PO_RE = re.compile(r"PO-\d{4}-\d{3}")


class InvoiceParseError(ValueError):
    pass


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(el: ET.Element | None, name: str) -> ET.Element | None:
    if el is None:
        return None
    for c in el:
        if _local(c.tag) == name:
            return c
    return None


def _find(el: ET.Element | None, path: str) -> ET.Element | None:
    cur = el
    for part in path.split("/"):
        cur = _child(cur, part)
        if cur is None:
            return None
    return cur


def _text(el: ET.Element | None, path: str, default: str | None = None) -> str | None:
    node = _find(el, path) if path else el
    if node is None or node.text is None:
        return default
    t = node.text.strip()
    return t if t != "" else default


def _num(value: str | None, default: int | float = 0) -> int | float:
    """Parse a numeric string; returns int when integral (VND has no minor unit)."""
    if value is None:
        return default
    s = value.strip().replace(" ", "")
    # Accept "1.234.567" (VN thousands) and "1,234,567.00"
    if s.count(".") > 1 and "," not in s:
        s = s.replace(".", "")
    s = s.replace(",", "")
    try:
        d = Decimal(s)
    except InvalidOperation as exc:
        raise InvoiceParseError(f"Not a number: {value!r}") from exc
    if d == d.to_integral_value():
        return int(d)
    return float(d)


def normalize_vat_rate(raw: str | None) -> int:
    """'0%', '8%', '10%', 'KCT', 'KKKNT', '8', '0.08' -> integer percent."""
    if raw is None:
        return 0
    s = raw.strip().upper().replace(" ", "")
    if s in {"", "KCT", "KKKNT", "KHAC", "KHÁC"}:
        return 0
    s = s.rstrip("%")
    try:
        v = Decimal(s.replace(",", "."))
    except InvalidOperation as exc:
        raise InvoiceParseError(f"Unknown VAT rate: {raw!r}") from exc
    if 0 < v < 1:
        v = v * 100
    return int(v.to_integral_value())


def _extra_fields(ttchung: ET.Element | None) -> dict[str, str]:
    out: dict[str, str] = {}
    ttkhac = _child(ttchung, "TTKhac")
    if ttkhac is None:
        return out
    for ttin in ttkhac:
        if _local(ttin.tag) != "TTin":
            continue
        k = _text(ttin, "TTruong")
        v = _text(ttin, "DLieu")
        if k:
            out[k] = v or ""
    return out


def parse_xml_string(xml_text: str | bytes, source_name: str | None = None) -> dict[str, Any]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise InvoiceParseError(f"Malformed XML in {source_name or '<string>'}: {exc}") from exc

    if _local(root.tag) != "HDon":
        raise InvoiceParseError(f"Root element must be HDon, got {_local(root.tag)}")
    dl = _child(root, "DLHDon")
    if dl is None:
        raise InvoiceParseError("Missing DLHDon")
    ttc = _child(dl, "TTChung")
    nd = _child(dl, "NDHDon")
    if ttc is None or nd is None:
        raise InvoiceParseError("Missing TTChung or NDHDon")

    symbol = _text(ttc, "KHHDon", "")
    number = _text(ttc, "SHDon", "")
    if not symbol or not number:
        raise InvoiceParseError("Missing KHHDon/SHDon")
    form = _text(ttc, "KHMSHDon", "")
    extras = _extra_fields(ttc)
    note = _text(ttc, "GChu") or _text(nd, "GChu") or ""

    po_ref = extras.get("SoPO") or None
    if not po_ref:
        m = _PO_RE.search(note)
        po_ref = m.group(0) if m else None

    nban = _child(nd, "NBan")
    nmua = _child(nd, "NMua")
    seller = {
        "seller_name": _text(nban, "Ten", ""),
        "seller_tax_code": _text(nban, "MST", ""),
        "seller_address": _text(nban, "DChi", ""),
        "risk_status": (_text(nban, "RiskStatus", "OK") or "OK").upper(),
    }
    buyer = {
        "buyer_company": _text(nmua, "Ten", ""),
        "buyer_tax_code": _text(nmua, "MST", ""),
    }

    lines = []
    ds = _child(nd, "DSHHDVu")
    for hh in (list(ds) if ds is not None else []):
        if _local(hh.tag) != "HHDVu":
            continue
        qty = _num(_text(hh, "SLuong"))
        price = _num(_text(hh, "DGia"))
        amount = _num(_text(hh, "ThTien"), default=qty * price)
        rate = normalize_vat_rate(_text(hh, "TSuat"))
        vat_txt = _text(hh, "TThue")
        vat = _num(vat_txt) if vat_txt is not None else round(amount * rate / 100)
        lines.append({
            "line_no": int(_num(_text(hh, "STT"), default=len(lines) + 1)),
            "sku_hint": _text(hh, "MHHDVu", ""),
            "item_name": _text(hh, "THHDVu", ""),
            "unit_label": _text(hh, "DVTinh", ""),
            "qty": qty,
            "unit_price_excl_vat": price,
            "line_total_excl_vat": amount,
            "vat_rate": rate,
            "vat_rate_raw": _text(hh, "TSuat", ""),
            "vat_amount": vat,
            "line_total_incl_vat": amount + vat,
        })

    tt = _child(nd, "TToan")
    total_excl = _num(_text(tt, "TgTCThue"), default=sum(l["line_total_excl_vat"] for l in lines))
    total_vat = _num(_text(tt, "TgTThue"), default=sum(l["vat_amount"] for l in lines))
    total_incl = _num(_text(tt, "TgTTTBSo"), default=total_excl + total_vat)

    calc_excl = sum(l["line_total_excl_vat"] for l in lines)
    calc_vat = sum(l["vat_amount"] for l in lines)
    warnings = []
    if calc_excl != total_excl:
        warnings.append(f"Line sum excl VAT {calc_excl} != TgTCThue {total_excl}")
    if calc_vat != total_vat:
        warnings.append(f"Line VAT sum {calc_vat} != TgTThue {total_vat}")
    if total_excl + total_vat != total_incl:
        warnings.append("TgTCThue + TgTThue != TgTTTBSo")

    return {
        "invoice_id": f"{symbol}-{number}",
        "invoice_form": form,
        "invoice_symbol": symbol,
        "invoice_number": number,
        "invoice_type": _text(ttc, "THDon", ""),
        "issue_date": _text(ttc, "NLap", ""),
        "currency": _text(ttc, "DVTTe", "VND"),
        "exchange_rate": _num(_text(ttc, "TGia"), default=1),
        "po_ref": po_ref,
        "note": note,
        "extra_fields": extras,
        "tax_authority_code": _text(root, "MCCQT"),
        **seller,
        **buyer,
        "lines": lines,
        "total_excl_vat": total_excl,
        "total_vat": total_vat,
        "total_incl_vat": total_incl,
        "total_in_words": _text(tt, "TgTTTBChu", ""),
        "validation_warnings": warnings,
        "source_file": source_name,
    }


def parse_file(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    data = p.read_bytes()
    parsed = parse_xml_string(data, source_name=p.name)
    parsed["raw_xml"] = data.decode("utf-8")
    return parsed


def parse_directory(directory: str | Path) -> list[dict[str, Any]]:
    return [parse_file(p) for p in sorted(Path(directory).glob("*.xml"))]


if __name__ == "__main__":  # pragma: no cover - manual inspection helper
    import json
    import sys

    import config

    target = sys.argv[1] if len(sys.argv) > 1 else config.XML_DIR
    tp = Path(target)
    results = [parse_file(tp)] if tp.is_file() else parse_directory(tp)
    for r in results:
        r.pop("raw_xml", None)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=2))
