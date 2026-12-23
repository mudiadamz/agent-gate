"""The live demo's one endpoint: POST {"tool", "args", "failures"} -> what examples/policy.json
decides. failures: how often the same call failed just before (0 to 3). Nothing is kept."""
import json
import os
import sys
import tempfile
from http.server import BaseHTTPRequestHandler

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from agent_gate import Gate  # noqa: E402

MAX_BODY = 4000     # bytes
MAX_FAILURES = 3


def decide(tool, args, failures=0):
    with tempfile.TemporaryDirectory() as folder:
        log = os.path.join(folder, "audit.jsonl")
        gate = Gate(os.path.join(ROOT, "examples", "policy.json"), audit_log=log,
                    state_file=os.path.join(folder, "state.json"))
        for _ in range(failures):
            gate.record_failure(tool, args, "HTTP 503")
        got = gate.check(tool, args)
        with open(log, encoding="utf-8") as fh:
            line = json.loads(fh.read().splitlines()[-1])
    return {"outcome": got.outcome, "reason": got.reason, "log": line}


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 < size <= MAX_BODY:
                raise ValueError("size")
            asked = json.loads(self.rfile.read(size))
            tool, args, failures = asked["tool"], asked.get("args", {}), asked.get("failures", 0)
            if not isinstance(tool, str) or not isinstance(args, dict) or failures not in range(MAX_FAILURES + 1):
                raise ValueError("call")
        except (ValueError, KeyError, TypeError, AttributeError):
            return self.answer(400, {"error": 'send {"tool": "...", "args": {...}}'})
        self.answer(200, decide(tool, args, failures))

    def do_GET(self):
        self.answer(405, {"error": 'POST {"tool": "...", "args": {...}}'})

    def answer(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass
