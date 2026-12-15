"""Run a live three-arm smoke test or a fresh 180-attempt comparison."""

import argparse
import json
import os
from pathlib import Path
import sys
import time

from evaluation.audit import audit, write_report
from evaluation.compare import ERRORS, run
from evaluation.setup import GUIDES
from ragflow_client import Ragflow


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="run all cases three times")
    args = parser.parse_args()
    root = Path("/scratch") / os.environ["USER"] / "orchard-demo"
    state = root / "state-v1"
    args.output = root / f"comparison-{int(time.time())}"
    args.judge, args.timeout, args.delay = None, 180, 15
    args.repeats = 3 if args.full else 1
    cases = json.loads((GUIDES / "benchmark.json").read_text())
    if not args.full:
        cases = {"bootstrap-1": cases["bootstrap-1"]}
    try:
        session = json.loads((state/"demo-session.json").read_text())
        ids = json.loads((state/"demo-workflows.json").read_text())
        client = Ragflow("http://127.0.0.1:8080", session["Authorization"])
        status = run(args, client, cases, ids)
        rows = audit(args.output)
        print("Evidence:", args.output)
        if args.full:
            write_report(args.output, rows)
        elif not all(row.get("execution") and row.get("numeric") for row in rows) or not any(
                row.get("hit@1") for row in rows):
            sys.exit("Smoke test failed. Inspect the recorded calls, numbers and retrieval ranking.")
        return status
    except ERRORS as error:
        sys.exit(f"Run on the same worker after demo.sh is ready. Comparison failed: {error}")


if __name__ == "__main__":
    sys.exit(main())
