"""End-to-end tests for the Z-Mart Demo POC (stdlib unittest only).

    python -m unittest tests/test_poc.py -v
"""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import agent_router  # noqa: E402
import analytics  # noqa: E402
import config  # noqa: E402
import misa_xml_parser  # noqa: E402
import web_server  # noqa: E402

TOOL_NAMES = ["get_sales_summary", "get_low_stock_risks", "reconcile_invoices", "get_shift_cashflow",
              "get_product_detail", "draft_reorder_sheet", "get_invoice_xml_detail", "get_integration_status"]
TOOL_SAMPLE_ARGS = {"get_product_detail": {"query": "coca"}, "get_invoice_xml_detail": {"invoice_id": "PO-2026-003"}}

GET_ENDPOINTS = ["/api/health", "/api/overview", "/api/sales", "/api/sales?days=7", "/api/shifts?days=14",
                 "/api/inventory?days_cover=5", "/api/reorder?target_days_cover=10", "/api/invoices",
                 "/api/invoices/PO-2026-003", "/api/invoices/INV-2026-005", "/api/invoices/PO-2026-009",
                 "/api/product?q=coca", "/api/integration"]

CHAT_CASES = [
    ("Give me the morning briefing", "en", "daily_brief", {"get_sales_summary", "reconcile_invoices", "get_low_stock_risks"}),
    ("Tổng hợp nhanh sáng nay", "vi", "daily_brief", {"get_sales_summary", "reconcile_invoices", "get_low_stock_risks"}),
    ("How was revenue yesterday?", "en", "sales", {"get_sales_summary"}),
    ("Doanh thu hôm qua thế nào", "vi", "sales", {"get_sales_summary"}),
    ("Any price spike from suppliers?", "en", "reconcile", {"reconcile_invoices", "get_invoice_xml_detail"}),
    ("đối soát lệch giá", "vi", "reconcile", {"reconcile_invoices", "get_invoice_xml_detail"}),
    ("thieu hoa don", "vi", "reconcile", {"reconcile_invoices", "get_invoice_xml_detail"}),
    ("Show rejected output e-invoices", "en", "output_einvoices", {"reconcile_invoices"}),
    ("hóa đơn đầu ra bị từ chối", "vi", "output_einvoices", {"reconcile_invoices"}),
    ("What is low stock? Please reorder", "en", "stock", {"get_low_stock_risks", "draft_reorder_sheet"}),
    ("hàng sắp hết, đặt hàng giúp", "vi", "stock", {"get_low_stock_risks", "draft_reorder_sheet"}),
    ("Cash drawer variance by shift", "en", "shift", {"get_shift_cashflow"}),
    ("ca nào lệch két tiền", "vi", "shift", {"get_shift_cashflow"}),
    ("KiotViet and MISA integration status", "en", "integration", {"get_integration_status"}),
    ("tích hợp kiotviet", "vi", "integration", {"get_integration_status"}),
    ("Look up Red Bull", "en", "product", {"get_product_detail"}),
    ("tra cứu mì Hảo Hảo", "vi", "product", {"get_product_detail"}),
    ("Explain PO-2026-005", "en", "invoice", {"get_invoice_xml_detail"}),
    ("kiểm tra INV-2026-007", "vi", "invoice", {"get_invoice_xml_detail"}),
    ("hello", "en", "fallback", {"get_sales_summary"}),
]


def _db():
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _raw_pii() -> list[str]:
    conn = _db()
    try:
        vals: set[str] = set()
        for row in conn.execute("SELECT customer_name, customer_phone, customer_address FROM sales_orders"):
            vals.update(v for v in row if v)
        for row in conn.execute("SELECT full_name, phone FROM staff"):
            vals.update(v for v in row if v)
    finally:
        conn.close()
    return sorted(v for v in vals if len(v) >= 6)


