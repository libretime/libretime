import logging
import threading
from pathlib import Path
from time import sleep
from typing import Any, Literal

from ..models import MessageFormatKind
from ..utils import quote
from ..version import parse_liquidsoap_version
from ._connection import LiquidsoapConnection

logger = logging.getLogger(__name__)


class LiquidsoapClientError(Exception):
    """
    A Liquidsoap client error
    """


class _OwnedLock:
    """A non-reentrant lock that records the thread currently holding it."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._owner: int | None = None

    def __enter__(self) -> "_OwnedLock":
        self._lock.acquire()
        self._owner = threading.get_ident()
        return self

    def __exit__(self, *_exc: Any) -> None:
        self._owner = None
        self._lock.release()

    def held_by_current_thread(self) -> bool:
        return self._owner == threading.get_ident()


class LiquidsoapClient:
    """A client to communicate with a running Liquidsoap server."""

    conn: LiquidsoapConnection

    def __init__(
        self,
        host: str = "localhost",
        port: int = 0,
        path: Path | None = None,
        timeout: int = 15,
    ):
        self.conn = LiquidsoapConnection(
            host=host,
            port=port,
            path=path,
            timeout=timeout,
        )
        self._version = None
        self._lock = _OwnedLock()

    def _quote(self, value: Any) -> str:
        return quote(value, double=True)

    def _set_var(self, name: str, value: Any) -> None:
        if not self._lock.held_by_current_thread():
            raise RuntimeError("_set_var must be called with self._lock held")

        self.conn.write(f"var.set {name}={value}")

        result = self.conn.read()
        if f"Variable {name} set" not in result:
            logger.error("unexpected response: %s", result)

    def _get_version(self) -> tuple[int, int, int]:
        self.conn.write("version")
        self._version = parse_liquidsoap_version(self.conn.read())
        return self._version

    def version(self) -> tuple[int, int, int]:
        with self._lock, self.conn:
            return self._get_version()

    def wait_for_version(self, timeout: int = 30) -> tuple[int, int, int]:
        while timeout > 0:
            try:
                version = self.version()
                logger.info("found version %s", version)
                return version
            except OSError as exception:
                logger.warning("could not get version: %s", exception)
                timeout -= 1
                sleep(1)

        raise LiquidsoapClientError("could not get liquidsoap version")

    def queues_remove(self, *queues: int) -> None:
        with self._lock, self.conn:
            for queue_id in queues:
                # Built-in request.queue command: drops all pending requests
                # in the slot and skips the active one. The template-registered
                # queues.sN_skip only wraps source.skip, which leaves anything
                # queued behind the active request in place (#3415).
                self.conn.write(f"s{queue_id}.flush_and_skip")
                self.conn.read()  # Flush

    def queue_push(self, queue_id: int, entry: str, show_name: str) -> None:
        with self._lock, self.conn:
            self.conn.write(f"s{queue_id}.push {entry}")
            self.conn.read()  # Flush
            self._set_var("show_name", self._quote(show_name))

    def web_stream_get_id(self) -> str:
        with self._lock, self.conn:
            self.conn.write("web_stream.get_id")
            return self.conn.read().splitlines()[0]

    def web_stream_start(self) -> None:
        with self._lock, self.conn:
            self.conn.write("sources.start_schedule")
            self.conn.read()  # Flush
            self.conn.write("sources.start_web_stream")
            self.conn.read()  # Flush

    def web_stream_start_buffer(self, schedule_id: int, uri: str) -> None:
        with self._lock, self.conn:
            self.conn.write(f"web_stream.set_id {schedule_id}")
            self.conn.read()  # Flush
            self.conn.write(f"http.restart {uri}")
            self.conn.read()  # Flush

    def web_stream_stop(self) -> None:
        with self._lock, self.conn:
            self.conn.write("sources.stop_web_stream")
            self.conn.read()  # Flush

    def web_stream_stop_buffer(self) -> None:
        with self._lock, self.conn:
            self.conn.write("http.stop")
            self.conn.read()  # Flush
            self.conn.write("web_stream.set_id -1")
            self.conn.read()  # Flush

    def source_switch_status(
        self,
        name: Literal["master_dj", "live_dj", "scheduled_play"],
        streaming: bool,
    ) -> None:
        name_map = {
            "master_dj": "input_main",
            "live_dj": "input_show",
            "scheduled_play": "schedule",
        }
        action = "start" if streaming else "stop"
        with self._lock, self.conn:
            self.conn.write(f"sources.{action}_{name_map[name]}")
            self.conn.read()  # Flush

    def harbor_kick(
        self,
        name: Literal["master_dj", "live_dj"],
    ) -> None:
        name_map = {
            "master_dj": "input_main",
            "live_dj": "input_show",
        }
        with self._lock, self.conn:
            self.conn.write(f"harbor:{name_map[name]}.stop")
            self.conn.read()  # Flush

    def settings_update(
        self,
        *,
        station_name: str | None = None,
        message_format: MessageFormatKind | int | None = None,
        message_offline: str | None = None,
        input_fade_transition: float | None = None,
    ) -> None:
        with self._lock, self.conn:
            if station_name is not None:
                self._set_var("station_name", self._quote(station_name))
            if message_format is not None:
                if isinstance(message_format, MessageFormatKind):
                    message_format = message_format.value
                # Use an interactive.string until Liquidsoap have interactive.int
                # variables
                self._set_var("message_format", self._quote(message_format))
            if message_offline is not None:
                self._set_var("message_offline", self._quote(message_offline))
            if input_fade_transition is not None:
                self._set_var("input_fade_transition", input_fade_transition)
