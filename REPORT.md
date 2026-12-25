# Z-Mart Store Manager AI — POC Report

_Final verification pass: 2026-12-23 · Store-story date `TODAY = 2026-12-22` · Data window 2026-12-01 → 2026-12-21_

## 1. Executive summary

- **Nothing to install.** Everything runs on Python 3.12's standard library only (`sqlite3`, `http.server`, `xml.etree`, `json`, `unittest`). There is no `pip install`, no `node_modules`, and no external CDN. The static check in `tests/verify_ui.py` found **0 external URLs** in `static/`.
- **Offline dashboard.** `web_server.py` serves a single-page app (`static/index.html` + `styles.css` + `app.js`) on `http://127.0.0.1:8795`. It has 4 views (Overview, Sales & Shifts, Inventory & Reorder, Invoices & Audit), a Manager AI Chat, an MCP Setup modal, and EN/VI language switching.
- **MCP stdio server written in plain stdlib.** `mcp_server.py` speaks JSON-RPC 2.0 over newline-delimited stdio. It exposes **8 read-only tools**: `get_sales_summary`, `get_low_stock_risks`, `reconcile_invoices`, `get_shift_cashflow`, `get_product_detail`, `draft_reorder_sheet`, `get_invoice_xml_detail` and `get_integration_status`. Real Claude can use it through `claude mcp add`.
- **Not tied to any vendor.** The data comes from a SQLite mock of POS/ERP data (`data/store.db`, KiotViet-style POs/sales) plus **10 MISA-style supplier e-invoice XMLs** (`data/misa_xml/`). These are parsed by `misa_xml_parser.py`. All business logic lives in `analytics.py`. Personal data (PII) is masked by `pii_scrubber.py` before anything reaches the API, the chat or MCP.

## 2. Directory & file inventory (bytes)

| Path | Bytes | Role |
|---|---:|---|
| `config.py` | 2,156 | Store metadata, dates, thresholds, port, MCP name |
| `seed_data.py` | 43,313 | Deterministic synthetic data generator (seed `20261222`) |
| `analytics.py` | 67,105 | All metrics + 8 MCP tool implementations |
| `misa_xml_parser.py` | 8,013 | MISA e-invoice XML parser |
| `pii_scrubber.py` | 4,942 | Masks customer/staff PII |
| `agent_router.py` | 28,802 | Deterministic offline EN/VI intent router for the browser chat |
| `mcp_server.py` | 7,247 | MCP stdio server written in plain stdlib |
| `web_server.py` | 14,788 | HTTP server + JSON API |
| `start_poc.bat` / `start_poc.ps1` | 575 / 959 | Launchers |
| `claude_desktop_config.snippet.json` | 296 | Claude Desktop MCP config snippet |
| `README.md` / `SPEC.md` | 6,988 / 14,699 | Docs |
| `data/store.db` | 737,280 | SQLite mock |
| `data/misa_xml/*.xml` | 10 files (2,554–3,100 each) | INV-2026-001…008, 010, 011. INV-009 is intentionally missing |
| `static/index.html` | 6,815 | SPA shell |
| `static/styles.css` | 31,683 | Styles |
| `static/app.js` | 91,960 | SPA logic |
| `static/claude_desktop_config.json` | 296 | Config served to the MCP modal |
| `tests/test_poc.py` | 19,259 | 22 backend / MCP / PII / HTTP tests |
| `tests/verify_ui.py` | 11,056 | Static + HTTP + headless-Chrome screenshot QA |
| `screenshots/*.png` + `verify_report.json` | 9 PNGs + 3,880 | Final QA output |

## 3. Verified test results

### 3.1 `python -m unittest tests/test_poc.py -v`

**`Ran 22 tests in 2.644s` → `OK` (22/22 passed)**

| Suite | Tests |
|---|---|
| TestAgentRouter | answers_use_live_numbers, demo_prompts, intents_en_vi, specific_anomaly_detail, unknown_id_and_product |
| TestHttpApi | all_get_endpoints, chat_post, errors, integration_has_demo_prompts, overview_shape, root_html, sales_days_filter |
| TestMcpStdio | mcp_session |
| TestPiiLeak | api_and_chat_have_no_pii, pii_fixture_non_empty, tools_have_no_pii |
| TestPlantedAnomalies | invoice_anomalies, output_einvoices, shift_variances, stock_risks |
| TestSalesReconciliation | sales_summary_matches_raw_sql |
| TestXmlParsing | all_10_xml_parse |

### 3.2 `python tests/verify_ui.py` → **9/9 PASS, `ALL_OK=True`**

- **Static check:** `index.html` 6,815 B, `styles.css` 31,683 B, `app.js` 91,960 B, `claude_desktop_config.json` 296 B. `external_urls: []`.
- **`node --check` (run inside verify_ui.py):** `ran: true, ok: true, returncode: 0`, stderr empty.
- **HTTP routes:**

| Route | Status | Content-Type | Bytes |
|---|---|---|---:|
| `/` | 200 | text/html; charset=utf-8 | 6,815 (`matches_index_html: true`) |
| `/static/styles.css` | 200 | text/css; charset=utf-8 | 31,683 |
| `/static/app.js` | 200 | application/javascript; charset=utf-8 | 91,960 |
| `/static/claude_desktop_config.json` | 200 | application/json; charset=utf-8 | 296 |

