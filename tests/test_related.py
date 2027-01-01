"""
Which long video a Short links to (6.69.0, related.py): the uploaded segment it's in, else a compilation it's in, else the
stream's full VOD; only videos on your own channel; your pick kept, also by a scheduled post; and what's said when YouTube
has no such field.

  python tests/test_related.py
"""

from __future__ import annotations

import datetime
import json
import os
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_WORK"] = WORK = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import ledger  # noqa: E402
import locations  # noqa: E402
import performance  # noqa: E402
import poster  # noqa: E402
import related  # noqa: E402
import schedule  # noqa: E402
import seglearn  # noqa: E402
import segments  # noqa: E402
import youtube_auto  # noqa: E402
import ytclips  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


locations.project_roots = lambda: [WORK]


def folder(name, **meta):
    wd = os.path.join(WORK, name)
    os.makedirs(wd, exist_ok=True)
    with open(os.path.join(wd, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(dict({"title": name, "duration": 7200.0, "source": f"https://www.twitch.tv/videos/{name}"}, **meta), f)
    return wd


vod = folder("111")
export = folder("export", local=True, source="e/111 (full VOD).mp4", cleaned_from=vod)
other = folder("222")
at = [time.time() - 9000]


def upload(vid, kind, wd="", how="youtube_dialog", auto="published", **extra):
    """An upload as Segments, Compilations and Export VOD keep one."""
    at[0] += 60
    it = performance.external_item(os.path.join(WORK, vid + ".mp4"), kind, "Title " + vid, 600, wd)
    it.update(yt={"auto": auto}, **extra)
    performance.track(it, "youtube", f"https://youtu.be/{vid}", how, at[0])
    return it


def clip(start=1000.0, wd=vod, **extra):
    return dict({"id": "c1", "status": "done", "platform": "tiktok", "workdir": wd, "start": start, "end": start + 30, "title": "Clip",
                 "opts": {"aspect": "9:16"}}, **extra)


links = {"moments": [], "spots": []}


class Ledger:
    """The ledger's answer to where a linked moment is."""
    def execute(self, sql, args):
        return type("R", (), {"fetchone": lambda s: dict(links["spots"]).get(args[0])})()

    def close(self):
        pass


ledger._read_conn = lambda: Ledger()
ledger._moments_of = lambda c, *a: list(links["moments"])

check("nothing uploaded: no match, and nothing to pick", related.match(clip()) == "" and related.options() == [])
upload("fullvodAAAA", "vod", export)
check("only the full VOD is up (exported from this stream): that one", related.match(clip()) == "fullvodAAAA", related.match(clip()))
check("another stream's clip isn't linked to it", related.match(clip(wd=other)) == "")
upload("compilBBBBB", "compilation", moments=[7, 8])
links["moments"] = [8]
check("a compilation it's in goes before the full VOD", related.match(clip()) == "compilBBBBB")
links["moments"] = [9]
check("... one it isn't in doesn't", related.match(clip()) == "fullvodAAAA")
links["moments"] = [8]
upload("segmentCCCC", "segment", vod, parts=[[900, 1100], [1200, 1500]])
upload("segmentDDDD", "segment", vod, parts=[[3000, 4000]])
upload("segmentEEEE", "segment", other, parts=[[0, 7200]])
check("the segment with its moment in it goes first", related.match(clip()) == "segmentCCCC", related.match(clip()))
check("... from the stream's export too: its times are the same", related.match(clip(wd=export)) == "segmentCCCC")
check("... the right one of several", related.match(clip(3500)) == "segmentDDDD")
check("a clip in a stretch cut out of the segment isn't in it", related.match(clip(1135)) == "compilBBBBB", related.match(clip(1135)))
check("one that only touches its end isn't either", related.match(clip(1490)) == "compilBBBBB", related.match(clip(1490)))
links.update(moments=[8, 80], spots=[(80, (vod, 3500.0, 3530.0))])
live = os.path.join(WORK, "live_1")
check("clipped live: found by the same moment in the VOD, at its time there", related.match(clip(20, wd=live)) == "segmentDDDD", related.match(clip(20, wd=live)))
# 6.71.0: no such link between the two: the saved stream names the live session it's from
saved = folder("333", live_dir=live, vod_gaps=[[100, 50]])
upload("segmentLLLL", "segment", saved, parts=[[0, 200]])
upload("segmentMMMM", "segment", saved, parts=[[400, 500]])
links.update(moments=[90], spots=[(90, (live, 460.0, 490.0))])
check("clipped live: in the stream saved from that session, at the ledger's time less the missing piece",
      related.match(clip(20, wd=live)) == "segmentMMMM", related.match(clip(20, wd=live)))
links.update(spots=[(90, (live, 300.0, 330.0))])
check("... never by the time in its own short video", related.match(clip(20, wd=live)) == "", related.match(clip(20, wd=live)))
links.update(moments=[8], spots=[])

# the export's folder is gone: told by the minute in its file's name
began = datetime.datetime(2026, 12, 14, 21, 7, 40)
gone = folder("live_2", live=True, streamer="Some_One", started_at=began.timestamp())
named = performance.external_item(os.path.join(WORK, "some_one stream 12∕14∕2026 907 PM (full VOD).mp4"), "vod", "That night", 600)
named["yt"] = {"auto": "published"}
performance.track(named, "youtube", "https://youtu.be/namedNNNNNN"[:28], "youtube_dialog", at[0])
links.update(moments=[], spots=[])
check("a full VOD whose folder is gone: by its streamer and the minute it began", related.match(clip(wd=gone)) == "namedNNNNNN", related.match(clip(wd=gone)))
check("... and no other stream's clip", related.match(clip(wd=folder("live_3", live=True, streamer="Some_One", started_at=began.timestamp() + 60))) == "")
links.update(moments=[8], spots=[])

# its edit is gone: the stretch Segments learned under that name, if it's as long as the file
kept = seglearn._load
seglearn._load = lambda: {"records": {"a": {"workdir": other, "segments": [{"start": 8000, "end": 8600, "name": "title  learnedOOOO"}]},
                                      "b": {"workdir": export, "segments": [{"start": 8000, "end": 8601, "name": "Title learnedOOOO"}, {"start": 9000, "end": 9100, "name": "Title learnedPPPP"}]}}}
upload("learnedOOOO", "segment", export)
upload("learnedPPPP", "segment", export)
check("a segment whose edit is gone: where it was learned to be", related.match(clip(8100)) == "learnedOOOO", related.match(clip(8100)))
check("... not one of another length", related.match(clip(9010)) == "compilBBBBB", related.match(clip(9010)))
seglearn._load = kept
twice = upload("learnedPPPP", "segment", vod, parts=[[9500, 9900]])
performance._load()["posts"]["youtube:learnedPPPP"]["duration"] = 100.0
check("an upload that was given another video's link, by its length: not offered", "learnedPPPP" not in {o["id"] for o in related.options()})

# a segment uploaded before its stretches were kept: from its edit's last export
old = upload("segmentFFFF", "segment", vod)
real = segments._load
segments._load = lambda: [{"id": "e1", "last_export": {"files": [{"path": old["path"], "parts": [[5000, 5100]]}]}}]
check("an older upload's stretches come from its edit's last export", related.match(clip(5010)) == "segmentFFFF")
it = segments._segment_item(type("S", (), {"projects": {}}), segments._load()[0], old["path"], "T", "")
check("... and are kept with it from its next upload", it["parts"] == [[5000, 5100]], it)
segments._load = real

# ---- only your own channel's, and only what can be watched
upload("pastedGGGGG", "vod", other, how="pasted")
check("a pasted link is never offered: nothing says whose it is", "pastedGGGGG" not in {o["id"] for o in related.options()} and related.match(clip(wd=other)) == "segmentEEEE")
posts = performance._load()["posts"]
posts["youtube:segmentCCCC"]["account"], posts["youtube:pastedGGGGG"]["account"] = "youtube:me", "youtube:someone"
check("... nor once its page says it's another channel's", "pastedGGGGG" not in {o["id"] for o in related.options()})
posts["youtube:pastedGGGGG"]["account"] = "youtube:me"
check("... it is once its page says it's on your channel", "pastedGGGGG" in {o["id"] for o in related.options()})
for state in ("ready", "scheduled", "failed"):
    upload("draftHHHHHH", "segment", vod, auto=state, parts=[[0, 7200]])
    check(f"an upload that's {state} can't be watched yet: not offered", "draftHHHHHH" not in {o["id"] for o in related.options()})
posts["youtube:draftHHHHHH"]["snaps"] = [{"views": 3}]
check("... it is once its views were read", "draftHHHHHH" in {o["id"] for o in related.options()})
performance._load()["external"].pop(next(k for k, x in performance._load()["external"].items() if x["title"] == "Title draftHHHHHH"))

# ---- your pick
c = clip()
v = related.view(c)
check("Exports: the match filled in, the newest first to pick from, with their titles", v["related"] == v["match"] == "segmentCCCC" and v["short"]
      and v["options"][-1] == {"id": "fullvodAAAA", "title": "Title fullvodAAAA", "kind": "vod"}, v)
related.pick(c, "fullvodAAAA")
check("another one picked: that one", related.chosen(c)["id"] == "fullvodAAAA")
related.pick(c, "")
check("None picked: no link, whatever matches", related.chosen(c) is None and related.view(c)["related"] == "")
for bad in ("notmineIIII", "https://youtu.be/segmentCCCC"):
    try:
        related.pick(c, bad)
        check("a video that isn't yours is refused", False, bad)
    except ValueError:
        check("a video that isn't yours is refused, and the pick stays", c["related"] == "")
check("a pick that's gone since is no link, not another video", related.chosen(clip(related="notmineIIII")) is None)
check("the 16:9 edit, a wide clip and one over 3 minutes aren't Shorts: no link",
      not any(related.chosen(x) for x in (clip(platform="youtube"), clip(opts={"aspect": "16:9"}), clip(end=1181.0))))

# ---- scheduled: it keeps what was shown
schedule.save({"agreed": 1.0, "platforms": {"shorts": {"on": True, "times": ["19:00"], "per_day": 2, "gap_min": 60}}})
FakeS = type("S", (), {"queue": [], "queue_lock": threading.RLock(), "save_queue_soon": staticmethod(lambda *a: None), "job_step": staticmethod(lambda j: lambda s: None),
                       "job_check": staticmethod(lambda j: lambda: None), "jobs": {}})
a, b, none = clip(), clip(100, wd=other + "x", learn_key=""), clip(related="")
links["moments"] = []
for x in (a, b, none):
    poster.schedule_post(FakeS, x, "shorts", at=poster.now() + 86400, force=True)
check("scheduled for Shorts: the match is kept with the post", a.get("related") == "segmentCCCC", a.get("related"))
check("... without a match it's looked for when it's posted, and None stays None", "related" not in b and none["related"] == "")
upload("segmentJJJJ", "segment", vod, parts=[[900, 1100]])
check("... a video uploaded later doesn't change it", related.chosen(a)["id"] == "segmentCCCC" and related.match(clip()) == "segmentJJJJ")

# ---- what the upload is given, and what's said after
sent = []
answer = {"published": True, "related": "set"}
youtube_auto.upload_youtube = lambda path, title, desc, url, step, check=None, opts=None: sent.append(opts) or dict(answer)


def go(x):
    ytclips.upload_now(FakeS, {"id": "j"}, x, ytclips.prepare_upload(FakeS, x, {"id": "j"}, True), quiet=True)
    return x["yt"].get("related_note")


check("the upload gets the pick", go(a) == "" and sent[-1]["related"]["id"] == "segmentCCCC", sent[-1])
check("None: the upload isn't asked for one, and nothing is said", go(none) is None and "related" not in sent[-1], sent[-1])
answer["related"] = "missing"
first, again = go(clip()), go(clip())
check("no such field in YouTube Studio: said once", "advanced features" in first and again == "", (first, again))
answer["related"] = "set"
go(clip())
answer["related"] = "missing"
check("... and again only if it had been there since", "advanced features" in go(clip()))
answer["related"] = "not listed"
check("a video YouTube doesn't offer is said for each Short", go(clip()) and "Title segment" in go(clip()))
real_match = related.match
related.match = lambda x: 1 / 0
x = clip()
check("the finder failing never stops an upload, nor scheduling", go(x) is None and x["yt"]["auto"] == "published"
      and poster.schedule_post(FakeS, clip(), "shorts", at=poster.now() + 90000, force=True)["state"] == "scheduled")
related.match = real_match

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
