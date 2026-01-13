"""Simple Socket.IO stress test that spawns multiple virtual clients.

Usage:
    python scripts/stress_clients.py --server-url http://127.0.0.1:8765 --bots 100 --duration 30

Each bot connects to the authoritative server, joins the game, and sends
randomized movement inputs at a fixed interval. The script reports aggregate
stats (successful joins, errors, packets sent) after the duration ends.
"""

from __future__ import annotations

import argparse
import asyncio
import random
import signal
import time
from dataclasses import dataclass
from typing import Optional

import socketio


def _normalized_vector() -> tuple[float, float]:
    ax = random.uniform(-1.0, 1.0)
    ay = random.uniform(-1.0, 1.0)
    length = (ax * ax + ay * ay) ** 0.5
    if length == 0:
        return 0.0, 0.0
    return ax / length, ay / length


@dataclass
class BotStats:
    sent: int = 0
    errors: int = 0
    frames: int = 0
    connected: bool = False


class BotClient:
    def __init__(self, idx: int, url: str, interval: float) -> None:
        self.idx = idx
        self.url = url
        self.interval = interval
        self.sio = socketio.AsyncClient(logger=False, engineio_logger=False)
        self.player_id: Optional[int] = None
        self.connected = False
        self._task: Optional[asyncio.Task] = None
        self._running = False
        self.stats = BotStats()

    async def start(self) -> None:
        try:
            await self.sio.connect(self.url, transports=["websocket"])
            resp = await self.sio.call("join_game", {}, timeout=5.0)
            pid = resp.get("player_id")
            if pid is None:
                raise RuntimeError(f"join_game rejected: {resp}")
            self.player_id = int(pid)
            self.connected = True
            self.stats.connected = True
            self._running = True
            self._task = asyncio.create_task(self._loop())
            print(f"[bot {self.idx:03d}] joined as {self.player_id}")
        except Exception as exc:  # noqa: BLE001
            self.stats.errors += 1
            print(f"[bot {self.idx:03d}] failed to start: {exc}")

    async def _loop(self) -> None:
        frame_id = 0
        try:
            while self._running:
                frame_id += 1
                ax, ay = _normalized_vector()
                fire = random.random() < 0.1
                fire_ax, fire_ay = _normalized_vector() if fire else (0.0, 0.0)
                payload = {
                    "player_id": self.player_id,
                    "frame_id": frame_id,
                    "ax": ax,
                    "ay": ay,
                    "btn": 0,
                    "fire": fire,
                    "aim_x": fire_ax,
                    "aim_y": fire_ay,
                }
                try:
                    await self.sio.emit("player_input", payload)
                    self.stats.sent += 1
                except Exception as exc:  # noqa: BLE001
                    self.stats.errors += 1
                    print(f"[bot {self.idx:03d}] emit error: {exc}")
                self.stats.frames += 1
                await asyncio.sleep(self.interval)
        finally:
            await self._safe_disconnect()

    async def stop(self) -> None:
        self._running = False
        if self._task:
            await self._task
        else:
            await self._safe_disconnect()

    async def _safe_disconnect(self) -> None:
        if self.connected:
            try:
                await self.sio.disconnect()
            except Exception:
                pass
        self.connected = False


async def run_stress(url: str, bots: int, duration: float, interval: float) -> None:
    clients = [BotClient(i, url, interval) for i in range(bots)]

    await asyncio.gather(*(bot.start() for bot in clients))
    print(f"Started {bots} bots; running for {duration} seconds...")

    stop_event = asyncio.Event()

    def _signal_handler(*_: object) -> None:
        stop_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _signal_handler)
        except NotImplementedError:
            # Windows event loop不支援 add_signal_handler，退回至 signal.signal
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(_signal_handler))

    try:
        await asyncio.wait_for(stop_event.wait(), timeout=duration)
    except asyncio.TimeoutError:
        pass
    finally:
        await asyncio.gather(*(bot.stop() for bot in clients))

    total_sent = sum(bot.stats.sent for bot in clients)
    total_errors = sum(bot.stats.errors for bot in clients)
    connected = sum(1 for bot in clients if bot.stats.connected)
    print("=== Stress Report ===")
    print(f"Bots connected: {connected}/{bots}")
    print(f"Input packets sent: {total_sent}")
    print(f"Errors: {total_errors}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Socket.IO stress tester")
    parser.add_argument("--server-url", default="http://127.0.0.1:8765", help="Server base URL")
    parser.add_argument("--bots", type=int, default=100, help="Number of virtual clients")
    parser.add_argument("--duration", type=float, default=30.0, help="Test duration in seconds")
    parser.add_argument(
        "--interval",
        type=float,
        default=0.05,
        help="Seconds between input packets (per bot)",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    asyncio.run(run_stress(args.server_url, args.bots, args.duration, args.interval))


if __name__ == "__main__":
    main()
