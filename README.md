<div align="center">

# glb-lint

**Zero-dependency binary GLB 2.0 inspector, duplicate-material deduplicator, draw-call auditor, and atomic writer for AI 3D pipelines.**

**English** · [简体中文](README.zh-CN.md) · [Browser GLB Inspector (Zero Upload)](https://dengking-lab.github.io/glb-lint/)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776ab.svg)](pyproject.toml)

</div>

---

Inspired by real gaps surfaced in fast-growing AI 3D pipelines (`bob`, `sculta`, `humanoit`), `glb-lint` lets agents and CI pipelines inspect and clean `.glb` exports **without installing Blender**:

- **Real binary glTF 2.0 parser** (validates magic header, version, chunk lengths & 4-byte padding)
- **Duplicate material detection & deduplication** (canonicalizes PBR properties ignoring display `name`, safely remaps primitive material indices)
- **Mergeable primitive & unused material reporting** (surfaces avoidable draw calls)
- **Atomic writes** (`temp` + `os.replace`, supports any output suffix including `.tmp`)
- **CLI + stdio MCP Server + Agent Skill + zero-upload drag-and-drop Browser Inspector**

## Quick Start

```bash
python3 -m glb_lint inspect model.glb --fail-on-warn
python3 -m glb_lint dedupe model.glb -o model.clean.glb
python3 -m glb_lint mcp
```

## License

[MIT](LICENSE)
