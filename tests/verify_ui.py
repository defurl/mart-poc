"""Headless Chrome UI verification & screenshot capture for Z-Mart Demo POC.

Runs completely on Python 3.12 stdlib + installed Google Chrome (or Edge).
1. Verifies static/ files exist, have zero external CDN URLs, and pass `node --check`.
2. Serves the real web_server.py on an ephemeral loopback port (port 0).
3. Verifies static routes serve HTTP 200 and `/` matches static/index.html.
4. Captures desktop (1440px) & mobile (430px) PNG screenshots for every view,
   drawer, modal, EN/VI toggle, and live Manager AI Chat tool trace into screenshots/.
5. Runs --dump-dom on each view checking data-app-ready="true", zero data-app-error,
   and key rendered text markers.
6. Writes screenshots/verify_report.json and exits non-zero on any failure.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

import config  # noqa: E402
import web_server  # noqa: E402

STATIC_DIR = config.STATIC_DIR
SHOTS_DIR = BASE_DIR / "screenshots"

CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]

NODE_CANDIDATES = [
    shutil.which("node"),
    r"C:\Program Files\nodejs\node.exe",
]

VIEWS = [
    {
        "name": "01_overview_desktop.png",
        "hash": "#overview",
        "w": 1440,
        "h": 1120,
        "must_contain": ["Z-Mart Demo", "POC", "PO-2026-003"],
    },
    {
        "name": "02_overview_vi_desktop.png",
        "hash": "#overview?lang=vi",
        "w": 1440,
        "h": 1120,
        "must_contain": ["Z-Mart Demo", "Tổng quan"],
    },
    {
        "name": "03_sales_shifts_desktop.png",
        "hash": "#sales?days=21",
        "w": 1440,
        "h": 1220,
        "must_contain": ["staff_", "VAT", "185"],
    },
    {
        "name": "04_inventory_reorder_desktop.png",
        "hash": "#inventory",
        "w": 1440,
        "h": 1280,
        "must_contain": ["thùng", "CSV"],
    },
    {
        "name": "05_invoices_drawer_compare_desktop.png",
        "hash": "#invoices?open=PO-2026-003",
        "w": 1440,
        "h": 1060,
        "must_contain": ["PO-2026-003", "Coca-Cola"],
    },
    {
        "name": "06_invoices_drawer_xml_desktop.png",
        "hash": "#invoices?open=PO-2026-007&tab=xml",
        "w": 1440,
        "h": 1060,
        "must_contain": ["PO-2026-007", "HDon"],
    },
    {
        "name": "07_chat_tool_trace_desktop.png",
        "hash": "#chat?prompt=Any+supplier+overcharging+us%3F",
        "w": 1440,
        "h": 1100,
        "must_contain": ["reconcile_invoices", "PO-2026-003"],
    },
    {
        "name": "08_mcp_modal_desktop.png",
        "hash": "#overview?mcp=1",
        "w": 1440,
        "h": 980,
        "must_contain": ["mcp_server.py", "zmart-store-manager-poc"],
    },
    {
        "name": "09_overview_mobile.png",
        "hash": "#overview",
        "w": 430,
        "h": 950,
        "must_contain": ["Z-Mart Demo"],
    },
]


def find_browser() -> str:
    for path in CHROME_CANDIDATES:
        if path and Path(path).exists():
            return path
    found = shutil.which("chrome") or shutil.which("msedge")
    if found:
        return found
    raise RuntimeError("No Chrome or Edge executable found on this machine.")


def find_node() -> str | None:
    for path in NODE_CANDIDATES:
        if path and Path(path).exists():
            return path
    return None


def check_static_files() -> dict:
    files = {}
    external_urls = []
    for fname in ["index.html", "styles.css", "app.js", "claude_desktop_config.json"]:
        p = STATIC_DIR / fname
        if not p.exists():
            raise FileNotFoundError(f"Missing required static file: {p}")
        text = p.read_text(encoding="utf-8")
        files[fname] = p.stat().st_size
        for m in re.findall(r"https?://[^\s\"'<>)]+", text):
            if "www.w3.org/2000/svg" not in m:
                external_urls.append({"file": fname, "url": m})
    node_check = {"ran": False, "ok": None, "stderr": ""}
    node_exe = find_node()
    if node_exe:
        proc = subprocess.run(
            [node_exe, "--check", str(STATIC_DIR / "app.js")],
            capture_output=True,
            text=True,
            timeout=15,
        )
        node_check = {
            "ran": True,
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stderr": (proc.stderr or "").strip(),
        }
    return {"files": files, "external_urls": external_urls, "node_check": node_check}


def check_http_routes(port: int) -> dict:
    base = f"http://127.0.0.1:{port}"
    results = {}
    for route in ["/", "/static/styles.css", "/static/app.js", "/static/claude_desktop_config.json"]:
        with urllib.request.urlopen(base + route, timeout=10) as resp:
            body = resp.read()
            entry = {
                "status": resp.status,
                "content_type": resp.headers.get("Content-Type", ""),
                "bytes": len(body),
            }
            if route == "/":
                entry["matches_index_html"] = (body == (STATIC_DIR / "index.html").read_bytes())
            results[route] = entry
    return results


def run_chrome_for_view(browser: str, port: int, view: dict) -> dict:
    url = f"http://127.0.0.1:{port}/{view['hash']}"
    shot_path = SHOTS_DIR / view["name"]
    base_flags = [
        browser,
        "--headless=new",
        "--disable-gpu",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--disable-background-networking",
        "--hide-scrollbars",
        "--virtual-time-budget=12000",
        "--run-all-compositor-stages-before-draw",
        f"--window-size={view['w']},{view['h']}",
    ]
    res = {
        "name": view["name"],
        "url": view["hash"],
        "window": f"{view['w']}x{view['h']}",
        "screenshot_ok": False,
        "screenshot_bytes": 0,
        "app_ready": None,
        "app_error": None,
        "missing_markers": [],
        "ok": False,
        "error": None,
    }
    with tempfile.TemporaryDirectory(prefix="zmart_chrome_") as profile_dir:
        try:
            # 1) Capture screenshot
            p_shot = subprocess.run(
                base_flags + [f"--user-data-dir={profile_dir}", f"--screenshot={shot_path}", url],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=45,
            )
            if shot_path.exists() and shot_path.stat().st_size > 1000:
                res["screenshot_ok"] = True
                res["screenshot_bytes"] = shot_path.stat().st_size
            else:
                res["error"] = f"screenshot missing/small (rc={p_shot.returncode}): {p_shot.stderr[:300]}"

            # 2) Dump DOM to inspect ready/error sentinel attributes & content
            p_dom = subprocess.run(
                base_flags + [f"--user-data-dir={profile_dir}", "--dump-dom", url],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=45,
            )
            dom = p_dom.stdout or ""
            body_m = re.search(r"<body\b[^>]*>", dom, re.IGNORECASE)
            body_tag = body_m.group(0) if body_m else ""
            ready_m = re.search(r'data-app-ready="([^"]*)"', body_tag)
            err_m = re.search(r'data-app-error="([^"]*)"', body_tag)
            res["app_ready"] = ready_m.group(1) if ready_m else None
            res["app_error"] = err_m.group(1) if err_m else None

            missing = [m for m in view["must_contain"] if m not in dom]
            res["missing_markers"] = missing
            res["ok"] = (
                res["screenshot_ok"]
                and res["app_ready"] == "true"
                and not res["app_error"]
                and not missing
            )
        except Exception as exc:  # noqa: BLE001
            res["error"] = f"{type(exc).__name__}: {exc}"
    return res


def main() -> int:
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    report: dict = {}

    static_info = check_static_files()
    report["static"] = static_info
    print("=== Static Check ===")
    print(json.dumps(static_info, ensure_ascii=False, indent=2))

    if static_info["node_check"]["ran"] and not static_info["node_check"]["ok"]:
        print("FAIL: JS syntax error detected by node --check")
        (SHOTS_DIR / "verify_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return 2

    if static_info["external_urls"]:
        print("WARN: External URLs found in static/:", static_info["external_urls"])

    browser = find_browser()
    report["browser"] = browser

    srv = web_server.create_server("127.0.0.1", 0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        http_info = check_http_routes(port)
        report["http"] = http_info
        print("\n=== HTTP Route Check ===")
        print(json.dumps(http_info, ensure_ascii=False, indent=2))

        print(f"\n=== Headless Chrome Capture ({len(VIEWS)} views via {Path(browser).name}) ===")
        view_results = []
        with ThreadPoolExecutor(max_workers=2) as pool:
            futs = [pool.submit(run_chrome_for_view, browser, port, v) for v in VIEWS]
            for fut in as_completed(futs):
                view_results.append(fut.result())
        view_results.sort(key=lambda r: r["name"])
        report["views"] = view_results

        for r in view_results:
            status = "PASS" if r["ok"] else "FAIL"
            print(
                f"[{status}] {r['name']:40} {r['screenshot_bytes']:>7} B  "
                f"ready={r['app_ready']}  err={r['app_error']}  missing={r['missing_markers']}"
            )
            if r["error"]:
                print(f"       error: {r['error']}")

        all_ok = (
            all(r["ok"] for r in view_results)
            and http_info["/"]["matches_index_html"]
            and not static_info["external_urls"]
            and (not static_info["node_check"]["ran"] or static_info["node_check"]["ok"])
        )
        report["all_ok"] = all_ok
        (SHOTS_DIR / "verify_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"\nALL_OK={all_ok} | report saved to screenshots/verify_report.json")
        return 0 if all_ok else 1
    finally:
        srv.shutdown()
        srv.server_close()


if __name__ == "__main__":
    raise SystemExit(main())
