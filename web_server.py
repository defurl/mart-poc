"""Pure-stdlib JSON API + static file server for the Z-Mart Demo POC.

    python web_server.py            # http://127.0.0.1:8795
    python web_server.py --port 9000
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import agent_router  # noqa: E402
import analytics  # noqa: E402
import config  # noqa: E402
from pii_scrubber import scrub_payload  # noqa: E402

log = logging.getLogger("zmart.web")

MIME = {
    ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8", ".svg": "image/svg+xml",
    ".json": "application/json; charset=utf-8", ".png": "image/png", ".ico": "image/x-icon",
}
MAX_BODY = 64 * 1024

PLACEHOLDER_HTML = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>{config.STORE_NAME} · Manager POC</title></head>
<body style="font-family:system-ui,sans-serif;max-width:640px;margin:40px auto;line-height:1.5">
<h1>{config.STORE_NAME} · Manager POC</h1>
<p>The API is running. The dashboard UI (<code>static/index.html</code>) has not been built yet.</p>
<p>Try <a href="/api/health">/api/health</a>, <a href="/api/overview">/api/overview</a>,
<a href="/api/invoices">/api/invoices</a> or <a href="/api/integration">/api/integration</a>.</p>
</body></html>"""


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _q(qs: dict, key: str) -> str | None:
    v = qs.get(key)
    return v[0].strip() if v and v[0].strip() else None


def _range_args(qs: dict) -> dict:
    args: dict[str, Any] = {}
    days = _q(qs, "days")
    if days is not None:
        if days not in {"7", "14", "21"}:
            raise ApiError(400, "bad_request", "days must be 7, 14 or 21")
        args["days"] = int(days)
    for k in ("date_from", "date_to"):
        if _q(qs, k):
            args[k] = _q(qs, k)
    return args


def _num(qs: dict, key: str, default: float) -> float:
    raw = _q(qs, key)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError:
        raise ApiError(400, "bad_request", f"{key} must be a number") from None


def _tool(name: str, args: dict | None = None) -> dict:
    try:
        return analytics.call_tool(name, args or {})
    except analytics.ToolArgumentError as exc:
        raise ApiError(400, "bad_request", str(exc)) from None


# --------------------------------------------------------------------------- route handlers
def api_health(qs):
    return {"ok": True, "service": "zmart-store-manager-poc", "store": config.STORE_NAME,
            "source_mode": config.SOURCE_MODE, "today": config.TODAY, "db_present": config.DB_PATH.exists()}


