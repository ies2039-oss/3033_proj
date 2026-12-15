"""Audit a completed Orchard run offline, without executing any generated code."""

import argparse
import ast
from collections import Counter
import csv
import json
import math
import re
from pathlib import Path
from statistics import mean, median

from evaluation.compare import ARMS, last_python, matches, parse_metrics, prompt, score_run


def classifier_settings(row, csv_name):
    """Check literal constructor settings in the last successful call on the assigned CSV."""
    family = row["case"].split("-")[0]
    if family not in ("logistic", "forest"):
        return None
    if family == "logistic":
        constructor = "LogisticRegression"
        required = {"C": 0.25, "max_iter": 1000}
    else:
        constructor = "RandomForestClassifier"
        required = {"n_estimators": 200, "max_depth": 4, "random_state": 42, "n_jobs": 1}
    code, _ = last_python(row, csv_name)
    try:
        nodes = ast.walk(ast.parse(code or ""))
        fits = [n for n in nodes if isinstance(n, ast.Call)
                and getattr(n.func, "id", getattr(n.func, "attr", None)) == constructor]
    except (SyntaxError, ValueError, RecursionError):
        return 0
    if len(fits) != 1:
        return 0
    literals = {kw.arg: kw.value.value for kw in fits[0].keywords if isinstance(kw.value, ast.Constant)}
    return int(all(literals.get(key) == value for key, value in required.items()))


NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
FIELD = re.compile(
    rf"""(?P<quote>['"]?)(?P<key>[A-Za-z_]\w*)(?P=quote)\s*:\s*(?P<value>"""
    rf"""{NUMBER}|'{NUMBER}'|"{NUMBER}"|np\.float(?:32|64)\({NUMBER}\))"""
)
ASSIGNMENT = re.compile(rf"(?P<key>[A-Za-z_]\w*)\s*=\s*(?P<value>{NUMBER})")


def labeled_stdout(text):
    """Read only flat labeled numbers. Never evaluate tool output."""
    if not isinstance(text, str):
        return {}
    text = text.strip()
    if text.startswith("{") and text.endswith("}"):
        fields, pattern = text[1:-1].split(","), FIELD
    else:
        fields, pattern = text.splitlines(), ASSIGNMENT
    result = {}
    for field in fields:
        match = pattern.fullmatch(field.strip())
        if not match or match["key"] in result:
            return {}
        value = match["value"]
        if value.startswith("np.float"):
            value = value.split("(")[1][:-1]
        number = float(value.strip("'\""))
        if not math.isfinite(number):
            return {}
        result[match["key"]] = number
    return result


def verification_reason(case, row, scores):
    if scores["verified_numeric"]:
        return "strict"
    if not scores["completed"]:
        return "workflow_error"
    if not scores["execution"]:
        return "no_execution"
    if not scores["numeric"]:
        return "answer_mismatch"
    _, stdout = last_python(row, case["csv"])
    values = labeled_stdout(stdout)
    if not values:
        return "unrecognized_output"
    tol = case["tolerance"]
    if matches(values, case["expected"], tol) and matches(parse_metrics(row["answer"]), values, tol):
        return "format_only"
    return "output_mismatch"


def audit(folder):
    manifest = json.loads((folder / "manifest.json").read_text())
    cases = manifest["cases"]
    expected = {(arm, key, repeat) for arm in ARMS for key in cases
                for repeat in range(1, manifest["repeats"] + 1)}
    rows = []
    for line in (folder / "runs.jsonl").read_text().splitlines():
        row = json.loads(line)
        key = row["arm"], row["case"], row["repeat"]
        if key not in expected:
            raise ValueError(f"unexpected or duplicate run {key}")
        expected.remove(key)
        case = cases[key[1]]
        if row["prompt"] != prompt(case):
            raise ValueError(f"prompt mismatch {key}")
        scores = score_run(case, row)
        if any(row["scores"].get(k) != v for k, v in scores.items()):
            raise ValueError(f"score mismatch {key}")
        scores["classifier_settings"] = classifier_settings(row, case["csv"])
        if "verified_numeric" in scores:
            reason = verification_reason(case, row, scores)
            scores["verification_reason"] = reason
            scores["normalized_verified"] = int(reason in ("strict", "format_only"))
        rows.append({"arm": key[0], "case": key[1], "repeat": key[2], **scores})
    if expected:
        raise ValueError(f"{len(expected)} missing attempts")
    return rows


