---
description: Run the Z-Mart morning store briefing using zmart-poc MCP tools
argument-hint: "[optional: language EN/VI or focus area]"
---

Produce a concise **Morning Store Briefing** for Z-Mart Demo (`Cầu Giấy · POC Branch`).

Use the **`zmart-poc` MCP server** tools directly — do not manually sum raw rows or guess any figures. Quote exact VND totals, percentages, IDs, and counts returned by the tools.

1. Call all four tools:
   - `get_sales_summary` (no date filter for full 21-day window; inspect `yesterday` snapshot and `vs_same_weekday_last_week`)
   - `get_shift_cashflow`
   - `get_low_stock_risks` (default `days_cover=5`)
   - `reconcile_invoices`

2. Present a crisp, manager-ready report (about 15–20 lines plus a compact table if helpful):
   - **Sales Snapshot:** Yesterday's revenue (incl. VAT) and comparison vs. same weekday last week, plus 21-day gross margin % (excl. VAT basis) and order count.
   - **Exceptions First (only actionable items):**
     - Flagged POs (`PO-2026-XXX`, status, VND overcharge or VAT at risk).
     - Cash-drawer variances (shift date/type, masked `staff_XX` ID, exact VND variance — do not invent real staff names).
     - Stockout-risk SKUs (days of cover + daily revenue at risk) and dead-stock VND tied up.
     - Output e-invoices (`HĐ từ MTT`): count & VND value of `REJECTED` and `PENDING` receipts.
   - **Top 3 Actions for Today:** concrete, read-only next steps (owner verifies/executes).

3. Note in one short line that this is **synthetic POC data (read-only)** and keep PII masked.

If `$ARGUMENTS` is provided, adapt language (`vi`/`việt` -> respond in natural Vietnamese; otherwise English) or emphasize that focus area: $ARGUMENTS
