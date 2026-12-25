# Convenience Store Manager Helper AI — POC Specification

## 1. Mission & Scope
Build a **self-contained, zero-dependency, zero-credential working POC** demonstrating how an AI Manager Helper Agent (Claude + MCP) works with **KiotViet (POS, Inventory, Purchase Orders, Shift Cashflow)** and **MISA meInvoice (Supplier XML E-Invoices & Output Cash-Register E-Invoices)** for a convenience store (`Z-Mart Demo`, 1 branch, `Cầu Giấy · POC Branch`) that has not launched yet.

**Design Principles:**
1. **Zero external pip installs required.** Runs out of the box on standard Python 3.12 stdlib (`sqlite3`, `xml.etree.ElementTree`, `http.server`, `json`, `unittest`, `csv`). No FastAPI/Uvicorn/Playwright/Node build needed to run or demo!
2. **Real MCP stdio Server (`mcp_server.py`).** Implement a genuine MCP JSON-RPC 2.0 stdio server in pure Python stdlib (supporting `initialize`, `notifications/initialized`, `ping`, `tools/list`, `tools/call`) wrapping `analytics.py` so Claude Desktop / Claude Code can connect directly with zero extra packages—AND document how easy it is to swap to FastMCP if desired.
3. **Concept-decoupled contracts.** Internal SQLite tables and MCP tools use business concepts (`products`, `sales`, `purchase_orders`, `supplier_invoices_xml`, `output_einvoices`, `cashflow_shifts`), NOT vendor-locked field names, so real KiotViet/MISA sync scripts can drop in later without rewriting the agent or UI.
4. **Deterministic Core + Thin AI Layer.** Every number (revenue, gross margin, VAT split, cash variance, reorder quantity, PO-vs-XML discrepancy) is computed in SQL/Python. The LLM never sums raw invoice lines.
5. **PII Scrubbing (Vietnam PDP Law 91/2025/QH15 awareness).** Customer names, phones, addresses, and staff personal contact fields are masked (`cust_0142`, `staff_02`) by `pii_scrubber.py` before any tool payload leaves the backend.
6. **Read-Only + Human-in-the-Loop Writes.** Reorder sheets are *drafts* for owner review/CSV export only. Never auto-issue tax invoices or auto-modify stock.
7. **Honest Demo Framing.** Clearly badge UI as `POC · SYNTHETIC DATA` (`Dữ liệu giả lập · Chỉ đọc`).

## 2. Environment & Constraints
- OS: Windows, Python 3.12.10, Chrome at `C:\Program Files\Google\Chrome\Application\chrome.exe`.
- Ports `8787`, `8788`, `8789`, `9222` are occupied by the bridge/sync/dashboard/CDP. Bind this POC web server to loopback host on **port `8795`**.
- **Zero external CDN dependencies** (no Google Fonts CDN, no Chart.js CDN, no Tailwind CDN) so the dashboard renders crisply offline in milliseconds. Pure modern handcrafted CSS + vanilla JS + crisp inline SVG charts. Use clean system font stack (`Inter, "Segoe UI", system-ui, -apple-system, sans-serif`) with Vietnamese diacritic support and `font-variant-numeric: tabular-nums` on every VND number and table.
- Do NOT add Claude as a commit co-author if committing.
- Never put real credentials or API keys in files.

