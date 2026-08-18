import json
from unittest.mock import MagicMock

import pytest
import redis
from fastapi.testclient import TestClient

from services.api_gateway.main import app
from services.api_gateway.metrics_store import MetricsStore

publisher = MagicMock()
redis_client = MagicMock()
metrics = MagicMock()


@pytest.fixture(autouse=True)
def _reset_mocks():
    # Prevent call history (and return values) from leaking between tests.
    publisher.reset_mock()
    redis_client.reset_mock()
    metrics.reset_mock()


def _make_app_state():
    app.state.publisher = publisher
    app.state.redis = redis_client
    app.state.metrics = metrics
    return TestClient(app)


def test_ask_returns_processing_and_publishes():
    redis_client.get.return_value = None
    client = _make_app_state()

    response = client.post("/ask", json={"user_id": "u1", "question": "What is the capital of France?"})

    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "processing"
    assert body["cached"] is False
    assert body["unique_id"]

    publisher.publish.assert_called_once()
    queue, message = publisher.publish.call_args[0]
    assert queue == "user_questions"
    assert message.question == "What is the capital of France?"
    assert message.unique_id == body["unique_id"]


def test_ask_cache_hit_returns_cached_answer():
    redis_client.get.return_value = json.dumps({"response": "Paris.", "unique_id": "old-id"})
    client = _make_app_state()

    response = client.post("/ask", json={"user_id": "u1", "question": "What is the capital of France?"})

    assert response.status_code == 202
    body = response.json()
    assert body["cached"] is True
    assert body["status"] == "completed"
    assert body["response"] == "Paris."
    publisher.publish.assert_not_called()


def test_ask_validation_rejects_empty():
    client = _make_app_state()
    assert client.post("/ask", json={"user_id": "", "question": ""}).status_code == 422
    assert client.post("/ask", json={"question": "only question"}).status_code == 422


def test_answer_processing_when_not_ready():
    redis_client.get.return_value = None
    client = _make_app_state()

    response = client.get("/answer/not-ready-id")

    assert response.status_code == 200
    assert response.json()["status"] == "processing"
    assert response.json()["response"] is None


def test_answer_completed():
    redis_client.get.return_value = json.dumps({"response": "Paris."})
    client = _make_app_state()

    response = client.get("/answer/done-id")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["response"] == "Paris."


def test_health_ok():
    redis_client.ping.return_value = True
    client = _make_app_state()
    assert client.get("/health").json() == {"status": "ok"}


def test_health_unhealthy():
    redis_client.ping.side_effect = redis.exceptions.ConnectionError("redis down")
    client = _make_app_state()
    assert client.get("/health").json() == {"status": "unhealthy"}
