"""Loopback-only, in-memory browser fixture for ONES batch development."""
import argparse
import base64
from http.server import BaseHTTPRequestHandler, HTTPServer
from hmac import compare_digest
import io
import json
from pathlib import Path
import secrets
import sys
import webbrowser

MODULE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(MODULE_DIR.parent))
from batch_preview import proposals
from plan import CASE_FEED_SCHEMA

TICKETS = {"DEMO-101": "SAMPLE-101", "DEMO-102": "SAMPLE-102"}
OWNER = "fixture-owner"


def import_feed(payload, kind):
    if kind == "json":
        return json.loads(payload)
    if kind != "xlsx":
        raise ValueError("Unsupported input format")
    from openpyxl import load_workbook
    with io.BytesIO(payload) as source:
        book = load_workbook(source, read_only=True, data_only=True)
        try:
            rows = iter(book.active.values)
            if next(rows, None) != ("localCaseId", "sourceTicketKey", "remarks"):
                raise ValueError("Unexpected synthetic Excel headers")
            cases = [dict(zip(("localCaseId", "sourceTicketKey", "remarks"), row),
                          caseStatus="CONFIRMED_REAL_CASE") for row in rows]
        finally:
            book.close()
    return {"schema": CASE_FEED_SCHEMA, "complete": True,
            "exportedCaseCount": len(cases), "cases": cases}


class Fixture:
    def __init__(self):
        self.rows = {key: {"owner": OWNER, "revision": 0, "rootCause": ""} for key in TICKETS}
        self.pending = None

    def preview(self, payload, kind):
        source = proposals(import_feed(payload, kind))
        if set(source) != set(TICKETS.values()) or any(
            len(values) != 1 or not values[0] for values in source.values()
        ):
            raise ValueError("The fixture requires two unique, substantiated synthetic cases")
        rows = [
            {"id": key, **current, "desired": source[TICKETS[key]][0]}
            for key, current in self.rows.items() if not current["rootCause"]
        ]
        plan = secrets.token_urlsafe(24)
        self.pending = (plan, rows)
        return {"plan": plan, "rows": rows}

    def save(self, supplied):
        pending = self.pending
        if not pending or supplied != {"plan": pending[0]}:
            raise ValueError("The plan is stale or already used")
        self.pending = None
        rows = pending[1]
        if not rows or any(
            self.rows[row["id"]] != {key: row[key] for key in ("owner", "revision", "rootCause")}
            for row in rows
        ):
            raise ValueError("The fixture changed after preview")
        for row in rows:
            self.rows[row["id"]]["rootCause"] = row["desired"]
            self.rows[row["id"]]["revision"] += 1
        return {"saved": len(rows)}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def respond(self, status, payload, mime="application/json; charset=utf-8", challenge=False):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        if challenge:
            self.send_header("WWW-Authenticate", 'Basic realm="Local synthetic ONES"')
        self.end_headers()
        self.wfile.write(payload if isinstance(payload, bytes) else json.dumps(payload).encode())

    def allowed(self):
        if self.headers.get("Host") != self.server.host:
            self.respond(403, {"error": "Invalid fixture host"})
            return False
        if self.command == "POST" and self.headers.get("Origin") != "http://" + self.server.host:
            self.respond(403, {"error": "Invalid fixture origin"})
            return False
        if not compare_digest(self.headers.get("Authorization", ""), self.server.authentication):
            self.respond(401, {"error": "Fixture authentication required"}, challenge=True)
            return False
        return True

    def do_GET(self):
        if not self.allowed():
            return
        if self.path == "/api/readback":
            self.respond(200, self.server.fixture.rows)
        elif self.path in ("/", "/adapter.js"):
            index = self.path == "/"
            self.respond(200, (MODULE_DIR / ("index.html" if index else "adapter.js")).read_bytes(),
                         "text/html; charset=utf-8" if index else "text/javascript; charset=utf-8")
        else:
            self.respond(404, {"error": "Unknown fixture route"})

    def do_POST(self):
        if not self.allowed():
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 512_000:
                raise ValueError("Invalid payload size")
            payload = self.rfile.read(size)
            if self.path in ("/api/preview/json", "/api/preview/xlsx"):
                result = self.server.fixture.preview(payload, self.path.rsplit("/", 1)[1])
            elif self.path == "/api/save":
                result = self.server.fixture.save(json.loads(payload))
            else:
                self.respond(404, {"error": "Unknown fixture route"})
                return
        except Exception:
            self.respond(400, {"error": "Fixture rejected the request. Refresh to verify state before retrying."})
            return
        self.respond(200, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    password = secrets.token_urlsafe(18)
    with HTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.host = f"127.0.0.1:{server.server_port}"
        server.authentication = "Basic " + base64.b64encode(f"fixture:{password}".encode()).decode()
        server.fixture = Fixture()
        address = "http://" + server.host
        print(f"{address} fixture {password}", flush=True)
        if args.open:
            webbrowser.open(address)
        server.serve_forever()


if __name__ == "__main__":
    main()
