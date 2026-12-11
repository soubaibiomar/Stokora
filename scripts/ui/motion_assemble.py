"""Assemble animated GIFs and contact sheets from motion_v2.mjs frame sequences.

usage: python motion_assemble.py <motionDir> <outDir>
Timing comes from manifest.json (browser screencast timestamps); the GIF is resampled to a fixed 20 fps
timeline by holding the latest frame, so playback speed matches real time.
"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

src, dst = Path(sys.argv[1]), Path(sys.argv[2])
dst.mkdir(parents=True, exist_ok=True)
FPS = 20
GIF_W = 800


def load(clip: Path):
    manifest = json.loads((clip / "manifest.json").read_text())
    return manifest


def resample(manifest):
    end = manifest[-1]["ms"]
    step = 1000 // FPS
    idx, out = 0, []
    for t in range(0, end + step, step):
        while idx + 1 < len(manifest) and manifest[idx + 1]["ms"] <= t:
            idx += 1
        out.append(idx)
    return out


for clip in sorted(p for p in src.iterdir() if p.is_dir()):
    manifest = load(clip)
    if not manifest:
        continue
    first = Image.open(clip / manifest[0]["file"]).convert("RGB")
    ratio = GIF_W / first.width
    size = (GIF_W, round(first.height * ratio))
    cache = {}

    def frame(i):
        if i not in cache:
            cache[i] = Image.open(clip / manifest[i]["file"]).convert("RGB").resize(size, Image.LANCZOS)
        return cache[i]

    seq = resample(manifest)
    frames = [frame(i) for i in seq]
    # hold the last frame for 600 ms so the end state is readable
    frames += [frames[-1]] * (FPS * 6 // 10)
    frames[0].save(dst / f"{clip.name}.gif", save_all=True, append_images=frames[1:], duration=1000 // FPS, loop=0, optimize=True)

    # contact sheet: up to 12 evenly spaced frames, labelled with their timestamp
    n = min(12, len(manifest))
    picks = sorted({round(k * (len(manifest) - 1) / max(n - 1, 1)) for k in range(n)})
    cols = 4
    rows = (len(picks) + cols - 1) // cols
    tw = 480
    th = round(first.height * tw / first.width)
    sheet = Image.new("RGB", (cols * tw, rows * (th + 22)), (248, 247, 252))
    d = ImageDraw.Draw(sheet)
    for k, i in enumerate(picks):
        thumb = Image.open(clip / manifest[i]["file"]).convert("RGB").resize((tw, th), Image.LANCZOS)
        x, y = (k % cols) * tw, (k // cols) * (th + 22)
        sheet.paste(thumb, (x, y + 22))
        d.text((x + 8, y + 5), f"{manifest[i]['ms']} ms", fill=(40, 30, 90))
    sheet.save(dst / f"{clip.name}_sheet.png")
    print(f"{clip.name}: gif {len(frames)} frames, sheet {len(picks)} thumbs, duration {manifest[-1]['ms']} ms")
