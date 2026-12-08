"""Check document ingestion and dataframe execution on a candidate RAGFlow stack."""

import argparse
import csv
from getpass import getpass
import http.client
import json
import os
from pathlib import Path
import re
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

    def request(self, path, *, body=None, content_type="application/json", timeout=30):
        headers = {"Content-Type": content_type}
        if self.authorization:
            headers["Authorization"] = self.authorization
        data = json.dumps(body).encode() if isinstance(body, dict) else body
        return self.opener.open(Request(self.base_url + path, data=data, headers=headers),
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
        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            f"Content-Type: text/plain\r\n\r\n{method}\r\n--{boundary}--\r\n"
        ).encode()
        files = self.api(f"/datasets/{dataset}/documents", body=body,
                         content_type=f"multipart/form-data; boundary={boundary}")
        if not isinstance(files, list) or len(files) != 1 or not files[0].get("id"):
            raise ValidationError("upload did not return one document ID")
        return files[0]["id"]


def check_build(ragflow, commit):
    version = ragflow.api("/system/version")["version"]
    suffix = re.search(r"(?:^|-g)([0-9a-f]{7,40})$", version)
    if not suffix or not commit.startswith(suffix[1]):
        raise ValidationError(f"server reports {version!r}, expected revision {commit}")
    if ragflow.read("/api/v1/system/healthz").get("status") != "ok":
        raise ValidationError("RAGFlow dependency health check did not report ok")
    with ragflow.request("/") as response:
        page = response.read(256 * 1024).lower()
        if response.headers.get_content_type() != "text/html" or b"ragflow" not in page:
            raise ValidationError("candidate web service did not serve the RAGFlow page")
    print(f"PASS candidate version, dependency health and web page ({version})", flush=True)


