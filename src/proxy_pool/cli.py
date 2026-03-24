from __future__ import annotations

import argparse
from typing import Sequence

from .config import load_settings
from .runtime import build_scheduler, build_service, build_worker
from .web.app import create_app


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="proxy-pool")
    subparsers = parser.add_subparsers(dest="command", required=True)

    api_parser = subparsers.add_parser("api", help="run the FastAPI server")
    api_parser.add_argument("--host", default=None)
    api_parser.add_argument("--port", type=int, default=None)

    worker_parser = subparsers.add_parser("worker", help="run the proxy pool worker")
    worker_parser.add_argument("--once", action="store_true", help="run a single worker cycle")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = load_settings()

    if args.command == "api":
        from uvicorn import run

        app = create_app(build_service(settings))
        run(app, host=args.host or settings.api_host, port=args.port or settings.api_port)
        return 0

    if args.command == "worker":
        scheduler = build_scheduler(settings)
        if args.once:
            scheduler.worker.run_once()
            return 0

        scheduler.run_forever()
        return 0

    raise ValueError(f"unknown command: {args.command}")


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

