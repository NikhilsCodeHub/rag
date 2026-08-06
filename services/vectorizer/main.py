from shared import (
    ChunkMessage,
    Queues,
    RabbitMQConsumer,
    get_logger,
)
from services.vectorizer.config import Config
from services.vectorizer.embeddings import EmbeddingModel
from services.vectorizer.vector_store import VectorStore

log = get_logger("vectorizer")


def main() -> None:
    config = Config()
    # Wire up the two heavy dependencies (model + store) once, not per-message.
    consumer = RabbitMQConsumer(
        host=config.RABBITMQ_HOST,
        port=config.RABBITMQ_PORT,
        user=config.RABBITMQ_USER,
        password=config.RABBITMQ_PASSWORD,
        vhost=config.RABBITMQ_VHOST,
    )
    embedder = EmbeddingModel(config.EMBEDDING_MODEL_NAME)
    store = VectorStore(config.CHROMA_DB_PATH, config.COLLECTION_NAME)

    def on_chunk(raw: dict) -> None:
        # End of the ingestion pipeline: embed the chunk text and persist it.
        chunk = ChunkMessage(**raw)
        log.info(
            "Vectorizing chunk %s from %s",
            chunk.chunk_id,
            chunk.file_name,
            extra={"chunk_id": chunk.chunk_id},
        )
        embedding = embedder.embed([chunk.chunk_text])[0]
        store.upsert_chunks([chunk], [embedding])
        log.info(
            "Stored chunk %s in ChromaDB",
            chunk.chunk_id,
            extra={"chunk_id": chunk.chunk_id},
        )

    try:
        consumer.consume(Queues.CHUNKS_TO_PROCESS, on_chunk)
    finally:
        consumer.close()


if __name__ == "__main__":
    main()