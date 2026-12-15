"""Validate a private invitation before installing the Bursting dependencies."""

from getpass import getpass
import json
from tempfile import NamedTemporaryFile
from pathlib import Path
import re
import sys

from evaluation.compare import ARMS
from ragflow_client import Ragflow


def invitation(text):
    match = re.fullmatch(r"(https://[a-z0-9-]+\.[a-z0-9-]+\.workers\.dev)/?#([a-f0-9]{64})", text.strip())
    if not match:
        raise ValueError("Paste the complete private invitation including # and the review code.")
    return {"base_url": match[1]+"/v1", "api_key": match[2]}


def relay_client(access):
    client = Ragflow(access["base_url"], "Bearer "+access["api_key"])
    # Cloudflare rejects urllib's generic user agent with HTTP 403 (1010).
    client.opener.addheaders = [("User-Agent", "Orchard-Review/1.0")]
    return client


def check(access):
    client = relay_client(access)
    models = client.read("/models", timeout=15)
    if not set(ARMS.values()) <= {m["id"] for m in models["data"]}:
        raise ValueError("The relay must offer both GPT-OSS models.")


def save_invitation(path, access):
    """Replace even a stale file with a private, complete copy."""
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        json.dump(access, f)
    Path(f.name).replace(path)


if __name__ == "__main__":
    path = Path(sys.argv[1])
    if path.exists():
        try:
            check(json.loads(path.read_text()))
            sys.exit(0)
        except (OSError, ValueError, KeyError):
            print("Saved invitation unavailable. Check network or use a renewed invitation.")
    try:
        access = invitation(getpass("Private review invitation (hidden): "))
        check(access)
        save_invitation(path, access)
    except (OSError, ValueError, KeyError, EOFError) as exc:
        sys.exit(f"Relay check failed ({exc}). Check access and expiry with the owner.")
