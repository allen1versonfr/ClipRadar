"""
The text on screen (5.28.0, screen.py) and words written to get past a filter (safety.norm, spaced-out letters).

  python tests/test_screen.py

Windows' text reader is swapped for a stand-in (screen.READER); the frames are taken from a real video with FFmpeg
when FFmpeg is there.
"""
import os
import shutil
import subprocess
import sys
import tempfile

os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_screen_")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import checkflow  # noqa: E402
import performance  # noqa: E402
import safety  # noqa: E402
import screen  # noqa: E402
import takedowns  # noqa: E402

fails = []
CFG = dict(safety.DEFAULTS)


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""))
    if not ok:
        fails.append(name)


def words(text):
    return [{"start": i * 0.4, "end": i * 0.4 + 0.3, "word": w} for i, w in enumerate(text.split())]


def cats(text, **kw):
    return sorted({f["cat"] for f in safety.scan(words(text), cfg=CFG, **kw)["flags"]})


# ---------------------------------------------------------------- written to get past a filter
check("a fancy font is read as letters", cats("𝐟𝐮𝐜𝐤 this") == ["profanity"])
check("full-width letters", cats("ｆｕｃｋ this") == ["profanity"])
check("circled letters", cats("ⓕⓤⓒⓚ") == ["profanity"])
check("a Cyrillic lookalike letter", cats("fuсk that") == ["profanity"])          # the с is Cyrillic
check("Greek lookalikes", cats("сοcaine") == ["drugs"])
check("accents are dropped", cats("fûck") == ["profanity"])
check("a hidden zero-width space", cats("f\u200buck") == ["profanity"])
check("spaced-out letters", cats("just k y s bro") == ["harassment"])
check("spaced-out swearing", cats("what the f u c k") == ["profanity"])
r = safety.scan(words("go k y s now"), cfg=CFG)
check("... flagged across the letters", r["flags"][0]["first"] == 1 and r["flags"][0]["last"] == 3, r["flags"])
check("ordinary single letters aren't joined into a flag", cats("i am a b c player") == [], cats("i am a b c player"))
check("plain words stay plain", cats("café naïve résumé") == [])

# ---------------------------------------------------------------- merging lines across frames
frames = [["Follow @nova", "x"], ["Follow @nova", "KYS loser"], ["Follow @nova"], [], ["Follow @nova"]]
m = screen.merge(frames, 100.0, 2.0)
check("a line on frames in a row is one line, first to last", m[0] == {"start": 100.0, "end": 106.0, "text": "Follow @nova"}, m)
check("... and again when it comes back", sum(1 for x in m if x["text"] == "Follow @nova") == 2, m)
check("a line too short to say anything is left out", not any(x["text"] == "x" for x in m))
check("a line on one frame", {"start": 102.0, "end": 104.0, "text": "KYS loser"} in m, m)

# ---------------------------------------------------------------- the check reads them
lines = [{"start": 3.0, "end": 5.0, "text": "chat: just kys lol"}, {"start": 0, "end": 30, "text": "KILLS 12 AMMO 30/120"},
         {"start": 8.0, "end": 10.0, "text": "score 5551234567 pts"}, {"start": 8.0, "end": 10.0, "text": "call 555-123-4567"},
         {"start": 12.0, "end": 14.0, "text": "free robux at shady dot com"}]
r = safety.scan([], cfg=CFG, screen=lines)
by = {f["text"]: f for f in r["flags"]}
check("a flag from the screen says when it shows", any(f["source"] == "screen" and f["cat"] == "harassment" and f["start"] == 3.0
                                                       for f in r["flags"]), r["flags"])
check("a game's HUD isn't flagged", not any("KILLS" in f["text"] or "AMMO" in f["text"] for f in r["flags"]))
check("a scoreboard's digits aren't a phone number", not any(f["text"] == "5551234567" for f in r["flags"]), list(by))
check("a phone number written like one is", any(f["cat"] == "personal" and f["source"] == "screen" for f in r["flags"]), list(by))
check("a scam on screen", any(f["cat"] == "scams" for f in r["flags"]))
check("reading the screen switched off: nothing from it",
      not safety.scan([], cfg=dict(CFG, screen=False), screen=lines)["flags"])
check("switching it doesn't bring back flags you dismissed", safety.rules_sig(CFG) == safety.rules_sig(dict(CFG, screen=False)))

