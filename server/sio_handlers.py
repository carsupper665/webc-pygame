from __future__ import annotations

from typing import Any, Optional

from client.src.logger import LoggerConfig, get_logger
from server.game.world import World
from server.game.loop import GameLoop


log = get_logger(LoggerConfig(name="server", level="INFO"))

_world: Optional[World] = None
_loop: Optional[GameLoop] = None
_sio: Any = None


def set_runtime(world: World, loop: GameLoop, sio: Any) -> None:
    global _world, _loop, _sio
    _world, _loop, _sio = world, loop, sio
    log.info("SIO runtime set (world=%s, loop=%s)", id(world), id(loop))


async def on_connect(sid: str, environ: dict[str, Any]) -> None:
    log.info("connect sid=%s", sid)


async def on_disconnect(sid: str) -> None:
    if _world:
        _world.remove_by_sid(sid)
    log.info("disconnect sid=%s", sid)


async def on_join_game(sid: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
    log.info("join_game sid=%s data=%s", sid, data)
    assert _world is not None
    if data is not None and not isinstance(data, dict):
        return {"error": "invalid_payload"}
    existing = _world.player_for_sid(sid)
    if existing:
        body = _world.bodies[existing.body_id]
        return {"player_id": existing.player_id, "body": {"id": body.id, "x": body.x, "y": body.y, "r": body.r}}
    p = _world.add_player(sid)
    body = _world.bodies[p.body_id]
    return {"player_id": p.player_id, "body": {"id": body.id, "x": body.x, "y": body.y, "r": body.r}}


async def on_player_input(sid: str, data: dict[str, Any]) -> dict[str, Any]:
    assert _world is not None
    try:
        player_id = int(data.get("player_id"))
        frame_id = int(data.get("frame_id"))
        ax = float(data.get("ax", 0.0))
        ay = float(data.get("ay", 0.0))
        btn = int(data.get("btn", 0))
        fire = bool(data.get("fire"))
        aim_x = float(data.get("aim_x", 0.0))
        aim_y = float(data.get("aim_y", 0.0))
    except Exception as exc:  # noqa: BLE001
        log.error("invalid input payload: %s", exc)
        return {"ok": False, "error": "invalid_payload"}

    # verify sid belongs to player_id
    p = _world.player_for_sid(sid)
    if not p or p.player_id != player_id:
        log.warning("sid=%s tried to control pid=%s", sid, player_id)
        return {"ok": False, "error": "forbidden"}

    _world.set_player_input(
        sid,
        frame_id=frame_id,
        ax=ax,
        ay=ay,
        btn=btn,
        fire=fire,
        aim_x=aim_x,
        aim_y=aim_y,
    )
    return {"ok": True}
