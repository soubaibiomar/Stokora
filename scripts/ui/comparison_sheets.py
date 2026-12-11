"""Build labelled side-by-side comparison sheets for the visual-redesign V2 evidence.

usage: python comparison_sheets.py <evidenceDir>
  <evidenceDir>/before/*.png + <evidenceDir>/after/*.png (same file names)  -> comparison/<name>__before_after.png
  reference pairs (fixed list below)                                         -> comparison/ref__<name>.png
Images are only scaled (never cropped or retouched); tall full-page shots are scaled to a common width.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ev = Path(sys.argv[1])
out = ev / "comparison"
out.mkdir(exist_ok=True)
COL_W = 900
MAX_H = 2600
BG = (248, 247, 252)
INK = (16, 21, 47)


def fit(img: Image.Image) -> Image.Image:
    img = img.convert("RGB")
    ratio = COL_W / img.width
    h = round(img.height * ratio)
    img = img.resize((COL_W, h), Image.LANCZOS)
    if h > MAX_H:  # keep the top of very tall pages; the full image stays in before/ and after/
        img = img.crop((0, 0, COL_W, MAX_H))
    return img


def sheet(left: Path, right: Path, labels: tuple[str, str], dest: Path) -> None:
    a, b = fit(Image.open(left)), fit(Image.open(right))
    pad, head = 24, 44
    w = COL_W * 2 + pad * 3
    h = max(a.height, b.height) + head + pad * 2
    s = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(s)
    for i, (img, lab) in enumerate(((a, labels[0]), (b, labels[1]))):
        x = pad + i * (COL_W + pad)
        d.text((x, pad), lab, fill=INK)
        s.paste(img, (x, pad + head))
    s.save(dest, optimize=True)


n = 0
for before in sorted((ev / "before").glob("*.png")):
    after = ev / "after" / before.name
    if after.exists():
        sheet(before, after, (f"AVANT (V1) - {before.stem}", f"APRES (V2, image finale) - {before.stem}"), out / f"{before.stem}__before_after.png")
        n += 1

REF = [
    ("ref-aivora-login.png", "00_connexion_1440.png", "login_split_screen"),
    ("ref-inventa-dashboard.png", "01_vue_ensemble_1440.png", "dashboard_analytics"),
    ("ref-orbix-operations.png", "02_gestion_stocks_1440.png", "operations_table"),
    ("ref-mobile-inventory.png", "01_vue_ensemble_390.png", "mobile"),
]
r = 0
for ref, aft, name in REF:
    rp, ap = ev / "reference" / ref, ev / "after" / aft
    if rp.exists() and ap.exists():
        sheet(rp, ap, (f"REFERENCE - {ref}", f"STOKORA V2 - {aft}"), out / f"ref__{name}.png")
        r += 1
print(f"before/after sheets: {n}; reference sheets: {r}")
