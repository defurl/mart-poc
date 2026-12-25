"""Deterministic offline "manager copilot" router for the Z-Mart Demo POC.

Maps an English or Vietnamese question to one or more REAL analytics.py tool calls and
renders a short answer. Every number in the answer comes from a tool result - nothing is
hard-coded. The whole response is passed through pii_scrubber.scrub_payload before return.
"""
from __future__ import annotations

import re
import time
from typing import Any

import analytics
from analytics import fmt_vnd, normalize_text
from pii_scrubber import scrub_payload

DEMO_PROMPTS = {
    "en": [
        "Give me the morning briefing",
        "How did sales and margin do yesterday?",
        "Any supplier price spikes or overcharges?",
        "Show rejected or pending output e-invoices",
        "Which items are low on stock? Draft a reorder",
        "Any cash drawer variance by shift?",
        "Look up Coca-Cola",
        "Explain PO-2026-005",
    ],
    "vi": [
        "Tổng hợp nhanh sáng nay",
        "Doanh thu và lợi nhuận hôm qua thế nào?",
        "Đối soát hóa đơn: có lệch giá không?",
        "Hóa đơn đầu ra bị từ chối hoặc chờ duyệt",
        "Hàng nào sắp hết? Lên đơn đặt hàng",
        "Ca nào lệch két tiền?",
        "Tra cứu mì Hảo Hảo",
        "Kiểm tra PO-2026-009",
    ],
}

ID_RE = re.compile(r"\b(PO|INV)[\s\-_]*2026[\s\-_]*(\d{1,3})\b", re.IGNORECASE)

# Each entry: (intent, list of normalised (diacritic-free) phrases). Order = priority.
INTENT_KEYWORDS: list[tuple[str, list[str]]] = [
    ("daily_brief", ["daily brief", "briefing", "brief", "overview", "morning", "summary of today",
                     "tong hop nhanh", "tong hop", "tom tat", "bao cao sang", "tong quan"]),
    ("output_einvoices", ["output e invoice", "output invoice", "e invoices out", "mtt", "rejected", "pending",
                          "hoa don dau ra", "bi tu choi", "tu choi", "cho duyet", "may tinh tien"]),
    ("reconcile", ["price spike", "overcharge", "over charge", "qty mismatch", "quantity mismatch",
                   "missing xml", "missing invoice", "unit mismatch", "tax risk", "invoice", "invoices",
                   "reconcile", "reconciliation", "supplier", "doi soat", "lech gia", "thua so luong",
                   "thieu hoa don", "rui ro thue", "quy doi", "loc", "thung", "hoa don", "nha cung cap"]),
    ("stock", ["low stock", "stockout", "stock out", "reorder", "re order", "dead stock", "inventory",
               "out of stock", "running out", "ton kho", "sap het", "dat hang", "ton cham", "het hang",
               "nhap hang", "len don"]),
    ("shift", ["shift", "cash", "drawer", "variance", "till", "ket tien", "lech ket", "lech ca", "so quy",
               "ca lam", "giao ca"]),
    ("integration", ["integration", "setup", "set up", "kiotviet", "misa", "api", "mcp", "connect",
                     "tich hop", "ket noi", "cai dat"]),
    ("sales", ["sales", "revenue", "margin", "profit", "yesterday", "vat", "basket", "turnover",
               "doanh thu", "loi nhuan", "hom qua", "doanh so", "ban hang", "bien loi nhuan"]),
]

PRODUCT_KEYWORDS = [
    "coca", "coke", "pepsi", "red bull", "redbull", "sting", "aquafina", "lavie", "nuoc suoi", "tra xanh",
    "hao hao", "omachi", "mi", "vinamilk", "vnm", "th true", "milk", "sua", "chocopie", "oreo", "colgate",
    "pringles", "com nam", "banh mi", "ca phe", "coffee", "nescafe", "g7", "kit kat", "lay s", "sunlight",
    "omo", "tissue", "khan giay", "bia", "beer", "tiger", "heineken", "c2", "number 1", "revive", "yakult",
]
PRODUCT_TRIGGERS = ["lookup", "look up", "tra cuu", "product", "san pham", "price of", "gia ban", "sku"]

