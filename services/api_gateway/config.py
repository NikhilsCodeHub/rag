import os

from dotenv import load_dotenv

load_dotenv()


class Config:
    # REST layer config: RabbitMQ to publish questions and consume answers,
    # Redis to cache answers and hold the unique_id -> answer map for polling.
    RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "localhost")
    RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
    RABBITMQ_USER = os.getenv("RABBITMQ_USER", "guest")
    RABBITMQ_PASSWORD = os.getenv("RABBITMQ_PASSWORD", "guest")
    RABBITMQ_VHOST = os.getenv("RABBITMQ_VHOST", "/")

    REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
    REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
    REDIS_DB = int(os.getenv("REDIS_DB", "0"))
    CACHE_TTL_SECONDS = int(os.getenv("CACHE_TTL_SECONDS", "86400"))

    # Dashboard: on-disk SQLite for question/usage history and the same
    # ChromaDB collection the vectorizer writes so /dashboard can report on it.
    METRICS_DB_PATH = os.getenv("METRICS_DB_PATH", "./metrics.db")
    CHROMA_DB_PATH = os.getenv("CHROMA_DB_PATH", "./chroma-data")
    COLLECTION_NAME = os.getenv("COLLECTION_NAME", "rag_documents")
