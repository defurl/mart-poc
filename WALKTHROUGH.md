# Z-Mart Demo — Client Walkthrough & Live Demo Guide

**Store:** Z-Mart Demo (`Cầu Giấy · POC Branch`, synthetic data)
**Data Window:** 01–21 Dec 2026 (21 days, currency: VND)
**Live Dashboard:** port `8795` (`/#overview`)
**Interactive Printable Walkthrough:** `/static/walkthrough.html` on port `8795` (also exported to `docs/Z-Mart_POC_Walkthrough.pdf`)
**Claude MCP Plug:** `zmart-poc` registered locally inside `D:\CODE\store-manager-poc` (`mcp_server.py`, 8 read-only tools)

---

## 1. What This POC Demonstrates

This prototype sits as a **read-only second pair of eyes** between a convenience store's register/inventory system (**KiotViet**) and its e-invoice system (**MISA meInvoice**).

Instead of exporting multiple spreadsheets and checking supplier bills line-by-line, a store manager opens one dashboard—or asks Claude directly in plain English or Vietnamese—and gets exact answers computed deterministically from structured store data.

Because the store has not launched yet, the POC uses **no live credentials and no paid API plans**, running locally on Python 3.12's standard library against:
- **40 SKUs** across 7 categories with carton-to-unit conversions and mixed VAT rates (`0% / 8% / 10%`)
- **1,143 synthetic POS receipts** across **42 shifts** (morning & evening)
- **11 Purchase Orders** matched against **10 MISA-style XML supplier e-invoices** (`INV-2026-009` intentionally missing)
- **1,143 output cash-register e-invoices (`HĐ từ MTT`)**

---

## 2. Headline Numbers in the Demo

| Area | Key Result |
|---|---|
| **21-day Revenue** | **38,685,363 ₫** incl. VAT (`36,074,520 ₫` excl. VAT + `2,610,843 ₫` VAT) |
| **Gross Profit & Margin** | **8,813,370 ₫** (**24.43%** margin, excl. VAT basis) |
| **Yesterday (21 Dec)** | **1,534,500 ₫** from 50 receipts (−18.7% vs. same weekday last week) |
| **Inventory (40 SKUs)** | **6** stockout risk (1.4–3.7d cover, `571,572 ₫/day` at risk) · **5** dead stock (>45d, `2,116,668 ₫` incl. VAT tied up) · **29** healthy |
| **Supplier Invoice Audit** | **6 matched, 5 flagged** · **428,004 ₫** incl. VAT overcharge + **281,952 ₫** VAT exposure |
| **Shift Cash Drawer (42)** | **40 balanced, 2 variances**: `−185,000 ₫` (`2026-12-20` evening, `staff_04`) & `+45,000 ₫` (`2026-12-17` morning, `staff_60`) |
| **Output E-Invoices** | **1,138 accepted (99.56%)**, **3 pending** (`82,000 ₫`), **2 rejected** (`39,000 ₫`) |

---

## 3. One Engine, Two Front Doors (Option A vs. Option B)

Both delivery models share the **exact same core engine** (`analytics.py`, `misa_xml_parser.py`, `pii_scrubber.py`, and the future KiotViet/MISA sync). The client only needs to decide **how the manager interacts with that core**.

*Shared baseline cost for both: live KiotViet Public API access typically requires `Gói Cao cấp` (~490,000 VND/branch/month), plus whichever MISA meInvoice tier the store selects. Anthropic pricing below reflects published rates checked December 2026—verify current pricing before finalizing.*

