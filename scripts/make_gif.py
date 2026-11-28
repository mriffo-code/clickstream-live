"""Assemble dashboard screenshots into delivery/demo.gif (used by .agent/gif.ps1)."""

import sys
from pathlib import Path

from PIL import Image

frames_dir, out = Path(sys.argv[1]), Path(sys.argv[2])
# Skeleton (still-loading) screenshots are ~12 KB; rendered dashboards are far larger.
paths = [p for p in sorted(frames_dir.glob("frame*.png")) if p.stat().st_size > 40_000]
if len(paths) < 3:
    sys.exit(f"only {len(paths)} rendered frames; not building a GIF")
imgs = [Image.open(p).convert("RGB") for p in paths]
w = 1200
imgs = [i.resize((w, int(i.height * w / i.width)), Image.LANCZOS) for i in imgs]
pal = [i.quantize(colors=128, method=Image.Quantize.MEDIANCUT) for i in imgs]
pal[0].save(out, save_all=True, append_images=pal[1:], duration=1500, loop=0, optimize=True)
print(f"{out}: {len(pal)} frames, {out.stat().st_size // 1024} KB")
