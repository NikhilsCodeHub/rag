import json
from datetime import datetime, timezone
from uuid import uuid4

import redis
from fastapi import APIRouter, Request

from shared import Queues, RabbitMQPublisher, UserQuestionMessage, question_hash
from services.api_gateway.metrics_store import MetricsStore
from services.api_gateway.models import AnswerResponse, AskRequest, AskResponse

router = APIRouter()

ANSWER_KEY_PREFIX = "answer:"
CACHE_KEY_PREFIX = "cache:"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@router.post("/ask", status_code=202, response_model=AskResponse)
async def ask(question_request: AskRequest, request: Request) -> AskResponse:
    """Submit a question. Returns immediately; poll GET /answer/{unique_id}."""
    state = request.app.state
    cache: redis.Redis = state.redis
    publisher: RabbitMQPublisher = state.publisher
    metrics: MetricsStore = state.metrics

    key = question_hash(question_request.question)
    cached = cache.get(f"{CACHE_KEY_PREFIX}{key}")
    asked_at = _now()
    if cached is not None:
        response = json.loads(cached)
        unique_id = response.get("unique_id", "")
        metrics.record_question(unique_id, question_request.user_id, question_request.question, asked_at)
        metrics.complete_question(unique_id, asked_at)
        return AskResponse(
            unique_id=unique_id,
            status="completed",
            cached=True,
            response=response.get("response"),
        )

    unique_id = str(uuid4())
    message = UserQuestionMessage(
        user_id=question_request.user_id,
        datetime=asked_at,
        question=question_request.question,
        unique_id=unique_id,
    )
    metrics.record_question(unique_id, question_request.user_id, question_request.question, asked_at)
    publisher.publish(Queues.USER_QUESTIONS, message)
    return AskResponse(unique_id=unique_id, status="processing")


@router.get("/answer/{unique_id}", response_model=AnswerResponse)
async def get_answer(unique_id: str, request: Request) -> AnswerResponse:
    """Poll for the answer to a previously submitted question."""
    state = request.app.state
    raw = state.redis.get(f"{ANSWER_KEY_PREFIX}{unique_id}")
    if raw is None:
        return AnswerResponse(unique_id=unique_id, status="processing")
    answer = json.loads(raw)
    return AnswerResponse(unique_id=unique_id, status="completed", response=answer.get("response"))


@router.get("/health")
async def health(request: Request) -> dict:
    """Simple liveness check (verifies Redis connectivity)."""
    try:
        request.app.state.redis.ping()
    except redis.exceptions.RedisError:
        return {"status": "unhealthy"}
    return {"status": "ok"}
