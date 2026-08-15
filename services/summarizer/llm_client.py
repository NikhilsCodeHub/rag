from typing import List

import httpx

from shared import RetrievedChunk
from .config import Config


class LlmClient:
    """Generates answers via an OpenAI-compatible chat completions endpoint.

    Works with any server exposing POST /chat/completions — here a local
    llama.cpp instance (LLM_API_URL). No SDK dependency; plain httpx.
    """

    def __init__(self, config: Config | None = None) -> None:
        self._config = config or Config()
        self._url = f"{self._config.LLM_API_URL.rstrip('/')}/chat/completions"

    def generate(self, question: str, chunks: List[RetrievedChunk]) -> str:
        context = self._build_context(chunks)
        prompt = (
            "Answer the question based only on the provided context. "
            "If the context does not contain the answer, say you don't know.\n\n"
            f"Context:\n{context}\n\nQuestion:\n{question}"
        )
        payload = {
            "model": self._config.LLM_MODEL,
            "messages": [
                {"role": "system", "content": "You are a helpful assistant."},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.0,
        }
        headers = {}
        if self._config.LLM_API_KEY:
            # Only send auth when a key is configured; llama.cpp runs keyless.
            headers["Authorization"] = f"Bearer {self._config.LLM_API_KEY}"

        with httpx.Client(timeout=self._config.LLM_TIMEOUT_SECONDS) as client:
            response = client.post(self._url, json=payload, headers=headers)
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"].strip()

    @staticmethod
    def _build_context(chunks: List[RetrievedChunk]) -> str:
        parts = []
        for i, chunk in enumerate(chunks, start=1):
            source = chunk.file_name or chunk.original_path
            parts.append(f"[{i}] (source: {source})\n{chunk.text}")
        return "\n\n".join(parts)