def api_overview(qs):
    full = _tool("get_sales_summary")["data"]
    d14 = _tool("get_sales_summary", {"days": 14})["data"]
    rec = _tool("reconcile_invoices")["data"]
    stock = _tool("get_low_stock_risks")["data"]
    shifts = _tool("get_shift_cashflow")["data"]
    integ = _tool("get_integration_status")["data"]
    rs, ss, sh, out = rec["summary"], stock["summary"], shifts["summary"], rec["output_einvoices"]
    y = full["yesterday"]
    kpis = [
        {"id": "revenue", "label": "Revenue (incl. VAT)", "value": full["revenue_incl_vat"], "display": analytics.fmt_vnd(full["revenue_incl_vat"]), "tone": "neutral"},
        {"id": "gross_margin", "label": "Gross margin", "value": full["gross_margin_pct"], "display": f"{full['gross_margin_pct']}%", "tone": "good"},
        {"id": "yesterday", "label": "Yesterday revenue", "value": y["revenue_incl_vat"], "display": analytics.fmt_vnd(y["revenue_incl_vat"]),
         "delta_pct": (y.get("vs_same_weekday_last_week") or {}).get("change_pct"), "tone": "neutral"},
        {"id": "flagged_pos", "label": "Flagged POs", "value": rs["flagged"], "display": f"{rs['flagged']}/{rs['po_count']}", "tone": "bad"},
        {"id": "overcharge", "label": "Supplier overcharge", "value": rs["overcharge_incl_vat"], "display": analytics.fmt_vnd(rs["overcharge_incl_vat"]), "tone": "bad"},
        {"id": "stockout", "label": "Stockout risks", "value": ss["stockout_risk"], "display": str(ss["stockout_risk"]), "tone": "warn"},
        {"id": "cash_variance", "label": "Net cash variance", "value": sh["net_variance_vnd"], "display": analytics.fmt_vnd(sh["net_variance_vnd"]), "tone": "bad" if sh["net_variance_vnd"] else "good"},
    ]
    sev_rank = {"critical": 0, "warning": 1}
    alerts = []
    for r in sorted((r for r in rec["rows"] if r["status"] != "MATCHED"), key=lambda r: sev_rank.get(r["severity"], 2)):
        alerts.append({"severity": r["severity"], "area": "invoices", "title": f"{r['po_id']} · {r['status']}",
                       "detail": r["explanation"], "amount_vnd": r["exposure_incl_vat"] or r["unclaimable_input_vat_vnd"],
                       "link": f"#invoices?open={r['po_id']}"})
    for i in sorted((i for i in stock["items"] if i["status"] == "stockout_risk"), key=lambda i: i["days_cover"]):
        alerts.append({"severity": "warning", "area": "inventory", "title": f"{i['product_name']} · {i['days_cover']} days cover",
                       "detail": i["stock_breakdown"], "amount_vnd": i["daily_revenue_at_risk_incl_vat"], "link": "#inventory"})
    for v in sh["variance_shifts"]:
        alerts.append({"severity": "critical" if v["variance_vnd"] < 0 else "warning", "area": "sales",
                       "title": f"Cash variance {v['shift_date']} {v['shift_type']}", "detail": v.get("note") or "",
                       "amount_vnd": v["variance_vnd"], "link": "#sales"})
    for k in ("REJECTED", "PENDING"):
        c = out["counts"].get(k, {}).get("count", 0)
        if c:
            alerts.append({"severity": "critical" if k == "REJECTED" else "warning", "area": "invoices",
                           "title": f"{c} output e-invoice(s) {k}", "detail": out["label"],
                           "amount_vnd": out["counts"][k]["amount_incl_vat"], "link": "#invoices"})
    return {
        "ok": True,
        "store": {"store_name": config.STORE_NAME, "branch_name": config.BRANCH_NAME, "today": config.TODAY,
                  "data_start": config.DATA_START, "data_end": config.DATA_END, "currency": config.CURRENCY,
                  "source_mode": config.SOURCE_MODE},
        "kpis": kpis, "daily": d14["daily"], "category_margins": full["category_margins"],
        "alerts": alerts, "highlights": full.get("highlights", []),
        "integration": {"mode": integ["mode"], "kiotviet": integ["kiotviet"]["current"],
                        "misa_meinvoice": integ["misa_meinvoice"]["current"], "mcp_tools": len(integ["mcp"]["tools"]),
                        "pii_scrubbing": integ["pii"]["scrubbing"], "llm_mode": integ["llm"]["mode"]},
    }


def api_sales(qs):
    return _tool("get_sales_summary", _range_args(qs))


def api_shifts(qs):
    return _tool("get_shift_cashflow", _range_args(qs))


def api_inventory(qs):
    risks = _tool("get_low_stock_risks", {"days_cover": _num(qs, "days_cover", config.DEFAULT_DAYS_COVER)})
    reorder = _tool("draft_reorder_sheet")["data"]
    risks["reorder_summary"] = {"status": reorder["status"], "target_days_cover": reorder["target_days_cover"],
                                "totals": reorder["totals"], "requires_human_approval": reorder["requires_human_approval"]}
    return risks


def api_reorder(qs):
    return _tool("draft_reorder_sheet", {"target_days_cover": _num(qs, "target_days_cover", 10)})


def api_invoices(qs):
    args = {k: _q(qs, k) for k in ("date_from", "date_to") if _q(qs, k)}
    return _tool("reconcile_invoices", args)


def api_invoice_detail(qs, inv_id: str):
    r = _tool("get_invoice_xml_detail", {"invoice_id": inv_id})
    if not r.get("ok"):
        raise ApiError(404, "not_found", f"No PO or invoice '{inv_id}'")
    return r


def api_product(qs):
    q = _q(qs, "q")
    if not q:
        raise ApiError(400, "bad_request", "query parameter 'q' is required")
    r = _tool("get_product_detail", {"query": q[:200]})
    if not r.get("ok"):
        raise ApiError(404, "not_found", f"No product matched '{q[:60]}'")
    return r


def api_integration(qs):
    r = _tool("get_integration_status")
    r["demo_prompts"] = agent_router.DEMO_PROMPTS
    return r


GET_ROUTES = {
    "/api/health": api_health, "/api/overview": api_overview, "/api/sales": api_sales, "/api/shifts": api_shifts,
    "/api/inventory": api_inventory, "/api/reorder": api_reorder, "/api/invoices": api_invoices,
    "/api/product": api_product, "/api/integration": api_integration,
}