| Dimension | Option A: Claude + MCP (`mcp_server.py`) | Option B: Custom Web Platform (`static/` + API) |
|---|---|---|
| **Best fit for** | Owner or ops-savvy manager working mostly on a laptop with changing, one-off questions | Owners/managers wanting a simple Vietnamese portal with fixed daily checks and zero prompting |
| **Visuals & workflows** | Text, markdown tables, and generated artifacts; weaker for sorting, XML diffs, or interactive reorder checkboxes | Purpose-built charts, filter pills, side-by-side PO-vs-XML drawer, live-recalculated reorder checkboxes, and 1-click CSV export |
| **Ad-hoc flexibility** | Strong—handles unexpected follow-ups (*"draft a Zalo reply to the Coca-Cola rep about PO-2026-003"*) without new code | More rigid—every new filter, chart, or export typically requires a code change |
| **Mobile / on-the-go access** | Local `stdio` MCP runs in **Claude Desktop and Claude Code only** (not iOS/Android mobile). Mobile access requires hosting a remote HTTPS MCP server with OAuth 2.0 | Works on any phone or tablet browser once hosted (note: POC mobile CSS should be verified in DevTools device view) |
| **Monthly AI cost** | Pro: ~**$20/mo** ($17 annual) per person; Team (2–150 seats): ~**$25/seat/mo** ($20 annual) | **$0/mo** for fixed dashboard views; optional real chat uses pay-per-token API (e.g., Haiku 5.5 ~**$0.10/$0.50** or Sonnet 5.6 ~**$2/$10** per MTok) |
| **Maintenance & hosting** | Minimal with local `stdio` on one laptop; grows if moved to a hosted remote MCP server | Higher ongoing load—hosting, auth/roles, HTTPS, backups, and UI updates |
| **Privacy & team controls** | Individual plans lack SSO, audit logs, and admin connector controls (opted-in chats can be retained up to 5 years). Team defaults to no model training | Full control over access and data location; commercial API keeps raw data off consumer chat plans (some covered models enforce 30-day API retention; others allow retention off) |
| **Time to deliver v1** | Faster—3 slash commands (`/brief`, `/audit`, `/reorder`) sit directly on top of `mcp_server.py` | Slower—frontend polish, auth, responsive QA, and onboarding add scope |

### Honest Trade-Offs to Highlight
- **Where Option A (Claude + MCP) stumbles:**
  - *The phone trap:* Most convenience-store owners in Vietnam check status on phones during shifts; local `stdio` MCP cannot run on mobile Claude without a hosted OAuth MCP server.
  - *Blank-box paralysis:* Non-technical managers may stop opening chat tools after week two without passive red-flag screens reminding them what to check.
  - *Usage caps & shared logins:* Personal plans have rolling caps and should not be shared across staff.
- **Where Option B (Custom Web Platform) stumbles:**
  - *Second-dashboard fatigue:* KiotViet already renders sales and stock screens—a custom portal only earns its keep on gaps KiotViet lacks (3-way PO-vs-XML audit and smart reorder drafts).
  - *Maintenance creep:* Every extra column or export turns into development work.
  - *Chat illusion:* The POC's in-browser chat tab uses a deterministic keyword router, not an LLM; free-form AI chat requires wiring an API and budget limits.

### Back-Pocket Hybrid Option
If the client hesitates on both, pitch a **lean hybrid**: keep the scheduled Python backend, push the **Morning Brief & critical mismatches** straight into Zalo / Telegram / email, and maintain only **2 narrow web screens** (PO ↔ XML Audit + Draft Reorder CSV)—skipping charts KiotViet already provides. Add Claude + MCP later on top of the exact same backend if ad-hoc reasoning becomes valuable.

### 3 Deciding Questions for the Client
1. **Who checks this daily**—just the owner on a laptop, or store managers mostly on phones?
2. **Do you want fixed buttons/tables** everyone follows the same way, or an assistant that can investigate odd issues and draft supplier replies?
3. **Is a recurring per-seat subscription + English-heavy AI UI workable**, or does everything need to stay strictly Vietnamese with minimal fixed monthly cost?

---

## 4. Recommended Live Pitch Flow (~10 Minutes)

Open the live dashboard on local port `8795` (click **Walkthrough** in the header anytime to open the printable interactive version).

