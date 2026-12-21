"""Module entrypoint for `python3 -m glb_lint`."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
