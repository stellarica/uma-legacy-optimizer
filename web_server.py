#!/usr/bin/env python3
"""
Optional local web server for Uma Legacy Optimizer Web UI.
Zero external web dependencies (uses Python stdlib http.server only).

Usage:
  python web_server.py --data-dir /path/to/umadump/dump_out --open

Benefits over static GitHub Pages (Pyodide) mode:
  - Auto-reads your local umadump JSONs & Steam/Proton master.mdb
  - Full live uma.moe borrow search using your local .env (no browser CORS limits)
  - Instant native Python execution
"""

from __future__ import annotations

import argparse
import json
import traceback
import webbrowser
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import web_bridge

REPO_ROOT = Path(__file__).resolve().parent
APP_DIR = REPO_ROOT / "docs" / "app"


class OptimizerHTTPHandler(SimpleHTTPRequestHandler):
    data_dir: Path = Path(".")
    master_mdb: str = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(APP_DIR), **kwargs)

    def log_message(self, fmt: str, *args: Any) -> None:
        # Compact access log
        print(f"[web] {self.address_string()} - {fmt % args}")

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/health":
            try:
                info = web_bridge.inspect_account(self.data_dir, self.master_mdb)
                self._send_json(HTTPStatus.OK, {
                    "ok": True,
                    "mode": "local",
                    "data_dir": str(self.data_dir),
                    **info,
                })
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {
                    "ok": False,
                    "mode": "local",
                    "error": f"Failed to inspect data_dir '{self.data_dir}': {exc}",
                })
            return

        if parsed.path == "/api/account":
            try:
                info = web_bridge.inspect_account(self.data_dir, self.master_mdb)
                self._send_json(HTTPStatus.OK, {"ok": True, **info})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
            return

        super().do_GET()

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/api/run":
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Unknown endpoint"})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length) if length > 0 else b"{}"
            params = json.loads(body.decode("utf-8"))
            if not isinstance(params, dict):
                raise ValueError("JSON body must be an object.")
            params["data_dir"] = str(self.data_dir)
            if self.master_mdb:
                params["master_mdb"] = self.master_mdb
            result = web_bridge.run_optimizer(params)
            self._send_json(HTTPStatus.OK, {"ok": True, **result})
        except Exception as exc:
            traceback.print_exc()
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})


def main() -> None:
    p = argparse.ArgumentParser(description="Local companion web server for Uma Legacy Optimizer")
    p.add_argument("--data-dir", default=".", help="Directory containing umadump JSON exports")
    p.add_argument("--master-mdb", default="", help="Optional explicit path to master.mdb")
    p.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    p.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    p.add_argument("--open", action="store_true", help="Open the UI in your default browser")
    args = p.parse_args()

    if not APP_DIR.exists():
        raise SystemExit(f"Web UI directory not found: {APP_DIR}")

    OptimizerHTTPHandler.data_dir = Path(args.data_dir).expanduser().resolve()
    OptimizerHTTPHandler.master_mdb = args.master_mdb

    url = f"http://{args.host}:{args.port}/"
    print(f"Uma Legacy Optimizer Web UI (Local Native Mode)")
    print(f"  URL      : {url}")
    print(f"  Data dir : {OptimizerHTTPHandler.data_dir}")
    print("  Press Ctrl+C to stop.\n")

    server = ThreadingHTTPServer((args.host, args.port), OptimizerHTTPHandler)
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
