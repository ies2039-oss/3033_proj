import argparse
import json
import sys
from urllib.request import Request, urlopen


def post(base_url, path, payload):
    request = Request(
        f"{base_url.rstrip('/')}{path}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=180) as response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser(description="Check the RAGFlow model APIs.")
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    args = parser.parse_args()

    path = "/api/embed"
    try:
        vectors = post(args.base_url, path, {
            "model": "bge-m3:latest",
            "input": ["The archive opens at 10 a.m."],
        })["embeddings"]
        if len(vectors) != 1 or not vectors[0]:
            raise ValueError("expected one nonempty embedding vector")
        print(f"Embedding API OK ({len(vectors[0])} dimensions)")

        path = "/api/chat"
        answer = post(args.base_url, path, {
            "model": "llama3.2:3b",
            "messages": [{"role": "user", "content": "Say hello in one sentence."}],
            "stream": False,
        })["message"]["content"]
        if not answer.strip():
            raise ValueError("expected a nonempty chat response")
        print("Chat API OK")
    except (OSError, KeyError, TypeError, ValueError) as error:
        print(f"{path} check failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
