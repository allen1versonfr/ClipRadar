"""
The preview's text is the export's size (6.28.0): libass makes a line of text as tall as the font size, a browser makes the em that
tall, so geometry.ts has each font's em and baseline as shares of its line. They're checked against the font files here;
test_web_sounds.py compares the preview with a finished video.

  python tests/test_text_size.py
"""

from __future__ import annotations

import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
import render  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail != "" and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def shares(path):
    """(em, baseline) as shares of the line libass gives the font: usWinAscent + usWinDescent."""
    with open(path, "rb") as f:
        d = f.read()
    at = {d[i:i + 4]: struct.unpack(">I", d[i + 8:i + 12])[0] for i in range(12, 12 + 16 * struct.unpack(">H", d[4:6])[0], 16)}
    em = struct.unpack(">H", d[at[b"head"] + 18:at[b"head"] + 20])[0]
    up, down = struct.unpack(">HH", d[at[b"OS/2"] + 74:at[b"OS/2"] + 78])
    return em / (up + down), up / (up + down)


with open(os.path.join(HERE, "..", "web", "src", "features", "watermark", "geometry.ts"), encoding="utf-8") as f:
    ts = {k: (float(e), float(b)) for k, e, b in re.findall(r"^  (\w+): \{ label.*?em: ([\d.]+), base: ([\d.]+) \}", f.read(), re.M)}
check("every caption font has its sizes", set(ts) == set(render.FONTS), (sorted(ts), sorted(render.FONTS)))
files = {k: str(render.fonts_dir() / f) for k, (f, _) in render.FONTS.items() if f}
if sys.platform == "win32":                       # Classic is Windows' own Arial Black
    files["classic"] = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "ariblk.ttf")
for key, path in files.items():
    if not os.path.isfile(path):
        print(f"({key}: {path} isn't on this PC)")
        continue
    want = shares(path)
    check(f"{key}: the preview's sizes are the font file's", all(abs(a - b) < .0006 for a, b in zip(ts.get(key, (0, 0)), want)), (ts.get(key), want))

print("PASSED" if not failures else "FAILED: " + ", ".join(failures))
sys.exit(1 if failures else 0)
