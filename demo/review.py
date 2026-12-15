"""Restore the invitation-protected teaching workspace into a fresh RAGFlow account."""

from collections import Counter
import hmac
import io
import json
from pathlib import Path
import re
import sys
import time
import zipfile

from ragflow_client import ValidationError

RAG = "dataframe agent"
BASELINE = "DataFrame Agent (No RAG)"
CHATS = {RAG: 62, BASELINE: 29}
DATASETS = {"bootstrap method": 1, "linear regression": 7, "logistic regression & random forest": 4}
FIXTURES = {"sales.csv", "pandas_acceptance_fixture.csv"}


def unlock(base):
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    code = json.loads((base / "invitation.json").read_text())["api_key"]
    key = hmac.digest(bytes.fromhex(code), b"3033-review-v1", "sha256")
    data = Path(__file__).with_name("review.enc").read_bytes()
    try:
        raw = AESGCM(key).decrypt(data[:12], data[12:], None)
    except InvalidTag:
        raise ValidationError("Review archive or invitation mismatch. Check the repository version.") from None
    return zipfile.ZipFile(io.BytesIO(raw))


def rows(bundle, name):
    for line in bundle.read(name).decode().splitlines():
        yield line.split("\t")


def stage(base, folder):
    """Use exclusive creation so a restart preserves local edits."""
    with unlock(base) as bundle:
        csvs = [name for name in bundle.namelist() if name.endswith(".csv")]
        if len(set(csvs) - FIXTURES) != 7:
            raise ValidationError("Expected seven project CSVs")
        for name in csvs:
            if Path(name).name != name:
                raise ValidationError("Invalid CSV name")
            for root in [base / "analysis-inputs"] + ([] if name in FIXTURES else [folder]):
                target = root / name
                if not target.exists():
                    with target.open("xb") as f:
                        f.write(bundle.read(name))


def sidebar_shortcut(home, project):
    """Expose the scratch clone in JupyterLab without replacing existing home entries."""
    for number in range(1, 101):
        link = home / ("3033-demo" if number == 1 else f"3033-demo-{number}")
        try:
            link.symlink_to(project, target_is_directory=True)
        except FileExistsError:
            try:
                if not link.samefile(project):
                    continue
            except OSError:
                # A previous scratch allocation may have expired.
                continue
        except OSError:
            break
        print(f"CSV uploads: refresh JupyterLab Home and open {link.name} ({project}).")
        return link
    print(f"Could not create a JupyterLab shortcut. Copy CSVs into {project}.", file=sys.stderr)
    return None


def documents(client, dataset):
    return client.api(f"/datasets/{dataset}/documents?page_size=100&page=1")["docs"]


def restore_pdfs(client, bundle, ids, checkpoint):
    docs = list(rows(bundle, "docs"))
    if Counter(row[0] for row in docs) != DATASETS:
        raise ValidationError("Incomplete document catalog")
    for title in DATASETS:
        if title not in ids:
            ids[title] = client.api("/datasets", body={
                "name": title, "permission": "me", "parse_type": 1, "parser_id": "general"})["id"]
            checkpoint()
        dataset = ids[title]
        existing = {d["name"]: d for d in documents(client, dataset)}
        pending = []
        for i, (group, _, name, size) in enumerate(docs):
            if group != title:
                continue
            if name in existing:
                doc = existing[name]
                if not doc.get("chunk_count", doc.get("chunk_num", 0)):
                    pending.append(doc["id"])
                continue
            data = bundle.read(f"{i}.pdf")
            if len(data) != int(size) or not data.startswith(b"%PDF"):
                raise ValidationError("Invalid document in review archive")
            pending.append(client.upload(dataset, name, data))
        if pending:
            client.api(f"/datasets/{dataset}/chunks", body={"document_ids": pending})
    deadline = time.monotonic() + 3600
    previous = None
    while True:
        ready = set()
        for title, dataset in ids.items():
            for doc in documents(client, dataset):
                if doc.get("chunk_count", doc.get("chunk_num", 0)):
                    ready.add((title, doc["name"]))
        missing = [name for title, _, name, _ in docs if (title, name) not in ready]
        if not missing:
            print("All 12 PDFs have indexed chunks.", file=sys.stderr)
            return
        if time.monotonic() > deadline:
            raise ValidationError(f"Indexing timed out. Check ingestor.log for {missing}")
        if previous != len(missing):
            print(f"Indexing PDFs, {len(missing)} remaining", file=sys.stderr, flush=True)
            previous = len(missing)
        time.sleep(5)


