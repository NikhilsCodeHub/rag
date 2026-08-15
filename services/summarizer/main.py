from shared import (
    AIResponseMessage,
    Queues,
    RabbitMQConsumer,
    RabbitMQPublisher,
    ToSummarizeMessage,
    get_logger,
    question_hash,
)
from services.summarizer.config import Config
from services.summarizer.llm_client import LlmClient
from services.summarizer.redis_cache import RedisCache

log = get_logger("summarizer")


def main() -> None:
    config = Config()
    consumer = RabbitMQConsumer(
        host=config.RABBITMQ_HOST,
        port=config.RABBITMQ_PORT,
        user=config.RABBITMQ_USER,
        password=config.RABBITMQ_PASSWORD,
        vhost=config.RABBITMQ_VHOST,
    )
    publisher = RabbitMQPublisher(
        host=config.RABBITMQ_HOST,
        port=config.RABBITMQ_PORT,
        user=config.RABBITMQ_USER,
        password=config.RABBITMQ_PASSWORD,
        vhost=config.RABBITMQ_VHOST,
    )
    llm = LlmClient(config)
    cache = RedisCache(config)

    def on_to_summarize(raw: dict) -> None:
        # End of the query pipeline: build the answer from context, cache it,
        # and publish it so the API Gateway can serve it.
        message = ToSummarizeMessage(**raw)
        key = question_hash(message.question)

        cached = cache.get(key)
        if cached is not None:
            response = cached["response"]
            log.info("Cache hit for %s; skipping LLM", message.unique_id)
        else:
            if not message.chunks:
                response = "No relevant context was found to answer the question."
            else:
                response = llm.generate(message.question, message.chunks)
                cache.set(key, {"response": response})
                log.info("Generated answer for %s", message.unique_id)

        result = AIResponseMessage(
            user_id=message.user_id,
            unique_id=message.unique_id,
            datetime=message.datetime,
            question=message.question,
            chunks=message.chunks,
            response=response,
        )
        publisher.publish(Queues.AI_RESPONSE, result)
        log.info("Published answer for %s", message.unique_id)

    try:
        consumer.consume(Queues.TO_SUMMARIZE, on_to_summarize)
    finally:
        consumer.close()
        publisher.close()


if __name__ == "__main__":
    main()
