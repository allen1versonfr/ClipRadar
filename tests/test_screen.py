"""
The text on screen (5.29.0, screen.py) and words written to get past a filter (safety.norm, spaced-out letters).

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
check("switching it changes the rules (flags looked at again)", safety.rules_sig(CFG) != safety.rules_sig(dict(CFG, screen=False)))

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

print(f"\n{'FAILED' if fails else 'PASSED'}: {len(fails)} failure(s)")
sys.exit(1 if fails else 0)
