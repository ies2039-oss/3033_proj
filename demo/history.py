"""Render audited benchmark conversations as a self-contained, read-only page."""

import json
from pathlib import Path
import sys

from evaluation.audit import audit

RESULTS = Path(__file__).resolve().parents[1] / "results"


def render(folder=RESULTS):
    scores = audit(folder)
    rows = [json.loads(line) for line in (folder / "runs.jsonl").read_text().splitlines()]
    for row, score in zip(rows, scores):
        row["outcome"] = score.get("verification_reason") or (
            "clarified" if score["clarification"] else "missing clarification")
    # Treat all model output as untrusted, even in a downloaded offline file.
    data = json.dumps(rows).replace("<", r"\u003c")
    return Path(__file__).with_name("history.html").read_text().replace("/*RECORDS*/", data)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(render(), encoding="utf-8")
