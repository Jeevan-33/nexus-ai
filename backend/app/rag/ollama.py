"""The only code that talks to Ollama. Nothing is assumed to be installed."""

import json
import threading
import time
from dataclasses import dataclass

import httpx2

from app.core.config import Settings

CHECK_SECONDS = 30  # How long a successful check is trusted
EMBED_BATCH = 32
# Some embedding models expect the purpose to be named in the text
PREFIXES = {"nomic-embed-text": ("search_document: ", "search_query: ")}


class ModelUnavailable(Exception):
    """Ollama or a model cannot be used. The message says what to do."""


@dataclass
class ModelCheck:
    name: str
    available: bool
    problem: str | None = None


class Ollama:
    def __init__(self, settings: Settings, transport: httpx2.BaseTransport | None = None) -> None:
        self.settings = settings
        self.client = httpx2.Client(
            base_url=settings.ollama_url,
            timeout=httpx2.Timeout(settings.llm_timeout_seconds, connect=3),
            trust_env=False,  # No proxy from the environment may see business text
            follow_redirects=False,
            transport=transport,
        )
        self._checked: dict[str, float] = {}
        self._warming = threading.Lock()

    def close(self) -> None:
        self.client.close()

    def _post(self, path: str, body: dict) -> dict:
        try:
            response = self.client.post(path, json=body)
        except httpx2.TimeoutException:
            raise ModelUnavailable("The model took too long to answer. Try again.") from None
        except httpx2.HTTPError:
            raise ModelUnavailable("Ollama is not running or cannot be reached.") from None
        if response.status_code == 404:
            model = body.get("model")
            raise ModelUnavailable(
                f"The model '{model}' is not installed. Run: ollama pull {model}"
            )
        if response.status_code != 200:
            # Ollama's message is not passed on: it can quote the request
            raise ModelUnavailable("Ollama could not process the request.")
        try:
            return response.json()
        except ValueError:
            raise ModelUnavailable("Ollama sent an answer that cannot be read.") from None

    def require(self, model: str, capability: str) -> None:
        """Installed, local, and able to do what it is asked to."""
        key = f"{model}:{capability}"
        if time.monotonic() - self._checked.get(key, -CHECK_SECONDS) < CHECK_SECONDS:
            return
        shown = self._post("/api/show", {"model": model})
        if shown.get("remote_model") or shown.get("remote_host"):
            raise ModelUnavailable(
                f"The model '{model}' runs on a remote service. Use a local one."
            )
        if capability not in shown.get("capabilities", []):
            raise ModelUnavailable(f"The model '{model}' cannot do {capability}.")
        self._checked[key] = time.monotonic()

    def status(self) -> list[ModelCheck]:
        self._checked.clear()
        checks = []
        for model, capability in (
            (self.settings.embedding_model, "embedding"),
            (self.settings.llm_model, "completion"),
        ):
            try:
                self.require(model, capability)
                checks.append(ModelCheck(model, True))
            except ModelUnavailable as problem:
                checks.append(ModelCheck(model, False, str(problem)))
        return checks

    def embed(self, texts: list[str], query: bool = False) -> list[list[float]]:
        model = self.settings.embedding_model
        self.require(model, "embedding")
        prefix = PREFIXES.get(model, ("", ""))[1 if query else 0]
        vectors: list[list[float]] = []
        for start in range(0, len(texts), EMBED_BATCH):
            batch = [prefix + text for text in texts[start : start + EMBED_BATCH]]
            # truncate=False: text that does not fit is an error, not silently cut off
            body = {"model": model, "input": batch, "truncate": False}
            reply = self._post("/api/embed", body | {"keep_alive": self.settings.llm_keep_alive})
            vectors += reply.get("embeddings") or []
        if len(vectors) != len(texts) or not all(vectors):
            raise ModelUnavailable("Ollama did not return an embedding for every text.")
        return vectors

    def _chat(self, messages: list[dict], **extra: object) -> dict:
        body = {
            "model": self.settings.llm_model,
            "messages": messages,
            "stream": False,
            "keep_alive": self.settings.llm_keep_alive,
            # The same every time: a different context size makes Ollama load the model again
            "options": {
                "temperature": 0,
                "seed": 0,
                "num_ctx": self.settings.llm_context_tokens,
                "num_predict": self.settings.llm_answer_tokens,
            },
        }
        return self._post("/api/chat", body | extra)

    def warm_up(self) -> None:
        """Load both models. Failing is fine: a question will report what is wrong."""
        if not self._warming.acquire(blocking=False):
            return  # Already being done
        try:
            self.embed(["ready"])
            self.require(self.settings.llm_model, "completion")
            self._chat([])  # No messages: Ollama only loads the model
        except ModelUnavailable:
            pass
        finally:
            self._warming.release()

    def chat(self, messages: list[dict], schema: dict) -> dict:
        """One answer in the JSON shape given by `schema`."""
        self.require(self.settings.llm_model, "completion")
        reply = self._chat(messages, format=schema)
        try:
            answer = json.loads(reply["message"]["content"])
        except (KeyError, TypeError, ValueError):
            answer = None  # Cut off or malformed: the caller treats it as no answer
        return answer if isinstance(answer, dict) else {}