ANOMALY_KEYWORDS: list[tuple[str, list[str]]] = [
    ("PRICE_SPIKE", ["price spike", "overcharge", "over charge", "lech gia", "tang gia", "price"]),
    ("QTY_MISMATCH", ["qty mismatch", "quantity", "thua so luong", "so luong"]),
    ("MISSING_XML", ["missing xml", "missing invoice", "thieu hoa don", "missing"]),
    ("UNIT_MISMATCH_WARNING", ["unit mismatch", "unit", "quy doi", "loc", "thung", "don vi"]),
    ("TAX_RISK", ["tax risk", "rui ro thue", "tax"]),
]


def _has(norm: str, phrase: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", norm) is not None


def _any(norm: str, phrases: list[str]) -> bool:
    return any(_has(norm, p) for p in phrases)


def _t(lang: str, en: str, vi: str) -> str:
    return vi if lang == "vi" else en


class _Trace:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def call(self, tool: str, arguments: dict | None = None) -> dict:
        args = dict(arguments or {})
        t0 = time.perf_counter()
        try:
            result = analytics.call_tool(tool, args)
        except Exception as exc:  # ToolArgumentError or unexpected - never leak a traceback
            result = {"ok": False, "tool": tool, "data": {}, "highlights": [str(exc)], "error": "tool_error"}
        ms = round((time.perf_counter() - t0) * 1000, 1)
        self.calls.append({
            "tool": tool, "arguments": args, "duration_ms": ms, "ok": bool(result.get("ok")),
            "pii_scrubbed": bool(result.get("pii_scrubbed", True)),
            "result_preview": (result.get("highlights") or [])[:2],
        })
        return result


def _detect(norm: str) -> str:
    for intent, phrases in INTENT_KEYWORDS:
        if _any(norm, phrases):
            return intent
    return ""


def _product_query(norm: str) -> str | None:
    for kw in sorted(PRODUCT_KEYWORDS, key=len, reverse=True):
        if _has(norm, kw):
            return kw
    if _any(norm, PRODUCT_TRIGGERS):
        q = norm
        for trig in PRODUCT_TRIGGERS:
            q = re.sub(rf"(?<![a-z0-9]){re.escape(trig)}(?![a-z0-9])", " ", q)
        q = re.sub(r"\s+", " ", q).strip()
        return q or None
    return None


# --------------------------------------------------------------------------- renderers
def _sales_kpis(lang: str, d: dict) -> list[dict]:
    y = d.get("yesterday") or {}
    chg = (y.get("vs_same_weekday_last_week") or {}).get("change_pct")
    return [
        {"label": _t(lang, "Revenue (incl. VAT)", "Doanh thu (gồm VAT)"), "value": fmt_vnd(d["revenue_incl_vat"]), "tone": "neutral"},
        {"label": _t(lang, "Gross margin", "Biên lợi nhuận gộp"), "value": f"{d['gross_margin_pct']}%", "tone": "good"},
        {"label": _t(lang, "Yesterday", "Hôm qua"), "value": fmt_vnd(y.get("revenue_incl_vat", 0)),
         "tone": "bad" if (chg or 0) < 0 else "good"},
        {"label": _t(lang, "Orders", "Số đơn"), "value": f"{d['order_count']:,}", "tone": "neutral"},
    ]


def _sales_text(lang: str, d: dict) -> str:
    p, y = d["period"], d.get("yesterday") or {}
    chg = (y.get("vs_same_weekday_last_week") or {}).get("change_pct")
    chg_txt = f" ({chg:+}% vs same weekday last week)" if chg is not None else ""
    chg_vi = f" ({chg:+}% so với cùng thứ tuần trước)" if chg is not None else ""
    return _t(
        lang,
        f"Sales {p['date_from']} → {p['date_to']}: {fmt_vnd(d['revenue_incl_vat'])} incl. VAT "
        f"({fmt_vnd(d['revenue_excl_vat'])} excl. VAT, VAT {fmt_vnd(d['vat_total'])}). Gross profit "
        f"{fmt_vnd(d['gross_profit_excl_vat'])} = {d['gross_margin_pct']}% margin on {d['order_count']:,} orders. "
        f"Yesterday ({y.get('date')}): {fmt_vnd(y.get('revenue_incl_vat', 0))} from {y.get('orders', 0)} orders, "
        f"margin {y.get('gross_margin_pct')}%{chg_txt}.",
        f"Doanh thu {p['date_from']} → {p['date_to']}: {fmt_vnd(d['revenue_incl_vat'])} gồm VAT "
        f"({fmt_vnd(d['revenue_excl_vat'])} chưa VAT, VAT {fmt_vnd(d['vat_total'])}). Lợi nhuận gộp "
        f"{fmt_vnd(d['gross_profit_excl_vat'])} = biên {d['gross_margin_pct']}% trên {d['order_count']:,} đơn. "
        f"Hôm qua ({y.get('date')}): {fmt_vnd(y.get('revenue_incl_vat', 0))} từ {y.get('orders', 0)} đơn, "
        f"biên {y.get('gross_margin_pct')}%{chg_vi}.",
    )


def _recon_rows(rows: list[dict]) -> list[list]:
    return [[r["po_id"], r.get("invoice_id") or "—", r.get("supplier_name"), r["status"],
             fmt_vnd(r.get("exposure_incl_vat", 0)), r.get("explanation", "")]
            for r in rows if r.get("status") != "MATCHED"]


def _recon_text(lang: str, d: dict) -> str:
    s = d["summary"]
    flagged = [r for r in d["rows"] if r.get("status") != "MATCHED"]
    lines = "; ".join(f"{r['po_id']} {r['status']}" + (f" {fmt_vnd(r['exposure_incl_vat'])}" if r.get("exposure_incl_vat") else "")
                      for r in flagged)
    return _t(
        lang,
        f"3-way match: {s['flagged']} of {s['po_count']} POs need attention ({lines}). Potential overcharge "
        f"{fmt_vnd(s['overcharge_incl_vat'])} incl. VAT; input VAT at risk {fmt_vnd(s['unclaimable_input_vat_vnd'])} "
        f"(missing XML) + {fmt_vnd(s['tax_risk_input_vat_vnd'])} (risky supplier).",
        f"Đối soát 3 chiều: {s['flagged']}/{s['po_count']} PO cần xử lý ({lines}). Có thể bị tính thừa "
        f"{fmt_vnd(s['overcharge_incl_vat'])} gồm VAT; VAT đầu vào có rủi ro {fmt_vnd(s['unclaimable_input_vat_vnd'])} "
        f"(thiếu XML) + {fmt_vnd(s['tax_risk_input_vat_vnd'])} (NCC rủi ro thuế).",
    )


def _out_text(lang: str, o: dict) -> str:
    c = o["counts"]
    rej, pen = c.get("REJECTED", {}).get("count", 0), c.get("PENDING", {}).get("count", 0)
    return _t(
        lang,
        f"Output e-invoices ({o['label']}, symbol {o['symbol']}): {o['total']:,} issued, "
        f"{o['accepted_rate_pct']}% accepted, {rej} REJECTED and {pen} PENDING — fix and re-submit today.",
        f"Hóa đơn đầu ra (ký hiệu {o['symbol']}): {o['total']:,} hóa đơn, {o['accepted_rate_pct']}% được CQT chấp nhận, "
        f"{rej} BỊ TỪ CHỐI và {pen} ĐANG CHỜ — cần xử lý và gửi lại trong ngày.",
    )


def _stock_text(lang: str, d: dict) -> str:
    s = d["summary"]
    risk = [i for i in d["items"] if i["status"] == "stockout_risk"]
    names = ", ".join(f"{i['product_name']} ({i['days_cover']}d)" for i in sorted(risk, key=lambda x: x["days_cover"]))
    return _t(
        lang,
        f"{s['stockout_risk']} of {s['total_skus']} SKUs at stockout risk (≤ {d['params']['days_cover']} days cover): {names}. "
        f"{s['dead_stock']} dead-stock SKUs tie up {fmt_vnd(s['dead_stock_capital_incl_vat'])}; revenue at risk "
        f"{fmt_vnd(s['daily_revenue_at_risk_incl_vat'])}/day.",
        f"{s['stockout_risk']}/{s['total_skus']} mã hàng sắp hết (≤ {d['params']['days_cover']} ngày): {names}. "
        f"{s['dead_stock']} mã tồn chậm giữ {fmt_vnd(s['dead_stock_capital_incl_vat'])} vốn; doanh thu có nguy cơ mất "
        f"{fmt_vnd(s['daily_revenue_at_risk_incl_vat'])}/ngày.",
    )


def _stock_rows(d: dict) -> list[list]:
    return [[i["sku"], i["product_name"], i["status"], i["stock_breakdown"], i["velocity_per_day"], i["days_cover"]]
            for i in sorted(d["items"], key=lambda x: x["days_cover"]) if i["status"] != "healthy"]


# --------------------------------------------------------------------------- intents
def _intent_invoice(lang, tr, inv_id):
    r = tr.call("get_invoice_xml_detail", {"invoice_id": inv_id})
    d = r.get("data") or {}
    if not r.get("ok"):
        ans = _t(lang, f"No purchase order or invoice found for {inv_id}.", f"Không tìm thấy PO hoặc hóa đơn {inv_id}.")
        return ans, [], None
    ex = d.get("exposure") or {}
    ans = _t(lang, f"{d.get('po_id')} / {d.get('invoice_id') or 'no XML'}: {d.get('status')} ({d.get('severity')}). {d.get('explanation')}",
             f"{d.get('po_id')} / {d.get('invoice_id') or 'chưa có XML'}: {d.get('status')} ({d.get('severity')}). {d.get('explanation')}")
    kpis = [
        {"label": _t(lang, "Status", "Trạng thái"), "value": d.get("status"), "tone": "good" if d.get("severity") == "ok" else "bad"},
        {"label": _t(lang, "Exposure (incl. VAT)", "Chênh lệch (gồm VAT)"), "value": fmt_vnd(ex.get("exposure_incl_vat", 0)),
         "tone": "bad" if ex.get("exposure_incl_vat") else "neutral"},
        {"label": _t(lang, "Unclaimable input VAT", "VAT không được khấu trừ"), "value": fmt_vnd(ex.get("unclaimable_input_vat_vnd", 0)),
         "tone": "bad" if ex.get("unclaimable_input_vat_vnd") else "neutral"},
    ]
    comps = d.get("line_comparisons") or []
    rows = [[c.get("sku"), c.get("product_name"), c.get("po_qty_received", c.get("po_qty")), c.get("xml_qty"),
             c.get("price_delta_pct"), ", ".join(c.get("flags") or [])] for c in comps]
    table = {"title": _t(lang, "PO ↔ XML line comparison", "So sánh dòng PO ↔ XML"),
             "columns": ["SKU", _t(lang, "Product", "Sản phẩm"), "PO qty", "XML qty", "Δ price %", "Flags"], "rows": rows}
    return ans, kpis, table


def _intent_daily_brief(lang, tr):
    s = tr.call("get_sales_summary", {})["data"]
    r = tr.call("reconcile_invoices", {})["data"]
    l = tr.call("get_low_stock_risks", {})["data"]
    rs, ls, o = r["summary"], l["summary"], r["output_einvoices"]
    ans = "\n".join([_sales_text(lang, s), _recon_text(lang, r), _stock_text(lang, l), _out_text(lang, o)])
    kpis = _sales_kpis(lang, s)[:3] + [
        {"label": _t(lang, "Flagged POs", "PO cần xử lý"), "value": str(rs["flagged"]), "tone": "bad" if rs["flagged"] else "good"},
        {"label": _t(lang, "Overcharge", "Tính thừa"), "value": fmt_vnd(rs["overcharge_incl_vat"]), "tone": "bad"},
        {"label": _t(lang, "Stockout risks", "Sắp hết hàng"), "value": str(ls["stockout_risk"]), "tone": "warn"},
    ]
    rows = [["invoice", x[0], x[3], x[4]] for x in _recon_rows(r["rows"])]
    rows += [["stock", x[0] + " " + x[1], x[2], f"{x[5]}d"] for x in _stock_rows(l) if x[2] == "stockout_risk"]
    table = {"title": _t(lang, "Today's priorities", "Việc cần làm hôm nay"),
             "columns": [_t(lang, "Area", "Mảng"), _t(lang, "Item", "Mục"), _t(lang, "Status", "Trạng thái"), _t(lang, "Impact", "Ảnh hưởng")],
             "rows": rows}
    return ans, kpis, table


def _intent_sales(lang, tr, norm):
    args = {"days": 7} if _any(norm, ["week", "7 days", "tuan", "7 ngay"]) else {}
    d = tr.call("get_sales_summary", args)["data"]
    rows = [[c["category"], fmt_vnd(c["revenue_incl_vat"]), f"{c['gross_margin_pct']}%", f"{c['share_of_revenue_pct']}%"]
            for c in d["category_margins"]]
    table = {"title": _t(lang, "Category margins", "Biên lợi nhuận theo ngành hàng"),
             "columns": [_t(lang, "Category", "Ngành hàng"), _t(lang, "Revenue", "Doanh thu"), _t(lang, "Margin", "Biên"), _t(lang, "Share", "Tỷ trọng")],
             "rows": rows}
    vat = ", ".join(f"{v.get('vat_rate')}%: {fmt_vnd(v.get('vat_amount', v.get('vat_total', 0)))}" for v in d.get("vat_breakdown", []))
    ans = _sales_text(lang, d) + (" " + _t(lang, f"VAT split — {vat}.", f"Cơ cấu VAT — {vat}.") if vat else "")
    return ans, _sales_kpis(lang, d), table


def _intent_reconcile(lang, tr, norm):
    d = tr.call("reconcile_invoices", {})["data"]
    s = d["summary"]
    ans = _recon_text(lang, d)
    wanted = next((st for st, kws in ANOMALY_KEYWORDS if _any(norm, kws)), None)
    if wanted:
        row = next((r for r in d["rows"] if r["status"] == wanted), None)
        if row:
            det = tr.call("get_invoice_xml_detail", {"invoice_id": row["po_id"]})["data"]
            ans += "\n" + _t(lang, f"Detail — {det.get('po_id')}: {det.get('explanation')}",
                             f"Chi tiết — {det.get('po_id')}: {det.get('explanation')}")
    kpis = [
        {"label": _t(lang, "Flagged POs", "PO cần xử lý"), "value": f"{s['flagged']}/{s['po_count']}", "tone": "bad"},
        {"label": _t(lang, "Overcharge (incl. VAT)", "Tính thừa (gồm VAT)"), "value": fmt_vnd(s["overcharge_incl_vat"]), "tone": "bad"},
        {"label": _t(lang, "Input VAT at risk", "VAT đầu vào rủi ro"),
         "value": fmt_vnd(s["unclaimable_input_vat_vnd"] + s["tax_risk_input_vat_vnd"]), "tone": "warn"},
    ]
    table = {"title": _t(lang, "Flagged purchase orders", "PO bị gắn cờ"),
             "columns": ["PO", "XML", _t(lang, "Supplier", "Nhà cung cấp"), _t(lang, "Status", "Trạng thái"),
                         _t(lang, "Exposure", "Chênh lệch"), _t(lang, "Explanation", "Giải thích")],
             "rows": _recon_rows(d["rows"])}
    return ans, kpis, table


def _intent_output(lang, tr):
    o = tr.call("reconcile_invoices", {})["data"]["output_einvoices"]
    c = o["counts"]
    kpis = [{"label": k, "value": f"{v['count']:,}", "tone": {"ACCEPTED": "good", "PENDING": "warn"}.get(k, "bad")}
            for k, v in c.items()]
    rows = [[f["einvoice_id"], f["order_id"], f["issue_date"], f["status"], fmt_vnd(f["total_incl_vat"]),
             f.get("error_reason") or "", f.get("recommended_action") or ""] for f in o["flagged"]]
    table = {"title": _t(lang, "Rejected / pending output e-invoices", "Hóa đơn đầu ra bị từ chối / đang chờ"),
             "columns": ["E-invoice", _t(lang, "Order", "Đơn"), _t(lang, "Date", "Ngày"), _t(lang, "Status", "Trạng thái"),
                         _t(lang, "Amount", "Số tiền"), _t(lang, "Reason", "Lý do"), _t(lang, "Action", "Hành động")],
             "rows": rows}
    return _out_text(lang, o), kpis, table


def _intent_stock(lang, tr, norm):
    d = tr.call("get_low_stock_risks", {})["data"]
    s = d["summary"]
    ans = _stock_text(lang, d)
    kpis = [
        {"label": _t(lang, "Stockout risk", "Sắp hết"), "value": str(s["stockout_risk"]), "tone": "bad"},
        {"label": _t(lang, "Dead stock", "Tồn chậm"), "value": str(s["dead_stock"]), "tone": "warn"},
        {"label": _t(lang, "Dead-stock capital", "Vốn tồn chậm"), "value": fmt_vnd(s["dead_stock_capital_incl_vat"]), "tone": "warn"},
    ]
    table = {"title": _t(lang, "Stock risks", "Rủi ro tồn kho"),
             "columns": ["SKU", _t(lang, "Product", "Sản phẩm"), _t(lang, "Status", "Trạng thái"), _t(lang, "Stock", "Tồn"),
                      _t(lang, "Units/day", "SL/ngày"), _t(lang, "Days cover", "Số ngày đủ bán")],
             "rows": _stock_rows(d)}
    if _any(norm, ["reorder", "re order", "order", "draft", "dat hang", "len don", "nhap hang", "po"]):
        r = tr.call("draft_reorder_sheet", {})["data"]
        t = r["totals"]
        ans += "\n" + _t(lang, f"Draft reorder ({r['target_days_cover']} days cover): {t['lines']} lines across {t['suppliers']} suppliers, "
                               f"{fmt_vnd(t['total_incl_vat'])} incl. VAT — DRAFT, needs owner approval.",
                         f"Nháp đơn đặt hàng ({r['target_days_cover']} ngày): {t['lines']} dòng, {t['suppliers']} NCC, "
                         f"{fmt_vnd(t['total_incl_vat'])} gồm VAT — BẢN NHÁP, cần chủ cửa hàng duyệt.")
        kpis.append({"label": _t(lang, "Reorder draft", "Nháp đặt hàng"), "value": fmt_vnd(t["total_incl_vat"]), "tone": "neutral"})
        rows = [[sup["supplier_name"], ln.get("product_name"), f"{ln.get('order_packs')} {ln.get('purchase_unit')}",
                 ln.get("rounding_note", ""), fmt_vnd(ln.get("line_total_incl_vat", 0))]
                for sup in r["suppliers"] for ln in sup["lines"]]
        table = {"title": _t(lang, "Draft reorder sheet (needs approval)", "Nháp đơn đặt hàng (cần duyệt)"),
                 "columns": [_t(lang, "Supplier", "NCC"), _t(lang, "Product", "Sản phẩm"), _t(lang, "Order", "Đặt"),
                             _t(lang, "Rounding", "Làm tròn"), _t(lang, "Total", "Thành tiền")], "rows": rows}
    return ans, kpis, table


def _intent_shift(lang, tr, norm):
    args = {"days": 7} if _any(norm, ["week", "tuan"]) else {}
    d = tr.call("get_shift_cashflow", args)["data"]
    s = d["summary"]
    vs = "; ".join(f"{v['shift_date']} {v['shift_type']} {v['variance_vnd']:+,} ₫ ({v['staff_masked']})" for v in s["variance_shifts"])
    ans = _t(lang,
             f"{s['shift_count']} shifts: {s['balanced']} balanced, {s['with_variance']} with cash variance — {vs or 'none'}. "
             f"Net variance {fmt_vnd(s['net_variance_vnd'])}; cash share {s['cash_share_pct']}%.",
             f"{s['shift_count']} ca: {s['balanced']} khớp, {s['with_variance']} lệch két — {vs or 'không có'}. "
             f"Lệch ròng {fmt_vnd(s['net_variance_vnd'])}; tỷ trọng tiền mặt {s['cash_share_pct']}%.")
    kpis = [
        {"label": _t(lang, "Shortage", "Thiếu"), "value": fmt_vnd(s["shortage_total_vnd"]), "tone": "bad"},
        {"label": _t(lang, "Overage", "Thừa"), "value": fmt_vnd(s["overage_total_vnd"]), "tone": "warn"},
        {"label": _t(lang, "Net variance", "Lệch ròng"), "value": fmt_vnd(s["net_variance_vnd"]), "tone": "bad" if s["net_variance_vnd"] else "good"},
    ]
    rows = [[v["shift_id"], v["shift_date"], v["shift_type"], v["staff_masked"], fmt_vnd(v["expected_cash_vnd"]),
             fmt_vnd(v["counted_cash_vnd"]), fmt_vnd(v["variance_vnd"]), v.get("note") or ""] for v in s["variance_shifts"]]
    table = {"title": _t(lang, "Shifts with cash variance", "Ca lệch két"),
             "columns": [_t(lang, "Shift", "Ca"), _t(lang, "Date", "Ngày"), _t(lang, "Type", "Loại"), _t(lang, "Staff", "NV"),
                         _t(lang, "Expected", "Dự kiến"), _t(lang, "Counted", "Thực đếm"), _t(lang, "Variance", "Lệch"), _t(lang, "Note", "Ghi chú")],
             "rows": rows}
    return ans, kpis, table


def _intent_integration(lang, tr):
    d = tr.call("get_integration_status", {})["data"]
    ans = _t(lang, f"Mode: {d['mode']}. MCP server '{d['mcp']['server_name']}' exposes {len(d['mcp']['tools'])} tools over {d['mcp']['transport']}. "
                   f"KiotViet ready: {d['kiotviet']['ready']}; MISA meInvoice ready: {d['misa_meinvoice']['ready']}. PII scrubbing: {d['pii']['scrubbing']}.",
             f"Chế độ: {d['mode']}. MCP server '{d['mcp']['server_name']}' có {len(d['mcp']['tools'])} công cụ qua {d['mcp']['transport']}. "
                   f"KiotViet sẵn sàng: {d['kiotviet']['ready']}; MISA meInvoice sẵn sàng: {d['misa_meinvoice']['ready']}. Ẩn danh PII: {d['pii']['scrubbing']}.")
    kpis = [{"label": "KiotViet", "value": d["kiotviet"]["current"], "tone": "warn"},
            {"label": "MISA meInvoice", "value": d["misa_meinvoice"]["current"], "tone": "warn"},
            {"label": "MCP tools", "value": str(len(d["mcp"]["tools"])), "tone": "good"}]
    table = {"title": _t(lang, "Migration checklist", "Các bước chuyển sang dữ liệu thật"), "columns": ["#", _t(lang, "Step", "Bước")],
             "rows": [[i + 1, step] for i, step in enumerate(d.get("migration_checklist", []))]}
    return ans, kpis, table


def _intent_product(lang, tr, query):
    r = tr.call("get_product_detail", {"query": query})
    d = r.get("data") or {}
    m = d.get("match")
    if not m:
        alts = ", ".join(a.get("product_name", "") for a in d.get("alternatives", []))
        return _t(lang, f"No product matched '{query}'. {('Try: ' + alts) if alts else ''}",
                  f"Không tìm thấy sản phẩm '{query}'. {('Gợi ý: ' + alts) if alts else ''}"), [], None
    st, pr, sa = m["stock"], m["pricing"], m["sales_21d"]
    ans = _t(lang,
             f"{m['product_name']} ({m['sku']}, {m['units']['conversion']}): retail {fmt_vnd(pr['retail_incl_vat'])}, cost "
             f"{fmt_vnd(pr['cost_excl_vat'])} excl. VAT, unit margin {pr['unit_margin_pct']}%. Stock {st['stock_breakdown']} = "
             f"{st['days_cover']} days cover ({st['status']}). Last 21 days: {sa['units']} units, {fmt_vnd(sa['revenue_incl_vat'])}.",
             f"{m['product_name']} ({m['sku']}, {m['units']['conversion']}): giá bán {fmt_vnd(pr['retail_incl_vat'])}, giá vốn "
             f"{fmt_vnd(pr['cost_excl_vat'])} chưa VAT, biên {pr['unit_margin_pct']}%. Tồn {st['stock_breakdown']} = "
             f"{st['days_cover']} ngày ({st['status']}). 21 ngày qua: {sa['units']} đơn vị, {fmt_vnd(sa['revenue_incl_vat'])}.")
    kpis = [{"label": _t(lang, "Retail", "Giá bán"), "value": fmt_vnd(pr["retail_incl_vat"]), "tone": "neutral"},
            {"label": _t(lang, "Unit margin", "Biên"), "value": f"{pr['unit_margin_pct']}%", "tone": "good"},
            {"label": _t(lang, "Days cover", "Số ngày đủ bán"), "value": str(st["days_cover"]),
             "tone": "bad" if st["status"] == "stockout_risk" else "neutral"}]
    rows = [[h.get("po_id"), h.get("invoice_id") or "—", h.get("received_date"), h.get("po_status", h.get("status", ""))]
            for h in m.get("cost_history", [])]
    table = {"title": _t(lang, "Purchase history", "Lịch sử nhập hàng"),
             "columns": ["PO", "XML", _t(lang, "Received", "Ngày nhận"), _t(lang, "Status", "Trạng thái")], "rows": rows}
    return ans, kpis, table


def _intent_fallback(lang, tr):
    d = tr.call("get_sales_summary", {})["data"]
    ask = "; ".join(DEMO_PROMPTS["vi" if lang == "vi" else "en"])
    ans = _sales_text(lang, d) + "\n" + _t(lang, f"You can ask: {ask}.", f"Bạn có thể hỏi: {ask}.")
    return ans, _sales_kpis(lang, d), None


FOLLOW_UPS = {
    "invoice": (["Any supplier price spikes or overcharges?", "Give me the morning briefing"],
                ["Đối soát hóa đơn: có lệch giá không?", "Tổng hợp nhanh sáng nay"]),
    "daily_brief": (["Explain PO-2026-003", "Which items are low on stock? Draft a reorder", "Any cash drawer variance by shift?"],
                    ["Kiểm tra PO-2026-003", "Hàng nào sắp hết? Lên đơn đặt hàng", "Ca nào lệch két tiền?"]),
    "sales": (["Give me the morning briefing", "Look up Coca-Cola"], ["Tổng hợp nhanh sáng nay", "Tra cứu Coca"]),
    "reconcile": (["Explain PO-2026-009", "Show rejected or pending output e-invoices"],
                  ["Kiểm tra PO-2026-009", "Hóa đơn đầu ra bị từ chối hoặc chờ duyệt"]),
    "output_einvoices": (["Any supplier price spikes or overcharges?"], ["Đối soát hóa đơn: có lệch giá không?"]),
    "stock": (["Draft a reorder sheet", "Look up Coca-Cola"], ["Lên đơn đặt hàng", "Tra cứu Coca"]),
    "shift": (["How did sales and margin do yesterday?"], ["Doanh thu và lợi nhuận hôm qua thế nào?"]),
    "integration": (["Give me the morning briefing"], ["Tổng hợp nhanh sáng nay"]),
    "product": (["Which items are low on stock? Draft a reorder"], ["Hàng nào sắp hết? Lên đơn đặt hàng"]),
    "fallback": (["Give me the morning briefing", "Any supplier price spikes or overcharges?"],
                 ["Tổng hợp nhanh sáng nay", "Đối soát hóa đơn: có lệch giá không?"]),
}


def answer_manager_query(message: str, lang: str = "en") -> dict:
    lang = "vi" if str(lang or "").lower().startswith("vi") else "en"
    message = str(message or "").strip()[:500]
    norm = normalize_text(message)
    tr = _Trace()

    m = ID_RE.search(message)
    if m:
        intent = "invoice"
        ans, kpis, table = _intent_invoice(lang, tr, f"{m.group(1).upper()}-2026-{int(m.group(2)):03d}")
    else:
        intent = _detect(norm)
        pq = _product_query(norm)
        if intent in ("", "sales") and pq:
            intent = "product"
        if intent == "daily_brief":
            ans, kpis, table = _intent_daily_brief(lang, tr)
        elif intent == "output_einvoices":
            ans, kpis, table = _intent_output(lang, tr)
        elif intent == "reconcile":
            ans, kpis, table = _intent_reconcile(lang, tr, norm)
        elif intent == "stock":
            ans, kpis, table = _intent_stock(lang, tr, norm)
        elif intent == "shift":
            ans, kpis, table = _intent_shift(lang, tr, norm)
        elif intent == "integration":
            ans, kpis, table = _intent_integration(lang, tr)
        elif intent == "product":
            ans, kpis, table = _intent_product(lang, tr, pq)
        elif intent == "sales":
            ans, kpis, table = _intent_sales(lang, tr, norm)
        else:
            intent = "fallback"
            ans, kpis, table = _intent_fallback(lang, tr)

    fu = FOLLOW_UPS.get(intent, FOLLOW_UPS["fallback"])
    out: dict[str, Any] = {
        "ok": True, "lang": lang, "intent": intent, "answer": ans, "summary_kpis": kpis,
        "table": table or {"title": "", "columns": [], "rows": []}, "tool_calls": tr.calls,
        "follow_ups": fu[1] if lang == "vi" else fu[0], "pii_scrubbed": True, "mode": "deterministic_offline",
    }
    return scrub_payload(out)
