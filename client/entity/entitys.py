
from dataclasses import dataclass
from typing import Optional
import math, random
import arcade
from arcade.gui import UIAnchorLayout, UIBoxLayout, UIFlatButton, UILabel, UIView
from src.constants import SCREEN_H, SCREEN_W, TITLE
from arcade.types import Color

@dataclass
class PlayerCircle:
    r: float
    x: float
    y: float
    vx: float = 0.0
    vy: float = 0.0
    damping: float = 3.8
    ax: float = 0.0
    ay: float = 0.0
    max_speed: float = 500.0
    entity_type = "player"
    hp: int = 3
    outline: set | Color = arcade.color.AERO_BLUE
    width: float = 2

    def draw(self):
        arcade.draw_circle_outline(self.x, self.y, self.r, self.outline, self.width)

    def move_toward(self, tx: float, ty: float, accel: float):
        self.ax = tx * accel
        self.ay = ty * accel

    def step(self, dt: float):
        # 半隱式 Euler：速度先積分再位移。多數遊戲物理選它。
        self.vx += self.ax * dt
        self.vy += self.ay * dt

        # 幀率無關阻尼：v *= exp(-k*dt) 讓未施力時自然停下。
        if self.damping > 0.0:
            f = math.exp(-self.damping * dt)
            self.vx *= f; self.vy *= f

        # 限速（向量夾限）
        sp = _len(self.vx, self.vy)
        if sp > self.max_speed:
            s = self.max_speed / sp
            self.vx *= s; self.vy *= s

        # 位置積分
        self.x += self.vx * dt
        self.y += self.vy * dt

    def clamp(self, W, H):
        # 牆反彈
        if self.x < self.r: self.x = self.r; self.vx *= -1
        if self.x > W - self.r: self.x = W - self.r; self.vx *= -1
        if self.y < self.r: self.y = self.r; self.vy *= -1
        if self.y > H - self.r: self.y = H - self.r; self.vy *= -1

def _len(x, y): return math.hypot(x, y)

def _separate(a: PlayerCircle, b: PlayerCircle):
    # 位置推離，防止重疊
    dx, dy = b.x - a.x, b.y - a.y
    d2 = dx*dx + dy*dy
    if d2 == 0: dx, dy, d2 = 1e-6, 0.0, 1e-12
    dist = math.sqrt(d2)
    overlap = (a.r + b.r) - dist
    if overlap <= 0: return None
    nx, ny = dx/dist, dy/dist
    a.x -= nx * overlap * 0.5; a.y -= ny * overlap * 0.5
    b.x += nx * overlap * 0.5; b.y += ny * overlap * 0.5
    return nx, ny

def player_entity_push(a: PlayerCircle, b: PlayerCircle):
    # 只推離，不調速（同隊擠開手感穩）
    _separate(a, b)

def player_entity_bounce(a: PlayerCircle, b: PlayerCircle, e: float = 0.6):
    n = _separate(a, b)
    if not n: return
    nx, ny = n
    va_n = a.vx*nx + a.vy*ny
    vb_n = b.vx*nx + b.vy*ny
    va_t_x = a.vx - va_n*nx; va_t_y = a.vy - va_n*ny
    vb_t_x = b.vx - vb_n*nx; vb_t_y = b.vy - vb_n*ny
    a.vx = va_t_x + vb_n*nx*e
    a.vy = va_t_y + vb_n*ny*e
    b.vx = vb_t_x + va_n*nx*e
    b.vy = vb_t_y + va_n*ny*e


@dataclass
class ProjectileCircle:
    r: float
    x: float
    y: float
    color: Color = arcade.color.WHITE
    width: float = 0

    def draw(self) -> None:
        if self.width <= 0:
            arcade.draw_circle_filled(self.x, self.y, self.r, self.color)
        else:
            arcade.draw_circle_outline(self.x, self.y, self.r, self.color, self.width)
