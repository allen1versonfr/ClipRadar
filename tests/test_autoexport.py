"""
Export when saved (5.18.0, autoexport.py): a live stream saved whole is exported on its own once it's saved, its songs
erased or muted. Export VOD's jobs are made up here (they have their own tests in test_vodexport.py); what's real is the
list, the order the jobs are started in, and what the export is asked for.

  python tests/test_autoexport.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_autoexp_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_autoexp_w_")
sys.path.insert(0, os.path.join(HERE, "..", "src"))

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


import autoexport  # noqa: E402
import autopilot_steps  # noqa: E402
import vodexport  # noqa: E402

autoexport.POLL = 0.01

# ---- the choices
c = autoexport.clean({"on": True, "music": "mute", "words": "bleep", "size": "720", "quality": "nope", "everywhere": False,
                      "youtube": True, "junk": 1})
check("choices are checked, anything unknown is the default", c == {"on": True, "music": "mute", "everywhere": False,
      "claim_check": True, "words": "bleep", "size": "720", "quality": "balanced", "youtube": True, "segments": False}, c)
check("5.33.0: Then suggest segments is off unless turned on", autoexport.clean({"segments": True})["segments"] is True
      and autoexport.clean({"segments": "yes"})["segments"] is False)
check("off unless turned on, and nothing sent is the defaults", autoexport.clean(None) == autoexport.DEFAULTS
      and autoexport.clean({"on": "yes"})["on"] is False)


# ---- a made-up Export VOD
class S:
    SHUTTING_DOWN = [False]
    WORKROOT = os.environ["CLIPRADAR_WORK"]
    projects: dict = {}
    jobs: dict = {}


started = []        # (what, body) in the order Export VOD was asked
answers = {"scan": None, "named": 1.0, "everywhere": 1.0, "flags": None, "export": "done", "recognise": True}


def job(kind, status="done", result=None, error=None):
    j = {"id": f"j{len(S.jobs)}", "kind": kind, "status": status, "result": result, "error": error}
    S.jobs[j["id"]] = j
    return j


def fake_open(S_, wd, video, title, remember=True):
    S.projects["p1"] = {"video": video, "workdir": wd, "title": title}
    started.append(("open", title))
    return "p1"


def fake_scan(S_, pid, recognise_only=False, everywhere=False):
    what = "everywhere" if everywhere else "recognise" if recognise_only else "scan"
    started.append((what, None))
    answers["scan"] = dict(answers["scan"] or {"spans": SPANS}, **({"everywhere": 1.0} if everywhere else {"named": 1.0}))
    j = job(what, "done")
    S.projects[pid]["copyright_job"] = j["id"]
    return j


def fake_words(S_, pid, body):
    started.append(("words", body))
    answers["flags"] = {"flags": [], "stale": False}
    return job("words")


def fake_export(S_, pid, body):
    started.append(("export", body))
    j = job("export", answers["export"], {"path": "C:/out/x (full VOD).mp4"} if answers["export"] == "done" else None,
            "No space left" if answers["export"] == "error" else None)
    S.projects[pid]["vodexport_job"] = j["id"]
    return j


SPANS = [{"start": 10.0, "end": 40.0}, {"start": 100.0, "end": 130.0}, {"start": 200.0, "end": 210.0}]
vodexport.open_known = fake_open
vodexport.load_scan = lambda pr: answers["scan"]
vodexport._can_recognise = lambda: answers["recognise"]
vodexport.start_scan = fake_scan
vodexport.load_flags = lambda pr: answers["flags"]
vodexport.start_words = fake_words
vodexport.start_export = fake_export
vodexport.suggested = lambda pr: ([(10.0, 40.0, "voice"), (100.0, 130.0, "mute")], [(5.0, 5.5)])
vodexport.suggested_songs = lambda pr: [(10.0, 40.0, "https://www.youtube.com/watch?v=song1234567")]
yt_calls = []
vodexport.to_youtube = lambda S_, pid, body: (yt_calls.append(body), {"job": job("youtube")["id"]})[1]

video = os.path.join(os.environ["CLIPRADAR_WORK"], "shroud stream 12-2-2026 8-00 PM.mp4")
open(video, "wb").close()
stop = threading.Event()


def go(choices, **k):
    started.clear()
    e = autoexport.add(video, os.path.join(S.WORKROOT, "wd1"), "shroud stream", choices, model="medium", **k)
    return autoexport.run(S, e, stop)


# a stream whose songs were all recognised while recording: nothing to scan, straight to the export
answers["scan"] = {"spans": SPANS, "named": 1.0, "everywhere": 1.0}
e = go({"on": True})
kinds = [w for w, _ in started]
check("with the songs found while recording, it's opened and exported, nothing scanned again", kinds == ["open", "export"], kinds)
body = started[-1][1]
check("the songs are erased as Export VOD suggests, a recognised one with its recording",
      body["music"] == [[10.0, 40.0, "voice", "https://www.youtube.com/watch?v=song1234567"], [100.0, 130.0, "mute"]], body["music"])
check("flagged words not checked: none muted", body["word_spans"] == [] and not any(w == "words" for w in kinds))
check("its size, quality, model and the YouTube check are the ones chosen", body["size"] == "source" and body["quality"] == "balanced"
      and body["whisper_model"] == "medium" and body["claim_check"] is True and body["captions"] == "off", body)
check("done, with where it went", e["state"] == "done" and e["out"].endswith("(full VOD).mp4"), e)
check("Export VOD shows it for that video", (autoexport.view_of(autoexport.for_video(os.path.join(S.WORKROOT, "wd1"))) or {}).get("state") == "done")

# songs not recognised yet, look everywhere on: both are done first, in that order
answers["scan"] = {"spans": SPANS, "named": 0, "everywhere": 0}
go({"on": True})
kinds = [w for w, _ in started]
check("songs not recognised yet: recognised, then looked for everywhere, then exported",
      kinds == ["open", "recognise", "everywhere", "export"], kinds)
answers["scan"] = {"spans": SPANS, "named": 0, "everywhere": 0}
go({"on": True, "everywhere": False})
check("without Look for songs everywhere, only recognised", [w for w, _ in started] == ["open", "recognise", "export"], started)
answers["scan"], answers["recognise"] = {"spans": SPANS, "named": 0, "everywhere": 0}, False
go({"on": True})
check("song recognition not installed: exported with what the scan heard", [w for w, _ in started] == ["open", "export"], started)
answers["recognise"] = True

# no scan at all (the sound model wasn't there while recording): the whole scan
answers["scan"] = None
go({"on": True})
check("no scan: the music is looked for first", [w for w, _ in started][:2] == ["open", "scan"], started)

# mute all music, flagged words bleeped
answers["scan"] = {"spans": SPANS, "named": 1.0, "everywhere": 1.0}
answers["flags"] = None
go({"on": True, "music": "mute", "words": "bleep", "size": "720", "quality": "high"})
kinds = [w for w, _ in started]
body = started[-1][1]
check("Mute all music: every music stretch the scan found is muted", body["music"] == [[s["start"], s["end"], "mute"] for s in SPANS], body["music"])
check("flagged words: heard first, with the captions model", "words" in kinds and started[kinds.index("words")][1]["whisper_model"] == "medium")
check("and the ones Settings › Content check mutes are bleeped", body["words"] == "bleep" and body["word_spans"] == [[5.0, 5.5]], body)
check("a new size with its quality", body["size"] == "720" and body["quality"] == "high")

# leave the music: nothing scanned, no music sent
answers["scan"] = None
go({"on": True, "music": "off"})
check("Leave it: no scan, no music changed", [w for w, _ in started] == ["open", "export"] and started[-1][1]["music"] == [], started)

# YouTube Studio after
answers["scan"] = {"spans": SPANS, "named": 1.0, "everywhere": 1.0}
yt_calls.clear()
e = go({"on": True, "youtube": True})
check("then put in YouTube Studio by Clip Radar's window, with the title Export VOD gives it", yt_calls == [{"auto": True, "publish": False}], yt_calls)
check("and it says Publish is yours", "publish it there" in e["note"], e["note"])

# 5.33.0: then suggest segments, in the background (clips first), on the saved stream once it's exported
seg_calls: list = []
seg_answer = {"status": "done"}


def fake_segfind(S_, pid, body):
    started.append(("segments", body))
    seg_calls.append(body)
    if seg_answer["status"] == "running":
        stop.set()                  # Clip Radar closing while they're being suggested
    return job("segfind", seg_answer["status"], {"parts": 7} if seg_answer["status"] == "done" else None,
               "Whisper broke" if seg_answer["status"] == "error" else None)


vodexport.start_segfind = fake_segfind
answers["scan"] = {"spans": SPANS, "named": 1.0, "everywhere": 1.0}
e = go({"on": True})
check("5.33.0: without Then suggest segments, none are suggested", "segments" not in [w for w, _ in started], started)
yt_calls.clear()
e = go({"on": True, "youtube": True, "segments": True})
kinds = [w for w, _ in started]
check("5.33.0: with it, segments are suggested after the export and YouTube Studio", kinds == ["open", "export", "segments"]
      and len(yt_calls) == 1, kinds)
check("... in the background, so clips go first", started[-1][1].get("background") is True, started[-1])
check("... and it says how many, and where", e["state"] == "done" and e.get("parts") == 7 and "7 segments suggested" in e["note"]
      and "publish it there" in e["note"] and (autoexport.view_of(e) or {}).get("parts") == 7, e)
seg_answer["status"] = "error"
e = go({"on": True, "segments": True})
check("... one that fails leaves the export done, and says to press Suggest segments", e["state"] == "done"
      and e["out"].endswith("(full VOD).mp4") and "press Suggest segments" in e["note"] and "Whisper broke" in e["note"], e)
# Clip Radar closed while the segments were being suggested: next time, only they are left (no second export)
seg_answer["status"] = "running"
started.clear()
e = autoexport.add(video, os.path.join(S.WORKROOT, "wd1"), "shroud stream", {"on": True, "segments": True})
e = autoexport.run(S, e, stop)
stop.clear()
check("... closed part way: put back on the list, the export kept", e["state"] == "queued" and e.get("exported") is True, e)
seg_answer["status"] = "done"
started.clear()
e = autoexport.run(S, e, stop)
check("... and next time only the segments are suggested, not exported again", [w for w, _ in started] == ["open", "segments"]
      and e["state"] == "done" and e.get("parts") == 7, (started, e))

# the export fails, or is cancelled on Export VOD
answers["export"] = "error"
e = go({"on": True})
check("a failed export says why", e["state"] == "failed" and "No space left" in e["note"], e)
answers["export"] = "cancelled"
e = go({"on": True})
check("cancelled on Export VOD: says it wasn't exported", e["state"] == "cancelled" and "Export VOD" in e["note"], e)
answers["export"] = "done"

# the saved stream is gone
gone = autoexport.add(os.path.join(S.WORKROOT, "nope.mp4"), S.WORKROOT, "x", {"on": True})
e = autoexport.run(S, gone, stop)
check("a saved stream that isn't there any more fails and says so", e["state"] == "failed" and "isn't there" in e["note"], e)

# waits for the songs still being recognised
done = threading.Event()
t = threading.Thread(target=lambda: done.wait(5), daemon=True)
t.start()
started.clear()
e = autoexport.add(video, os.path.join(S.WORKROOT, "wd2"), "late songs", {"on": True},
                   wait=lambda secs: (t.join(secs), not t.is_alive())[1])
check("one waiting for its songs says so", e["state"] == "waiting")
threading.Timer(0.3, done.set).start()
t0 = time.time()
e = autoexport.run(S, e, stop)
check("it's exported once the last songs are in", e["state"] == "done" and [w for w, _ in started][0] == "open"
      and time.time() - t0 >= 0.25, (e["state"], time.time() - t0))

# Don't export it, on Export VOD
e = autoexport.add(video, os.path.join(S.WORKROOT, "wd3"), "not this one", {"on": True},
                   wait=lambda secs: (autoexport.remove(e["id"]), False)[1])
try:
    autoexport.run(S, e, stop)
    stopped = False
except autoexport.Gone:
    stopped = True
check("Don't export it stops it before the next step", stopped and autoexport.for_video(os.path.join(S.WORKROOT, "wd3")) is None)

# kept between runs, with the finished ones trimmed
check("kept in autoexport.json", os.path.isfile(autoexport._file()) and len(autoexport.load()) >= 10)
for i in range(autoexport.KEEP_DONE + 5):
    autoexport._set(autoexport.add(video, S.WORKROOT, f"n{i}", {"on": True})["id"], state="done")
check("only the last finished ones are kept", len(autoexport.load()) == autoexport.KEEP_DONE, len(autoexport.load()))
q = autoexport.add(video, S.WORKROOT, "queued", {"on": True})
check("one still to do is next, even after a restart", (autoexport._next() or {}).get("id") == q["id"])
autoexport.remove(q["id"])


# ---- from a live session
class Sess:
    def __init__(self, vod, choices, merge=None):
        self.id, self.vod, self.songs_merge, self.logs = "lv1", vod, merge, []
        self.extra = {"auto_export": autoexport.clean(choices), "model": "small", "language": "en", "opts": {"hw_encode": False}}

    def log(self, m):
        self.logs.append(m)


autoexport.start = lambda S_: None     # the worker isn't needed: run() is tested above
r = autoexport.from_session(S, Sess({"state": "saved", "path": video, "title": "t"}, {"on": False}))
check("off: nothing", r[0] == "skipped")
s = Sess({"state": "failed", "path": ""}, {"on": True})
r = autoexport.from_session(S, s)
check("the whole stream wasn't saved: says there's nothing to export", r[0] == "skipped" and "wasn't saved" in s.logs[-1], s.logs)
merge = threading.Thread(target=lambda: time.sleep(0.2), daemon=True)
merge.start()
s = Sess({"state": "saved", "path": video, "title": "shroud stream"}, {"on": True, "music": "mute"})
s.songs_merge = merge
n = len(autoexport.load())
r = autoexport.from_session(S, s)
e = autoexport.load()[-1]
check("a saved stream is put on the list with the session's choices and captions model", r[0] == "ran" and len(autoexport.load()) == n + 1
      and e["choices"]["music"] == "mute" and e["language"] == "en" and e["hw_encode"] is False and e["session"] == "lv1", e)
check("waiting for the songs still being recognised", e["state"] == "waiting" and e["id"] in autoexport._waits)
autoexport.remove(e["id"])

# 6.64.0: Clip Radar closing in the middle of it: made the next time, not cancelled for good
answers["scan"] = {"spans": SPANS, "named": 1.0, "everywhere": 1.0}
real_export = vodexport.start_export


def closed(S_, pid, b):
    j = real_export(S_, pid, b)
    j["status"] = "cancelled"
    S.SHUTTING_DOWN[0] = True
    return j


vodexport.start_export = closed
e = go({"on": True})
S.SHUTTING_DOWN[0] = False
check("closed while exporting: it's waiting for the next start", e["state"] == "queued" and (autoexport._next() or {}).get("id") == e["id"], e)
vodexport.start_export = lambda *a: dict(real_export(*a), status="cancelled")
e2 = go({"on": True})
check("cancelled by you: it stays cancelled", e2["state"] == "cancelled", e2)
vodexport.start_export = real_export
autoexport.remove(e["id"])

names = [st.name for st in autopilot_steps.STEPS]
check("the session_ended step runs after Keep watching, and the worker starts with the app",
      names.index("auto_export") > names.index("keep_watching") and "auto_export_start" in names, names)
check("the step is on only with Export when saved on", autopilot_steps.auto_export_on(type("C", (), {"sess": s})()) is True
      and autopilot_steps.auto_export_on(type("C", (), {"sess": Sess({}, {"on": False})})()) is False)

print("\nall passed" if not failures else f"\n{len(failures)} FAILED: {failures}")
sys.exit(1 if failures else 0)
