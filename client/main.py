"""Arcade UI entry point with multiplayer IP input, projectiles, and HP."""

from __future__ import annotations

from collections import deque
from pathlib import Path
from typing import Dict, Optional, Any
import math
import time

import arcade
from arcade.gui import (
    UIAnchorLayout,
    UIBoxLayout,
    UIFlatButton,
    UIInputText,
    UILabel,
    UIView,
)

from src.config import AppContext, ClientConfig
from src.constants import SCREEN_H, SCREEN_W, TITLE
from src.logger import LoggerConfig, get_logger
from src.net_proto import pack_input
from entity.entitys import PlayerCircle, ProjectileCircle
from net.sio_client import SioNetClient

PLAYER_DEFAULT_HP = 3
PROJECTILE_DEFAULT_RADIUS = 4.0

log = get_logger(LoggerConfig(name="client", level="INFO"))

ROOT_DIR = Path(__file__).resolve().parent.parent
FONT_PATH = ROOT_DIR / "assets" / "fonts" / "SourceHanSansTC-Bold.otf"


def _button_style() -> dict:
    style = UIFlatButton.DEFAULT_STYLE.copy()
    for state in ("normal", "hover", "press", "disabled"):
        style[state]["font_name"] = ["思源黑體 Bold"]
    style["disabled"]["font_color"] = arcade.color.GRAY
    return style


class MenuView(UIView):
    def __init__(self, app_ctx: AppContext):
        super().__init__()
        self.app_ctx = app_ctx
        self._style = _button_style()

        anchor = UIAnchorLayout()
        self.add_widget(anchor)

        layout = UIBoxLayout(space_between=14)
        anchor.add(layout, anchor_x="center_x", anchor_y="center_y")

        title = UILabel(text=TITLE, font_size=36, text_color=arcade.color.WHITE)
        anchor.add(title, anchor_x="center_x", anchor_y="top", align_y=-60)

        self.server_input = UIInputText(text=self.app_ctx.active_server_url, width=320)
        layout.add(UILabel(text="Server URL / IP", text_color=arcade.color.ASH_GREY))
        layout.add(self.server_input)

        btn_single = UIFlatButton(text="Single Player", width=280, height=56, style=self._style)
        btn_connect = UIFlatButton(text="Connect & Play", width=280, height=56, style=self._style)
        layout.add(btn_single)
        layout.add(btn_connect)

        self.status_label = UILabel(text="", text_color=arcade.color.LIGHT_GREEN)
        layout.add(self.status_label)

        @btn_single.event("on_click")
        def _start_single(_evt):
            self.server_input.text = self.app_ctx.config.default_server_url
            self.app_ctx.set_active_url(self.server_input.text)
            self.window.show_view(GameView(self.app_ctx, mode="single"))

        @btn_connect.event("on_click")
        def _start_multi(_evt):
            url = self.server_input.text.strip() or self.app_ctx.config.default_server_url
            try:
                self.app_ctx.net_client.connect(url)
            except ConnectionError as exc:
                self._set_status(f"連線失敗：{exc}", arcade.color.RED)
                return
            self.app_ctx.set_active_url(url)
            self._set_status("連線成功，進入遊戲", arcade.color.LIGHT_GREEN)
            self.window.show_view(GameView(self.app_ctx, mode="multi"))

    def on_show_view(self) -> None:
        super().on_show_view()
        self.window.background_color = arcade.color.BLACK
        self.server_input.text = self.app_ctx.active_server_url

    def _set_status(self, message: str, color: arcade.Color) -> None:
        self.status_label.text = message
        self.status_label.text_color = color


