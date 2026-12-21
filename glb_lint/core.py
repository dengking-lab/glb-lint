"""Real binary glTF 2.0 (GLB) parser, auditor, and material deduplicator."""

from __future__ import annotations

import hashlib
import json
import os
import struct
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

GLB_MAGIC = 0x46546C67  # b'glTF'
GLB_VERSION = 2
CHUNK_JSON = 0x4E4F534A  # b'JSON'
CHUNK_BIN = 0x004E4942   # b'BIN\x00'


class GLBError(ValueError):
    """Raised when a file is not a valid GLB 2.0 container."""


@dataclass
class GLBDocument:
    gltf: dict[str, Any]
    bin_chunk: bytes = b""
    extra_chunks: list[tuple[int, bytes]] = field(default_factory=list)
    total_bytes: int = 0


def parse_glb_bytes(data: bytes) -> GLBDocument:
    """Parse a binary GLB 2.0 buffer according to the glTF 2.0 specification."""
    if len(data) < 12:
        raise GLBError(f"File too short to be a GLB header ({len(data)} bytes < 12).")
    magic, version, length = struct.unpack_from("<III", data, 0)
    if magic != GLB_MAGIC:
        raise GLBError(f"Invalid GLB magic header: 0x{magic:08x} (expected 0x{GLB_MAGIC:08x} 'glTF').")
    if version != GLB_VERSION:
        raise GLBError(f"Unsupported GLB version: {version} (expected 2).")
    if length != len(data):
        raise GLBError(f"GLB header length mismatch: header declares {length} bytes, file has {len(data)} bytes.")

    offset = 12
    gltf: dict[str, Any] | None = None
    bin_chunk = b""
    extra_chunks: list[tuple[int, bytes]] = []

    while offset < len(data):
        if offset + 8 > len(data):
            raise GLBError(f"Truncated chunk header at byte offset {offset}.")
        chunk_len, chunk_type = struct.unpack_from("<II", data, offset)
        offset += 8
        if offset + chunk_len > len(data):
            raise GLBError(f"Chunk at offset {offset - 8} exceeds file boundary.")
        payload = data[offset : offset + chunk_len]
        offset += chunk_len

        if chunk_type == CHUNK_JSON:
            if gltf is not None:
                raise GLBError("Multiple JSON chunks found in GLB container.")
            try:
                gltf = json.loads(payload.decode("utf-8").rstrip(" \x00"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise GLBError(f"Invalid JSON chunk: {exc}") from exc
        elif chunk_type == CHUNK_BIN:
            if bin_chunk:
                extra_chunks.append((chunk_type, payload))
            else:
                bin_chunk = payload
        else:
            extra_chunks.append((chunk_type, payload))

    if gltf is None or not isinstance(gltf, dict):
        raise GLBError("GLB container is missing a valid JSON chunk.")

    return GLBDocument(gltf=gltf, bin_chunk=bin_chunk, extra_chunks=extra_chunks, total_bytes=len(data))


def build_glb_bytes(doc: GLBDocument) -> bytes:
    """Serialize a GLBDocument back to valid 4-byte-aligned GLB 2.0 bytes."""
    json_raw = json.dumps(doc.gltf, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    pad_json = (4 - (len(json_raw) % 4)) % 4
    json_padded = json_raw + (b" " * pad_json)

    chunks = [struct.pack("<II", len(json_padded), CHUNK_JSON), json_padded]
    if doc.bin_chunk:
        pad_bin = (4 - (len(doc.bin_chunk) % 4)) % 4
        bin_padded = doc.bin_chunk + (b"\x00" * pad_bin)
        chunks.extend([struct.pack("<II", len(bin_padded), CHUNK_BIN), bin_padded])
    for ctype, payload in doc.extra_chunks:
        pad = (4 - (len(payload) % 4)) % 4
        padded = payload + (b"\x00" * pad)
        chunks.extend([struct.pack("<II", len(padded), ctype), padded])

    body = b"".join(chunks)
    header = struct.pack("<III", GLB_MAGIC, GLB_VERSION, 12 + len(body))
    return header + body


def _material_signature(material: dict[str, Any]) -> str:
    """Canonical hash of a material ignoring its display `name`."""
    normalized = {k: v for k, v in material.items() if k != "name"}
    encoded = json.dumps(normalized, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def find_duplicate_materials(gltf: dict[str, Any]) -> tuple[dict[int, int], list[list[int]]]:
    """Return (remap_index_map, duplicate_groups) for identical materials."""
    materials = gltf.get("materials") or []
    sig_to_first: dict[str, int] = {}
    remap: dict[int, int] = {}
    groups: dict[int, list[int]] = {}

    for idx, mat in enumerate(materials):
        if not isinstance(mat, dict):
            remap[idx] = idx
            continue
        sig = _material_signature(mat)
        if sig not in sig_to_first:
            sig_to_first[sig] = idx
            remap[idx] = idx
        else:
            canon = sig_to_first[sig]
            remap[idx] = canon
            groups.setdefault(canon, [canon]).append(idx)

    return remap, list(groups.values())


@dataclass
class GLBAudit:
    path: str
    total_bytes: int
    bin_bytes: int
    node_count: int
    mesh_count: int
    primitive_count: int
    material_count: int
    unique_material_count: int
    duplicate_material_groups: list[list[int]]
    mergeable_primitives_count: int
    unused_material_indices: list[int]
    texture_count: int
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def audit_glb(doc: GLBDocument, *, path: str = "<bytes>", max_bytes: int = 10 * 1024 * 1024) -> GLBAudit:
    """Audit material duplication, mergeable primitives, draw calls, and unused resources."""
    gltf = doc.gltf
    meshes = gltf.get("meshes") or []
    materials = gltf.get("materials") or []
    remap, dup_groups = find_duplicate_materials(gltf)

    prim_count = 0
    used_materials: set[int] = set()
    mergeable = 0

    for mesh in meshes:
        prims = mesh.get("primitives") or []
        prim_count += len(prims)
        canon_mat_counts: dict[tuple[Any, Any], int] = {}
        for prim in prims:
            if not isinstance(prim, dict):
                continue
            mat_idx = prim.get("material")
            canon_idx = None
            if isinstance(mat_idx, int) and 0 <= mat_idx < len(materials):
                used_materials.add(mat_idx)
                canon_idx = remap.get(mat_idx, mat_idx)
            mode = prim.get("mode", 4)
            key = (canon_idx, mode)
            canon_mat_counts[key] = canon_mat_counts.get(key, 0) + 1
        for cnt in canon_mat_counts.values():
            if cnt > 1:
                mergeable += cnt - 1

    unused_mats = [i for i in range(len(materials)) if i not in used_materials]
    dup_extra = sum(len(g) - 1 for g in dup_groups)

    warnings: list[str] = []
    if dup_extra > 0:
        warnings.append(f"Found {dup_extra} duplicate identical material(s) across {len(dup_groups)} group(s) — run `glb-lint dedupe`.")
    if mergeable > 0:
        warnings.append(f"Found {mergeable} primitive(s) sharing identical material+mode within the same mesh (extra draw calls).")
    if unused_mats:
        warnings.append(f"Found {len(unused_mats)} unreferenced material(s): {unused_mats[:10]}.")
    if doc.total_bytes > max_bytes:
        warnings.append(f"File size ({doc.total_bytes:,} bytes) exceeds budget ({max_bytes:,} bytes).")

    return GLBAudit(
        path=path,
        total_bytes=doc.total_bytes,
        bin_bytes=len(doc.bin_chunk),
        node_count=len(gltf.get("nodes") or []),
        mesh_count=len(meshes),
        primitive_count=prim_count,
        material_count=len(materials),
        unique_material_count=len(materials) - dup_extra,
        duplicate_material_groups=dup_groups,
        mergeable_primitives_count=mergeable,
        unused_material_indices=unused_mats,
        texture_count=len(gltf.get("textures") or []),
        warnings=warnings,
    )


def dedupe_materials(doc: GLBDocument) -> tuple[GLBDocument, int]:
    """Deduplicate identical materials and remap primitive references safely."""
    gltf = json.loads(json.dumps(doc.gltf))
    materials = gltf.get("materials") or []
    if not materials:
        return doc, 0

    sig_to_new_idx: dict[str, int] = {}
    new_materials: list[dict[str, Any]] = []
    old_to_new: dict[int, int] = {}

    for old_idx, mat in enumerate(materials):
        if not isinstance(mat, dict):
            old_to_new[old_idx] = len(new_materials)
            new_materials.append(mat)
            continue
        sig = _material_signature(mat)
        if sig not in sig_to_new_idx:
            new_idx = len(new_materials)
            sig_to_new_idx[sig] = new_idx
            new_materials.append(mat)
        old_to_new[old_idx] = sig_to_new_idx[sig]

    removed = len(materials) - len(new_materials)
    if removed == 0:
        return doc, 0

    gltf["materials"] = new_materials
    for mesh in gltf.get("meshes") or []:
        for prim in mesh.get("primitives") or []:
            mat_idx = prim.get("material")
            if isinstance(mat_idx, int) and mat_idx in old_to_new:
                prim["material"] = old_to_new[mat_idx]

    return GLBDocument(gltf=gltf, bin_chunk=doc.bin_chunk, extra_chunks=doc.extra_chunks, total_bytes=doc.total_bytes), removed


def atomic_write_bytes(dest_path: str | Path, payload: bytes) -> None:
    """Write bytes atomically via temp file in destination directory + os.replace (supports any suffix)."""
    dest = Path(dest_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".glb-lint-", suffix=".tmp", dir=str(dest.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, dest)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