# 5.39.0: swearing on screen couldn't be muted; it was chat, captions, or text read out
def screen_flags(lines, said=None):
    return [f for f in safety.scan(said or [], cfg=CFG, screen=lines)["flags"] if f["source"] == "screen"]


check("swearing written on screen isn't flagged (it can't be muted, and no platform acts on it)",
      not screen_flags([{"start": 2.0, "end": 4.0, "text": "WE FUCKING KINDA CAN TELL"}]))
said = [{"start": 5.0 + i * 0.3, "end": 5.2 + i * 0.3, "word": w}
        for i, w in enumerate("the pill contained mdma and ecstasy".split())]
check("captions of what's said aren't flagged again from the screen (the speech flag can be muted)",
      not screen_flags([{"start": 4.0, "end": 8.0, "text": "The pill contained MDMA and ecstasy"}], said))
check("... but the same words on screen with nothing said are",
      any(f["cat"] == "drugs" for f in screen_flags([{"start": 4.0, "end": 8.0, "text": "The pill contained MDMA and ecstasy"}])))
chat = [{"start": 6.0, "end": 8.0, "text": "KidViciousTV:"}, {"start": 6.0, "end": 8.0, "text": "peak. Like gambling unless youre rich."},
        {"start": 6.0, "end": 8.0, "text": "outlavv: he needs to gamble"}]
check("a chat overlay's gambling talk isn't flagged, wrapped lines included", not screen_flags(chat), screen_flags(chat))
check("a hate slur or self-harm in chat still is",
      any(f["cat"] == "harassment" for f in screen_flags([{"start": 1.0, "end": 3.0, "text": "zed_99: just kys"}])))
check("a screenshot's file name with a date isn't a phone number",
      not screen_flags([{"start": 1.0, "end": 3.0, "text": "Screenshot 2026-11-25 015429"}]))
check("nor a clock and a date", not screen_flags([{"start": 1.0, "end": 3.0, "text": "12/09/2026 11:47 PM"}]))

# through Review's check: the clip's own lines, with times from its start; fixes that fit; one fingerprint per moment
d = {"id": "c1", "start": 100.0, "end": 130.0, "title": "", "post": "", "words": [],
     "screen": {"span": [100.0, 130.0], "lines": [{"start": 110.0, "end": 112.0, "text": "sieg heil"},
                                                  {"start": 90.0, "end": 95.0, "text": "kys"}]}}
res = checkflow.check(d, CFG)
f = next(x for x in res["flags"] if x["source"] == "screen")
check("Review: the screen line inside the clip is flagged, from the clip's start", f["start"] == 10.0 and f["cat"] == "extremism",
      res["flags"])
check("Review: a line before the clip isn't", len([x for x in res["flags"] if x["source"] == "screen"]) == 1)
check("Review: on screen, it can't be bleeped, only cut around", "mute" not in f["fixes"] and "cut_start" in f["fixes"]
      and "cut_end" in f["fixes"], f["fixes"])
check("Review: it says it's on screen", "on screen at 0:10" in checkflow.describe(f), checkflow.describe(f))
check("Review: the fingerprint says on screen, at its moment", f["fp"].startswith("screen|extremism|") and f["fp"].endswith("|110.0"), f["fp"])
checkflow.apply_fix(d, f["fp"], "cut_end", CFG)
check("End the clip before it: before the frame it may have shown on", d["end"] == round(100.0 + 10.0 - screen.EVERY - 0.15, 3), d["end"])

# a post keeps it, and it's learned from
it = {"id": "i", "start": 100.0, "end": 130.0, "title": "t", "screen": d["screen"]}
check("a post keeps the clip's text on screen", performance.clip_info(it)["screen"] == "sieg heil", performance.clip_info(it))
check("learning reads the text on screen", "shadyskins" in takedowns.text_of({"clip": {"screen": "go to shadyskins"}}))

