"""Module entrypoint for `python -m hullguard`."""

from __future__ import annotations

from hullguard.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
