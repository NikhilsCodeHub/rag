import time
from pathlib import Path

from watchdog.observers import Observer

from services.file_monitor.config import Config
from services.file_monitor.watcher import IngestionHandler
from shared import RabbitMQPublisher, get_logger

log = get_logger("file_monitor")


def main() -> None:
    config = Config()
    watched = Path(config.WATCHED_FOLDER)
    watched.mkdir(parents=True, exist_ok=True)

    publisher = RabbitMQPublisher(
        host=config.RABBITMQ_HOST,
        port=config.RABBITMQ_PORT,
        user=config.RABBITMQ_USER,
        password=config.RABBITMQ_PASSWORD,
        vhost=config.RABBITMQ_VHOST,
    )
    handler = IngestionHandler(publisher, config.ALLOWED_EXTENSIONS)

    observer = Observer()
    observer.schedule(handler, str(watched), recursive=False)
    observer.start()
    log.info(
        "Watching %s for documents (allowed: %s)",
        watched,
        ", ".join(sorted(config.ALLOWED_EXTENSIONS)),
    )

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()
    publisher.close()


if __name__ == "__main__":
    main()