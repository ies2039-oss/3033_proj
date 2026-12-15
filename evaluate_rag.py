"""Score short-answer RAG cases from a workflow draft or saved predictions."""

import argparse
from collections import Counter
import http.client
import json
from pathlib import Path
import re
from statistics import mean
import sys

from evaluation.metrics import ranking
from ragflow_client import Ragflow, ValidationError, check_origin, document_names, owner_authorization, run_workflow


INSTRUCTIONS = """
Give only the shortest answer (value or phrase) on the first line.
On the second line write SOURCE=<exact supporting filename>.
If the documents do not give the answer, return only UNKNOWN."""


def normalize(value):
    return " ".join(value.casefold().split()).removesuffix(".")


def token_f1(answer, reference):
    # Keep signs, decimal points and time separators significant.
    actual = Counter(normalize(answer).split())
    expected = Counter(normalize(reference).split())
    overlap = sum((actual & expected).values())
    return 2 * overlap / (sum(actual.values()) + sum(expected.values())) if overlap else 0.0


def score(case, prediction, k):
    gold = set(case["sources"])
    ranked = list(dict.fromkeys(prediction["retrieved"]))
    answer = prediction["answer"]
    source = prediction["source"]
    if not gold:
        return {"abstention": int(normalize(answer) == "unknown" and not source)}

    references = case["answers"]
    exact = any(normalize(answer) == normalize(ref) for ref in references)
    supported = source in gold and source in ranked
    return {
        **ranking(gold, ranked, k),
        "exact_match": int(exact),
        "token_f1": max(token_f1(answer, ref) for ref in references),
        "supported_source": int(supported),
        "exact_with_support": int(exact and supported),
    }


def read_prediction(events, documents=None):
    ranked = []
    retrieved = ended = False
    answer = None
    for frame in events:
        event = frame.get("event")
        data = frame.get("data") or {}
        if frame.get("code", 0) or event in {"error", "cancelled", "waiting_for_user"}:
            raise ValidationError("workflow failed or paused")
        if event == "node_finished":
            if data.get("error"):
                raise ValidationError("workflow node failed")
            if data.get("component_type", "").lower() == "retrieval":
                outputs = data["outputs"]
                chunks = outputs.get("chunks") or outputs.get("json", [])
                if not isinstance(chunks, list) or not ({"chunks", "json"} & outputs.keys()):
                    raise ValidationError("missing ranked Retrieval output")
                retrieved = True
                for chunk in chunks:
                    doc = chunk.get("document_id") or chunk.get("doc_id")
                    name = (documents or {}).get(doc) or chunk.get("document_name") or chunk.get("docnm_kwd")
                    if not isinstance(name, str) or not name.strip():
                        raise ValidationError("Retrieval chunk lacks a filename")
                    ranked.append(name)
        elif event == "message_end":
            ended = True
        elif event == "workflow_finished":
            outputs = data.get("outputs")
            answer = outputs.get("content") if isinstance(outputs, dict) else outputs
    if not retrieved or not ended or not isinstance(answer, str):
        raise ValidationError("expected Retrieval, message_end and a completed workflow answer")
    body, separator, source = answer.strip().rpartition("\nSOURCE=")
    return {"retrieved": ranked, "answer": body.strip() if separator else answer.strip(),
            "source": source.strip() if separator else ""}


def valid_strings(values):
    return isinstance(values, list) and all(isinstance(v, str) and v.strip() for v in values)


def evaluate(cases, predict, k):
    if not isinstance(cases, dict) or not cases:
        raise ValueError("expected a nonempty object of cases")
    for key, case in cases.items():
        if (not isinstance(case, dict) or not valid_strings([case.get("question")])
                or not valid_strings(case.get("answers")) or not valid_strings(case.get("sources"))
                or bool(case["answers"]) != bool(case["sources"])):
            raise ValueError(f"{key}: supply a question and paired answers and sources lists")

    predictions = {}
    scores = {}
    totals = {}
    for key, case in cases.items():
        try:
            pred = predict(key, case["question"])
            if (not isinstance(pred, dict) or not valid_strings(pred.get("retrieved"))
                    or not isinstance(pred.get("answer"), str) or not isinstance(pred.get("source"), str)):
                raise ValueError("expected retrieved filenames, answer and source")
            predictions[key] = pred
            scores[key] = score(case, pred, k)
            for metric, value in scores[key].items():
                totals.setdefault(metric, []).append(value)
        except (ValidationError, ValueError, OSError, http.client.HTTPException,
                AttributeError, TypeError, KeyError) as error:
            raise ValueError(f"{key}: {error}") from error
    return {"summary": {name: {"mean": mean(values), "count": len(values)}
                        for name, values in totals.items()},
            "scores": scores, "predictions": predictions}


def main():
    if "--compare" in sys.argv[1:]:
        from evaluation.compare import main as compare
        return compare()
    parser = argparse.ArgumentParser(description=__doc__,
                                     epilog="For the three-way dataframe benchmark use --compare --help.")
    parser.add_argument("cases", type=Path)
    parser.add_argument("-k", type=int, default=1, help="distinct document cutoff (default 1)")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--predictions", type=Path, help="saved predictions or prior report")
    mode.add_argument("--canvas-id", help="owner's RAGFlow workflow draft")
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument("--timeout", type=int, default=180, help="seconds per live case")
    args = parser.parse_args()
    if min(args.k, args.timeout) < 1:
        parser.error("k and timeout must be positive")
    try:
        cases = json.loads(args.cases.read_text(encoding="utf-8"))
        if args.predictions:
            saved = json.loads(args.predictions.read_text(encoding="utf-8"))
            if isinstance(saved, dict) and "scores" in saved and "summary" in saved:
                saved = saved["predictions"]
            if not isinstance(saved, dict) or not isinstance(cases, dict) or saved.keys() != cases.keys():
                parser.error("prediction IDs must match case IDs")

            def predict(key, question):
                return saved[key]
        else:
            check_origin(parser, args.base_url)
            if not re.fullmatch("[0-9a-f]{32}", args.canvas_id):
                parser.error("expected a 32-character lowercase hexadecimal canvas ID")
            client = Ragflow(args.base_url.rstrip("/"), owner_authorization())

            nodes = client.api("/agents/" + args.canvas_id)["dsl"]["components"]
            documents = document_names(client, [node["obj"] for node in nodes.values()])

            def predict(key, question):
                events = run_workflow(client, args.canvas_id, question + INSTRUCTIONS, args.timeout)
                return read_prediction(events, documents)

        print(json.dumps(evaluate(cases, predict, args.k), indent=2))
    except (OSError, ValueError, ValidationError, KeyError) as error:
        print(f"Evaluation failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
