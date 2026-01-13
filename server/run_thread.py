"""Threaded Uvicorn launcher used by start.py."""

from __future__ import annotations

import asyncio
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Optional

import uvicorn

from client.src.logger import LoggerConfig, get_logger


log = get_logger(LoggerConfig(name="server", level="INFO"))


class ServerThread(threading.Thread):
    """Run a FastAPI/Socket.IO app inside a background thread."""

    def __init__(
        self,
        app: Any,
        host: str = "127.0.0.1",
        port: int = 8765,
        log_level: str = "info",
    ) -> None:
        super().__init__(name="ServerThread", daemon=True)
        self._app = app
        self.host = host
        self.port = port
        self.log_level = log_level
        self._server: Optional[uvicorn.Server] = None
        self._ready = threading.Event()
        self._stopped = threading.Event()

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def run(self) -> None:  # pragma: no cover - requires runtime threading
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        config = uvicorn.Config(
            self._app,
            host=self.host,
            port=self.port,
            loop="asyncio",
            lifespan="auto",
            log_level=self.log_level,
        )
        self._server = uvicorn.Server(config)

        async def _watch_started() -> None:
            while not self._server.started:
                await asyncio.sleep(0.1)
            log.info("Server ready at %s", self.base_url)
            self._ready.set()

        loop.create_task(_watch_started())
        try:
            loop.run_until_complete(self._server.serve())
        finally:
            self._ready.set()
            self._stopped.set()
            loop.close()
            log.info("Server thread stopped")

    def wait_ready(self, timeout: float = 3.0, healthcheck: bool = True) -> bool:
        """Wait for server to signal readiness; optionally probe /healthz."""

        if self._ready.wait(timeout):
            return True
        if not healthcheck:
            return False
        return self._probe_healthz(timeout)

    def _probe_healthz(self, timeout: float) -> bool:
        deadline = time.time() + timeout
        url = f"{self.base_url}/healthz"
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(url, timeout=timeout) as resp:
                    if resp.status == 200:
                        return True
            except (urllib.error.URLError, urllib.error.HTTPError):
                time.sleep(0.1)
        return False

    def stop(self, timeout: float = 5.0) -> bool:
        if self._server:
            self._server.should_exit = True
        self.join(timeout)
        if self.is_alive():
            log.error("Failed to stop server thread within %.1fs", timeout)
            return False
        return True


__all__ = ["ServerThread"]
