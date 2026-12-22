<div align="center">

# glb-lint

**零依赖的 GLB 2.0 二进制 3D 资产体检、重复材质去重与原子写入工具（无需安装 Blender）。**

[English](README.md) · **简体中文** · [浏览器端拖放检测台](https://dengking-lab.github.io/glb-lint/?lang=zh)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776ab.svg)](pyproject.toml)

</div>

---

面向 AI 3D 建模工作流导出的 `.glb` 资产：直接解析二进制结构，找出**完全相同的重复材质、可合并的冗余 Primitive（额外 Draw Call）、未引用材质**，并支持安全原子写入去重（兼容 `.tmp` 后缀）。

## 快速开始

```bash
python3 -m glb_lint inspect model.glb --fail-on-warn
python3 -m glb_lint dedupe model.glb -o model.clean.glb
python3 -m glb_lint mcp
```

协议：[MIT](LICENSE)
