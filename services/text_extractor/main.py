import hashlib
from pathlib import Path

from shared import (
    ChunkMessage,
    NewFileMessage,
    Queues,
    RabbitMQConsumer,
    RabbitMQPublisher,
    get_logger,
)
from services.text_extractor.chunker import RecursiveCharacterChunker
from services.text_extractor.config import Config
from services.text_extractor.extractors import extract_text

log = get_logger("text_extractor")


def main() -> None:
    config = Config()
    # Consume from File Monitor -> extract -> republish chunks for the Vectorizer.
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
    chunker = RecursiveCharacterChunker(config.CHUNK_SIZE, config.CHUNK_OVERLAP)

    def on_new_file(raw: dict) -> None:
        # Checkpoint of the ingest pipeline: turn the raw file into text.
        message = NewFileMessage(**raw)
        path = Path(message.file_path)
        log.info("Extracting text from %s", message.file_name)

        text = extract_text(path)
        if not text.strip():
            log.warning("No text extracted from %s", message.file_name)
            return

        chunks = chunker.split(text)
        log.info("Extracted %d chunks from %s", len(chunks), message.file_name)
        description = text[: config.DESCRIPTION_LENGTH].strip()

        for index, chunk_text in enumerate(chunks):
            # One message per chunk so the Vectorizer can process them in parallel.
            # The chunk_id is a deterministic hash of (file, index, text) so
            # re-ingesting the same file produces identical ids and the
            # Vectorizer's upsert overwrites instead of duplicating chunks.
            chunk = ChunkMessage(
                chunk_id=hashlib.sha256(
                    f"{message.file_name}\0{index}\0{chunk_text}".encode("utf-8")
                ).hexdigest(),
                chunk_text=chunk_text,
                file_name=message.file_name,
                description=description,
                original_path=message.file_path,
                chunk_index=index,
                file_size=message.file_size,
            )
            publisher.publish(Queues.CHUNKS_TO_PROCESS, chunk)
            log.info("Published chunk %d for %s", index, message.file_name)

    try:
        consumer.consume(Queues.NEW_FILE, on_new_file)
    finally:
        consumer.close()
        publisher.close()


if __name__ == "__main__":
    main()