"""Deterministic synthetic data generator for the Z-Mart Demo POC.

Run: ``python seed_data.py``  -> recreates ``data/store.db`` and ``data/misa_xml/*.xml``.

* ``random.Random(20261222)`` -> byte-identical output on every run.
* Supplier XML invoices are *rendered to disk first* and then parsed back through
  ``misa_xml_parser`` into SQLite (nothing is inserted from the generator's own dicts).
* All 8 POC anomalies are planted here and self-verified at the end of the run.
"""
from __future__ import annotations

import math
import random
import shutil
import sqlite3
import sys
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta

import config
import misa_xml_parser
import pii_scrubber

# --------------------------------------------------------------------------- catalogue
SUPPLIERS = [
    # id, name, tax_code, address, lead_time_days, risk_status, invoice symbol
    ("SUP-01", "Công ty TNHH Phân Phối Nước Giải Khát Thăng Long", "0105112233",
     "Lô B2, KCN Sài Đồng B, Long Biên, Hà Nội", 1, "ACTIVE", "C26TTL"),
    ("SUP-02", "Công ty CP Thực Phẩm Tiện Lợi Sao Mai", "0106223344",
     "Số 45 Phố Nguyễn Văn Linh, Long Biên, Hà Nội", 2, "ACTIVE", "C26TSM"),
    ("SUP-03", "Công ty TNHH Phân Phối Sữa Hồng Hà", "0107334455",
     "Số 9 Đường Phạm Văn Đồng, Bắc Từ Liêm, Hà Nội", 1, "ACTIVE", "C26THH"),
    ("SUP-04", "Công ty TNHH Thương Mại Bánh Kẹo Hạt Ngon Phương Nam", "0108445566",
     "Số 77 Đường Giải Phóng, Hoàng Mai, Hà Nội", 3, "WARNING", "C26THN"),
    ("SUP-05", "Công ty CP Chuỗi Cung Ứng Fresh Kitchen", "0109556677",
     "Số 3 Phố Duy Tân, Cầu Giấy, Hà Nội", 1, "ACTIVE", "C26TFK"),
    ("SUP-06", "Công ty TNHH Hóa Mỹ Phẩm Gia Dụng An Phát", "0101667788",
     "Số 120 Đường Hoàng Quốc Việt, Cầu Giấy, Hà Nội", 4, "ACTIVE", "C26TAP"),
]

C_BEV = "Beverages"
C_INS = "Instant Food"
C_DAI = "Dairy & Cold"
C_SNK = "Snacks & Bakery"
C_RTE = "Ready-to-Eat & Coffee"
C_PCH = "Personal Care & Household"
C_ESS = "Convenience Essentials"

