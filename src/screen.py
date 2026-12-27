"""
Text on screen (5.28.0): what a clip shows written on it, for the content check (safety.py).

A frame every EVERY seconds of the clip is read by Windows' own text reader (Windows.Media.Ocr, Windows 10 and
later), through PowerShell, so nothing new is downloaded or bundled. What it finds (a chat overlay, an alert's
message, a username, a website on screen, an email or a street address) is checked like the clip's words, and a flag
says when it's on screen.

Lines that stay on screen (an overlay, a game's HUD) are one line, from when they show to when they go, so they're
flagged once. Where Windows' reader isn't there (not Windows, or no OCR language installed) nothing is read and
nothing is flagged from the screen: the rest of the check goes on as before.

It reads text only. What the picture itself shows is visual.py's (6.32.0).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Callable, Optional

EVERY = 2.0             # seconds between two frames read
MOST = 60               # frames read from one clip at most (a longer clip is read further apart)
WIDTH = 1920            # frames wider than this are made smaller first (the reader is slower, and no better)
TIMEOUT = 180
MIN_CHARS = 3           # a line shorter than this is noise (a HUD's digits, a stray letter)
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

# the reader, swappable for tests: READER([png paths]) -> [[line, ...] for each frame], or None if it couldn't read
READER: Optional[Callable[[list], Optional[list]]] = None

# Windows' text reader, through PowerShell's WinRT bridge: each frame's lines as one JSON line on the output
PS = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$type) { $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $null = $t.Wait(-1); $t.Result }
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) { [Console]::Out.WriteLine('{"error":"no-language"}'); exit 0 }
$i = 0
foreach ($path in (Get-ChildItem -LiteralPath $args[0] -Filter '*.png' | Sort-Object Name)) {
  $lines = @()
  try {
    $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($path.FullName)) ([Windows.Storage.StorageFile])
    $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    $lines = @($result.Lines | ForEach-Object { $_.Text })
    $stream.Dispose()
  } catch { }
  [Console]::Out.WriteLine((ConvertTo-Json -Compress -InputObject @{ i = $i; lines = $lines }))
  $i++
}
"""


def available() -> bool:
    """Windows' text reader can be asked (Windows with PowerShell); a test's reader counts too."""
    if READER is not None:
        return True
    return sys.platform == "win32" and bool(shutil.which("powershell") or shutil.which("powershell.exe"))


def _ffmpeg() -> str:
    try:
        import engine
        return engine.ffmpeg()
    except Exception:
        try:
            import engine
            return engine.which("ffmpeg") or "ffmpeg"
        except Exception:
            return shutil.which("ffmpeg") or "ffmpeg"


def _frames(video: str, start: float, end: float, folder: str, every: float, check=None) -> int:
    """Frames of start..end, one every `every` seconds, as PNGs in folder. Returns how many."""
    cmd = [_ffmpeg(), "-v", "error", "-nostdin", "-ss", f"{max(0.0, start):.3f}", "-t", f"{max(0.1, end - start):.3f}",
           "-i", video, "-an", "-vf", f"fps=1/{every:.3f},scale='min({WIDTH},iw)':-2", "-frames:v", str(MOST),
           os.path.join(folder, "f%04d.png")]
    try:
        import procjob
        procjob.run(cmd, check=check, capture_output=True, timeout=TIMEOUT, stdin=subprocess.DEVNULL,
                    creationflags=CREATE_NO_WINDOW)
    except Exception:
        return 0
    return len([f for f in os.listdir(folder) if f.endswith(".png")])