def restore(client, state, models, save):
    config = state / "review.json"
    info = json.loads(config.read_text()) if config.exists() else {"datasets": {}, "agents": {}}
    ids = info["agents"]
    with unlock(state.parent) as bundle:
        restore_pdfs(client, bundle, info["datasets"], lambda: save(config, info))
        mapping = {old: models[name] for old, name in rows(bundle, "models")}
        mapping.update({old: info["datasets"][title] for title, old, _, _ in rows(bundle, "docs")})
        for title, raw in rows(bundle, "agents"):
            if title not in ids:
                # Both the editable graph and executable components use these IDs.
                dsl = bytes.fromhex(raw).decode()
                for old, new in mapping.items():
                    dsl = dsl.replace(old, new)
                ids[title] = client.api("/agents", body={
                    "title": title, "permission": "me", "canvas_type": "agent",
                    "dsl": json.loads(dsl)})["id"]
                save(config, info)
    if ids.keys() != CHATS.keys() or not all(re.fullmatch("[a-f0-9]{32}", v) for v in ids.values()):
        raise ValidationError("Invalid project workflow IDs")
    return ids


def history_sql(state):
    """Import text only. Bind ownership and the current DSL to the new local canvases."""
    ids = json.loads((state / "review.json").read_text())["agents"]
    seen = set()
    totals = Counter()
    print("START TRANSACTION;")
    with unlock(state.parent) as bundle:
        for title, cid, name, start, end, pos, role, content, stamp in rows(bundle, "chat"):
            agent = ids[title]
            if not all(re.fullmatch("[0-9a-f]{32}", x) for x in (agent, cid)):
                raise ValidationError("Invalid history ID")
            if role not in ("user", "assistant"):
                raise ValidationError("Unknown message role")
            if cid not in seen:
                totals[title] += 1
                seen.add(cid)
                print(f"""INSERT INTO api_4_conversation
                    (id,name,dialog_id,user_id,exp_user_id,tokens,source,dsl,duration,round,thumb_up,
                     create_time,update_time,create_date,update_date)
                    SELECT '{cid}',X'{bytes.fromhex(name).hex()}',id,user_id,user_id,0,'agent',dsl,0,0,0,
                    {int(start)},{int(end)},FROM_UNIXTIME({int(start)}/1000),FROM_UNIXTIME({int(end)}/1000)
                    FROM user_canvas WHERE id='{agent}' ON DUPLICATE KEY UPDATE tokens=tokens;""")
            print(f"""INSERT INTO api_4_conversation_message
                (conversation_id,position,message_id,role,content,content_type,created_at,metadata)
                VALUES ('{cid}',{int(pos)},'{cid}-{int(pos)}','{role}',X'{bytes.fromhex(content).hex()}',
                        'text',{float(stamp)},'{{}}') ON DUPLICATE KEY UPDATE position=position;""")
    if totals != CHATS:
        raise ValidationError("Incomplete review history")
    print("COMMIT;")


if __name__ == "__main__":
    if sys.argv[1] == "stage":
        stage(Path(sys.argv[2]), Path.cwd())
        sidebar_shortcut(Path.home(), Path.cwd())
    elif sys.argv[1] == "history":
        history_sql(Path(sys.argv[2]))