# sku, name, short_pos_name, category, purchase_unit, units/purchase, sub_unit, units/sub,
# sale_unit, vat, retail_incl, cost_excl (None -> derived), supplier, sales weight, max qty,
# stock profile, invoice description (full supplier-side text)
PRODUCTS = [
    ("BEV-001", "Coca-Cola Sleek 320ml", "COCA SLEEK 320", C_BEV, "thùng", 24, "lốc", 6, "lon", 8, 10000, 6750, "SUP-01", 9.0, 3, "risk",
     "Nước giải khát có gas Coca-Cola Sleek lon 320ml (thùng 24 lon)"),
    ("BEV-002", "Pepsi 330ml", "PEPSI 330", C_BEV, "thùng", 24, "lốc", 6, "lon", 8, 10000, None, "SUP-01", 5.0, 3, "healthy",
     "Nước ngọt có gas Pepsi Cola lon 330ml (thùng 24 lon)"),
    ("BEV-003", "Red Bull 250ml", "REDBULL 250", C_BEV, "thùng", 24, "lốc", 6, "lon", 10, 12000, None, "SUP-01", 8.0, 3, "risk",
     "Nước tăng lực Red Bull lon 250ml (thùng 24 lon)"),
    ("BEV-004", "Aquafina 500ml", "AQUAFINA 500", C_BEV, "thùng", 24, None, None, "chai", 8, 6000, None, "SUP-01", 9.0, 3, "risk",
     "Nước uống đóng chai Aquafina 500ml (thùng 24 chai)"),
    ("BEV-005", "Lavie 500ml", "LAVIE 500", C_BEV, "thùng", 24, None, None, "chai", 8, 6000, None, "SUP-01", 5.0, 3, "healthy",
     "Nước khoáng thiên nhiên La Vie chai 500ml (thùng 24 chai)"),
    ("BEV-006", "Sting Gold 330ml", "STING GOLD 330", C_BEV, "thùng", 24, "lốc", 6, "lon", 8, 11000, None, "SUP-01", 7.0, 3, "risk",
     "Nước tăng lực Sting Gold hương nhân sâm lon 330ml (thùng 24 lon)"),
    ("BEV-007", "Trà Xanh Không Độ 455ml", "TRA XANH 0D 455", C_BEV, "thùng", 24, None, None, "chai", 8, 10000, None, "SUP-01", 4.5, 2, "healthy",
     "Trà xanh Không Độ vị chanh chai PET 455ml (thùng 24 chai)"),
    ("BEV-008", "C2 Chanh 455ml", "C2 CHANH 455", C_BEV, "thùng", 24, None, None, "chai", 8, 8000, None, "SUP-01", 4.0, 2, "healthy",
     "Trà xanh C2 hương chanh chai 455ml (thùng 24 chai)"),
    ("INS-001", "Mì Hảo Hảo Tôm Chua Cay", "HAO HAO TCC", C_INS, "thùng", 30, None, None, "gói", 8, 5000, 3500, "SUP-02", 9.0, 5, "risk",
     "Mì ăn liền Hảo Hảo hương vị tôm chua cay gói 75g (thùng 30 gói)"),
    ("INS-002", "Mì Omachi Xốt Bò Hầm", "OMACHI BO HAM", C_INS, "thùng", 30, None, None, "gói", 8, 9000, None, "SUP-02", 5.0, 3, "healthy",
     "Mì khoai tây Omachi xốt bò hầm gói 80g (thùng 30 gói)"),
    ("INS-003", "Indomie Mi Goreng", "INDOMIE GORENG", C_INS, "thùng", 30, None, None, "gói", 8, 7000, None, "SUP-02", 3.5, 3, "healthy",
     "Mì xào khô Indomie Mi Goreng vị đặc biệt gói 85g (thùng 30 gói)"),
    ("INS-004", "Cung Đình Kool", "CUNG DINH KOOL", C_INS, "thùng", 30, None, None, "gói", 8, 8000, None, "SUP-02", 3.0, 3, "healthy",
     "Mì khoai tây Cung Đình Kool vị lẩu tôm chua cay (thùng 30 gói)"),
    ("INS-005", "Cháo Tươi SG Food", "CHAO TUOI SGF", C_INS, "thùng", 30, None, None, "gói", 8, 14000, None, "SUP-02", 3.0, 2, "healthy",
     "Cháo tươi Sài Gòn Food thịt bằm gói 240g (thùng 30 gói)"),
    ("INS-006", "Phở Đệ Nhất Bò", "PHO DE NHAT BO", C_INS, "thùng", 30, None, None, "gói", 8, 8000, None, "SUP-02", 0.35, 1, "dead",
     "Phở ăn liền Đệ Nhất hương vị bò gói 65g (thùng 30 gói)"),
    ("DAI-001", "Vinamilk Tươi 180ml", "VNM TUOI 180", C_DAI, "thùng", 48, "lốc", 4, "hộp", 8, 8500, 6200, "SUP-03", 7.0, 4, "healthy",
     "Sữa tiệt trùng Vinamilk 100% Sữa Tươi có đường hộp giấy 180ml (lốc 4 hộp)"),
    ("DAI-002", "TH True Milk 180ml", "TH TRUE 180", C_DAI, "thùng", 48, "lốc", 4, "hộp", 8, 9000, None, "SUP-03", 5.5, 4, "healthy",
     "Sữa tươi tiệt trùng TH true MILK có đường hộp 180ml (thùng 48 hộp)"),
    ("DAI-003", "Yakult 65ml", "YAKULT 65", C_DAI, "thùng", 48, "lốc", 4, "chai", 8, 5000, None, "SUP-03", 4.0, 4, "healthy",
     "Sữa uống lên men Yakult chai 65ml (thùng 48 chai)"),
    ("DAI-004", "Sữa Chua Vinamilk Có Đường", "SUA CHUA VNM", C_DAI, "thùng", 48, "lốc", 4, "hộp", 8, 7000, None, "SUP-03", 5.0, 4, "healthy",
     "Sữa chua ăn Vinamilk có đường hộp 100g (thùng 48 hộp)"),
    ("DAI-005", "Sữa Đặc Ông Thọ", "ONG THO DO 380G", C_DAI, "thùng", 24, None, None, "hộp", 8, 28000, None, "SUP-03", 0.3, 1, "dead",
     "Sữa đặc có đường Ông Thọ đỏ lon 380g (thùng 24 lon)"),
    ("DAI-006", "Milo Uống Liền 180ml", "MILO 180", C_DAI, "thùng", 48, "lốc", 4, "hộp", 8, 8000, None, "SUP-03", 5.0, 4, "healthy",
     "Thức uống lúa mạch Nestlé MILO hộp 180ml (thùng 48 hộp)"),
    ("SNK-001", "Oishi Tôm Cay 42g", "OISHI TOM CAY", C_SNK, "thùng", 24, None, None, "gói", 8, 6000, None, "SUP-04", 4.5, 3, "healthy",
     "Snack tôm cay Oishi gói 42g (thùng 24 gói)"),
    ("SNK-002", "Poca Bò Lúc Lắc", "POCA BO LL", C_SNK, "thùng", 24, None, None, "gói", 8, 12000, None, "SUP-04", 3.5, 2, "healthy",
     "Snack khoai tây Poca vị bò lúc lắc gói 52g (thùng 24 gói)"),
    ("SNK-003", "Orion ChocoPie 12p", "CHOCOPIE 12P", C_SNK, "thùng", 24, None, None, "hộp", 8, 55000, None, "SUP-04", 2.0, 1, "healthy",
     "Bánh ChocoPie Orion hộp 12 cái 396g (thùng 24 hộp)"),
    ("SNK-004", "Bánh Mì Kinh Đô", "BANH MI KD", C_SNK, "thùng", 30, None, None, "cái", 8, 8000, None, "SUP-04", 4.0, 2, "healthy",
     "Bánh mì tươi Kinh Đô nhân bơ sữa 55g (thùng 30 cái)"),
    ("SNK-005", "Kẹo Alpenliebe", "ALPENLIEBE", C_SNK, "hộp", 12, None, None, "gói", 8, 10000, None, "SUP-04", 2.0, 2, "healthy",
     "Kẹo Alpenliebe vị caramen sữa gói 87g (hộp 12 gói)"),
    ("SNK-006", "Hạt Hướng Dương Chacheer", "CHACHEER HD", C_SNK, "thùng", 24, None, None, "gói", 8, 20000, None, "SUP-04", 0.3, 1, "dead",
     "Hạt hướng dương Chacheer vị dừa gói 130g (thùng 24 gói)"),
    ("RTE-001", "Cà Phê Lon Highlands", "HIGHLANDS LON", C_RTE, "thùng", 24, "lốc", 6, "lon", 10, 15000, None, "SUP-05", 5.0, 2, "healthy",
     "Cà phê sữa đá Highlands Coffee lon 235ml (thùng 24 lon)"),
    ("RTE-002", "Cơm Nắm Cá Hồi", "COM NAM CA HOI", C_RTE, "hộp", 12, None, None, "cái", 0, 22000, None, "SUP-05", 7.0, 2, "risk",
     "Cơm nắm onigiri nhân cá hồi 110g (khay 12 cái)"),
    ("RTE-003", "Xúc Xích Vissan", "XUC XICH VISSAN", C_RTE, "hộp", 12, None, None, "cái", 8, 8000, None, "SUP-05", 4.5, 3, "healthy",
     "Xúc xích tiệt trùng Vissan heo 40g (hộp 12 cây)"),
    ("RTE-004", "Bánh Bao Nhân Thịt", "BANH BAO THIT", C_RTE, "hộp", 12, None, None, "cái", 0, 15000, None, "SUP-05", 4.5, 2, "healthy",
     "Bánh bao nhân thịt trứng cút hấp sẵn 150g (khay 12 cái)"),
    ("RTE-005", "Trà Sữa C2 Đóng Chai", "TRA SUA C2", C_RTE, "thùng", 24, None, None, "chai", 8, 12000, None, "SUP-05", 3.0, 2, "healthy",
     "Trà sữa C2 Milk Tea đóng chai 300ml (thùng 24 chai)"),
    ("RTE-006", "Nước Dừa Cocoxim 330ml", "COCOXIM 330", C_RTE, "thùng", 24, "lốc", 6, "hộp", 8, 15000, None, "SUP-05", 3.0, 2, "healthy",
     "Nước dừa xiêm xanh nguyên chất Cocoxim hộp 330ml (thùng 24 hộp)"),
    ("PCH-001", "Kem Đánh Răng Colgate 180g", "COLGATE 180G", C_PCH, "lốc", 6, None, None, "hộp", 10, 35000, None, "SUP-06", 1.6, 1, "healthy",
     "Kem đánh răng Colgate MaxFresh bạc hà tuýp 180g (lốc 6 hộp)"),
    ("PCH-002", "Xà Phòng Lifebuoy 90g", "LIFEBUOY 90G", C_PCH, "lốc", 4, None, None, "cái", 10, 15000, None, "SUP-06", 1.6, 2, "healthy",
     "Xà bông cục Lifebuoy bảo vệ vượt trội 90g (lốc 4 bánh)"),
    ("PCH-003", "Sunlight Chanh 750g", "SUNLIGHT 750G", C_PCH, "thùng", 24, None, None, "chai", 10, 30000, None, "SUP-06", 0.3, 1, "dead",
     "Nước rửa chén Sunlight chanh chai 750g (thùng 24 chai)"),
    ("PCH-004", "Khăn Giấy Tempo", "TEMPO BO TUI", C_PCH, "lốc", 6, None, None, "gói", 10, 6000, None, "SUP-06", 2.5, 3, "healthy",
     "Khăn giấy bỏ túi Tempo 4 lớp (lốc 6 gói)"),
    ("ESS-001", "Khẩu Trang Y Tế 4D", "KHAU TRANG 4D", C_ESS, "hộp", 12, None, None, "gói", 0, 10000, None, "SUP-06", 2.0, 2, "healthy",
     "Khẩu trang y tế 4D kháng khuẩn gói 10 cái (hộp 12 gói)"),
    ("ESS-002", "Nước Rửa Tay Khô 100ml", "RUA TAY KHO 100", C_ESS, "thùng", 24, None, None, "chai", 10, 25000, None, "SUP-06", 1.3, 1, "healthy",
     "Gel rửa tay khô kháng khuẩn chai 100ml (thùng 24 chai)"),
    ("ESS-003", "Bật Lửa Cricket", "BAT LUA CRICKET", C_ESS, "hộp", 12, None, None, "cái", 10, 12000, None, "SUP-06", 1.6, 1, "healthy",
     "Bật lửa gas Cricket đá lửa (hộp 12 cái)"),
    ("ESS-004", "Pin Energizer AA (2 viên)", "PIN ENERGIZER AA", C_ESS, "hộp", 12, None, None, "vỉ", 10, 35000, None, "SUP-06", 0.25, 1, "dead",
     "Pin kiềm Energizer Max AA vỉ 2 viên (hộp 12 vỉ)"),
]

