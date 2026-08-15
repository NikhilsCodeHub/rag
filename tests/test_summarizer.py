import json
from unittest.mock import MagicMock, patch

from shared import RetrievedChunk, ToSummarizeMessage
from services.summarizer.llm_client import LlmClient
from services.summarizer.redis_cache import RedisCache


class _Config:
    LLM_API_URL = "http://llm:8080/v1"
    LLM_API_KEY = ""
    LLM_MODEL = "local"
    LLM_TIMEOUT_SECONDS = 10
    REDIS_HOST = "localhost"
    REDIS_PORT = 6379
    REDIS_DB = 0
    CACHE_TTL_SECONDS = 60


def test_llm_client_generate_parses_answer():
    fake_response = MagicMock()
    fake_response.raise_for_status.return_value = None
    fake_response.json.return_value = {
        "choices": [{"message": {"content": "  Paris.  "}}]
    }

    with patch("httpx.Client") as fake_client_cls:
        fake_client_cls.return_value.__enter__.return_value.post.return_value = fake_response
        llm = LlmClient(_Config())
        answer = llm.generate(
            "What is the capital of France?",
            [RetrievedChunk(text="Paris is the capital.", file_name="a.pdf", original_path="a.pdf", score=0.9)],
        )

    assert answer == "Paris."

    fake_client_cls.return_value.__enter__.return_value.post.assert_called_once()
    post_call = fake_client_cls.return_value.__enter__.return_value.post.call_args
    assert post_call.args[0] == "http://llm:8080/v1/chat/completions"
    kwargs = post_call.kwargs
    assert "Paris is the capital." in kwargs["json"]["messages"][1]["content"]
    # empty API key -> no Authorization header
    assert "Authorization" not in kwargs["headers"]


def test_redis_cache_roundtrip():
    fake_redis = MagicMock()
    fake_redis.get.return_value = json.dumps({"response": "hello"})

    with patch("services.summarizer.redis_cache.redis.Redis", return_value=fake_redis):
        cache = RedisCache(_Config())
        assert cache.get("abc123") == {"response": "hello"}

        cache.set("abc123", {"response": "hi"})
        fake_redis.set.assert_called_once_with(
            "cache:abc123",
            json.dumps({"response": "hi"}),
            ex=60,
        )


def test_redis_cache_miss_returns_none():
    fake_redis = MagicMock()
    fake_redis.get.return_value = None

    with patch("services.summarizer.redis_cache.redis.Redis", return_value=fake_redis):
        cache = RedisCache(_Config())
        assert cache.get("missing") is None


def test_to_summarize_message_carries_user_id():
    message = ToSummarizeMessage(
        unique_id="u1",
        user_id="user-7",
        question="Q?",
        chunks=[],
        datetime="2026-01-01T00:00:00+00:00",
    )
    assert message.user_id == "user-7"
