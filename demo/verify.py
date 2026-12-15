"""Check the running review workspace using only its local owner session."""

import json
from pathlib import Path

from demo.review import CHATS, DATASETS, RAG, documents, rows, unlock
from evaluation.compare import ARMS, components
from ragflow_client import Ragflow, ValidationError


def verify(client, base):
    info = json.loads((base / "state-v1/review.json").read_text())
    if info["agents"].keys() != CHATS.keys() or info["datasets"].keys() != DATASETS.keys():
        raise ValidationError("Unexpected project manifest")
    with unlock(base) as bundle:
        for name in bundle.namelist():
            if name.endswith(".csv") and (base / "analysis-inputs" / name).read_bytes() != bundle.read(name):
                raise ValidationError(f"CSV mismatch for {name}")
        catalog = list(rows(bundle, "docs"))
        expected = {}
        for title, cid, _, _, _, pos, _, text, _ in rows(bundle, "chat"):
            expected.setdefault((title, cid), {})[int(pos)] = bytes.fromhex(text).decode()
    for title, key in info["datasets"].items():
        docs = documents(client, key)
        names = {d["name"] for d in docs if d.get("chunk_count", d.get("chunk_num", 0))}
        if names != {name for group, _, name, _ in catalog if group == title}:
            raise ValidationError(f"Check indexing in {title}")
        print(title, len(names), "indexed PDFs")
    models = {m["model_id"]: m["name"] for m in client.api("/models") if m.get("model_id")}
    for title, key in info["agents"].items():
        agent = client.api("/agents/" + key)
        nodes = list(components(agent["dsl"]))
        model, = [n["params"]["llm_id"] for n in nodes if n["component_name"].lower() == "agent"]
        datasets = [d for n in nodes if n["component_name"].lower() == "retrieval"
                    for d in n["params"]["dataset_ids"]]
        if (agent["title"] != title or models[model] != ARMS["20b" if title == RAG else "120b"]
                or set(datasets) != (set(info["datasets"].values()) if title == RAG else set())):
            raise ValidationError(f"Check workflow configuration in {title}")
        found = count = 0
        page = 1
        while found < CHATS[title]:
            sessions = client.api(f"/agents/{key}/sessions?page_size=50&page={page}&dsl=false")
            if not sessions:
                raise ValidationError(f"Missing saved conversations in {title}")
            for session in sessions:
                history = expected.pop((title, session["id"]), None)
                if history is None:
                    continue
                saved = [v for _, v in sorted(history.items())]
                actual = [m.get("content", "") for m in session.get("message", [])]
                if actual[:len(saved)] != saved:
                    raise ValidationError(f"Saved messages differ in {title}")
                found += 1
                count += len(saved)
            page += 1
        print(title, models[model], found, "original conversations,", count, "messages")


if __name__ == "__main__":
    root = Path(".review")
    session = json.loads((root / "state-v1/demo-session.json").read_text())
    verify(Ragflow("http://127.0.0.1:8080", session["Authorization"]), root)