# Planted days-of-cover for the 6 stockout-risk SKUs (all < 4.5 days).
RISK_COVER_DAYS = {"BEV-001": 2.2, "BEV-003": 3.1, "BEV-004": 1.8, "BEV-006": 3.8, "INS-001": 2.6, "RTE-002": 1.4}

# PO plan: po_id, supplier, order_date, received_date, [(sku, qty_ordered, qty_received, unit_label)], notes
PURCHASE_ORDERS = [
    ("PO-2026-001", "SUP-01", "2026-12-01", "2026-12-02", [("BEV-002", 5, 5, "thùng"), ("BEV-004", 8, 8, "thùng")], "Đơn đầu kỳ nước giải khát"),
    ("PO-2026-002", "SUP-03", "2026-12-02", "2026-12-03", [("DAI-002", 3, 3, "thùng"), ("DAI-003", 2, 2, "thùng"), ("DAI-006", 2, 2, "thùng")], "Sữa & đồ mát"),
    ("PO-2026-003", "SUP-01", "2026-12-04", "2026-12-05", [("BEV-001", 10, 10, "thùng"), ("BEV-006", 6, 6, "thùng")], "Giá Coca-Cola theo báo giá tháng 12"),
    ("PO-2026-004", "SUP-05", "2026-12-05", "2026-12-06", [("RTE-002", 10, 10, "hộp"), ("RTE-004", 8, 8, "hộp"), ("RTE-001", 3, 3, "thùng")], "Đồ ăn sẵn cuối tuần"),
    ("PO-2026-005", "SUP-02", "2026-12-07", "2026-12-09", [("INS-001", 10, 8, "thùng"), ("INS-002", 4, 4, "thùng")], "NCC giao thiếu 2 thùng Hảo Hảo"),
    ("PO-2026-006", "SUP-06", "2026-12-08", "2026-12-12", [("PCH-001", 4, 4, "lốc"), ("PCH-002", 6, 6, "lốc"), ("ESS-002", 2, 2, "thùng")], "Hóa mỹ phẩm"),
    ("PO-2026-007", "SUP-03", "2026-12-11", "2026-12-12", [("DAI-001", 1, 1, "thùng"), ("DAI-004", 2, 2, "thùng")], "Sữa tươi nhập theo thùng"),
    ("PO-2026-008", "SUP-04", "2026-12-12", "2026-12-15", [("SNK-001", 4, 4, "thùng"), ("SNK-002", 3, 3, "thùng"), ("SNK-003", 1, 1, "thùng")], "Bánh kẹo snack"),
    ("PO-2026-009", "SUP-02", "2026-12-15", "2026-12-17", [("INS-003", 3, 3, "thùng"), ("INS-004", 3, 3, "thùng"), ("INS-005", 2, 2, "thùng")], "Mì & cháo bổ sung"),
    ("PO-2026-010", "SUP-01", "2026-12-17", "2026-12-18", [("BEV-003", 6, 6, "thùng"), ("BEV-005", 5, 5, "thùng"), ("BEV-007", 4, 4, "thùng")], "Nước giải khát tuần 3"),
    ("PO-2026-011", "SUP-05", "2026-12-19", "2026-12-20", [("RTE-002", 12, 12, "hộp"), ("RTE-003", 6, 6, "hộp"), ("RTE-006", 2, 2, "thùng")], "Đồ ăn sẵn cuối tuần 3"),
]
PO_WITHOUT_XML = {"PO-2026-009"}
PRICE_SPIKE_PCT = 11.5  # PO-2026-003 Coca-Cola

STAFF = [
    ("NV001", "Lê Thị Minh Hằng", "0912345671", "store_manager"),
    ("NV002", "Nguyễn Văn Khôi", "0987654312", "cashier"),
    ("NV003", "Trần Thị Thu Trang", "0356789123", "cashier"),
    ("NV004", "Phạm Quốc Bảo", "0779123456", "cashier"),
    ("NV005", "Đỗ Ngọc Ánh", "0868234567", "cashier"),
    ("NV006", "Vũ Đức Long", "0398765432", "cashier"),
]

CASH_VARIANCES = {("2026-12-20", "evening"): -185000, ("2026-12-17", "morning"): 45000}
REJECTED_EINVOICE_DATES = ["2026-12-09", "2026-12-15"]
REJECT_REASONS = [
    "ERR_DUPLICATE_SERIAL: Trùng số hóa đơn — ký hiệu/số đã được gửi lên CQT trước đó (duplicate serial number)",
    "ERR_TAXCODE_LOOKUP_TIMEOUT: Hết thời gian tra cứu MST người mua tại cổng CQT (tax-code lookup timeout 30s)",
]
OUTPUT_EINV_SYMBOL = "1C26MZM"

