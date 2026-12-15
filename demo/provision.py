"""Create the demo owner's private workflows via the compute node's loopback API."""

import json
import os
from demo.review import restore
from pathlib import Path
import re
import secrets
import sys

from evaluation.compare import ARMS, preflight
from evaluation.setup import index_guides, make_dsl
from ragflow_client import Ragflow, ValidationError

EMBEDDING = "bge-m3:latest"


def workflow(model, dataset=None):
    """Keep canvas nodes, visual edges and the executable workflow in sync."""
    steps = [("begin", "Begin", {"mode": "conversational",
              "prologue": "Try: Use run_python to count rows in orchard_benchmark.csv."})]
    if dataset:
        steps.append(("Retrieval:Methods", "Retrieval", {
            "similarity_threshold": 0.1, "keywords_similarity_weight": 0.7,
            "outputs": {"formalized_content": {"type": "string", "value": ""}}}))
    steps.extend([("Agent:Analysis", "Agent", {}),
                  ("Message:Result", "Message", {"content": ["{Agent:Analysis@content}"]})])
    graph = {"nodes": [], "edges": []}
    dsl = {"components": {}, "graph": graph, "globals": {
        "sys.query": "", "sys.history": [], "sys.files": [], "sys.date": "",
        "sys.user_id": "", "sys.conversation_turns": 0},
        "history": [], "path": [], "memory": [], "messages": [], "retrieval": [], "variables": []}
    keys = [step[0] for step in steps]
    for i, (key, label, params) in enumerate(steps):
        dsl["components"][key] = {"obj": {"component_name": label, "params": params},
                                  "upstream": keys[max(0, i-1):i], "downstream": keys[i+1:i+2]}
        graph["nodes"].append({"id": key, "type": label.lower()+"Node",
            "position": {"x": i*290, "y": 140}, "sourcePosition": "right", "targetPosition": "left",
            "data": {"label": label, "name": label, "form": params}})
        if i:
            graph["edges"].append({"id": f"xy-edge__{keys[i-1]}start-{key}end",
                "source": keys[i-1], "sourceHandle": "start", "target": key, "targetHandle": "end"})
    agent = {"cite": False, "tools": [], "mcp": [], "max_rounds": 8,
             "message_history_window_size": 12, "temperatureEnabled": True,
             "outputs": {"content": {"type": "string", "value": ""}}}
    return make_dsl(dsl, agent, model, dataset)


def configure(client, port, access):
    def registrations(provider):
        return {m["name"]: m["model_id"] for m in client.api("/models")
                if m["provider_name"].lower() == provider.lower() and m.get("model_id")}

    # A new tenant has no enabled providers. This PUT is idempotent.
    for provider in ("Ollama", "Groq"):
        client.api("/providers", method="PUT", body={"provider_name": provider})
    if EMBEDDING not in registrations("Ollama"):
        client.api("/providers/Ollama/instances", body={
            "instance_name": "orchard", "base_url": f"http://127.0.0.1:{port}",
            "model_info": [{"model_name": EMBEDDING, "model_type": ["embedding"], "max_tokens": 8192}]})
    body = dict(access, instance_name="orchard", model_info=[
        {"model_name": name, "model_type": ["chat"], "max_tokens": 131072, "extra": {"is_tools": True}}
        for name in sorted(set(ARMS.values()))])
    if registrations("Groq"):
        client.api("/providers/Groq/instances/orchard", method="PUT", body=body)
    else:
        client.api("/providers/Groq/instances", body=body)
    ids = registrations("Groq")
    for kind, model in [("embedding", registrations("Ollama")[EMBEDDING]), ("chat", ids[ARMS["20b"]])]:
        client.api("/models/default", method="PATCH", body={"model_type": kind, "model_id": model})
    return ids


def save(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data))
    temp.replace(path)


def provision(client, state, runtime, port):
    account = state / "demo-user.json"
    new = not account.exists()
    if new:
        credentials = {"email": secrets.token_hex(12)+"@example.com",
                       "password": secrets.token_urlsafe(32)+"!", "nickname": "Orchard"}
    else:
        credentials = json.loads(account.read_text())
    path = "/users" if new else "/auth/login"
    with client.request("/api/v1"+path, body=credentials) as response:
        payload = json.load(response)
        if payload.get("code") != 0 or not response.headers.get("Authorization"):
            raise ValidationError(f"{path} failed, check API and admin logs")
        client.authorization = response.headers["Authorization"]
    if new:
        save(account, credentials)
    models = configure(client, port, json.loads((state.parent/"invitation.json").read_text()))
    if os.environ.get("DEMO_MODE") == "review":
        ids = restore(client, state, models, save)
    else:
        config = state / "demo-workflows.json"
        ids = json.loads(config.read_text()) if config.exists() else {}
        for arm, name in ARMS.items():
            if arm not in ids:
                dataset = index_guides(client) if arm == "20b-rag" else None
                ids[arm] = client.api("/agents", body={"title": "Orchard " + arm, "permission": "me",
                    "canvas_type": "agent", "dsl": workflow(models[name], dataset)})["id"]
                save(config, ids)
            if not re.fullmatch("[0-9a-f]{32}", ids[arm]):
                raise ValidationError("Invalid demo workflow ID")
        preflight(client, ids)
    save(runtime / "session.json", {"Authorization": client.authorization,
        "token": payload["data"].get("access_token") or client.authorization,
        "userInfo": json.dumps({"name": "Orchard", "email": credentials["email"]})})
    return ",".join(ids.values())


if __name__ == "__main__":
    print(provision(Ragflow("http://127.0.0.1:9380", ""), Path(sys.argv[1]),
                    Path(sys.argv[2]), int(sys.argv[3])))
