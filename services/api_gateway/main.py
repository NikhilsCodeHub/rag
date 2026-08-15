import json
import threading
from contextlib import asynccontextmanager

import redis
from fastapi import FastAPI

from shared import AIResponseMessage, Queues, RabbitMQConsumer, RabbitMQPublisher, get_logger
from services.api_gateway.config import Config
from services.api_gateway.routers.questions import ANSWER_KEY_PREFIX, router

log = get_logger("api_gateway")

# Set in lifespan and read by the router via request.app.state.
gateway_config = Config()


def _consume_responses(
    consumer: RabbitMQConsumer,
    redis_client: redis.Redis,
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

    consumer = RabbitMQConsumer(
        host=gateway_config.RABBITMQ_HOST,
        port=gateway_config.RABBITMQ_PORT,
        user=gateway_config.RABBITMQ_USER,
        password=gateway_config.RABBITMQ_PASSWORD,
        vhost=gateway_config.RABBITMQ_VHOST,
    )
    thread = threading.Thread(
        target=_consume_responses,
        args=(consumer, redis_client, gateway_config.CACHE_TTL_SECONDS),
        daemon=True,
    )

    app.state.publisher = publisher
    app.state.redis = redis_client
    thread.start()
    log.info("API Gateway started; consuming ai_response in background thread")

    yield

    publisher.close()


app = FastAPI(title="RAG API Gateway", lifespan=lifespan)
app.include_router(router)
