"""Deterministic analytics core - the single source of truth for MCP, web API and chat router.

Every public tool returns the envelope::

    {ok, tool, computed_at, source_mode: "synthetic_poc", currency: "VND",
     pii_scrubbed: True, data, highlights}

and passes through ``pii_scrubber.scrub_payload`` before leaving this module.

Money conventions
-----------------
* All amounts are integer VND (no minor unit).
* Revenue is reported both *incl.* and *excl.* VAT.
* **Gross profit and gross margin % are computed on an excl-VAT basis**
  (``revenue_excl_vat - cogs_excl_vat``) / ``revenue_excl_vat``, because output VAT is a
  liability to the tax authority, not store income, and input VAT is reclaimable.
"""
from __future__ import annotations

import math
import os
import re
import sqlite3
import unicodedata
from datetime import date, datetime, timedelta
from typing import Any, Callable

import config
import misa_xml_parser
from pii_scrubber import mask_customer, mask_staff, scrub_payload, scrub_xml_text

ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
STATUS_PRIORITY = [
    "MISSING_XML", "PRICE_SPIKE", "QTY_MISMATCH", "TAX_RISK", "UNIT_MISMATCH_WARNING",
    "UNORDERED_ITEM", "LINE_NOT_BILLED", "PRICE_DROP", "AWAITING_XML", "MATCHED",
]
SEVERITY = {
    "MISSING_XML": "critical", "PRICE_SPIKE": "critical", "QTY_MISMATCH": "critical",
    "TAX_RISK": "warning", "UNIT_MISMATCH_WARNING": "warning", "UNORDERED_ITEM": "warning",
    "LINE_NOT_BILLED": "warning", "PRICE_DROP": "info", "AWAITING_XML": "info", "MATCHED": "ok",
}


# =========================================================================== infrastructure
class ToolArgumentError(ValueError):
    """Raised for invalid tool arguments (maps to HTTP 400 / JSON-RPC -32602)."""