def wait_for_chunks(ragflow, dataset, document, marker, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        data = ragflow.api(
            f"/datasets/{dataset}/documents/{document}/chunks",
            timeout=max(0.1, min(20, deadline - time.monotonic())),
        )
        if any(marker in json.dumps(chunk) for chunk in data.get("chunks", [])):
            return
        time.sleep(min(2, max(0, deadline - time.monotonic())))
    raise ValidationError(f"indexed chunks for document {document} did not contain the method marker")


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


def validate_events(events, marker, doc_id, source, csv_name, expected):
    retrieved = False
    executed = False
    message_ended = False
    answer = ""
    for frame in events:
        event = frame.get("event")
        if frame.get("code", 0) != 0 or event in {"error", "cancelled", "waiting_for_user"}:
            raise ValidationError(f"workflow failed or paused ({event or frame.get('code')})")
        data = frame.get("data") or {}
        if event == "node_finished":
            if data.get("error"):
                raise ValidationError(f"workflow node failed ({data.get('component_type')})")
            outputs = data.get("outputs") or {}
            if data.get("component_type", "").lower() == "retrieval":
                chunks = outputs.get("chunks") or outputs.get("json") or []
                retrieved |= any(
                    (chunk.get("document_id") or chunk.get("doc_id")) == doc_id
                    and marker in (chunk.get("content") or chunk.get("content_with_weight") or "")
                    for chunk in chunks
                )
            for call in outputs.get("tool_invocations", []):
                if (call.get("tool_name") != "run_python" or call.get("status") != "success"
                        or call.get("arguments", {}).get("csv") != csv_name):
                    continue
                result = json.loads(call["result"])
                if result.get("ok") is True and result.get("stdout", "").strip() == str(expected):
                    executed |= retrieved
        elif event == "message_end":
            message_ended = True
        elif event == "workflow_finished":
            outputs = data.get("outputs")
            answer = outputs.get("content", "") if isinstance(outputs, dict) else outputs
    if not retrieved:
        raise ValidationError("the Retrieval node did not return evidence from this run's document")
    if not executed:
        raise ValidationError("no successful run_python call returned the expected score after retrieval")
    if (not message_ended or not isinstance(answer, str)
            or not re.search(rf"^E2E_SCORE\s*=\s*{expected}\s*$", answer, re.M)
            or not re.search(rf"^E2E_SOURCE\s*=\s*{re.escape(source)}\s*$", answer, re.M)):
        raise ValidationError("final answer did not report the expected score and source")
    print(f"PASS retrieval → run_python → answer (score {expected}, source {source})", flush=True)


def validate(ragflow, args):
    run_id = secrets.token_hex(8)
    marker = f"meridian-{run_id}"
    source = f"meridian-method-{run_id}.txt"
    csv_path = args.csv_dir / f"meridian-data-{run_id}.csv"
    multiplier = secrets.randbelow(8) + 3
    values = [secrets.randbelow(800) + 100 for _ in range(4)]
    expected = (values[0] + values[2]) * multiplier
    method = (
        f"Meridian calibration procedure {marker}.\n"
        f"Select all rows whose cohort is blue, sum their reading values, "
        f"then multiply that sum by {multiplier}. Report the resulting integer.\n"
        f"For source attribution, the filename of this procedure is {source}.\n"
    )
    output = csv_path.open("x", newline="")
    try:
        with output:
            writer = csv.writer(output)
            writer.writerow(["cohort", "reading"])
            writer.writerows(zip(["blue", "red", "blue", "red"], values))
        document = ragflow.upload(args.dataset_id, source, method)
        print(f"Uploaded synthetic method {source} as document {document}", flush=True)
        ragflow.api(f"/datasets/{args.dataset_id}/chunks", body={"document_ids": [document]})
        wait_for_chunks(ragflow, args.dataset_id, document, marker, args.index_timeout)
        print("PASS upload, parsing and searchable chunks", flush=True)
        prompt = (
            f"Find the Meridian calibration procedure {marker} in the methods dataset. "
            f"Apply that procedure to {csv_path.name}. Use run_python on the selected CSV "
            "and have Python print only the resulting integer. In your final answer use two "
            "plain text lines: E2E_SCORE=<integer> and E2E_SOURCE=<exact method filename>."
        )
        deadline = time.monotonic() + args.run_timeout
        with ragflow.request(f"/api/v1/agents/{args.canvas_id}/run",
                             body={"user_input": prompt}, timeout=args.run_timeout) as response:
            validate_events(stream_events(response, deadline), marker, document, source,
                            csv_path.name, expected)
    finally:
        csv_path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True, help="Loopback URL of the candidate stack")
    parser.add_argument("--commit", required=True, help="Full Git SHA of the candidate app build")
    parser.add_argument("--dataset-id", required=True, help="Disposable validation methods dataset")
    parser.add_argument("--canvas-id", required=True, help="Owner's validation Workflow draft")
    parser.add_argument("--csv-dir", type=Path, required=True, help="Candidate runner's CSV directory")
    parser.add_argument("--index-timeout", type=int, default=180)
    parser.add_argument("--run-timeout", type=int, default=180)
    args = parser.parse_args()
    url = urlsplit(args.base_url)
    if (url.scheme != "http" or url.hostname not in {"localhost", "127.0.0.1", "::1"}
            or url.username is not None or url.password is not None or url.path not in {"", "/"}
            or url.query or url.fragment):
        parser.error("--base-url must be an HTTP loopback origin")
    if not re.fullmatch(r"[0-9a-f]{40}", args.commit):
        parser.error("--commit must be a full lowercase Git SHA")
    if any(not re.fullmatch(r"[0-9a-f]{32}", x) for x in (args.dataset_id, args.canvas_id)):
        parser.error("dataset and canvas IDs must each be 32 lowercase hexadecimal characters")
    if min(args.index_timeout, args.run_timeout) <= 0:
        parser.error("timeouts must be positive")
    stage = "candidate preflight"
    try:
        ragflow = Ragflow(args.base_url.rstrip("/"), None)
        check_build(ragflow, args.commit)
        authorization = os.environ.get("RAGFLOW_E2E_AUTHORIZATION", "").strip()
        if not authorization and sys.stdin.isatty():
            authorization = getpass("Workflow owner's Authorization header: ").strip()
        ragflow.authorization = authorization
        if not ragflow.authorization:
            raise ValidationError("owner authorization is required")
        stage = "ingestion and workflow"
        validate(ragflow, args)
    except (ValidationError, OSError, http.client.HTTPException, ValueError,
            KeyError, TypeError, AttributeError) as error:
        print(f"FAIL {stage}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
