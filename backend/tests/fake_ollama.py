"""Stands in for Ollama at the HTTP level, so the real client code is what runs.

Its embeddings count words, so texts sharing words are similar. Its answers are whatever
the test says. How good the real models are is measured by scripts/evaluate_rag.py.
"""

import hashlib
import json
import math
import re

import httpx2

DIMENSIONS = 256
STOP = set(
    """a an and are at be by do does for from how i in is it many much of on or our the to we
    what when which with you your search_query search_document""".split()
)


def vector(text: str) -> list[float]:
    values = [0.0] * DIMENSIONS
    for word in re.findall(r"[a-z_]+", text.lower()):
        if word not in STOP:
            values[int(hashlib.sha256(word.encode()).hexdigest(), 16) % DIMENSIONS] += 1
    length = math.sqrt(sum(v * v for v in values))
    if not length:
        values[0], length = 1.0, 1.0
    return [v / length for v in values]


def quote_first_passage(prompt: str) -> dict:
    body = re.search(r'n="1"[^>]*>\n(.*?)\n</passage', prompt, re.S)
    return {"found": True, "answer": f"{body[1][:200]} [1]", "sources": [1]}


class FakeOllama:
    def __init__(self) -> None:
        self.reply = quote_first_passage
        self.prompts: list[list[dict]] = []
        self.missing: set[str] = set()
        self.down = False
        self.calls: list[tuple[str, dict]] = []
        self.remote = False
        self.capabilities = {"nomic-embed-text": ["embedding"], "llama3.2:3b": ["completion"]}

    def transport(self) -> httpx2.MockTransport:
        return httpx2.MockTransport(self.handle)

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        if self.down:
            raise httpx2.ConnectError("refused", request=request)
        body = json.loads(request.content)
        model = body["model"]
        self.calls.append((request.url.path, body))
        if model in self.missing:
            return httpx2.Response(404, json={"error": "model not found"})
        if request.url.path == "/api/show":
            shown = {"capabilities": self.capabilities.get(model, [])}
            if self.remote:
                shown["remote_host"] = "https://ollama.com"
            return httpx2.Response(200, json=shown)
        if request.url.path == "/api/embed":
            return httpx2.Response(200, json={"embeddings": [vector(t) for t in body["input"]]})
        if not body["messages"]:  # Only loading the model
            return httpx2.Response(200, json={"message": {"content": ""}})
        self.prompts.append(body["messages"])
        reply = self.reply(body["messages"][-1]["content"])
        content = reply if isinstance(reply, str) else json.dumps(reply)
        return httpx2.Response(200, json={"message": {"content": content}})
