"""
YouTube videos (5.19.0): a watermark of their own (Settings › Watermark › On YouTube videos: the clips' one, its own, or
none, and on Export VOD and Segments too when asked), and the YouTube edit of a clip without captions or a title drawn
on it. The rendering itself has its own tests; this checks what each render is asked for.

  python tests/test_youtube_watermark.py
"""

from __future__ import annotations

import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_ytwm_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_ytwm_w_")
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


import exports  # noqa: E402
import render  # noqa: E402
import server  # noqa: E402
import vodexport  # noqa: E402

MINE = {"on": True, "marks": [{"kind": "text", "text": "@mine"}]}
YT = [{"kind": "text", "text": "@mine_yt", "pos": "br"}]
texts = lambda w: [m["text"] for m in (w or {}).get("marks", [])] if (w or {}).get("on") else []  # noqa: E731

# ---- the setting
p = exports.load()
check("same as clips, and not on Export VOD and Segments, until changed", p["yt_watermark"] == {"mode": "same", "marks": [], "long": False},
      p["yt_watermark"])
exports.save({"yt_watermark": {"mode": "own", "marks": YT + [{"kind": "text", "text": ""}], "long": "yes"}})
y = exports.load()["yt_watermark"]
check("kept checked: its layers cleaned, long only when true", y["mode"] == "own" and [m["text"] for m in y["marks"]] == ["@mine_yt"]
      and y["marks"][0]["pos"] == "br" and y["long"] is False, y)
exports.save({"yt_watermark": {"mode": "sideways"}})
check("an unknown choice is the clips' watermark", exports.load()["yt_watermark"]["mode"] == "same")

# ---- which watermark a YouTube video gets
for mode, want in (("same", ["@mine"]), ("own", ["@mine_yt"]), ("none", [])):
    exports.save({"watermark": MINE, "yt_watermark": {"mode": mode, "marks": YT}})
    check(f"{mode}: {want or 'no watermark'}", texts(exports.youtube_watermark(MINE)) == want, exports.youtube_watermark(MINE))
exports.save({"yt_watermark": {"mode": "own", "marks": []}})
check("its own with no layers: none", texts(exports.youtube_watermark(MINE)) == [])

# ---- the YouTube edit of a clip
folder = tempfile.mkdtemp(prefix="vc_ytwm_p_")
server.projects["p1"] = {"title": "Friday stream", "video": "", "workdir": folder, "live": "", "clips": []}
exports.save({"watermark": MINE, "yt_watermark": {"mode": "own", "marks": YT}})
clip = {"id": 1, "start": 0.0, "end": 20.0, "title": "Huge clutch", "post": "lol"}
tk = server.queue_add("p1", dict(clip), {"captions": True})
yt = server.queue_add("p1", dict(clip), {"captions": True}, platform="youtube", made=True)
check("the TikTok edit keeps the clips' watermark, captions and title", texts(tk["export"]["watermark"]) == ["@mine"]
      and tk["opts"]["captions"] is True and not tk.get("no_title"), (tk["export"]["watermark"], tk["opts"]))
check("the YouTube edit gets the YouTube watermark", texts(yt["export"]["watermark"]) == ["@mine_yt"], yt["export"]["watermark"])
check("and no captions or title drawn on it", yt["opts"]["captions"] is False and yt["no_title"] is True, yt["opts"])
check("its title is still its title, for YouTube", yt["title"] == "Huge clutch")
auto = server.queue_add("p1", dict(clip, start=30.0, end=50.0), {"captions": True}, platform="youtube")
check("the YouTube edit made on its own (YouTube too) has none either", auto["opts"]["captions"] is False and auto["no_title"])
no = server.queue_add("p1", dict(clip, start=60.0, end=80.0, no_watermark=True), {}, platform="youtube", made=True)
check("Remove watermark on the YouTube edit: none", texts(no["export"]["watermark"]) == [])
exports.save({"yt_watermark": {"mode": "none", "marks": YT}})
off = server.queue_add("p1", dict(clip, start=90.0, end=110.0), {}, platform="youtube", made=True)
check("None: the YouTube edit has no watermark", texts(off["export"]["watermark"]) == [])

# ---- Export VOD and Segments
info = {"vcodec": "h264", "width": 1920, "height": 1080}
exports.save({"yt_watermark": {"mode": "own", "marks": YT, "long": False}})
o = vodexport.clean_options({}, 3600)
check("not on Export VOD unless asked: the picture is still copied", o["marks"] == [] and vodexport.can_copy(o, info))
exports.save({"yt_watermark": {"mode": "own", "marks": YT, "long": True}})
o = vodexport.clean_options({}, 3600)
check("asked: Export VOD gets the YouTube watermark", [m["text"] for m in o["marks"]] == ["@mine_yt"], o["marks"])
check("and its picture is made again (a watermark can't go on a copied picture)", not vodexport.can_copy(o, info))
ro = vodexport.render_opts(server, o, info)
check("drawn by the renderer", [m["text"] for m in render.marks_of(ro)] == ["@mine_yt"], render.marks_of(ro))
check("Export VOD says so", vodexport.view(server)["watermark"] is True)
exports.save({"yt_watermark": {"mode": "same", "marks": YT, "long": True}})
check("same as clips: the clips' watermark on Export VOD", [m["text"] for m in vodexport.clean_options({}, 60)["marks"]] == ["@mine"])
exports.save({"yt_watermark": {"mode": "none", "marks": YT, "long": True}})
check("None: nothing on Export VOD", vodexport.clean_options({}, 60)["marks"] == [] and vodexport.view(server)["watermark"] is False)

print("\nall passed" if not failures else f"\n{len(failures)} FAILED: {failures}")
sys.exit(1 if failures else 0)
