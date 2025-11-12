"""Minimal networking client used before real Socket.IO integration."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Optional
import urllib.error
import urllib.parse
import urllib.request

from client.src.logger import LoggerConfig, get_logger


log = get_logger(LoggerConfig(name="net", level="INFO"))


@dataclass
class NetClient:
    """Placeholder network client that performs health checks."""

    timeout: float = 3.0
    connected: bool = False
    current_url: Optional[str] = None

    def connect(self, base_url: str, *, timeout: Optional[float] = None) -> None:
        """Attempt to reach the server's /healthz endpoint."""

        health_url = self._health_url(base_url)
        log.info("Connecting to %s", base_url)
        try:
            with urllib.request.urlopen(health_url, timeout=timeout or self.timeout) as resp:
                if resp.status != 200:
                    raise ConnectionError(f"healthz returned {resp.status}")
                payload = json.loads(resp.read() or b"{}")
                log.debug("healthz payload=%s", payload)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:  # pragma: no cover - network
            self.connected = False
            self.current_url = None
            log.error("Connect failed: %s", exc)
            raise ConnectionError(str(exc)) from exc

        self.connected = True
        self.current_url = base_url
        log.info("Connected to %s", base_url)

    def send_input(self, payload: dict[str, Any]) -> None:
        log.debug("send_input ignored payload=%s", payload)

    def apply_server_state(self, snapshot: dict[str, Any]) -> None:
        log.debug("apply_server_state ignored snapshot=%s", snapshot)

    def close(self) -> None:
        if self.connected:
            log.info("Closing connection to %s", self.current_url)
        self.connected = False
        self.current_url = None

    @staticmethod
    def _health_url(base_url: str) -> str:
        base = base_url.rstrip("/") + "/"
        return urllib.parse.urljoin(base, "healthz")

