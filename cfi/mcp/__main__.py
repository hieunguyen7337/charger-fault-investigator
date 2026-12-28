from __future__ import annotations

import argparse
from pathlib import Path

from cfi.mcp.server import build_server


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="cfi.mcp", description="Serve one case database over stdio.")
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path, help="where the one diagnosis is written")
    args = parser.parse_args(argv)
    build_server(args.db, args.out).run("stdio")


if __name__ == "__main__":
    main()
