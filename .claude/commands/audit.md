---
description: Audit flagged supplier PO vs MISA XML invoices and draft supplier follow-up notes
argument-hint: "[optional: PO-2026-XXX, INV-2026-XXX, or EN/VI]"
---

Run a **Supplier Invoice & E-Invoice Audit** using the **`zmart-poc` MCP server** tools. Every number must come directly from tool output — do not recompute or invent totals.

1. If `$ARGUMENTS` mentions a specific `PO-2026-XXX` or `INV-2026-XXX`:
   - Call `get_invoice_xml_detail` for that ID and explain line-by-line PO vs. MISA XML values, normalized base-unit math (e.g., `thùng` vs. `lốc`), VAT treatment, risk status, and exposure VND.
2. Otherwise:
   - Call `reconcile_invoices`.
   - For every PO whose `status` is not `MATCHED`, call `get_invoice_xml_detail` to get the exact line-level diff and unit-conversion explanation.
   - Also summarize `output_einvoices` (`REJECTED` and `PENDING` cash-register receipts, symbol, error codes, and VND amounts).

3. Output format:
   - **Compact Summary Table:** PO ID | Invoice ID | Status | Severity | Impact (incl. VAT or VAT at risk) | Key Reason.
   - **Plain-Language Notes:** Highlight why unit-normalized matching prevents false alarms (such as `thùng` vs. `lốc`) alongside real overcharges and missing/risk XMLs.
   - **Draft Supplier Follow-Up Message(s):** For critical discrepancies (`PRICE_SPIKE`, `QTY_MISMATCH`, `MISSING_XML`), draft a short, polite, ready-to-send Zalo/email message (Vietnamese by default if the user asks in VI, otherwise bilingual or matching `$ARGUMENTS`). Clearly mark drafts as **human-review required before sending**.

4. Keep all data read-only and preserve masked/scrubbed output (`pii_scrubbed: true`). Note synthetic POC data in one short line.

User focus / arguments: $ARGUMENTS
