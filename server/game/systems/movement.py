from __future__ import annotations

import math
from typing import List

from server.game.world import Body, World


def _len(x: float, y: float) -> float:
    return math.hypot(x, y)


def step_body(b: Body, dt: float) -> None:
    # semi-implicit Euler
    b.vx += b.ax * dt
    b.vy += b.ay * dt

    # damping (frame-rate independent)
    if b.damping > 0.0:
        f = math.exp(-b.damping * dt)
        b.vx *= f
        b.vy *= f

    # clamp speed
    sp = _len(b.vx, b.vy)
    if sp > b.max_speed:
        s = b.max_speed / max(sp, 1e-6)
        b.vx *= s
        b.vy *= s

    # integrate position
    b.x += b.vx * dt
    b.y += b.vy * dt


def clamp_body(b: Body, W: float, H: float) -> None:
    if b.x < b.r:
        b.x = b.r
        b.vx *= -1
    if b.x > W - b.r:
        b.x = W - b.r
        b.vx *= -1
    if b.y < b.r:
        b.y = b.r
        b.vy *= -1
    if b.y > H - b.r:
        b.y = H - b.r
        b.vy *= -1


def _separate(a: Body, b: Body) -> tuple[float, float] | None:
    dx, dy = b.x - a.x, b.y - a.y
    d2 = dx * dx + dy * dy
    if d2 == 0.0:
        dx, dy, d2 = 1e-6, 0.0, 1e-12
    dist = math.sqrt(d2)
    overlap = (a.r + b.r) - dist
    if overlap <= 0:
        return None
    nx, ny = dx / dist, dy / dist
    a.x -= nx * overlap * 0.5
    a.y -= ny * overlap * 0.5
    b.x += nx * overlap * 0.5
    b.y += ny * overlap * 0.5
    return nx, ny


def bounce(a: Body, b: Body, e: float = 0.6) -> None:
    n = _separate(a, b)
    if not n:
        return
    nx, ny = n
    va_n = a.vx * nx + a.vy * ny
    vb_n = b.vx * nx + b.vy * ny
    va_t_x = a.vx - va_n * nx
    va_t_y = a.vy - va_n * ny
    vb_t_x = b.vx - vb_n * nx
    vb_t_y = b.vy - vb_n * ny
    a.vx = va_t_x + vb_n * nx * e
    a.vy = va_t_y + vb_n * ny * e
    b.vx = vb_t_x + va_n * nx * e
    b.vy = vb_t_y + va_n * ny * e


def tick_world(world: World, dt: float) -> None:
    # apply body integration
    for b in world.bodies.values():
        step_body(b, dt)
        clamp_body(b, world.width, world.height)
        world._update_grid_cell(b.id)

    for a_id, b_id in world.nearby_pairs():
        a = world.bodies.get(a_id)
        b = world.bodies.get(b_id)
        if not a or not b:
            continue
        dx = b.x - a.x
        dy = b.y - a.y
        if dx * dx + dy * dy > (a.r + b.r) * (a.r + b.r):
            continue
        bounce(a, b)