- **Headless Chrome capture (9 views):**

| Result | Screenshot | Bytes | ready | err | missing |
|---|---|---:|---|---|---|
| PASS | `01_overview_desktop.png` | 175,308 | true | None | [] |
| PASS | `02_overview_vi_desktop.png` | 179,737 | true | None | [] |
| PASS | `03_sales_shifts_desktop.png` | 166,703 | true | None | [] |
| PASS | `04_inventory_reorder_desktop.png` | 216,629 | true | None | [] |
| PASS | `05_invoices_drawer_compare_desktop.png` | 159,419 | true | None | [] |
| PASS | `06_invoices_drawer_xml_desktop.png` | 188,799 | true | None | [] |
| PASS | `07_chat_tool_trace_desktop.png` | 217,386 | true | None | [] |
| PASS | `08_mcp_modal_desktop.png` | 206,199 | true | None | [] |
| PASS | `09_overview_mobile.png` | 48,724 | true | None | [] |

The full report is saved in `screenshots/verify_report.json`.

## 4. Verified seeded metrics

These numbers were printed live from `analytics` and `config`.

**Store:** Z-Mart Demo · Cầu Giấy · POC Branch · buyer MST `0110999888` (synthetic) · data 2026-12-01 → 2026-12-21 · story date 2026-12-22.

**Sales (21 days):**
- Revenue: **38,685,363 ₫ incl. VAT** / **36,074,520 ₫ excl. VAT**
- Output VAT: **2,610,843 ₫**
- Gross profit: **8,813,370 ₫** (excl. VAT basis)
- Gross margin: **24.43%**
- Orders: **1,143 receipts**; average basket 33,845 ₫
- Yesterday (2026-12-21): **1,534,500 ₫** from 50 receipts, **−18.7%** vs 2026-12-14 (same weekday last week)
- Top seller: Cơm Nắm Cá Hồi (3,432,000 ₫). Highest-margin category: Personal Care & Household (27.52%).

**Inventory (40 SKUs, 14-day velocity, ≤5 days cover = stockout):**
- Stockout risk: **6** — Cơm Nắm Cá Hồi 1.4d, Aquafina 500ml 1.8d, Coca-Cola Sleek 320ml 2.2d, Mì Hảo Hảo Tôm Chua Cay 2.6d, Red Bull 250ml 3.0d, Sting Gold 330ml 3.7d. Revenue at risk: 571,572 ₫/day.
- Healthy: **29**
- Dead stock (>45 days cover): **5**, tying up **1,942,800 ₫ excl. VAT / 2,116,668 ₫ incl. VAT**. The SKUs are Sunlight Chanh 750g, Phở Đệ Nhất Bò, Sữa Đặc Ông Thọ, Pin Energizer AA (2 viên) and Hạt Hướng Dương Chacheer.
- Total stock value: 17,586,350 ₫ excl. VAT.

**Supplier invoice 3-way match (11 POs, 10 XMLs, 0 orphan XMLs):** 6 matched, **5 flagged**. Overcharge is **428,004 ₫ incl. VAT** (396,300 ₫ excl. VAT).

| PO | Status | Severity | Exposure incl. VAT | VAT at risk |
|---|---|---|---:|---:|
| PO-2026-003 | PRICE_SPIKE (Coca-Cola +11.50%/base unit) | critical | 201,204 ₫ | — |
| PO-2026-005 | QTY_MISMATCH (received 8 thùng, billed 10) | critical | 226,800 ₫ | — |
| PO-2026-007 | UNIT_MISMATCH_WARNING (thùng vs lốc; 48 units each) | warning | 0 ₫ | — |
| PO-2026-008 | TAX_RISK (seller MST 0108445566, RiskStatus=WARNING) | warning | 0 ₫ | 155,232 ₫ |
| PO-2026-009 | MISSING_XML (received 2026-12-17, no XML) | critical | 0 ₫ | 126,720 ₫ (unclaimable) |

Total VAT at risk: **281,952 ₫** (126,720 + 155,232).

**Shift cash (42 shifts):** 40 balanced, **2 with a variance**.
- 2026-12-17 morning (staff_60): **+45,000 ₫** (expected 2,365,501, counted 2,410,501)
- 2026-12-20 evening (staff_04): **−185,000 ₫** (expected 2,584,499, counted 2,399,499)

**Output e-invoices (HĐ từ MTT, symbol 1C26MZM):** 1,143 total. **1,138 ACCEPTED** (38,564,363 ₫), **3 PENDING** (82,000 ₫), **2 REJECTED** (39,000 ₫).
- Acceptance rate: **99.56%**
- Rejected invoices: `1C26MZM-00000465` (ERR_DUPLICATE_SERIAL) and `1C26MZM-00000788` (ERR_TAXCODE_LOOKUP_TIMEOUT)

## 5. Visual QA summary

