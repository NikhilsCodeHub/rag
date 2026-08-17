import os
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Set

from watchdog.events import FileSystemEventHandler

from shared import NewFileMessage, Queues, RabbitMQPublisher, get_logger

log = get_logger("file_monitor")

TEMP_PREFIXES = (".", "~")
TEMP_SUFFIXES = (
    ".tmp",
    ".temp",
    ".part",
    ".partial",
    ".swp",
    ".swo",
    ".crdownload",
    ".goutputstream",
    ".DS_Store",
)
IGNORED_BASE_NAMES = {".ds_store"}


class IngestionHandler(FileSystemEventHandler):
    """Publishes a `new_file` message once an incoming document is ready.

    Listens for both created and closed events. Because macOS generally does
    not emit close events, created files are additionally polled until their
    size stops changing (writes finished) before publishing.
    """

    def __init__(
        self,
        publisher: RabbitMQPublisher,
        allowed_extensions: Set[str],
        debounce_seconds: float = 2.0,
        stable_checks: int = 5,
        stable_interval: float = 0.5,
    ) -> None:
        self._publisher = publisher
        self._allowed = {ext.lower() for ext in allowed_extensions}
        self._debounce_seconds = debounce_seconds
        self._stable_checks = stable_checks
        self._stable_interval = stable_interval
        self._last_published: dict[str, float] = {}
        self._lock = threading.Lock()

    def on_created(self, event) -> None:
        # macOS doesn't emit close events reliably, so on "created" we spawn a
        # thread that waits for the file to finish being written (see below).
        if not event.is_directory:
            threading.Thread(
                target=self._publish_after_stable,
                args=(event.src_path,),
                daemon=True,
            ).start()

    def on_closed(self, event) -> None:
        if not event.is_directory:
            self._publish(event.src_path)

    def _publish_after_stable(self, src_path: str) -> None:
        # Poll file size until it stops changing across checks; this means the
        # writer is done and it's safe to hand the file to the next service.
        previous = -1
        for _ in range(self._stable_checks):
            try:
                size = os.path.getsize(src_path)
            except OSError:
                return
            if 0 < size == previous:
                break
            previous = size
            time.sleep(self._stable_interval)
        self._publish(src_path)

    def _publish(self, src_path: str) -> None:
        # Filter out temp files and debounce duplicates, then emit NewFileMessage.
        path = Path(src_path)
        extension = path.suffix.lstrip(".").lower()
        if extension not in self._allowed or self._is_temp(path):
            return
        if self._is_debounced(str(path)):
            return
        try:
            size = os.path.getsize(path)
        except OSError:
            return
        message = NewFileMessage(
            file_path=str(path),
            file_name=path.name,
            created_date=datetime.fromtimestamp(os.path.getctime(path)).isoformat(),
            file_size=size,
        )
        self._publisher.publish(Queues.NEW_FILE, message)
        log.info(
            "Published new_file message for %s (size=%d)", message.file_name, size
        )
        with self._lock:
            self._last_published[str(path)] = time.time()

    def _is_temp(self, path: Path) -> bool:
        # Skip partially-written and hidden files (e.g. ".DS_Store", "*.part",
        # "~foo") that editors and browsers leave around during saves.
        name = path.name
        lower = name.lower()
        if path.suffix.lower() in TEMP_SUFFIXES:
            return True
        if any(lower.endswith(s) for s in TEMP_SUFFIXES):
            return True
        if name.startswith(TEMP_PREFIXES):
            return True
        return lower in IGNORED_BASE_NAMES

    def _is_debounced(self, key: str) -> bool:
        # A file may trigger both on_created and on_closed; suppress a second
        # publish for the same path within the debounce window.
        with self._lock:
            last = self._last_published.get(key)
        return last is not None and (time.time() - last) < self._debounce_seconds