import os

from dotenv import load_dotenv

load_dotenv()


class Config:
    # Watch folder config. ALLOWED_EXTENSIONS controls which dropped files get
    # ingested; anything else is ignored by the monitor.
    RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "localhost")
    RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
    RABBITMQ_USER = os.getenv("RABBITMQ_USER", "guest")
    RABBITMQ_PASSWORD = os.getenv("RABBITMQ_PASSWORD", "guest")
    RABBITMQ_VHOST = os.getenv("RABBITMQ_VHOST", "/")

    WATCHED_FOLDER = os.getenv("WATCHED_FOLDER", "./inbox")
    ALLOWED_EXTENSIONS = {
        ext.strip().lower().lstrip(".")
        for ext in os.getenv("ALLOWED_EXTENSIONS", "pdf,jpg,png").split(",")
        if ext.strip()
    }