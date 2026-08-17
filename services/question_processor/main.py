from shared import (
    Queues,
    RabbitMQConsumer,
    RabbitMQPublisher,
    ToSummarizeMessage,
    UserQuestionMessage,
    get_logger,
)
from services.question_processor.config import Config
from services.question_processor.embeddings import EmbeddingModel
from services.question_processor.vector_search import VectorSearch

log = get_logger("question_processor")


def main() -> None:
    config = Config()
    # Heavy dependencies (model + store) are created once, not per message.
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
    embedder = EmbeddingModel(config.EMBEDDING_MODEL_NAME)
    search = VectorSearch(config.CHROMA_DB_PATH, config.COLLECTION_NAME, config.TOP_K)

    def on_question(raw: dict) -> None:
        # Middle of the query pipeline: embed the question, fetch relevant
        # chunks, and hand question + context over to the Summarizer.
        question = UserQuestionMessage(**raw)
        log.info("Processing question %s, id: %s", question.question, question.unique_id)

        embedding = embedder.embed([question.question])[0]
        chunks = search.query(embedding)
        if not chunks:
            log.warning("No relevant chunks found for %s", question.unique_id)

        message = ToSummarizeMessage(
            unique_id=question.unique_id,
            user_id=question.user_id,
            question=question.question,
            chunks=chunks,
            datetime=question.datetime,
        )
        publisher.publish(Queues.TO_SUMMARIZE, message)
        log.info(
            "Published %d chunks to summarizer for %s",
            len(chunks),
            question.unique_id,
        )

    try:
        consumer.consume(Queues.USER_QUESTIONS, on_question)
    finally:
        consumer.close()
        publisher.close()


if __name__ == "__main__":
    main()
