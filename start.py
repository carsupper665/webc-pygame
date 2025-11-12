"""Launcher that starts both local server thread and Arcade client."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

from client.src.logger import LoggerConfig, get_logger

ROOT = Path(__file__).resolve().parent
CLIENT_DIR = ROOT / "client"
if str(CLIENT_DIR) not in sys.path:
    sys.path.insert(0, str(CLIENT_DIR))

from client.main import run_app  # noqa: E402  pylint: disable=wrong-import-position
from client.net.sio_client import SioNetClient  # noqa: E402
from client.src.config import AppContext, ClientConfig  # noqa: E402
from server.app import app as server_app  # noqa: E402
from server.run_thread import ServerThread  # noqa: E402

launcher_log = get_logger(LoggerConfig(name="launcher", level="INFO"))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Start Arcade client with optional local server")
    parser.add_argument("--server-url", help="Connect to external server and skip local one")
    parser.add_argument("--no-local-server", action="store_true", help="Disable local server thread")
    parser.add_argument("--host", default=None, help="Local server host override")
    parser.add_argument("--port", type=int, default=None, help="Local server port override")
    parser.add_argument("--log-level", default="info", help="Server log level")
    parser.add_argument("--timeout", type=float, default=3.0, help="Readiness timeout seconds")
    return parser.parse_args()


def configure(args: argparse.Namespace) -> ClientConfig:
    cfg = ClientConfig()
    cfg.apply_env_overrides()
    if args.host:
        cfg.server_host = args.host
    if args.port:
        cfg.server_port = args.port
    if args.server_url:
        cfg.external_server_url = args.server_url
        cfg.run_local_server = False
    elif args.no_local_server:
        cfg.run_local_server = False
    cfg.log_level = args.log_level
    return cfg


def maybe_start_server(cfg: ClientConfig, timeout: float) -> ServerThread | None:
    if not cfg.run_local_server:
        launcher_log.info("Local server disabled; will connect to %s", cfg.resolved_server_url())
        return None

    server_thread = ServerThread(
        app=server_app,
        host=cfg.server_host,
        port=cfg.server_port,
        log_level=cfg.log_level,
    )
    launcher_log.info("Starting local server at %s", server_thread.base_url)
    server_thread.start()
    if not server_thread.wait_ready(timeout=timeout):
        launcher_log.warning("Local server not ready within %.1fs", timeout)
    return server_thread


def main() -> None:
    if os.name == "nt":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    args = parse_args()
    cfg = configure(args)
    net_client = SioNetClient()
    app_ctx = AppContext(config=cfg, net_client=net_client)

    server_thread = None
    try:
        server_thread = maybe_start_server(cfg, timeout=args.timeout)
        launcher_log.info("Launching Arcade client (server url=%s)", app_ctx.active_server_url)
        run_app(app_ctx)
    except KeyboardInterrupt:  # pragma: no cover - manual stop
        launcher_log.info("Interrupted by user")
    finally:
        if server_thread:
            server_thread.stop()
        net_client.close()


if __name__ == "__main__":  # pragma: no cover - script entry
    main()