SURNAMES = ["Nguyễn", "Trần", "Lê", "Phạm", "Hoàng", "Huỳnh", "Phan", "Vũ", "Võ", "Đặng", "Bùi", "Đỗ", "Hồ", "Ngô", "Dương"]
MIDDLES = ["Văn", "Thị", "Minh", "Đức", "Thu", "Ngọc", "Quang", "Thanh", "Hữu", "Kim", "Gia", "Bảo"]
GIVENS = ["An", "Bình", "Châu", "Dũng", "Giang", "Hà", "Hải", "Hạnh", "Hiếu", "Hoa", "Huy", "Khánh", "Lan",
          "Linh", "Mai", "Nam", "Nga", "Phúc", "Phương", "Quân", "Sơn", "Tâm", "Thảo", "Tuấn", "Vy", "Yến"]
STREETS = ["ngõ 165 Cầu Giấy", "ngõ 82 Dịch Vọng Hậu", "ngõ 136 Xuân Thủy", "ngõ 7 Tô Hiệu", "ngõ 61 Trần Duy Hưng",
           "ngõ 25 Duy Tân", "ngõ 33 Nguyễn Khang", "ngõ 120 Yên Hòa"]

SCHEMA = """
CREATE TABLE suppliers (
  supplier_id TEXT PRIMARY KEY, name TEXT NOT NULL, tax_code TEXT NOT NULL, address TEXT,
  lead_time_days INTEGER NOT NULL, risk_status TEXT NOT NULL, invoice_symbol TEXT
);
CREATE TABLE products (
  sku TEXT PRIMARY KEY, name TEXT NOT NULL, short_pos_name TEXT NOT NULL, category TEXT NOT NULL,
  purchase_unit TEXT NOT NULL, sub_unit TEXT, sale_unit TEXT NOT NULL,
  units_per_purchase_unit INTEGER NOT NULL, units_per_sub_pack INTEGER,
  vat_rate INTEGER NOT NULL CHECK (vat_rate IN (0, 8, 10)),
  cost_excl_vat INTEGER NOT NULL, cost_incl_vat INTEGER NOT NULL,
  retail_excl_vat INTEGER NOT NULL, retail_incl_vat INTEGER NOT NULL,
  stock_units INTEGER NOT NULL, reorder_point_days INTEGER NOT NULL,
  supplier_id TEXT NOT NULL REFERENCES suppliers(supplier_id),
  supplier_item_code TEXT NOT NULL, invoice_description TEXT NOT NULL
);
CREATE TABLE staff (
  staff_id TEXT PRIMARY KEY, full_name TEXT NOT NULL, phone TEXT NOT NULL, role TEXT NOT NULL
);
CREATE TABLE sales_orders (
  order_id TEXT PRIMARY KEY, order_date TEXT NOT NULL, shift_date TEXT NOT NULL, shift_type TEXT NOT NULL,
  created_at TEXT NOT NULL, customer_id TEXT, customer_name TEXT, customer_phone TEXT, customer_address TEXT,
  staff_id TEXT NOT NULL REFERENCES staff(staff_id), payment_method TEXT NOT NULL,
  subtotal_excl_vat INTEGER NOT NULL, vat_total INTEGER NOT NULL, total_incl_vat INTEGER NOT NULL,
  einvoice_status TEXT NOT NULL, einvoice_id TEXT, einvoice_error TEXT
);
CREATE TABLE sales_lines (
  id INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES sales_orders(order_id), sku TEXT NOT NULL REFERENCES products(sku),
  qty_units INTEGER NOT NULL, unit_price_excl_vat INTEGER NOT NULL, unit_price_incl_vat INTEGER NOT NULL,
  vat_rate INTEGER NOT NULL, vat_amount INTEGER NOT NULL, line_total_excl_vat INTEGER NOT NULL,
  line_total_incl_vat INTEGER NOT NULL, unit_cost_excl_vat INTEGER NOT NULL, gross_profit_excl_vat INTEGER NOT NULL
);
CREATE TABLE shifts (
  shift_id TEXT PRIMARY KEY, shift_date TEXT NOT NULL, shift_type TEXT NOT NULL, staff_id TEXT NOT NULL,
  opened_at TEXT NOT NULL, closed_at TEXT NOT NULL, order_count INTEGER NOT NULL,
  cash_sales_incl_vat INTEGER NOT NULL, transfer_sales_incl_vat INTEGER NOT NULL,
  opening_float_vnd INTEGER NOT NULL, expected_cash_vnd INTEGER NOT NULL, counted_cash_vnd INTEGER NOT NULL,
  variance_vnd INTEGER NOT NULL, note TEXT
);
CREATE TABLE purchase_orders (
  po_id TEXT PRIMARY KEY, supplier_id TEXT NOT NULL REFERENCES suppliers(supplier_id), order_date TEXT NOT NULL,
  received_date TEXT, status TEXT NOT NULL, notes TEXT,
  total_excl_vat INTEGER NOT NULL, total_vat INTEGER NOT NULL, total_incl_vat INTEGER NOT NULL
);
CREATE TABLE purchase_order_lines (
  id INTEGER PRIMARY KEY, po_id TEXT NOT NULL REFERENCES purchase_orders(po_id), sku TEXT NOT NULL REFERENCES products(sku),
  qty_ordered INTEGER NOT NULL, qty_received INTEGER NOT NULL, unit_label TEXT NOT NULL, units_per_label INTEGER NOT NULL,
  unit_price_excl_vat INTEGER NOT NULL, vat_rate INTEGER NOT NULL, line_total_excl_vat INTEGER NOT NULL,
  line_vat INTEGER NOT NULL, line_total_incl_vat INTEGER NOT NULL, base_units_total INTEGER NOT NULL
);
CREATE TABLE supplier_invoices_xml (
  invoice_id TEXT PRIMARY KEY, einvoice_ref TEXT NOT NULL, invoice_symbol TEXT, invoice_number TEXT,
  po_id TEXT, xml_filename TEXT NOT NULL, seller_name TEXT, seller_tax_code TEXT, seller_address TEXT,
  issue_date TEXT, risk_status TEXT, currency TEXT, total_excl_vat INTEGER, total_vat INTEGER, total_incl_vat INTEGER,
  tax_authority_code TEXT, parse_warnings TEXT, raw_xml TEXT NOT NULL
);
CREATE TABLE supplier_invoice_lines (
  id INTEGER PRIMARY KEY, invoice_id TEXT NOT NULL REFERENCES supplier_invoices_xml(invoice_id), line_no INTEGER,
  sku_hint TEXT, sku TEXT, item_name TEXT, unit_label TEXT, qty INTEGER, unit_price_excl_vat INTEGER, vat_rate INTEGER,
  vat_amount INTEGER, line_total_excl_vat INTEGER, line_total_incl_vat INTEGER
);
CREATE TABLE output_einvoices (
  einvoice_id TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES sales_orders(order_id), issue_date TEXT NOT NULL,
  symbol TEXT NOT NULL, status TEXT NOT NULL CHECK (status IN ('ACCEPTED','REJECTED','PENDING')),
  total_incl_vat INTEGER NOT NULL, tax_authority_code TEXT, error_reason TEXT
);
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
CREATE INDEX ix_lines_order ON sales_lines(order_id);
CREATE INDEX ix_lines_sku ON sales_lines(sku);
CREATE INDEX ix_orders_date ON sales_orders(order_date);
"""


