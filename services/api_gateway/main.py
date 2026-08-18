import json
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import redis
from fastapi import FastAPI

from shared import AIResponseMessage, Queues, RabbitMQConsumer, RabbitMQPublisher, get_logger
from services.api_gateway.config import Config
from services.api_gateway.metrics_store import MetricsStore
from services.api_gateway.routers.dashboard import router as dashboard_router
from services.api_gateway.routers.questions import ANSWER_KEY_PREFIX, router

log = get_logger("api_gateway")

# Set in lifespan and read by the router via request.app.state.
gateway_config = Config()


def _consume_responses(
    consumer: RabbitMQConsumer,
    redis_client: redis.Redis,
    metrics: MetricsStore,
    ttl: int,
) -> None:
    """Background thread: write each ai_response into Redis by unique_id so
    GET /answer/{unique_id} can serve it. Daemon so it dies with the process."""

    def on_response(raw: dict) -> None:
        message = AIResponseMessage(**raw)
        redis_client.set(
            f"{ANSWER_KEY_PREFIX}{message.unique_id}",
            json.dumps(message.model_dump()),
            ex=ttl,
        )
        metrics.complete_question(message.unique_id, datetime.now(timezone.utc).isoformat())
        log.info("Stored answer for %s", message.unique_id)

    consumer.consume(Queues.AI_RESPONSE, on_response)


@asynccontextmanager
async def lifespan(app: FastAPI):
    publisher = RabbitMQPublisher(
        host=gateway_config.RABBITMQ_HOST,
        port=gateway_config.RABBITMQ_PORT,
        user=gateway_config.RABBITMQ_USER,
        password=gateway_config.RABBITMQ_PASSWORD,
        vhost=gateway_config.RABBITMQ_VHOST,
    )
    redis_client = redis.Redis(
        host=gateway_config.REDIS_HOST,
        port=gateway_config.REDIS_PORT,
        db=gateway_config.REDIS_DB,
        decode_responses=True,
    )
    metrics = MetricsStore(gateway_config.METRICS_DB_PATH)

    consumer = RabbitMQConsumer(
        host=gateway_config.RABBITMQ_HOST,
        port=gateway_config.RABBITMQ_PORT,
        user=gateway_config.RABBITMQ_USER,
        password=gateway_config.RABBITMQ_PASSWORD,
        vhost=gateway_config.RABBITMQ_VHOST,
    )
    thread = threading.Thread(
        target=_consume_responses,
        args=(consumer, redis_client, metrics, gateway_config.CACHE_TTL_SECONDS),
        daemon=True,
    )

    app.state.publisher = publisher
    app.state.redis = redis_client
    app.state.metrics = metrics
    app.state.config = gateway_config
    thread.start()
    log.info("API Gateway started; consuming ai_response in background thread")

    yield

    publisher.close()


app = FastAPI(title="RAG API Gateway", lifespan=lifespan)
app.include_router(router)
app.include_router(dashboard_router)
