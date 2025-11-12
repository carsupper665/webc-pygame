from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
import math

from client.src.logger import LoggerConfig, get_logger


log = get_logger(LoggerConfig(name="server", level="INFO"))

PLAYER_DEFAULT_HP = 3
FIRE_COOLDOWN = 0.2
PROJECTILE_SPEED = 600.0
PROJECTILE_TTL = 1.5
PROJECTILE_RADIUS = 4.0


@dataclass
class Body:
    id: int
    x: float
    y: float
    vx: float = 0.0
    vy: float = 0.0
    r: float = 8.0
    damping: float = 3.8
    ax: float = 0.0
    ay: float = 0.0
    max_speed: float = 500.0


@dataclass
class Player:
    player_id: int
    body_id: int
    sid: str
    hp: int = PLAYER_DEFAULT_HP
    last_fire: float = 0.0


@dataclass
class InputState:
    frame_id: int = 0
    ax: float = 0.0
    ay: float = 0.0
    btn: int = 0
    fire: bool = False
    aim_x: float = 0.0
    aim_y: float = 0.0


@dataclass
class Projectile:
    proj_id: int
    owner_id: int
    x: float
    y: float
    vx: float
    vy: float
    ttl: float = PROJECTILE_TTL
    r: float = PROJECTILE_RADIUS


