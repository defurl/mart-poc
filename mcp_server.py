"""Pure-stdlib MCP (Model Context Protocol) stdio server for the Z-Mart Demo POC.

Transport: JSON-RPC 2.0, one JSON message per line on stdin/stdout. Logs go to stderr ONLY
(stdout is reserved for protocol messages).

Supported methods: initialize, notifications/initialized, ping, tools/list, tools/call
(plus no-op resources/list & prompts/list so strict clients don't error).

Swapping to FastMCP later is mechanical - every tool is a plain function in analytics.py::

    from mcp.server.fastmcp import FastMCP
    import analytics
    mcp = FastMCP("zmart-store-manager-poc")
    for name, fn in analytics.TOOL_FUNCS.items():
        mcp.tool(name=name)(fn)
    mcp.run()

Claude Code:  claude mcp add zmart-poc -- python D:\\CODE\\store-manager-poc\\mcp_server.py
"""
from __future__ import annotations

import json
import logging
import os
import sys
import traceback
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import analytics  # noqa: E402
import config  # noqa: E402

SUPPORTED_PROTOCOL_VERSIONS = ["2025-06-18", "2025-03-26", "2024-11-05"]
LATEST_PROTOCOL = SUPPORTED_PROTOCOL_VERSIONS[0]

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

log = logging.getLogger("zmart.mcp")


class RpcError(Exception):
    def __init__(self, code: int, message: str, data: Any = None):
        super().__init__(message)
        self.code, self.message, self.data = code, message, data


def _result(msg_id: Any, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _error(msg_id: Any, code: int, message: str, data: Any = None) -> dict:
    err = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": msg_id, "error": err}


def handle_initialize(params: dict) -> dict:
    requested = params.get("protocolVersion")
    version = requested if requested in SUPPORTED_PROTOCOL_VERSIONS else LATEST_PROTOCOL
    client = (params.get("clientInfo") or {}).get("name", "unknown")
    log.info("initialize from client=%s requested=%s -> %s", client, requested, version)
    return {
        "protocolVersion": version,
        "capabilities": {"tools": {}},
        "serverInfo": {"name": config.MCP_SERVER_NAME, "version": config.MCP_SERVER_VERSION},
        "instructions": ("Z-Mart Demo store-manager tools over SYNTHETIC POC data (read-only). All numbers are "
                         "computed deterministically; quote them rather than re-summing. Amounts are integer VND. "
                         "Gross margin is on an excl-VAT basis. Reorder sheets are drafts requiring owner approval."),
    }


def handle_tools_list(_params: dict) -> dict:
    return {"tools": [{"name": t["name"], "description": t["description"], "inputSchema": t["inputSchema"]}
                      for t in analytics.TOOL_SPECS]}


def handle_tools_call(params: dict) -> dict:
    name = params.get("name")
    args = params.get("arguments") or {}
    if not isinstance(name, str):
        raise RpcError(INVALID_PARAMS, "tools/call requires a string 'name'")
    if not isinstance(args, dict):
        raise RpcError(INVALID_PARAMS, "'arguments' must be an object")
    if name not in analytics.TOOL_FUNCS:
        raise RpcError(INVALID_PARAMS, f"Unknown tool: {name}")
    try:
        payload = analytics.call_tool(name, args)
        is_error = not payload.get("ok", False)
    except analytics.ToolArgumentError as exc:
        payload = {"ok": False, "tool": name, "error": "invalid_arguments", "message": str(exc), "pii_scrubbed": True}
        is_error = True
    except Exception as exc:  # noqa: BLE001 - tool failure is reported in-band per MCP spec
        log.error("tool %s failed: %s\n%s", name, exc, traceback.format_exc())
        payload = {"ok": False, "tool": name, "error": "tool_failed", "message": str(exc), "pii_scrubbed": True}
        is_error = True
    return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}], "isError": is_error}


METHODS = {
    "initialize": handle_initialize,
    "ping": lambda _p: {},
    "tools/list": handle_tools_list,
    "tools/call": handle_tools_call,
    "resources/list": lambda _p: {"resources": []},
    "prompts/list": lambda _p: {"prompts": []},
}


def handle_message(msg: Any) -> dict | None:
    """Handle one decoded JSON-RPC message. Returns a response dict, or None for notifications."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
        return _error(msg.get("id") if isinstance(msg, dict) else None, INVALID_REQUEST, "Invalid JSON-RPC 2.0 request")
    method = msg.get("method")
    is_notification = "id" not in msg
    msg_id = msg.get("id")
    if not isinstance(method, str):
        # Could be a client response to a server request - we never send any, so ignore.
        return None if is_notification or "result" in msg or "error" in msg else _error(msg_id, INVALID_REQUEST, "Missing method")
    if is_notification:
        if method == "notifications/initialized":
            log.info("client initialized")
        else:
            log.debug("notification %s ignored", method)
        return None
    handler = METHODS.get(method)
    if handler is None:
        return _error(msg_id, METHOD_NOT_FOUND, f"Method not found: {method}")
    params = msg.get("params") or {}
    if not isinstance(params, dict):
        return _error(msg_id, INVALID_PARAMS, "params must be an object")
    try:
        return _result(msg_id, handler(params))
    except RpcError as exc:
        return _error(msg_id, exc.code, exc.message, exc.data)
    except Exception as exc:  # noqa: BLE001
        log.error("internal error on %s: %s\n%s", method, exc, traceback.format_exc())
        return _error(msg_id, INTERNAL_ERROR, "Internal error")


def handle_line(line: str) -> list[dict]:
    line = line.strip()
    if not line:
        return []
    try:
        msg = json.loads(line)
    except json.JSONDecodeError as exc:
        return [_error(None, PARSE_ERROR, f"Parse error: {exc.msg}")]
    if isinstance(msg, list):  # JSON-RPC batch (older protocol revisions)
        if not msg:
            return [_error(None, INVALID_REQUEST, "Empty batch")]
        return [r for r in (handle_message(m) for m in msg) if r is not None]
    r = handle_message(msg)
    return [r] if r is not None else []


def serve(stdin=None, stdout=None) -> None:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    log.info("%s %s listening on stdio", config.MCP_SERVER_NAME, config.MCP_SERVER_VERSION)
    for raw in stdin:
        for resp in handle_line(raw):
            stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            stdout.flush()
    log.info("stdin closed, exiting")


def main() -> None:
    logging.basicConfig(stream=sys.stderr, level=os.environ.get("ZMART_MCP_LOG", "INFO"),
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    try:
        serve()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
