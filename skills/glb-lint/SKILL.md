---
name: glb-lint
description: Inspect binary glTF 2.0 (GLB) 3D assets produced by AI modeling agents, detect duplicate materials and extra draw calls, and deduplicate materials with atomic writes.
---

# glb-lint Skill

Use `glb-lint` inside 3D agent pipelines to verify and optimize exported `.glb` files without needing Blender.

## Quick Commands

```bash
# Audit material duplication, mergeable primitives, and size budget
python3 -m glb_lint inspect model.glb

# Deduplicate identical materials and save atomically (supports .tmp paths)
python3 -m glb_lint dedupe model.glb -o model.clean.glb
```
