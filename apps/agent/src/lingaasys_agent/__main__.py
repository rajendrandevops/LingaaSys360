from __future__ import annotations

import argparse
import platform
import sys
from pathlib import Path

from .config import DEFAULT_HEARTBEAT_INTERVAL_SECONDS, DEFAULT_SERVER_URL, AgentConfig
from .runtime import enroll_console, run_console


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="LingaaSys360 Agent v0.1 console mode")
    parser.add_argument(
        "--server-url", default=DEFAULT_SERVER_URL, help="LingaaSys360 API base URL"
    )
    parser.add_argument(
        "--development-loopback-http",
        action="store_true",
        help="Explicitly permit HTTP only on an exact loopback host for a local lab.",
    )
    parser.add_argument(
        "--state-dir", type=Path, default=None, help="Override local state directory"
    )
    parser.add_argument(
        "--heartbeat-interval",
        type=int,
        default=DEFAULT_HEARTBEAT_INTERVAL_SECONDS,
        help="Heartbeat interval in seconds. Default is 60.",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)
    enroll = subcommands.add_parser(
        "enroll", help="Enroll this endpoint with a one-time token"
    )
    enroll.add_argument(
        "--token",
        help="Development/automation only. Prefer prompt/stdin because command lines may expose tokens.",
    )
    run = subcommands.add_parser("run", help="Run the heartbeat loop")
    run.add_argument("--once", action="store_true", help="Send one heartbeat and exit")
    service = subcommands.add_parser("service", help="Manage the Windows Service")
    service.add_argument(
        "action",
        choices=["install", "start", "stop", "status", "remove", "run"],
        help="Windows service action",
    )
    return parser


def config_from_args(args: argparse.Namespace) -> AgentConfig:
    kwargs = {
        "server_url": args.server_url,
        "heartbeat_interval_seconds": args.heartbeat_interval,
        "allow_loopback_http": args.development_loopback_http,
    }
    if args.state_dir is not None:
        kwargs["state_dir"] = args.state_dir
    return AgentConfig(**kwargs)


def main(argv: list[str] | None = None) -> int:
    if (
        argv is None
        and len(sys.argv) == 1
        and getattr(sys, "frozen", False)
        and platform.system() == "Windows"
    ):
        import servicemanager  # type: ignore[import-not-found]

        from .windows.win32_service import LingaaSys360AgentService

        servicemanager.Initialize()
        servicemanager.PrepareToHostSingle(LingaaSys360AgentService)
        servicemanager.StartServiceCtrlDispatcher()
        return 0
    parser = build_parser()
    args = parser.parse_args(argv)
    config = config_from_args(args)
    if args.command == "enroll":
        return enroll_console(config=config, token=args.token)
    if args.command == "run":
        return run_console(config=config, once=args.once)
    if args.command == "service":
        from .windows.service import service_main

        try:
            return service_main([args.action])
        except RuntimeError as exc:
            print(str(exc))
            return 2
    parser.error("Unknown command")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
