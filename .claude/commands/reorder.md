---
description: Generate a supplier-grouped draft reorder sheet from zmart-poc MCP tools
argument-hint: "[optional: target_days_cover, e.g. 10 or 14, and EN/VI]"
---

Prepare a **Draft Reorder Sheet** for owner approval using the **`zmart-poc` MCP server** tools. Do not fabricate stock counts, pack sizes, or costs.

1. Determine `target_days_cover`: use any numeric value in `$ARGUMENTS`, otherwise default to `10`.
2. Call:
   - `get_low_stock_risks` (`days_cover=5`) to identify immediate stockout risks and dead stock tying up cash.
   - `draft_reorder_sheet` (`target_days_cover=<value>`) to retrieve supplier-grouped carton-rounded draft quantities and excl./incl. VAT totals.
3. Present:
   - **Priority Stockout Risks:** Items with `<= 5` days cover, current stock breakdown (packs + loose units), velocity, and daily revenue at risk.
   - **Draft Order Table (Grouped by Supplier):** SKU | Pack Rule (`1 thùng = X ...`) | Suggested Packs | Total Excl. VAT | Total Incl. VAT. Show per-supplier subtotals and grand total.
   - **Dead-Stock Check:** Briefly flag slow-moving SKUs (`> 45` days cover) and total VND tied up so the owner avoids over-ordering weak movers.
4. Explicitly state: **DRAFT ONLY — requires owner approval before sending to suppliers.** No stock edits or purchase orders are executed automatically.

User options / arguments: $ARGUMENTS
