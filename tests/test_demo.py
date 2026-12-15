import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from demo.access import invitation, save_invitation
from demo.data import download
from demo.history import RESULTS, render
from demo.provision import provision, EMBEDDING
from evaluation.compare import ARMS
from evaluation.setup import index_guides


class LocalAPI:
    """Minimal RAGFlow contract for first launch and reopening the same state."""

    def __init__(self):
        self.providers = set()
        self.models = []
        self.agents = {}
        self.defaults = {}

    def request(self, path, body):
        self.auth_path = path
        result = io.BytesIO(b'{"code":0,"data":{}}')
        result.headers = {"Authorization": "local-test"}
        return result

    def api(self, path, body=None, method=None):
        if path == "/models":
            return self.models
        if path == "/providers" and method == "PUT":
            self.providers.add(body["provider_name"])
            return
        if path.startswith("/providers/"):
            if path.split("/")[2] not in self.providers:
                raise AssertionError("provider not enabled")
            if method != "PUT":
                for model in body["model_info"]:
                    name = model["model_name"]
                    self.models.append(dict(provider_name=path.split("/")[2], name=name, model_id=name))
            return
        if path == "/models/default" and method == "PATCH":
            self.defaults[body["model_type"]] = body["model_id"]
            return
        if path == "/agents":
            key = str(len(self.agents)+1)*32
            self.agents[key] = body
            return {"id": key}
        if path.startswith("/agents/"):
            return self.agents[path.split("/")[-1]]
        if path.startswith("/datasets/guides/documents?"):
            return {"docs": []}
        raise AssertionError(path)


class DemoTests(unittest.TestCase):
    @patch("evaluation.setup.time.sleep")
    def test_first_index_not_ready(self, sleep):
        client = Mock()
        client.upload.side_effect = ["a", "b", "c", "d"]
        client.api.side_effect = [
            {"id": "test"}, {}, HTTPError("/chunks", 500, "pending", {}, io.BytesIO()),
            *[{"chunks": ["ready"]} for _ in range(4)],
        ]
        self.assertEqual(index_guides(client), "test")
        sleep.assert_called_once_with(2)
        self.assertEqual(client.upload.call_count, 4)

    @patch("demo.data.fetch")
    def test_publisher_redirect(self, fetch):
        url = "https://drive.google.com/uc?export=download&id=example"
        fetch.side_effect = [f"<meta content=0; url='{url}'>".encode(), b"%PDF-1.5%%EOF"]
        self.assertEqual(download("ISLP-python.pdf"), b"%PDF-1.5%%EOF")
        fetch.assert_called_with(url)

    def test_private_invitation_cache(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "invitation.json"
            for value in ("first", "renewed"):
                save_invitation(path, {"api_key": value})
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                self.assertEqual(json.loads(path.read_text()), {"api_key": value})

    def test_invitation(self):
        url = "https://orchard.example.workers.dev"
        self.assertEqual(invitation(url+"#"+'a'*64)["base_url"], url+"/v1")
        for bad in ("gsk_example", "http://localhost", url+".other.com#"+"a"*64):
            with self.assertRaises(ValueError):
                invitation(bad)

    @patch("demo.provision.index_guides", return_value="guides")
    def test_create_and_resume(self, index):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            state = base / "state"
            state.mkdir()
            (base/"invitation.json").write_text('{"api_key":"test-only"}')
            client = LocalAPI()
            ids = provision(client, state, base, 11434)
            self.assertEqual(client.auth_path, "/api/v1/users")
            self.assertEqual(client.defaults, {"chat": ARMS["20b"], "embedding": EMBEDDING})
            self.assertEqual(ids, provision(client, state, base, 11434))
            self.assertEqual(client.auth_path, "/api/v1/auth/login")
            self.assertEqual(len(client.agents), 3)
            index.assert_called_once()
            self.assertNotIn("test-only", (base/"session.json").read_text())

    def test_history_and_failure(self):
        page = render()
        self.assertIn("SOURCE=orchard-bootstrap.txt", page)
        self.assertEqual(page.count('"outcome": "workflow_error"'), 6)
        self.assertNotIn("/*RECORDS*/", page)
        self.assertNotIn("canvases", json.loads((RESULTS/"manifest.json").read_text()))

    def test_launcher_rejects_unknown_option(self):
        run = subprocess.run(["bash", "demo.sh", "--invalid"], capture_output=True)
        self.assertEqual(run.returncode, 2)
