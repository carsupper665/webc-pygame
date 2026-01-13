"""FastAPI + Socket.IO application for local server thread."""

from __future__ import annotations

from datetime import datetime
from typing import Any
import asyncio

import socketio
from fastapi import FastAPI

from client.src.logger import LoggerConfig, get_logger
from server.game.world import World
from server.game.loop import GameLoop
from server.sio_handlers import (
    set_runtime,
    on_connect as _on_connect,
    on_disconnect as _on_disconnect,
    on_join_game as _on_join_game,
    on_player_input as _on_player_input,
)

log = get_logger(LoggerConfig(name="server", level="INFO"))

fastapi_app = FastAPI(title="WebC Local Server", version="0.1.0")

sio = socketio.AsyncServer(
    async_mode="asgi",
    cors_allowed_origins="*",
    logger=False,
    engineio_logger=False,
)


@fastapi_app.get("/healthz", tags=["system"])
async def healthz() -> dict[str, str]:
    """Simple readiness endpoint used by the launcher."""
    return {"status": "ok", "ts": datetime.utcnow().isoformat()}


@sio.event
async def connect(sid: str, environ: dict[str, Any]):  # pragma: no cover - logging only
    await _on_connect(sid, environ)


@sio.event
async def disconnect(sid: str):  # pragma: no cover - logging only
    await _on_disconnect(sid)


@sio.event
async def ping(sid: str, payload: dict[str, Any] | None = None):
    """Echo ping event back as pong for quick smoke tests."""
    data = {"pong": True, "echo": payload or {}, "ts": datetime.utcnow().isoformat()}
    await sio.emit("pong", data, to=sid)


@sio.event
async def join_game(sid: str, payload: dict[str, Any] | None = None):
    return await _on_join_game(sid, payload)


@sio.event
async def player_input(sid: str, payload: dict[str, Any]):
    return await _on_player_input(sid, payload)


app = socketio.ASGIApp(sio, other_asgi_app=fastapi_app)

_snapshot_task: asyncio.Task | None = None
_game_loop: GameLoop | None = None
_world: World | None = None


@fastapi_app.on_event("startup")
async def _startup() -> None:
    global _snapshot_task, _game_loop, _world
    _world = World()
    _game_loop = GameLoop(_world)
    set_runtime(_world, _game_loop, sio)
    _game_loop.start()

    async def _broadcast() -> None:
        assert _game_loop is not None and _world is not None
        try:
            while True:
                await asyncio.sleep(0.05)  # 20 Hz
                snap = _world.snapshot(_game_loop.tick)
                await sio.emit("world_snapshot", snap)
        except asyncio.CancelledError:  # pragma: no cover - shutdown path
            pass

    _snapshot_task = asyncio.create_task(_broadcast())
    log.info("Startup completed: world+loop+snapshot broadcaster ready")


@fastapi_app.on_event("shutdown")
async def _shutdown() -> None:
    global _snapshot_task, _game_loop
    if _snapshot_task and not _snapshot_task.done():
        _snapshot_task.cancel()
        try:
            await _snapshot_task
        except asyncio.CancelledError:  # pragma: no cover
            pass
    if _game_loop:
        await _game_loop.stop()
    log.info("Shutdown completed")

__all__ = ["app", "sio", "fastapi_app"]
