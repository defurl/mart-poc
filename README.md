# Z-Mart Demo — Convenience Store Manager Helper AI (POC)

A self-contained, **zero-credential, zero-pip-install** working proof of concept showing how a Claude-powered Manager Helper Agent interacts with **KiotViet-style POS/inventory data** and **MISA meInvoice-style XML e-invoices** for a convenience store (`Z-Mart Demo`, `Cầu Giấy · POC Branch`).

Everything runs locally on **Python 3.12 stdlib** with synthetic data (21 days, `01–21 Dec 2026`). No live KiotViet plan, MISA Developer Portal approval, or Anthropic API key is required to run or demo.

---

## Quickstart (1 command)

On Windows:
- Double-click **`start_poc.bat`**, or run **`.\start_poc.ps1`** in PowerShell.
- Or directly:
  ```powershell
  python seed_data.py     # optional; DB & 10 XMLs are already seeded
  python web_server.py    # http://127.0.0.1:8795
  ```

Open **`http://127.0.0.1:8795/#overview`**. Press `Ctrl+C` in the terminal to stop the server.

---

## Architecture (Deterministic Core + Thin AI Layer)

```text
KiotViet POS (mocked)  ──┐
                         ├──> SQLite (data/store.db) + MISA XMLs (data/misa_xml/*.xml)
MISA XML parser        ──┘                 │
                                           ▼
                         analytics.py (8 deterministic SQL/Python tools)
                         + pii_scrubber.py (masks customer/staff PII)
                              │                          │
                              ▼                          ▼
                   web_server.py (port 8795)       mcp_server.py (stdio JSON-RPC 2.0)
                   + agent_router.py (EN/VI)       └─> Claude Desktop / Claude Code
                   └─> static/ Dashboard UI
```

**Why it's structured this way:**
- **Vendor-decoupled schema:** Internal tables and tools use store concepts (`products`, `sales_orders`, `purchase_orders`, `supplier_invoices_xml`, `output_einvoices`, `shifts`), so real KiotViet/MISA sync scripts can drop in later without rewriting the agent or dashboard.
- **Deterministic math:** Revenue, gross margin (excl. VAT basis), VAT splits (0%/8%/10%), cash-drawer variance, reorder quantities, and PO-vs-XML discrepancies are calculated in SQL/Python—never guessed by an LLM.
- **PII scrubbing (PDP Law 91/2025/QH15 awareness):** Raw customer names, phone numbers, addresses, and staff contact details exist only in SQLite to prove `pii_scrubber.py` strips/masks them (`cust_XXXX`, `staff_XX`) before any tool output leaves the backend.
- **Read-only + human-in-the-loop drafts:** Reorder sheets are drafts for owner review/CSV export only. Tax invoices and stock counts are never modified automatically.

---

## Connecting Real Claude via MCP (`mcp_server.py`)

`mcp_server.py` is a pure-stdlib MCP JSON-RPC 2.0 stdio server exposing all 8 tools from `analytics.py`.

**Claude Code:**
```powershell
claude mcp add zmart-poc -- python D:\CODE\store-manager-poc\mcp_server.py
```

**Claude Desktop:** Paste `claude_desktop_config.snippet.json` (also accessible via the **MCP Setup** modal inside the dashboard) into your Claude Desktop config:
```json
{
  "mcpServers": {
    "zmart-store-manager-poc": {
      "command": "C:\\Users\\zilus\\AppData\\Local\\Programs\\Python\\Python312\\python.exe",
      "args": ["D:\\CODE\\store-manager-poc\\mcp_server.py"],
      "env": { "PYTHONIOENCODING": "utf-8" }
    }
  }
}
```

### Exposed Tools (8)
| Tool | Purpose |
|---|---|
| `get_sales_summary` | Revenue (incl/excl VAT), VAT split (0%/8%/10%), gross profit & margin %, daily series, category margins, top/bottom SKUs |
| `get_low_stock_risks` | Stockout risks (<5d cover), healthy stock, dead stock (>45d cover) with tied-up VND capital |
| `reconcile_invoices` | Unit-normalized 3-way match across KiotViet POs & MISA XML invoices + output e-invoice (`HĐ từ MTT`) alerts |
| `get_shift_cashflow` | Shift-level cash & QR sales, expected vs counted drawer cash, variances, masked `staff_XX` IDs |
| `get_product_detail` | Diacritic-insensitive SKU search with unit conversion, VAT, margin, velocity, and cost history |
| `draft_reorder_sheet` | Supplier-grouped draft POs rounded up to full cartons (`requires_human_approval: true`) |
| `get_invoice_xml_detail` | Side-by-side PO vs MISA XML line diff, normalized unit math, raw XML, and PII-scrubbed JSON |
| `get_integration_status` | Mock vs live API readiness details, PDP Law 91 scrubbing status, and MCP tool catalog |

---

## Try These Demo Prompts (EN / VI)

**English:**
- `Give me the morning briefing`
- `How did sales and margin do yesterday?`
- `Any supplier price spikes or overcharges?`
- `Show rejected or pending output e-invoices`
- `Which items are low on stock? Draft a reorder`
- `Any cash drawer variance by shift?`
- `Look up Coca-Cola`
- `Explain PO-2026-005`

**Tiếng Việt:**
- `Tổng hợp nhanh sáng nay`
- `Doanh thu và lợi nhuận hôm qua thế nào?`
- `Đối soát hóa đơn: có lệch giá không?`
- `Hóa đơn đầu ra bị từ chối hoặc chờ duyệt`
- `Hàng nào sắp hết? Lên đơn đặt hàng`
- `Ca nào lệch két tiền?`
- `Tra cứu mì Hảo Hảo`
- `Kiểm tra PO-2026-009`

---

## Running Tests & Visual Verification

```powershell
python -m unittest tests/test_poc.py -v   # Backend, SQL exactness, PII leak, HTTP API, MCP stdio
python tests/verify_ui.py                 # Static checks, JS syntax, headless Chrome screenshots
```

---

## Mock → Live Integration Checklist

1. **KiotViet POS API:** Confirm the store subscribes to `Gói Cao cấp` (490,000 VND/branch/month, required for Public API access). Store owner enables API keys under `Thiết lập → Cửa hàng → Kết nối API` (SMS OTP required). Replace `seed_data.py` with a scheduled read-only sync script feeding the same SQLite/Postgres tables.
2. **MISA meInvoice (`MEINVOICE` / `MEINVOICEBOT`):** Register on `developer.misa.vn`, submit integration request, test in Sandbox, and parse legally authoritative **XML** files (not PDFs). Keep physical USB-token invoice signing outside the headless AI agent.
3. **Production Privacy & Hosting:** Run DB sync + PII scrubbing inside Vietnam before calling the commercial Anthropic API (never personal Free/Pro/Max Claude plans with live customer data).

## Known POC Limitations

- All data is **synthetic** (`Z-Mart Demo`, seed `20261222`); real store messiness (barcode duplicates, promo bundles, partial deliveries, spoilage/stock-takes outside KiotViet API) is not yet modeled.
- The in-browser chat tab uses a **deterministic offline intent router** (`agent_router.py`) so it works with zero API keys—it routes straight into `analytics.py`. Connect `mcp_server.py` to Claude Desktop / Claude Code to experience full LLM reasoning over the same 8 tools.
- UI chrome translates cleanly via `EN | VI`; some backend-generated explanation strings remain in English.
- Strictly **read-only**: reorder CSV exports are drafts requiring owner approval.
