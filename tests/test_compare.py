from argparse import Namespace
from email.message import Message
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from evaluate_rag import read_prediction, score
from evaluation.compare import ARMS, collect, judge_run, parse_metrics, preflight, run, score_run
from evaluation.audit import audit, labeled_stdout, verification_reason, write_report
from evaluation.setup import GUIDES, make_dsl
from ragflow_client import Ragflow, ValidationError, document_names


IDS = {arm: str(i)*32 for i, arm in enumerate(ARMS)}
CASES = json.loads((GUIDES / "benchmark.json").read_text())


class Fake(Ragflow):
    def __init__(self):
        super().__init__("http://127.0.0.1", "fake")
        self.requests = []

    def api(self, path, **kwargs):
        if path.startswith("/datasets/"):
            return {"docs": [{"id": key, "name": c["source"]} for key, c in CASES.items() if "source" in c]}
        if path == "/models":
            return [{"model_id": name, "name": name, "provider_name": "Groq"}
                    for name in set(ARMS.values())]
        arm, = [a for a in IDS if path.endswith(IDS[a])]
        nodes = {"A": {"obj": {"component_name": "Agent", "params": {"llm_id": ARMS[arm]}}}}
        if arm == "20b-rag":
            nodes["R"] = {"obj": {"component_name": "Retrieval", "params": {"kb_ids": ["test"]}}}
        return {"dsl": {"components": nodes}}

    def request(self, path, *, body, timeout):
        self.requests.append((path, body))
        case, = [c for c in CASES.values() if body["user_input"].startswith(c["question"])]
        frames = []
        guided = IDS["20b-rag"] in path
        if guided:
            chunk = {"document_id": next(k for k,c in CASES.items() if c == case) if "source" in case else "forest-1", "content": "text", "id": "c"}
            frames.append(("node_finished", {"component_type": "Retrieval",
                                             "outputs": {"json": [chunk, chunk]}}))
        if "missing" in case:
            answer = "Which " + case["missing"] + "?"
        else:
            answer = json.dumps(case["expected"])
            call = {"tool_name": "run_python", "arguments": {"csv": case["csv"], "code": "print(1)"},
                    "status": "success", "result": json.dumps({"ok": True, "stdout": answer})}
            frames.append(("node_finished", {"component_type": "Agent",
                                             "outputs": {"tool_invocations": [call]}}))
            if guided:
                answer += "\nSOURCE=" + case["source"]
        frames.extend([("message_end", {}), ("workflow_finished", {"outputs": {"content": answer}})])
        raw = "".join("data:" + json.dumps({"event": e, "data": d}) + "\n\n" for e, d in frames)
        response = BytesIO((raw + "data:[DONE]\n\n").encode())
        response.headers = Message()
        response.headers["Content-Type"] = "text/event-stream"
        return response


