"""
What a clip's picture shows (6.32.0, visual.py): a real gun, smoking or vaping, nudity.

  python tests/test_visual.py

The models are swapped for a stand-in (visual.LOOKER): how well they see is in docs/audits/picture-check-2026-12-31.md.
The frames are taken from a real video with FFmpeg when FFmpeg is there.
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import threading

DATA = tempfile.mkdtemp(prefix="vc_visual_")
os.environ["CLIPRADAR_DATA"] = DATA
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import numpy as np  # noqa: E402

import checkflow  # noqa: E402
import performance  # noqa: E402
import render_queue  # noqa: E402
import safety  # noqa: E402
import visual  # noqa: E402

fails = []
OFF = dict(safety.DEFAULTS)
CFG = dict(OFF, picture=True)


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f"  ({detail})" if not ok else ""))
    if not ok:
        fails.append(name)


# ---------------------------------------------------------------- what's in one frame
check("a real gun", visual.judge({"gun": 2.1, "smoke": 0.0}) == {"gun"})
check("nearly a gun isn't one", visual.judge({"gun": 1.9, "smoke": 0.0}) == set())
check("smoking", visual.judge({"gun": -3.0, "smoke": 1.9}) == {"smoke"})
check("a drawn or game character isn't near nudity", visual.near_nudity({"nude": 0.6, "game": 0.1})
      and not visual.near_nudity({"nude": 0.5, "game": 0.4}) and not visual.near_nudity({"nude": 0.1, "game": 0.0}))
check("the descriptions ship with the app, the ones nudity needs among them",
      visual._shipped("visual_prompts.npz") is not None and {"nude", "game"} <= set(visual._load_groups()[1]))
kinds, weights, bias = visual._load_heads()
check("so does the classifier, a row for each kind it has a limit for", set(kinds) == set(visual.LIMITS)
      and weights.shape == (len(kinds), visual._load_groups()[0].shape[1]) and bias.shape == (len(kinds),), weights.shape)
toward = weights[kinds.index("gun")] / np.linalg.norm(weights[kinds.index("gun")])
found = visual.objects(np.stack([-toward, toward]))["gun"]
check("a gun in one of a frame's squares is enough", abs(found - visual.objects(toward[None])["gun"]) < 0.01 and found > visual.LIMITS["gun"], found)


def looked(real):
    """The frames as in_pairs() sees them, and which ones it looked at. real: what each one shows."""
    asked = []
    return visual.in_pairs(len(real), lambda i, kinds: asked.append(i) or real[i] & kinds), sorted(asked)


check("nothing in a clip: only every other frame is looked at", looked([set()] * 6)[1] == [0, 2, 4])
check("beside a hit, the ones between are too", looked([set(), set(), {"gun"}, set(), set(), set()])[1] == [0, 1, 2, 3, 4])
same = True
some = [set(), {"gun"}, {"nude"}, {"gun", "nude"}]
for n in range(4 ** 6):                     # every way 6 frames can show two kinds, and the first 5 of them
    real = [some[n >> 2 * i & 3] for i in range(6)]
    same = same and all(visual.merge(looked(r)[0], 0, 2) == visual.merge(r, 0, 2) for r in (real, real[:5]))
check("and the flags are the same as looking at every frame", same)


class Net:
    """A model that answers with fixed numbers."""
    def __init__(self, out):
        self.out, self.asked = out, 0

    def run(self, _names, _inputs):
        self.asked += 1
        return [np.array([self.out], np.float32)]


def two_models(marqo, levels):
    nets = {"visual_nudity.onnx": Net(marqo), "visual_levels.onnx": Net(levels)}
    visual._sessions.update(nets)
    try:
        return visual.nudity([np.zeros((visual.NUDE, visual.NUDE, 3), np.uint8)] * 3), nets["visual_levels.onnx"].asked
    finally:
        visual._sessions.clear()


check("nudity needs both nudity models", two_models([5, 0], [0, 0, 0, 5]) == (True, 1), two_models([5, 0], [0, 0, 0, 5]))
check("bare arms and legs aren't nudity (white clothes in a white room were)", two_models([5, 0], [0, 0, 5, 1]) == (False, 1))
check("the second isn't asked when the first says no", two_models([0, 5], [0, 0, 0, 5]) == (False, 0))

# ---------------------------------------------------------------- frames in a row
G, N = {"gun"}, set()
check("one odd frame isn't flagged", visual.merge([N, G, N, G, N], 0, 2) == [])
check("two in a row are, from the first to the end of the last",
      visual.merge([N, G, G, N], 100, 2) == [{"start": 102, "end": 106, "kind": "gun"}], visual.merge([N, G, G, N], 100, 2))
check("up to the clip's last frame", visual.merge([N, G, G], 0, 2) == [{"start": 2, "end": 6, "kind": "gun"}])
check("two things at once are two flags", len(visual.merge([{"gun", "smoke"}] * 2, 0, 2)) == 2)

# ---------------------------------------------------------------- the check
SEEN = [{"start": 3.0, "end": 7.0, "kind": "gun"}, {"start": 9.0, "end": 13.0, "kind": "nude"}]
res = safety.scan([], cfg=CFG, visual=SEEN)
check("a gun is violence, nudity is sexual and serious", [(f["cat"], f["severity"], f["source"]) for f in res["flags"]]
      == [("violence", 2, "picture"), ("sexual", 3, "picture")] and res["level"] == "high", res)
check("off until it's switched on", not safety.DEFAULTS["picture"] and not safety.scan([], cfg=OFF, visual=SEEN)["flags"])
check("a kind of flag that's switched off stays off", [f["cat"] for f in safety.scan(
    [], cfg=dict(CFG, categories=dict(CFG["categories"], violence=False)), visual=SEEN)["flags"]] == ["sexual"])
check("switching it doesn't bring back flags you dismissed", safety.rules_sig(OFF) == safety.rules_sig(CFG))
check("the setting is kept", safety.save_config({"picture": True})["picture"] is True
      and safety.save_config({"picture": False})["picture"] is False)
st = safety.public_config()["picture_state"]
check("Settings is told it isn't downloaded, and how big it is", st["ready"] is False and st["mb"] == 209, st)

d = {"id": "c1", "start": 100.0, "end": 130.0, "title": "", "post": "", "words": [],
     "visual": {"span": [100.0, 130.0], "v": visual.VERSION, "seen": [{"start": 110.0, "end": 114.0, "kind": "gun"},
                                                                     {"start": 90.0, "end": 95.0, "kind": "smoke"}]}}
flags = checkflow.check(d, CFG)["flags"]
check("Review: what's inside the clip is flagged, from the clip's start", [(f["start"], f["text"]) for f in flags] == [(10.0, "a real gun")], flags)
f = flags[0]
check("Review: it can only be cut around", set(f["fixes"]) == {"cut_end", "cut_start"}, f["fixes"])
check("Review: it says where", "in the picture at 0:10" in checkflow.describe(f), checkflow.describe(f))
checkflow.apply_fix(d, f["fp"], "cut_end", CFG)
check("End the clip before it: before the frame it may have started in", d["end"] == 107.85, d["end"])
it = {"id": "i", "start": 100.0, "end": 130.0, "title": "t", "safety": {"level": res["level"], "flags": res["flags"]}}
check("a post keeps it, to learn from if it's taken down", "violence" in str(performance.clip_info(it).get("flags")),
      performance.clip_info(it))

# ---------------------------------------------------------------- rendering: looked at alongside the encode
safety.save_config({"picture": True})
q = {"id": "q1", "start": 0.0, "end": 20.0, "title": "", "safety": {"level": "low", "flags": [
    {"cat": "profanity", "severity": 1, "source": "speech", "text": "f***"}] * 20}}


def look():
    q["visual"] = {"span": [0.0, 20.0], "v": visual.VERSION, "seen": [{"start": 4.0, "end": 8.0, "kind": "nude"}]}


render_queue._screen_jobs["q1"] = threading.Thread(target=look)
render_queue._screen_jobs["q1"].start()
render_queue._screen_done(q)
check("after the encode it joins the clip's check, which then holds the clip", q["safety"]["level"] == "high"
      and q["safety"]["flags"][0]["source"] == "picture" and len(q["safety"]["flags"]) == 20, q["safety"])
safety.save_config({"picture": False})

# ---------------------------------------------------------------- the download
src = os.path.join(DATA, "from")
os.makedirs(src)
real = dict(visual.MODELS)
good = b"m" * 1_100_000
with open(os.path.join(src, "m"), "wb") as fh:
    fh.write(good)
with open(os.path.join(src, "bad"), "wb") as fh:
    fh.write(b"x" * 1_100_000)
url = lambda n: "file://" + ("" if src.startswith("/") else "/") + src.replace(os.sep, "/") + "/" + n  # noqa: E731
sha = hashlib.sha256(good).hexdigest()
visual.MODELS = {"a.onnx": ([url("bad")], sha, 1)}
visual.download_soon()
for t in threading.enumerate():
    if t.name == "visual-download":
        t.join(30)
check("a damaged download is thrown away, and Settings says so", visual.model_path("a.onnx") is None
      and "damaged" in visual.state()["error"] and os.listdir(visual._folder()) == [], visual.state())
visual.MODELS = {"a.onnx": ([url("none"), url("bad"), url("m")], sha, 1)}
visual.download_soon()
for t in threading.enumerate():
    if t.name == "visual-download":
        t.join(30)
st = visual.state()
check("the next place is tried when one fails; then it's ready", st["ready"] and not st["error"] and not st["downloading"], st)
visual.MODELS = real

# ---------------------------------------------------------------- a real video
check("not downloaded: nothing's looked at", visual.ensure({"start": 0, "end": 4}, "x.mp4", CFG) is None)
ff = shutil.which("ffmpeg")
if ff:
    vid = os.path.join(DATA, "v.mp4")
    subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:size=320x180:rate=10:duration=5", "-f", "lavfi", "-i",
                    "testsrc=size=320x180:rate=10:duration=5", "-filter_complex", "[0][1]concat", "-g", "200", "-sc_threshold", "0",
                    "-pix_fmt", "yuv420p", vid], check=True)
    seen = []

    def looker(frames):
        seen.append(frames)
        return [{"smoke"} if i in (1, 2) else set() for i in range(len(frames))]
    visual.LOOKER = looker
    clip = {"start": 1.0, "end": 9.0}
    got = visual.ensure(clip, vid, CFG)
    check("a frame every 2 s of the clip is looked at", len(seen[0]) == 4, len(seen[0]))
    whole, squares = seen[0][0]
    check("whole, and as three squares", whole.shape == (256, 256, 3) and [s.shape for s in squares] == [(384, 384, 3)] * 3)
    check("in the right colours", whole[128, 128, 0] > 200 and whole[128, 128, 1] < 60, str(whole[128, 128]))
    check("with few keyframes, the frames between are read", not np.array_equal(seen[0][0][0], seen[0][3][0]))
    check("what's seen comes back in stream time", got == [{"start": 3.0, "end": 7.0, "kind": "smoke"}], got)
    seen.clear()
    visual.ensure(clip, vid, CFG)
    check("not looked at again for the same start and end", not seen)
    clip["end"] = 7.0
    visual.ensure(clip, vid, CFG)
    check("looked at again once it's trimmed", len(seen) == 1)
    seen.clear()
    check("not when it's switched off", visual.ensure({"start": 0, "end": 4}, vid, OFF) is None and not seen)

    def broken(frames):
        raise RuntimeError("no memory")
    visual.LOOKER = broken
    check("a model that fails: nothing, and the check goes on", visual.ensure({"start": 0, "end": 4}, vid, CFG) is None)
    visual.LOOKER = None
else:
    print("skip a real video: no FFmpeg")

shutil.rmtree(DATA, ignore_errors=True)
print(f"\n{'FAILED' if fails else 'PASSED'}: {len(fails)} failure(s)")
sys.exit(1 if fails else 0)
