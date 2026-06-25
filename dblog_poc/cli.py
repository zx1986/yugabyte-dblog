from __future__ import annotations

import argparse


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m dblog_poc")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("init", help="recreate demo source and sink databases")

    run_demo = subparsers.add_parser("run-demo", help="run the DBLog demo")
    run_demo.add_argument("--chunk-size", type=int, default=2)

    subparsers.add_parser("show", help="show source and sink rows")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "init":
        print("init command is not implemented yet")
        return 1
    if args.command == "run-demo":
        print("run-demo command is not implemented yet")
        return 1
    if args.command == "show":
        print("show command is not implemented yet")
        return 1

    parser.error(f"unknown command: {args.command}")
    return 2