class ComparisonTests(unittest.TestCase):
    def test_batch(self):
        with TemporaryDirectory() as tmp:
            args = Namespace(output=Path(tmp)/"report", repeats=3, delay=0, timeout=10, judge=None)
            client = Fake()
            self.assertEqual(run(args, client, CASES, IDS), 0)
            self.assertEqual(len(client.requests), 180)
            rows = audit(args.output)
            write_report(args.output, rows)
            self.assertIn("48/48", (args.output / "report.md").read_text())
            with (args.output / "runs.jsonl").open("a") as file:
                file.write((args.output / "runs.jsonl").read_text().splitlines()[0] + "\n")
            with self.assertRaisesRegex(ValueError, "duplicate"):
                audit(args.output)
            for i in range(0, 180, 3):
                group = client.requests[i:i+3]
                self.assertEqual(len({p for p, _ in group}), 3)
                self.assertTrue(all(body == group[0][1] and list(body) == ["user_input"] for _, body in group))
            report = json.loads((args.output/"summary.json").read_text())
            self.assertEqual(report["20b-rag"]["verified_numeric"], {"mean": 1, "count": 48})
            self.assertEqual(report["20b"]["clarification"], {"mean": 1, "count": 12})
            self.assertNotIn("recall@1", report["120b"])
            self.assertEqual(report["20b-rag"]["supported_source"]["mean"], 1)

    def test_no_evidence_no_judge_credit(self):
        case = CASES["forest-1"]
        row = {"arm": "20b-rag", "calls": [], "seconds": 1, "chunks": [],
               "answer": "I could not compute the metrics"}
        row["scores"] = score_run(case, row)
        ratings = judge_run(None, "test", case, row)
        self.assertEqual(len(ratings), 4)
        self.assertEqual(sum(ratings.values()), 0)

    def test_labeled_output(self):
        expected = {"low": -0.5, "high": 1}
        for text in ["{'low': np.float64(-0.5), 'high': '1.00'}", "low=-5e-1\nhigh=1"]:
            self.assertEqual(labeled_stdout(text), expected)
        for text in ["1 2", "low=1\nlow=2", "{'high': np.float64(1+1)}", "low=1e999",
                     "low=0\ncomment", "{'low': True}", "high=nan"]:
            self.assertEqual(labeled_stdout(text), {})

    def test_normalization_preserves_evidence_requirements(self):
        case = {"csv": "test.csv", "expected": {"f1": 0.75}, "tolerance": 0.0001}
        call = {"tool_name": "run_python", "arguments": {"csv": "test.csv"}, "status": "success",
                "result": {"ok": True, "stdout": "f1=0.75"}}
        row = {"arm": "20b", "calls": [call], "answer": '{"f1": 0.75}', "seconds": 1}
        for output, reason in [("f1=0.75", "format_only"), ("f1=0.8", "output_mismatch"),
                               ("0.75", "unrecognized_output")]:
            call["result"]["stdout"] = output
            scores = score_run(case, row)
            self.assertEqual(scores["verified_numeric"], 0)
            self.assertEqual(verification_reason(case, row, scores), reason)
        call["arguments"]["csv"] = "other.csv"
        call["result"]["stdout"] = "f1=0.75"
        self.assertEqual(verification_reason(case, row, score_run(case, row)), "no_execution")

    def test_metric_formats(self):
        self.assertEqual(parse_metrics("{'low': -1.2}"), {"low": -1.2})
        self.assertEqual(parse_metrics('{"r2":1}\n{"r2":1}'), {"r2": 1})
        self.assertEqual(parse_metrics('{"r2":1}\n{"r2":0}'), {})
        self.assertEqual(parse_metrics('{"r2":1,"r2":0}'), {})

    def test_model_mismatch(self):
        with self.assertRaises(ValueError):
            preflight(Fake(), {**IDS, "120b": IDS["20b"], "20b": IDS["120b"]})

    def test_no_execution_or_wrong_source(self):
        case = CASES["forest-1"]
        row = {"arm": "20b-rag", "calls": [], "seconds": 1, "chunks": [],
               "answer": json.dumps(case["expected"]) + "\nSOURCE=" + case["source"]}
        result = score_run(case, row)
        self.assertEqual(result["numeric"], 1)
        self.assertEqual(result["verified_numeric"], 0)
        self.assertEqual(result["supported_source"], 0)
        row["answer"] = '{"accuracy":true,"f1":1}'
        self.assertEqual(score_run(case, row)["numeric"], 0)

    def test_wrong_arm_and_truncation(self):
        with self.assertRaises(ValidationError):
            collect([{"event": "node_finished", "data": {"component_type": "Retrieval"}}], {"arm":"20b","calls":[]})
        with self.assertRaises(ValidationError):
            collect([], {"arm":"20b-rag"})

    def test_template_unchanged(self):
        template = Fake().api(IDS["20b-rag"])["dsl"]
        result = make_dsl(template, {}, "test", "dataset")
        self.assertEqual(result["components"]["R"]["obj"]["params"]["kb_ids"], ["dataset"])
        self.assertEqual(template["components"]["R"]["obj"]["params"], {"kb_ids": ["test"]})

    def test_short_answer_document_ids(self):
        class Pages:
            def api(self, path):
                page = path.split("page=")[-1]
                return {"total": 2, "docs": [{"id": page, "name": page + ".txt"}]}

        names = document_names(Pages(), [{"component_name": "Retrieval", "params": {"kb_ids": ["kb"]}}])
        events = [
            {"event": "node_finished", "data": {"component_type": "Retrieval",
              "outputs": {"json": [{"document_id": "2"}]}}},
            {"event": "message_end"},
            {"event": "workflow_finished", "data": {"outputs": "east desk\nSOURCE=2.txt"}},
        ]
        self.assertEqual(read_prediction(events, names), {"answer": "east desk", "source": "2.txt",
                                                          "retrieved": ["2.txt"]})

    def test_rank_and_abstain(self):
        result = score({"sources":["a","b"], "answers":["east desk"]},
                       {"retrieved":["x","x","b"],"answer":"desk","source":"b"}, 2)
        self.assertEqual(result["mrr@2"], .5)
        self.assertEqual(result["recall@2"], .5)
        self.assertAlmostEqual(result["token_f1"], 2/3)
        self.assertEqual(score({"sources":[]}, {"retrieved":[],"answer":"UNKNOWN","source":""}, 1),
                         {"abstention":1})
