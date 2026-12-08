"""Exercise the release gate with the RAGFlow HTTP and SSE response shapes."""

import csv
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


SCRIPT = Path(__file__).resolve().parents[1] / "validate-ragflow-e2e.py"
COMMIT = "ce5fbafad95c95e3bc6cada125096192c3257810"
class CandidateHandler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, payload):
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.endswith("/version"):
            self.reply({"code": 0, "data": {"version": self.server.version}})
        elif self.path.endswith("/healthz"):
            self.reply({"status": "ok"})
        elif self.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<html><title>RAGFlow</title></html>")
        elif self.path.endswith("/chunks") and self.owner():
            self.reply({"code": 0, "data": {"chunks": [{"content": self.server.method}]}})

    def owner(self):
        if self.headers.get("Authorization") == "Bearer fake-owner-token":
            return True
        self.send_error(401)
        return False

    def do_POST(self):
        if not self.owner():
            return
        payload = self.rfile.read(int(self.headers["Content-Length"])).decode()
        if self.path.endswith("/documents"):
            self.server.source = re.search(r'filename="([^"]+)"', payload)[1]
            self.server.method = payload.split("\r\n\r\n", 1)[1].split("\r\n--")[0]
            self.reply({"code": 0, "data": [{"id": "uploaded-document"}]})
        elif self.path.endswith("/chunks"):
            if json.loads(payload) != {"document_ids": ["uploaded-document"]}:
                self.send_error(400)
                return
            self.reply({"code": 0, "data": {}})
        elif self.path.endswith("/run"):
            self.stream(json.loads(payload)["user_input"])

    def stream(self, prompt):
        filename = re.search(r"meridian-data-[0-9a-f]+\.csv", prompt)[0]
        with (self.server.csv_dir / filename).open(newline="") as csv_file:
            score = sum(int(row["reading"]) for row in csv.DictReader(csv_file)
                        if row["cohort"] == "blue")
        score *= int(re.search(r"multiply that sum by (\d+)", self.server.method)[1])
        events = [
            ("node_finished", {"component_type": "Retrieval", "outputs": {"chunks": [
                {"document_id": "uploaded-document", "content": self.server.method},
            ]}}),
            ("node_finished", {"component_type": "Agent", "outputs": {"tool_invocations": [
                {"tool_name": "run_python", "status": "success", "arguments": {"csv": filename},
                 "result": json.dumps({"ok": True, "stdout": f"{score}\n"})},
            ]}}),
            ("message_end", {}),
            ("workflow_finished", {"outputs": f"E2E_SCORE={score}\nE2E_SOURCE={self.server.source}"}),
        ]
        if self.server.mode == "no-python":
            events.pop(1)
        if self.server.mode == "wrong-source":
            events[-1][1]["outputs"] = f"E2E_SCORE={score}\nE2E_SOURCE=other.txt"
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for event, data in events:
            frame = json.dumps({"event": event, "data": data})
            self.wfile.write(f"data:{frame}\n\n".encode())
        if self.server.mode != "truncated":
            self.wfile.write(b"data:[DONE]\n\n")


class ValidateRagflowTest(unittest.TestCase):
    def run_gate(self, mode, version=f"v1.0.0-42-g{COMMIT[:9]}"):
        with tempfile.TemporaryDirectory() as tmp, ThreadingHTTPServer(
            ("127.0.0.1", 0), CandidateHandler
        ) as server:
            server.csv_dir = Path(tmp)
            server.version = version
            server.mode = mode
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                result = subprocess.run([
                    sys.executable, str(SCRIPT), "--base-url", f"http://127.0.0.1:{server.server_port}",
                    "--commit", COMMIT, "--dataset-id", "a" * 32, "--canvas-id", "b" * 32,
                    "--csv-dir", tmp,
                ], env={**os.environ, "RAGFLOW_E2E_AUTHORIZATION": "Bearer fake-owner-token"},
                    capture_output=True, text=True, timeout=10)
                self.assertEqual(list(server.csv_dir.iterdir()), [])
                if version == "v1.0.0":
                    self.assertFalse(hasattr(server, "method"), "wrong build uploaded a document")
                return result
            finally:
                server.shutdown()
                thread.join()

    def test_candidate_workflow_passes(self):
        result = self.run_gate("pass")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS retrieval", result.stdout)

    def test_answer_requires_completed_tool_trace_and_correct_source(self):
        for mode, detail in [
            ("no-python", "no successful run_python call"),
            ("truncated", "ended before [DONE]"),
            ("wrong-source", "expected score and source"),
        ]:
            with self.subTest(mode=mode):
                result = self.run_gate(mode)
                self.assertEqual(result.returncode, 1)
                self.assertIn(detail, result.stderr)

    def test_wrong_version_stops_before_upload(self):
        result = self.run_gate("pass", version="v1.0.0")
        self.assertEqual(result.returncode, 1)
        self.assertIn("expected revision", result.stderr)


if __name__ == "__main__":
    unittest.main()