# ---------------------------------------------------------------- reading a real video
check("not here: no reader, nothing read", screen.read("x.mp4", 0, 10) is None or screen.READER is not None)
ff = shutil.which("ffmpeg")
if ff:
    tmp = tempfile.mkdtemp(prefix="cr_screen_vid_")
    vid = os.path.join(tmp, "v.mp4")
    subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10:duration=9", "-pix_fmt",
                    "yuv420p", vid], check=True)
    seen = []
    screen.READER = lambda paths: (seen.append(list(paths)), [["sieg heil"] if i == 2 else ["Follow me"] for i in range(len(paths))])[1]
    got = screen.read(vid, 1.0, 9.0)
    check("a frame every 2 s of the clip is read", len(seen[0]) == 4, seen)
    check("its lines come back in stream time", {"start": 5.0, "end": 7.0, "text": "sieg heil"} in got, got)
    clip = {"start": 1.0, "end": 9.0}
    check("ensure: read and kept on the clip", screen.ensure(clip, vid, CFG) and clip["screen"]["span"] == [1.0, 9.0])
    seen.clear()
    screen.ensure(clip, vid, CFG)
    check("ensure: not read again for the same start and end", not seen)
    clip["end"] = 7.0
    screen.ensure(clip, vid, CFG)
    check("ensure: read again once the clip is trimmed", len(seen) == 1)
    seen.clear()
    check("ensure: not when it's switched off", screen.ensure({"start": 0, "end": 4}, vid, dict(CFG, screen=False)) is None and not seen)
    screen.READER = lambda paths: None
    check("a reader that fails: nothing, and the check goes on", screen.ensure({"start": 0, "end": 4}, vid, CFG) is None)
    screen.READER = None
    shutil.rmtree(tmp, ignore_errors=True)
else:
    print("skip reading a real video: no FFmpeg")

# ---------------------------------------------------------------- rendering: read alongside the encode, not before it
import threading  # noqa: E402
import time  # noqa: E402
from ci_slack import limit  # noqa: E402  (6.12.2: room for a slow CI machine)

import render_queue  # noqa: E402

it = {"id": "q1", "start": 0.0, "end": 20.0, "title": "", "safety": {"level": "low", "flags": [
    {"cat": "profanity", "severity": 1, "source": "speech", "text": "f***"}]}}


def slow_read():
    time.sleep(0.3)
    it["screen"] = {"span": [0.0, 20.0], "lines": [{"start": 4.0, "end": 6.0, "text": "sieg heil"}]}


t0 = time.time()
render_queue._screen_jobs["q1"] = threading.Thread(target=slow_read)
render_queue._screen_jobs["q1"].start()
check("the render isn't held up while the screen is read", time.time() - t0 < limit(0.1))
render_queue._screen_done(it)
check("after the encode, what was on screen joins the clip's check", it["safety"]["level"] == "high"
      and [f["source"] for f in it["safety"]["flags"]] == ["speech", "screen"], it["safety"])
check("... and the job is done with", "q1" not in render_queue._screen_jobs)
render_queue._screen_done(it)
check("nothing read alongside: nothing changes", len(it["safety"]["flags"]) == 2)
stuck = threading.Event()
render_queue._screen_jobs["q2"] = threading.Thread(target=stuck.wait, daemon=True)
render_queue._screen_jobs["q2"].start()
it2 = {"id": "q2", "start": 0.0, "end": 5.0, "safety": {"level": "clean", "flags": []}}
t0 = time.time()
render_queue._screen_done(it2, wait=0.2)
check("a reading that hangs is given up on, and the clip is left as it was", time.time() - t0 < limit(1) and it2["safety"]["level"] == "clean")
stuck.set()

# ---------------------------------------------------------------- Windows' own text reader, for real (on Windows)
if sys.platform == "win32" and screen.available():
    try:
        from PIL import Image, ImageDraw, ImageFont
        folder = tempfile.mkdtemp(prefix="cr_ocr_")
        img = Image.new("RGB", (900, 200), "white")
        try:
            font = ImageFont.truetype("arial.ttf", 64)
        except OSError:
            font = ImageFont.load_default()
        ImageDraw.Draw(img).text((30, 60), "FREE ROBUX TODAY", fill="black", font=font)
        img.save(os.path.join(folder, "f0001.png"))
        Image.new("RGB", (900, 200), "white").save(os.path.join(folder, "f0002.png"))
        got = screen._read_windows(folder)
        if got is None:
            print("skip Windows' text reader: no OCR language on this PC")
        else:
            check("Windows' text reader reads a frame's words", any("ROBUX" in x.upper() for x in got[0]), got)
            check("... and a blank frame has none", len(got) == 2 and got[1] == [], got)
        shutil.rmtree(folder, ignore_errors=True)
    except ImportError:
        print("skip Windows' text reader: no Pillow")
else:
    print("skip Windows' text reader: not Windows")

print(f"\n{'FAILED' if fails else 'PASSED'}: {len(fails)} failure(s)")
sys.exit(1 if fails else 0)
