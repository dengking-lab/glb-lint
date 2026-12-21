"""CLI for glb-lint."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .core import GLBError, atomic_write_bytes, audit_glb, build_glb_bytes, dedupe_materials, parse_glb_bytes
from .mcp_server import serve_stdio


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="glb-lint", description="Zero-dependency GLB 2.0 inspector and material deduplicator.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    insp = sub.add_parser("inspect", help="Inspect a GLB 2.0 file and report material/primitive/size findings.")
    insp.add_argument("file", help="Path to .glb file.")
    insp.add_argument("--max-bytes", type=int, default=10 * 1024 * 1024)
    insp.add_argument("--fail-on-warn", action="store_true", help="Exit 2 if any optimization warning is reported.")

    ded = sub.add_parser("dedupe", help="Deduplicate identical materials and write output atomically.")
    ded.add_argument("file", help="Input .glb file.")
    ded.add_argument("-o", "--output", required=True, help="Output path (any extension including .tmp supported).")

    sub.add_parser("mcp", help="Run stdio MCP server.")
    args = parser.parse_args(argv)

    try:
        if args.command == "mcp":
            return serve_stdio()
        if args.command == "inspect":
            p = Path(args.file)
            doc = parse_glb_bytes(p.read_bytes())
            rep = audit_glb(doc, path=str(p), max_bytes=args.max_bytes)
            sys.stdout.write(json.dumps(rep.to_dict(), indent=2) + "\n")
            return 2 if (args.fail_on_warn and rep.warnings) else 0
        if args.command == "dedupe":
            raw = Path(args.file).read_bytes()
            doc = parse_glb_bytes(raw)
            opt_doc, removed = dedupe_materials(doc)
            out_bytes = build_glb_bytes(opt_doc) if removed > 0 else raw
            atomic_write_bytes(args.output, out_bytes)
            sys.stdout.write(
                json.dumps(
                    {
                        "removed_materials": removed,
                        "bytes_before": len(raw),
                        "bytes_after": len(out_bytes),
                        "saved_bytes": len(raw) - len(out_bytes),
                        "output": args.output,
                    },
                    indent=2,
                )
                + "\n"
            )
            return 0
    except (OSError, ValueError, GLBError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0