def _connect() -> sqlite3.Connection:
    if not config.DB_PATH.exists():
        raise RuntimeError(f"Database not found at {config.DB_PATH}. Run: python seed_data.py")
    conn = sqlite3.connect(f"file:{config.DB_PATH.as_posix()}?mode=ro", uri=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _envelope(tool: str, data: Any, highlights: list[str] | None = None, ok: bool = True,
              error: str | None = None) -> dict:
    env = {
        "ok": ok, "tool": tool, "computed_at": _now(), "source_mode": config.SOURCE_MODE,
        "currency": config.CURRENCY, "pii_scrubbed": True, "data": data, "highlights": highlights or [],
    }
    if error:
        env["error"] = error
    return scrub_payload(env)


def _pct(num: float, den: float, nd: int = 2) -> float:
    return round(num * 100.0 / den, nd) if den else 0.0


def fmt_vnd(n: int | float) -> str:
    n = int(round(n))
    return f"{'-' if n < 0 else ''}{abs(n):,} ₫"


def _parse_date(value: Any, field: str) -> str:
    if not isinstance(value, str) or not ISO_DATE_RE.match(value):
        raise ToolArgumentError(f"{field} must be YYYY-MM-DD, got {value!r}")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise ToolArgumentError(f"{field} is not a valid date: {value!r}") from exc


def resolve_range(date_from: str | None = None, date_to: str | None = None, days: Any = None) -> tuple[str, str]:
    """Resolve an inclusive [from, to] window. ``days`` counts back from date_to (default DATA_END)."""
    end = _parse_date(date_to, "date_to") if date_to else config.DATA_END
    if days is not None and not date_from:
        try:
            d = int(days)
        except (TypeError, ValueError) as exc:
            raise ToolArgumentError(f"days must be an integer, got {days!r}") from exc
        if not 1 <= d <= 366:
            raise ToolArgumentError("days must be between 1 and 366")
        start = (date.fromisoformat(end) - timedelta(days=d - 1)).isoformat()
    else:
        start = _parse_date(date_from, "date_from") if date_from else config.DATA_START
    if start > end:
        raise ToolArgumentError(f"date_from {start} is after date_to {end}")
    return start, end


def _num_arg(value: Any, field: str, lo: float, hi: float, default: float) -> float:
    if value is None or value == "":
        return default
    try:
        v = float(value)
    except (TypeError, ValueError) as exc:
        raise ToolArgumentError(f"{field} must be a number, got {value!r}") from exc
    if math.isnan(v) or not lo <= v <= hi:
        raise ToolArgumentError(f"{field} must be between {lo:g} and {hi:g}")
    return v


def _products(conn) -> dict[str, dict]:
    rows = conn.execute("""SELECT p.*, s.name AS supplier_name, s.lead_time_days, s.risk_status AS supplier_risk
                           FROM products p JOIN suppliers s USING (supplier_id) ORDER BY p.sku""").fetchall()
    return {r["sku"]: dict(r) for r in rows}


def units_per_label(p: dict, label: str | None) -> int | None:
    if not label:
        return None
    lab = label.strip().lower()
    if lab == p["purchase_unit"].lower():
        return p["units_per_purchase_unit"]
    if p.get("sub_unit") and lab == p["sub_unit"].lower():
        return p["units_per_sub_pack"]
    if lab == p["sale_unit"].lower():
        return 1
    return None


def unit_conversion_text(p: dict) -> str:
    base = f"1 {p['purchase_unit']} = {p['units_per_purchase_unit']} {p['sale_unit']}"
    if p.get("sub_unit") and p.get("units_per_sub_pack"):
        n_sub = p["units_per_purchase_unit"] // p["units_per_sub_pack"]
        base += f" = {n_sub} {p['sub_unit']} × {p['units_per_sub_pack']} {p['sale_unit']}"
    return base


def _velocity_window() -> tuple[str, str]:
    end = date.fromisoformat(config.DATA_END)
    return (end - timedelta(days=config.VELOCITY_WINDOW_DAYS - 1)).isoformat(), end.isoformat()


def _units_sold(conn, start: str, end: str) -> dict[str, int]:
    rows = conn.execute("""SELECT l.sku, SUM(l.qty_units) FROM sales_lines l JOIN sales_orders o USING (order_id)
                           WHERE o.order_date BETWEEN ? AND ? GROUP BY l.sku""", (start, end)).fetchall()
    return {r[0]: r[1] for r in rows}


def _stock_rows(conn, days_cover: float = config.DEFAULT_DAYS_COVER) -> list[dict]:
    prods = _products(conn)
    ws, we = _velocity_window()
    sold = _units_sold(conn, ws, we)
    out = []
    for sku, p in prods.items():
        units = sold.get(sku, 0)
        vel = units / config.VELOCITY_WINDOW_DAYS
        cover = (p["stock_units"] / vel) if vel > 0 else None
        if cover is None or cover > config.DEAD_STOCK_DAYS:
            status = "dead_stock"
        elif cover <= days_cover:
            status = "stockout_risk"
        else:
            status = "healthy"
        packs, loose = divmod(p["stock_units"], p["units_per_purchase_unit"])
        out.append({
            "sku": sku, "product_name": p["name"], "short_pos_name": p["short_pos_name"], "category": p["category"],
            "supplier_id": p["supplier_id"], "supplier_name": p["supplier_name"], "lead_time_days": p["lead_time_days"],
            "purchase_unit": p["purchase_unit"], "sub_unit": p["sub_unit"], "sale_unit": p["sale_unit"],
            "units_per_purchase_unit": p["units_per_purchase_unit"], "units_per_sub_pack": p["units_per_sub_pack"],
            "unit_conversion": unit_conversion_text(p), "vat_rate": p["vat_rate"],
            "cost_excl_vat": p["cost_excl_vat"], "retail_incl_vat": p["retail_incl_vat"],
            "stock_units": p["stock_units"], "stock_packs": packs, "stock_loose_units": loose,
            "stock_breakdown": f"{packs} {p['purchase_unit']} + {loose} {p['sale_unit']}",
            "units_sold_14d": units, "velocity_per_day": round(vel, 2),
            "days_cover": round(cover, 1) if cover is not None else None,
            "status": status,
            "stock_value_excl_vat": p["stock_units"] * p["cost_excl_vat"],
            "stock_value_incl_vat": p["stock_units"] * p["cost_incl_vat"],
            "_vel": vel, "_p": p,
        })
    return out


def _public(rows: list[dict]) -> list[dict]:
    return [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]


# =========================================================================== 1. sales summary
def get_sales_summary(date_from: str | None = None, date_to: str | None = None, days: Any = None) -> dict:
    start, end = resolve_range(date_from, date_to, days)
    conn = _connect()
    try:
        agg = conn.execute(
            """SELECT COALESCE(SUM(l.line_total_excl_vat),0) rx, COALESCE(SUM(l.vat_amount),0) vat,
                      COALESCE(SUM(l.line_total_incl_vat),0) ri, COALESCE(SUM(l.gross_profit_excl_vat),0) gp,
                      COALESCE(SUM(l.qty_units),0) units
               FROM sales_lines l JOIN sales_orders o USING (order_id) WHERE o.order_date BETWEEN ? AND ?""",
            (start, end)).fetchone()
        n_orders = conn.execute("SELECT COUNT(*) FROM sales_orders WHERE order_date BETWEEN ? AND ?",
                                (start, end)).fetchone()[0]
        rx, vat, ri, gp, units = agg["rx"], agg["vat"], agg["ri"], agg["gp"], agg["units"]

        vat_rows = {r["vat_rate"]: r for r in conn.execute(
            """SELECT l.vat_rate, SUM(l.line_total_excl_vat) rx, SUM(l.vat_amount) vat, SUM(l.line_total_incl_vat) ri
               FROM sales_lines l JOIN sales_orders o USING (order_id) WHERE o.order_date BETWEEN ? AND ?
               GROUP BY l.vat_rate""", (start, end))}
        vat_breakdown = []
        for rate in config.VAT_RATES:
            r = vat_rows.get(rate)
            vx, vv, vi = (r["rx"], r["vat"], r["ri"]) if r else (0, 0, 0)
            vat_breakdown.append({"vat_rate": rate, "revenue_excl_vat": vx, "vat_amount": vv,
                                  "revenue_incl_vat": vi, "share_of_revenue_pct": _pct(vi, ri)})

        daily_lines = {r["order_date"]: r for r in conn.execute(
            """SELECT o.order_date, SUM(l.line_total_excl_vat) rx, SUM(l.vat_amount) vat,
                      SUM(l.line_total_incl_vat) ri, SUM(l.gross_profit_excl_vat) gp, SUM(l.qty_units) units
               FROM sales_lines l JOIN sales_orders o USING (order_id) WHERE o.order_date BETWEEN ? AND ?
               GROUP BY o.order_date""", (start, end))}
        daily_orders = dict(conn.execute(
            "SELECT order_date, COUNT(*) FROM sales_orders WHERE order_date BETWEEN ? AND ? GROUP BY order_date",
            (start, end)).fetchall())
        daily = []
        d = date.fromisoformat(start)
        while d.isoformat() <= end:
            ds = d.isoformat()
            r = daily_lines.get(ds)
            drx, dvat, dri, dgp, du = (r["rx"], r["vat"], r["ri"], r["gp"], r["units"]) if r else (0, 0, 0, 0, 0)
            no = daily_orders.get(ds, 0)
            daily.append({"date": ds, "weekday": d.strftime("%a"), "is_weekend": d.weekday() >= 5,
                          "orders": no, "units": du, "revenue_excl_vat": drx, "vat_amount": dvat,
                          "revenue_incl_vat": dri, "gross_profit_excl_vat": dgp, "gross_margin_pct": _pct(dgp, drx),
                          "avg_basket_incl_vat": round(dri / no) if no else 0})
            d += timedelta(days=1)

        categories = [{
            "category": r["category"], "revenue_excl_vat": r["rx"], "revenue_incl_vat": r["ri"],
            "gross_profit_excl_vat": r["gp"], "gross_margin_pct": _pct(r["gp"], r["rx"]),
            "share_of_revenue_pct": _pct(r["ri"], ri), "units": r["units"],
        } for r in conn.execute(
            """SELECT p.category, SUM(l.line_total_excl_vat) rx, SUM(l.line_total_incl_vat) ri,
                      SUM(l.gross_profit_excl_vat) gp, SUM(l.qty_units) units
               FROM sales_lines l JOIN sales_orders o USING (order_id) JOIN products p ON p.sku = l.sku
               WHERE o.order_date BETWEEN ? AND ? GROUP BY p.category ORDER BY rx DESC""", (start, end))]

        sku_rows = [{
            "sku": r["sku"], "product_name": r["name"], "category": r["category"], "units": r["units"],
            "revenue_excl_vat": r["rx"], "revenue_incl_vat": r["ri"], "gross_profit_excl_vat": r["gp"],
            "gross_margin_pct": _pct(r["gp"], r["rx"]), "vat_rate": r["vat_rate"],
        } for r in conn.execute(
            """SELECT p.sku, p.name, p.category, p.vat_rate,
                      COALESCE(SUM(x.qty_units),0) units, COALESCE(SUM(x.line_total_excl_vat),0) rx,
                      COALESCE(SUM(x.line_total_incl_vat),0) ri, COALESCE(SUM(x.gross_profit_excl_vat),0) gp
               FROM products p LEFT JOIN (
                    SELECT l.* FROM sales_lines l JOIN sales_orders o USING (order_id)
                    WHERE o.order_date BETWEEN ? AND ?) x ON x.sku = p.sku
               GROUP BY p.sku""", (start, end))]
        by_rev = sorted(sku_rows, key=lambda r: (-r["revenue_excl_vat"], r["sku"]))
        top10 = by_rev[:10]
        bottom10 = sorted(sku_rows, key=lambda r: (r["revenue_excl_vat"], r["sku"]))[:10]

        pay = {r["payment_method"]: {"orders": r["n"], "amount_incl_vat": r["amt"]} for r in conn.execute(
            """SELECT payment_method, COUNT(*) n, SUM(total_incl_vat) amt FROM sales_orders
               WHERE order_date BETWEEN ? AND ? GROUP BY payment_method""", (start, end))}

        # Yesterday snapshot = last day of the window (story date TODAY = DATA_END + 1)
        yd = end
        prev = (date.fromisoformat(yd) - timedelta(days=7)).isoformat()

        def _day(ds: str) -> dict:
            r = conn.execute(
                """SELECT COUNT(DISTINCT o.order_id) n, COALESCE(SUM(l.line_total_incl_vat),0) ri,
                          COALESCE(SUM(l.line_total_excl_vat),0) rx, COALESCE(SUM(l.gross_profit_excl_vat),0) gp
                   FROM sales_orders o JOIN sales_lines l USING (order_id) WHERE o.order_date = ?""", (ds,)).fetchone()
            return {"date": ds, "orders": r["n"], "revenue_incl_vat": r["ri"], "revenue_excl_vat": r["rx"],
                    "gross_profit_excl_vat": r["gp"], "gross_margin_pct": _pct(r["gp"], r["rx"]),
                    "avg_basket_incl_vat": round(r["ri"] / r["n"]) if r["n"] else 0}

        y = _day(yd)
        same_wd = _day(prev)
        y["vs_same_weekday_last_week"] = {
            "date": prev, "revenue_incl_vat": same_wd["revenue_incl_vat"],
            "change_pct": _pct(y["revenue_incl_vat"] - same_wd["revenue_incl_vat"], same_wd["revenue_incl_vat"], 1),
        }
        y["top_skus"] = [{"sku": r["sku"], "product_name": r["name"], "units": r["u"], "revenue_incl_vat": r["ri"]}
                         for r in conn.execute(
            """SELECT l.sku, p.name, SUM(l.qty_units) u, SUM(l.line_total_incl_vat) ri FROM sales_lines l
               JOIN sales_orders o USING (order_id) JOIN products p ON p.sku = l.sku WHERE o.order_date = ?
               GROUP BY l.sku ORDER BY ri DESC, l.sku LIMIT 3""", (yd,))]
    finally:
        conn.close()

    n_days = len(daily)
    weekend = [x for x in daily if x["is_weekend"]]
    weekday = [x for x in daily if not x["is_weekend"]]
    avg = lambda rows: round(sum(r["revenue_incl_vat"] for r in rows) / len(rows)) if rows else 0  # noqa: E731
    data = {
        "period": {"date_from": start, "date_to": end, "days": n_days},
        "revenue_incl_vat": ri, "revenue_excl_vat": rx, "vat_total": vat,
        "cogs_excl_vat": rx - gp, "gross_profit_excl_vat": gp, "gross_margin_pct": _pct(gp, rx),
        "margin_basis": "excl_vat: (revenue_excl_vat - cogs_excl_vat) / revenue_excl_vat",
        "order_count": n_orders, "units_sold": units,
        "avg_basket_incl_vat": round(ri / n_orders) if n_orders else 0,
        "avg_daily_revenue_incl_vat": round(ri / n_days) if n_days else 0,
        "weekend_avg_revenue_incl_vat": avg(weekend), "weekday_avg_revenue_incl_vat": avg(weekday),
        "weekend_lift_pct": _pct(avg(weekend) - avg(weekday), avg(weekday), 1) if weekday and weekend else None,
        "vat_breakdown": vat_breakdown, "payment_mix": pay, "daily": daily,
        "category_margins": categories, "top_skus": top10, "bottom_skus": bottom10, "yesterday": y,
    }
    best_cat = max(categories, key=lambda c: c["gross_margin_pct"]) if categories else None
    hl = [
        f"Revenue {fmt_vnd(ri)} incl. VAT ({fmt_vnd(rx)} excl. VAT) across {n_orders:,} receipts, {start} → {end}.",
        f"Gross margin {data['gross_margin_pct']}% on an excl-VAT basis (gross profit {fmt_vnd(gp)}).",
        f"Average basket {fmt_vnd(data['avg_basket_incl_vat'])}; output VAT collected {fmt_vnd(vat)}.",
        f"Yesterday ({yd}): {fmt_vnd(y['revenue_incl_vat'])} from {y['orders']} receipts "
        f"({y['vs_same_weekday_last_week']['change_pct']:+}% vs {prev}).",
    ]
    if top10:
        hl.append(f"Top seller: {top10[0]['product_name']} ({fmt_vnd(top10[0]['revenue_incl_vat'])}).")
    if best_cat:
        hl.append(f"Highest-margin category: {best_cat['category']} at {best_cat['gross_margin_pct']}%.")
    return _envelope("get_sales_summary", data, hl)


# =========================================================================== 2. low stock
def get_low_stock_risks(days_cover: Any = config.DEFAULT_DAYS_COVER) -> dict:
    dc = _num_arg(days_cover, "days_cover", 0.5, 60, config.DEFAULT_DAYS_COVER)
    conn = _connect()
    try:
        rows = _stock_rows(conn, dc)
    finally:
        conn.close()
    for r in rows:
        if r["status"] == "stockout_risk":
            target = math.ceil(r["_vel"] * 10)
            need = max(0, target - r["stock_units"])
            r["suggested_reorder_packs"] = math.ceil(need / r["units_per_purchase_unit"]) if need else 0
            r["daily_revenue_at_risk_incl_vat"] = round(r["_vel"] * r["retail_incl_vat"])
            r["days_until_stockout"] = r["days_cover"]
    order = {"stockout_risk": 0, "dead_stock": 1, "healthy": 2}
    rows.sort(key=lambda r: (order[r["status"]], r["days_cover"] if r["days_cover"] is not None else 1e9, r["sku"]))
    risks = [r for r in rows if r["status"] == "stockout_risk"]
    dead = [r for r in rows if r["status"] == "dead_stock"]
    healthy = [r for r in rows if r["status"] == "healthy"]
    dead_cap_x = sum(r["stock_value_excl_vat"] for r in dead)
    dead_cap_i = sum(r["stock_value_incl_vat"] for r in dead)
    data = {
        "as_of": config.DATA_END,
        "params": {"days_cover": dc, "dead_stock_days": config.DEAD_STOCK_DAYS,
                   "velocity_window_days": config.VELOCITY_WINDOW_DAYS},
        "rules": {
            "stockout_risk": f"days_cover <= {dc:g}",
            "dead_stock": f"days_cover > {config.DEAD_STOCK_DAYS} or zero sales in last {config.VELOCITY_WINDOW_DAYS} days",
            "healthy": "everything else",
            "days_cover": "stock_units / (units_sold_last_14d / 14)",
        },
        "summary": {
            "total_skus": len(rows), "stockout_risk": len(risks), "healthy": len(healthy), "dead_stock": len(dead),
            "dead_stock_capital_excl_vat": dead_cap_x, "dead_stock_capital_incl_vat": dead_cap_i,
            "total_stock_value_excl_vat": sum(r["stock_value_excl_vat"] for r in rows),
            "daily_revenue_at_risk_incl_vat": sum(r["daily_revenue_at_risk_incl_vat"] for r in risks),
        },
        "items": _public(rows),
    }
    hl = [f"{len(risks)} SKUs at stockout risk (≤ {dc:g} days cover): "
          + ", ".join(f"{r['product_name']} ({r['days_cover']}d)" for r in risks) + "."]
    if dead:
        hl.append(f"{len(dead)} dead-stock SKUs (> {config.DEAD_STOCK_DAYS} days cover) tie up "
                  f"{fmt_vnd(dead_cap_x)} excl. VAT: " + ", ".join(r["product_name"] for r in dead) + ".")
    return _envelope("get_low_stock_risks", data, hl)


# =========================================================================== 3. reconciliation
def _load_po_bundle(conn, po_id: str) -> dict | None:
    po = conn.execute("""SELECT po.*, s.name AS supplier_name, s.tax_code AS supplier_tax_code,
                                s.risk_status AS supplier_risk, s.lead_time_days
                         FROM purchase_orders po JOIN suppliers s USING (supplier_id) WHERE po_id = ?""",
                      (po_id,)).fetchone()
    if po is None:
        return None
    po_lines = [dict(r) for r in conn.execute(
        "SELECT * FROM purchase_order_lines WHERE po_id = ? ORDER BY id", (po_id,))]
    xml = conn.execute("SELECT * FROM supplier_invoices_xml WHERE po_id = ?", (po_id,)).fetchone()
    xml_lines = []
    if xml is not None:
        xml_lines = [dict(r) for r in conn.execute(
            "SELECT * FROM supplier_invoice_lines WHERE invoice_id = ? ORDER BY line_no", (xml["invoice_id"],))]
    return {"po": dict(po), "po_lines": po_lines, "xml": dict(xml) if xml else None, "xml_lines": xml_lines}


def _match_bundle(bundle: dict, prods: dict[str, dict]) -> dict:
    """Unit-normalised 3-way match: PO line <-> parsed XML line <-> base (sale) units."""
    po, xml = bundle["po"], bundle["xml"]
    as_of = date.fromisoformat(config.DATA_END)
    flags: list[str] = []
    comparisons = []

    if xml is None:
        days_since = (as_of - date.fromisoformat(po["received_date"])).days if po["received_date"] else 0
        status = "MISSING_XML" if days_since > config.MISSING_XML_GRACE_DAYS else "AWAITING_XML"
        flags.append(status)
        for l in bundle["po_lines"]:
            p = prods[l["sku"]]
            comparisons.append({
                "sku": l["sku"], "product_name": p["name"], "short_pos_name": p["short_pos_name"],
                "po_unit_label": l["unit_label"], "po_qty_received": l["qty_received"],
                "po_base_units": l["base_units_total"], "po_line_total_excl_vat": l["line_total_excl_vat"],
                "xml_unit_label": None, "xml_qty": None, "xml_base_units": None, "flags": [status],
                "math_steps": [f"PO: {l['qty_received']} {l['unit_label']} × {l['units_per_label']} = "
                               f"{l['base_units_total']} {p['sale_unit']} received {po['received_date']}",
                               "XML: no supplier e-invoice received yet"],
            })
        return {
            "status": status, "flags": flags, "severity": SEVERITY[status],
            "days_since_received": days_since,
            "exposure_excl_vat": 0, "exposure_vat": 0, "exposure_incl_vat": 0,
            "unclaimable_input_vat_vnd": po["total_vat"],
            "line_comparisons": comparisons,
            "explanation": (f"Goods received {po['received_date']} ({days_since} days before {config.DATA_END}) "
                            f"but no MISA XML e-invoice has arrived. Input VAT {fmt_vnd(po['total_vat'])} "
                            f"cannot be claimed until the supplier issues it."),
        }

    xml_by_sku: dict[str, list[dict]] = {}
    for xl in bundle["xml_lines"]:
        xml_by_sku.setdefault(xl["sku"] or f"?{xl['sku_hint']}", []).append(xl)
    used = set()
    for l in bundle["po_lines"]:
        p = prods[l["sku"]]
        cands = xml_by_sku.get(l["sku"], [])
        xl = next((c for c in cands if id(c) not in used), None)
        line_flags: list[str] = []
        steps = [f"PO: {l['qty_received']} {l['unit_label']} × {l['units_per_label']} = {l['base_units_total']} "
                 f"{p['sale_unit']} @ {fmt_vnd(l['unit_price_excl_vat'])}/{l['unit_label']} excl. VAT "
                 f"= {fmt_vnd(l['line_total_excl_vat'])}"]
        cmp = {
            "sku": l["sku"], "product_name": p["name"], "short_pos_name": p["short_pos_name"],
            "po_unit_label": l["unit_label"], "po_qty_ordered": l["qty_ordered"], "po_qty_received": l["qty_received"],
            "po_units_per_label": l["units_per_label"], "po_base_units": l["base_units_total"],
            "po_unit_price_excl_vat": l["unit_price_excl_vat"],
            "po_price_per_base_unit": round(l["unit_price_excl_vat"] / l["units_per_label"], 2),
            "po_line_total_excl_vat": l["line_total_excl_vat"], "po_line_vat": l["line_vat"],
            "po_line_total_incl_vat": l["line_total_incl_vat"], "vat_rate": l["vat_rate"],
        }
        if xl is None:
            line_flags.append("LINE_NOT_BILLED")
            steps.append("XML: item not found on supplier invoice")
            cmp.update({"xml_item_name": None, "xml_unit_label": None, "xml_qty": None, "xml_base_units": None,
                        "delta_excl_vat": -l["line_total_excl_vat"], "delta_vat": -l["line_vat"],
                        "delta_incl_vat": -l["line_total_incl_vat"]})
        else:
            used.add(id(xl))
            x_upl = units_per_label(p, xl["unit_label"])
            x_base = xl["qty"] * x_upl if x_upl else None
            x_ppb = round(xl["unit_price_excl_vat"] / x_upl, 2) if x_upl else None
            steps.append(f"XML: {xl['qty']} {xl['unit_label']} × {x_upl} = {x_base} {p['sale_unit']} @ "
                         f"{fmt_vnd(xl['unit_price_excl_vat'])}/{xl['unit_label']} excl. VAT = "
                         f"{fmt_vnd(xl['line_total_excl_vat'])}")
            naive_match = (xl["unit_label"] == l["unit_label"] and xl["qty"] == l["qty_received"]
                           and xl["unit_price_excl_vat"] == l["unit_price_excl_vat"])
            price_delta_pct = None
            if x_upl is None:
                line_flags.append("UNIT_MISMATCH_WARNING")
                steps.append(f"Unknown unit '{xl['unit_label']}' for {l['sku']} — cannot normalise")
            else:
                po_ppb = l["unit_price_excl_vat"] / l["units_per_label"]
                price_delta_pct = round((xl["unit_price_excl_vat"] / x_upl - po_ppb) * 100 / po_ppb, 2)
                steps.append(f"Normalised price per {p['sale_unit']}: PO {po_ppb:,.2f} vs XML {x_ppb:,.2f} "
                             f"→ {price_delta_pct:+.2f}%")
                steps.append(f"Normalised quantity: PO {l['base_units_total']} vs XML {x_base} {p['sale_unit']}")
                if x_base != l["base_units_total"]:
                    line_flags.append("QTY_MISMATCH")
                if price_delta_pct > config.PRICE_TOLERANCE_PCT:
                    line_flags.append("PRICE_SPIKE")
                elif price_delta_pct < -config.PRICE_TOLERANCE_PCT:
                    line_flags.append("PRICE_DROP")
                if xl["unit_label"] != l["unit_label"] and not line_flags:
                    line_flags.append("UNIT_MISMATCH_WARNING")
                    steps.append(f"Naive match FAILS ({l['qty_received']} {l['unit_label']} ≠ {xl['qty']} "
                                 f"{xl['unit_label']}) but unit-normalised match SUCCEEDS "
                                 f"({l['base_units_total']} = {x_base} {p['sale_unit']}, equal value) — "
                                 f"update the PO/unit mapping so future imports match automatically.")
            d_x = xl["line_total_excl_vat"] - l["line_total_excl_vat"]
            d_v = xl["vat_amount"] - l["line_vat"]
            steps.append(f"Δ = {fmt_vnd(d_x)} excl. VAT + {fmt_vnd(d_v)} VAT = {fmt_vnd(d_x + d_v)} incl. VAT")
            cmp.update({
                "xml_item_name": xl["item_name"], "xml_sku_hint": xl["sku_hint"], "xml_unit_label": xl["unit_label"],
                "xml_qty": xl["qty"], "xml_units_per_label": x_upl, "xml_base_units": x_base,
                "xml_unit_price_excl_vat": xl["unit_price_excl_vat"], "xml_price_per_base_unit": x_ppb,
                "xml_line_total_excl_vat": xl["line_total_excl_vat"], "xml_line_vat": xl["vat_amount"],
                "xml_line_total_incl_vat": xl["line_total_incl_vat"], "xml_vat_rate": xl["vat_rate"],
                "price_delta_pct": price_delta_pct, "qty_delta_base_units": (x_base - l["base_units_total"]) if x_base is not None else None,
                "naive_match": naive_match, "normalized_match": not any(f in line_flags for f in ("QTY_MISMATCH", "PRICE_SPIKE", "PRICE_DROP")) and x_upl is not None,
                "delta_excl_vat": d_x, "delta_vat": d_v, "delta_incl_vat": d_x + d_v,
            })
            if xl["vat_rate"] != l["vat_rate"]:
                line_flags.append("VAT_RATE_MISMATCH")
        cmp["flags"] = line_flags or ["MATCHED"]
        cmp["math_steps"] = steps
        comparisons.append(cmp)
        flags.extend(line_flags)

    for xl in bundle["xml_lines"]:
        if id(xl) not in used:
            flags.append("UNORDERED_ITEM")
            comparisons.append({
                "sku": xl["sku"], "xml_item_name": xl["item_name"], "xml_unit_label": xl["unit_label"],
                "xml_qty": xl["qty"], "xml_line_total_excl_vat": xl["line_total_excl_vat"],
                "delta_excl_vat": xl["line_total_excl_vat"], "delta_vat": xl["vat_amount"],
                "delta_incl_vat": xl["line_total_incl_vat"], "flags": ["UNORDERED_ITEM"],
                "math_steps": ["XML bills an item that is not on the PO"],
            })

    if (xml.get("risk_status") or "OK").upper() == "WARNING":
        flags.append("TAX_RISK")
    flags = sorted(set(flags), key=lambda f: STATUS_PRIORITY.index(f) if f in STATUS_PRIORITY else 99)
    status = flags[0] if flags and flags[0] in STATUS_PRIORITY else ("MATCHED" if not flags else flags[0])
    if not flags:
        flags = ["MATCHED"]

    d_x = xml["total_excl_vat"] - po["total_excl_vat"]
    d_v = xml["total_vat"] - po["total_vat"]
    explanation = _explain(status, po, xml, comparisons, d_x + d_v)
    return {
        "status": status, "flags": flags, "severity": SEVERITY.get(status, "warning"),
        "exposure_excl_vat": d_x, "exposure_vat": d_v, "exposure_incl_vat": d_x + d_v,
        "unclaimable_input_vat_vnd": 0, "line_comparisons": comparisons, "explanation": explanation,
    }


def _explain(status: str, po: dict, xml: dict, comps: list[dict], delta_incl: int) -> str:
    if status == "PRICE_SPIKE":
        c = next(c for c in comps if "PRICE_SPIKE" in c["flags"])
        return (f"{c['product_name']}: supplier billed {fmt_vnd(c['xml_unit_price_excl_vat'])}/{c['xml_unit_label']} "
                f"vs PO {fmt_vnd(c['po_unit_price_excl_vat'])}/{c['po_unit_label']} "
                f"({c['price_delta_pct']:+.2f}% per base unit). Overcharge {fmt_vnd(delta_incl)} incl. VAT.")
    if status == "QTY_MISMATCH":
        c = next(c for c in comps if "QTY_MISMATCH" in c["flags"])
        return (f"{c['product_name']}: received {c['po_qty_received']} {c['po_unit_label']} "
                f"({c['po_base_units']} units) but XML bills {c['xml_qty']} {c['xml_unit_label']} "
                f"({c['xml_base_units']} units). Over-billed {fmt_vnd(delta_incl)} incl. VAT.")
    if status == "UNIT_MISMATCH_WARNING":
        c = next(c for c in comps if "UNIT_MISMATCH_WARNING" in c["flags"])
        return (f"{c['product_name']}: PO in {c['po_qty_received']} {c['po_unit_label']}, XML in {c['xml_qty']} "
                f"{c['xml_unit_label']}. Naive match fails; unit-normalised both = {c['po_base_units']} units at the "
                f"same value, so no money at risk — fix the unit mapping. POS name '{c['short_pos_name']}' ↔ XML "
                f"'{c['xml_item_name']}'.")
    if status == "TAX_RISK":
        return (f"Amounts match the PO, but seller {xml['seller_name']} (MST {xml['seller_tax_code']}) is flagged "
                f"RiskStatus=WARNING by the (simulated) tax-risk lookup. Verify the supplier's tax-code status before "
                f"claiming {fmt_vnd(xml['total_vat'])} input VAT.")
    if status == "MATCHED":
        return "PO, XML and unit-normalised quantities/prices all agree."
    return f"Status {status}; delta {fmt_vnd(delta_incl)} incl. VAT."


def _output_einvoice_summary(conn, start: str | None = None, end: str | None = None) -> dict:
    where, args = "", ()
    if start and end:
        where, args = "WHERE e.issue_date BETWEEN ? AND ?", (start, end)
    counts = {r[0]: {"count": r[1], "amount_incl_vat": r[2]} for r in conn.execute(
        f"SELECT status, COUNT(*), SUM(total_incl_vat) FROM output_einvoices e {where} GROUP BY status", args)}
    for s in ("ACCEPTED", "REJECTED", "PENDING"):
        counts.setdefault(s, {"count": 0, "amount_incl_vat": 0})
    flagged = []
    for r in conn.execute(
            f"""SELECT e.*, o.created_at, o.customer_id, o.customer_name, o.customer_phone, o.staff_id,
                       o.payment_method
                FROM output_einvoices e JOIN sales_orders o USING (order_id)
                {where + (' AND' if where else 'WHERE')} e.status != 'ACCEPTED'
                ORDER BY e.status DESC, e.issue_date, e.einvoice_id""", args):
        action = ("Fix the cause and re-submit the invoice to the tax authority (CQT) today"
                  if r["status"] == "REJECTED" else "Wait for CQT code; re-check in 1 hour, escalate if > 24h")
        flagged.append({
            "einvoice_id": r["einvoice_id"], "order_id": r["order_id"], "issue_date": r["issue_date"],
            "created_at": r["created_at"], "symbol": r["symbol"], "status": r["status"],
            "total_incl_vat": r["total_incl_vat"], "error_reason": r["error_reason"],
            "customer_masked": mask_customer(r["customer_id"], r["customer_name"], r["customer_phone"]),
            "staff_masked": mask_staff(r["staff_id"]), "payment_method": r["payment_method"],
            "recommended_action": action,
        })
    total = sum(v["count"] for v in counts.values())
    return {"label": "HĐ từ MTT (cash-register e-invoices)", "symbol": "1C26MZM", "total": total,
            "counts": counts, "accepted_rate_pct": _pct(counts["ACCEPTED"]["count"], total), "flagged": flagged}


def reconcile_invoices(date_from: str | None = None, date_to: str | None = None) -> dict:
    start = _parse_date(date_from, "date_from") if date_from else None
    end = _parse_date(date_to, "date_to") if date_to else None
    if start and end and start > end:
        raise ToolArgumentError("date_from is after date_to")
    conn = _connect()
    try:
        prods = _products(conn)
        po_ids = [r[0] for r in conn.execute(
            """SELECT po_id FROM purchase_orders WHERE COALESCE(received_date, order_date) BETWEEN ? AND ?
               ORDER BY po_id""", (start or "0000-01-01", end or "9999-12-31"))]
        rows = []
        for po_id in po_ids:
            b = _load_po_bundle(conn, po_id)
            m = _match_bundle(b, prods)
            po, xml = b["po"], b["xml"]
            rows.append({
                "po_id": po_id, "invoice_id": xml["invoice_id"] if xml else None,
                "einvoice_ref": xml["einvoice_ref"] if xml else None,
                "xml_filename": xml["xml_filename"] if xml else None,
                "supplier_id": po["supplier_id"], "supplier_name": po["supplier_name"],
                "seller_tax_code": xml["seller_tax_code"] if xml else po["supplier_tax_code"],
                "order_date": po["order_date"], "received_date": po["received_date"],
                "invoice_date": xml["issue_date"] if xml else None,
                "risk_status": xml["risk_status"] if xml else None,
                "po_total_excl_vat": po["total_excl_vat"], "po_total_vat": po["total_vat"],
                "po_total_incl_vat": po["total_incl_vat"],
                "xml_total_excl_vat": xml["total_excl_vat"] if xml else None,
                "xml_total_vat": xml["total_vat"] if xml else None,
                "xml_total_incl_vat": xml["total_incl_vat"] if xml else None,
                "status": m["status"], "flags": m["flags"], "severity": m["severity"],
                "exposure_excl_vat": m["exposure_excl_vat"], "exposure_vat": m["exposure_vat"],
                "exposure_incl_vat": m["exposure_incl_vat"],
                "unclaimable_input_vat_vnd": m["unclaimable_input_vat_vnd"],
                "line_count": len(b["po_lines"]), "explanation": m["explanation"],
                "flagged_lines": [{k: c.get(k) for k in ("sku", "product_name", "flags", "po_qty_received",
                                                         "po_unit_label", "xml_qty", "xml_unit_label",
                                                         "price_delta_pct", "delta_incl_vat")}
                                  for c in m["line_comparisons"] if c["flags"] != ["MATCHED"]],
            })
        xml_count = conn.execute("SELECT COUNT(*) FROM supplier_invoices_xml").fetchone()[0]
        orphans = [r[0] for r in conn.execute(
            "SELECT invoice_id FROM supplier_invoices_xml WHERE po_id IS NULL OR po_id NOT IN (SELECT po_id FROM purchase_orders)")]
        einv = _output_einvoice_summary(conn, start, end) if (start or end) else _output_einvoice_summary(conn)
    finally:
        conn.close()

    cnt = lambda s: sum(1 for r in rows if r["status"] == s)  # noqa: E731
    summary = {
        "po_count": len(rows), "xml_count": xml_count, "orphan_xml": orphans,
        "matched": cnt("MATCHED"), "price_spike": cnt("PRICE_SPIKE"), "qty_mismatch": cnt("QTY_MISMATCH"),
        "missing_xml": cnt("MISSING_XML"), "unit_warning": cnt("UNIT_MISMATCH_WARNING"), "tax_risk": cnt("TAX_RISK"),
        "awaiting_xml": cnt("AWAITING_XML"),
        "flagged": sum(1 for r in rows if r["status"] != "MATCHED"),
        "overcharge_excl_vat": sum(r["exposure_excl_vat"] for r in rows if r["exposure_excl_vat"] > 0),
        "overcharge_incl_vat": sum(r["exposure_incl_vat"] for r in rows if r["exposure_incl_vat"] > 0),
        "net_exposure_incl_vat": sum(r["exposure_incl_vat"] for r in rows),
        "unclaimable_input_vat_vnd": sum(r["unclaimable_input_vat_vnd"] for r in rows),
        "tax_risk_input_vat_vnd": sum(r["xml_total_vat"] or 0 for r in rows if "TAX_RISK" in r["flags"]),
    }
    data = {
        "period": {"date_from": start, "date_to": end},
        "method": "3-way match: KiotViet-style PO (received qty) ↔ parsed MISA XML ↔ normalised base units "
                  "(qty × units_per_label, price ÷ units_per_label); price tolerance "
                  f"±{config.PRICE_TOLERANCE_PCT}% per base unit; MISSING_XML after "
                  f"{config.MISSING_XML_GRACE_DAYS} days.",
        "summary": summary, "rows": rows, "output_einvoices": einv,
    }
    hl = [f"{summary['flagged']} of {len(rows)} POs need attention; potential overcharge "
          f"{fmt_vnd(summary['overcharge_incl_vat'])} incl. VAT."]
    for r in rows:
        if r["status"] != "MATCHED":
            hl.append(f"{r['po_id']} {r['status']}: {r['explanation']}")
    hl.append(f"Output e-invoices: {einv['counts']['REJECTED']['count']} REJECTED, "
              f"{einv['counts']['PENDING']['count']} PENDING, {einv['counts']['ACCEPTED']['count']} ACCEPTED.")
    return _envelope("reconcile_invoices", data, hl)


# =========================================================================== 4. shift cashflow
def get_shift_cashflow(date_from: str | None = None, date_to: str | None = None, days: Any = None) -> dict:
    start, end = resolve_range(date_from, date_to, days)
    conn = _connect()
    try:
        roles = {r["staff_id"]: r["role"] for r in conn.execute("SELECT staff_id, role FROM staff")}
        rows = []
        for r in conn.execute("SELECT * FROM shifts WHERE shift_date BETWEEN ? AND ? ORDER BY shift_date, "
                              "CASE shift_type WHEN 'morning' THEN 0 ELSE 1 END", (start, end)):
            v = r["variance_vnd"]
            rows.append({
                "shift_id": r["shift_id"], "shift_date": r["shift_date"], "shift_type": r["shift_type"],
                "staff_masked": mask_staff(r["staff_id"]), "staff_role": roles.get(r["staff_id"]),
                "opened_at": r["opened_at"], "closed_at": r["closed_at"], "order_count": r["order_count"],
                "cash_sales_incl_vat": r["cash_sales_incl_vat"], "transfer_sales_incl_vat": r["transfer_sales_incl_vat"],
                "total_sales_incl_vat": r["cash_sales_incl_vat"] + r["transfer_sales_incl_vat"],
                "opening_float_vnd": r["opening_float_vnd"], "expected_cash_vnd": r["expected_cash_vnd"],
                "counted_cash_vnd": r["counted_cash_vnd"], "variance_vnd": v,
                "variance_status": "short" if v < 0 else ("over" if v > 0 else "balanced"),
                "note": r["note"],
            })
    finally:
        conn.close()
    var_rows = [r for r in rows if r["variance_vnd"] != 0]
    summary = {
        "shift_count": len(rows), "balanced": len(rows) - len(var_rows), "with_variance": len(var_rows),
        "cash_sales_incl_vat": sum(r["cash_sales_incl_vat"] for r in rows),
        "transfer_sales_incl_vat": sum(r["transfer_sales_incl_vat"] for r in rows),
        "shortage_total_vnd": sum(r["variance_vnd"] for r in var_rows if r["variance_vnd"] < 0),
        "overage_total_vnd": sum(r["variance_vnd"] for r in var_rows if r["variance_vnd"] > 0),
        "net_variance_vnd": sum(r["variance_vnd"] for r in rows),
        "variance_shifts": [{k: r[k] for k in ("shift_id", "shift_date", "shift_type", "staff_masked",
                                               "expected_cash_vnd", "counted_cash_vnd", "variance_vnd", "note")}
                            for r in var_rows],
    }
    tot = summary["cash_sales_incl_vat"] + summary["transfer_sales_incl_vat"]
    summary["cash_share_pct"] = _pct(summary["cash_sales_incl_vat"], tot)
    hl = [f"{len(rows)} shifts {start} → {end}: {summary['balanced']} balanced, {len(var_rows)} with cash variance."]
    for r in var_rows:
        hl.append(f"{r['shift_date']} {r['shift_type']} ({r['staff_masked']}): {r['variance_vnd']:+,} ₫ "
                  f"(expected {fmt_vnd(r['expected_cash_vnd'])}, counted {fmt_vnd(r['counted_cash_vnd'])}).")
    return _envelope("get_shift_cashflow", {"period": {"date_from": start, "date_to": end},
                                            "summary": summary, "shifts": rows}, hl)


# =========================================================================== 5. product detail
ALIASES = {"coke": "coca cola", "coca": "coca cola", "redbull": "red bull", "hao hao": "hao hao",
           "vnm": "vinamilk", "chocopie": "chocopie", "th": "th true", "nuoc suoi": "aquafina lavie"}


def normalize_text(s: str) -> str:
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = s.replace("đ", "d").replace("Đ", "D").lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _score(nq: str, qtokens: list[str], p: dict) -> float:
    if nq == p["sku"].lower().replace("-", " ") or nq == normalize_text(p["sku"]):
        return 1000
    name, short = normalize_text(p["name"]), normalize_text(p["short_pos_name"])
    desc = normalize_text(p["invoice_description"])
    if nq == name or nq == short:
        return 900
    score = 0.0
    if nq and nq in name:
        score = max(score, 500 + len(nq))
    if nq and nq in short:
        score = max(score, 400 + len(nq))
    hay = set((name + " " + short).split())
    if qtokens:
        hits = sum(1 for t in qtokens if any(h == t or (len(t) >= 3 and h.startswith(t)) for h in hay))
        score = max(score, 300 * hits / len(qtokens))
        dhits = sum(1 for t in qtokens if len(t) >= 3 and t in desc.split())
        score = max(score, 120 * dhits / len(qtokens))
    if nq and nq in normalize_text(p["category"]):
        score = max(score, 60)
    return score


def search_products(query: str, limit: int = 5) -> list[tuple[float, dict]]:
    nq = normalize_text(query)
    nq = ALIASES.get(nq, nq)
    qtokens = [t for t in nq.split() if t]
    conn = _connect()
    try:
        prods = _products(conn)
    finally:
        conn.close()
    scored = sorted(((_score(nq, qtokens, p), p) for p in prods.values()), key=lambda x: (-x[0], x[1]["sku"]))
    return [(s, p) for s, p in scored if s >= 150][:limit]


def get_product_detail(query: str) -> dict:
    if not isinstance(query, str) or not query.strip():
        raise ToolArgumentError("query is required (SKU, product name, POS short name or category)")
    if len(query) > 200:
        raise ToolArgumentError("query too long (max 200 chars)")
    matches = search_products(query)
    if not matches:
        return _envelope("get_product_detail", {"query": query, "match": None, "alternatives": []},
                         [f"No product matched '{query}'."], ok=False, error="not_found")
    best = matches[0][1]
    conn = _connect()
    try:
        stock = next(r for r in _stock_rows(conn) if r["sku"] == best["sku"])
        prods = _products(conn)
        s = conn.execute(
            """SELECT COALESCE(SUM(l.qty_units),0) u, COALESCE(SUM(l.line_total_incl_vat),0) ri,
                      COALESCE(SUM(l.line_total_excl_vat),0) rx, COALESCE(SUM(l.gross_profit_excl_vat),0) gp,
                      COUNT(DISTINCT l.order_id) n
               FROM sales_lines l JOIN sales_orders o USING (order_id) WHERE l.sku = ? AND o.order_date BETWEEN ? AND ?""",
            (best["sku"], config.DATA_START, config.DATA_END)).fetchone()
        history = []
        po_ids = [r[0] for r in conn.execute(
            "SELECT DISTINCT po_id FROM purchase_order_lines WHERE sku = ? ORDER BY po_id", (best["sku"],))]
        for po_id in po_ids:
            b = _load_po_bundle(conn, po_id)
            m = _match_bundle(b, prods)
            c = next((c for c in m["line_comparisons"] if c.get("sku") == best["sku"]), {})
            history.append({
                "po_id": po_id, "invoice_id": b["xml"]["invoice_id"] if b["xml"] else None,
                "received_date": b["po"]["received_date"], "po_status": m["status"],
                "po_qty": c.get("po_qty_received"), "po_unit_label": c.get("po_unit_label"),
                "po_unit_price_excl_vat": c.get("po_unit_price_excl_vat"),
                "po_price_per_base_unit": c.get("po_price_per_base_unit"),
                "xml_qty": c.get("xml_qty"), "xml_unit_label": c.get("xml_unit_label"),
                "xml_unit_price_excl_vat": c.get("xml_unit_price_excl_vat"),
                "xml_price_per_base_unit": c.get("xml_price_per_base_unit"),
                "xml_item_name": c.get("xml_item_name"), "line_flags": c.get("flags"),
                "delta_incl_vat": c.get("delta_incl_vat"),
            })
    finally:
        conn.close()
    unit_margin = best["retail_excl_vat"] - best["cost_excl_vat"]
    data = {
        "query": query,
        "match": {
            "sku": best["sku"], "product_name": best["name"], "short_pos_name": best["short_pos_name"],
            "invoice_description": best["invoice_description"], "supplier_item_code": best["supplier_item_code"],
            "category": best["category"], "supplier_id": best["supplier_id"], "supplier_name": best["supplier_name"],
            "supplier_risk_status": best["supplier_risk"], "lead_time_days": best["lead_time_days"],
            "units": {
                "purchase_unit": best["purchase_unit"], "units_per_purchase_unit": best["units_per_purchase_unit"],
                "sub_unit": best["sub_unit"], "units_per_sub_pack": best["units_per_sub_pack"],
                "sale_unit": best["sale_unit"], "conversion": unit_conversion_text(best),
            },
            "vat_rate": best["vat_rate"],
            "pricing": {
                "cost_excl_vat": best["cost_excl_vat"], "cost_incl_vat": best["cost_incl_vat"],
                "retail_excl_vat": best["retail_excl_vat"], "retail_incl_vat": best["retail_incl_vat"],
                "pack_cost_excl_vat": best["cost_excl_vat"] * best["units_per_purchase_unit"],
                "unit_margin_excl_vat": unit_margin, "unit_margin_pct": _pct(unit_margin, best["retail_excl_vat"]),
            },
            "stock": {k: stock[k] for k in ("stock_units", "stock_packs", "stock_loose_units", "stock_breakdown",
                                            "units_sold_14d", "velocity_per_day", "days_cover", "status",
                                            "stock_value_excl_vat")},
            "sales_21d": {"units": s["u"], "orders": s["n"], "revenue_incl_vat": s["ri"], "revenue_excl_vat": s["rx"],
                          "gross_profit_excl_vat": s["gp"], "gross_margin_pct": _pct(s["gp"], s["rx"])},
            "cost_history": history,
        },
        "alternatives": [{"sku": p["sku"], "product_name": p["name"], "score": round(sc, 1)} for sc, p in matches[1:]],
    }
    st = stock
    hl = [f"{best['name']} ({best['sku']}, POS '{best['short_pos_name']}'): {unit_conversion_text(best)}, VAT {best['vat_rate']}%.",
          f"Retail {fmt_vnd(best['retail_incl_vat'])} incl. VAT; cost {fmt_vnd(best['cost_excl_vat'])} excl. VAT; "
          f"unit margin {data['match']['pricing']['unit_margin_pct']}%.",
          f"Stock {st['stock_breakdown']} ({st['stock_units']} {best['sale_unit']}), {st['velocity_per_day']}/day → "
          f"{st['days_cover']} days cover [{st['status']}]."]
    for h in history:
        if h["po_status"] != "MATCHED":
            hl.append(f"{h['po_id']}: {h['po_status']} (Δ {fmt_vnd(h['delta_incl_vat'] or 0)}).")
    return _envelope("get_product_detail", data, hl)


# =========================================================================== 6. reorder sheet
def draft_reorder_sheet(target_days_cover: Any = 10) -> dict:
    tdc = _num_arg(target_days_cover, "target_days_cover", 1, 60, 10)
    conn = _connect()
    try:
        rows = _stock_rows(conn)
        sups = {r["supplier_id"]: dict(r) for r in conn.execute("SELECT * FROM suppliers")}
    finally:
        conn.close()
    groups: dict[str, dict] = {}
    for r in rows:
        if r["status"] == "dead_stock" or r["_vel"] <= 0:
            continue
        target_units = math.ceil(r["_vel"] * tdc)
        need = target_units - r["stock_units"]
        if need <= 0:
            continue
        p = r["_p"]
        upp = p["units_per_purchase_unit"]
        packs = math.ceil(need / upp)
        units = packs * upp
        pack_price = p["cost_excl_vat"] * upp
        lx = packs * pack_price
        lv = int(round(lx * p["vat_rate"] / 100))
        sup = sups[p["supplier_id"]]
        g = groups.setdefault(p["supplier_id"], {
            "supplier_id": p["supplier_id"], "supplier_name": sup["name"], "seller_tax_code": sup["tax_code"],
            "lead_time_days": sup["lead_time_days"], "supplier_risk_status": sup["risk_status"],
            "warning": ("Supplier tax-risk WARNING — verify MST status before issuing this PO"
                        if sup["risk_status"] == "WARNING" else None),
            "lines": [], "total_excl_vat": 0, "total_vat": 0, "total_incl_vat": 0,
        })
        g["lines"].append({
            "sku": r["sku"], "product_name": r["product_name"], "short_pos_name": r["short_pos_name"],
            "status": r["status"], "stock_units": r["stock_units"], "velocity_per_day": r["velocity_per_day"],
            "days_cover_now": r["days_cover"], "target_units": target_units, "shortfall_units": need,
            "order_packs": packs, "purchase_unit": p["purchase_unit"], "units_per_purchase_unit": upp,
            "order_units": units, "sale_unit": p["sale_unit"], "unit_conversion": unit_conversion_text(p),
            "pack_price_excl_vat": pack_price, "vat_rate": p["vat_rate"],
            "line_total_excl_vat": lx, "line_vat": lv, "line_total_incl_vat": lx + lv,
            "days_cover_after": round((r["stock_units"] + units) / r["_vel"], 1),
            "rounding_note": f"{need} {p['sale_unit']} needed → rounded UP to {packs} {p['purchase_unit']} "
                             f"({units} {p['sale_unit']})",
        })
        g["total_excl_vat"] += lx
        g["total_vat"] += lv
        g["total_incl_vat"] += lx + lv
    sup_list = sorted(groups.values(), key=lambda g: g["supplier_id"])
    for g in sup_list:
        g["lines"].sort(key=lambda l: (l["days_cover_now"], l["sku"]))
    totals = {"suppliers": len(sup_list), "lines": sum(len(g["lines"]) for g in sup_list),
              "total_excl_vat": sum(g["total_excl_vat"] for g in sup_list),
              "total_vat": sum(g["total_vat"] for g in sup_list),
              "total_incl_vat": sum(g["total_incl_vat"] for g in sup_list)}
    data = {
        "status": "DRAFT", "requires_human_approval": True,
        "approval_note": "Draft only — requires owner approval. Nothing is sent to suppliers or KiotViet.",
        "as_of": config.DATA_END, "target_days_cover": tdc,
        "method": "order_units = ceil(velocity_14d × target_days_cover) − stock_units, rounded UP to full purchase packs; "
                  "dead-stock SKUs excluded.",
        "totals": totals, "suppliers": sup_list,
        "csv_columns": ["supplier_id", "supplier_name", "sku", "product_name", "order_packs", "purchase_unit",
                        "order_units", "pack_price_excl_vat", "vat_rate", "line_total_excl_vat", "line_vat",
                        "line_total_incl_vat"],
    }
    hl = [f"Draft reorder for {tdc:g} days cover: {totals['lines']} lines across {totals['suppliers']} suppliers, "
          f"{fmt_vnd(totals['total_excl_vat'])} excl. VAT / {fmt_vnd(totals['total_incl_vat'])} incl. VAT.",
          "DRAFT — requires human approval before any PO is issued."]
    for g in sup_list:
        if g["warning"]:
            hl.append(f"{g['supplier_name']}: {g['warning']}.")
    return _envelope("draft_reorder_sheet", data, hl)


# =========================================================================== 7. invoice detail
def get_invoice_xml_detail(invoice_id: str) -> dict:
    if not isinstance(invoice_id, str) or not invoice_id.strip():
        raise ToolArgumentError("invoice_id is required (INV-2026-XXX, PO-2026-XXX or <KHHDon>-<SHDon>)")
    key = invoice_id.strip().upper()
    conn = _connect()
    try:
        po_id = None
        if key.startswith("PO-"):
            po_id = key
        else:
            r = conn.execute("SELECT po_id FROM supplier_invoices_xml WHERE UPPER(invoice_id) = ? OR UPPER(einvoice_ref) = ?",
                             (key, key)).fetchone()
            if r is not None:
                po_id = r[0]
            elif key.startswith("INV-"):
                # INV-2026-009 -> PO-2026-009 (documents share a sequence)
                cand = "PO-" + key[4:]
                if conn.execute("SELECT 1 FROM purchase_orders WHERE po_id = ?", (cand,)).fetchone():
                    po_id = cand
        b = _load_po_bundle(conn, po_id) if po_id else None
        if b is None:
            return _envelope("get_invoice_xml_detail", {"requested_id": invoice_id}, [f"No PO or invoice '{invoice_id}'."],
                             ok=False, error="not_found")
        prods = _products(conn)
        m = _match_bundle(b, prods)
    finally:
        conn.close()
    po, xml = b["po"], b["xml"]
    raw = scrub_xml_text(xml["raw_xml"]) if xml else None
    parsed_preview = None
    if xml:
        parsed = misa_xml_parser.parse_xml_string(xml["raw_xml"].encode("utf-8"), xml["xml_filename"])
        parsed_preview = scrub_payload(parsed)
    name_map = []
    for l in b["po_lines"]:
        p = prods[l["sku"]]
        xl = next((x for x in b["xml_lines"] if x["sku"] == l["sku"]), None)
        name_map.append({"sku": l["sku"], "product_name": p["name"], "short_pos_name": p["short_pos_name"],
                         "xml_item_name": xl["item_name"] if xl else None,
                         "xml_sku_hint": xl["sku_hint"] if xl else None,
                         "matched_by": "supplier_item_code → sku mapping" if xl else None})
    data = {
        "requested_id": invoice_id, "po_id": po["po_id"], "invoice_id": xml["invoice_id"] if xml else None,
        "status": m["status"], "flags": m["flags"], "severity": m["severity"], "explanation": m["explanation"],
        "exposure": {k: m[k] for k in ("exposure_excl_vat", "exposure_vat", "exposure_incl_vat",
                                       "unclaimable_input_vat_vnd")},
        "po": {k: po[k] for k in ("po_id", "supplier_id", "supplier_name", "supplier_tax_code", "order_date",
                                  "received_date", "status", "notes", "total_excl_vat", "total_vat", "total_incl_vat")},
        "po_lines": [{**{k: l[k] for k in ("sku", "qty_ordered", "qty_received", "unit_label", "units_per_label",
                                            "unit_price_excl_vat", "vat_rate", "line_total_excl_vat", "line_vat",
                                            "line_total_incl_vat", "base_units_total")},
                      "product_name": prods[l["sku"]]["name"], "short_pos_name": prods[l["sku"]]["short_pos_name"]}
                     for l in b["po_lines"]],
        "xml": None if xml is None else {
            k: xml[k] for k in ("invoice_id", "einvoice_ref", "invoice_symbol", "invoice_number", "xml_filename",
                                "seller_name", "seller_tax_code", "issue_date", "risk_status", "currency",
                                "total_excl_vat", "total_vat", "total_incl_vat", "tax_authority_code", "parse_warnings")},
        "xml_lines": [{k: x[k] for k in ("line_no", "sku_hint", "sku", "item_name", "unit_label", "qty",
                                          "unit_price_excl_vat", "vat_rate", "vat_amount", "line_total_excl_vat",
                                          "line_total_incl_vat")} for x in b["xml_lines"]],
        "line_comparisons": m["line_comparisons"],
        "name_mapping": name_map,
        "raw_xml": raw,
        "parsed_json_preview": parsed_preview,
    }
    hl = [f"{po['po_id']} ↔ {xml['invoice_id'] if xml else 'no XML'}: {m['status']}.", m["explanation"]]
    return _envelope("get_invoice_xml_detail", data, hl)


# =========================================================================== 8. integration status
TOOL_SPECS: list[dict] = [
    {"name": "get_sales_summary",
     "description": "Revenue incl/excl VAT, VAT split 0/8/10%, gross profit & margin % (excl-VAT basis), order count, "
                    "avg basket, daily series, category margins, top/bottom 10 SKUs and yesterday snapshot.",
     "inputSchema": {"type": "object", "properties": {
         "date_from": {"type": "string", "format": "date", "description": "Inclusive start YYYY-MM-DD (default 2026-12-01)"},
         "date_to": {"type": "string", "format": "date", "description": "Inclusive end YYYY-MM-DD (default 2026-12-21)"},
         "days": {"type": "integer", "minimum": 1, "maximum": 366, "description": "Convenience: last N days ending date_to"}},
         "additionalProperties": False}},
    {"name": "get_low_stock_risks",
     "description": "Classify every SKU as stockout_risk / healthy / dead_stock from 14-day velocity, with packs+loose "
                    "stock breakdown and capital tied up in dead stock.",
     "inputSchema": {"type": "object", "properties": {
         "days_cover": {"type": "number", "minimum": 0.5, "maximum": 60, "default": 5,
                        "description": "Stockout-risk threshold in days of cover"}}, "additionalProperties": False}},
    {"name": "reconcile_invoices",
     "description": "Unit-normalised 3-way match of purchase orders vs parsed MISA supplier XML e-invoices. Flags "
                    "PRICE_SPIKE, QTY_MISMATCH, MISSING_XML, UNIT_MISMATCH_WARNING, TAX_RISK with VND exposure, plus "
                    "output cash-register e-invoice (HĐ từ MTT) status.",
     "inputSchema": {"type": "object", "properties": {
         "date_from": {"type": "string", "format": "date"}, "date_to": {"type": "string", "format": "date"}},
         "additionalProperties": False}},
    {"name": "get_shift_cashflow",
     "description": "Per-shift cash drawer reconciliation (sổ quỹ): cash vs transfer sales, expected vs counted cash, "
                    "variance VND, masked staff ids.",
     "inputSchema": {"type": "object", "properties": {
         "date_from": {"type": "string", "format": "date"}, "date_to": {"type": "string", "format": "date"},
         "days": {"type": "integer", "minimum": 1, "maximum": 366}}, "additionalProperties": False}},
    {"name": "get_product_detail",
     "description": "Diacritic-tolerant product lookup by SKU, name, POS short name or category: unit conversion, VAT, "
                    "pricing, margin, stock, velocity and PO/XML cost history.",
     "inputSchema": {"type": "object", "properties": {
         "query": {"type": "string", "minLength": 1, "maxLength": 200, "description": "e.g. 'coca', 'Hảo Hảo', 'BEV-001'"}},
         "required": ["query"], "additionalProperties": False}},
    {"name": "draft_reorder_sheet",
     "description": "Supplier-grouped DRAFT reorder sheet rounded up to full purchase packs, excl/incl VAT totals. "
                    "Always requires_human_approval=true; never sends anything.",
     "inputSchema": {"type": "object", "properties": {
         "target_days_cover": {"type": "number", "minimum": 1, "maximum": 60, "default": 10}},
         "additionalProperties": False}},
    {"name": "get_invoice_xml_detail",
     "description": "Side-by-side PO lines vs parsed MISA XML lines with base-unit math, status, exposure, PII-redacted "
                    "raw XML and parsed JSON. Accepts INV-2026-XXX, PO-2026-XXX or <KHHDon>-<SHDon>.",
     "inputSchema": {"type": "object", "properties": {
         "invoice_id": {"type": "string", "minLength": 3, "maxLength": 64, "description": "e.g. PO-2026-003 or INV-2026-007"}},
         "required": ["invoice_id"], "additionalProperties": False}},
    {"name": "get_integration_status",
     "description": "Mock-vs-live readiness for KiotViet and MISA meInvoice, PDP-law PII scrubbing status and the MCP tool inventory.",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
]


def get_integration_status() -> dict:
    conn = _connect()
    try:
        counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in (
            "products", "suppliers", "sales_orders", "sales_lines", "shifts", "purchase_orders",
            "supplier_invoices_xml", "output_einvoices")}
    finally:
        conn.close()
    xml_files = len(list(config.XML_DIR.glob("*.xml"))) if config.XML_DIR.exists() else 0
    data = {
        "store": {"store_name": config.STORE_NAME, "branch_name": config.BRANCH_NAME,
                  "data_window": {"date_from": config.DATA_START, "date_to": config.DATA_END}},
        "mode": "MOCK (SQLite + local XML) — synthetic POC data, read-only",
        "kiotviet": {
            "platform_name": "KiotViet (POS, inventory, purchase orders, shift cashflow)",
            "current": "mock", "source": f"SQLite {config.DB_PATH.name}",
            "live_requirements": [
                "Public API access requires the 'Gói Cao cấp' plan (~490.000 VND / branch / month — verify current pricing)",
                "Enable in KiotViet admin: Thiết lập -> Cửa hàng -> Kết nối API to obtain Client ID / Client Secret",
                "OAuth2 client-credentials token; store secrets in a vault, never in this repo",
            ],
            "concept_mapping": {"products": "products / inventory", "sales_orders + sales_lines": "invoices (sales)",
                                "purchase_orders": "purchase orders (nhập hàng)", "shifts": "cashflow / shift handover"},
            "ready": False,
        },
        "misa_meinvoice": {
            "platform_name": "MISA meInvoice (supplier XML in, cash-register e-invoices out)",
            "current": "mock", "source": f"{xml_files} XML files in data/misa_xml/ parsed by misa_xml_parser.py",
            "live_requirements": [
                "Register an app on the MISA Developer Portal (MEINVOICE for issuing/lookup; MEINVOICEBOT for "
                "inbound supplier-invoice collection) — confirm product codes with MISA",
                "Map XML <MHHDVu> supplier item codes to internal SKUs (supplier_item_code column)",
                "Output e-invoices: cash-register (HĐ từ MTT, symbol 1C26M…) status sync ACCEPTED/REJECTED/PENDING",
            ],
            "ready": False,
        },
        "pii": {
            "law": "Vietnam Personal Data Protection Law 91/2025/QH15 (effective 2026-01-01)",
            "scrubbing": "active", "customer_ids": "cust_XXXX (SHA256-salted)", "staff_ids": "staff_XX (SHA256-salted)",
            "stripped_key_patterns": ["name", "phone", "mobile", "email", "address", "cccd", "contact"],
            "xml_redacted_elements": ["SDThoai", "DCTDTu", "HVTNMHang", "CCCDan", "Fax"],
            "every_tool_output_scrubbed": True,
        },
        "llm": {"mode": "deterministic_offline",
                "anthropic_api_key_present": bool(os.environ.get("ANTHROPIC_API_KEY")),
                "note": "All numbers come from analytics.py; an LLM (Claude via MCP) only narrates tool output."},
        "mcp": {"transport": "stdio (JSON-RPC 2.0, newline-delimited)", "server_name": config.MCP_SERVER_NAME,
                "server_version": config.MCP_SERVER_VERSION, "entrypoint": "mcp_server.py",
                "tools": [{"tool_name": t["name"], "description": t["description"], "input_schema": t["inputSchema"]}
                          for t in TOOL_SPECS]},
        "row_counts": counts, "xml_files": xml_files,
        "migration_checklist": [
            "1. KiotViet: upgrade to Gói Cao cấp, enable Kết nối API, implement sync -> same SQLite concepts",
            "2. MISA: Developer Portal app + XML mailbox/bot ingestion -> misa_xml_parser.py (unchanged)",
            "3. Keep pii_scrubber.py in the path of every tool payload; rotate the salt per tenant",
        ],
    }
    hl = ["Running in MOCK mode on synthetic data (read-only).",
          f"{len(TOOL_SPECS)} MCP tools exposed over stdio; PII scrubbing active (PDP Law 91/2025/QH15).",
          "Go-live needs KiotViet 'Gói Cao cấp' API + MISA Developer Portal credentials (not included)."]
    return _envelope("get_integration_status", data, hl)


# =========================================================================== registry
TOOL_FUNCS: dict[str, Callable[..., dict]] = {
    "get_sales_summary": get_sales_summary,
    "get_low_stock_risks": get_low_stock_risks,
    "reconcile_invoices": reconcile_invoices,
    "get_shift_cashflow": get_shift_cashflow,
    "get_product_detail": get_product_detail,
    "draft_reorder_sheet": draft_reorder_sheet,
    "get_invoice_xml_detail": get_invoice_xml_detail,
    "get_integration_status": get_integration_status,
}


def call_tool(name: str, arguments: dict | None = None) -> dict:
    """Dispatch by name with argument validation against TOOL_SPECS."""
    if name not in TOOL_FUNCS:
        raise KeyError(name)
    args = dict(arguments or {})
    spec = next(t for t in TOOL_SPECS if t["name"] == name)["inputSchema"]
    allowed = set(spec.get("properties", {}))
    unknown = set(args) - allowed
    if unknown:
        raise ToolArgumentError(f"Unknown argument(s) for {name}: {sorted(unknown)}")
    missing = [k for k in spec.get("required", []) if k not in args]
    if missing:
        raise ToolArgumentError(f"Missing required argument(s) for {name}: {missing}")
    return TOOL_FUNCS[name](**args)