@dataclass
class World:
    width: int = 960
    height: int = 540
    next_body_id: int = 1
    next_projectile_id: int = 1
    bodies: Dict[int, Body] = field(default_factory=dict)
    players: Dict[int, Player] = field(default_factory=dict)
    sid_to_player: Dict[str, int] = field(default_factory=dict)
    body_to_player: Dict[int, int] = field(default_factory=dict)
    last_input: Dict[int, InputState] = field(default_factory=dict)
    cell_size: float = 32.0
    grid: Dict[Tuple[int, int], List[int]] = field(default_factory=dict)
    body_cells: Dict[int, Tuple[int, int]] = field(default_factory=dict)
    projectiles: Dict[int, Projectile] = field(default_factory=dict)
    snapshot_buffer: List[Dict[str, float]] = field(default_factory=list)
    projectile_buffer: List[Dict[str, float]] = field(default_factory=list)
    pending_events: List[Dict[str, Any]] = field(default_factory=list)

    def create_body(self, x: float, y: float, r: float = 8.0) -> int:
        bid = self.next_body_id
        self.next_body_id += 1
        body = Body(id=bid, x=x, y=y, r=r)
        self.bodies[bid] = body
        self._insert_into_grid(bid)
        return bid

    def add_player(self, sid: str, *, x: float | None = None, y: float | None = None) -> Player:
        # Rejoin support: return existing
        if sid in self.sid_to_player:
            pid = self.sid_to_player[sid]
            return self.players[pid]
        x = x if x is not None else self.width / 2
        y = y if y is not None else self.height / 2
        body_id = self.create_body(x, y, r=8.0)
        pid = body_id  # keep ids close to body ids for debugging
        player = Player(player_id=pid, body_id=body_id, sid=sid)
        self.players[pid] = player
        self.sid_to_player[sid] = pid
        self.body_to_player[body_id] = pid
        self.last_input[pid] = InputState()
        log.info("Player joined pid=%s sid=%s body=%s", pid, sid, body_id)
        return player

    def remove_by_sid(self, sid: str) -> None:
        pid = self.sid_to_player.pop(sid, None)
        if pid is None:
            return
        self._remove_player(pid)

    def player_for_sid(self, sid: str) -> Optional[Player]:
        pid = self.sid_to_player.get(sid)
        return self.players.get(pid) if pid is not None else None

    def set_player_input(
        self,
        sid: str,
        *,
        frame_id: int,
        ax: float,
        ay: float,
        btn: int,
        fire: bool,
        aim_x: float,
        aim_y: float,
    ) -> bool:
        player = self.player_for_sid(sid)
        if not player:
            return False
        state = self.last_input.setdefault(player.player_id, InputState())
        state.ax = ax
        state.ay = ay
        state.btn = btn
        state.frame_id = frame_id
        if fire:
            state.fire = True
            state.aim_x = aim_x
            state.aim_y = aim_y
        return True

    def apply_inputs(self, accel: float = 1800.0) -> None:
        for pid, inp in self.last_input.items():
            player = self.players.get(pid)
            if not player:
                continue
            body = self.bodies.get(player.body_id)
            if not body:
                continue
            body.ax = inp.ax * accel
            body.ay = inp.ay * accel

    def handle_fire_requests(self, now: float) -> None:
        for pid, inp in self.last_input.items():
            if not inp.fire:
                continue
            inp.fire = False
            player = self.players.get(pid)
            if not player:
                continue
            if now - player.last_fire < FIRE_COOLDOWN:
                continue
            self._spawn_projectile(player, inp.aim_x, inp.aim_y)
            player.last_fire = now

    def _spawn_projectile(self, player: Player, aim_x: float, aim_y: float) -> None:
        body = self.bodies.get(player.body_id)
        if not body:
            return
        length = math.hypot(aim_x, aim_y)
        if length == 0:
            return
        dir_x = aim_x / length
        dir_y = aim_y / length
        proj_id = self.next_projectile_id
        self.next_projectile_id += 1
        projectile = Projectile(
            proj_id=proj_id,
            owner_id=player.player_id,
            x=body.x,
            y=body.y,
            vx=dir_x * PROJECTILE_SPEED,
            vy=dir_y * PROJECTILE_SPEED,
        )
        self.projectiles[proj_id] = projectile

    def step_projectiles(self, dt: float) -> None:
        to_remove: List[int] = []
        for proj in self.projectiles.values():
            proj.x += proj.vx * dt
            proj.y += proj.vy * dt
            proj.ttl -= dt
            if (
                proj.ttl <= 0
                or proj.x < 0
                or proj.x > self.width
                or proj.y < 0
                or proj.y > self.height
            ):
                to_remove.append(proj.proj_id)
                continue
            hit = self._projectile_hit(proj)
            if hit:
                self.apply_damage(hit, 1, proj.owner_id)
                to_remove.append(proj.proj_id)
        for proj_id in to_remove:
            self.projectiles.pop(proj_id, None)

    def _projectile_hit(self, proj: Projectile) -> Optional[int]:
        for pid, player in self.players.items():
            if pid == proj.owner_id:
                continue
            body = self.bodies.get(player.body_id)
            if not body:
                continue
            dx = body.x - proj.x
            dy = body.y - proj.y
            if dx * dx + dy * dy <= (body.r + proj.r) ** 2:
                return pid
        return None

    def apply_damage(self, player_id: int, amount: int, killer_id: int | None = None) -> None:
        player = self.players.get(player_id)
        if not player:
            return
        player.hp -= amount
        log.debug("Player %s took %s dmg -> hp=%s", player_id, amount, player.hp)
        if player.hp <= 0:
            self._record_event(
                {
                    "type": "death",
                    "player_id": player_id,
                    "killer_id": killer_id,
                }
            )
            self._remove_player(player_id)

    def _remove_player(self, player_id: int) -> None:
        player = self.players.pop(player_id, None)
        if not player:
            return
        self.sid_to_player.pop(player.sid, None)
        self.last_input.pop(player_id, None)
        self.body_to_player.pop(player.body_id, None)
        body = self.bodies.pop(player.body_id, None)
        if body:
            self._remove_from_grid(body.id)
        log.info("Player removed pid=%s", player_id)

    def snapshot(self, tick: int) -> Dict[str, Any]:
        entities: List[Dict[str, Any]] = []
        buffer = self.snapshot_buffer
        bodies = list(self.bodies.values())
        for idx, body in enumerate(bodies):
            if idx >= len(buffer):
                buffer.append({"id": body.id, "x": body.x, "y": body.y, "vx": body.vx, "vy": body.vy, "r": body.r, "player_id": None})
            entry = buffer[idx]
            entry["id"] = body.id
            entry["x"] = body.x
            entry["y"] = body.y
            entry["vx"] = body.vx
            entry["vy"] = body.vy
            entry["r"] = body.r
            entry["player_id"] = self.body_to_player.get(body.id)
            entities.append(entry.copy())

        proj_list: List[Dict[str, Any]] = []
        proj_buffer = self.projectile_buffer
        projectiles = list(self.projectiles.values())
        for idx, proj in enumerate(projectiles):
            if idx >= len(proj_buffer):
                proj_buffer.append({"id": proj.proj_id, "x": proj.x, "y": proj.y, "r": proj.r, "owner_id": proj.owner_id})
            entry = proj_buffer[idx]
            entry["id"] = proj.proj_id
            entry["x"] = proj.x
            entry["y"] = proj.y
            entry["r"] = proj.r
            entry["owner_id"] = proj.owner_id
            proj_list.append(entry.copy())

        players_list = [{"player_id": pid, "hp": player.hp} for pid, player in self.players.items()]

        snapshot = {
            "tick": tick,
            "frame_id": tick,
            "entities": entities,
            "projectiles": proj_list,
            "players": players_list,
        }
        events = self.consume_events()
        if events:
            snapshot["events"] = events
        return snapshot

    def _cell_for(self, body: Body) -> Tuple[int, int]:
        return int(body.x // self.cell_size), int(body.y // self.cell_size)

    def _insert_into_grid(self, body_id: int) -> None:
        body = self.bodies.get(body_id)
        if not body:
            return
        cell = self._cell_for(body)
        self.grid.setdefault(cell, []).append(body_id)
        self.body_cells[body_id] = cell

    def _remove_from_grid(self, body_id: int) -> None:
        cell = self.body_cells.pop(body_id, None)
        if cell is None:
            return
        ids = self.grid.get(cell)
        if ids and body_id in ids:
            ids.remove(body_id)
            if not ids:
                self.grid.pop(cell, None)

    def _update_grid_cell(self, body_id: int) -> None:
        body = self.bodies.get(body_id)
        if not body:
            return
        target = self._cell_for(body)
        current = self.body_cells.get(body_id)
        if current == target:
            return
        if current:
            ids = self.grid.get(current)
            if ids and body_id in ids:
                ids.remove(body_id)
                if not ids:
                    self.grid.pop(current, None)
        self.grid.setdefault(target, []).append(body_id)
        self.body_cells[body_id] = target

    def nearby_pairs(self) -> List[Tuple[int, int]]:
        seen = set()
        pairs: List[Tuple[int, int]] = []
        neighbor_offsets = ((0, 0), (1, 0), (0, 1), (1, 1), (1, -1))
        for (cx, cy), ids in self.grid.items():
            if not ids:
                continue
            for idx, a_id in enumerate(ids):
                for b_id in ids[idx + 1 :]:
                    key = tuple(sorted((a_id, b_id)))
                    if key not in seen:
                        seen.add(key)
                        pairs.append((a_id, b_id))
            for dx, dy in neighbor_offsets[1:]:
                neighbor = (cx + dx, cy + dy)
                nbr_ids = self.grid.get(neighbor)
                if not nbr_ids:
                    continue
                for a_id in ids:
                    for b_id in nbr_ids:
                        key = tuple(sorted((a_id, b_id)))
                        if key not in seen:
                            seen.add(key)
                            pairs.append((a_id, b_id))
        return pairs

    def _record_event(self, event: Dict[str, Any]) -> None:
        self.pending_events.append(event)

    def consume_events(self) -> List[Dict[str, Any]]:
        events = list(self.pending_events)
        self.pending_events.clear()
        return events
