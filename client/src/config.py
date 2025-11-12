"""Shared configuration helpers for the Arcade client."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from typing import Any, Optional, Protocol


class NetClientProto(Protocol):
    connected: bool

    def connect(self, url: str, *, timeout: float = 5.0) -> None: ...

    def send_input(self, payload: dict[str, Any]) -> None: ...

    def close(self, timeout: float = 3.0) -> None: ...


@dataclass
class ClientConfig:
    run_local_server: bool = True
    server_host: str = "127.0.0.1"
    server_port: int = 8765
    external_server_url: Optional[str] = None
    log_level: str = "info"
    debug_overlay: bool = False

    def apply_env_overrides(self) -> None:
        if (value := os.getenv("SERVER_HOST")):
            self.server_host = value
        if (value := os.getenv("SERVER_PORT")):
            try:
                self.server_port = int(value)
            except ValueError:
                pass
        if (value := os.getenv("SERVER_URL")):
            self.external_server_url = value
            self.run_local_server = False
        if (value := os.getenv("RUN_LOCAL_SERVER")):
            self.run_local_server = value not in {"0", "false", "False"}
        if (value := os.getenv("DEBUG_OVERLAY")):
            self.debug_overlay = value not in {"0", "false", "False"}

    @property
    def default_server_url(self) -> str:
        return f"http://{self.server_host}:{self.server_port}"

    def resolved_server_url(self) -> str:
        return self.external_server_url or self.default_server_url


@dataclass
class AppContext:
    config: ClientConfig
    net_client: NetClientProto
    active_server_url: str = field(init=False)
    debug_overlay: bool = field(init=False)

    def __post_init__(self) -> None:
        self.active_server_url = self.config.resolved_server_url()
        self.debug_overlay = self.config.debug_overlay

    def set_active_url(self, url: str) -> None:
        self.active_server_url = url
