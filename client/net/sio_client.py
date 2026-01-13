"""Socket.IO network client integrating with AsyncClient in a background loop."""

from __future__ import annotations

import asyncio
import threading
import time
from typing import Any, Optional

import queue
import socketio

from client.src.logger import LoggerConfig, get_logger


log = get_logger(LoggerConfig(name="net", level="INFO"))


class SioNetClient:
    def __init__(self) -> None:
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

        self._sio = socketio.AsyncClient(logger=False, engineio_logger=False)
        self._sio.on("world_snapshot", handler=self._on_world_snapshot)
        self._sio.on("disconnect", handler=self._on_disconnect)

        self.connected: bool = False
        self.player_id: Optional[int] = None
        self.body_id: Optional[int] = None
        self.active_url: Optional[str] = None
        self._connect_lock = threading.Lock()
        self._snapshot_queue: "queue.Queue[dict[str, Any]]" = queue.Queue(maxsize=1)

    # ------------------------------------------------------------------
    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def connect(self, url: str, *, timeout: float = 5.0) -> None:
        with self._connect_lock:
            fut = asyncio.run_coroutine_threadsafe(self._connect_impl(url), self._loop)
            result = fut.result(timeout)
            if not result:
                raise ConnectionError("join_game failed")
            self.connected = True
            self.active_url = url

    def send_input(self, payload: dict[str, Any]) -> None:
        if not self.connected or not self.player_id:
            return
        pkt = dict(payload)
        pkt["player_id"] = self.player_id
        asyncio.run_coroutine_threadsafe(self._sio.emit("player_input", pkt), self._loop)

    def close(self, timeout: float = 3.0) -> None:
        if self._loop.is_closed():
            return
        fut = asyncio.run_coroutine_threadsafe(self._disconnect_impl(), self._loop)
        try:
            fut.result(timeout)
        except Exception as exc:  # noqa: BLE001
            log.warning("close timeout: %s", exc)
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout)

    # ------------------------------------------------------------------
    async def _connect_impl(self, url: str) -> bool:
        if self.connected:
            await self._sio.disconnect()
        await self._sio.connect(url, transports=["websocket"])
        try:
            resp = await self._sio.call("join_game", {}, timeout=3.0)
        except Exception as exc:  # noqa: BLE001
            log.error("join_game failed: %s", exc)
            return False
        pid = resp.get("player_id")
        if pid is None:
            log.error("join_game rejected: %s", resp)
            return False
        self.player_id = int(pid)
        body = resp.get("body", {})
        self.body_id = body.get("id")
        log.info("Joined game pid=%s body=%s", self.player_id, body)
        return True

    async def _disconnect_impl(self) -> None:
        if self.connected:
            await self._sio.disconnect()
        self.connected = False
        self.player_id = None
        self.body_id = None

    async def _on_world_snapshot(self, data: dict[str, Any]) -> None:
        # keep only latest snapshot
        data["_recv_ts"] = time.perf_counter()
        try:
            while True:
                self._snapshot_queue.get_nowait()
        except queue.Empty:
            pass
        try:
            self._snapshot_queue.put_nowait(data)
        except queue.Full:
            pass

    async def _on_disconnect(self) -> None:
        self.connected = False
        log.info("Socket.IO disconnected")

    def consume_snapshot(self) -> Optional[dict[str, Any]]:
        try:
            return self._snapshot_queue.get_nowait()
        except queue.Empty:
            return None