def fraction(rows, name):
    values = [r[name] for r in rows if r.get(name) is not None]
    if not values:
        return "—"
    return f"{sum(values)}/{len(values)} ({mean(values):.1%})"


def write_report(folder, rows):
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with (folder / "attempts.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    groups = {arm: [r for r in rows if r["arm"] == arm] for arm in ARMS}
    lines = ["# Orchard dataframe benchmark", "",
             f"Audited {len(rows)} attempts across {len(set(r['case'] for r in rows))} synthetic tasks. "
             "Each condition received identical requests within each task and repetition.", "",
             "| Measure | 20B + RAG | 20B | 120B |", "|---|---:|---:|---:|"]

    def table_row(label, values):
        lines.append("| " + " | ".join([label, *values]) + " |")

    for name, key in [("Completed", "completed"), ("Python succeeded", "execution"),
                      ("Final numbers correct", "numeric"), ("Python output correct", "python_correct"),
                      ("Answer agrees with Python", "answer_matches_python"),
                      ("Strictly verified numeric result", "verified_numeric"),
                      ("Verified after normalizing Python output", "normalized_verified"),
                      ("Explicit classifier settings match", "classifier_settings"),
                      ("Asked for missing input", "clarification"),
                      ("Relevant guide ranked first", "hit@1"), ("Correct source cited", "supported_source")]:
        table_row(name, [fraction(g, key) for g in groups.values()])
    table_row("Median seconds", [f"{median(r['seconds'] for r in g):.2f}" for g in groups.values()])
    lines += ["", "## Output formatting sensitivity", "",
              "This post-hoc check keeps the original answer, reference, tolerance and execution requirements. "
              "It also accepts labeled Python output containing quoted numbers, NumPy float scalars or one "
              "key=value pair per line. Unlabeled output stays unverified. The original scores are unchanged.",
              "", "| Outcome | 20B + RAG | 20B | 120B |", "|---|---:|---:|---:|"]
    for reason in ("strict", "format_only", "unrecognized_output", "output_mismatch",
                   "answer_mismatch", "no_execution", "workflow_error"):
        table_row(reason.replace("_", " ").capitalize(),
                  [str(sum(r.get("verification_reason") == reason for r in g)) for g in groups.values()])
    lines += ["", "## Strictly verified numeric results by method", "",
              "| Method | 20B + RAG | 20B | 120B |", "|---|---:|---:|---:|"]
    for family in ("bootstrap", "regression", "logistic", "forest"):
        table_row(family, [fraction([r for r in g if r["case"].startswith(family)], "verified_numeric")
                           for g in groups.values()])
    lines += ["", "## Matched comparisons", ""]
    for metric, label in (("verified_numeric", "Strict"), ("normalized_verified", "Normalized")):
        paired = {}
        for r in rows:
            if metric in r:
                paired.setdefault((r["case"], r["repeat"]), {})[r["arm"]] = r[metric]
        if not paired:
            continue
        for a, b in [("20b-rag", "20b"), ("120b", "20b")]:
            counts = Counter(v[a] - v[b] for v in paired.values())
            delta = 100 * (counts[1] - counts[-1]) / len(paired)
            lines.append(f"- {label} **{a} versus {b}** won {counts[1]}, lost {counts[-1]} and "
                         f"tied {counts[0]} ({delta:+.1f} percentage points).")
    lines += ["", "## Interpretation", "",
              "Verification requires the final metrics and successful Python output on the assigned CSV "
              "to match each other and the reference within 0.0001. Unlabeled numbers and extra prose "
              "can fail this strict format check. Clarification uses a question and keyword check.",
              "", "Only the guided condition has access to Orchard classifier settings. Matching the protocol "
              "does not establish higher predictive accuracy. The settings check looks for explicit literal "
              "arguments in one classifier constructor in the last successful call. Equivalent code using "
              "variables may be missed. It cannot establish that the model was trained correctly.",
              "", "There is one relevant guide per numerical task and four guides total. A hit at rank one "
              "tests ranking more directly than recall at five. Citations require the retrieved gold filename.",
              "", "Repeated runs measure variation on the same prompts. Treat the differences as descriptive. "
              "The design does not test retrieval with 120B.", ""]
    (folder / "report.md").write_text("\n".join(lines))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    write_report(args.folder, audit(args.folder))
