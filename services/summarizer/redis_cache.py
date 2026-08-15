import json
from typing import Any, Optional

import redis

from .config import Config

CACHE_KEY_PREFIX = "cache:"


class RedisCache:
    """Thin wrapper around redis-py for the semantic answer cache.

    Stores the final answer keyed by question_hash (see shared/cache.py) with a
    TTL. The API Gateway performs the read on POST /ask; the Summarizer writes
    after a successful LLM call.
    """

    def __init__(self, config: Config | None = None) -> None:
        cfg = config or Config()
        self._client = redis.Redis(
            host=cfg.REDIS_HOST,
            port=cfg.REDIS_PORT,
            db=cfg.REDIS_DB,
            decode_responses=True,
        )
        self._ttl = cfg.CACHE_TTL_SECONDS

    def get(self, question_hash: str) -> Optional[dict[str, Any]]:
        raw = self._client.get(f"{CACHE_KEY_PREFIX}{question_hash}")
        return json.loads(raw) if raw else None

    def set(self, question_hash: str, value: dict[str, Any]) -> None:
        self._client.set(
            f"{CACHE_KEY_PREFIX}{question_hash}",
            json.dumps(value),
            ex=self._ttl,
        )

    def ping(self) -> bool:
        return bool(self._client.ping())
