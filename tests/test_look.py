"""
Layout › Look (6.17.0): brighter, vivid, punchy, soft or black and white, on the picture only; and Save picture.

  - the numbers are the live preview's (web/src/features/review/look.test.ts has the same table)
  - off: the FFmpeg graph is exactly what it was, so a clip without a look costs nothing
  - the server only takes looks it knows
  - rendered (needs FFmpeg): the colours come out as the browser's filters work them out, in every layout; the clip
    keeps its length, size and frame count; captions keep their colour; a full-range recording reads the same
  - Save picture writes one full-size picture, in its own folder, never over another

  python tests/test_look.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import numpy as np  # noqa: E402

import engine  # noqa: E402
import render  # noqa: E402
import server  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


# ---------------------------------------------------------------- the numbers (look.test.ts has the same table)
CASES = [("none", 100, None), ("nope", 100, None), ("bright", 0, None),
         ("bright", 100, (1.22, 0.92, 1.15)), ("bright", 50, (1.11, 0.96, 1.075)), ("vivid", 100, (1.02, 1.08, 1.3)),
         ("punchy", 100, (1.03, 1.2, 1.1)), ("soft", 100, (1.03, 0.9, 0.85)), ("bw", 100, (1.0, 1.08, 0.0)),
         ("bw", 25, (1.0, 1.02, 0.75))]
for look, amount, want in CASES:
    got = render.look_values(render.RenderOpts(look=look, look_amount=amount))
    check(f"{look} at {amount}%", got is None if want is None else got and np.allclose(got, want), got)

# ---------------------------------------------------------------- the graph, and what the server takes
info = {"width": 1280, "height": 720, "fps": 30.0, "duration": 12.0, "has_audio": True}
LAYOUTS = ("split", "full", "cam", "blur", "square", "square_cam")
for lay in LAYOUTS:
    off = engine.build_filter(info, engine.RenderOpts(layout=lay, track="off"))
    on = engine.build_filter(info, engine.RenderOpts(layout=lay, track="off", look="vivid"))
    check(f"{lay}: off adds nothing", off[0].startswith("[0:v]scale=1280:720,") and "eq=contrast" not in off[0] and "range" not in off[0], off[0][:90])
    check(f"{lay}: one step added, and captions sit where they did", on[0].count("eq=contrast") == 1 and on[1] == off[1])
r = server._ropts({"look": "bright", "look_amount": 40})
check("the server passes a look on", (r.look, r.look_amount) == ("bright", 40))
r = server._ropts({"look": "x';drawtext", "look_amount": "lots"})
check("a look it doesn't know is off", (r.look, r.look_amount) == ("none", 100))
r = server._ropts({})
check("clips queued before 6.17.0 have none", render.look_filter(r) == "")

# ---------------------------------------------------------------- rendered
ff = engine.which("ffmpeg")
if ff:
    d = tempfile.mkdtemp(prefix="vc_look_")
    COLOURS = [(200, 10, 10), (60, 90, 60), (150, 70, 60), (70, 90, 160), (170, 160, 120), (200, 200, 200)]
    boxes = ",".join(f"drawbox=x={i * 160}:y=0:w=160:h=540:color=0x{r:02x}{g:02x}{b:02x}:t=fill" for i, (r, g, b) in enumerate(COLOURS))
    src = os.path.join(d, "bars.mp4")
    BT709 = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
    subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=black:s=960x540:r=30,format=rgb24,{boxes},scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
                    "-f", "lavfi", "-i", "sine", "-t", "3", "-c:v", "libx264", "-qp", "4", *BT709, "-c:a", "aac", src], check=True, stdin=subprocess.DEVNULL)
    full = os.path.join(d, "full_range.mp4")
    subprocess.run([ff, "-v", "error", "-y", "-i", src, "-vf", "scale=out_range=pc,format=yuvj420p", "-c:v", "libx264", "-qp", "4", "-color_range", "pc",
                    *BT709, "-c:a", "copy", full], check=True, stdin=subprocess.DEVNULL)

    def picture(path, w, h):
        jpg = path.endswith(".jpg")                  # a picture's colours are read the way every viewer reads a JPG's
        raw = subprocess.run([ff, "-v", "error", *([] if jpg else ["-ss", "1"]), "-i", path, "-frames:v", "1", "-vf",
                              f"scale={w}:{h}:in_color_matrix={'bt601' if jpg else 'bt709'},format=rgb24", "-f", "rawvideo", "-"],
                             capture_output=True, check=True, stdin=subprocess.DEVNULL).stdout
        return np.frombuffer(raw, np.uint8).reshape(h, w, 3).astype(float)

    def frames(path):
        return subprocess.run([engine.ffprobe(), "-v", "error", "-select_streams", "v", "-count_packets", "-show_entries",
                               "stream=nb_read_packets", "-of", "csv=p=0", path], capture_output=True, text=True).stdout.strip()

    def browser(rgb, v):
        """What the canvas filters make of a colour (the CSS filter spec's own sums)."""
        b, c, s = v

        def colour(x):
            luma = x @ np.array([0.2126, 0.7152, 0.0722])
            return np.clip(luma + s * (x - luma), 0, 1)
        x = np.asarray(rgb) / 255
        x = colour(x) if s < 1 else x
        x = np.clip(np.clip((x - 0.5) * c + 0.5, 0, 1) * b, 0, 1)
        return (colour(x) if s >= 1 else x) * 255

    def render_one(video, name, **kw):
        out = os.path.join(d, name + ".mp4")
        kw = {"layout": "full", "aspect": "16:9", **kw}
        engine.render_clip(video, 0, 3, out, engine.RenderOpts(track="off", hw_encode=False, crf=8, **kw), words=[])
        return out

    def bars(path):
        p = picture(path, 960, 540)
        return [p[270, i * 160 + 80] for i in range(len(COLOURS))]

    plain = render_one(src, "plain")
    before = bars(plain)
    for look in render.LOOKS:
        got, v = bars(render_one(src, look, look=look)), render.look_values(render.RenderOpts(look=look))
        worst = max(float(np.abs(g - browser(b, v)).max()) for g, b in zip(got, before))
        check(f"{look}: the export's colours are the preview's (within what 8-bit video can hold)", worst <= 7, f"{worst:.1f} of 255 apart")
    a, b = bars(render_one(src, "tv", look="bright")), bars(render_one(full, "pc", look="bright"))
    check("a full-range recording comes out the same", max(float(np.abs(x - y).max()) for x, y in zip(a, b)) <= 5, (a, b))
    for lay in LAYOUTS:
        got = {}
        for look in ("none", "punchy"):
            out = render_one(src, f"{lay}_{look}", layout=lay, aspect="9:16", look=look)
            p = engine.probe(out)
            got[look] = (round(p["duration"], 1), p["width"], p["height"], frames(out))
        check(f"{lay}: same length, size and frame count", got["none"] == got["punchy"], got)
    out = os.path.join(d, "text.mp4")
    engine.render_clip(src, 0, 3, out, engine.RenderOpts(layout="full", track="off", hw_encode=False, look="bw", caption_motion="none",
                                                         caption_color="#FF2020", caption_style="pop"),
                       words=[{"start": 0.2, "end": 2.8, "word": "COLOUR"}])
    p = picture(out, 540, 960)
    red = (p[..., 0] > 180) & (p[..., 1] < 90)
    check("black and white leaves the captions their colour", int(red.sum()) > 200, int(red.sum()))
    rest = p[:400]
    check("and the picture has none", float(np.abs(rest[..., 0] - rest[..., 1]).max()) <= 4)

    # ------------------------------------------------------------ Save picture
    import locations
    import stills
    srv, url = server.start(7994)
    server.projects["still1"] = {"video": src, "workdir": d, "title": "A stream", "clips": [], "gems": []}

    def api(path, body):
        req = urllib.request.Request(url + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as res:
                return res.status, json.load(res)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    ask = {"pid": "still1", "t": 1.0, "title": 'He said: "what?"', "opts": {"look": "none"}}
    st, one = api("/api/still", ask)
    path = os.path.join(one.get("folder", ""), one.get("name", ""))
    check("saved, full size, named after the clip", st == 200 and os.path.isfile(path) and '"' not in one["name"]
          and (engine.probe(path)["width"], engine.probe(path)["height"]) == (960, 540), one)
    check("in a folder of its own, apart from the projects", one["folder"] == os.path.join(locations.path("projects"), stills.FOLDER))
    apart = max(float(np.abs(x - y).max()) for x, y in zip(bars(path), bars(src)))
    check("the picture's colours are the video's", apart <= 5, f"{apart:.1f} of 255 apart")
    import studio
    api("/api/open_folder", {"folder": one["folder"], "name": one["name"]})
    check("Show in folder shows it", ("reveal", path) in studio.opened, studio.opened)
    st, two = api("/api/still", ask)
    check("the same moment again: a second file", st == 200 and two["name"] != one["name"] and os.path.isfile(path), two)
    st, late = api("/api/still", dict(ask, t=999, title="", opts={"look": "bw", "look_amount": 100}))
    check("past the end: the last picture", st == 200 and late["name"].startswith("A stream"), late)
    px = picture(os.path.join(late["folder"], late["name"]), 960, 540)
    check("with the clip's look", float(np.abs(px[..., 0] - px[..., 1]).max()) <= 6)
    check("nothing half-made is left", not [f for f in os.listdir(one["folder"]) if ".part" in f])
    server.projects["still2"] = {"video": os.path.join(d, "gone.mp4"), "workdir": d, "title": "", "clips": [], "gems": []}
    st, bad = api("/api/still", dict(ask, pid="still2"))
    check("a video that's gone: said, not crashed", st == 500 and "couldn't be saved" in bad.get("error", ""), bad)
    check("a closed video: said so", api("/api/still", dict(ask, pid="nope"))[0] == 404)
    server.SHUTTING_DOWN[0] = True
    srv.shutdown()
else:
    print("SKIPPED the rendered checks: FFmpeg isn't on PATH")

print("FAILED: " + ", ".join(failures) if failures else "PASSED")
os._exit(1 if failures else 0)
