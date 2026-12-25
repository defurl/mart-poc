/* Z-Mart Demo · Manager Helper AI — offline dashboard (vanilla JS, no external deps).
 * Every number on screen is bound to /api/* responses; nothing is hardcoded.
 * All dynamic strings pass through escapeHtml(); interactions use delegated listeners + data-* attributes. */
'use strict';
(function () {
  // ======================================================================== utils
  const $ = (id) => document.getElementById(id);
  const VIEWS = ['overview', 'sales', 'inventory', 'invoices', 'chat'];

  function escapeHtml(v) {
    if (v === null || v === undefined) return '';
    return String(v).replace(/[&<>"'`]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;', '`': '&#96;' }[c]));
  }
  const h = escapeHtml;
  const nf = new Intl.NumberFormat('en-US');
  const isNum = (n) => typeof n === 'number' && isFinite(n);
  const fmtNum = (n, d) => (isNum(n) ? (d === undefined ? nf.format(n) : n.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d })) : '—');
  const fmtVND = (n) => (isNum(n) ? (n < 0 ? '-' : '') + nf.format(Math.abs(Math.round(n))) + ' ₫' : '—');
  const fmtVNDs = (n) => (isNum(n) ? (n > 0 ? '+' : '') + fmtVND(n) : '—');
  const fmtPct = (n, d) => (isNum(n) ? n.toLocaleString('en-US', { maximumFractionDigits: d === undefined ? 2 : d }) + '%' : '—');
  const fmtPctS = (n) => (isNum(n) ? (n > 0 ? '+' : '') + fmtPct(n, 1) : '—');
  function fmtCompact(n) {
    if (!isNum(n)) return '—';
    const a = Math.abs(n);
    const trim = (x) => String(Math.round(x * 10) / 10);
    if (a >= 1e9) return trim(n / 1e9) + 'B';
    if (a >= 1e6) return trim(n / 1e6) + 'M';
    if (a >= 1e3) return trim(n / 1e3) + 'K';
    return String(n);
  }
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  function parts(iso) { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || ''); return m ? { y: m[1], m: +m[2], d: m[3] } : null; }
  function fmtDate(iso) { const p = parts(iso); if (!p) return h(iso || '—'); return state.lang === 'vi' ? `${p.d}/${String(p.m).padStart(2, '0')}` : `${p.d} ${MONTHS[p.m - 1]}`; }
  function fmtDateFull(iso) { const p = parts(iso); if (!p) return iso || '—'; return state.lang === 'vi' ? `${p.d}/${String(p.m).padStart(2, '0')}/${p.y}` : `${p.d} ${MONTHS[p.m - 1]} ${p.y}`; }
  function fmtRange(a, b) {
    const pa = parts(a), pb = parts(b);
    if (!pa || !pb) return `${a || ''} – ${b || ''}`;
    if (state.lang === 'vi') return pa.m === pb.m && pa.y === pb.y ? `${pa.d}–${pb.d}/${String(pb.m).padStart(2, '0')}/${pb.y}` : `${fmtDateFull(a)} – ${fmtDateFull(b)}`;
    return pa.m === pb.m && pa.y === pb.y ? `${pa.d}–${pb.d} ${MONTHS[pb.m - 1]} ${pb.y}` : `${fmtDateFull(a)} – ${fmtDateFull(b)}`;
  }
  function store(k, v) { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { /* storage unavailable */ } return null; }

  // ======================================================================== i18n
  const T = {
    brand_sub: ['Manager Helper AI', 'Trợ lý Quản lý AI'],
    nav_overview: ['Overview', 'Tổng quan'],
    nav_sales: ['Sales & Shifts', 'Bán hàng & Ca'],
    nav_inventory: ['Inventory & Reorder', 'Tồn kho & Đặt hàng'],
    nav_invoices: ['Invoices & Audit', 'Hóa đơn & Đối soát'],
    nav_chat: ['Manager AI Chat', 'Trợ lý AI Quản lý'],
    synthetic_pill: ['POC · SYNTHETIC DATA', 'POC · DỮ LIỆU MÔ PHỎNG'],
    mcp_setup: ['MCP Setup', 'Cài đặt MCP'],
    mcp_title: ['Connect Claude Desktop (MCP)', 'Kết nối Claude Desktop (MCP)'],
    sub_overview: ["Today's health check across sales, stock, supplier invoices and cash", 'Tình hình hôm nay: doanh thu, tồn kho, hóa đơn NCC và tiền mặt'],
    sub_sales: ['Revenue, VAT split, SKU performance and shift cash book (Sổ quỹ)', 'Doanh thu, cơ cấu VAT, hiệu quả SKU và sổ quỹ theo ca'],
    sub_inventory: ['Days of cover, dead stock and a draft reorder sheet', 'Số ngày tồn, hàng chậm luân chuyển và phiếu đặt hàng nháp'],
    sub_invoices: ['3-way match: KiotViet PO ↔ MISA XML ↔ unit-normalised quantities', 'Đối soát 3 chiều: Đơn nhập KiotViet ↔ XML MISA ↔ quy đổi đơn vị'],
    sub_chat: ['Ask in plain language — every number comes from an MCP tool call', 'Hỏi bằng ngôn ngữ tự nhiên — mọi con số đến từ lệnh gọi công cụ MCP'],
    foot_source: ['SQLite Mock · {n} XMLs', 'SQLite mô phỏng · {n} XML'],
    foot_pii: ['PII Scrubbed ✓', 'Đã ẩn dữ liệu cá nhân ✓'],
    loading: ['Loading…', 'Đang tải…'],
    close: ['Close', 'Đóng'],
    copy: ['Copy', 'Sao chép'],
    copied: ['Copied!', 'Đã chép!'],
    toast_error: ['Something went wrong: {m}', 'Đã xảy ra lỗi: {m}'],
    load_error: ['Could not load data: {m}', 'Không tải được dữ liệu: {m}'],
    // overview
    k_revenue: ['Revenue (incl. VAT)', 'Doanh thu (gồm VAT)'],
    k_excl_vat: ['excl. VAT', 'chưa VAT'],
    k_yesterday: ['Yesterday', 'Hôm qua'],
    k_wow: ['vs same weekday last week', 'so với cùng thứ tuần trước'],
    k_margin: ['Gross margin', 'Biên lợi nhuận gộp'],
    k_margin_basis: ['excl. VAT basis', 'tính trên giá chưa VAT'],
    k_gross_profit: ['Gross profit', 'Lợi nhuận gộp'],
    k_flagged: ['Flagged POs · reconciliation', 'Đơn nhập cần xử lý · đối soát'],
    k_overcharge: ['Overcharge', 'Tính giá vượt'],
    k_vat_risk: ['VAT at risk', 'VAT đầu vào rủi ro'],
    k_stockout: ['Stockout risks', 'Nguy cơ hết hàng'],
    k_of_skus: ['of {n} SKUs', 'trên {n} SKU'],
    k_dead_tied: ['Dead stock tied up', 'Vốn kẹt hàng chậm'],
    k_einv: ['Output e-invoice alerts', 'Cảnh báo HĐ đầu ra'],
    k_rejected: ['rejected', 'bị từ chối'],
    k_pending: ['pending', 'chờ CQT'],
    k_accept: ['acceptance', 'tỷ lệ chấp nhận'],
    chart_title: ['14-day revenue & gross profit', 'Doanh thu & lợi nhuận gộp 14 ngày'],
    chart_sub: ['Daily VND · revenue incl. VAT · gross profit on excl. VAT basis', 'Theo ngày, VND · doanh thu gồm VAT · LN gộp tính trên giá chưa VAT'],
    lg_revenue: ['Revenue', 'Doanh thu'],
    lg_gp: ['Gross profit', 'Lợi nhuận gộp'],
    tt_margin: ['Margin', 'Biên LN'],
    tt_orders: ['Orders', 'Số đơn'],
    alerts_title: ['Priority action alerts', 'Cảnh báo cần xử lý'],
    alerts_sub: ['{n} open items · click to drill in', '{n} mục cần xử lý · bấm để xem chi tiết'],
    show_all: ['Show all ({n})', 'Xem tất cả ({n})'],
    show_less: ['Show fewer', 'Thu gọn'],
    cat_title: ['Category margin breakdown', 'Biên lợi nhuận theo ngành hàng'],
    cat_sub: ['Sorted by revenue · bar length = revenue incl. VAT', 'Sắp theo doanh thu · độ dài thanh = doanh thu gồm VAT'],
    quick_title: ['Quick ask Manager AI', 'Hỏi nhanh Trợ lý AI'],
    quick_sub: ['Runs instantly against the offline MCP tools', 'Chạy ngay trên các công cụ MCP ngoại tuyến'],
    quick_note: ['Synthetic POC data for one branch. Answers come from a deterministic offline router calling the same MCP tools Claude Desktop would use — no LLM, no network, PII scrubbed.',
      'Dữ liệu POC mô phỏng cho một chi nhánh. Câu trả lời do bộ định tuyến ngoại tuyến tạo ra bằng chính các công cụ MCP mà Claude Desktop sử dụng — không LLM, không mạng, đã ẩn PII.'],
    // sales
    s_revenue: ['Revenue (incl. VAT)', 'Doanh thu (gồm VAT)'],
    s_gp: ['Gross profit', 'Lợi nhuận gộp'],
    s_orders: ['Orders', 'Số đơn'],
    s_avg_basket: ['avg basket', 'TB/đơn'],
    s_weekend: ['Weekend lift', 'Chênh lệch cuối tuần'],
    s_weekend_sub: ['weekend {a} vs weekday {b} per day', 'cuối tuần {a} so với ngày thường {b}/ngày'],
    s_margin_line: ['{m} margin', 'biên {m}'],
    s_units: ['{n} units', '{n} sản phẩm'],
    vat_title: ['VAT split', 'Cơ cấu thuế suất VAT'],
    vat_sub: ['Revenue by output VAT rate', 'Doanh thu theo thuế suất VAT đầu ra'],
    th_rate: ['Rate', 'Thuế suất'],
    th_excl: ['Excl. VAT', 'Chưa VAT'],
    th_vat: ['VAT', 'VAT'],
    th_incl: ['Incl. VAT', 'Gồm VAT'],
    th_share: ['Share', 'Tỷ trọng'],
    pay_mix: ['Payment mix', 'Hình thức thanh toán'],
    pay_cash: ['Cash', 'Tiền mặt'],
    pay_transfer: ['Transfer', 'Chuyển khoản'],
    sku_title: ['SKU performance', 'Hiệu quả theo SKU'],
    sku_sub: ['Click a column header to sort', 'Bấm tiêu đề cột để sắp xếp'],
    tab_top: ['Top 10 SKUs', 'Top 10 bán chạy'],
    tab_bottom: ['Bottom 10 SKUs', '10 SKU bán chậm'],
    th_product: ['Product', 'Sản phẩm'],
    th_category: ['Category', 'Ngành hàng'],
    th_qty: ['Qty sold', 'SL bán'],
    th_revenue: ['Revenue', 'Doanh thu'],
    th_gp: ['Gross profit', 'LN gộp'],
    th_margin: ['Margin %', 'Biên LN %'],
    shift_title: ['Shift cashflow (Sổ quỹ)', 'Sổ quỹ theo ca'],
    shift_sub: ['{n} shifts · {b} balanced · {v} with variance · net {net}', '{n} ca · {b} khớp · {v} lệch · ròng {net}'],
    f_all_shifts: ['All shifts', 'Tất cả ca'],
    f_variances: ['Variances only', 'Chỉ ca lệch'],
    th_shift: ['Shift', 'Ca'],
    th_cashier: ['Cashier', 'Thu ngân'],
    th_orders: ['Orders', 'Đơn'],
    th_cash_sales: ['Cash sales', 'Bán tiền mặt'],
    th_transfer: ['Transfer sales', 'Chuyển khoản'],
    th_expected: ['Expected cash', 'Tiền két dự kiến'],
    th_counted: ['Counted cash', 'Tiền két thực đếm'],
    th_variance: ['Variance', 'Chênh lệch'],
    th_note: ['Note', 'Ghi chú'],
    shift_morning: ['Morning', 'Ca sáng'],
    shift_afternoon: ['Afternoon', 'Ca chiều'],
    shift_evening: ['Evening', 'Ca tối'],
    empty_variances: ['No cash variances in this period', 'Không có ca lệch tiền trong kỳ'],
    // inventory
    i_total: ['Total SKUs', 'Tổng SKU'],
    i_stock_value: ['Stock value {v} excl. VAT', 'Giá trị tồn {v} chưa VAT'],
    i_stockout: ['Stockout risk (≤{d}d)', 'Nguy cơ hết (≤{d} ngày)'],
    i_at_risk: ['{v}/day revenue at risk', '{v}/ngày doanh thu có nguy cơ mất'],
    i_healthy: ['Healthy', 'Ổn định'],
    i_healthy_sub: ['between {a} and {b} days cover', 'từ {a} đến {b} ngày tồn'],
    i_dead: ['Dead stock tied up', 'Vốn kẹt hàng chậm'],
    i_dead_sub: ['{n} SKUs · >{d}d cover or no sales', '{n} SKU · >{d} ngày tồn hoặc không bán'],
    f_all: ['All', 'Tất cả'],
    f_stockout_risk: ['Stockout risk', 'Nguy cơ hết hàng'],
    f_healthy: ['Healthy', 'Ổn định'],
    f_dead_stock: ['Dead stock', 'Hàng chậm'],
    search_ph: ['Search SKU, product, category…', 'Tìm SKU, sản phẩm, ngành hàng…'],
    inv_table_title: ['Stock health', 'Sức khỏe tồn kho'],
    inv_count: ['{n} of {t} SKUs · velocity window {w} days', '{n}/{t} SKU · tốc độ bán {w} ngày'],
    th_sku: ['SKU', 'SKU'],
    th_unit: ['Unit conversion', 'Quy đổi đơn vị'],
    th_onhand: ['On hand', 'Tồn kho'],
    th_velocity: ['14d velocity', 'Tốc độ 14 ngày'],
    th_cover: ['Days of cover', 'Số ngày tồn'],
    th_status: ['Status', 'Trạng thái'],
    th_stock_value: ['Stock value', 'Giá trị tồn'],
    per_day: ['/day', '/ngày'],
    sold_14d: ['{n} sold in 14d', 'bán {n} trong 14 ngày'],
    units_total: ['{n} units', '{n} đơn vị'],
    empty_search: ['No SKUs match this filter', 'Không có SKU phù hợp'],
    reorder_title: ['Draft reorder sheet', 'Phiếu đặt hàng nháp'],
    reorder_sub: ['Target {d} days of cover · rounded up to full purchase units', 'Mục tiêu {d} ngày tồn · làm tròn lên theo đơn vị nhập'],
    draft_banner: ['Draft Only — Requires Owner Approval (Read-Only POC)', 'Bản nháp — Cần chủ cửa hàng phê duyệt (POC chỉ đọc)'],
    select_all: ['Select all', 'Chọn tất cả'],
    select_none: ['Select none', 'Bỏ chọn'],
    export_csv: ['Export draft CSV', 'Xuất CSV nháp'],
    th_approve: ['Approve', 'Duyệt'],
    th_now: ['Cover now', 'Tồn hiện tại'],
    th_packs: ['Packs', 'Số kiện'],
    th_pack_price: ['Pack price', 'Giá/kiện'],
    th_after: ['Cover after', 'Tồn sau đặt'],
    lead_time: ['lead time {d}d', 'giao sau {d} ngày'],
    tot_excl: ['Excl. VAT', 'Chưa VAT'],
    tot_vat: ['VAT', 'VAT'],
    tot_incl: ['Incl. VAT', 'Gồm VAT'],
    lines_selected: ['{n} of {t} lines approved', 'Đã duyệt {n}/{t} dòng'],
    csv_done: ['Draft CSV downloaded', 'Đã tải CSV nháp'],
    csv_empty: ['Approve at least one line with packs > 0', 'Hãy duyệt ít nhất một dòng có số kiện > 0'],
    // statuses
    st_stockout_risk: ['Stockout risk', 'Nguy cơ hết'],
    st_healthy: ['Healthy', 'Ổn định'],
    st_dead_stock: ['Dead stock', 'Tồn chậm'],
    st_MATCHED: ['Matched', 'Khớp'],
    st_PRICE_SPIKE: ['Price spike', 'Tăng giá'],
    st_QTY_MISMATCH: ['Qty mismatch', 'Lệch số lượng'],
    st_MISSING_XML: ['Missing XML', 'Thiếu XML'],
    st_UNIT_MISMATCH_WARNING: ['Unit warning', 'Lệch đơn vị'],
    st_TAX_RISK: ['Tax risk', 'Rủi ro thuế'],
    st_AWAITING_XML: ['Awaiting XML', 'Chờ XML'],
    st_ACCEPTED: ['Accepted', 'Đã chấp nhận'],
    st_REJECTED: ['Rejected', 'Bị từ chối'],
    st_PENDING: ['Pending', 'Chờ CQT'],
    st_OK: ['OK', 'Bình thường'],
    st_ACTIVE: ['Active', 'Hoạt động'],
    st_RECEIVED: ['Received', 'Đã nhận'],
    st_balanced: ['Balanced', 'Khớp'],
    st_short: ['Short', 'Thiếu'],
    st_over: ['Over', 'Thừa'],
    sev_critical: ['Critical', 'Nghiêm trọng'],
    sev_warning: ['Warning', 'Cảnh báo'],
    // invoices
    tile_all: ['All POs', 'Tất cả'],
    tile_matched: ['Matched', 'Khớp'],
    tile_price_spike: ['Price spike', 'Tăng giá'],
    tile_qty_mismatch: ['Qty mismatch', 'Lệch số lượng'],
    tile_missing_xml: ['Missing XML', 'Thiếu XML'],
    tile_unit_warning: ['Unit warning', 'Lệch đơn vị'],
    tile_tax_risk: ['Tax risk', 'Rủi ro thuế'],
    rec_title: ['Purchase order reconciliation', 'Đối soát đơn nhập hàng'],
    rec_sub: ['{n} POs · {x} XMLs · overcharge {o} · input VAT at risk {v}', '{n} đơn nhập · {x} XML · tính giá vượt {o} · VAT đầu vào rủi ro {v}'],
    th_po: ['PO', 'Đơn nhập'],
    th_invoice: ['Invoice', 'Hóa đơn'],
    th_supplier: ['Supplier', 'Nhà cung cấp'],
    th_date: ['Date', 'Ngày'],
    th_exposure: ['Delta / exposure', 'Chênh lệch / rủi ro'],
    th_explain: ['Explanation', 'Diễn giải'],
    inspect: ['Inspect', 'Xem'],
    exp_vat: ['VAT at risk', 'VAT rủi ro'],
    exp_over: ['overcharge', 'tính vượt'],
    empty_filter: ['No purchase orders in this filter', 'Không có đơn nhập nào'],
    out_title: ['Output e-invoices (HĐ từ MTT)', 'Hóa đơn đầu ra (HĐ từ MTT)'],
    out_sub: ['Symbol {s} · {n} issued from the cash register', 'Ký hiệu {s} · {n} hóa đơn từ máy tính tiền'],
    acceptance: ['Acceptance', 'Tỷ lệ chấp nhận'],
    th_einv: ['E-invoice', 'HĐ điện tử'],
    th_error: ['Error reason · action', 'Lý do lỗi · xử lý'],
    th_amount: ['Amount', 'Số tiền'],
    // drawer
    tab_compare: ['Comparison', 'So sánh'],
    tab_xml: ['Raw XML', 'XML gốc'],
    tab_json: ['PII-scrubbed JSON', 'JSON đã ẩn PII'],
    tax_code: ['Tax code', 'MST'],
    risk: ['Supplier risk', 'Rủi ro NCC'],
    recon: ['Reconciliation', 'Đối soát'],
    received: ['Received', 'Nhận hàng'],
    th_item: ['Item', 'Mặt hàng'],
    th_po_side: ['PO (KiotViet)', 'Đơn nhập (KiotViet)'],
    th_xml_side: ['XML (MISA)', 'XML (MISA)'],
    th_unit_price: ['Unit price', 'Đơn giá'],
    th_price_delta: ['Δ / base unit', 'Δ / đơn vị gốc'],
    th_delta: ['Δ incl. VAT', 'Δ gồm VAT'],
    explainer_title: ['Unit conversion / diff explainer', 'Giải thích quy đổi đơn vị & chênh lệch'],
    exposure_banner: ['Exposure {v} incl. VAT ({e} excl. VAT + {t} VAT)', 'Rủi ro {v} gồm VAT ({e} chưa VAT + {t} VAT)'],
    unclaim_banner: ['Input VAT not claimable until the XML arrives: {v}', 'VAT đầu vào chưa được khấu trừ cho tới khi có XML: {v}'],
    no_xml_title: ['No MISA XML received for this PO', 'Chưa nhận XML MISA cho đơn nhập này'],
    no_json_title: ['Nothing to parse yet', 'Chưa có dữ liệu để phân tích'],
    naive: ['naive match', 'khớp thô'],
    normalized: ['normalised match', 'khớp sau quy đổi'],
    // chat
    chat_head: ['Manager AI · Deterministic Offline Router', 'Trợ lý AI · Bộ định tuyến ngoại tuyến'],
    you: ['You', 'Bạn'],
    demo_prompts: ['Demo prompts', 'Câu hỏi mẫu'],
    chat_empty_title: ['Ask about sales, stock, invoices or cash', 'Hỏi về doanh thu, tồn kho, hóa đơn hoặc tiền mặt'],
    chat_empty_sub: ['Pick a demo prompt or type your own question. Each answer shows the exact MCP tool calls behind it.', 'Chọn câu hỏi mẫu hoặc tự nhập. Mỗi câu trả lời hiển thị các lệnh gọi công cụ MCP phía sau.'],
    composer_ph: ['Ask the manager assistant…', 'Hỏi trợ lý quản lý…'],
    send: ['Send', 'Gửi'],
    trace: ['Tool call trace ({n})', 'Nhật ký gọi công cụ ({n})'],
    args: ['Arguments', 'Tham số'],
    preview: ['Result preview', 'Xem trước kết quả'],
    tools_title: ['MCP tool inventory', 'Danh mục công cụ MCP'],
    tools_sub: ['{n} read-only tools · {t}', '{n} công cụ chỉ đọc · {t}'],
    mode_title: ['POC vs live Claude Desktop', 'POC so với Claude Desktop thực tế'],
    mode_poc: ['This page (POC)', 'Trang này (POC)'],
    mode_live: ['Claude Desktop (live)', 'Claude Desktop (thực tế)'],
    mode_note_poc: ['Keyword intent → MCP tool → templated answer. No API key, no network, fully reproducible.', 'Nhận diện ý định theo từ khóa → công cụ MCP → câu trả lời theo mẫu. Không API key, không mạng, tái lập được.'],
    mode_note_live: ['Claude calls the same tools over stdio MCP and only narrates the scrubbed JSON — numbers never come from the model.', 'Claude gọi cùng các công cụ qua MCP stdio và chỉ diễn giải JSON đã ẩn PII — con số không do mô hình tạo ra.'],
    chat_error: ['Could not reach the assistant: {m}', 'Không kết nối được trợ lý: {m}'],
    intent: ['intent', 'ý định'],
    // mcp modal
    mcp_intro: ['Expose the same read-only MCP tools to Claude Desktop or Claude Code. Paste the snippet into claude_desktop_config.json, or run the CLI command.',
      'Đưa các công cụ MCP chỉ đọc này vào Claude Desktop hoặc Claude Code. Dán đoạn cấu hình vào claude_desktop_config.json hoặc chạy lệnh CLI.'],
    mcp_cli: ['Claude Code CLI', 'Claude Code CLI'],
    mcp_steps: ['Mock → Live checklist', 'Lộ trình Mock → Live'],
    step1: ['KiotViet “Gói Cao cấp” public API', 'API công khai KiotViet “Gói Cao cấp”'],
    step2: ['MISA Developer Portal · MEINVOICE / MEINVOICEBOT sandbox + XML', 'MISA Developer Portal · sandbox MEINVOICE / MEINVOICEBOT + XML'],
    step3: ['PDP Law 91/2025/QH15 · PII scrubbing', 'Luật BVDLCN 91/2025/QH15 · ẩn dữ liệu cá nhân'],
  };
  function t(key, vars) {
    const e = T[key];
    let s = e ? (state.lang === 'vi' ? e[1] : e[0]) : key;
    if (vars) s = s.replace(/\{(\w+)\}/g, (m, k) => (vars[k] !== undefined ? vars[k] : m));
    return s;
  }
  const tStatus = (code) => (T['st_' + code] ? t('st_' + code) : String(code || '—'));

  // ======================================================================== state
  const state = {
    lang: store('zmart.lang') === 'vi' ? 'vi' : 'en',
    view: null, renderedKey: null, alertsAll: false,
    sales: { days: 21, skuTab: 'top', sortKey: 'revenue_incl_vat', sortDir: -1, shiftFilter: 'all' },
    inv: { filter: 'all', q: '' },
    reorder: null, // { data, lines: { sku: { checked, packs } } }
    invoices: { filter: 'all' },
    drawer: { id: null, tab: 'compare', data: null },
    chat: { messages: [], busy: false },
  };

  // ======================================================================== api
  const cache = new Map();
  function api(path, opts) {
    opts = opts || {};
    if (!opts.method && cache.has(path)) return cache.get(path);
    const p = fetch(path, Object.assign({ headers: { Accept: 'application/json', 'Content-Type': 'application/json' } }, opts)).then(async (r) => {
      let j = null;
      try { j = await r.json(); } catch (e) { /* not JSON */ }
      if (!r.ok || !j) throw new Error((j && j.message) || `HTTP ${r.status} ${path}`);
      return j;
    });
    if (!opts.method) { cache.set(path, p); p.catch(() => cache.delete(path)); }
    return p;
  }

  // ======================================================================== error sentinel & ready flag
  function toast(msg, kind) {
    const host = $('toastHost');
    const d = document.createElement('div');
    d.className = 'toast' + (kind === 'err' ? ' err' : '');
    d.textContent = msg;
    host.appendChild(d);
    setTimeout(() => d.remove(), kind === 'err' ? 6000 : 2600);
  }
  function reportError(err) {
    const msg = (err && (err.message || err.reason || err)) || 'Unknown error';
    document.body.dataset.appError = String(msg).slice(0, 300);
    toast(t('toast_error', { m: String(msg).slice(0, 160) }), 'err');
  }
  window.onerror = function (message, source, line, col, error) { reportError(error || message); return false; };
  window.onunhandledrejection = function (ev) { reportError(ev && ev.reason ? ev.reason : 'Unhandled rejection'); };
  const setReady = (v) => { document.body.dataset.appReady = v ? 'true' : 'false'; };

  // ======================================================================== small render helpers
  const sevClass = { critical: 'b-crit', warning: 'b-warn', ok: 'b-ok', info: 'b-info' };
  const STATUS_TONE = {
    MATCHED: 'b-ok', PRICE_SPIKE: 'b-crit', QTY_MISMATCH: 'b-crit', MISSING_XML: 'b-crit', UNIT_MISMATCH_WARNING: 'b-warn',
    TAX_RISK: 'b-warn', AWAITING_XML: 'b-info', ACCEPTED: 'b-ok', REJECTED: 'b-crit', PENDING: 'b-warn', OK: 'b-ok', ACTIVE: 'b-ok',
    RECEIVED: 'b-neutral', stockout_risk: 'b-crit', healthy: 'b-ok', dead_stock: 'b-warn', balanced: 'b-ok',
  };
  function badge(code, tone) { return `<span class="badge ${tone || STATUS_TONE[code] || 'b-crit'}">${h(tStatus(code))}</span>`; }
  function kpiCard(o) {
    return `<div class="card kpi tone-${h(o.tone || 'neutral')}${o.href ? ' clickable' : ''}"${o.href ? ` data-action="go" data-href="${h(o.href)}" role="link" tabindex="0"` : ''}>
      <div class="kpi-label">${h(o.label)}</div>
      <div class="kpi-value">${h(o.value)}</div>
      ${o.sub ? `<div class="kpi-sub">${o.sub}</div>` : ''}</div>`;
  }
  const skeleton = (n) => `<div class="grid kpi-row">${'<div class="skeleton"></div>'.repeat(n || 5)}</div><div class="skeleton mt16" style="height:300px"></div>`;
  const ICON = {
    alert: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/></svg>',
    clock: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
    close: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg>',
    doc: '<svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6M9 15l6-6M9 9l6 6"/></svg>',
    spark: '<svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><path d="M12 2l2.2 6.6L21 11l-6.8 2.4L12 20l-2.2-6.6L3 11l6.8-2.4z"/></svg>',
    download: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12M7 10l5 5 5-5M5 21h14"/></svg>',
  };

  // tokenising highlighter: escapes every slice, wraps matched groups in spans
  function highlight(raw, re, classify) {
    let out = '', last = 0, m;
    re.lastIndex = 0;
    while ((m = re.exec(raw)) !== null) {
      if (m[0] === '') { re.lastIndex++; continue; }
      out += h(raw.slice(last, m.index)) + classify(m);
      last = m.index + m[0].length;
    }
    return out + h(raw.slice(last));
  }
  function hlXml(raw) {
    return highlight(String(raw), /(<!--[\s\S]*?-->)|(<\/?[\w:.-]+)|([\w:.-]+)(=)("[^"]*")|(\/?>)|(<\?[\s\S]*?\?>)/g, (m) => {
      if (m[1]) return `<span class="x-com">${h(m[1])}</span>`;
      if (m[2]) return `<span class="x-tag">${h(m[2])}</span>`;
      if (m[3]) return `<span class="x-attr">${h(m[3])}</span>${h(m[4])}<span class="x-str">${h(m[5])}</span>`;
      if (m[6]) return `<span class="x-tag">${h(m[6])}</span>`;
      return `<span class="x-com">${h(m[7])}</span>`;
    });
  }
  function hlJson(obj) {
    const raw = JSON.stringify(obj, null, 2);
    return highlight(raw, /("(?:\\.|[^"\\])*")(\s*:)?|\b(true|false|null)\b|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/g, (m) => {
      if (m[1]) return m[2] ? `<span class="j-key">${h(m[1])}</span>${h(m[2])}` : `<span class="j-str">${h(m[1])}</span>`;
      if (m[3]) return `<span class="j-bool">${h(m[3])}</span>`;
      return `<span class="j-num">${h(m[0])}</span>`;
    });
  }

  // ======================================================================== chrome
  const NAV_TITLE = { overview: 'nav_overview', sales: 'nav_sales', inventory: 'nav_inventory', invoices: 'nav_invoices', chat: 'nav_chat' };
  function applyStaticI18n() {
    document.documentElement.lang = state.lang;
    document.querySelectorAll('[data-i18n]').forEach((n) => { n.textContent = t(n.dataset.i18n); });
    document.querySelectorAll('.lang-toggle button').forEach((b) => b.classList.toggle('on', b.dataset.lang === state.lang));
    if (state.view) { $('viewTitle').textContent = t(NAV_TITLE[state.view]); $('viewSub').textContent = t('sub_' + state.view); }
    if (state.chrome) renderChromeData(state.chrome);
  }
  async function loadChrome() {
    const [ov, integ] = await Promise.all([api('/api/overview'), api('/api/integration')]);
    state.chrome = { ov, integ };
    renderChromeData(state.chrome);
  }
  function renderChromeData(c) {
    const s = c.ov.store, d = c.integ.data;
    $('brandName').textContent = s.store_name;
    $('dateRange').textContent = fmtRange(s.data_start, s.data_end);
    $('footBranch').textContent = s.branch_name;
    $('footSource').textContent = t('foot_source', { n: d.xml_files });
    $('footPii').textContent = d.pii && d.pii.scrubbing === 'active' ? t('foot_pii') : '';
    const k = Object.fromEntries(c.ov.kpis.map((x) => [x.id, x]));
    const bi = $('badgeInventory'), bv = $('badgeInvoices');
    if (k.stockout) { bi.hidden = !k.stockout.value; bi.textContent = k.stockout.value; bi.className = 'badge-count ' + (k.stockout.value >= 5 ? 'rose' : 'amber'); }
    if (k.flagged_pos) { bv.hidden = !k.flagged_pos.value; bv.textContent = k.flagged_pos.value; }
  }
  function showView(view) {
    state.view = view;
    VIEWS.forEach((v) => $('view-' + v).classList.toggle('active', v === view));
    document.querySelectorAll('#nav a').forEach((a) => {
      const on = a.dataset.view === view;
      a.classList.toggle('active', on);
      if (on) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
    });
    $('viewTitle').textContent = t(NAV_TITLE[view]);
    $('viewSub').textContent = t('sub_' + view);
    document.title = `${t(NAV_TITLE[view])} · Z-Mart Demo`;
    toggleNav(false);
  }
  function toggleNav(open) {
    document.body.classList.toggle('nav-open', open);
    $('navBackdrop').classList.toggle('show', open);
    $('hamburger').setAttribute('aria-expanded', open ? 'true' : 'false');
  }

  // ======================================================================== OVERVIEW
  async function renderOverview() {
    const sec = $('view-overview');
    if (!sec.dataset.loaded) sec.innerHTML = skeleton(5);
    const [ov, sales, inv, stock, integ] = await Promise.all([api('/api/overview'), api('/api/sales'), api('/api/invoices'), api('/api/inventory'), api('/api/integration')]);
    const k = Object.fromEntries(ov.kpis.map((x) => [x.id, x]));
    const sd = sales.data, rs = inv.data.summary, out = inv.data.output_einvoices, ss = stock.data.summary;
    const delta = k.yesterday && k.yesterday.delta_pct;
    const deltaHtml = isNum(delta) ? `<span class="delta ${delta >= 0 ? 'up' : 'down'}">${h(fmtPctS(delta))}</span> ${h(t('k_wow'))}` : '';
    const rej = (out.counts.REJECTED || {}).count || 0, pen = (out.counts.PENDING || {}).count || 0;
    const vatRisk = (rs.unclaimable_input_vat_vnd || 0) + (rs.tax_risk_input_vat_vnd || 0);
    const kpis = [
      kpiCard({ label: t('k_revenue'), value: k.revenue.display, tone: 'teal', href: '#sales',
        sub: `<span class="num">${h(fmtVND(sd.revenue_excl_vat))}</span> ${h(t('k_excl_vat'))}<br>${h(t('k_yesterday'))} <span class="num">${h(k.yesterday.display)}</span> ${deltaHtml}` }),
      kpiCard({ label: t('k_margin'), value: k.gross_margin.display, tone: 'good', href: '#sales',
        sub: `${h(t('k_gross_profit'))} <span class="num">${h(fmtVND(sd.gross_profit_excl_vat))}</span><br><span class="muted">${h(t('k_margin_basis'))}</span>` }),
      kpiCard({ label: t('k_flagged'), value: k.flagged_pos.display, tone: 'bad', href: '#invoices',
        sub: `${h(t('k_overcharge'))} <span class="num neg">${h(fmtVND(rs.overcharge_incl_vat))}</span><br>${h(t('k_vat_risk'))} <span class="num warn-t">${h(fmtVND(vatRisk))}</span>` }),
      kpiCard({ label: t('k_stockout'), value: `${k.stockout.display}`, tone: 'warn', href: '#inventory?filter=stockout_risk',
        sub: `${h(t('k_of_skus', { n: ss.total_skus }))}<br>${h(t('k_dead_tied'))} <span class="num">${h(fmtVND(ss.dead_stock_capital_incl_vat))}</span>` }),
      kpiCard({ label: t('k_einv'), value: String(rej + pen), tone: rej ? 'bad' : (pen ? 'warn' : 'good'), href: '#invoices',
        sub: `<span class="num neg">${h(rej)}</span> ${h(t('k_rejected'))} · <span class="num warn-t">${h(pen)}</span> ${h(t('k_pending'))}<br><span class="num">${h(fmtPct(out.accepted_rate_pct))}</span> ${h(t('k_accept'))}` }),
    ].join('');

    // alerts: stable sort critical → warning
    const rank = { critical: 0, warning: 1 };
    const alerts = ov.alerts.map((a, i) => ({ a, i })).sort((x, y) => (rank[x.a.severity] ?? 2) - (rank[y.a.severity] ?? 2) || x.i - y.i).map((x) => x.a);
    const shown = state.alertsAll ? alerts : alerts.slice(0, 8);
    const alertHtml = shown.map((a) => `<li><button type="button" class="alert-item" data-action="go" data-href="${h(a.link)}">
        <span class="alert-icon ${a.severity === 'critical' ? 'crit' : 'warn'}">${a.severity === 'critical' ? ICON.alert : ICON.clock}</span>
        <span class="alert-body"><span class="alert-title"><span>${h(a.title)}</span><span class="amt ${a.amount_vnd < 0 || a.severity === 'critical' ? 'neg' : 'warn-t'}">${isNum(a.amount_vnd) && a.amount_vnd !== 0 ? h(a.area === 'sales' ? fmtVNDs(a.amount_vnd) : fmtVND(a.amount_vnd)) : ''}</span></span>
        <span class="alert-detail">${h(a.detail)}</span></span></button></li>`).join('');

    const cats = ov.category_margins.slice().sort((a, b) => b.revenue_incl_vat - a.revenue_incl_vat);
    const maxCat = Math.max(1, ...cats.map((c) => c.revenue_incl_vat));
    const catHtml = cats.map((c) => `<div><div class="hbar-top"><span class="name">${h(c.category)}</span>
        <span class="vals">${h(fmtVND(c.revenue_incl_vat))} · <b>${h(fmtPct(c.gross_margin_pct, 1))}</b></span></div>
        <div class="hbar-track" title="${h(fmtPct(c.share_of_revenue_pct, 1))}"><div class="hbar-fill" style="width:${(c.revenue_incl_vat / maxCat * 100).toFixed(1)}%"></div></div></div>`).join('');

    const prompts = (integ.demo_prompts[state.lang] || []).slice(0, 6);
    sec.innerHTML = `
      <div class="grid kpi-row">${kpis}</div>
      <div class="grid split-main mt16">
        <div class="card">
          <div class="card-head"><div><h2>${h(t('chart_title'))}</h2><div class="sub">${h(t('chart_sub'))}</div></div>
            <div class="chart-legend"><span><i class="lg-bar"></i>${h(t('lg_revenue'))}</span><span><i class="lg-line"></i>${h(t('lg_gp'))}</span></div></div>
          <div class="chart-wrap" id="revChartWrap">${revenueChart(ov.daily)}<div class="tooltip" id="revTip"></div></div>
        </div>
        <div class="card">
          <div class="card-head"><div><h2>${h(t('alerts_title'))}</h2><div class="sub">${h(t('alerts_sub', { n: alerts.length }))}</div></div>
            ${alerts.length > 8 ? `<button class="btn btn-sm btn-ghost" type="button" data-action="toggle-alerts">${h(state.alertsAll ? t('show_less') : t('show_all', { n: alerts.length }))}</button>` : ''}</div>
          <ul class="alert-list">${alertHtml}</ul>
        </div>
      </div>
      <div class="grid split-even mt16">
        <div class="card"><div class="card-head"><div><h2>${h(t('cat_title'))}</h2><div class="sub">${h(t('cat_sub'))}</div></div></div>
          <div class="card-body"><div class="hbar-list">${catHtml}</div></div></div>
        <div class="card"><div class="card-head"><div><h2>${h(t('quick_title'))}</h2><div class="sub">${h(t('quick_sub'))}</div></div></div>
          <div class="card-body"><div class="chips">${prompts.map((p) => `<button type="button" class="prompt-chip" data-action="ask" data-prompt="${h(p)}">${h(p)}</button>`).join('')}</div>
          <div class="note">${h(t('quick_note'))}</div></div></div>
      </div>`;
    sec.dataset.loaded = '1';
    bindChart(ov.daily);
  }

  const CH = { W: 720, H: 270, l: 50, r: 12, t: 14, b: 30 };
  function niceStep(x) {
    const mag = Math.pow(10, Math.floor(Math.log10(x || 1)));
    for (const f of [1, 2, 2.5, 5, 10]) if (f * mag >= x) return f * mag;
    return 10 * mag;
  }
  function revenueChart(daily) {
    const { W, H, l, r, t: tp, b } = CH;
    const iw = W - l - r, ih = H - tp - b;
    const maxV = Math.max(1, ...daily.map((d) => Math.max(d.revenue_incl_vat, d.gross_profit_excl_vat)));
    const step = niceStep(maxV / 4), ticks = Math.max(1, Math.ceil(maxV / step)), max = step * ticks;
    const y = (v) => tp + ih - (v / max) * ih;
    const bw = iw / daily.length, barW = Math.min(30, bw * 0.56), base = tp + ih;
    let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${h(t('chart_title'))}" id="revChart">`;
    for (let i = 0; i <= ticks; i++) {
      const v = step * i, yy = y(v).toFixed(1);
      s += `<line class="grid-line" x1="${l}" x2="${W - r}" y1="${yy}" y2="${yy}"/><g class="axis"><text x="${l - 8}" y="${yy}" text-anchor="end" dominant-baseline="middle">${h(fmtCompact(v))}</text></g>`;
    }
    s += `<rect id="revHover" x="0" y="${tp}" width="${bw}" height="${ih}" fill="#0F172A" opacity="0.045" rx="6" visibility="hidden"/>`;
    daily.forEach((d, i) => {
      const x = l + bw * i + (bw - barW) / 2, yy = y(d.revenue_incl_vat), hgt = base - yy, rr = Math.min(4, hgt);
      s += `<path fill="#5EB8AE" d="M${x.toFixed(1)},${base} V${(yy + rr).toFixed(1)} Q${x.toFixed(1)},${yy.toFixed(1)} ${(x + rr).toFixed(1)},${yy.toFixed(1)} H${(x + barW - rr).toFixed(1)} Q${(x + barW).toFixed(1)},${yy.toFixed(1)} ${(x + barW).toFixed(1)},${(yy + rr).toFixed(1)} V${base} Z"/>`;
      const showLbl = daily.length <= 14 || i % 2 === 0;
      if (showLbl) s += `<g class="axis"><text x="${(l + bw * i + bw / 2).toFixed(1)}" y="${H - 10}" text-anchor="middle">${h(fmtDate(d.date))}</text></g>`;
    });
    s += `<line x1="${l}" x2="${W - r}" y1="${base}" y2="${base}" stroke="#CBD5E1"/>`;
    const pts = daily.map((d, i) => [l + bw * i + bw / 2, y(d.gross_profit_excl_vat)]);
    let path = pts.length ? `M${pts[0][0].toFixed(1)},${pts[0][1].toFixed(1)}` : '';
    for (let i = 0; i < pts.length - 1; i++) {
      const p0 = pts[i - 1] || pts[i], p1 = pts[i], p2 = pts[i + 1], p3 = pts[i + 2] || p2;
      const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6], c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
      path += ` C${c1[0].toFixed(1)},${c1[1].toFixed(1)} ${c2[0].toFixed(1)},${c2[1].toFixed(1)} ${p2[0].toFixed(1)},${p2[1].toFixed(1)}`;
    }
    s += `<path d="${path}" fill="none" stroke="#3730A3" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`;
    pts.forEach((p) => { s += `<circle cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="3.5" fill="#3730A3" stroke="#fff" stroke-width="2"/>`; });
    daily.forEach((d, i) => { s += `<rect class="hit" data-i="${i}" x="${(l + bw * i).toFixed(1)}" y="${tp}" width="${bw.toFixed(1)}" height="${ih}" fill="transparent"/>`; });
    return s + '</svg>';
  }
  function bindChart(daily) {
    const svg = $('revChart'), tip = $('revTip'), wrap = $('revChartWrap'), hov = $('revHover');
    if (!svg) return;
    const bw = (CH.W - CH.l - CH.r) / daily.length;
    svg.addEventListener('mousemove', (e) => {
      const hit = e.target.closest && e.target.closest('.hit');
      if (!hit) return;
      const i = +hit.dataset.i, d = daily[i];
      hov.setAttribute('x', (CH.l + bw * i).toFixed(1)); hov.setAttribute('visibility', 'visible');
      tip.innerHTML = `<div class="tt-date">${h(d.weekday || '')} ${h(fmtDateFull(d.date))}</div>
        <div class="tt-row"><span>${h(t('lg_revenue'))}</span><b>${h(fmtVND(d.revenue_incl_vat))}</b></div>
        <div class="tt-row"><span>${h(t('lg_gp'))}</span><b>${h(fmtVND(d.gross_profit_excl_vat))}</b></div>
        <div class="tt-row"><span>${h(t('tt_margin'))}</span><b>${h(fmtPct(d.gross_margin_pct, 1))}</b></div>
        <div class="tt-row"><span>${h(t('tt_orders'))}</span><b>${h(fmtNum(d.orders))}</b></div>`;
      const sr = svg.getBoundingClientRect(), wr = wrap.getBoundingClientRect();
      const cx = sr.left - wr.left + ((CH.l + bw * i + bw / 2) / CH.W) * sr.width;
      tip.classList.add('show');
      const tw = tip.offsetWidth;
      tip.style.left = Math.max(4, cx + 14 + tw > wr.width ? cx - tw - 14 : cx + 14) + 'px';
      tip.style.top = '18px';
    });
    svg.addEventListener('mouseleave', () => { tip.classList.remove('show'); hov.setAttribute('visibility', 'hidden'); });
  }

  // ======================================================================== SALES
  async function renderSales() {
    const sec = $('view-sales'), S = state.sales;
    if (!sec.dataset.loaded) sec.innerHTML = skeleton(4);
    const [sales, shifts] = await Promise.all([api(`/api/sales?days=${S.days}`), api(`/api/shifts?days=${S.days}`)]);
    const d = sales.data;
    const pills = [7, 14, 21].map((n) => `<button type="button" class="${S.days === n ? 'on' : ''}" data-action="days" data-days="${n}">${n}d</button>`).join('');
    const kpis = [
      kpiCard({ label: t('s_revenue'), value: fmtVND(d.revenue_incl_vat), tone: 'teal', sub: `<span class="num">${h(fmtVND(d.revenue_excl_vat))}</span> ${h(t('k_excl_vat'))} · VAT <span class="num">${h(fmtVND(d.vat_total))}</span>` }),
      kpiCard({ label: t('s_gp'), value: fmtVND(d.gross_profit_excl_vat), tone: 'good', sub: `${h(t('s_margin_line', { m: fmtPct(d.gross_margin_pct) }))} · <span class="muted">${h(t('k_margin_basis'))}</span>` }),
      kpiCard({ label: t('s_orders'), value: fmtNum(d.order_count), tone: 'info', sub: `${h(t('s_avg_basket'))} <span class="num">${h(fmtVND(d.avg_basket_incl_vat))}</span> · ${h(t('s_units', { n: fmtNum(d.units_sold) }))}` }),
      kpiCard({ label: t('s_weekend'), value: fmtPctS(d.weekend_lift_pct), tone: 'neutral', sub: h(t('s_weekend_sub', { a: fmtVND(d.weekend_avg_revenue_incl_vat), b: fmtVND(d.weekday_avg_revenue_incl_vat) })) }),
    ].join('');
    const VAT_COL = ['#99D5CE', '#2E9C90', '#0F766E'];
    const vb = d.vat_breakdown;
    const vatBar = vb.map((v, i) => `<div style="width:${Math.max(0.5, v.share_of_revenue_pct)}%;background:${VAT_COL[i % 3]}" title="${h(v.vat_rate)}%: ${h(fmtPct(v.share_of_revenue_pct, 1))}"></div>`).join('');
    const vatRows = vb.map((v, i) => `<tr><td><span class="sw" style="background:${VAT_COL[i % 3]}"></span>${h(v.vat_rate)}%</td><td class="n">${h(fmtVND(v.revenue_excl_vat))}</td><td class="n">${h(fmtVND(v.vat_amount))}</td><td class="n">${h(fmtVND(v.revenue_incl_vat))}</td><td class="n">${h(fmtPct(v.share_of_revenue_pct, 1))}</td></tr>`).join('');
    const pm = d.payment_mix || {};
    const pmTotal = ((pm.cash || {}).amount_incl_vat || 0) + ((pm.transfer || {}).amount_incl_vat || 0) || 1;
    const pmRow = (key, label) => pm[key] ? `<tr><td>${h(label)}</td><td class="n">${h(fmtNum(pm[key].orders))}</td><td class="n">${h(fmtVND(pm[key].amount_incl_vat))}</td><td class="n">${h(fmtPct(pm[key].amount_incl_vat / pmTotal * 100, 1))}</td></tr>` : '';

    sec.innerHTML = `
      <div class="toolbar"><div class="pills" role="tablist" aria-label="Period">${pills}</div>
        <span class="chip"><time>${h(fmtRange(d.period.date_from, d.period.date_to))}</time></span></div>
      <div class="grid kpi-row-4">${kpis}</div>
      <div class="grid split-main mt16">
        <div class="card" id="skuCard"></div>
        <div class="card"><div class="card-head"><div><h2>${h(t('vat_title'))}</h2><div class="sub">${h(t('vat_sub'))}</div></div></div>
          <div class="card-body"><div class="stackbar">${vatBar}</div>
          <div class="table-wrap"><table class="data compact"><thead><tr><th>${h(t('th_rate'))}</th><th class="n">${h(t('th_excl'))}</th><th class="n">${h(t('th_vat'))}</th><th class="n">${h(t('th_incl'))}</th><th class="n">${h(t('th_share'))}</th></tr></thead><tbody>${vatRows}</tbody></table></div>
          <h3 style="font-size:13px;margin:18px 0 6px">${h(t('pay_mix'))}</h3>
          <div class="table-wrap"><table class="data compact"><thead><tr><th></th><th class="n">${h(t('th_orders'))}</th><th class="n">${h(t('th_incl'))}</th><th class="n">${h(t('th_share'))}</th></tr></thead>
          <tbody>${pmRow('cash', t('pay_cash'))}${pmRow('transfer', t('pay_transfer'))}</tbody></table></div></div></div>
      </div>
      <div class="card mt16" id="shiftCard"></div>`;
    sec.dataset.loaded = '1';
    state.salesData = d; state.shiftData = shifts.data;
    renderSkuCard(); renderShiftCard();
  }
  function renderSkuCard() {
    const S = state.sales, d = state.salesData;
    const rows = (S.skuTab === 'top' ? d.top_skus : d.bottom_skus).slice().sort((a, b) => S.sortDir * ((a[S.sortKey] || 0) - (b[S.sortKey] || 0)));
    const th = (key, label) => `<th class="n sortable${S.sortKey === key ? ' sorted' : ''}" data-action="sort" data-sort="${key}" aria-sort="${S.sortKey === key ? (S.sortDir < 0 ? 'descending' : 'ascending') : 'none'}">${h(label)} ${S.sortKey === key ? (S.sortDir < 0 ? '↓' : '↑') : ''}</th>`;
    $('skuCard').innerHTML = `<div class="card-head"><div><h2>${h(t('sku_title'))}</h2><div class="sub">${h(t('sku_sub'))}</div></div>
      <div class="pills"><button type="button" class="${S.skuTab === 'top' ? 'on' : ''}" data-action="sku-tab" data-tab="top">${h(t('tab_top'))}</button><button type="button" class="${S.skuTab === 'bottom' ? 'on' : ''}" data-action="sku-tab" data-tab="bottom">${h(t('tab_bottom'))}</button></div></div>
      <div class="table-wrap"><table class="data"><thead><tr><th>${h(t('th_product'))}</th><th>${h(t('th_category'))}</th><th class="n">VAT</th>
        ${th('units', t('th_qty'))}${th('revenue_incl_vat', t('th_revenue'))}${th('gross_profit_excl_vat', t('th_gp'))}${th('gross_margin_pct', t('th_margin'))}</tr></thead>
      <tbody>${rows.map((r) => `<tr><td><div class="cell-main">${h(r.product_name)}</div><div class="cell-sub mono">${h(r.sku)}</div></td><td class="muted">${h(r.category)}</td><td class="n">${h(r.vat_rate)}%</td>
        <td class="n">${h(fmtNum(r.units))}</td><td class="n">${h(fmtVND(r.revenue_incl_vat))}</td><td class="n">${h(fmtVND(r.gross_profit_excl_vat))}</td><td class="n">${h(fmtPct(r.gross_margin_pct, 1))}</td></tr>`).join('')}</tbody></table></div>`;
  }
  function renderShiftCard() {
    const S = state.sales, d = state.shiftData, sm = d.summary;
    const rows = S.shiftFilter === 'variances' ? d.shifts.filter((s) => s.variance_vnd !== 0) : d.shifts;
    const body = rows.length ? rows.map((s) => {
      const cls = s.variance_vnd < 0 ? 'row-rose' : s.variance_vnd > 0 ? 'row-amber' : '';
      const vcls = s.variance_vnd < 0 ? 'neg' : s.variance_vnd > 0 ? 'warn-t' : 'muted';
      return `<tr class="${cls}"><td><div class="cell-main">${h(fmtDateFull(s.shift_date))}</div><div class="cell-sub">${h(T['shift_' + s.shift_type] ? t('shift_' + s.shift_type) : s.shift_type)} · <span class="mono">${h(s.shift_id)}</span></div></td>
        <td class="mono">${h(s.staff_masked)}</td><td class="n">${h(fmtNum(s.order_count))}</td><td class="n">${h(fmtVND(s.cash_sales_incl_vat))}</td><td class="n">${h(fmtVND(s.transfer_sales_incl_vat))}</td>
        <td class="n">${h(fmtVND(s.expected_cash_vnd))}</td><td class="n">${h(fmtVND(s.counted_cash_vnd))}</td><td class="n ${vcls}">${h(s.variance_vnd ? fmtVNDs(s.variance_vnd) : '0 ₫')}</td>
        <td class="explain">${h(s.note || '')}</td></tr>`;
    }).join('') : `<tr><td colspan="9"><div class="empty"><div class="e-title">${h(t('empty_variances'))}</div></div></td></tr>`;
    $('shiftCard').innerHTML = `<div class="card-head"><div><h2>${h(t('shift_title'))}</h2>
        <div class="sub">${h(t('shift_sub', { n: sm.shift_count, b: sm.balanced, v: sm.with_variance, net: fmtVNDs(sm.net_variance_vnd) }))}</div></div>
      <div class="pills"><button type="button" class="${S.shiftFilter === 'all' ? 'on' : ''}" data-action="shift-filter" data-filter="all">${h(t('f_all_shifts'))}</button>
        <button type="button" class="${S.shiftFilter === 'variances' ? 'on' : ''}" data-action="shift-filter" data-filter="variances">${h(t('f_variances'))} <span class="cnt">${h(sm.with_variance)}</span></button></div></div>
      <div class="table-wrap" style="max-height:560px;overflow:auto"><table class="data"><thead><tr><th>${h(t('th_shift'))}</th><th>${h(t('th_cashier'))}</th><th class="n">${h(t('th_orders'))}</th>
        <th class="n">${h(t('th_cash_sales'))}</th><th class="n">${h(t('th_transfer'))}</th><th class="n">${h(t('th_expected'))}</th><th class="n">${h(t('th_counted'))}</th><th class="n">${h(t('th_variance'))}</th><th>${h(t('th_note'))}</th></tr></thead>
      <tbody>${body}</tbody></table></div>`;
  }

  // ======================================================================== INVENTORY
  async function renderInventory() {
    const sec = $('view-inventory');
    if (!sec.dataset.loaded) sec.innerHTML = skeleton(4);
    const [inv, reo] = await Promise.all([api('/api/inventory'), api('/api/reorder')]);
    const d = inv.data, sm = d.summary;
    state.invData = d;
    if (!state.reorder || state.reorder.data !== reo.data) {
      const lines = {};
      reo.data.suppliers.forEach((s) => s.lines.forEach((l) => { lines[s.supplier_id + '|' + l.sku] = { checked: true, packs: l.order_packs }; }));
      state.reorder = { data: reo.data, lines };
    }
    const cnt = { all: d.items.length, stockout_risk: sm.stockout_risk, healthy: sm.healthy, dead_stock: sm.dead_stock };
    const kpis = [
      kpiCard({ label: t('i_total'), value: fmtNum(sm.total_skus), tone: 'info', sub: h(t('i_stock_value', { v: fmtVND(sm.total_stock_value_excl_vat) })) }),
      kpiCard({ label: t('i_stockout', { d: fmtNum(d.params.days_cover) }), value: fmtNum(sm.stockout_risk), tone: 'bad', sub: h(t('i_at_risk', { v: fmtVND(sm.daily_revenue_at_risk_incl_vat) })) }),
      kpiCard({ label: t('i_healthy'), value: fmtNum(sm.healthy), tone: 'good', sub: h(t('i_healthy_sub', { a: fmtNum(d.params.days_cover), b: fmtNum(d.params.dead_stock_days) })) }),
      kpiCard({ label: t('i_dead'), value: fmtVND(sm.dead_stock_capital_incl_vat), tone: 'warn', sub: h(t('i_dead_sub', { n: sm.dead_stock, d: fmtNum(d.params.dead_stock_days) })) }),
    ].join('');
    const pills = ['all', 'stockout_risk', 'healthy', 'dead_stock'].map((f) => `<button type="button" class="${state.inv.filter === f ? 'on' : ''}" data-action="inv-filter" data-filter="${f}">${h(t('f_' + f))}<span class="cnt">${h(cnt[f])}</span></button>`).join('');
    sec.innerHTML = `
      <div class="grid kpi-row-4">${kpis}</div>
      <div class="card mt16">
        <div class="card-head"><div><h2>${h(t('inv_table_title'))}</h2><div class="sub" id="invCount"></div></div>
          <div class="toolbar" style="margin:0"><div class="pills">${pills}</div>
          <input class="search" id="invSearch" type="search" placeholder="${h(t('search_ph'))}" value="${h(state.inv.q)}" aria-label="${h(t('search_ph'))}"></div></div>
        <div class="table-wrap"><table class="data"><thead><tr><th>${h(t('th_sku'))}</th><th>${h(t('th_category'))}</th><th>${h(t('th_unit'))}</th><th>${h(t('th_onhand'))}</th>
          <th class="n">${h(t('th_velocity'))}</th><th>${h(t('th_cover'))}</th><th>${h(t('th_status'))}</th><th class="n">${h(t('th_stock_value'))}</th></tr></thead><tbody id="invBody"></tbody></table></div>
      </div>
      <div class="card mt16" id="reorderCard"></div>`;
    sec.dataset.loaded = '1';
    renderInvRows(); renderReorder();
  }
  function renderInvRows() {
    const d = state.invData, F = state.inv, q = F.q.trim().toLowerCase();
    const rows = d.items.filter((i) => (F.filter === 'all' || i.status === F.filter) &&
      (!q || [i.sku, i.product_name, i.short_pos_name, i.category, i.supplier_name].some((v) => v && String(v).toLowerCase().includes(q))));
    const SCALE = 20, COL = { stockout_risk: '#BE123C', healthy: '#0F766E', dead_stock: '#B45309' };
    $('invCount').textContent = t('inv_count', { n: rows.length, t: d.items.length, w: d.params.velocity_window_days });
    $('invBody').innerHTML = rows.length ? rows.map((i) => {
      const dc = i.days_cover, finite = isNum(dc) && dc < 9999;
      const pct = finite ? Math.min(100, (dc / SCALE) * 100) : 100;
      return `<tr><td><div class="cell-main">${h(i.product_name)}</div><div class="cell-sub mono">${h(i.sku)}</div></td><td class="muted">${h(i.category)}</td>
        <td><span class="unit-badge">${h(i.unit_conversion)}</span></td>
        <td><div class="tnum nowrap">${h(i.stock_breakdown)}</div><div class="cell-sub">${h(t('units_total', { n: fmtNum(i.stock_units) }))}</div></td>
        <td class="n"><div>${h(fmtNum(i.velocity_per_day))}${h(t('per_day'))}</div><div class="cell-sub">${h(t('sold_14d', { n: fmtNum(i.units_sold_14d) }))}</div></td>
        <td><div class="meter"><div class="meter-track"><div class="meter-fill" style="width:${pct.toFixed(1)}%;background:${COL[i.status] || '#64748B'}"></div></div><span class="meter-val">${finite ? h(fmtNum(dc)) + 'd' : '∞'}</span></div></td>
        <td>${badge(i.status)}</td><td class="n">${h(fmtVND(i.stock_value_incl_vat))}</td></tr>`;
    }).join('') : `<tr><td colspan="8"><div class="empty"><div class="e-title">${h(t('empty_search'))}</div></div></td></tr>`;
  }
  function lineCalc(l, st) {
    const packs = st.checked ? Math.max(0, Math.floor(+st.packs || 0)) : 0;
    const excl = packs * l.pack_price_excl_vat, vat = Math.round(excl * l.vat_rate / 100);
    return { packs, excl, vat, incl: excl + vat };
  }
  function renderReorder() {
    const R = state.reorder, d = R.data;
    const groups = d.suppliers.map((s) => {
      const warn = s.warning || (s.supplier_risk_status && s.supplier_risk_status !== 'ACTIVE' && s.supplier_risk_status !== 'OK');
      const rows = s.lines.map((l) => {
        const key = s.supplier_id + '|' + l.sku, st = R.lines[key];
        return `<tr data-key="${h(key)}" class="${st.checked ? '' : 'unchecked'}">
          <td><input type="checkbox" data-action="ro-check" data-key="${h(key)}" ${st.checked ? 'checked' : ''} aria-label="${h(t('th_approve'))} ${h(l.sku)}"></td>
          <td><div class="cell-main">${h(l.product_name)}</div><div class="cell-sub"><span class="mono">${h(l.sku)}</span> · <span class="unit-badge">${h(l.unit_conversion)}</span></div></td>
          <td>${badge(l.status)}</td><td class="n">${h(fmtNum(l.days_cover_now))}d</td>
          <td class="n"><input class="qty-input" type="number" min="0" max="999" step="1" inputmode="numeric" data-key="${h(key)}" value="${h(st.packs)}" aria-label="${h(t('th_packs'))} ${h(l.sku)}"> <span class="cell-sub">${h(l.purchase_unit)}</span><div class="cell-sub" title="${h(l.rounding_note)}">${h(l.rounding_note)}</div></td>
          <td class="n">${h(fmtVND(l.pack_price_excl_vat))}<div class="cell-sub">VAT ${h(l.vat_rate)}%</div></td>
          <td class="n" data-cell="excl">—</td><td class="n" data-cell="incl">—</td><td class="n">${h(fmtNum(l.days_cover_after))}d</td></tr>`;
      }).join('');
      return `<div class="supplier-group" data-supplier="${h(s.supplier_id)}"><div class="supplier-head"><div><div class="s-name">${h(s.supplier_name)}</div>
          <div class="s-meta"><span class="mono">${h(s.supplier_id)}</span> · ${h(t('tax_code'))} <span class="mono">${h(s.seller_tax_code)}</span> · ${h(t('lead_time', { d: s.lead_time_days }))}</div></div>
          <div style="display:flex;gap:8px;align-items:center">${warn ? badge(s.supplier_risk_status, 'b-crit') : ''}<span class="num cell-main" data-cell="sup-total">—</span></div></div>
        ${s.warning ? `<div class="banner rose" style="margin:10px 14px 0">${ICON.alert}<span>${h(s.warning)}</span></div>` : ''}
        <div class="table-wrap"><table class="data"><thead><tr><th></th><th>${h(t('th_product'))}</th><th>${h(t('th_status'))}</th><th class="n">${h(t('th_now'))}</th><th class="n">${h(t('th_packs'))}</th>
          <th class="n">${h(t('th_pack_price'))}</th><th class="n">${h(t('tot_excl'))}</th><th class="n">${h(t('tot_incl'))}</th><th class="n">${h(t('th_after'))}</th></tr></thead><tbody>${rows}</tbody></table></div></div>`;
    }).join('');
    $('reorderCard').innerHTML = `<div class="card-head"><div><h2>${h(t('reorder_title'))}</h2><div class="sub">${h(t('reorder_sub', { d: fmtNum(d.target_days_cover) }))} · ${h(d.as_of)}</div></div>
        <div class="toolbar" style="margin:0"><button class="btn btn-sm" type="button" data-action="ro-all">${h(t('select_all'))}</button><button class="btn btn-sm" type="button" data-action="ro-none">${h(t('select_none'))}</button>
        <button class="btn btn-sm btn-primary" type="button" data-action="ro-csv">${ICON.download}${h(t('export_csv'))}</button></div></div>
      <div class="card-body"><div class="banner amber">${ICON.alert}<div><strong>${h(t('draft_banner'))}</strong><div style="font-size:12.5px;margin-top:2px">${h(d.approval_note)}</div></div></div>
        ${groups}
        <div class="totals-bar"><div class="muted" id="roSel"></div><div><span>${h(t('tot_excl'))}</span><b id="roExcl">—</b></div><div><span>${h(t('tot_vat'))}</span><b id="roVat">—</b></div><div class="grand"><span>${h(t('tot_incl'))}</span><b id="roIncl">—</b></div></div>
        <div class="note mono" style="font-family:var(--mono)">${h(d.method)}</div></div>`;
    updateReorderTotals();
  }
  function updateReorderTotals() {
    const R = state.reorder; if (!R || !$('reorderCard')) return;
    let ex = 0, vt = 0, inc = 0, sel = 0, all = 0;
    R.data.suppliers.forEach((s) => {
      let sInc = 0;
      s.lines.forEach((l) => {
        const key = s.supplier_id + '|' + l.sku, st = R.lines[key], c = lineCalc(l, st);
        all++; if (st.checked && c.packs > 0) sel++;
        ex += c.excl; vt += c.vat; inc += c.incl; sInc += c.incl;
        const tr = document.querySelector(`#reorderCard tr[data-key="${CSS.escape(key)}"]`);
        if (tr) {
          tr.classList.toggle('unchecked', !st.checked);
          tr.querySelector('[data-cell="excl"]').textContent = fmtVND(c.excl);
          tr.querySelector('[data-cell="incl"]').textContent = fmtVND(c.incl);
        }
      });
      const g = document.querySelector(`#reorderCard .supplier-group[data-supplier="${CSS.escape(s.supplier_id)}"] [data-cell="sup-total"]`);
      if (g) g.textContent = fmtVND(sInc);
    });
    $('roExcl').textContent = fmtVND(ex); $('roVat').textContent = fmtVND(vt); $('roIncl').textContent = fmtVND(inc);
    $('roSel').textContent = t('lines_selected', { n: sel, t: all });
  }
  function exportReorderCsv() {
    const R = state.reorder, d = R.data;
    const cols = (d.csv_columns && d.csv_columns.length) ? d.csv_columns : ['supplier_id', 'supplier_name', 'sku', 'product_name', 'order_packs', 'purchase_unit', 'order_units', 'pack_price_excl_vat', 'vat_rate', 'line_total_excl_vat', 'line_vat', 'line_total_incl_vat'];
    const esc = (v) => { const s = v === null || v === undefined ? '' : String(v); return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; };
    const out = [cols.map(esc).join(',')];
    d.suppliers.forEach((s) => s.lines.forEach((l) => {
      const st = R.lines[s.supplier_id + '|' + l.sku], c = lineCalc(l, st);
      if (!st.checked || c.packs <= 0) return;
      const over = { order_packs: c.packs, order_units: c.packs * l.units_per_purchase_unit, line_total_excl_vat: c.excl, line_vat: c.vat, line_total_incl_vat: c.incl, status: 'DRAFT' };
      out.push(cols.map((k) => esc(k in over ? over[k] : (l[k] !== undefined ? l[k] : (s[k] !== undefined ? s[k] : d[k])))).join(','));
    }));
    if (out.length === 1) { toast(t('csv_empty'), 'err'); return; }
    const blob = new Blob(['\uFEFF' + out.join('\r\n') + '\r\n'], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `zmart_reorder_DRAFT_${d.as_of || 'poc'}.csv`;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1500);
    toast(t('csv_done'));
  }

  // ======================================================================== INVOICES
  const INV_FILTERS = [
    ['all', null, ''], ['matched', 'MATCHED', 'ok'], ['price_spike', 'PRICE_SPIKE', 'crit'], ['qty_mismatch', 'QTY_MISMATCH', 'crit'],
    ['missing_xml', 'MISSING_XML', 'crit'], ['unit_warning', 'UNIT_MISMATCH_WARNING', 'warn'], ['tax_risk', 'TAX_RISK', 'warn'],
  ];
  function rowExposure(r) {
    if (r.exposure_incl_vat) return { v: r.exposure_incl_vat, label: t('exp_over'), cls: 'neg' };
    if (r.unclaimable_input_vat_vnd) return { v: r.unclaimable_input_vat_vnd, label: t('exp_vat'), cls: 'neg' };
    if ((r.flags || [r.status]).includes('TAX_RISK')) return { v: r.xml_total_vat, label: t('exp_vat'), cls: 'warn-t' };
    return null;
  }
  async function renderInvoices() {
    const sec = $('view-invoices');
    if (!sec.dataset.loaded) sec.innerHTML = skeleton(5);
    const inv = await api('/api/invoices');
    const d = inv.data, sm = d.summary, out = d.output_einvoices;
    state.invoiceRows = Object.fromEntries(d.rows.map((r) => [r.po_id, r]));
    const tiles = INV_FILTERS.map(([key, , tone]) => {
      const n = key === 'all' ? sm.po_count : (sm[key] || 0);
      return `<button type="button" class="tile ${tone}${state.invoices.filter === key ? ' on' : ''}" data-action="inv-tile" data-filter="${key}" aria-pressed="${state.invoices.filter === key}">
        <div class="t-label">${h(t('tile_' + key))}</div><div class="t-val">${h(n)}</div></button>`;
    }).join('');
    const vatRisk = (sm.unclaimable_input_vat_vnd || 0) + (sm.tax_risk_input_vat_vnd || 0);
    const cnt = out.counts || {};
    const outRows = (out.flagged || []).map((e) => `<tr class="${e.status === 'REJECTED' ? 'row-rose' : 'row-amber'}"><td><div class="cell-main mono">${h(e.einvoice_id)}</div><div class="cell-sub mono">${h(e.order_id)} · ${h(e.staff_masked)}</div></td>
      <td class="tnum">${h(fmtDateFull(e.issue_date))}</td><td>${badge(e.status)}</td><td class="explain"><div>${h(e.error_reason)}</div><div class="cell-sub">${h(e.recommended_action)}</div></td><td class="n">${h(fmtVND(e.total_incl_vat))}</td></tr>`).join('');
    sec.innerHTML = `
      <div class="tiles">${tiles}</div>
      <div class="card">
        <div class="card-head"><div><h2>${h(t('rec_title'))}</h2><div class="sub">${h(t('rec_sub', { n: sm.po_count, x: sm.xml_count, o: fmtVND(sm.overcharge_incl_vat), v: fmtVND(vatRisk) }))}</div></div></div>
        <div class="table-wrap"><table class="data"><thead><tr><th>${h(t('th_po'))}</th><th>${h(t('th_invoice'))}</th><th>${h(t('th_supplier'))}</th><th>${h(t('th_date'))}</th><th>${h(t('th_status'))}</th>
          <th class="n">${h(t('th_exposure'))}</th><th>${h(t('th_explain'))}</th><th></th></tr></thead><tbody id="recBody"></tbody></table></div>
      </div>
      <div class="card mt16">
        <div class="card-head"><div><h2>${h(t('out_title'))}</h2><div class="sub">${h(t('out_sub', { s: out.symbol, n: fmtNum(out.total) }))}</div></div>
          <div class="toolbar" style="margin:0">
            <span class="badge b-ok">${h(t('st_ACCEPTED'))} <span class="tnum">${h(fmtNum((cnt.ACCEPTED || {}).count || 0))}</span></span>
            <span class="badge b-crit">${h(t('st_REJECTED'))} <span class="tnum">${h(fmtNum((cnt.REJECTED || {}).count || 0))}</span></span>
            <span class="badge b-warn">${h(t('st_PENDING'))} <span class="tnum">${h(fmtNum((cnt.PENDING || {}).count || 0))}</span></span>
            <span class="badge b-teal plain">${h(t('acceptance'))} <span class="tnum">${h(fmtPct(out.accepted_rate_pct))}</span></span></div></div>
        <div class="table-wrap"><table class="data"><thead><tr><th>${h(t('th_einv'))}</th><th>${h(t('th_date'))}</th><th>${h(t('th_status'))}</th><th>${h(t('th_error'))}</th><th class="n">${h(t('th_amount'))}</th></tr></thead>
          <tbody>${outRows}</tbody></table></div>
      </div>`;
    sec.dataset.loaded = '1';
    state.invoiceList = d.rows;
    renderRecRows();
  }
  function renderRecRows() {
    const f = INV_FILTERS.find((x) => x[0] === state.invoices.filter) || INV_FILTERS[0];
    const rows = state.invoiceList.filter((r) => !f[1] || r.status === f[1]);
    $('recBody').innerHTML = rows.length ? rows.map((r) => {
      const ex = rowExposure(r);
      return `<tr><td class="mono cell-main">${h(r.po_id)}</td><td>${r.invoice_id ? `<div class="mono">${h(r.invoice_id)}</div><div class="cell-sub mono">${h(r.einvoice_ref)}</div>` : '<span class="muted">—</span>'}</td>
        <td><div class="cell-main" style="max-width:240px">${h(r.supplier_name)}</div><div class="cell-sub mono">${h(r.seller_tax_code)}</div></td>
        <td class="tnum">${h(fmtDateFull(r.invoice_date || r.received_date))}</td><td>${badge(r.status)}</td>
        <td class="n">${ex ? `<div class="${ex.cls}">${h(fmtVND(ex.v))}</div><div class="cell-sub">${h(ex.label)}</div>` : '<span class="muted">0 ₫</span>'}</td>
        <td class="explain">${h(r.explanation)}</td>
        <td><button class="btn btn-sm" type="button" data-action="inspect" data-id="${h(r.po_id)}">${h(t('inspect'))}</button></td></tr>`;
    }).join('') : `<tr><td colspan="8"><div class="empty"><div class="e-title">${h(t('empty_filter'))}</div></div></td></tr>`;
    document.querySelectorAll('#view-invoices .tile').forEach((b) => { const on = b.dataset.filter === state.invoices.filter; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); });
  }

  // ---------------------------------------------------------------- drawer
  const drawerIsOpen = () => $('drawer').classList.contains('open');
  async function openDrawer(id, tab) {
    const D = state.drawer;
    D.tab = ['compare', 'xml', 'json'].includes(tab) ? tab : 'compare';
    $('drawerOverlay').classList.add('show');
    const dr = $('drawer');
    dr.classList.add('open'); dr.setAttribute('aria-hidden', 'false');
    if (D.id !== id || !D.data) {
      D.id = id; D.data = null;
      $('drawerHead').innerHTML = `<div class="drawer-title"><h2 id="drawerTitle">${h(id)}</h2><button class="icon-btn" type="button" data-action="close-drawer" aria-label="${h(t('close'))}">${ICON.close}</button></div>`;
      $('drawerTabs').innerHTML = '';
      $('drawerBody').innerHTML = `<div class="loading">${h(t('loading'))}</div>`;
      try {
        const r = await api('/api/invoices/' + encodeURIComponent(id));
        if (D.id !== id) return;
        D.data = r.data; D.pii = r.pii_scrubbed === true;
      } catch (e) {
        $('drawerBody').innerHTML = `<div class="err-box">${h(t('load_error', { m: e.message }))}</div>`;
        throw e;
      }
    }
    renderDrawer();
    const btn = dr.querySelector('[data-action="close-drawer"]');
    if (btn && !dr.contains(document.activeElement)) btn.focus({ preventScroll: true });
  }
  function closeDrawer(updateHash) {
    $('drawerOverlay').classList.remove('show');
    const dr = $('drawer'); dr.classList.remove('open'); dr.setAttribute('aria-hidden', 'true');
    if (updateHash !== false && state.view === 'invoices') {
      const { params } = parseHash(); params.delete('open'); params.delete('tab');
      const qs = params.toString();
      history.replaceState(null, '', '#invoices' + (qs ? '?' + qs : ''));
    }
  }
  function renderDrawer() {
    const d = state.drawer.data, tab = state.drawer.tab;
    if (!d) return;
    const row = (state.invoiceRows || {})[d.po_id] || {};
    const risk = (d.xml && d.xml.risk_status) || row.risk_status;
    const ex = d.exposure || {};
    let banner;
    if (ex.exposure_incl_vat) banner = `<div class="banner rose mt16">${ICON.alert}<div><strong>${h(t('exposure_banner', { v: fmtVND(ex.exposure_incl_vat), e: fmtVND(ex.exposure_excl_vat), t: fmtVND(ex.exposure_vat) }))}</strong><div>${h(d.explanation)}</div></div></div>`;
    else if (ex.unclaimable_input_vat_vnd) banner = `<div class="banner rose mt16">${ICON.alert}<div><strong>${h(t('unclaim_banner', { v: fmtVND(ex.unclaimable_input_vat_vnd) }))}</strong><div>${h(d.explanation)}</div></div></div>`;
    else banner = `<div class="banner ${d.severity === 'warning' ? 'amber' : d.severity === 'critical' ? 'rose' : 'teal'} mt16">${d.severity === 'ok' ? '' : ICON.alert}<div>${h(d.explanation)}</div></div>`;
    $('drawerHead').innerHTML = `<div class="drawer-title"><h2 id="drawerTitle"><span class="mono">${h(d.po_id)}</span><span class="arrow">↔</span><span class="mono">${h(d.invoice_id || '—')}</span></h2>
        <button class="icon-btn" type="button" data-action="close-drawer" aria-label="${h(t('close'))}">${ICON.close}</button></div>
      <div class="drawer-meta"><span><b>${h(d.po.supplier_name)}</b></span><span>${h(t('tax_code'))} <b class="mono">${h(d.po.supplier_tax_code)}</b></span>
        <span>${h(t('received'))} <b class="tnum">${h(fmtDateFull(d.po.received_date))}</b></span>
        <span>${h(t('risk'))} ${risk ? badge(risk) : '<span class="muted">—</span>'}</span><span>${h(t('recon'))} ${badge(d.status)}</span></div>${banner}`;
    $('drawerTabs').innerHTML = ['compare', 'xml', 'json'].map((k) => `<button type="button" role="tab" aria-selected="${tab === k}" class="${tab === k ? 'on' : ''}" data-action="drawer-tab" data-tab="${k}">${h(t('tab_' + k))}</button>`).join('');
    const body = $('drawerBody');
    if (tab === 'compare') {
      const lc = d.line_comparisons || [];
      const rows = lc.map((c) => {
        const flagged = (c.flags || []).some((f) => f !== 'MATCHED');
        const xmlSide = c.xml_qty === null || c.xml_qty === undefined ? '<span class="muted">—</span>'
          : `<div class="tnum">${h(fmtNum(c.xml_qty))} ${h(c.xml_unit_label)} × ${h(c.xml_units_per_label)} = <b>${h(fmtNum(c.xml_base_units))}</b></div><div class="cell-sub" title="${h(c.xml_item_name)}">${h(c.xml_sku_hint || '')}</div>`;
        return `<tr class="${flagged ? ((c.flags || []).some((f) => /SPIKE|QTY|MISSING/.test(f)) ? 'row-rose' : 'row-amber') : ''}">
          <td><div class="cell-main">${h(c.product_name)}</div><div class="cell-sub mono">${h(c.sku)}</div></td>
          <td><div class="tnum">${h(fmtNum(c.po_qty_received))} ${h(c.po_unit_label)}${c.po_units_per_label ? ' × ' + h(c.po_units_per_label) : ''} = <b>${h(fmtNum(c.po_base_units))}</b></div><div class="cell-sub">${h(fmtVND(c.po_unit_price_excl_vat))} / ${h(c.po_unit_label)}</div></td>
          <td>${xmlSide}${isNum(c.xml_unit_price_excl_vat) ? `<div class="cell-sub">${h(fmtVND(c.xml_unit_price_excl_vat))} / ${h(c.xml_unit_label)}</div>` : ''}</td>
          <td class="n">${isNum(c.price_delta_pct) ? `<span class="${c.price_delta_pct > 0 ? 'neg' : 'muted'}">${h(fmtPctS(c.price_delta_pct))}</span>` : '—'}${isNum(c.qty_delta_base_units) && c.qty_delta_base_units ? `<div class="cell-sub neg">${h(c.qty_delta_base_units > 0 ? '+' : '')}${h(fmtNum(c.qty_delta_base_units))} units</div>` : ''}</td>
          <td class="n">${isNum(c.delta_incl_vat) ? `<span class="${c.delta_incl_vat ? 'neg' : 'muted'}">${h(fmtVNDs(c.delta_incl_vat))}</span>` : '—'}</td>
          <td>${(c.flags || []).map((f) => badge(f)).join(' ')}${c.naive_match === false && c.normalized_match ? `<div class="cell-sub">✗ ${h(t('naive'))} · ✓ ${h(t('normalized'))}</div>` : ''}</td></tr>`;
      }).join('');
      const flaggedLines = lc.filter((c) => (c.flags || []).some((f) => f !== 'MATCHED'));
      const explain = (flaggedLines.length ? flaggedLines : lc.slice(0, 1)).map((c) => `<div class="line-name">${h(c.product_name)} <span class="mono muted">${h(c.sku)}</span></div><ol>${(c.math_steps || []).map((s) => `<li>${h(s)}</li>`).join('')}</ol>`).join('');
      body.innerHTML = `<div class="table-wrap" style="border:1px solid var(--line);border-radius:10px"><table class="data"><thead><tr><th>${h(t('th_item'))}</th><th>${h(t('th_po_side'))}</th><th>${h(t('th_xml_side'))}</th>
          <th class="n">${h(t('th_price_delta'))}</th><th class="n">${h(t('th_delta'))}</th><th>${h(t('th_status'))}</th></tr></thead><tbody>${rows}</tbody></table></div>
        <div class="explainer"><h4>${h(t('explainer_title'))}</h4>${explain}</div>`;
    } else if (tab === 'xml') {
      body.innerHTML = d.raw_xml
        ? `<div class="code-bar"><span class="mono muted">${h((d.xml && d.xml.xml_filename) || '')}</span><button class="btn btn-sm" type="button" data-action="copy" data-copy-src="rawXml">${h(t('copy'))}</button></div><pre class="code" id="rawXml">${hlXml(d.raw_xml)}</pre>`
        : `<div class="empty">${ICON.doc}<div class="e-title">${h(t('no_xml_title'))}</div><div class="e-sub">${h(d.explanation)}</div></div>`;
    } else {
      body.innerHTML = d.parsed_json_preview
        ? `<div class="code-bar"><span class="badge b-ok">pii_scrubbed: ${h(String(!!state.drawer.pii))}</span><button class="btn btn-sm" type="button" data-action="copy" data-copy-src="jsonPrev">${h(t('copy'))}</button></div><pre class="code" id="jsonPrev">${hlJson(d.parsed_json_preview)}</pre>`
        : `<div class="empty">${ICON.doc}<div class="e-title">${h(t('no_json_title'))}</div><div class="e-sub">${h(d.explanation)}</div></div>`;
    }
  }

  // ======================================================================== CHAT
  async function renderChat() {
    const sec = $('view-chat');
    if (!sec.dataset.loaded) sec.innerHTML = skeleton(2);
    const integ = await api('/api/integration');
    const d = integ.data, prompts = integ.demo_prompts[state.lang] || [];
    const tools = (d.mcp && d.mcp.tools) || [];
    const toolHtml = tools.map((tl) => {
      const props = Object.keys((tl.input_schema && tl.input_schema.properties) || {});
      return `<li><div class="tool">${h(tl.tool_name)}</div><div class="desc">${h(tl.description)}</div>${props.length ? `<div class="params">${props.map((p) => `<code>${h(p)}</code>`).join('')}</div>` : ''}</li>`;
    }).join('');
    sec.innerHTML = `<div class="grid split-chat">
      <div class="card chat-card">
        <div class="card-head" style="border-bottom:1px solid var(--line-soft)"><div><h2>${h(t('chat_head'))}</h2><div class="sub">${h(d.llm.note)}</div></div></div>
        <div style="padding:12px 20px 0"><div class="trace-label" style="margin-top:0">${h(t('demo_prompts'))}</div><div class="chips">${prompts.map((p) => `<button type="button" class="prompt-chip" data-action="chat-send" data-prompt="${h(p)}">${h(p)}</button>`).join('')}</div></div>
        <div class="chat-stream" id="chatStream" aria-live="polite"></div>
        <form class="composer" data-form="chat"><input id="chatInput" type="text" maxlength="500" autocomplete="off" placeholder="${h(t('composer_ph'))}" aria-label="${h(t('composer_ph'))}">
          <button class="btn btn-primary" type="submit">${h(t('send'))}</button></form>
      </div>
      <div class="stack">
        <div class="card"><div class="card-head"><div><h2>${h(t('tools_title'))}</h2><div class="sub">${h(t('tools_sub', { n: tools.length, t: d.mcp.transport }))}</div></div></div>
          <ul class="tool-list">${toolHtml}</ul></div>
        <div class="card card-pad"><h3 style="margin:0 0 10px;font-size:14.5px">${h(t('mode_title'))}</h3>
          <div class="banner teal"><div><strong>${h(t('mode_poc'))}</strong> · <span class="mono">${h(d.llm.mode)}</span><div style="font-size:12.5px;margin-top:2px">${h(t('mode_note_poc'))}</div></div></div>
          <div class="banner indigo mt16"><div><strong>${h(t('mode_live'))}</strong> · <span class="mono">${h(d.mcp.server_name)} v${h(d.mcp.server_version)}</span><div style="font-size:12.5px;margin-top:2px">${h(t('mode_note_live'))}</div></div></div>
          <dl class="kv mt16"><dt>Mode</dt><dd>${h(d.mode)}</dd><dt>KiotViet</dt><dd>${h(d.kiotviet.current)}</dd><dt>MISA meInvoice</dt><dd>${h(d.misa_meinvoice.current)}</dd><dt>PII</dt><dd>${h(d.pii.scrubbing)}</dd></dl>
          <button class="btn btn-sm mt16" type="button" data-action="open-modal">${h(t('mcp_setup'))}</button></div>
      </div></div>`;
    sec.dataset.loaded = '1';
    renderMessages();
  }
  function renderProse(text) {
    const lines = String(text || '').split(/\n+/).filter((l) => l.trim());
    let html = '', inList = false;
    const inline = (s) => h(s).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    lines.forEach((l) => {
      const m = /^\s*(?:[-•*]|\d+[.)])\s+(.*)$/.exec(l);
      if (m) { if (!inList) { html += '<ul>'; inList = true; } html += `<li>${inline(m[1])}</li>`; }
      else { if (inList) { html += '</ul>'; inList = false; } html += `<p>${inline(l)}</p>`; }
    });
    return html + (inList ? '</ul>' : '');
  }
  const PO_RE = /^PO-\d{4}-\d{3}$/;
  function renderAiMessage(m, idx) {
    const r = m.data;
    if (m.error) return `<div class="msg-ai"><div class="err-box">${h(t('chat_error', { m: m.error }))}</div></div>`;
    const kpis = (r.summary_kpis || []).map((k) => `<span class="kpi-chip tone-${h(k.tone || 'neutral')}"><span>${h(k.label)}</span><b>${h(k.value)}</b></span>`).join('');
    let table = '';
    if (r.table && r.table.rows && r.table.rows.length) {
      const numeric = (v) => typeof v === 'number' || /^[-+]?[\d,.]+\s*(₫|%|d)?$/.test(String(v));
      table = `<div class="mini-table">${r.table.title ? `<div class="mt-title">${h(r.table.title)}</div>` : ''}<div class="table-wrap"><table class="data"><thead><tr>${(r.table.columns || []).map((c) => `<th>${h(c)}</th>`).join('')}</tr></thead>
        <tbody>${r.table.rows.map((row) => `<tr>${row.map((c) => {
          const s = typeof c === 'number' ? fmtNum(c) : String(c === null || c === undefined ? '' : c);
          if (PO_RE.test(s)) return `<td><button type="button" class="btn btn-sm btn-ghost mono" data-action="inspect" data-id="${h(s)}">${h(s)}</button></td>`;
          if (T['st_' + s]) return `<td>${badge(s)}</td>`;
          return `<td class="${numeric(c) ? 'n' : (/^[A-Z]{2,5}-\d{4}-\d+$/.test(s) ? 'mono' : '')}">${h(s)}</td>`;
        }).join('')}</tr>`).join('')}</tbody></table></div></div>`;
    }
    const calls = r.tool_calls || [];
    const trace = calls.length ? `<details class="trace" ${m.openTrace ? 'open' : ''} data-trace="${idx}"><summary>${h(t('trace', { n: calls.length }))} · <span class="badge b-ok">pii_scrubbed: ${h(String(r.pii_scrubbed === true))}</span></summary>
      <div class="trace-body">${calls.map((c) => `<div class="trace-call"><div class="trace-top"><span class="tool">${h(c.tool)}</span><span class="badge b-neutral plain tnum">${h(fmtNum(c.duration_ms, 1))} ms</span>
        <span class="badge ${c.ok ? 'b-ok' : 'b-crit'}">${c.ok ? 'ok' : 'error'}</span><span class="badge b-teal">pii_scrubbed: ${h(String(c.pii_scrubbed === true))}</span></div>
        <div class="trace-label">${h(t('args'))}</div><pre class="code">${hlJson(c.arguments || {})}</pre>
        <div class="trace-label">${h(t('preview'))}</div><pre class="code">${hlJson(c.result_preview === undefined ? null : c.result_preview)}</pre></div>`).join('')}</div></details>` : '';
    const follow = (r.follow_ups || []).length ? `<div class="chips follow">${r.follow_ups.map((f) => `<button type="button" class="prompt-chip" data-action="chat-send" data-prompt="${h(f)}">${h(f)}</button>`).join('')}</div>` : '';
    return `<div class="msg-ai" data-msg="${idx}"><div class="msg-ai-head"><span class="ai-avatar">${ICON.spark}</span><b>${h(t('chat_head'))}</b>
        <span class="badge b-info plain">${h(t('intent'))}: ${h(r.intent)}</span><span class="badge b-neutral plain">${h(r.mode)}</span></div>
      ${kpis ? `<div class="kpi-chips">${kpis}</div>` : ''}<div class="prose">${renderProse(r.answer)}</div>${table}${follow}${trace}</div>`;
  }
  function renderMessages() {
    const box = $('chatStream'); if (!box) return;
    const C = state.chat;
    if (!C.messages.length && !C.busy) {
      box.innerHTML = `<div class="chat-empty"><div class="e-title">${h(t('chat_empty_title'))}</div><div class="e-sub">${h(t('chat_empty_sub'))}</div></div>`;
      return;
    }
    box.innerHTML = C.messages.map((m, i) => (m.role === 'user' ? `<div class="msg-user">${h(m.text)}</div>` : renderAiMessage(m, i))).join('') +
      (C.busy ? '<div class="msg-ai" style="align-self:flex-start;padding:0"><span class="typing"><i></i><i></i><i></i></span></div>' : '');
  }
  async function sendChat(text, opts) {
    text = String(text || '').trim().slice(0, 500);
    const C = state.chat;
    if (!text || C.busy) return;
    C.messages.forEach((m) => { m.openTrace = false; });
    C.messages.push({ role: 'user', text });
    C.busy = true; renderMessages();
    let msg;
    try {
      const r = await api('/api/chat', { method: 'POST', body: JSON.stringify({ message: text, lang: state.lang }) });
      msg = { role: 'ai', data: r, openTrace: !!(opts && opts.openTrace) };
    } catch (e) {
      msg = { role: 'ai', error: e.message };
    }
    C.messages.push(msg); C.busy = false;
    renderMessages();
    const nodes = document.querySelectorAll('#chatStream .msg-user');
    const last = nodes[nodes.length - 1];
    // first exchange already sits at the top of the stream — scrolling would only tuck it under the sticky topbar
    if (last && nodes.length > 1 && state.view === 'chat') last.scrollIntoView({ block: 'start', behavior: opts && opts.openTrace ? 'auto' : 'smooth' });
    if (msg.error) throw new Error(msg.error);
  }

  // ======================================================================== MCP modal
  const modalIsOpen = () => $('mcpModal').classList.contains('open');
  async function openModal() {
    $('modalOverlay').classList.add('show');
    const m = $('mcpModal'); m.classList.add('open'); m.setAttribute('aria-hidden', 'false');
    await renderModal();
    const b = m.querySelector('[data-action="close-modal"]'); if (b) b.focus({ preventScroll: true });
  }
  function closeModal() {
    $('modalOverlay').classList.remove('show');
    const m = $('mcpModal'); m.classList.remove('open'); m.setAttribute('aria-hidden', 'true');
    const { view, params } = parseHash();
    if (params.has('mcp')) { params.delete('mcp'); const qs = params.toString(); history.replaceState(null, '', '#' + view + (qs ? '?' + qs : '')); }
  }
  async function renderModal() {
    const body = $('mcpBody');
    body.innerHTML = `<div class="loading">${h(t('loading'))}</div>`;
    const [integ, cfgText] = await Promise.all([
      api('/api/integration'),
      fetch('/static/claude_desktop_config.json').then((r) => (r.ok ? r.text() : '')).catch(() => ''),
    ]);
    const d = integ.data;
    let cfgObj = null; try { cfgObj = JSON.parse(cfgText); } catch (e) { cfgObj = null; }
    const server = cfgObj && cfgObj.mcpServers ? Object.values(cfgObj.mcpServers)[0] : null;
    const entry = server && server.args && server.args[0] ? server.args[0] : d.mcp.entrypoint;
    const cmd = `claude mcp add zmart-poc -- python ${entry}`;
    const cfgPretty = cfgObj ? JSON.stringify(cfgObj, null, 2) : JSON.stringify({ mcpServers: { [d.mcp.server_name]: { command: 'python', args: [d.mcp.entrypoint] } } }, null, 2);
    const reqs = (arr) => (arr || []).slice(0, 2).map((x) => `<div class="s-text">• ${h(x)}</div>`).join('');
    body.innerHTML = `<p style="margin:0 0 14px;color:var(--ink-2)">${h(t('mcp_intro'))}</p>
      <h3>claude_desktop_config.json</h3>
      <div class="code-bar"><span class="mono muted">${h(d.mcp.server_name)} · ${h(d.mcp.transport)}</span><button class="btn btn-sm" type="button" data-action="copy" data-copy-src="cfgSnippet">${h(t('copy'))}</button></div>
      <pre class="code" id="cfgSnippet">${hlJson(JSON.parse(cfgPretty))}</pre>
      <h3>${h(t('mcp_cli'))}</h3>
      <div class="code-bar"><span></span><button class="btn btn-sm" type="button" data-action="copy" data-copy-src="cliCmd">${h(t('copy'))}</button></div>
      <pre class="code" id="cliCmd">${h(cmd)}</pre>
      <h3>${h(t('mcp_steps'))}</h3>
      <ol class="steps">
        <li><span class="step-n">1</span><div><div class="s-title">${h(t('step1'))} ${badge(d.kiotviet.current === 'mock' ? 'MOCK' : 'LIVE', 'b-warn plain')}</div>${reqs(d.kiotviet.live_requirements)}</div></li>
        <li><span class="step-n">2</span><div><div class="s-title">${h(t('step2'))} ${badge(d.misa_meinvoice.current === 'mock' ? 'MOCK' : 'LIVE', 'b-warn plain')}</div>${reqs(d.misa_meinvoice.live_requirements)}</div></li>
        <li><span class="step-n">3</span><div><div class="s-title">${h(t('step3'))} ${badge(d.pii.scrubbing === 'active' ? 'ACTIVE' : d.pii.scrubbing, 'b-ok plain')}</div>
          <div class="s-text">• ${h(d.pii.law)}</div><div class="s-text">• ${h(d.pii.customer_ids)} · ${h(d.pii.staff_ids)}</div></div></li>
      </ol>`;
  }
  async function copyFrom(btn) {
    const src = $(btn.dataset.copySrc); if (!src) return;
    const text = src.textContent;
    try { await navigator.clipboard.writeText(text); } catch (e) {
      const ta = document.createElement('textarea'); ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select(); try { document.execCommand('copy'); } catch (e2) { /* ignore */ } ta.remove();
    }
    btn.textContent = t('copied'); btn.classList.add('copied');
    setTimeout(() => { btn.textContent = t('copy'); btn.classList.remove('copied'); }, 1600);
  }

  // ======================================================================== router
  const RENDER = { overview: renderOverview, sales: renderSales, inventory: renderInventory, invoices: renderInvoices, chat: renderChat };
  function parseHash() {
    const raw = location.hash.replace(/^#/, '');
    const qi = raw.indexOf('?');
    let name = (qi >= 0 ? raw.slice(0, qi) : raw).trim().toLowerCase();
    let query = qi >= 0 ? raw.slice(qi + 1) : '';
    if (name.includes('=')) { query = name + (query ? '&' + query : ''); name = ''; }
    const view = VIEWS.includes(name) ? name : (name === '' && state.view ? state.view : 'overview');
    return { view, params: new URLSearchParams(query) };
  }
  function viewKey(view) {
    const S = state.sales;
    return [view, state.lang, view === 'sales' ? S.days : '', view === 'inventory' ? state.inv.filter : '', view === 'invoices' ? state.invoices.filter : ''].join('|');
  }
  function applyParams(view, p) {
    const lang = p.get('lang'); if (lang === 'en' || lang === 'vi') setLang(lang, false);
    const days = +p.get('days'); if ([7, 14, 21].includes(days)) state.sales.days = days;
    const f = (p.get('filter') || '').toLowerCase();
    if (f) {
      if (view === 'sales' && ['all', 'variances'].includes(f)) state.sales.shiftFilter = f;
      if (view === 'inventory') { const m = { stockout: 'stockout_risk', dead: 'dead_stock' }[f] || f; if (['all', 'stockout_risk', 'healthy', 'dead_stock'].includes(m)) state.inv.filter = m; }
      if (view === 'invoices') { const m = { unit_mismatch_warning: 'unit_warning' }[f] || f; if (INV_FILTERS.some((x) => x[0] === m)) state.invoices.filter = m; }
    }
  }
  // Monotonic render token shared by route() and setLang(): only the newest render may flip ready=true.
  let renderToken = 0;
  async function route() {
    const seq = ++renderToken;
    setReady(false);
    const { view, params } = parseHash();
    try {
      applyParams(view, params);
      showView(view);
      const key = viewKey(view);
      if (state.renderedKey !== key) { await RENDER[view](); state.renderedKey = key; }
      if (seq !== renderToken) return;
      const open = params.get('open');
      if (view === 'invoices' && open) await openDrawer(open, params.get('tab'));
      else if (drawerIsOpen()) closeDrawer(false);
      const prompt = params.get('prompt');
      if (view === 'chat' && prompt) {
        params.delete('prompt');
        const qs = params.toString();
        history.replaceState(null, '', '#chat' + (qs ? '?' + qs : ''));
        await sendChat(prompt, { openTrace: true });
      }
      if (params.get('mcp') === '1') await openModal();
      else if (modalIsOpen()) closeModal();
      // DOM + event binding are complete at this point; set synchronously (rAF is not reliably
      // serviced by headless Chrome --dump-dom/--virtual-time-budget, which left ready=false).
      if (seq === renderToken) setReady(true);
    } catch (e) {
      reportError(e);
      const sec = $('view-' + view);
      if (sec && !sec.dataset.loaded) sec.innerHTML = `<div class="err-box">${h(t('load_error', { m: e.message }))}</div>`;
    }
  }
  function setLang(lang, rerender) {
    if (lang === state.lang) return;
    state.lang = lang; store('zmart.lang', lang);
    applyStaticI18n();
    if (rerender !== false) {
      state.renderedKey = null;
      const seq = ++renderToken;
      setReady(false);
      (async () => {
        try {
          await RENDER[state.view]();
          if (seq !== renderToken) return; // a newer route()/setLang() owns the ready flag
          state.renderedKey = viewKey(state.view);
          if (drawerIsOpen()) renderDrawer();
          if (modalIsOpen()) await renderModal();
          if (seq === renderToken) setReady(true);
        } catch (e) { reportError(e); }
      })();
    }
  }
  function go(href) { if (location.hash === href) route(); else location.hash = href; }

  // ======================================================================== events (delegated)
  document.addEventListener('click', (e) => {
    const el = e.target.closest('[data-action], [data-lang], #hamburger, #navBackdrop, #mcpBtn, #drawerOverlay, #modalOverlay');
    if (!el) return;
    if (el.id === 'hamburger') return toggleNav(!document.body.classList.contains('nav-open'));
    if (el.id === 'navBackdrop') return toggleNav(false);
    if (el.id === 'mcpBtn') return void openModal().catch(reportError);
    if (el.id === 'drawerOverlay') return closeDrawer();
    if (el.id === 'modalOverlay') return closeModal();
    if (el.dataset.lang) return setLang(el.dataset.lang);
    const a = el.dataset.action;
    switch (a) {
      case 'go': return go(el.dataset.href);
      case 'ask': return go('#chat?prompt=' + encodeURIComponent(el.dataset.prompt));
      case 'chat-send': return void sendChat(el.dataset.prompt).catch(() => { });
      case 'toggle-alerts': state.alertsAll = !state.alertsAll; return void renderOverview().catch(reportError);
      case 'days': state.sales.days = +el.dataset.days; return void renderSales().then(() => { state.renderedKey = viewKey('sales'); }).catch(reportError);
      case 'sku-tab': state.sales.skuTab = el.dataset.tab; return renderSkuCard();
      case 'sort': {
        const S = state.sales, k = el.dataset.sort;
        if (S.sortKey === k) S.sortDir = -S.sortDir; else { S.sortKey = k; S.sortDir = -1; }
        return renderSkuCard();
      }
      case 'shift-filter': state.sales.shiftFilter = el.dataset.filter; return renderShiftCard();
      case 'inv-filter':
        state.inv.filter = el.dataset.filter;
        document.querySelectorAll('#view-inventory [data-action="inv-filter"]').forEach((b) => b.classList.toggle('on', b === el));
        state.renderedKey = viewKey('inventory');
        return renderInvRows();
      case 'ro-all': case 'ro-none':
        Object.values(state.reorder.lines).forEach((l) => { l.checked = a === 'ro-all'; });
        document.querySelectorAll('#reorderCard input[type=checkbox]').forEach((c) => { c.checked = a === 'ro-all'; });
        return updateReorderTotals();
      case 'ro-csv': return exportReorderCsv();
      case 'inv-tile': state.invoices.filter = el.dataset.filter; state.renderedKey = viewKey('invoices'); return renderRecRows();
      case 'inspect': return go('#invoices?open=' + encodeURIComponent(el.dataset.id));
      case 'drawer-tab': state.drawer.tab = el.dataset.tab; return renderDrawer();
      case 'close-drawer': return closeDrawer();
      case 'open-modal': return void openModal().catch(reportError);
      case 'close-modal': return closeModal();
      case 'copy': return void copyFrom(el);
      default: return undefined;
    }
  });
  document.addEventListener('change', (e) => {
    const el = e.target;
    if (el.matches('[data-action="ro-check"]')) { state.reorder.lines[el.dataset.key].checked = el.checked; updateReorderTotals(); }
  });
  document.addEventListener('input', (e) => {
    const el = e.target;
    if (el.id === 'invSearch') { state.inv.q = el.value; renderInvRows(); }
    else if (el.classList.contains('qty-input')) {
      const v = Math.max(0, Math.min(999, Math.floor(+el.value || 0)));
      state.reorder.lines[el.dataset.key].packs = v; updateReorderTotals();
    }
  });
  document.addEventListener('submit', (e) => {
    if (e.target.dataset.form === 'chat') {
      e.preventDefault();
      const inp = $('chatInput'), v = inp.value;
      inp.value = '';
      sendChat(v).catch(() => { });
    }
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      if (modalIsOpen()) closeModal();
      else if (drawerIsOpen()) closeDrawer();
      else if (document.body.classList.contains('nav-open')) toggleNav(false);
    } else if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('.kpi.clickable')) {
      e.preventDefault(); go(e.target.dataset.href);
    }
  });
  window.addEventListener('hashchange', route);

  // ======================================================================== boot
  (async function boot() {
    applyStaticI18n();
    try { await loadChrome(); } catch (e) { reportError(e); }
    await route();
  })();
})();