class PauseMenuView(UIView):
    def __init__(self, app_ctx: AppContext, game_view: "GameView"):
        super().__init__()
        self.app_ctx = app_ctx
        self.game_view = game_view
        self._style = _button_style()

        anchor = UIAnchorLayout()
        self.add_widget(anchor)

        panel = UIBoxLayout(space_between=12)
        anchor.add(panel, anchor_x="center_x", anchor_y="center_y")

        panel.add(UILabel(text="Paused", font_size=28, text_color=arcade.color.WHITE))

        btn_resume = UIFlatButton(text="Resume", width=200, height=48, style=self._style)
        btn_menu = UIFlatButton(text="Return to Menu", width=200, height=48, style=self._style)
        panel.add(btn_resume)
        panel.add(btn_menu)

        @btn_resume.event("on_click")
        def _resume(_evt):
            self.window.show_view(self.game_view)

        @btn_menu.event("on_click")
        def _menu(_evt):
            self.window.show_view(MenuView(self.app_ctx))

    def on_show_view(self) -> None:
        super().on_show_view()
        self.window.background_color = arcade.color.DARK_SLATE_BLUE


class GameOverView(UIView):
    def __init__(self, app_ctx: AppContext):
        super().__init__()
        self.app_ctx = app_ctx
        self._style = _button_style()

        anchor = UIAnchorLayout()
        self.add_widget(anchor)

        panel = UIBoxLayout(space_between=12)
        anchor.add(panel, anchor_x="center_x", anchor_y="center_y")

        panel.add(UILabel(text="You Died", font_size=32, text_color=arcade.color.WHITE))
        btn_menu = UIFlatButton(text="Return to Menu", width=220, height=56, style=self._style)
        panel.add(btn_menu)

        @btn_menu.event("on_click")
        def _menu(_evt):
            self.window.show_view(MenuView(self.app_ctx))

    def on_show_view(self) -> None:
        super().on_show_view()
        self.window.background_color = arcade.color.DARK_RED


