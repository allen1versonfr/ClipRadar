"""
Keyframes only: small pictures of a long video, for a small part of what decoding it costs (6.16.0).

A video stores a whole picture every 2 to 5 seconds and only the changes in between. Reading just those whole pictures
lets a 4-hour video be looked at in well under a minute. What on-screen chat (screenchat.py) and facecams that move
(framecams.py) need is where things are every few seconds, not every frame.

  read(video, w, h, start, end) -> yields (times, frames)     seconds into the video, and h x w (or h x w x 3) pictures
"""

from __future__ import annotations

import re
import subprocess
import threading
from typing import Iterator, Optional

import numpy as np

import engine
import procjob

_PTS = re.compile(rb"\bpts_time:\s*(-?[\d.]+)")


def read(video: str, w: int, h: int, start: float = 0.0, end: Optional[float] = None, rgb: bool = False,
         chunk: int = 32, check=None, threads: int = 0) -> Iterator[tuple]:
    """Arrays of up to `chunk` keyframes at a time, with the second of the video each one is at. A file FFmpeg can't
    read gives nothing. Ends FFmpeg if the caller stops early or check() says it was cancelled."""
    check = check or procjob.current_check()
    seek = ["-noaccurate_seek", "-ss", f"{start:.3f}"] if start > 0 else []
    length = ["-t", f"{max(0.1, end - start):.3f}"] if end is not None else []
    cmd = [engine.ffmpeg(), "-v", "info", "-nostats", "-hide_banner", "-nostdin", *(["-threads", str(threads)] if threads else []),
           "-skip_frame", "nokey", *seek, *length, "-i", video, "-map", "0:v:0", "-an", "-sn", "-dn", "-fps_mode", "passthrough",
           "-vf", f"scale={w}:{h}:flags=fast_bilinear,format={'rgb24' if rgb else 'gray'},showinfo=checksum=0",
           "-f", "rawvideo", "-"]
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                             creationflags=engine.CREATE_NO_WINDOW)
    except OSError:
        return
    procjob.adopt(p)
    times: list = []
    came = threading.Condition()

    def listen():
        for line in p.stderr:
            m = _PTS.search(line)
            if m and b"showinfo" in line:
                with came:
                    times.append(float(m.group(1)) + start)
                    came.notify()
        with came:
            times.append(None)                 # its words are over
            came.notify()

    t = threading.Thread(target=listen, daemon=True, name="keyframes")
    t.start()
    ch = 3 if rgb else 1
    size, got, buf, ts = w * h * ch, 0, [], []
    try:
        while True:
            raw = p.stdout.read(size)
            check()
            if len(raw) < size:
                break
            with came:
                while len(times) <= got and came.wait(20):
                    pass
                at = times[got] if len(times) > got else None
            if at is None:
                break                          # no time for it: nothing can be said about when it was
            got += 1
            buf.append(np.frombuffer(raw, dtype=np.uint8).reshape((h, w, 3) if rgb else (h, w)))
            ts.append(at)
            if len(buf) >= chunk:
                yield ts, np.stack(buf)
                buf, ts = [], []
        if buf:
            yield ts, np.stack(buf)
    finally:
        try:
            p.kill()
        except OSError:
            pass
        p.wait()
        t.join(5)
        for f in (p.stdout, p.stderr):
            try:
                f.close()
            except OSError:
                pass
