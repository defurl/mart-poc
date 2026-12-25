"""Central configuration for the Z-Mart Demo store-manager POC.

Pure constants only - no credentials, no API keys. Everything here is safe to commit.
"""
from __future__ import annotations

import os
from pathlib import Path

# --------------------------------------------------------------------------- paths
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "store.db"
XML_DIR = DATA_DIR / "misa_xml"
STATIC_DIR = BASE_DIR / "static"
TESTS_DIR = BASE_DIR / "tests"

# --------------------------------------------------------------------------- store metadata
STORE_NAME = "Z-Mart Demo"
BRANCH_NAME = "Cầu Giấy · POC Branch"
BUYER_COMPANY = "Công ty TNHH Z-Mart Demo"
BUYER_TAX_CODE = "0110999888"  # synthetic, not a real tax code
SOURCE_MODE = "synthetic_poc"

# --------------------------------------------------------------------------- server
HOST = "127.0.0.1"
PORT = int(os.environ.get("ZMART_POC_PORT", "8795"))

# --------------------------------------------------------------------------- data window
DATA_START = "2026-12-01"
DATA_END = "2026-12-21"
TODAY = "2026-12-22"  # the "story" date: data ends yesterday
SEED = 20261222

# --------------------------------------------------------------------------- business rules
VAT_RATES = (0, 8, 10)
CURRENCY = "VND"
VELOCITY_WINDOW_DAYS = 14
DEFAULT_DAYS_COVER = 5
DEAD_STOCK_DAYS = 45
MISSING_XML_GRACE_DAYS = 3
PRICE_TOLERANCE_PCT = 0.5  # unit price deviation (per base unit) tolerated before PRICE_SPIKE
OPENING_FLOAT_VND = 2_000_000

SHIFT_WINDOWS = {
    "morning": ("06:30", "14:30"),
    "evening": ("14:30", "22:30"),
}

# Demo-only salt for deterministic pseudonymisation. NOT a secret; a live deployment
# would load a per-tenant salt from a secure store.
PII_SALT = os.environ.get("ZMART_PII_SALT", "zmart-poc-demo-salt-2026")

# --------------------------------------------------------------------------- MCP
MCP_SERVER_NAME = "zmart-store-manager-poc"
MCP_SERVER_VERSION = "1.0.0"
PYTHON_EXE_HINT = r"C:\Users\zilus\AppData\Local\Programs\Python\Python312\python.exe"
MCP_SERVER_PATH_HINT = r"D:\CODE\store-manager-poc\mcp_server.py"