### Part 1 — Show Option B Visually (3–5 min)
1. **Morning Brief (`#overview` & `#overview?lang=vi`):** Walk through the 5 KPI cards, 14-day Revenue & Gross Profit chart, Priority Alerts strip, and flip the **`EN | VI`** toggle.
2. **Sales & Shift Cash (`#sales?days=21`):** Switch `7d / 14d / 21d`, review the VAT split (`0% / 8% / 10%`), and filter **Shift Cashflow (`Sổ quỹ`)** to **Variances Only** (`−185,000 ₫` on `staff_04`, `+45,000 ₫` on `staff_60`).
3. **Inventory & Reorder (`#inventory`):** Filter to **Stockout Risk** (6 SKUs) and **Dead Stock** (5 SKUs, `2,116,668 ₫`), adjust a pack quantity in the **Draft Reorder Sheet**, and click **Export Draft CSV**.
4. **3-Way PO ↔ MISA XML Audit (`#invoices`):** Open:
   - `PO-2026-003` (`#invoices?open=PO-2026-003`) — **Price Spike:** Coca-Cola **+11.50%** (`+201,204 ₫` incl. VAT).
   - `PO-2026-005` (`#invoices?open=PO-2026-005`) — **Quantity Mismatch:** Received **8 thùng**, billed **10 thùng** (`+226,800 ₫`).
   - `PO-2026-007` (`#invoices?open=PO-2026-007&tab=xml`) — **Unit-Conversion Trap (Raw XML):** `thùng` vs. `lốc` normalized to **48 units** (`0 ₫` false alarm avoided).
   - `PO-2026-008` (`#invoices?open=PO-2026-008`) — **Tax-Risk Supplier:** MST flagged `WARNING` (`155,232 ₫` VAT at risk).
   - `PO-2026-009` (`#invoices?open=PO-2026-009`) — **Missing XML:** Received `2026-12-17`, no XML arrived (`126,720 ₫` unclaimable VAT).
   - Plus **Output E-Invoices (`HĐ từ MTT`)**: 2 `REJECTED` and 3 `PENDING`.
5. **Browser Chat & Tool Trace (`#chat` & `#overview?mcp=1`):** Run `Any supplier price spikes or overcharges?`, expand the **Tool Call Trace**, and open **MCP Setup**.

### Part 2 — Switch Live to Option A: Claude Code + MCP (3 min)
Open Claude Code inside `D:\CODE\store-manager-poc` (where `zmart-poc` is registered) and run the 3 slash commands (once placed in `.claude/commands/`):
- `/brief` — Morning briefing across sales, shifts, stock, and invoice exceptions (`vi` optional).
- `/audit` — Full PO ↔ MISA XML audit plus supplier-ready follow-up drafts (pass `PO-2026-003` to zoom in).
- `/reorder` — Supplier-grouped carton-rounded draft reorder check (e.g., `/reorder 14`).

**Follow-up that beats the static dashboard:** *"Draft a short polite Vietnamese Zalo message to the Coca-Cola supplier asking about the +11.5% price jump on PO-2026-003."*

### Part 3 — Compare & Align (3 min)
Put up the **Option A vs. Option B** table above and walk through the 3 deciding questions.

---

## 5. Safety, Privacy & Accuracy Guardrails

- **Deterministic math:** Every VND total, VAT split, margin, and discrepancy is computed in SQL/Python (`analytics.py`), not guessed by an LLM.
- **Read-only by design:** Reorder sheets are drafts requiring owner sign-off; no automatic stock edits, supplier orders, or tax-invoice signing.
- **PII scrubbing:** `pii_scrubber.py` masks customer/staff names, phones, and addresses (`cust_XXXX`, `staff_XX`). Automated tests checked 100+ raw DB identifiers across tools, HTTP endpoints, and chat queries with **0 leaks**.
- **Offline router disclosure:** Browser chat uses a deterministic offline EN/VI intent router (`agent_router.py`) so the demo runs with zero API cost. Connecting `mcp_server.py` gives Claude Desktop / Claude Code full LLM reasoning over the same 8 tools.

---

## 6. Moving from POC to Live Store

| Step | What's Needed After Launch |
|---|---|
| **1. KiotViet API** | Confirm **`Gói Cao cấp`** (~490,000 VND/branch/month for Public API access). Owner enables API via `Thiết lập → Cửa hàng → Kết nối API` (SMS OTP). Replace `seed_data.py` with a read-only sync script feeding the same schema. |
| **2. MISA meInvoice (`MEINVOICE` / `MEINVOICEBOT`)** | Register on `developer.misa.vn`, test in Sandbox, and ingest legally valid **XML** files (not PDFs). Keep USB-token invoice signing manual/outside the AI agent. |
| **3. Production AI & Privacy** | Host DB sync + PII scrubbing in Vietnam and connect to the **Anthropic Commercial API** (avoid personal Free/Pro/Max Claude plans with live customer data) aligned with Vietnam PDP Law 91/2025/QH15. |

**Recommended client decision:** Pick the **2–3 daily workflows** that felt most valuable (typically Morning Brief, Supplier Invoice Audit, and Draft Reorder) and choose the front door (Claude + MCP, Custom Web Platform, or Lean Hybrid) before wiring live APIs.