## 3. Directory Layout (`D:\CODE\store-manager-poc\`)
- `SPEC.md` (this file)
- `README.md` — Quickstart, Claude Desktop / Claude Code MCP config JSON + CLI command, architecture diagram (plain text), mock-to-live migration checklist, honest POC limitations
- `REPORT.md` — Build summary, exact test output, screenshot paths, verified demo prompts, known limits
- `config.py` — Paths, host, port 8795, VAT rates, store constants
- `pii_scrubber.py` — Deterministic masking + leak-detection helper (`assert_no_pii`)
- `misa_xml_parser.py` — Parses Circular 78/91-style Vietnamese e-invoice XML (`HDon/DLHDon/DSHHDVu/HHDVu`) into normalized dicts with unit, qty, excl/incl VAT math
- `seed_data.py` — Deterministic generator (`random.Random(20261222)`), creates `data/store.db` + 10 XML files in `data/misa_xml/`
- `analytics.py` — Single source of truth for BOTH `mcp_server.py` and `web_server.py` (8 deterministic tools)
- `mcp_server.py` — Pure-stdlib MCP stdio JSON-RPC 2.0 server exposing all 8 tools from `analytics.py`
- `agent_router.py` — Natural-language EN/VI intent router calling real `analytics.py` functions, returning structured narrative + KPI callouts + table + collapsible tool-call trace (also supports optional `ANTHROPIC_API_KEY` passthrough note/config, defaulting cleanly to offline deterministic mode)
- `web_server.py` — Python stdlib `ThreadingHTTPServer` serving `/api/*` JSON routes + `/static/*` + SPA `/`
- `start_poc.bat` & `start_poc.ps1` — One-click Windows launchers (seeds DB if missing, starts server on port 8795, opens browser)
- `static/index.html`, `static/styles.css`, `static/app.js`
- `tests/test_poc.py` — Comprehensive `unittest` suite (numeric exactness, all 8 anomalies, PII scrub leak test, XML parse on all 10 files, live HTTP API smoke tests, real MCP stdio JSON-RPC handshake + `tools/list` + `tools/call` test!)
- `tests/verify_ui.py` — Starts `web_server.py` temporarily, captures desktop (`1440x900`) and mobile (`430x900`) screenshots via headless Chrome into `screenshots/` using hash/query deep-links covering EVERY view, drawer, modal, EN/VI toggle, and live AI chat query, plus checks JS runtime errors via `--dump-dom` sentinel / CDP if feasible.
- `claude_desktop_config.snippet.json` — Ready-to-paste config pointing to `D:\CODE\store-manager-poc\mcp_server.py`

## 4. Synthetic Data (`seed_data.py` — `random.Random(20261222)`)
- Store: `Z-Mart Demo` (`Cầu Giấy · POC Branch`), **21 days** ending `2026-12-21` (`2026-12-01` .. `2026-12-21`), currency `VND`.
- **40 realistic Vietnamese convenience-store SKUs** across 7 categories:
  1. Beverages (`Coca-Cola Sleek 320ml`, `Pepsi 330ml`, `Red Bull 250ml`, `Aquafina 500ml`, `Lavie 500ml`, `Sting Gold 330ml`, `Trà Xanh Không Độ 455ml`, `C2 Chanh 455ml`)
  2. Instant Food (`Mì Hảo Hảo Tôm Chua Cay`, `Mì Omachi Xốt Bò Hầm`, `Indomie Mi Goreng`, `Cung Đình Kool`, `Cháo Tươi SG Food`, `Phở Đệ Nhất Bò`)
  3. Dairy & Cold (`Vinamilk Tươi 180ml`, `TH True Milk 180ml`, `Yakult 65ml`, `Sữa Chua Vinamilk Có Đường`, `Sữa Đặc Ông Thọ`, `Milo Uống Liền 180ml`)
  4. Snacks & Bakery (`Oishi Tôm Cay 42g`, `Poca Bò Lúc Lắc`, `Orion ChocoPie 12p`, `Bánh Mì Kinh Đô`, `Kẹo Alpenliebe`, `Hạt Hướng Dương Chacheer`)
  5. Ready-to-Eat & Coffee (`Cà Phê Lon Highlands`, `Cơm Nắm Cá Hồi`, `Xúc Xích Vissan`, `Bánh Bao Nhân Thịt`, `Trà Sữa C2 Đóng Chai`, `Nước Dừa Cocoxim 330ml`)
  6. Personal Care & Household (`Kem Đánh Răng Colgate 180g`, `Xà Phòng Lifebuoy 90g`, `Sunlight Chanh 750g`, `Khăn Giấy Tempo`)
  7. Convenience Essentials (`Khẩu Trang Y Tế 4D`, `Nước Rửa Tay Khô 100ml`, `Bật Lửa Cricket`, `Pin Energizer AA (2 viên)`)