class Handler(BaseHTTPRequestHandler):
    server_version = "ZMartPOC/1.0"
    sys_version = ""

    def log_message(self, fmt, *args):  # quiet by default; route to logging
        log.debug("%s - %s", self.address_string(), fmt % args)

    # ---------------------------------------------------------------- helpers
    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, payload: Any) -> None:
        body = json.dumps(scrub_payload(payload), ensure_ascii=False, default=str).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _err(self, status: int, code: str, message: str) -> None:
        self._json(status, {"ok": False, "error": code, "message": message})

    def _guard(self, fn) -> None:
        try:
            fn()
        except ApiError as e:
            self._err(e.status, e.code, e.message)
        except Exception:  # never leak tracebacks
            log.exception("unhandled error on %s %s", self.command, self.path)
            self._err(500, "internal_error", "Internal server error")

    # ---------------------------------------------------------------- GET
    def do_GET(self) -> None:
        self._guard(self._get)

    do_HEAD = do_GET

    def _get(self) -> None:
        parsed = urlparse(self.path)
        path, qs = parsed.path, parse_qs(parsed.query)
        if path.startswith("/api/"):
            path = path.rstrip("/") or path
            if path in GET_ROUTES:
                return self._json(200, GET_ROUTES[path](qs))
            if path.startswith("/api/invoices/"):
                inv_id = unquote(path[len("/api/invoices/"):]).strip()
                if not inv_id or "/" in inv_id or len(inv_id) > 64:
                    raise ApiError(404, "not_found", "Unknown invoice id")
                return self._json(200, api_invoice_detail(qs, inv_id))
            if path == "/api/chat":
                raise ApiError(405, "method_not_allowed", "Use POST /api/chat")
            raise ApiError(404, "not_found", f"Unknown endpoint {path}")
        if path in ("/", "/index.html"):
            index = config.STATIC_DIR / "index.html"
            if index.is_file():
                return self._send(200, index.read_bytes(), MIME[".html"])
            return self._send(200, PLACEHOLDER_HTML.encode("utf-8"), MIME[".html"])
        if path.startswith("/static/"):
            return self._static(path[len("/static/"):])
        raise ApiError(404, "not_found", "Not found")

    def _static(self, rel: str) -> None:
        rel = unquote(rel)
        if not rel or "\x00" in rel or "\\" in rel or any(p in ("..", "") for p in rel.split("/")):
            raise ApiError(403, "forbidden", "Forbidden path")
        root = Path(config.STATIC_DIR).resolve()
        target = (root / rel).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            raise ApiError(403, "forbidden", "Forbidden path") from None
        if not target.is_file():
            raise ApiError(404, "not_found", "Not found")
        ctype = MIME.get(target.suffix.lower())
        if not ctype:
            raise ApiError(403, "forbidden", "Unsupported file type")
        self._send(200, target.read_bytes(), ctype)

    # ---------------------------------------------------------------- POST
    def do_POST(self) -> None:
        self._guard(self._post)

    def _post(self) -> None:
        path = urlparse(self.path).path.rstrip("/")
        if path != "/api/chat":
            raise ApiError(404, "not_found", f"Unknown endpoint {path}")
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ApiError(400, "bad_request", "Invalid Content-Length") from None
        if length <= 0:
            raise ApiError(400, "bad_request", "Request body required")
        if length > MAX_BODY:
            raise ApiError(413, "payload_too_large", "Request body too large")
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError(400, "bad_request", "Body must be valid JSON") from None
        if not isinstance(body, dict):
            raise ApiError(400, "bad_request", "Body must be a JSON object")
        msg = body.get("message")
        if not isinstance(msg, str) or not msg.strip():
            raise ApiError(400, "bad_request", "'message' must be a non-empty string")
        lang = body.get("lang") if body.get("lang") in ("en", "vi") else "en"
        self._json(200, agent_router.answer_manager_query(msg, lang))


def create_server(host: str = config.HOST, port: int = config.PORT) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads = True
    return srv


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Z-Mart Demo POC web server")
    ap.add_argument("--host", default=config.HOST)
    ap.add_argument("--port", type=int, default=config.PORT)
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    srv = create_server(a.host, a.port)
    print(f"Z-Mart POC running at http://{a.host}:{srv.server_address[1]}  (Ctrl+C to stop)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
