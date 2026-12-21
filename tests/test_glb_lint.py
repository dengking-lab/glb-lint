"""Unit tests for glb-lint binary parsing, auditing, deduplication, atomic writes, and MCP."""

import tempfile
import unittest
from pathlib import Path

from glb_lint.core import (
    GLBDocument,
    GLBError,
    atomic_write_bytes,
    audit_glb,
    build_glb_bytes,
    dedupe_materials,
    parse_glb_bytes,
)
from glb_lint.mcp_server import handle_message


def make_sample_glb() -> bytes:
    gltf = {
        "asset": {"version": "2.0"},
        "nodes": [{"mesh": 0}],
        "materials": [
            {"name": "Wall_A", "pbrMetallicRoughness": {"baseColorFactor": [0.8, 0.8, 0.8, 1.0], "metallicFactor": 0.0}},
            {"name": "Wall_B", "pbrMetallicRoughness": {"baseColorFactor": [0.8, 0.8, 0.8, 1.0], "metallicFactor": 0.0}},
            {"name": "Unused_Metal", "pbrMetallicRoughness": {"baseColorFactor": [0.2, 0.2, 0.2, 1.0], "metallicFactor": 1.0}},
        ],
        "meshes": [
            {
                "name": "Room",
                "primitives": [
                    {"attributes": {"POSITION": 0}, "material": 0, "mode": 4},
                    {"attributes": {"POSITION": 1}, "material": 1, "mode": 4},
                ],
            }
        ],
    }
    return build_glb_bytes(GLBDocument(gltf=gltf, bin_chunk=b"\x00\x01\x02\x03"))


class GLBLintTests(unittest.TestCase):
    def test_parse_audit_and_dedupe_roundtrip(self) -> None:
        raw = make_sample_glb()
        doc = parse_glb_bytes(raw)
        rep = audit_glb(doc, path="sample.glb")
        self.assertEqual(rep.material_count, 3)
        self.assertEqual(rep.unique_material_count, 2)
        self.assertEqual(rep.duplicate_material_groups, [[0, 1]])
        self.assertEqual(rep.mergeable_primitives_count, 1)
        self.assertEqual(rep.unused_material_indices, [2])

        opt_doc, removed = dedupe_materials(doc)
        self.assertEqual(removed, 1)
        out_bytes = build_glb_bytes(opt_doc)
        self.assertLess(len(out_bytes), len(raw))
        rep2 = audit_glb(parse_glb_bytes(out_bytes), path="clean.glb")
        self.assertEqual(rep2.material_count, 2)
        self.assertEqual(rep2.duplicate_material_groups, [])

    def test_atomic_write_accepts_tmp_suffix(self) -> None:
        raw = make_sample_glb()
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "scene.glb.tmp"
            atomic_write_bytes(dest, raw)
            self.assertEqual(dest.read_bytes(), raw)

    def test_rejects_invalid_magic(self) -> None:
        with self.assertRaises(GLBError):
            parse_glb_bytes(b"NOT_A_GLB_FILE_12345")

    def test_mcp_protocol(self) -> None:
        init = handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        assert init is not None
        self.assertEqual(init["result"]["serverInfo"]["name"], "glb-lint")
        self.assertIsNone(handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        tools = handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        assert tools is not None
        self.assertEqual(len(tools["result"]["tools"]), 2)


if __name__ == "__main__":
    unittest.main()
