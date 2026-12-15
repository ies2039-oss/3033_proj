"""Provision private benchmark copies from the two NYU dataframe templates."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
import time
from urllib.error import HTTPError

from evaluation.compare import ARMS, ERRORS, components, preflight
from ragflow_client import Ragflow, check_origin, owner_authorization


GUIDES = Path(__file__).parent / "orchard"
SYSTEM = ("You are a dataframe analyst. Follow the requested output format exactly. "
          "Ask for missing column mappings or polynomial degree before running Python. "
          "Use run_python with the requested csv and the preloaded pandas df. Do not reopen it. "
          "Use compact single-line Python, retry errors, and only report successful stdout. "
          "Use relevant methods passages when available and credit only their actual filename.")


def make_dsl(template, common_params, model, dataset=None):
    dsl = deepcopy(template)
    retrieval = None
    for key, node in dsl["components"].items():
        obj = node["obj"]
        if obj["component_name"].lower() == "retrieval":
            if not dataset:
                raise ValueError("baseline contains retrieval")
            retrieval = key
            obj["params"].update(kb_ids=[dataset], dataset_ids=[dataset],
                                 retrieval_from="dataset", top_n=5, query="{sys.query}")
    if bool(dataset) != bool(retrieval):
        raise ValueError("check the retrieval template")
    for key, node in dsl["components"].items():
        obj = node["obj"]
        if obj["component_name"].lower() == "agent":
            params = deepcopy(common_params)
            for field in ("model_id", "user_prompt", "system_prompt", "driver"):
                params.pop(field, None)
            question = "{sys.query}"
            if retrieval:
                question += "\nMethods passages:\n{" + retrieval + "@formalized_content}"
            params.update(llm_id=model, sys_prompt=SYSTEM, temperature=0,
                          prompts=[{"role": "user", "content": question}])
            obj["params"] = params
        for visual in dsl.get("graph", {}).get("nodes", []):
            if visual["id"] == key and obj["component_name"].lower() in {"agent", "retrieval"}:
                visual["data"]["form"] = obj["params"]
    return dsl


def index_guides(client):
    dataset = client.api("/datasets", body={"name": "Orchard " + str(int(time.time())),
                                            "permission": "me", "parse_type": 1, "parser_id": "general"})["id"]
    print("Created private dataset", dataset, file=sys.stderr, flush=True)
    documents = [client.upload(dataset, guide.name, guide.read_text())
                 for guide in sorted(GUIDES.glob("orchard-*.txt"))]
    client.api(f"/datasets/{dataset}/chunks", body={"document_ids": documents})
    for doc in documents:
        deadline = time.monotonic() + 180
        while True:
            try:
                if client.api(f"/datasets/{dataset}/documents/{doc}/chunks").get("chunks"):
                    break
            except HTTPError as error:
                # A new tenant has no Elasticsearch index until its first write.
                if error.code != 500 or time.monotonic() >= deadline:
                    raise
                error.close()
            if time.monotonic() > deadline:
                raise ValueError(f"index timeout for {doc}")
            time.sleep(2)
    return dataset


def provision(client, args):
    if args.canvases.exists():
        raise ValueError("choose a new canvases path or reuse the existing file for comparison")
    models = client.api("/models")
    selected = {}
    for arm, name in ARMS.items():
        matches = [m["model_id"] for m in models if m["provider_name"].lower() == "groq"
                   and m["name"] == name and m.get("model_id")]
        if len(matches) != 1:
            raise ValueError(f"expected one Groq registration for {name}")
        selected[arm] = matches[0]
    base = client.api("/agents/" + args.baseline)
    rag = client.api("/agents/" + args.rag)
    params, = [node["params"] for node in components(base["dsl"])
               if node["component_name"].lower() == "agent"]
    dataset = index_guides(client)
    ids = {}
    for arm in ARMS:
        guided = arm == "20b-rag"
        template = rag if guided else base
        dsl = make_dsl(template["dsl"], params, selected[arm], dataset if guided else None)
        body = {"title": "Orchard " + arm, "permission": "me", "dsl": dsl,
                "canvas_type": template.get("canvas_type")}
        ids[arm] = client.api("/agents", body=body)["id"]
        print(arm, ids[arm], flush=True)
    with args.canvases.open("x") as file:
        json.dump(ids, file, indent=2)
    preflight(client, ids)
    print("RAGFLOW_DATAFRAME_CANVAS_IDS=" + ",".join(ids.values()) + " bash start-ragflow-burst.sh")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--canvases", type=Path, required=True)
    parser.add_argument("--baseline", default="8f9ac81c78944a76b56c000fd31607f9")
    parser.add_argument("--rag", default="b3c4c783acc742eca1524476c050059a")
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    args = parser.parse_args()
    check_origin(parser, args.base_url)
    try:
        provision(Ragflow(args.base_url.rstrip("/"), owner_authorization()), args)
    except ERRORS as error:
        sys.exit(f"Setup failed: {error}")


if __name__ == "__main__":
    main()