Before this final pass, the previous iteration made polish fixes to `static/styles.css` and `static/app.js`:
- `data-app-ready` is now set synchronously, which fixed the earlier `data-app-ready="false"` capture failure.
- PO-2026-008 / TAX_RISK presentation was adjusted, plus some layout tweaks.

During this pass I opened and checked 5 screenshots by eye:

- **01 Overview (desktop):** The 5 KPI cards, the 14-day revenue/gross-profit chart and the 15-item priority alert list (including PO-2026-008 TAX_RISK) all render cleanly. KPI numbers match §4. No clipping. The long alert descriptions are truncated with an ellipsis on purpose.
- **04 Inventory & Reorder (desktop):** The 4 KPI cards (40 / 6 / 29 / 2,116,668 ₫), filter chips, unit-conversion pills and days-of-cover bars are aligned. Status badges have good contrast. The search placeholder is slightly cut off ("Search SKU, product, categ…"); this is cosmetic.
- **05 Invoices drawer — comparison (desktop):** The PO-2026-003 ↔ INV-2026-003 drawer shows the exposure banner (201,204 ₫ = 186,300 + 14,904 VAT), the line comparison and the 5-step unit-conversion explainer. The overlay dims the background correctly. No defects.
- **07 Chat tool trace (desktop):** The reconcile intent shows chips (5/11, 428,004 ₫, 281,952 ₫) and a flagged-PO table, and the MCP tool inventory panel lists the tools. The **Supplier column is narrow**, so long Vietnamese company names wrap onto 5–7 lines. This is readable but cramped. It is a cosmetic issue, not a break.
- **09 Overview (mobile, 430px):** The KPI cards stack vertically and all values are legible. However, **the right edge of the cards and the header subtitle are cut off** at the viewport edge. This most likely happens because Chrome on Windows enforces a minimum window width above 430px in headless capture, so the page lays out wider and the screenshot is cropped. I have **not confirmed this on a real mobile device**. Check it in DevTools device mode before relying on the mobile layout.

I made no `static/` edits in this pass: none of the issues above breaks functionality or hides data on desktop.

## 6. Screenshot index

| File | View |
|---|---|
| `screenshots/01_overview_desktop.png` | Overview, EN |
| `screenshots/02_overview_vi_desktop.png` | Overview, VI |
| `screenshots/03_sales_shifts_desktop.png` | Sales & Shifts |
| `screenshots/04_inventory_reorder_desktop.png` | Inventory & Reorder |
| `screenshots/05_invoices_drawer_compare_desktop.png` | Invoice drawer — PO vs XML comparison |
| `screenshots/06_invoices_drawer_xml_desktop.png` | Invoice drawer — raw/PII-scrubbed XML |
| `screenshots/07_chat_tool_trace_desktop.png` | Manager AI chat with tool trace |
| `screenshots/08_mcp_modal_desktop.png` | MCP Setup modal |
| `screenshots/09_overview_mobile.png` | Overview, 430px mobile |

## 7. Demo prompts & launch commands

**Launch:**
```
start_poc.bat
powershell -ExecutionPolicy Bypass -File start_poc.ps1
python web_server.py          # → http://127.0.0.1:8795
claude mcp add zmart-poc -- python D:\CODE\store-manager-poc\mcp_server.py
```

**EN demo prompts.** These are the chips visible in `07_chat_tool_trace_desktop.png`:
- Give me the morning briefing
- How did sales and margin do yesterday?
- Any supplier price spikes or overcharges?
- Show rejected or pending output e-invoices
- Which items are low on stock? Draft a reorder
- Any cash drawer variance by shift?
- Look up Coca-Cola
- Explain PO-2026-005

**VI demo prompts.** These phrases are taken verbatim from `CHAT_CASES` in `tests/test_poc.py`, which `test_intents_en_vi` exercises:
- `Tổng hợp nhanh sáng nay` → daily_brief
- `Doanh thu hôm qua thế nào` → sales
- `đối soát lệch giá` / `thieu hoa don` → reconcile
- `hóa đơn đầu ra bị từ chối` → output_einvoices
- `hàng sắp hết, đặt hàng giúp` → stock + draft reorder
- `ca nào lệch két tiền` → shift
- `tích hợp kiotviet` → integration

## 8. Honest constraints

- **No `claude-in-chrome` for QA.** The `claude-in-chrome` extension tools are not available inside headless bridge runs. DOM and screenshot QA was therefore done with the installed Google Chrome in headless mode, driven by `tests/verify_ui.py`. The mobile screenshot may be affected by Chrome's minimum window width (see §5).
- **Synthetic data only.** All stores, suppliers, tax codes, staff and customers are generated by `seed_data.py` with a fixed seed. The supplier tax-risk lookup is simulated.
- **Browser chat ≠ Claude.** The chat in the dashboard uses a deterministic offline intent router (`agent_router.py`) that narrates tool output; it is not an LLM. Real Claude reasoning is only available when the same tools are connected through MCP (`mcp_server.py`).
- **Read-only.** All 8 tools are read-only. `draft_reorder_sheet` and the CSV exports are drafts only (`requires_human_approval=true`). Nothing is sent to suppliers, KiotViet, MISA or the tax authority.