# --------------------------------------------------------------------------- helpers
def vat_of(amount_excl: int, rate: int) -> int:
    return int(round(amount_excl * rate / 100))


def to_excl(amount_incl: int, rate: int) -> int:
    return int(round(amount_incl * 100 / (100 + rate)))


def daterange(start: str, end: str):
    d, e = date.fromisoformat(start), date.fromisoformat(end)
    while d <= e:
        yield d
        d += timedelta(days=1)


_DIGITS = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]


def _read_triple(n: int, full: bool) -> str:
    h, t, u = n // 100, (n // 10) % 10, n % 10
    words = []
    if full or h:
        words += [_DIGITS[h], "trăm"]
    if t == 0:
        if u and (full or h):
            words.append("linh")
    elif t == 1:
        words.append("mười")
    else:
        words += [_DIGITS[t], "mươi"]
    if u:
        if u == 5 and t:
            words.append("lăm")
        elif u == 1 and t > 1:
            words.append("mốt")
        else:
            words.append(_DIGITS[u])
    return " ".join(words)


def vnd_in_words(n: int) -> str:
    """Vietnamese amount-in-words (TgTTTBChu)."""
    if n == 0:
        return "Không đồng"
    groups = []
    while n:
        groups.append(n % 1000)
        n //= 1000
    names = ["", "nghìn", "triệu", "tỷ", "nghìn tỷ"]
    parts = []
    for i in range(len(groups) - 1, -1, -1):
        g = groups[i]
        if g == 0:
            continue
        full = i != len(groups) - 1
        parts.append((_read_triple(g, full) + " " + names[i]).strip())
    s = " ".join(parts) + " đồng"
    return s[0].upper() + s[1:]


# --------------------------------------------------------------------------- build
def build_products(rng: random.Random) -> list[dict]:
    out = []
    for idx, p in enumerate(PRODUCTS, start=1):
        (sku, name, short, cat, pu, upp, sub, ups, su, vat, retail_incl, cost, sup, w, qmax, profile, desc) = p
        retail_excl = to_excl(retail_incl, vat)
        retail_incl_exact = retail_excl + vat_of(retail_excl, vat)
        if cost is None:
            cost = int(round(retail_excl * rng.uniform(0.70, 0.81) / 50.0)) * 50
        out.append({
            "sku": sku, "name": name, "short_pos_name": short, "category": cat,
            "purchase_unit": pu, "sub_unit": sub, "sale_unit": su,
            "units_per_purchase_unit": upp, "units_per_sub_pack": ups, "vat_rate": vat,
            "cost_excl_vat": cost, "cost_incl_vat": cost + vat_of(cost, vat),
            "retail_excl_vat": retail_excl, "retail_incl_vat": retail_incl_exact,
            "stock_units": 0, "reorder_point_days": 5, "supplier_id": sup,
            "supplier_item_code": f"{sup.replace('SUP-', 'NCC')}-{idx:04d}",
            "invoice_description": desc,
            "_weight": w, "_qmax": qmax, "_profile": profile,
        })
    return out


def make_customers(rng: random.Random, n: int = 160) -> list[dict]:
    seen_names, seen_phones, out = set(), set(), []
    while len(out) < n:
        name = f"{rng.choice(SURNAMES)} {rng.choice(MIDDLES)} {rng.choice(GIVENS)}"
        phone = "0" + rng.choice("35789") + "".join(rng.choice("0123456789") for _ in range(8))
        if name in seen_names or phone in seen_phones:
            continue
        seen_names.add(name)
        seen_phones.add(phone)
        addr = f"Số {rng.randint(1, 80)} {rng.choice(STREETS)}, Cầu Giấy, Hà Nội" if rng.random() < 0.5 else None
        out.append({"customer_id": f"KH{len(out) + 1:05d}", "name": name, "phone": phone, "address": addr})
    return out