- **Unit conversions:** `purchase_unit` (`thùng` 24/30/48, `lốc` 4/6, `hộp` 12) -> `sale_unit` (`lon`, `chai`, `gói`, `cái`, `hộp`, `vỉ`).
- **Mixed VAT rates:** 0%, 8%, 10%. Store BOTH `price_excl_vat` and `price_incl_vat` explicitly everywhere.
- **~1,000–1,300 sales receipts** over 21 days, 2 shifts/day (`morning` 06:30–14:30, `evening` 14:30–22:30), weekend lift (+25–35%), plus raw customer names + Vietnamese phone numbers stored ONLY in `sales_orders` to prove `pii_scrubber.py` strips them on every API/MCP output.
- **10 Purchase Orders (`PO-2026-001` .. `PO-2026-010`) + 9 supplier XML invoices (`INV-2026-001` .. `INV-2026-010`, skipping `PO-2026-009`) + 1 extra standalone XML or 10th clean file so `data/misa_xml/` holds 10 valid XML files (note: e.g., `PO-2026-009` has NO matching XML, and include `INV-2026-010` for a clean extra batch OR 11 POs with 10 XMLs — simplest: **11 POs, 10 MISA XMLs** so every single XML parses cleanly and `PO-2026-009` is unambiguously `MISSING_XML`!).**
- **8 deterministically planted anomalies:**
  1. `PRICE_SPIKE` on `PO-2026-003` (`Coca-Cola Sleek 320ml`): XML bills **+11.5%** higher per `thùng` than PO agreed price.
  2. `QTY_MISMATCH` on `PO-2026-005` (`Mì Hảo Hảo Tôm Chua Cay`): PO received **8 `thùng`**, XML billed **10 `thùng`**.
  3. `MISSING_XML` on `PO-2026-009`: Goods received >3 days ago (`2026-12-17`), NO matching MISA XML arrived.
  4. `UNIT_MISMATCH_WARNING` on `PO-2026-007` (`Vinamilk Tươi 180ml` or `TH True Milk 180ml`): PO recorded in `thùng` (48 hộp = 12 `lốc`), XML billed in `lốc` (`12 lốc` -> normalized base units match `48`, flag `UNIT_MISMATCH_WARNING` explaining why naive matching fails while unit-normalized matching succeeds!).
  5. `TAX_RISK` on `PO-2026-008` / its XML invoice: supplier flagged `risk_status = "WARNING"` (simulated tax-risk lookup warning, e.g. inactive/flagged tax code status in sample).
  6. **Shift cash drawer variances:** Out of 42 shifts, `2026-12-20` evening = **`-185,000` VND** shortage, `2026-12-17` morning = **`+45,000` VND** overage; all other 40 shifts balance cleanly (0 VND variance).
  7. **Stockout risks & dead stock:** 6 fast-moving SKUs with `< 4.5` days of cover; 5 slow-moving/dead-stock SKUs with `> 45` days of cover tying up cash.
  8. **Output E-Invoices (`HĐ từ MTT`):** Linked to sales across 21 days with **2 `REJECTED`** and **3 `PENDING`** submissions flagged clearly (rest `ACCEPTED`).

## 5. Core Tool Contracts (`analytics.py` & `mcp_server.py`)
All tools return JSON-serializable dicts: `{ok, tool, computed_at, source_mode: "synthetic_poc", currency: "VND", pii_scrubbed: True, data, highlights}`.
1. `get_sales_summary(date_from=None, date_to=None)`
2. `get_low_stock_risks(days_cover=5)`
3. `reconcile_invoices(date_from=None, date_to=None)`
4. `get_shift_cashflow(date_from=None, date_to=None)`
5. `get_product_detail(query)`
6. `draft_reorder_sheet(target_days_cover=10)` (`requires_human_approval: True`)
7. `get_invoice_xml_detail(invoice_id)` (accepts `INV-...` or `PO-...`)
8. `get_integration_status()`

## 6. Web API Routes (`web_server.py`)
- `GET /api/health`
- `GET /api/overview` (KPI summary + 14-day series + priority alerts + category margins + integration badge)
- `GET /api/sales?days=7|14|21` (or `date_from`, `date_to`)
- `GET /api/shifts?days=7|14|21`
- `GET /api/inventory?days_cover=5` (includes stockout/healthy/dead-stock classification + reorder sheet)
- `GET /api/reorder`
- `GET /api/invoices` (reconciliation rows + summary + output e-invoices)
- `GET /api/invoices/<id>` (side-by-side detail + raw XML + PII-scrubbed JSON)
- `GET /api/product?q=<query>`
- `GET /api/integration`
- `POST /api/chat` (`{ message, lang: "en"|"vi" }`) -> `{ answer, summary_kpis, table, tool_calls, follow_ups, lang, pii_scrubbed }`
- `GET /` and `/static/*`

