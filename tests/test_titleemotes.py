"""
7TV emotes in a clip's title (6.26.0): which :names: are emotes, which picture each one is, that a picture is downloaded once,
that posts and file names get the name, and that the rendered clip has the picture where the words leave room for it.

  python tests/test_titleemotes.py        (the rendering part needs FFmpeg)
"""

from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import zlib
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
TMP = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_DATA"] = os.path.join(TMP, "data")
os.environ["CLIPRADAR_WORK"] = os.path.join(TMP, "work")
os.makedirs(os.environ["CLIPRADAR_DATA"])
os.makedirs(os.environ["CLIPRADAR_WORK"])


def png(w: int, h: int, rgb: tuple) -> bytes:
    part = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))  # noqa: E731
    return (b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + part(b"IDAT", zlib.compress((b"\0" + bytes(rgb) * w) * h)) + part(b"IEND", b""))


OWN, TOP, MOVING, WIDE = "A" * 26, "B" * 26, "C" * 26, "D" * 26
hits: list = []
down = [False]


class Fake7TV(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, data):
        data = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        hits.append(self.path)
        if down[0]:
            return self._send(500, {})
        files = {f"/7tvcdn/emote/{OWN}/4x.png": png(64, 64, (255, 0, 255)), f"/7tvcdn/emote/{TOP}/4x.png": png(64, 64, (255, 0, 255)),
                 f"/7tvcdn/emote/{MOVING}/4x_static.png": png(64, 64, (0, 255, 0)), f"/7tvcdn/emote/{WIDE}/4x.png": png(192, 64, (0, 255, 0))}
        if self.path in files:
            return self._send(200, files[self.path])
        if self.path == "/7tv/v3/users/twitch/1":
            return self._send(200, {"emote_set": {"emotes": [{"id": OWN, "name": "KEKW", "data": {"flags": 0}},
                                                             {"id": "E" * 26, "name": "rude", "data": {"flags": 1 << 16}}]}})
        self._send(404, {})

    def do_POST(self):
        q = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["variables"]["q"]
        hits.append("search " + q)
        if down[0]:
            return self._send(500, {})
        rows = [{"id": TOP, "name": "KEKW"}, {"id": MOVING, "name": "catJAM", "animated": True}, {"id": WIDE, "name": "WideHard"},
                {"id": "bad", "name": "xx"}, {"id": "F" * 26, "name": "with space"}]
        self._send(200, {"data": {"emotes": {"items": [dict(r, flags=0, listed=True) for r in rows if q.lower() in r["name"].lower()]}}})


srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake7TV)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["CLIPRADAR_EMOTE_API"] = f"http://127.0.0.1:{srv.server_port}"
os.environ["CLIPRADAR_TWITCH_GQL"] = "http://127.0.0.1:9/none"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import numpy as np  # noqa: E402

import engine  # noqa: E402
import render  # noqa: E402
import render_queue  # noqa: E402
import server as S  # noqa: E402
import spelling  # noqa: E402
import titleemotes as te  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail != "" and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


# ---------------------------------------------------------------- the names
check("emotes are found, each once, in order", te.names(":KEKW: no way :catJAM: :KEKW:") == ["KEKW", "catJAM"])
check("a time, a score or a name with a colon isn't one", te.names("at 10:30:45, 3:2, Re:Zero: x, wait: what :a:") == [])
check("in words, an emote is its name", te.plain("lost it :KEKW:!") == "lost it KEKW!" and te.plain("at 10:30:45") == "at 10:30:45")
check("a title without an emote is measured and written exactly as before", render.emote_marks("Chat: lost it", {}) == ("Chat: lost it", [])
      and render.build_ass([], render.RenderOpts(), 900, 5, "Chat lost it") == render.build_ass([], render.RenderOpts(), 900, 5, "Chat lost it", None, {}, {}))
check("spelling leaves an emote's name alone", spelling.fix("dont :teh:")[0].endswith(":teh:"), spelling.fix("dont :teh:"))

# ---------------------------------------------------------------- which picture
r = te.search("k", "1")
# A cold lookup must overlap the independent requests even when one service stalls.
barrier = threading.Barrier(2)


def rendezvous(*args):
    barrier.wait(timeout=3)
    return []


with patch.object(te, "channel", rendezvous), patch.object(te, "_post", rendezvous):
    check("a cold channel and a public query overlap", not te.search("cold", "9")["error"])
before_search = len(hits)
check("reopening the picker uses both cached lists", te.search("k", "1") == r and len(hits) == before_search)
check("the public cache never carries another streamer's aliases", all(x["from"] != "channel" for x in te.search("k")["items"]))
# Reuse 7TV's alias metadata already received from the chat lookup.
import emotes  # noqa: E402

with patch.object(emotes, "_get", return_value={"emote_set": {"emotes": [{"id": OWN, "name": "WaveAlias", "data": {"flags": 0}}]}}):
    emotes._fetch_lists("3333", lambda m: None)
with patch.object(emotes, "_get", side_effect=AssertionError("duplicate channel lookup")):
    check("the chat fetch also primes titles, including channel aliases", te.find("WaveAlias", "3333") == OWN)


