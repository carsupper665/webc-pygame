from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field

from client.src.logger import LoggerConfig, get_logger
from server.game.world import World
from server.game.systems.movement import tick_world


log = get_logger(LoggerConfig(name="server", level="INFO"))


@dataclass
class GameLoop:
    world: World
    target_hz: float = 60.0

    def __post_init__(self) -> None:
        self._running = False
        self._task: asyncio.Task | None = None
        self._tick: int = 0
        self._samples: list[float] = []
        self._last_log = time.perf_counter()

    @property
    def tick(self) -> int:
        return self._tick

    async def _run(self) -> None:
        self._running = True
        dt = 1.0 / self.target_hz
        next_t = time.perf_counter()
        log.info("GameLoop started (%.2f Hz)", self.target_hz)
        try:
            while self._running:
                # apply inputs → physics
                now = time.perf_counter()
                self.world.handle_fire_requests(now)
                self.world.apply_inputs()
                start = time.perf_counter()
                tick_world(self.world, dt)
                self.world.step_projectiles(dt)
                elapsed = time.perf_counter() - start
                self._samples.append(elapsed)
                if len(self._samples) > 600:
                    self._samples.pop(0)
                self._tick += 1
                self._maybe_log_metrics()

                # sleep to next frame
                next_t += dt
                now = time.perf_counter()
                delay = max(0.0, next_t - now)
                await asyncio.sleep(delay)
        finally:
            log.info("GameLoop stopped at tick=%s", self._tick)

    def start(self) -> None:
        if self._task and not self._task.done():
            return
        loop = asyncio.get_running_loop()
        self._task = loop.create_task(self._run())

    async def stop(self) -> None:
        self._running = False
        if self._task:
            await asyncio.wait([self._task])

    def _maybe_log_metrics(self) -> None:
        now = time.perf_counter()
        if now - self._last_log < 5.0:
            return
        self._last_log = now
        if not self._samples:
            return
        sorted_samples = sorted(self._samples)
        n = len(sorted_samples)
        avg = sum(sorted_samples) / n
        p95 = sorted_samples[int(n * 0.95) - 1]
        p99 = sorted_samples[int(n * 0.99) - 1]
        log.info(
            "tick metrics avg=%.4fms p95=%.4fms p99=%.4fms bodies=%s",
            avg * 1000,
            p95 * 1000,
            p99 * 1000,
            len(self.world.bodies),
        )
