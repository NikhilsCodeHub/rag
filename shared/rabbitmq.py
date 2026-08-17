import json
import logging
import os
import threading
import time
from typing import Any, Callable, Mapping, Optional, Union

import pika
import pika.exceptions
from pydantic import BaseModel

log = logging.getLogger(__name__)


class Queues:
    # Central registry of every queue name in the system. Keeping the names in
    # one place avoids typos and makes the messaging topology easy to see.
    NEW_FILE = "new_file"
    CHUNKS_TO_PROCESS = "chunks-to-process"
    USER_QUESTIONS = "user_questions"
    TO_SUMMARIZE = "to_summarize"
    AI_RESPONSE = "ai_response"


class RabbitMQBase:
    """Base RabbitMQ connection with heartbeat and reconnection logic.

    Shared by all publishers and consumers. On connection loss it reconnects
    with exponential backoff. Queues are declared with a dead-letter setup so
    failed messages land in a ``.dlq`` queue instead of being lost.
    """

    DEAD_LETTER_EXCHANGE = "dlx"
    DEAD_LETTER_QUEUE_SUFFIX = ".dlq"

    def __init__(
        self,
        host: Optional[str] = None,
        port: Optional[int] = None,
        user: Optional[str] = None,
        password: Optional[str] = None,
        vhost: str = "/",
        heartbeat: int = 600,
        retry_delay: float = 3.0,
        max_retries: int = 10,
    ) -> None:
        self._host = host or os.getenv("RABBITMQ_HOST", "localhost")
        self._port = port or int(os.getenv("RABBITMQ_PORT", "5672"))
        self._user = user or os.getenv("RABBITMQ_USER", "guest")
        self._password = password or os.getenv("RABBITMQ_PASSWORD", "guest")
        self._vhost = vhost or os.getenv("RABBITMQ_VHOST", "/")
        self._heartbeat = heartbeat
        self._retry_delay = retry_delay
        self._max_retries = max_retries

        self._connection: Optional[pika.BlockingConnection] = None
        self._channel: Optional[pika.adapters.blocking_connection.BlockingChannel] = None

    def _connection_params(self) -> pika.ConnectionParameters:
        # Timeouts, host and credentials for a single connection attempt.
        return pika.ConnectionParameters(
            host=self._host,
            port=self._port,
            virtual_host=self._vhost,
            credentials=pika.PlainCredentials(self._user, self._password),
            heartbeat=self._heartbeat,
            blocked_connection_timeout=300,
            socket_timeout=10,
            connection_attempts=3,
            retry_delay=1,
        )

    def _connect(self) -> None:
        log.info("Connecting to RabbitMQ at %s:%s", self._host, self._port)
        self._connection = pika.BlockingConnection(self._connection_params())
        self._channel = self._connection.channel()
        self._channel.basic_qos(prefetch_count=1)
        self._declare_dead_letter_infrastructure()
        log.info("RabbitMQ connection established")

    def _declare_dead_letter_infrastructure(self) -> None:
        assert self._channel is not None
        self._channel.exchange_declare(
            exchange=self.DEAD_LETTER_EXCHANGE,
            exchange_type="direct",
            durable=True,
        )

    def _declare_queue(self, queue: str) -> None:
        assert self._channel is not None
        self._channel.queue_declare(
            queue=queue,
            durable=True,
            arguments={
                "x-dead-letter-exchange": self.DEAD_LETTER_EXCHANGE,
                "x-dead-letter-routing-key": f"{queue}{self.DEAD_LETTER_QUEUE_SUFFIX}",
            },
        )
        dlq = f"{queue}{self.DEAD_LETTER_QUEUE_SUFFIX}"
        self._channel.queue_declare(queue=dlq, durable=True)
        self._channel.queue_bind(
            exchange=self.DEAD_LETTER_EXCHANGE,
            queue=dlq,
            routing_key=dlq,
        )

    def _ensure_connection(self) -> None:
        if self._connection is not None and self._connection.is_open:
            return
        attempts = 0
        while True:
            try:
                self._connect()
                return
            except (pika.exceptions.AMQPConnectionError, OSError) as exc:
                attempts += 1
                if self._max_retries and attempts >= self._max_retries:
                    log.error("Gave up connecting to RabbitMQ after %s attempts", attempts)
                    raise
                delay = self._retry_delay * (2 ** (attempts - 1))
                log.warning("Connection failed (%s); retrying in %.1fs", exc, delay)
                time.sleep(delay)

    def _encode_body(self, message: Union[BaseModel, Mapping[str, Any], str]) -> bytes:
        # Normalise the 3 accepted message types into a single UTF-8 JSON payload.
        if isinstance(message, BaseModel):
            return message.model_dump_json().encode("utf-8")
        if isinstance(message, Mapping):
            return json.dumps(message).encode("utf-8")
        return json.dumps({"message": message}).encode("utf-8")

    def close(self) -> None:
        if self._connection is not None and self._connection.is_open:
            self._connection.close()
        self._connection = None
        self._channel = None


class RabbitMQPublisher(RabbitMQBase):
    # One-way sender: ensures a connection and declares the queue every time so
    # publishers don't race consumers on first boot. Publishes are serialised
    # with a lock because pika's BlockingConnection is not thread-safe and the
    # file monitor publishes from watchdog's background threads.
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._publish_lock = threading.Lock()

    def publish(self, queue: str, message: Union[BaseModel, Mapping[str, Any], str]) -> None:
        with self._publish_lock:
            self._ensure_connection()
            self._declare_queue(queue)
            assert self._channel is not None
            self._channel.basic_publish(
                exchange="",
                routing_key=queue,
                body=self._encode_body(message),
                properties=pika.BasicProperties(
                    content_type="application/json",
                    delivery_mode=2,
                ),
            )
            log.info("Published message to queue %s", queue)


class RabbitMQConsumer(RabbitMQBase):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._prefetch_count = int(kwargs.get("prefetch_count", 1))

    def consume(self, queue: str, callback: Callable[[dict], None]) -> None:
        """Block forever, consuming messages and calling ``callback`` per message.

        On success the message is acked. On failure it is nacked (no requeue)
        so it lands in the queue's dead-letter queue.
        """
        while True:
            try:
                self._ensure_connection()
                self._declare_queue(queue)
                assert self._channel is not None
                self._channel.basic_qos(prefetch_count=self._prefetch_count)
                self._channel.basic_consume(
                    queue=queue,
                    on_message_callback=self._handler(queue, callback),
                    auto_ack=False,
                )
                log.info("Consuming from queue %s", queue)
                self._channel.start_consuming()
            except pika.exceptions.AMQPError as exc:
                log.warning("RabbitMQ error: %s; reconnecting", exc)
                self._connection = None
                self._channel = None
                time.sleep(self._retry_delay)
            except KeyboardInterrupt:
                log.info("Interrupted, closing consumer")
                self.close()
                return

    def _handler(self, queue: str, callback: Callable[[dict], None]):
        # Wraps the user callback with ack/nack semantics: ack on success, nack
        # without requeue on failure so the message moves to the DLQ.
        def on_message(ch, method, properties, body):
            try:
                message = json.loads(body)
                callback(message)
                ch.basic_ack(delivery_tag=method.delivery_tag)
            except Exception:
                log.exception("Failed to process message from queue %s", queue)
                ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)

        return on_message
