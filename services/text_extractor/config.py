import os

from dotenv import load_dotenv

load_dotenv()


class Config:
    # All settings are overridable via env vars / .env, with sane defaults for
    # local dev. Split into of infra (RabbitMQ) and extraction tuning knobs.
    RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "localhost")
    RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
    RABBITMQ_USER = os.getenv("RABBITMQ_USER", "guest")
    RABBITMQ_PASSWORD = os.getenv("RABBITMQ_PASSWORD", "guest")
    RABBITMQ_VHOST = os.getenv("RABBITMQ_VHOST", "/")

    CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "500"))
    CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "50"))
    DESCRIPTION_LENGTH = int(os.getenv("DESCRIPTION_LENGTH", "200"))