## 7. Dashboard UI (`static/`) — Retail Operations SaaS
**Visual Design Tokens:**
- Background canvas: `#F5F7FA`, Cards: `#FFFFFF`, Borders: `#E2E8F0`, Subtle hover: `#F8FAFC`
- Primary ink: `#0F172A`, Secondary ink: `#475569`, Muted ink: `#64748B`
- Primary accent (teal): `#0F766E`, soft tint `#CCFBF1` / `#F0FDFA`
- Warning (amber): `#B45309`, soft tint `#FEF3C7`
- Critical (rose): `#BE123C`, soft tint `#FFE4E6`
- Success (emerald): `#047857`, soft tint `#D1FAE5`
- Info / MISA badge (indigo-slate): `#3730A3`, soft tint `#E0E7FF`
- Clean subtle shadows, 10–12px card radius, crisp spacing, `tabular-nums` everywhere.

**Hash/Query Deep-Link Routing (CRITICAL for UX + headless screenshot verification):**
- `#overview`, `#sales`, `#inventory`, `#invoices`, `#chat`
- Support query params inside hash, e.g.:
  - `#overview?lang=vi`
  - `#invoices?open=PO-2026-003` (auto-opens side-by-side invoice detail drawer!)
  - `#invoices?open=PO-2026-007&tab=xml` (auto-opens raw XML tab!)
  - `#chat?prompt=overcharge` (auto-runs prompt & expands tool trace!)
  - `#mcp=1` (auto-opens MCP Setup modal!)
- Add a clean hidden error banner or `data-app-error` attribute if any uncaught `window.onerror` or `unhandledrejection` occurs, so automated verification detects zero JS errors!

**5 Sidebar Views + Top Bar:**
- Left sidebar (collapsible drawer on narrow mobile screens): Logo mark (`Z-Mart`), nav items with subtle numeric badge counts (e.g., open flags, low stock count), store context footer (`Cầu Giấy · POC Branch`, `SQLite Mock + XML`).
- Top Header: Current page title, date range badge (`01–21 Dec 2026`), `POC · SYNTHETIC DATA` badge, **`EN | VI` pill toggle**, **`MCP Setup` button**.
- **Overview:** 5 KPI cards (Revenue incl. VAT, Gross Margin %, Reconciliation Flags, Stockout Risks, Output E-Invoice Alerts), interactive SVG 14-day Revenue + Gross Profit dual bar/line chart with hover tooltip, Priority Alerts strip (top 4 actionable issues linking straight to `#invoices?open=...` or `#inventory` or `#sales`), Category Margin horizontal bars, Quick "Ask Manager AI" chips.
- **Sales & Shifts:** 7d / 14d / 21d pill switcher, VAT Split card (0% / 8% / 10% table + visual bar), Sortable Top & Bottom SKUs table with margin %, Shift Cashflow (`Sổ quỹ`) table highlighting `-185,000 ₫` and `+45,000 ₫` variance rows and masked `staff_XX` IDs.
- **Inventory & Reorder:** Filter pills (`All`, `Stockout Risk`, `Healthy`, `Dead Stock`) + search input, SKU table with days-of-cover meter bar, unit conversion pill (`1 thùng = 24 lon`), packs + loose units. Below/beside: **Draft Reorder Sheet** grouped by supplier with interactive checkboxes, editable pack quantities, live recalculated VND total (excl/incl VAT), and working **Export Draft CSV** client-side download, explicitly marked `Draft — requires owner approval`.
- **Invoices & Reconciliation:** 6-tile summary strip (Matched, Price Spike, Qty Mismatch, Missing XML, Unit Warning, Tax Risk), filterable table with status badges & VND exposure delta. Row click opens **Side-by-Side Detail Drawer** (PO line vs MISA XML line, normalized base-unit math explainer, Raw XML tab, PII-scrubbed JSON tab). Below main table: **Output E-Invoices (`HĐ từ MTT`)** compact panel listing Accepted/Rejected/Pending counts + flagged receipts table.
- **Manager AI Chat:** EN/VI suggested prompt chips (6 chips covering sales summary, overcharges, qty mismatch, unit trap, low stock/reorder, cash variance, Coca-Cola lookup, e-invoices), live calls to `POST /api/chat`, clean assistant answer cards with inline KPI chips, structured mini-tables, follow-up chips, and **collapsible Tool Call Trace** showing tool name, args JSON, latency ms, `pii_scrubbed: true`, and JSON preview. Right side panel shows all 8 live MCP tools + honest POC vs Live note.
- **MCP Setup Modal:** Real copyable `claude_desktop_config.json` snippet + `claude mcp add` command pointing to `D:\CODE\store-manager-poc\mcp_server.py`, plus short 3-step mock-to-live checklist (KiotViet `Gói Cao cấp` API / MISA Developer Portal / PII strip).