class _ServerMixin:
    srv = None
    base = ""

    @classmethod
    def start_server(cls):
        cls.srv = web_server.create_server("127.0.0.1", 0)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def stop_server(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def req(self, path, body=None, raw: bytes | None = None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        r = urllib.request.Request(self.base + path, data=data, method="POST" if data is not None else "GET",
                                   headers={"Content-Type": "application/json"} if data is not None else {})
        try:
            with urllib.request.urlopen(r, timeout=30) as resp:
                return resp.status, dict(resp.headers), resp.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read().decode("utf-8")


# =========================================================================== XML
class TestXmlParsing(unittest.TestCase):
    def test_all_10_xml_parse(self):
        files = sorted(config.XML_DIR.glob("*.xml"))
        self.assertEqual(len(files), 10)
        for f in files:
            inv = misa_xml_parser.parse_file(f)
            self.assertTrue(inv["invoice_id"], f.name)
            self.assertGreater(len(inv["lines"]), 0, f.name)
            self.assertEqual(inv["total_excl_vat"] + inv["total_vat"], inv["total_incl_vat"], f.name)


# =========================================================================== numbers
class TestSalesReconciliation(unittest.TestCase):
    def test_sales_summary_matches_raw_sql(self):
        d = analytics.call_tool("get_sales_summary", {})["data"]
        conn = _db()
        try:
            r = conn.execute(
                "SELECT SUM(l.line_total_incl_vat), SUM(l.line_total_excl_vat), SUM(l.vat_amount), "
                "SUM(l.gross_profit_excl_vat), SUM(l.qty_units * l.unit_cost_excl_vat), COUNT(DISTINCT o.order_id) "
                "FROM sales_lines l JOIN sales_orders o ON o.order_id = l.order_id "
                "WHERE o.order_date BETWEEN ? AND ?", (config.DATA_START, config.DATA_END)).fetchone()
        finally:
            conn.close()
        self.assertEqual(d["revenue_incl_vat"], r[0])
        self.assertEqual(d["revenue_excl_vat"], r[1])
        self.assertEqual(d["vat_total"], r[2])
        self.assertEqual(d["gross_profit_excl_vat"], r[3])
        self.assertEqual(d["revenue_excl_vat"] + d["vat_total"], d["revenue_incl_vat"])
        self.assertEqual(d["order_count"], r[5])
        self.assertAlmostEqual(d["gross_margin_pct"], round(100 * r[3] / r[1], 2), places=2)


# =========================================================================== anomalies
class TestPlantedAnomalies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rec = analytics.call_tool("reconcile_invoices", {})["data"]
        cls.by_po = {r["po_id"]: r for r in cls.rec["rows"]}

    def test_invoice_anomalies(self):
        expected = {"PO-2026-003": "PRICE_SPIKE", "PO-2026-005": "QTY_MISMATCH", "PO-2026-009": "MISSING_XML",
                    "PO-2026-007": "UNIT_MISMATCH_WARNING", "PO-2026-008": "TAX_RISK"}
        for po, status in expected.items():
            self.assertEqual(self.by_po[po]["status"], status, po)
            self.assertIn(status, self.by_po[po]["flags"])
        flagged = {p for p, r in self.by_po.items() if r["status"] != "MATCHED"}
        self.assertEqual(flagged, set(expected))
        self.assertGreater(self.by_po["PO-2026-003"]["exposure_incl_vat"], 0)
        self.assertGreater(self.by_po["PO-2026-005"]["exposure_incl_vat"], 0)
        self.assertIsNone(self.by_po["PO-2026-009"]["invoice_id"])
        self.assertEqual(self.rec["summary"]["overcharge_incl_vat"],
                         self.by_po["PO-2026-003"]["exposure_incl_vat"] + self.by_po["PO-2026-005"]["exposure_incl_vat"])

    def test_shift_variances(self):
        s = analytics.call_tool("get_shift_cashflow", {})["data"]
        v = {(x["shift_date"], x["shift_type"]): x["variance_vnd"] for x in s["shifts"] if x["variance_vnd"]}
        self.assertEqual(v, {("2026-12-20", "evening"): -185000, ("2026-12-17", "morning"): 45000})
        conn = _db()
        try:
            raw = {(r[0], r[1]): r[2] for r in conn.execute(
                "SELECT shift_date, shift_type, variance_vnd FROM shifts WHERE variance_vnd != 0")}
        finally:
            conn.close()
        self.assertEqual(raw, v)

    def test_stock_risks(self):
        items = analytics.call_tool("get_low_stock_risks", {})["data"]["items"]
        risk = [i for i in items if i["status"] == "stockout_risk"]
        dead = [i for i in items if i["status"] == "dead_stock"]
        self.assertEqual(len(risk), 6)
        self.assertTrue(all(i["days_cover"] < 4.5 for i in risk))
        self.assertEqual(len(dead), 5)
        self.assertTrue(all(i["days_cover"] > 45 for i in dead))

    def test_output_einvoices(self):
        counts = self.rec["output_einvoices"]["counts"]
        self.assertEqual(counts["REJECTED"]["count"], 2)
        self.assertEqual(counts["PENDING"]["count"], 3)
        conn = _db()
        try:
            raw = dict(conn.execute("SELECT status, COUNT(*) FROM output_einvoices GROUP BY status").fetchall())
        finally:
            conn.close()
        self.assertEqual(raw.get("REJECTED"), 2)
        self.assertEqual(raw.get("PENDING"), 3)


# =========================================================================== PII
class TestPiiLeak(_ServerMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pii = _raw_pii()
        cls.start_server()

    @classmethod
    def tearDownClass(cls):
        cls.stop_server()

    def assertNoPii(self, text: str, where: str):
        leaks = [p for p in self.pii if p in text]
        self.assertEqual(leaks, [], f"PII leaked in {where}: {leaks[:3]}")

    def test_pii_fixture_non_empty(self):
        self.assertGreater(len(self.pii), 100)

    def test_tools_have_no_pii(self):
        for name in TOOL_NAMES:
            out = analytics.call_tool(name, TOOL_SAMPLE_ARGS.get(name, {}))
            self.assertNoPii(json.dumps(out, ensure_ascii=False), name)
        for po in [f"PO-2026-{i:03d}" for i in range(1, 12)]:
            out = analytics.call_tool("get_invoice_xml_detail", {"invoice_id": po})
            self.assertNoPii(json.dumps(out, ensure_ascii=False), po)

    def test_api_and_chat_have_no_pii(self):
        for path in GET_ENDPOINTS:
            status, _, body = self.req(path)
            self.assertEqual(status, 200, path)
            self.assertNoPii(body, path)
        for msg, lang, _, _ in CHAT_CASES:
            status, _, body = self.req("/api/chat", {"message": msg, "lang": lang})
            self.assertEqual(status, 200, msg)
            self.assertNoPii(body, f"chat:{msg}")


# =========================================================================== HTTP
class TestHttpApi(_ServerMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.start_server()

    @classmethod
    def tearDownClass(cls):
        cls.stop_server()

    def test_all_get_endpoints(self):
        for path in GET_ENDPOINTS:
            status, headers, body = self.req(path)
            self.assertEqual(status, 200, path)
            self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8", path)
            self.assertEqual(headers["Cache-Control"], "no-store", path)
            self.assertTrue(json.loads(body)["ok"], path)

    def test_overview_shape(self):
        d = json.loads(self.req("/api/overview")[2])
        self.assertEqual(len(d["daily"]), 14)
        self.assertEqual(d["store"]["store_name"], config.STORE_NAME)
        self.assertGreaterEqual(len(d["kpis"]), 6)
        self.assertTrue(d["category_margins"])
        links = {a["link"] for a in d["alerts"]}
        self.assertIn("#invoices?open=PO-2026-003", links)
        self.assertIn("#inventory", links)
        self.assertIn("#sales", links)
        rev = next(k for k in d["kpis"] if k["id"] == "revenue")
        self.assertEqual(rev["value"], analytics.call_tool("get_sales_summary", {})["data"]["revenue_incl_vat"])

    def test_integration_has_demo_prompts(self):
        d = json.loads(self.req("/api/integration")[2])
        self.assertEqual(d["demo_prompts"], agent_router.DEMO_PROMPTS)

    def test_sales_days_filter(self):
        d = json.loads(self.req("/api/sales?days=7")[2])
        self.assertEqual(d["data"]["period"]["days"], 7)
        self.assertEqual(self.req("/api/sales?days=5")[0], 400)

    def test_errors(self):
        status, headers, body = self.req("/api/invoices/PO-2026-999")
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(body)["error"], "not_found")
        self.assertEqual(self.req("/api/product?q=")[0], 400)
        self.assertEqual(self.req("/api/product")[0], 400)
        self.assertEqual(self.req("/api/nope")[0], 404)
        self.assertIn(self.req("/static/../config.py")[0], (403, 404))
        self.assertIn(self.req("/static/%2e%2e/config.py")[0], (403, 404))
        self.assertIn(self.req("/static/..%5cconfig.py")[0], (403, 404))
        self.assertEqual(self.req("/api/chat", {"message": "  "})[0], 400)
        self.assertEqual(self.req("/api/chat", raw=b"{not json")[0], 400)
        self.assertEqual(self.req("/api/chat", [1, 2])[0], 400)
        status, headers, body = self.req("/api/chat", raw=b"{not json")
        self.assertNotIn("Traceback", body)
        self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")

    def test_root_html(self):
        r = urllib.request.urlopen(self.base + "/", timeout=10)
        self.assertEqual(r.status, 200)
        self.assertTrue(r.headers["Content-Type"].startswith("text/html"))
        self.assertIn(config.STORE_NAME, r.read().decode("utf-8"))

    def test_chat_post(self):
        status, _, body = self.req("/api/chat", {"message": "Tổng hợp nhanh", "lang": "vi"})
        self.assertEqual(status, 200)
        d = json.loads(body)
        self.assertEqual(d["lang"], "vi")
        self.assertEqual(len(d["tool_calls"]), 3)
        self.assertEqual(d["mode"], "deterministic_offline")


# =========================================================================== MCP
class TestMcpStdio(unittest.TestCase):
    def test_mcp_session(self):
        msgs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "ping"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "reconcile_invoices", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "get_sales_summary", "arguments": {"days": 7}}},
            {"jsonrpc": "2.0", "id": 6, "method": "tools/call",
             "params": {"name": "get_invoice_xml_detail", "arguments": {"invoice_id": "PO-2026-003"}}},
        ]
        stdin = "".join(json.dumps(m) + "\n" for m in msgs).encode("utf-8")
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        proc = subprocess.run([sys.executable, str(ROOT / "mcp_server.py")], input=stdin, capture_output=True,
                              timeout=60, cwd=str(ROOT), env=env)
        lines = [ln for ln in proc.stdout.decode("utf-8").splitlines() if ln.strip()]
        resp = {}
        for ln in lines:
            m = json.loads(ln)
            self.assertEqual(m["jsonrpc"], "2.0")
            self.assertNotIn("error", m, m)
            resp[m["id"]] = m["result"]
        self.assertEqual(sorted(resp), [1, 2, 3, 4, 5, 6])  # no reply to the notification
        self.assertIn("protocolVersion", resp[1])
        self.assertIn("tools", resp[1]["capabilities"])
        self.assertEqual(resp[2], {})
        self.assertEqual(len(resp[3]["tools"]), 8)
        self.assertEqual({t["name"] for t in resp[3]["tools"]}, set(TOOL_NAMES))
        for i in (4, 5, 6):
            self.assertIs(resp[i]["isError"], False)
            payload = json.loads(resp[i]["content"][0]["text"])
            self.assertTrue(payload["ok"])
        rec = json.loads(resp[4]["content"][0]["text"])["data"]
        self.assertEqual(rec["summary"]["flagged"], 5)
        det = json.loads(resp[6]["content"][0]["text"])["data"]
        self.assertEqual(det["status"], "PRICE_SPIKE")