def generate_sales(rng, products, customers):
    by_sku = {p["sku"]: p for p in products}
    skus = [p["sku"] for p in products]
    weights = [p["_weight"] for p in products]
    orders, lines = [], []
    seq = 0
    line_id = 0
    for d in daterange(config.DATA_START, config.DATA_END):
        weekend = d.weekday() >= 5
        lift = rng.uniform(1.25, 1.35) if weekend else 1.0
        n = int(round(50 * lift * rng.uniform(0.92, 1.08)))
        minutes = sorted(rng.randint(390, 1349) for _ in range(n))  # 06:30 .. 22:29
        for m in minutes:
            seq += 1
            ts = datetime(d.year, d.month, d.day, m // 60, m % 60, rng.randint(0, 59))
            shift_type = "morning" if m < 870 else "evening"  # 14:30 boundary
            cust = rng.choice(customers) if rng.random() < 0.35 else None
            order_id = f"HD{seq:06d}"
            n_lines = rng.choices([1, 2, 3, 4, 5], weights=[30, 32, 22, 11, 5])[0]
            chosen = []
            while len(chosen) < n_lines:
                s = rng.choices(skus, weights=weights)[0]
                if s not in chosen:
                    chosen.append(s)
            sub = vat_t = 0
            for s in chosen:
                p = by_sku[s]
                qmax = p["_qmax"]
                qty = 1 if qmax == 1 else rng.choices(range(1, qmax + 1), weights=[60, 25, 10, 4, 1][:qmax])[0]
                unit_vat = p["retail_incl_vat"] - p["retail_excl_vat"]
                lt_excl = qty * p["retail_excl_vat"]
                vat_amt = qty * unit_vat
                line_id += 1
                lines.append({
                    "id": line_id, "order_id": order_id, "sku": s, "qty_units": qty,
                    "unit_price_excl_vat": p["retail_excl_vat"], "unit_price_incl_vat": p["retail_incl_vat"],
                    "vat_rate": p["vat_rate"], "vat_amount": vat_amt, "line_total_excl_vat": lt_excl,
                    "line_total_incl_vat": lt_excl + vat_amt, "unit_cost_excl_vat": p["cost_excl_vat"],
                    "gross_profit_excl_vat": lt_excl - qty * p["cost_excl_vat"],
                })
                sub += lt_excl
                vat_t += vat_amt
            orders.append({
                "order_id": order_id, "order_date": d.isoformat(), "shift_date": d.isoformat(),
                "shift_type": shift_type, "created_at": ts.isoformat(timespec="seconds"),
                "customer_id": cust["customer_id"] if cust else None,
                "customer_name": cust["name"] if cust else None,
                "customer_phone": cust["phone"] if cust else None,
                "customer_address": cust["address"] if cust else None,
                "staff_id": None, "payment_method": "cash" if rng.random() < 0.55 else "transfer",
                "subtotal_excl_vat": sub, "vat_total": vat_t, "total_incl_vat": sub + vat_t,
                "einvoice_status": "ACCEPTED", "einvoice_id": None, "einvoice_error": None,
            })
    return orders, lines


def build_shifts(orders):
    morning_staff = ["NV002", "NV003", "NV004"]
    evening_staff = ["NV005", "NV006", "NV001"]
    shifts = []
    for i, d in enumerate(daterange(config.DATA_START, config.DATA_END)):
        for stype in ("morning", "evening"):
            staff_id = (morning_staff if stype == "morning" else evening_staff)[i % 3]
            ds = d.isoformat()
            in_shift = [o for o in orders if o["shift_date"] == ds and o["shift_type"] == stype]
            for o in in_shift:
                o["staff_id"] = staff_id
            cash = sum(o["total_incl_vat"] for o in in_shift if o["payment_method"] == "cash")
            transfer = sum(o["total_incl_vat"] for o in in_shift if o["payment_method"] == "transfer")
            variance = CASH_VARIANCES.get((ds, stype), 0)
            expected = config.OPENING_FLOAT_VND + cash
            opened, closed = config.SHIFT_WINDOWS[stype]
            note = None
            if variance < 0:
                note = "Thiếu tiền két khi bàn giao ca (cash short at handover)"
            elif variance > 0:
                note = "Thừa tiền két — nghi khách chuyển khoản nhưng trả tiền mặt (cash over)"
            shifts.append({
                "shift_id": f"CA-{d.strftime('%Y%m%d')}-{'S' if stype == 'morning' else 'C'}",
                "shift_date": ds, "shift_type": stype, "staff_id": staff_id,
                "opened_at": f"{ds}T{opened}:00", "closed_at": f"{ds}T{closed}:00",
                "order_count": len(in_shift),
                "cash_sales_incl_vat": cash, "transfer_sales_incl_vat": transfer,
                "opening_float_vnd": config.OPENING_FLOAT_VND, "expected_cash_vnd": expected,
                "counted_cash_vnd": expected + variance, "variance_vnd": variance, "note": note,
            })
    return shifts


def build_output_einvoices(rng, orders):
    einvoices = []
    rejected_ids = set()
    for ds in REJECTED_EINVOICE_DATES:
        cands = [o["order_id"] for o in orders if o["order_date"] == ds]
        rejected_ids.add(rng.choice(cands))
    pending_ids = {o["order_id"] for o in [o for o in orders if o["order_date"] == config.DATA_END][-3:]}
    reasons = iter(REJECT_REASONS)
    for seq, o in enumerate(orders, start=1):
        eid = f"{OUTPUT_EINV_SYMBOL}-{seq:08d}"
        if o["order_id"] in rejected_ids:
            status, err, code = "REJECTED", next(reasons), None
        elif o["order_id"] in pending_ids:
            status, err, code = "PENDING", "Đang chờ CQT cấp mã (awaiting tax authority response)", None
        else:
            status, err, code = "ACCEPTED", None, f"M1-26-ZMDEM-{seq:011d}"
        o["einvoice_status"], o["einvoice_id"], o["einvoice_error"] = status, eid, err
        einvoices.append({
            "einvoice_id": eid, "order_id": o["order_id"], "issue_date": o["order_date"],
            "symbol": OUTPUT_EINV_SYMBOL, "status": status, "total_incl_vat": o["total_incl_vat"],
            "tax_authority_code": code, "error_reason": err,
        })
    return einvoices


def plant_stock(rng, products, lines, orders):
    order_date = {o["order_id"]: o["order_date"] for o in orders}
    win_start = (date.fromisoformat(config.DATA_END) - timedelta(days=config.VELOCITY_WINDOW_DAYS - 1)).isoformat()
    sold = {p["sku"]: 0 for p in products}
    for l in lines:
        if order_date[l["order_id"]] >= win_start:
            sold[l["sku"]] += l["qty_units"]
    for p in products:
        vel = sold[p["sku"]] / config.VELOCITY_WINDOW_DAYS
        prof = p["_profile"]
        if prof == "risk":
            p["stock_units"] = int(math.floor(vel * RISK_COVER_DAYS[p["sku"]]))
        elif prof == "dead":
            p["stock_units"] = max(int(math.ceil(vel * rng.uniform(60, 150))), p["units_per_purchase_unit"])
            if vel == 0:
                p["stock_units"] = p["units_per_purchase_unit"] * 2
        else:
            p["stock_units"] = int(round(vel * rng.uniform(8.5, 32))) if vel > 0 else p["units_per_purchase_unit"]
    return sold


def build_purchase_orders(products):
    by_sku = {p["sku"]: p for p in products}
    pos, po_lines = [], []
    lid = 0
    for po_id, sup, od, rd, items, notes in PURCHASE_ORDERS:
        tx = tv = 0
        for sku, q_ord, q_rec, label in items:
            p = by_sku[sku]
            upl = units_per_label(p, label)
            price = p["cost_excl_vat"] * upl
            lt = q_rec * price
            lv = vat_of(lt, p["vat_rate"])
            lid += 1
            po_lines.append({
                "id": lid, "po_id": po_id, "sku": sku, "qty_ordered": q_ord, "qty_received": q_rec,
                "unit_label": label, "units_per_label": upl, "unit_price_excl_vat": price,
                "vat_rate": p["vat_rate"], "line_total_excl_vat": lt, "line_vat": lv,
                "line_total_incl_vat": lt + lv, "base_units_total": q_rec * upl,
            })
            tx += lt
            tv += lv
        pos.append({"po_id": po_id, "supplier_id": sup, "order_date": od, "received_date": rd,
                    "status": "RECEIVED", "notes": notes, "total_excl_vat": tx, "total_vat": tv,
                    "total_incl_vat": tx + tv})
    return pos, po_lines


def units_per_label(p: dict, label: str) -> int:
    if label == p["purchase_unit"]:
        return p["units_per_purchase_unit"]
    if p.get("sub_unit") and label == p["sub_unit"]:
        return p["units_per_sub_pack"]
    if label == p["sale_unit"]:
        return 1
    raise ValueError(f"Unknown unit {label!r} for {p['sku']}")


def _sub(parent, tag, text=None):
    el = ET.SubElement(parent, tag)
    if text is not None:
        el.text = str(text)
    return el


def render_invoice_xml(rng, inv_no: int, po: dict, lines: list[dict], products, supplier) -> tuple[str, bytes]:
    """Render a supplier's Circular 78 XML for ``po`` with the planted anomalies applied."""
    by_sku = {p["sku"]: p for p in products}
    sup_id, sup_name, sup_tax, sup_addr, _lt, risk, symbol = supplier
    issue_date = po["received_date"]
    po_id = po["po_id"]

    root = ET.Element("HDon")
    dl = _sub(root, "DLHDon", None)
    dl.set("Id", f"DLHDon-{po_id}")
    ttc = _sub(dl, "TTChung")
    _sub(ttc, "PBan", "2.1.0")
    _sub(ttc, "THDon", "HÓA ĐƠN GIÁ TRỊ GIA TĂNG")
    _sub(ttc, "KHMSHDon", "1")
    _sub(ttc, "KHHDon", symbol)
    _sub(ttc, "SHDon", f"{inv_no:08d}")
    _sub(ttc, "NLap", issue_date)
    _sub(ttc, "DVTTe", "VND")
    _sub(ttc, "TGia", "1")
    _sub(ttc, "HTTToan", "TM/CK")
    _sub(ttc, "MSTTCGP", "0101243150")
    _sub(ttc, "GChu", f"Giao hàng theo đơn đặt hàng {po_id} của {config.STORE_NAME}")
    ttk = _sub(ttc, "TTKhac")
    ttin = _sub(ttk, "TTin")
    _sub(ttin, "TTruong", "SoPO")
    _sub(ttin, "KDLieu", "string")
    _sub(ttin, "DLieu", po_id)

    nd = _sub(dl, "NDHDon")
    nb = _sub(nd, "NBan")
    _sub(nb, "Ten", sup_name)
    _sub(nb, "MST", sup_tax)
    _sub(nb, "DChi", sup_addr)
    _sub(nb, "SDThoai", "024" + "".join(rng.choice("0123456789") for _ in range(8)))
    _sub(nb, "RiskStatus", "WARNING" if risk == "WARNING" else "OK")
    nm = _sub(nd, "NMua")
    _sub(nm, "Ten", config.BUYER_COMPANY)
    _sub(nm, "MST", config.BUYER_TAX_CODE)
    _sub(nm, "DChi", "Số 1 Phố Trần Đăng Ninh, Dịch Vọng, Cầu Giấy, Hà Nội")
    _sub(nm, "HVTNMHang", STAFF[0][1])  # buyer representative (personal) -> redacted on output

    ds = _sub(nd, "DSHHDVu")
    tot_x = tot_v = 0
    rate_buckets: dict[int, list[int]] = {}
    for i, l in enumerate(lines, start=1):
        p = by_sku[l["sku"]]
        label, qty, price = l["unit_label"], l["qty_received"], l["unit_price_excl_vat"]
        desc = p["invoice_description"]
        if po_id == "PO-2026-003" and l["sku"] == "BEV-001":
            price = int(round(price * (100 + PRICE_SPIKE_PCT) / 100))  # +11.5 % per thùng
        if po_id == "PO-2026-005" and l["sku"] == "INS-001":
            qty = l["qty_ordered"]  # billed the full 10 thùng, only 8 were received
        if po_id == "PO-2026-007" and l["sku"] == "DAI-001":
            # Billed in lốc instead of thùng: 1 thùng = 12 lốc x 4 hộp = 48 hộp
            sub_units = p["units_per_sub_pack"]
            qty = l["base_units_total"] // sub_units
            price = l["unit_price_excl_vat"] * sub_units // l["units_per_label"]
            label = p["sub_unit"]
        amount = qty * price
        vat = vat_of(amount, p["vat_rate"])
        hh = _sub(ds, "HHDVu")
        _sub(hh, "TChat", "1")
        _sub(hh, "STT", i)
        _sub(hh, "MHHDVu", p["supplier_item_code"])
        _sub(hh, "THHDVu", desc)
        _sub(hh, "DVTinh", label)
        _sub(hh, "SLuong", qty)
        _sub(hh, "DGia", price)
        _sub(hh, "ThTien", amount)
        _sub(hh, "TSuat", f"{p['vat_rate']}%")
        _sub(hh, "TThue", vat)
        tot_x += amount
        tot_v += vat
        b = rate_buckets.setdefault(p["vat_rate"], [0, 0])
        b[0] += amount
        b[1] += vat
    tt = _sub(nd, "TToan")
    th = _sub(tt, "THTTLTSuat")
    for rate in sorted(rate_buckets):
        lt = _sub(th, "LTSuat")
        _sub(lt, "TSuat", f"{rate}%")
        _sub(lt, "ThTien", rate_buckets[rate][0])
        _sub(lt, "TThue", rate_buckets[rate][1])
    _sub(tt, "TgTCThue", tot_x)
    _sub(tt, "TgTThue", tot_v)
    _sub(tt, "TgTTTBSo", tot_x + tot_v)
    _sub(tt, "TgTTTBChu", vnd_in_words(tot_x + tot_v))
    _sub(root, "MCCQT", "00" + "".join(rng.choice("0123456789ABCDEF") for _ in range(32)))
    ET.indent(root, space="  ")
    body = ET.tostring(root, encoding="unicode")
    xml_text = '<?xml version="1.0" encoding="UTF-8"?>\n' + body + "\n"
    filename = f"{po_id.replace('PO-', 'INV-')}_{symbol}_{inv_no:08d}.xml"
    return filename, xml_text.encode("utf-8")


def insert_rows(conn, table, rows):
    if not rows:
        return
    cols = [c for c in rows[0].keys() if not c.startswith("_")]
    sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})"
    conn.executemany(sql, [tuple(r[c] for c in cols) for r in rows])


