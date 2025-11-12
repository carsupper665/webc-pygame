"""Networking protocol stubs (client-side) for input and snapshot.

These helpers are placeholders to support the OpenSpec change
"define-server-client-game-roles". They currently do not perform
real network I/O; they only prepare structures and provide
reconcile hooks for future Socket.IO integration.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from time import time
from typing import Any, Dict

from .logger import LoggerConfig, get_logger


log = get_logger(LoggerConfig(name="net", level="INFO"))


@dataclass
class InputPacket:
    frame_id: int
    ax: float
    ay: float
    btn: int
    fire: bool
    aim_x: float
    aim_y: float
    t: float

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def pack_input(
    move_state: Dict[str, bool],
    frame_id: int,
    fire_dir: tuple[float, float] | None = None,
) -> Dict[str, Any]:
    """Create a minimal input packet from the current move_state.

    Note: Stub only. No emission is performed here.
    """
    ax = float(bool(move_state.get("right")) - bool(move_state.get("left")))
    ay = float(bool(move_state.get("up")) - bool(move_state.get("down")))
    fire = fire_dir is not None
    aim_x, aim_y = fire_dir if fire_dir else (0.0, 0.0)
    pkt = InputPacket(
        frame_id=frame_id,
        ax=ax,
        ay=ay,
        btn=0,
        fire=fire,
        aim_x=aim_x,
        aim_y=aim_y,
        t=time(),
    )
    log.debug(
        "pack_input frame=%s ax=%.2f ay=%.2f fire=%s",
        frame_id,
        ax,
        ay,
        fire,
    )
    return pkt.to_dict()


def reconcile_snapshot(snapshot: Dict[str, Any]) -> None:
    """Placeholder for applying authoritative snapshot to client state.

    This is intentionally a no-op for now; it will be wired to
    the game state once the server starts emitting snapshots.
    """
    log.debug("reconcile_snapshot noop snapshot_keys=%s", list(snapshot.keys()))
