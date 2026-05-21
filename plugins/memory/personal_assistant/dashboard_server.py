#!/usr/bin/env python3
"""Simple HTTP server for the Hermes Memory Dashboard.

Usage:
    python plugins/memory/personal_assistant/dashboard_server.py [--port 8765]
"""

from __future__ import annotations

import json
import sys
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse


class DashboardHandler(BaseHTTPRequestHandler):
    provider = None

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        path = urlparse(self.path).path

        if path == "/" or path == "/index.html":
            dashboard_path = Path(__file__).parent.parent.parent.parent / "docs" / "dashboard.html"
            if dashboard_path.exists():
                self._serve_file(dashboard_path, "text/html")
            else:
                self._json({"error": "dashboard.html not found"}, 404)
        elif path == "/experience-lab.html":
            lab_path = Path(__file__).parent.parent.parent.parent / "docs" / "experience-lab.html"
            if lab_path.exists():
                self._serve_file(lab_path, "text/html")
            else:
                self._json({"error": "experience-lab.html not found"}, 404)
        elif path == "/api/memory":
            self._json({"error": "Use POST for API calls"}, 405)
        else:
            self._json({"error": "Not found"}, 404)

    def do_POST(self):
        if self.path == "/api/memory":
            try:
                length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(length).decode("utf-8")
                args = json.loads(body)

                if self.provider is None:
                    self._json({"success": False, "error": "Provider not initialized"}, 500)
                    return

                action = args.get("action", "")
                result = self.provider.handle_tool_call("memory", {
                    "action": action,
                    **{k: v for k, v in args.items() if k != "action"},
                })
                self._json(json.loads(result))
            except json.JSONDecodeError:
                self._json({"success": False, "error": "Invalid JSON"}, 400)
            except Exception:
                self._json({"success": False, "error": "Internal error"}, 500)
        else:
            self._json({"error": "Not found"}, 404)

    def _serve_file(self, path: Path, content_type: str):
        self.send_response(200)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.end_headers()
        self.wfile.write(path.read_bytes())

    def _json(self, data, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False, default=str).encode())


def main():
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 8765

    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
    hermes_home = Path.home() / ".hermes"
    storage_path = str(hermes_home / "plugins" / "personal_assistant" / "profile.db")

    prov = PersonalAssistantProvider(storage_path=storage_path)
    prov.initialize(session_id="dashboard", hermes_home=str(hermes_home), locale="zh")
    DashboardHandler.provider = prov

    server = HTTPServer(("127.0.0.1", port), DashboardHandler)
    print(f"Dashboard: http://localhost:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