# =========================================================================== router
class TestAgentRouter(unittest.TestCase):
    def test_intents_en_vi(self):
        for msg, lang, intent, tools in CHAT_CASES:
            with self.subTest(msg=msg):
                r = agent_router.answer_manager_query(msg, lang)
                self.assertTrue(r["ok"])
                self.assertEqual(r["lang"], lang)
                self.assertEqual(r["intent"], intent)
                self.assertEqual({c["tool"] for c in r["tool_calls"]}, tools)
                self.assertTrue(all(c["ok"] and c["duration_ms"] >= 0 for c in r["tool_calls"]))
                self.assertTrue(r["answer"].strip())
                self.assertTrue(r["follow_ups"])
                self.assertTrue(r["pii_scrubbed"])
                self.assertEqual(r["mode"], "deterministic_offline")
                for k in r["summary_kpis"]:
                    self.assertEqual(set(k), {"label", "value", "tone"})
                self.assertEqual(set(r["table"]), {"title", "columns", "rows"})

    def test_answers_use_live_numbers(self):
        s = analytics.call_tool("get_sales_summary", {})["data"]
        r = agent_router.answer_manager_query("revenue", "en")
        self.assertIn(analytics.fmt_vnd(s["revenue_incl_vat"]), r["answer"])
        rec = analytics.call_tool("reconcile_invoices", {})["data"]["summary"]
        r = agent_router.answer_manager_query("đối soát", "vi")
        self.assertIn(analytics.fmt_vnd(rec["overcharge_incl_vat"]), r["answer"])
        r = agent_router.answer_manager_query("lệch két", "vi")
        self.assertIn("-185,000", r["answer"])

    def test_specific_anomaly_detail(self):
        r = agent_router.answer_manager_query("which PO has a quantity mismatch?", "en")
        det = [c for c in r["tool_calls"] if c["tool"] == "get_invoice_xml_detail"]
        self.assertEqual(det[0]["arguments"], {"invoice_id": "PO-2026-005"})
        r = agent_router.answer_manager_query("thiếu hóa đơn", "vi")
        det = [c for c in r["tool_calls"] if c["tool"] == "get_invoice_xml_detail"]
        self.assertEqual(det[0]["arguments"], {"invoice_id": "PO-2026-009"})

    def test_demo_prompts(self):
        self.assertEqual(len(agent_router.DEMO_PROMPTS["en"]), 8)
        self.assertEqual(len(agent_router.DEMO_PROMPTS["vi"]), 8)
        for lang, prompts in agent_router.DEMO_PROMPTS.items():
            intents = {agent_router.answer_manager_query(p, lang)["intent"] for p in prompts}
            self.assertEqual(len(intents), 8, (lang, intents))

    def test_unknown_id_and_product(self):
        r = agent_router.answer_manager_query("PO-2026-999", "en")
        self.assertTrue(r["ok"])
        self.assertFalse(r["tool_calls"][0]["ok"])


if __name__ == "__main__":
    unittest.main()