def ingest_xml_directory(conn, products) -> int:
    """Parse every XML in XML_DIR with misa_xml_parser and load it into SQLite."""
    code_to_sku = {p["supplier_item_code"]: p["sku"] for p in products}
    n = 0
    for path in sorted(config.XML_DIR.glob("*.xml")):
        parsed = misa_xml_parser.parse_file(path)
        internal_id = path.stem.split("_")[0]  # INV-2026-003
        conn.execute(
            """INSERT INTO supplier_invoices_xml (invoice_id, einvoice_ref, invoice_symbol, invoice_number, po_id,
               xml_filename, seller_name, seller_tax_code, seller_address, issue_date, risk_status, currency,
               total_excl_vat, total_vat, total_incl_vat, tax_authority_code, parse_warnings, raw_xml)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (internal_id, parsed["invoice_id"], parsed["invoice_symbol"], parsed["invoice_number"], parsed["po_ref"],
             path.name, parsed["seller_name"], parsed["seller_tax_code"], parsed["seller_address"],
             parsed["issue_date"], parsed["risk_status"], parsed["currency"], parsed["total_excl_vat"],
             parsed["total_vat"], parsed["total_incl_vat"], parsed["tax_authority_code"],
             "; ".join(parsed["validation_warnings"]), parsed["raw_xml"]))
        for l in parsed["lines"]:
            conn.execute(
                """INSERT INTO supplier_invoice_lines (invoice_id, line_no, sku_hint, sku, item_name, unit_label, qty,
                   unit_price_excl_vat, vat_rate, vat_amount, line_total_excl_vat, line_total_incl_vat)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (internal_id, l["line_no"], l["sku_hint"], code_to_sku.get(l["sku_hint"]), l["item_name"],
                 l["unit_label"], l["qty"], l["unit_price_excl_vat"], l["vat_rate"], l["vat_amount"],
                 l["line_total_excl_vat"], l["line_total_incl_vat"]))
        n += 1
    return n


