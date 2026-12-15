"""Loopback HTTP and workflow streaming shared by RAGFlow checks."""

from getpass import getpass
import json
import os
import secrets
import sys
import time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class ValidationError(Exception):
    pass


class RejectRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Ragflow:
    def __init__(self, base_url, authorization):
        self.base_url = base_url
        self.authorization = authorization
        self.opener = build_opener(ProxyHandler({}), RejectRedirect())

    def request(self, path, *, body=None, content_type="application/json", timeout=30, method=None):
        headers = {"Content-Type": content_type}
        if self.authorization:
            headers["Authorization"] = self.authorization
        data = json.dumps(body).encode() if isinstance(body, dict) else body
        return self.opener.open(Request(self.base_url + path, data=data, headers=headers, method=method),
                                timeout=timeout)

    def read(self, path, **kwargs):
        with self.request(path, **kwargs) as response:
            return json.load(response)

    def api(self, path, **kwargs):
        payload = self.read("/api/v1" + path, **kwargs)
        if payload.get("code") != 0:
            raise ValidationError(f"{path} returned RAGFlow error code {payload.get('code')!r}")
        return payload.get("data")

    def upload(self, dataset, filename, method):
        boundary = "ragflow-e2e-" + secrets.token_hex(16)
        binary = isinstance(method, bytes)
        mime = "application/pdf" if binary else "text/plain"
        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            f"Content-Type: {mime}\r\n\r\n"
        ).encode() + (method if binary else method.encode()) + f"\r\n--{boundary}--\r\n".encode()
        files = self.api(f"/datasets/{dataset}/documents", body=body,
                         content_type=f"multipart/form-data; boundary={boundary}")
        if not isinstance(files, list) or len(files) != 1 or not files[0].get("id"):
            raise ValidationError("upload did not return one document ID")
        return files[0]["id"]


def stream_events(response, deadline):
    if response.headers.get_content_type() != "text/event-stream":
        raise ValidationError("workflow did not return an event stream (check owner authorization)")
    lines = []
    while time.monotonic() < deadline:
        raw = response.readline(1024 * 1024)
        if not raw:
            raise ValidationError("workflow stream ended before [DONE]")
        if not raw.endswith(b"\n"):
            raise ValidationError("workflow returned an incomplete or oversized event line")
        line = raw.decode("utf-8").rstrip("\r\n")
        if line.startswith("data:"):
            lines.append(line[5:].removeprefix(" "))
        elif not line and lines:
            data = "\n".join(lines)
            if data == "[DONE]":
                return
            yield json.loads(data)
            lines.clear()
    raise ValidationError("workflow stream exceeded the run timeout")


def check_origin(parser, base_url):
    url = urlsplit(base_url)
    if (url.scheme != "http" or url.hostname not in {"localhost", "127.0.0.1", "::1"}
            or url.username is not None or url.password is not None or url.path not in {"", "/"}
            or url.query or url.fragment):
        parser.error("--base-url must be an HTTP loopback origin")


def owner_authorization():
    authorization = os.environ.get("RAGFLOW_E2E_AUTHORIZATION", "").strip()
    if not authorization and sys.stdin.isatty():
        authorization = getpass("Workflow owner's Authorization header: ").strip()
    if not authorization:
        raise ValidationError("owner authorization is required")
    return authorization


def run_workflow(ragflow, canvas_id, prompt, timeout):
    deadline = time.monotonic() + timeout
    with ragflow.request(f"/api/v1/agents/{canvas_id}/run",
                         body={"user_input": prompt}, timeout=timeout) as response:
        yield from stream_events(response, deadline)


def document_names(client, nodes):
    """Resolve the minimal document_id-only chunks emitted by the Go Retrieval tool."""
    names = {}
    for node in nodes:
        if node["component_name"].lower() != "retrieval":
            continue
        params = node["params"]
        for dataset in params.get("dataset_ids") or params.get("kb_ids") or []:
            page = 1
            seen = set()
            while True:
                data = client.api(f"/datasets/{dataset}/documents?page_size=100&page={page}")
                docs = {doc["id"]: doc["name"] for doc in data["docs"]}
                if docs.keys() & seen:
                    raise ValidationError("document pagination returned duplicate IDs")
                names.update(docs)
                seen.update(docs)
                if not docs or len(seen) >= data.get("total", len(seen)):
                    break
                page += 1
    return names
