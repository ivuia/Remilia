#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Generate the raster images of Remilia's branding directory.

Two vectors are the sources:

  - the app icon, a simplified bust of the mascot drawn by the maintainer:
        docs/public/brand/remilia-icon.svg
    It makes every icon Windows shows (the .exe, taskbar, Start-menu tiles,
    MSIX assets, file types, private browsing) and the about:debugging logo
    (a square copy that replaces LibreWolf's
    devtools/client/themes/images/aboutdebugging-firefox-librewolf.svg);
  - the full mascot, kept in the branding directory itself:
        remilia/branding/files/browser/branding/remilia/content/about-logo.svg
    It makes the illustrations shown large: the About dialog logo, about.png
    and the installer images.

The images can be rebuilt after a vector changes:

    python scripts/branding_images.py            # writes into the directory
    python scripts/branding_images.py --out DIR  # writes elsewhere (review)

The generated files are committed: the build never runs this script. It runs
on the host, not in the build container, and needs:
  - Pillow (Python imaging library);
  - Chrome or Chromium, used headless to render the SVG once at 1024 px.
    Pass --chrome when it is not in a standard location.

Rendering depends on the Chrome version, so a rebuild may change pixels
without changing the design. The file list and sizes match LibreWolf's
browser/branding/librewolf/ for Windows (macOS-only files are not produced).
"""
from __future__ import annotations

import argparse
import io
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    from PIL import Image, ImageDraw
except ImportError:  # pragma: no cover - host tool
    sys.exit("branding_images.py needs Pillow: python -m pip install Pillow")

REPO = Path(__file__).resolve().parent.parent
FILES = REPO / "remilia/branding/files"
BRANDING = FILES / "browser/branding/remilia"
MASTER = "content/about-logo.svg"
ICON = REPO / "docs/public/brand/remilia-icon.svg"
# Square copy of the master for about:debugging (replaces LibreWolf's logo).
DEVTOOLS_LOGO = "devtools/client/themes/images/aboutdebugging-firefox-librewolf.svg"
RENDER = 1024

# Palette of the documentation site (docs/.vitepress/theme).
BG = (0x11, 0x10, 0x14)        # --rm-bg
WINE = (0x31, 0x0D, 0x18)      # --rm-wine
SCARLET = (0xC8, 0x3B, 0x50)   # --rm-scarlet-bright
PAGE = (0xF4, 0xF1, 0xF2)
PAGE_EDGE = (0x8A, 0x80, 0x86)

CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "google-chrome", "chromium", "chromium-browser",
]


# ---------------------------------------------------------------- rendering

def find_chrome(explicit: str | None) -> str:
    for c in ([explicit] if explicit else CHROME_CANDIDATES):
        if c and (Path(c).is_file() or shutil.which(c)):
            return c
    sys.exit("Chrome/Chromium not found; pass --chrome PATH")


def render_master(svg: Path, chrome: str) -> Image.Image:
    """Render the SVG on a transparent RENDER x RENDER canvas, cropped to its content."""
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        shutil.copyfile(svg, t / "master.svg")
        (t / "page.html").write_text(
            "<!doctype html><html><head><style>html,body{margin:0;background:transparent}"
            f"img{{display:block;width:{RENDER}px;height:{RENDER}px;object-fit:contain}}"
            "</style></head><body><img src=\"master.svg\"></body></html>",
            encoding="utf-8")
        shot = t / "shot.png"
        subprocess.run(
            [chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars",
             "--default-background-color=00000000", f"--window-size={RENDER},{RENDER}",
             f"--screenshot={shot}", (t / "page.html").as_uri()],
            check=True, capture_output=True)
        im = Image.open(shot).convert("RGBA")
        im.load()
    box = im.getbbox()
    if not box:
        sys.exit("the rendered master is empty")
    return im.crop(box)


def resize(im: Image.Image, w: int, h: int) -> Image.Image:
    # Premultiplied alpha, so transparent pixels do not bleed into edges.
    return im.convert("RGBa").resize((w, h), Image.LANCZOS).convert("RGBA")


def fit(art: Image.Image, w: int, h: int, pad: float = 0.0,
        align: str = "center") -> Image.Image:
    """Art scaled to fit w x h minus a padding fraction, on a transparent canvas."""
    aw, ah = w * (1 - 2 * pad), h * (1 - 2 * pad)
    scale = min(aw / art.width, ah / art.height)
    sw, sh = max(1, round(art.width * scale)), max(1, round(art.height * scale))
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    x = {"center": (w - sw) // 2, "right": w - sw - round(w * pad),
         "left": round(w * pad)}[align]
    canvas.alpha_composite(resize(art, sw, sh), (x, (h - sh) // 2))
    return canvas


def on_color(im: Image.Image, color) -> Image.Image:
    bg = Image.new("RGBA", im.size, color + (255,))
    bg.alpha_composite(im)
    return bg.convert("RGB")


# ------------------------------------------------------------ derived shapes

def disc(art: Image.Image, size: int) -> Image.Image:
    """Private-browsing variant: the mascot on a wine-coloured disc."""
    big = RENDER
    im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((0, 0, big - 1, big - 1), fill=WINE + (255,))
    im.alpha_composite(fit(art, big, big, pad=0.14))
    return resize(im, size, size)


def document(art: Image.Image, size: int, band: bool) -> Image.Image:
    """File-type icon: a page with a folded corner and the mascot on it."""
    big = RENDER
    im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    l, t, r, b, fold = 160, 40, 864, 984, 200
    outline = [(l, t), (r - fold, t), (r, t + fold), (r, b), (l, b)]
    d.polygon(outline, fill=PAGE + (255,), outline=PAGE_EDGE + (255,))
    d.line(outline + [outline[0]], fill=PAGE_EDGE + (255,), width=28, joint="curve")
    d.polygon([(r - fold, t), (r - fold, t + fold), (r, t + fold)],
              fill=PAGE_EDGE + (255,))
    if band:  # PDF documents: a scarlet band at the foot of the page
        d.rectangle((l + 14, b - 230, r - 14, b - 14), fill=SCARLET + (255,))
    art_box = fit(art, r - l - 80, 520)
    im.alpha_composite(art_box, (l + 40, 300 if not band else 250))
    return resize(im, size, size)


def glyph(kind: str, size: int) -> Image.Image:
    """Jump-list glyphs: a new tab or a new window, each with a plus sign."""
    big = 256
    im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = SCARLET + (255,)
    w = 18
    if kind == "newtab":
        d.line([(20, 220), (20, 60), (60, 30), (170, 30), (200, 60), (200, 100)],
               fill=c, width=w, joint="curve")
        d.line([(10, 222), (110, 222)], fill=c, width=w)
    else:
        d.rounded_rectangle((16, 30, 200, 200), radius=18, outline=c, width=w)
        d.line([(16, 76), (200, 76)], fill=c, width=w)
    d.line([(190, 140), (190, 246)], fill=c, width=w + 6)
    d.line([(137, 193), (243, 193)], fill=c, width=w + 6)
    return resize(im, size, size)


# ------------------------------------------------------------------- writers

def png_bytes(im: Image.Image) -> bytes:
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def ico_bytes(frames: list[Image.Image]) -> bytes:
    """ICO with one PNG-compressed frame per size (Windows Vista and later)."""
    frames = sorted(frames, key=lambda f: f.width)
    data = [png_bytes(f) for f in frames]
    out = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)
    for f, blob in zip(frames, data):
        dim = lambda v: 0 if v >= 256 else v  # noqa: E731  (0 means 256)
        out += struct.pack("<BBBBHHII", dim(f.width), dim(f.height), 0, 0, 1, 32,
                           len(blob), offset)
        offset += len(blob)
    return out + b"".join(data)


def build(art: Image.Image, mark: Image.Image) -> dict[str, bytes]:
    """art: the full mascot (illustrations); mark: the app icon (icons)."""
    files: dict[str, bytes] = {}

    def png(name, im):
        files[name] = png_bytes(im)

    def ico(name, maker, sizes):
        files[name] = ico_bytes([maker(s) for s in sizes])

    def jpg(name, im):
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=92, optimize=True, progressive=True)
        files[name] = buf.getvalue()

    def bmp(name, im):
        buf = io.BytesIO()
        im.save(buf, "BMP")
        files[name] = buf.getvalue()

    icon = lambda s: fit(mark, s, s, pad=0.02)  # noqa: E731
    logo = lambda s: fit(art, s, s, pad=0.02)  # noqa: E731
    app_sizes = [16, 20, 24, 32, 40, 48, 64, 256]

    for s in (16, 22, 24, 32, 48, 64, 128, 256):
        png(f"default{s}.png", icon(s))
    ico("firefox.ico", icon, app_sizes)
    ico("firefox64.ico", icon, app_sizes)
    ico("pbmode.ico", lambda s: disc(mark, s), [16, 24, 32, 48, 64, 256])
    ico("document.ico", lambda s: document(mark, s, False), [16, 24, 32, 48, 64, 256])
    ico("document_pdf.ico", lambda s: document(mark, s, True), [16, 24, 32, 48, 64, 256])
    ico("newtab.ico", lambda s: glyph("newtab", s), [16, 32])
    ico("newwindow.ico", lambda s: glyph("newwindow", s), [16, 32])

    # Start-menu tiles; the tile colour is in *.VisualElementsManifest.xml.
    png("VisualElements_150.png", fit(mark, 150, 150, pad=0.16))
    png("VisualElements_70.png", fit(mark, 70, 70, pad=0.12))
    png("PrivateBrowsing_150.png", disc(mark, 270))
    png("PrivateBrowsing_70.png", disc(mark, 126))

    # chrome://branding/content/
    png("content/about-logo.png", logo(192))
    png("content/about-logo@2x.png", logo(384))
    png("content/about-logo-private.png", disc(art, 192))
    png("content/about-logo-private@2x.png", disc(art, 384))
    png("content/about.png", on_color(fit(art, 300, 236, pad=0.12), BG))

    # MSIX package assets (mach repackage msix).
    a = "msix/Assets/"
    png(a + "Document44x44.png", document(mark, 44, False))
    png(a + "LargeTile.scale-200.png", fit(mark, 620, 620, pad=0.16))
    png(a + "SmallTile.scale-200.png", fit(mark, 142, 142, pad=0.12))
    png(a + "Square150x150Logo.scale-200.png", fit(mark, 300, 300, pad=0.16))
    png(a + "Square44x44Logo.scale-200.png", icon(88))
    for n in ("Square44x44Logo.targetsize-256.png",
              "Square44x44Logo.altform-unplated_targetsize-256.png",
              "Square44x44Logo.altform-lightunplated_targetsize-256.png"):
        png(a + n, icon(256))
    png(a + "StoreLogo.scale-200.png", icon(100))
    png(a + "Wide310x150Logo.scale-200.png", fit(mark, 620, 300, pad=0.12))

    # NSIS installer (Phase 8) and stub installer.
    head = fit(art, 150, 57, pad=0.06, align="right")
    bmp("wizHeader.bmp", on_color(head, (255, 255, 255)))
    bmp("wizHeaderRTL.bmp", on_color(head.transpose(Image.FLIP_LEFT_RIGHT), (255, 255, 255)))
    side = Image.new("RGBA", (164, 314), (0, 0, 0, 0))
    side.alpha_composite(fit(art, 164, 164, pad=0.08), (0, 40))
    bmp("wizWatermark.bmp", on_color(side, BG))
    for name, (w, h) in (("bgstub.jpg", (672, 411)), ("bgstub_2x.jpg", (1344, 822)),
                         ("stubinstaller/bgstub.jpg", (672, 411))):
        stub = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        side = round(h * 0.34)
        stub.alpha_composite(fit(art, side, side), (w - side - h // 14, h - side - h // 14))
        jpg(name, on_color(stub, BG))
    return files


def square_svg(svg: str) -> str:
    """The master with a square viewBox, content centred: same drawing, no raster."""
    m = re.search(r'viewBox="([\d.\s-]+)"', svg)
    if not m:
        sys.exit("master SVG has no viewBox")
    x, y, w, h = (float(v) for v in m.group(1).split())
    side = max(w, h)
    box = f"{x - (side - w) / 2:g} {y - (side - h) / 2:g} {side:g} {side:g}"
    return svg.replace(m.group(0), f'viewBox="{box}" width="256" height="256"', 1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--chrome", help="Chrome/Chromium/Edge executable")
    ap.add_argument("--out", type=Path, default=BRANDING,
                    help="output directory (default: the branding directory)")
    args = ap.parse_args()

    master = BRANDING / MASTER
    if not master.is_file():
        sys.exit(f"master vector not found: {master}")
    if not ICON.is_file():
        sys.exit(f"icon vector not found: {ICON}")
    chrome = find_chrome(args.chrome)
    art, mark = render_master(master, chrome), render_master(ICON, chrome)
    for rel, blob in sorted(build(art, mark).items()):
        dest = args.out / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(blob)
        print(f"{len(blob):8d}  {rel}")
    logo = square_svg(ICON.read_text(encoding="utf-8")).encode("utf-8")
    dest = (FILES if args.out == BRANDING else args.out) / DEVTOOLS_LOGO
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(logo)
    print(f"{len(logo):8d}  {DEVTOOLS_LOGO}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