def verify(conn) -> dict:
    """Self-check the planted scenario; raises AssertionError if anything drifted."""
    q = lambda sql, *a: conn.execute(sql, a).fetchall()  # noqa: E731
    n_orders = q("SELECT COUNT(*) FROM sales_orders")[0][0]
    assert 1050 <= n_orders <= 1250, f"receipt count {n_orders} out of range"
    assert q("SELECT COUNT(*) FROM products")[0][0] == 40
    assert q("SELECT COUNT(DISTINCT category) FROM products")[0][0] == 7
    assert q("SELECT COUNT(*) FROM shifts")[0][0] == 42
    nz = q("SELECT shift_date, shift_type, variance_vnd FROM shifts WHERE variance_vnd != 0 ORDER BY shift_date")
    assert nz == [("2026-12-17", "morning", 45000), ("2026-12-20", "evening", -185000)], nz
    assert q("SELECT COUNT(*) FROM purchase_orders")[0][0] == 11
    assert q("SELECT COUNT(*) FROM supplier_invoices_xml")[0][0] == 10
    assert q("SELECT COUNT(*) FROM supplier_invoices_xml WHERE po_id='PO-2026-009'")[0][0] == 0
    st = dict(q("SELECT status, COUNT(*) FROM output_einvoices GROUP BY status"))
    assert st.get("REJECTED") == 2 and st.get("PENDING") == 3, st
    bad = q("""SELECT o.order_id FROM sales_orders o JOIN sales_lines l USING(order_id) GROUP BY o.order_id
               HAVING SUM(l.line_total_incl_vat) != MAX(o.total_incl_vat)""")
    assert not bad, "order header/line totals mismatch"
    win_start = (date.fromisoformat(config.DATA_END) - timedelta(days=config.VELOCITY_WINDOW_DAYS - 1)).isoformat()
    rows = q("""SELECT p.sku, p.stock_units, COALESCE(SUM(CASE WHEN o.order_date >= ? THEN l.qty_units END), 0)
                FROM products p LEFT JOIN sales_lines l ON l.sku = p.sku LEFT JOIN sales_orders o ON o.order_id = l.order_id
                GROUP BY p.sku""", win_start)
    risk, dead = [], []
    for sku, stock, sold in rows:
        vel = sold / config.VELOCITY_WINDOW_DAYS
        cover = stock / vel if vel else float("inf")
        if cover < 4.5:
            risk.append(sku)
        elif cover > config.DEAD_STOCK_DAYS:
            dead.append(sku)
        else:
            assert cover > 5, f"{sku} cover {cover:.2f} sits in the ambiguous 4.5-5 band"
    assert len(risk) == 6, f"expected 6 stockout risks, got {risk}"
    assert len(dead) == 5, f"expected 5 dead stock, got {dead}"
    masks = {pii_scrubber.mask_staff(s[0]) for s in STAFF}
    assert len(masks) == len(STAFF), "staff mask collision"
    return {"orders": n_orders, "risk": sorted(risk), "dead": sorted(dead)}


def main() -> dict:
    rng = random.Random(config.SEED)
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    if config.DB_PATH.exists():
        config.DB_PATH.unlink()
    if config.XML_DIR.exists():
        shutil.rmtree(config.XML_DIR)
    config.XML_DIR.mkdir(parents=True)

    products = build_products(rng)
    customers = make_customers(rng)
    orders, lines = generate_sales(rng, products, customers)
    shifts = build_shifts(orders)
    einvoices = build_output_einvoices(rng, orders)
    plant_stock(rng, products, lines, orders)
    pos, po_lines = build_purchase_orders(products)

    # Render supplier XML files to disk (anomalies applied), skipping PO-2026-009.
    sup_by_id = {s[0]: s for s in SUPPLIERS}
    inv_counter = {s[0]: rng.randint(120, 480) for s in SUPPLIERS}
    for po in pos:
        if po["po_id"] in PO_WITHOUT_XML:
            continue
        inv_counter[po["supplier_id"]] += rng.randint(3, 25)
        fname, data = render_invoice_xml(rng, inv_counter[po["supplier_id"]], po,
                                         [l for l in po_lines if l["po_id"] == po["po_id"]],
                                         products, sup_by_id[po["supplier_id"]])
        (config.XML_DIR / fname).write_bytes(data)

    conn = sqlite3.connect(config.DB_PATH)
    try:
        conn.executescript(SCHEMA)
        insert_rows(conn, "suppliers", [
            {"supplier_id": s[0], "name": s[1], "tax_code": s[2], "address": s[3], "lead_time_days": s[4],
             "risk_status": s[5], "invoice_symbol": s[6]} for s in SUPPLIERS])
        insert_rows(conn, "products", products)
        insert_rows(conn, "staff", [{"staff_id": s[0], "full_name": s[1], "phone": s[2], "role": s[3]} for s in STAFF])
        insert_rows(conn, "sales_orders", orders)
        insert_rows(conn, "sales_lines", lines)
        insert_rows(conn, "shifts", shifts)
        insert_rows(conn, "output_einvoices", einvoices)
        insert_rows(conn, "purchase_orders", pos)
        insert_rows(conn, "purchase_order_lines", po_lines)
        n_xml = ingest_xml_directory(conn, products)
        conn.executemany("INSERT INTO meta (key, value) VALUES (?, ?)", [
            ("seed", str(config.SEED)), ("data_start", config.DATA_START), ("data_end", config.DATA_END),
            ("store_name", config.STORE_NAME), ("branch_name", config.BRANCH_NAME), ("xml_files", str(n_xml)),
        ])
        conn.commit()
        summary = verify(conn)
    finally:
        conn.close()
    summary["xml_files"] = n_xml
    return summary


if __name__ == "__main__":
    s = main()
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"Seeded {config.DB_PATH} :: {s['orders']} receipts, {s['xml_files']} XML files")
    print(f"  stockout risks: {', '.join(s['risk'])}")
    print(f"  dead stock    : {', '.join(s['dead'])}")