check("the channel's own come first, each once", [(e["name"], e["id"], e["from"]) for e in r["items"]][:2] == [("KEKW", OWN, "channel"), ("KEKW", TOP, "7tv")], r)
check("nothing marked as sexual, or that can't be written in a title", not {"rude", "xx", "with space"} & {e["name"] for e in te.search("", "1")["items"]})
check("the channel's own is what its titles mean", te.find("KEKW", "1") == OWN)
check("7TV's most used elsewhere", te.find("KEKW") == TOP)
te.pick("KEKW", TOP)
check("the one you picked wins", te.find("KEKW", "1") == TOP)
for bad in (("KEKW", "../../x"), ("a b", TOP), ("", "")):
    try:
        te.pick(*bad)
        check(f"refused: {bad}", False)
    except ValueError:
        pass
p1 = te.pictures(":KEKW: :catJAM: :nosuch:", "1")
check("pictures, an animated one as a still, and none for a name 7TV doesn't have", set(p1) == {"KEKW", "catJAM"} and p1["KEKW"][1:] == (64, 64), p1)
n = len(hits)
te.pictures(":KEKW: :catJAM: :nosuch:", "1")
check("asked for once, then kept", len(hits) == n, hits[n:])
down[0] = True
te._missed.clear()
check("7TV down: what's here still works, the rest is its name, nothing raised", set(te.pictures(":KEKW: :WideHard:", "1")) == {"KEKW"})
check("and searching says so", "7TV" in te.search("zzz", "1")["error"])
check("a bad id is never a path", te.picture("../../etc/passwd") == "" and te.picture("") == "")
down[0] = False
te._missed.clear()

# ---------------------------------------------------------------- Exports, posts and file names
S.projects["p1"] = {"video": "", "workdir": "", "title": "t", "source": "", "streamer": ""}
it = render_queue.queue_add("p1", {"id": 1, "start": 0, "end": 5, "title": "Lost it :KEKW:", "post": "x"}, {"layout": "full"})
check("an export's title is words; how it's drawn is kept beside it", it["title"] == "Lost it KEKW" and it["title_art"] == "Lost it :KEKW:"
      and ":" not in json.dumps(it["name_fields"].get("title")), it)
it2 = render_queue.queue_add("p1", {"id": 2, "start": 0, "end": 5, "title": "At 10:30:45", "post": "x"}, {"layout": "full"})
check("an ordinary title is kept as it is", it2["title"] == "At 10:30:45" and "title_art" not in it2)

# ---------------------------------------------------------------- in the picture
if not shutil.which("ffmpeg"):
    print("(no FFmpeg here: the rendering part is skipped)")
else:
    src = os.path.join(TMP, "src.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x203040:s=640x360:r=15:d=2", "-f", "lavfi", "-i", "sine=d=2",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", src], check=True)

    def first(title, pics, audio="", **o):
        out = os.path.join(TMP, "o.mp4")
        ro = render.RenderOpts(layout="full", captions=False, hw_encode=False, speed="fast", **o)
        render.render_clip(src, 0, 1.0, out, ro, title=title, emotes=pics, audio_src=audio)
        w, h = engine.probe(out)["width"], engine.probe(out)["height"]
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", out, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(h, w, 3).astype(int)

    def spots(px, key):
        m = np.all(np.where(np.array(key) > 0, px > 170, px < 90), axis=2)
        ys, xs = np.flatnonzero(m.sum(axis=1) > 8), np.flatnonzero(m.sum(axis=0) > 8)
        return (xs[0], ys[0], xs[-1], ys[-1]) if xs.size and ys.size else None

    pics = te.pictures(":KEKW: :WideHard:", "1")
    PINK, GREEN = (255, 0, 255), (0, 255, 0)
    for style, font in (("box", "montserrat"), ("dark", "classic"), ("outline", "anton"), ("yellow", "bangers")):
        px = first("Oh :KEKW: my :WideHard:", pics, title_style=style, title_font=font)
        a, b = spots(px, PINK), spots(px, GREEN)
        sq = a and b and abs((a[2] - a[0]) - (a[3] - a[1])) <= 8 and (b[2] - b[0]) > 2 * (b[3] - b[1])
        check(f"{style}, {font}: both pictures, in order, on one line, in their own shape", bool(sq) and a[2] < b[0] and abs(a[1] - b[1]) < 14, (a, b))
        if style == "box" and a and b:
            white = np.flatnonzero((px[(a[1] + a[3]) // 2] > 230).all(axis=1))
            check("inside the title's box, which is as wide as it should be", white[0] < a[0] and b[2] < white[-1]
                  and abs((white[0] + white[-1]) / 2 - px.shape[1] / 2) < 12, (white[0], white[-1], a, b))
    px = first("One :KEKW: two", pics, aspect="1:1", audio=src)
    check("with a sound file of its own too", spots(px, PINK) is not None)
    places, render.emote_places = render.emote_places, lambda *a: None
    px = first("One :KEKW: two", pics)
    render.emote_places = places
    check("one that can't be placed is written as its name, and the clip is still made", spots(px, PINK) is None and (px > 230).all(axis=2).any())

srv.shutdown()
print("PASSED" if not failures else "FAILED: " + ", ".join(failures))
sys.exit(1 if failures else 0)