class GameView(UIView):
    def __init__(self, app_ctx: AppContext, mode: str):
        super().__init__()
        self.app_ctx = app_ctx
        self.mode = mode
        self._move_state = {"up": False, "down": False, "left": False, "right": False}
        self._frame_id = 0
        self.players: Dict[int, PlayerCircle] = {}
        self.projectiles: Dict[int, ProjectileCircle] = {}
        self.status_text = "Waiting for server..."
        self.last_snapshot_tick: Optional[int] = None
        self.debug_overlay = self.app_ctx.debug_overlay
        self._fps_samples = deque(maxlen=120)
        self._avg_fps: float = 0.0
        self._pending_snapshot: Optional[dict[str, Any]] = None
        self._snapshot_interval = 1
        self._frames_since_snapshot = 0
        self._last_snapshot_latency_ms: float = 0.0
        self._pending_fire_dir: Optional[tuple[float, float]] = None
        self.player_hp = PLAYER_DEFAULT_HP
        self.player_hp_map: Dict[int, int] = {}
        self._is_dead = False

    def on_show_view(self) -> None:
        super().on_show_view()
        self.window.background_color = arcade.color.BLACK
        if not self.app_ctx.net_client.connected:
            try:
                self.app_ctx.net_client.connect(self.app_ctx.active_server_url)
            except ConnectionError as exc:
                log.error("Connect failed: %s", exc)
        self.status_text = f"Connected to {self.app_ctx.active_server_url}"
        self._is_dead = False

    def on_hide_view(self) -> None:
        super().on_hide_view()
        self.players.clear()
        self.projectiles.clear()

    def on_draw(self) -> None:
        self.clear()
        for proj in self.projectiles.values():
            proj.draw()
        for entity in self.players.values():
            entity.draw()
        if not self.players:
            arcade.draw_text(
                "Waiting for server snapshot...",
                SCREEN_W / 2,
                SCREEN_H / 2,
                arcade.color.WHITE,
                18,
                anchor_x="center",
            )
        self._draw_overlay()

    def on_update(self, delta_time: float) -> None:
        super().on_update(delta_time)
        self._frame_id += 1
        fire_dir = self._consume_fire_dir()
        payload = pack_input(self._move_state, self._frame_id, fire_dir)
        self.app_ctx.net_client.send_input(payload)

        if delta_time > 0:
            fps = 1.0 / max(delta_time, 1e-6)
            self._fps_samples.append(fps)
            self._avg_fps = sum(self._fps_samples) / len(self._fps_samples)
            self._snapshot_interval = 2 if self._avg_fps < 55 else 1

        snapshot = self.app_ctx.net_client.consume_snapshot()
        if snapshot:
            self._pending_snapshot = snapshot

        if self._pending_snapshot:
            self._frames_since_snapshot += 1
            if self._frames_since_snapshot >= self._snapshot_interval:
                self._frames_since_snapshot = 0
                recv_ts = self._pending_snapshot.pop("_recv_ts", None)
                self._apply_snapshot(self._pending_snapshot)
                if recv_ts is not None:
                    self._last_snapshot_latency_ms = (time.perf_counter() - recv_ts) * 1000
                self._pending_snapshot = None

    def on_key_press(self, symbol: int, modifiers: int) -> None:
        super().on_key_press(symbol, modifiers)
        if symbol == arcade.key.W:
            self._move_state["up"] = True
        elif symbol == arcade.key.S:
            self._move_state["down"] = True
        elif symbol == arcade.key.A:
            self._move_state["left"] = True
        elif symbol == arcade.key.D:
            self._move_state["right"] = True
        elif symbol == arcade.key.ESCAPE:
            self.window.show_view(PauseMenuView(self.app_ctx, self))

    def on_key_release(self, symbol: int, modifiers: int) -> None:
        super().on_key_release(symbol, modifiers)
        if symbol == arcade.key.W:
            self._move_state["up"] = False
        elif symbol == arcade.key.S:
            self._move_state["down"] = False
        elif symbol == arcade.key.A:
            self._move_state["left"] = False
        elif symbol == arcade.key.D:
            self._move_state["right"] = False

    def on_mouse_press(self, x: float, y: float, button: int, modifiers: int) -> None:
        super().on_mouse_press(x, y, button, modifiers)
        if button == arcade.MOUSE_BUTTON_LEFT:
            direction = self._compute_fire_direction(x, y)
            if direction:
                self._pending_fire_dir = direction

    def _consume_fire_dir(self) -> Optional[tuple[float, float]]:
        if self._pending_fire_dir is None:
            return None
        direction = self._pending_fire_dir
        self._pending_fire_dir = None
        return direction

    def _compute_fire_direction(self, mouse_x: float, mouse_y: float) -> Optional[tuple[float, float]]:
        my_pid = self.app_ctx.net_client.player_id
        if my_pid is None:
            return None
        entity = self.players.get(my_pid)
        if not entity:
            return None
        dx = mouse_x - entity.x
        dy = mouse_y - entity.y
        length = math.hypot(dx, dy)
        if length == 0:
            return None
        return dx / length, dy / length

    def _apply_snapshot(self, snapshot: dict[str, Any]) -> None:
        if (tick := snapshot.get("tick")) is not None:
            self.last_snapshot_tick = tick
        self._apply_players(snapshot.get("entities", []))
        self._apply_projectiles(snapshot.get("projectiles", []))
        self._apply_player_hp(snapshot.get("players", []))
        self._handle_events(snapshot.get("events", []))
        self._update_status_text()

    def _apply_players(self, entities: list[dict[str, Any]]) -> None:
        seen: set[int] = set()
        for data in entities:
            pid = data.get("player_id")
            if pid is None:
                continue
            pid = int(pid)
            seen.add(pid)
            entity = self.players.get(pid)
            if not entity:
                radius = float(data.get("r", 8.0))
                color = arcade.color.AERO_BLUE
                if self.app_ctx.net_client.player_id and pid == self.app_ctx.net_client.player_id:
                    color = arcade.color.YELLOW
                entity = PlayerCircle(r=radius, x=0.0, y=0.0)
                entity.outline = color
                self.players[pid] = entity
            entity.x = float(data.get("x", entity.x))
            entity.y = float(data.get("y", entity.y))
            entity.vx = float(data.get("vx", entity.vx))
            entity.vy = float(data.get("vy", entity.vy))
        for pid in list(set(self.players.keys()) - seen):
            self.players.pop(pid, None)

    def _apply_projectiles(self, projectiles: list[dict[str, Any]]) -> None:
        seen: set[int] = set()
        for data in projectiles:
            proj_id = int(data.get("id"))
            seen.add(proj_id)
            proj = self.projectiles.get(proj_id)
            if not proj:
                radius = float(data.get("r", PROJECTILE_DEFAULT_RADIUS))
                owner_id = data.get("owner_id")
                color = arcade.color.YELLOW if owner_id == self.app_ctx.net_client.player_id else arcade.color.RED
                proj = ProjectileCircle(r=radius, x=0.0, y=0.0, color=color)
                self.projectiles[proj_id] = proj
            proj.x = float(data.get("x", proj.x))
            proj.y = float(data.get("y", proj.y))
        for proj_id in list(set(self.projectiles.keys()) - seen):
            self.projectiles.pop(proj_id, None)

    def _apply_player_hp(self, players: list[dict[str, Any]]) -> None:
        for entry in players:
            pid = int(entry.get("player_id"))
            hp = int(entry.get("hp", PLAYER_DEFAULT_HP))
            self.player_hp_map[pid] = hp
            entity = self.players.get(pid)
            if entity:
                entity.hp = hp
        my_pid = self.app_ctx.net_client.player_id
        if my_pid is not None:
            self.player_hp = self.player_hp_map.get(my_pid, self.player_hp)

    def _handle_events(self, events: list[dict[str, Any]]) -> None:
        if not events:
            return
        for event in events:
            if event.get("type") == "death" and event.get("player_id") == self.app_ctx.net_client.player_id:
                if not self._is_dead:
                    self._is_dead = True
                    self.player_hp = 0
                    self.status_text = "You died"
                    self.window.show_view(GameOverView(self.app_ctx))

    def _update_status_text(self) -> None:
        tick = self.last_snapshot_tick if self.last_snapshot_tick is not None else 0
        self.status_text = f"Tick {tick} | Players {len(self.players)}"

    def _draw_overlay(self) -> None:
        arcade.draw_text(
            self.status_text,
            20,
            SCREEN_H - 30,
            arcade.color.WHITE,
            14,
        )
        arcade.draw_text(
            f"HP: {self.player_hp}",
            20,
            SCREEN_H - 50,
            arcade.color.LIGHT_GREEN,
            14,
        )
        if not self.debug_overlay:
            return
        y = SCREEN_H - 80
        for line in self.overlay_lines():
            arcade.draw_text(line, 20, y, arcade.color.LIGHT_GREEN, 12)
            y -= 18

    def overlay_lines(self) -> list[str]:
        lines: list[str] = []
        if self._fps_samples:
            sorted_fps = sorted(self._fps_samples)
            n = len(sorted_fps)
            avg = self._avg_fps
            p95 = sorted_fps[max(0, int(n * 0.95) - 1)]
            lines.append(f"FPS avg {avg:.1f} p95 {p95:.1f}")
        lines.append(f"Snapshot latency {self._last_snapshot_latency_ms:.1f}ms interval x{self._snapshot_interval}")
        if self.last_snapshot_tick is not None:
            lines.append(f"Tick {self.last_snapshot_tick}")
        return lines


class GameWindow(arcade.Window):
    def __init__(self, app_ctx: AppContext):
        super().__init__(SCREEN_W, SCREEN_H, TITLE, resizable=False)
        self.app_ctx = app_ctx


def run_app(app_ctx: AppContext) -> None:
    if FONT_PATH.exists():
        arcade.load_font(str(FONT_PATH))
    window = GameWindow(app_ctx)
    window.show_view(MenuView(app_ctx))
    arcade.run()


def main() -> None:  # pragma: no cover - manual launch
    cfg = ClientConfig()
    net_client = SioNetClient()
    app_ctx = AppContext(config=cfg, net_client=net_client)
    run_app(app_ctx)


if __name__ == "__main__":  # pragma: no cover - manual launch
    main()