def _read_windows(folder: str, check=None) -> Optional[list]:
    exe = shutil.which("powershell") or shutil.which("powershell.exe")
    if not exe:
        return None
    script = os.path.join(folder, "ocr.ps1")
    with open(script, "w", encoding="utf-8-sig") as fh:
        fh.write(PS)
    try:
        import procjob
        pr = procjob.run([exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script, folder],
                         check=check, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT,
                         stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
    except Exception:
        return None
    out: dict = {}
    for line in (pr.stdout or "").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("error"):
            return None
        if isinstance(row, dict) and isinstance(row.get("i"), int):
            ls = row.get("lines") or []
            out[row["i"]] = [str(x) for x in (ls if isinstance(ls, list) else [ls])]
    return [out.get(i, []) for i in range(max(out) + 1)] if out else None


def merge(frames: list, start: float, every: float) -> list:
    """[[line, ...] per frame] -> [{start, end, text}] (stream times): a line on several frames in a row is one, from
    the first to the last; lines too short to say anything are left out."""
    open_: dict = {}
    out = []
    for i, lines in enumerate(frames):
        t = start + i * every
        seen = set()
        for raw in lines or []:
            text = re.sub(r"\s+", " ", str(raw)).strip()
            key = text.lower()
            if len(re.sub(r"[^0-9a-zA-ZÀ-￿]", "", text)) < MIN_CHARS or key in seen:
                continue
            seen.add(key)
            if key in open_ and open_[key]["last"] == i - 1:
                open_[key]["last"] = i
                open_[key]["row"]["end"] = round(t + every, 2)
            else:
                row = {"start": round(t, 2), "end": round(t + every, 2), "text": text[:200]}
                open_[key] = {"last": i, "row": row}
                out.append(row)
    return out


def read(video: str, start: float, end: float, check=None) -> Optional[list]:
    """What's written on screen from start to end: [{start, end, text}] in stream time, or None when it couldn't be
    read (no reader here, or it failed): then nothing is flagged from the screen."""
    if not available() or end <= start:
        return None
    every = max(EVERY, (end - start) / MOST)
    with tempfile.TemporaryDirectory(prefix="cr_screen_") as folder:
        n = _frames(video, start, end, folder, every, check)
        if not n:
            return None
        pngs = sorted(os.path.join(folder, f) for f in os.listdir(folder) if f.endswith(".png"))
        frames = READER(pngs) if READER is not None else _read_windows(folder, check)
    if frames is None:
        return None
    return merge(frames, start, every)


def wanted(d: dict, video: str, cfg: dict) -> bool:
    """ensure() would read the screen now: it's switched on and can be, and it wasn't read for this start and end."""
    if not cfg.get("enabled", True) or not cfg.get("screen", True) or not video or not available():
        return False
    cur = d.get("screen")
    return not (isinstance(cur, dict) and cur.get("span") == [round(float(d["start"]), 2), round(float(d["end"]), 2)])


def ensure(d: dict, video: str, cfg: Optional[dict] = None, check=None) -> Optional[list]:
    """The clip's screen text (d["screen"]), read now unless it was read for this start and end already. Only when the
    content check reads the screen (cfg["screen"]). check: says it was cancelled (the reading stops). Never raises."""
    try:
        import safety
        cfg = cfg or safety.load_config()
        span = [round(float(d["start"]), 2), round(float(d["end"]), 2)]
        if not wanted(d, video, cfg):
            cur = d.get("screen")
            return cur.get("lines") if isinstance(cur, dict) and cur.get("span") == span else None
        if not os.path.exists(video):
            return None
        lines = read(video, span[0], span[1], check)
        if lines is None:
            return None
        d["screen"] = {"span": span, "lines": lines}
        return lines
    except Exception:
        return None


def relative(d: dict) -> list:
    """The clip's screen lines with times from its start (as its words have), for safety.scan."""
    cur = d.get("screen")
    if not isinstance(cur, dict):
        return []
    s, e = float(d["start"]), float(d["end"])
    return [{"start": max(0.0, x["start"] - s), "end": min(e, x["end"]) - s, "text": x["text"]}
            for x in cur.get("lines") or [] if x.get("end", 0) > s and x.get("start", 0) < e]


def text(d: dict) -> str:
    """Every line the clip showed, once each (kept with its post, to learn from)."""
    return " · ".join(x["text"] for x in relative(d))[:800]
