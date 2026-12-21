"""Zero-dependency stdio MCP server for glb-lint."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .core import GLBError, atomic_write_bytes, audit_glb, build_glb_bytes, dedupe_materials, parse_glb_bytes

PROTOCOL_VERSION = "2024-11-05"

TOOLS: list[dict[str, Any]] = [
    {
        "name": "inspect_glb",
        "description": "Parse and audit a binary GLB 2.0 file for duplicate materials, mergeable primitives, unused materials, and byte budget.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to .glb file."},
                "max_bytes": {"type": "integer", "minimum": 1024, "default": 10485760},
            },
            "required": ["path"],
        },
    },
    {
        "name": "dedupe_glb_materials",
        "description": "Deduplicate identical materials in a GLB 2.0 file and write atomically to output path (safe even with .tmp suffixes).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_path": {"type": "string"},
                "output_path": {"type": "string"},
            },
            "required": ["input_path", "output_path"],
        },
    },
]


def _text_res(text: str, *, is_error: bool = False) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def handle_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    mid = msg.get("id")
    method = msg.get("method")
    params = msg.get("params") or {}
    if mid is None:
        return None
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": params.get("protocolVersion") or PROTOCOL_VERSION, "capabilities": {"tools": {}}, "serverInfo": {"name": "glb-lint", "version": __version__}}}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        name = str(params.get("name") or "")
        args = params.get("arguments") or {}
        try:
            if name == "inspect_glb":
                p = Path(str(args["path"]))
                doc = parse_glb_bytes(p.read_bytes())
                rep = audit_glb(doc, path=str(p), max_bytes=int(args.get("max_bytes", 10485760)))
                return {"jsonrpc": "2.0", "id": mid, "result": _text_res(json.dumps(rep.to_dict(), indent=2))}
            if name == "dedupe_glb_materials":
                inp = Path(str(args["input_path"]))
                outp = Path(str(args["output_path"]))
                raw = inp.read_bytes()
                doc = parse_glb_bytes(raw)
                opt_doc, removed = dedupe_materials(doc)
                out_bytes = build_glb_bytes(opt_doc) if removed > 0 else raw
                atomic_write_bytes(outp, out_bytes)
                return {"jsonrpc": "2.0", "id": mid, "result": _text_res(json.dumps({"removed_materials": removed, "bytes_before": len(raw), "bytes_after": len(out_bytes), "output_path": str(outp)}, indent=2))}
            return {"jsonrpc": "2.0", "id": mid, "result": _text_res(f"Unknown tool: {name}", is_error=True)}
        except (OSError, KeyError, ValueError, GLBError) as exc:
            return {"jsonrpc": "2.0", "id": mid, "result": _text_res(str(exc), is_error=True)}
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Method not found: {method}"}}


def serve_stdio() -> int:
    for line in sys.stdin:
        s = line.strip()
        if not s:
            continue
        try:
            msg = json.loads(s)
        except json.JSONDecodeError as exc:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}) + "\n")
            sys.stdout.flush()
            continue
        if isinstance(msg, dict):
            resp = handle_message(msg)
            if resp is not None:
                sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
                sys.stdout.flush()
    return 0
