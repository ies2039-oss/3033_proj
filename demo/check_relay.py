"""Verify both live Groq models with one small metered request each."""

from pathlib import Path
import sys
from urllib.error import HTTPError

from demo.access import check, invitation, relay_client
from evaluation.compare import ARMS, ERRORS


def verify(access):
    check(access)
    client = relay_client(access)
    passed = True
    for model in dict.fromkeys(ARMS.values()):
        try:
            response = client.read("/chat/completions", timeout=50, body={
                "model": model, "temperature": 0, "reasoning_effort": "low",
                "max_completion_tokens": 512,
                "messages": [{"role": "user", "content": "What is 37 plus 25? Reply with just the number."}],
            })
            choice = response["choices"][0]
            if (response["model"] != model or choice["finish_reason"] != "stop"
                    or choice["message"]["content"].strip() != "62"):
                raise ValueError("unexpected model or answer")
            print(model, "PASS: 62")
        except HTTPError as error:
            passed = False
            body = error.read(2048)
            print(model, "HTTP", error.code, "upstream fetch failed" if b"Groq unavailable" in body else "")
        except ERRORS + (IndexError,) as error:
            passed = False
            print(model, "failed:", type(error).__name__)
    return passed


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 -m demo.check_relay PATH_TO_PRIVATE_INVITATION_FILE")
    try:
        sys.exit(0 if verify(invitation(Path(sys.argv[1]).read_text())) else 1)
    except ERRORS as error:
        sys.exit("Relay preflight failed: " + type(error).__name__)
