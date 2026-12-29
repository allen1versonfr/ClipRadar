"""
Unit tests for YouTube videos without chat (ytextra): Most replayed, timestamped comments, YouTube
captions and chapters are read from yt-dlp-shaped data, turned into ranking signals that put clips
where viewers rewatch and point, give titles from comments, and stay out of the way when a video
has none of them.

  python tests/test_ytextra.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import dataclasses

import numpy as np  # noqa: E402

import engine  # noqa: E402
import ytextra as Y  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


DUR = 600.0
# yt-dlp's heatmap: 100 segments, value 0-1, a bump at 300-330 s
heat = [{"start_time": i * 6.0, "end_time": (i + 1) * 6.0, "value": 1.0 if 50 <= i <= 54 else 0.2 + 0.02 * (i % 3)}
        for i in range(100)]
INFO = {"duration": DUR, "language": "en", "heatmap": heat,
        "chapters": [{"start_time": 0, "end_time": 280, "title": "Intro"}, {"start_time": 280, "end_time": 600, "title": "Boss fight"}],
        "comments": [{"text": "4:20 when the dog walked in 😂", "like_count": 3, "author_id": "a1", "parent": "root"},
                     {"text": "the dog walked in at 4:21 lmao", "like_count": 0, "author_id": "a2", "parent": "root"},
                     {"text": "4:22 the dog walked in", "like_count": 1, "author_id": "a3", "parent": "root"},
                     {"text": "4:20 yes", "like_count": 0, "author_id": "a4", "parent": "reply-of-a1"},
                     {"text": "0:00 intro 1:00 setup 2:00 fight 3:00 boss 4:00 end", "like_count": 50, "author_id": "a5",
                      "parent": "root"},
                     {"text": "9:99 nope, 59:00 too late", "like_count": 0, "author_id": "a6", "parent": "root"},
                     {"text": "great video", "like_count": 900, "author_id": "a7", "parent": "root"}]}

# ---- reading
d = Y.from_info(INFO)
check("Most replayed: 100 segments read", len(d.get("heatmap", [])) == 100)
check("chapters read", [c[2] for c in d["chapters"]] == ["Intro", "Boss fight"])
check("timestamps: m:ss and h:mm:ss", Y.timestamps("at 4:20 and 1:02:03") == [260.0, 3723.0])
check("timestamps: invalid seconds and past the end are ignored", Y.timestamps("9:99 and 59:00", DUR) == [])
cs = Y.comments_from_info(INFO, DUR)
check("comments: one entry per timestamp, replies and chapter lists left out",
      sorted((c[0], c[2]) for c in cs) == [(260.0, "a1"), (261.0, "a2"), (262.0, "a3")], cs)
check("comments: the timestamp is taken out of the text", cs[0][1] == "when the dog walked in 😂", cs[0][1])
check("no heatmap or chapters: nothing made up", Y.from_info({"duration": 10}).get("heatmap") is None)

# captions: automatic (timed words) and uploaded (one line per event)
auto = {"events": [{"tStartMs": 1000, "dDurationMs": 2000, "segs": [{"utf8": "no"}, {"utf8": " way", "tOffsetMs": 400},
                                                                    {"utf8": " dude", "tOffsetMs": 900}]},
                   {"tStartMs": 3000, "segs": [{"utf8": "\n"}]},
                   {"tStartMs": 4000, "dDurationMs": 1000, "segs": [{"utf8": "[Music]"}]}]}
w = Y.caption_words(auto)
check("automatic captions keep each word's time", [(x["word"], x["start"]) for x in w] == [("no", 1.0), ("way", 1.4), ("dude", 1.9)], w)
check("[Music] and empty lines are dropped", all(x["word"] != "[Music]" for x in w))
check("every word ends before the next starts", all(a["end"] <= b["start"] + 1e-9 for a, b in zip(w, w[1:])))
manual = {"events": [{"tStartMs": 10000, "dDurationMs": 3000, "segs": [{"utf8": "I can't believe that worked"}]}]}
mw = Y.caption_words(manual)
check("uploaded captions: the line's words spread over its time", len(mw) == 5 and mw[0]["start"] == 10.0
      and 12.3 < mw[-1]["start"] < 12.5, [(x["word"], x["start"]) for x in mw])
tracks = {"language": "en",
          "subtitles": {"en-GB": [{"ext": "vtt", "url": "v"}, {"ext": "json3", "url": "manual"}]},
          "automatic_captions": {"en-orig": [{"ext": "json3", "url": "auto"}]}}
check("uploaded captions are preferred to automatic ones", Y.caption_track(tracks) == ("manual", False))
check("automatic captions in the video's own language otherwise",
      Y.caption_track(dict(tracks, subtitles={})) == ("auto", True))
check("no captions: none", Y.caption_track({"language": "en"}) is None)

# ---- signals
n = 601
rp = Y.replay_signal(d, n)
check("Most replayed signal peaks where viewers rewatch", rp is not None and float(rp[310]) == 1.0 and float(rp[100]) < 0.1,
      (rp[310] if rp is not None else None, rp[100] if rp is not None else None))
check("a flat graph gives no signal", Y.replay_signal({"heatmap": [[i, i + 6, 0.5] for i in range(0, 600, 6)]}, n) is None)
d["comments"] = cs
sig, people = Y.comment_signal(d, n)
check("three commenters pointing at 4:20 make a signal there", sig is not None and sig[263] > 0.3 and people[263] == 3,
      (sig[263] if sig is not None else None, people[263] if people is not None else None))
lone, _ = Y.comment_signal({"comments": [[100.0, "lol", "x", 0]]}, n)
check("one commenter alone is weak", lone is not None and float(lone.max()) <= 0.13, float(lone.max()))
check("a commenter counts once per moment", Y.comment_signal({"comments": [[100.0, "a", "x", 0], [101.0, "b", "x", 0]]}, n)[1][102] == 1)

ct = Y.comment_title(d, 255, 290)
check("comments agreeing on a phrase title the clip", ct == 'Comments: "The dog walked in"', ct)
check("no comments in the window: no title", Y.comment_title(d, 0, 100) == "")
check("chapter at a time", Y.chapter_at(d, 300) == "Boss fight" and Y.chapter_at(d, 10) == "Intro")

# ---- captions as a signal (4.39): a vlog without chat, where loudness barely moves
bleep = Y.caption_words({"events": [{"tStartMs": 0, "dDurationMs": 2000, "segs": [
    {"utf8": "what"}, {"utf8": " the", "tOffsetMs": 300}, {"utf8": " [\xa0__\xa0]", "tOffsetMs": 600}, {"utf8": " bro", "tOffsetMs": 900}]}]})
check("a swear YouTube hid is one word, not three", [x["word"] for x in bleep] == ["what", "the", "[__]", "bro"], bleep)


def said(lines):
    """Caption words: (start, sentence) with 0.3 s a word."""
    out = []
    for t, text in lines:
        for k, word in enumerate(text.split()):
            out.append({"start": t + 0.3 * k, "end": t + 0.3 * k + 0.25, "word": word})
    return out


flat = lambda chat: engine.Analysis(DUR, np.zeros(int(DUR) + 1, np.float32), np.zeros(int(DUR) + 1, np.float32), chat, True)  # noqa: E731
plain_lines = [(t, "so then we went over to the next place and looked around for a while there.") for t in range(10, 590, 8)]
vlog = said(sorted(plain_lines + [(402, "Bro, no way!")], key=lambda x: x[0]))
cap = Y.caption_signal(flat(False), vlog)
check("a line that lands stands out in the captions", cap is not None and float(cap[402]) > 0.5 and float(cap[200]) == 0.0,
      None if cap is None else (float(cap[402]), float(cap[200])))
check("captions where every line is alike give no signal", Y.caption_signal(flat(False), said(plain_lines)) is None)
with_chat = Y.apply(flat(True), {"words": vlog})
check("with chat, captions don't rank (chat already does)", with_chat.captions is None)
no_chat = Y.apply(flat(False), {"words": vlog})
no_chat.combine(60)
check("without chat, the line is where the score peaks", 398 <= int(np.argmax(no_chat.score)) <= 410, int(np.argmax(no_chat.score)))
check("no chat: graded on the scale it can reach", engine.strength(no_chat, 2.0) > engine.strength(with_chat, 2.0) >= 40,
      (engine.strength(no_chat, 2.0), engine.strength(with_chat, 2.0)))

# ---- cuts on YouTube's captions (4.39): words with no gaps, and >> where someone else speaks
turns = Y.caption_words({"events": [{"tStartMs": 0, "dDurationMs": 3000, "segs": [
    {"utf8": "no"}, {"utf8": " way", "tOffsetMs": 300}, {"utf8": " >>", "tOffsetMs": 600}, {"utf8": " yes", "tOffsetMs": 600},
    {"utf8": " way", "tOffsetMs": 900}]}]})
check(">> isn't a word", [x["word"] for x in turns] == ["no", "way", "yes", "way"], [x["word"] for x in turns])
check(">> marks the next word as someone else speaking", [bool(x.get("turn")) for x in turns] == [False, False, True, False])
import gems  # noqa: E402

check("someone else speaking ends a sentence", [s["text"] for s in gems.sentences(turns)] == ["no way", "yes way"],
      [s["text"] for s in gems.sentences(turns)])
# back to back, as YouTube times them: each word ends where the next starts
gapless = said([(100, "we went to the hotel and checked in."), (102.4, "Then we got the massage."), (104.2, "It was great.")])
for a, b in zip(gapless, gapless[1:]):
    a["end"] = b["start"]
a2, b2 = engine.refine_with_words(100.0, 103.5, 101, gapless)
next_one = next(w for w in gapless if w["word"] == "It")
check("an end moved to the sentence's end doesn't run into the next one", abs(b2 - next_one["start"]) < 0.01, (b2, next_one))
a3, _ = engine.refine_with_words(102.7, 106, 104, gapless)
check("a start moved back doesn't take the end of the sentence before", abs(a3 - 102.4) < 0.01, a3)
check("cuts already on sentences stay put", engine.refine_with_words(a2, b2, 101, gapless) == (a2, b2))

# ---- two moments of one scene, a few seconds apart: one clip when the captions say it's talk, two when it's only loud
def two_moments(captioned):
    an = flat(False)
    s = np.zeros(int(DUR) + 1, np.float32)
    s[200:206] = 5.0
    s[222:228] = 5.0
    an.score = s
    an.captions = np.zeros(int(DUR) + 1, np.float32) if captioned else None
    return engine.pick_clips(an, count=0, min_len=15, max_len=120)


check("one scene told across a pause is one clip", len(two_moments(True)) == 1, [(c.start, c.end) for c in two_moments(True)])
check("without captions, two loud moments stay two clips", len(two_moments(False)) == 2, [(c.start, c.end) for c in two_moments(False)])

# ---- ranking: a talking-head video (flat sound, no chat); Most replayed and comments decide
if shutil.which("ffmpeg"):
    tmp = tempfile.mkdtemp(prefix="vc_yt_")
    vid = os.path.join(tmp, "upload.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=gray:size=320x180:rate=10:duration={int(DUR)}",
                    "-f", "lavfi", "-i", f"anoisesrc=color=pink:amplitude=0.05:duration={int(DUR)}:seed=5",
                    "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", vid], check=True)
    plain = engine.analyze_cached(tmp, vid, [], events=False)
    top_plain = engine.pick_clips(plain, count=3)
    Y.save(tmp, dict(d, words=[]))
    an = engine.analyze_cached(tmp, vid, [], events=False)
    top = engine.pick_clips(an, count=3, chat=[], chat_delay=6)
    peaks = [round(c.peak) for c in top]
    check("with Most replayed and comments, the top clip is the rewatched moment",
          top and 255 <= top[0].peak <= 335, (peaks, [c.reason for c in top]))
    check("its reason says why", top and ("replayed" in top[0].reason or "comments point here" in top[0].reason), top and top[0].reason)
    check("the chapter is named in the reason", any("Boss fight" in c.reason for c in top), [c.reason for c in top])
    check("without them, the same video ranks by sound only (no change for other sources)",
          not any(255 <= c.peak <= 335 for c in top_plain[:1]) or len(top_plain) == 0, [round(c.peak) for c in top_plain])
    os.remove(Y.path(tmp))
    again = engine.analyze_cached(tmp, vid, [], events=False)
    check("a video without youtube.json gets no YouTube signals", again.replay is None and again.comments is None)
else:
    print("[skip] no ffmpeg here: ranking not checked")

# 5.40.0: signed in, yt-dlp couldn't work out the video's formats and -J failed: every video lost its comments
import json as _json  # noqa: E402
import procjob  # noqa: E402

calls = []


class _Done:
    def __init__(self, code, out):
        self.returncode, self.stdout, self.stderr = code, out, ""


def _fake_run(cmd, **kw):
    calls.append(cmd)
    if "--cookies-from-browser" in cmd:
        return _Done(1, "null")                     # "Requested format is not available"
    return _Done(0, _json.dumps({"comments": [{"text": "1:05 he fell off the chair", "parent": "root", "author_id": "a"}]}))


_old_run, _old_which = procjob.run, engine.which
procjob.run, engine.which = _fake_run, (lambda name: "yt-dlp.exe")
try:
    got = Y.fetch_comments("https://www.youtube.com/watch?v=x", 600.0, cookie_args=["--cookies-from-browser", "firefox"])
finally:
    procjob.run, engine.which = _old_run, _old_which
check("comments are read whatever formats the video offers", calls and all("--ignore-no-formats-error" in c for c in calls), calls)
check("nothing with the browser's cookies: read again without them, and the timestamp is found",
      len(calls) == 2 and "--cookies-from-browser" not in calls[1] and got and got[0][0] == 65, (len(calls), got))

# 5.45.0: comments read but none with a time: the log says so (it said nothing)
said: list = []
procjob.run, engine.which = (lambda cmd, **kw: _Done(0, _json.dumps({"comments": [{"text": "great stream", "parent": "root",
                                                                                   "author_id": "a"}] * 3}))), (lambda name: "yt-dlp.exe")
try:
    none_ = Y.fetch_comments("https://www.youtube.com/watch?v=x", 600.0, said.append)
finally:
    procjob.run, engine.which = _old_run, _old_which
check("5.45.0: comments with no time in them: said", not none_ and said == ["Read 3 comments: none mentions a time in the video."], said)

# ---- 6.48.0: a video without chat is ranked by what viewers go back to (vlogrank, issue 206)
import detect  # noqa: E402
import vlogrank as VR  # noqa: E402


def vlog(comments=(), quiet=None, n=1200, has_chat=False, words=True):
    """20 minutes of someone talking, a loud moment every 90 s; quiet: seconds where nobody speaks."""
    rng = np.random.default_rng(4)
    ev = {k: np.zeros(n, np.float32) for k in ("laugh", "scream", "cheer", "speech", "music")}
    sound = rng.normal(0, .6, n).astype(np.float32)
    for t in range(60, n - 60, 90):
        sound[t:t + 6] += 2.5
    a = engine.Analysis(float(n), np.zeros(n, np.float32), sound, has_chat, True, events=ev,
                        weights={})
    said_ = [{"start": t + k / 3, "end": t + (k + 1) / 3, "word": "word"} for t in range(n) for k in range(3)
             if not (quiet and quiet[0] <= t < quiet[1])] if words else []
    d = {"comments": [list(c) for c in comments], "words": said_, "duration": float(n)}
    Y.apply(a, d)
    a.combine(0)
    return a, d


plain, _ = vlog()
told, d_ = vlog([(700.0, "this part", "u", 0)], (690, 730))
place = lambda x: float((x < x[700:712].max()).mean())  # noqa: E731
check("vlog: where a comment points and the talking stops ranks higher than its sound alone",
      place(told.score) > .98 and place(told.score) > place(told.heard) + .01, (place(told.score), place(told.heard)))
check("vlog: the clip is there", any(c.start <= 712 and c.end >= 700 for c in engine.pick_clips(told, 5)),
      [(c.start, c.end) for c in engine.pick_clips(told, 5)])
check("vlog: its clips are cut by the sound, so they aren't longer",
      engine.smart_bounds(told, 705)[:2] == engine.smart_bounds(dataclasses.replace(told, score=told.heard, heard=None), 705)[:2])
m0, m1 = VR._moments(told.heard, 20, 36), VR._moments(told.score, 20, 36)
check("vlog: the best moments have the scores the best moments had", np.allclose(m0[:8], m1[:8], atol=.05), (m0[:8], m1[:8]))
check("vlog: the parts still add up to the score", abs(sum(detect.breakdown(told, 705).values()) - told.score[705]) < .2,
      (detect.breakdown(told, 705), told.score[705]))
for why, a_ in (("with chat", vlog(has_chat=True)[0]), ("without captions", vlog(words=False)[0])):
    check(f"{why}: ranked as before", a_.rewatch is None and a_.heard is None)

# Long edited uploads use the same path. Keep sparse captions and chat-driven streams out.
for seconds in (3601, 4240, 5 * 3600):
    extended, long_data = vlog(n=seconds)
    check(f"vlog: handles {seconds} seconds end to end", extended.rewatch is not None
          and len(extended.rewatch) == seconds and np.isfinite(extended.score).all()
          and bool(engine.pick_clips(extended, 3)))
check("vlog: chat stays on stream ranking at five hours", VR.curve(dataclasses.replace(extended, has_chat=True), long_data) is None)
long_data["words"] = long_data["words"][:VR.MIN_WORDS * 5]
check("vlog: too little speech for five hours", VR.curve(extended, long_data) is None)
check("vlog: longer than five hours keeps the prior ranking", vlog(n=18001)[0].rewatch is None)

unpunctuated = [{"start": i / 3, "end": (i + 1) / 3, "word": "word"} for i in range(900)]
for pos, token in enumerate(("wait", "what", "actually", "no", "shot"), 450):
    unpunctuated[pos]["word"] = token
flat_track = Y.caption_signal(flat(False), unpunctuated)
check("vlog: one continuous caption can still have a reaction", flat_track is not None
      and flat_track[150:157].max() == 1 and not flat_track[15:120].any())
check("vlog: scoring leaves the imported words alone", len(unpunctuated) == 900 and unpunctuated[450]["word"] == "wait")
signal = np.zeros(120, np.float32)
signal[70:80] = 1
context = VR.rank(np.zeros(120), None, signal)
check("vlog: a timestamp supports setup and payoff nearby", context[55] > 0 and context[90] > 0 and not context[10])
check("vlog: no replay or timestamps leaves the model order alone", VR.rank(extended.rewatch, None) is extended.rewatch)
check("vlog: graph visible keeps its order", np.array_equal(VR.rank(np.zeros(120), signal, signal),
                                                         VR.rank(np.zeros(120), signal)))

# A graph plateau should name a single moment. Its neighbours can have louder sound.
base = np.zeros(12, np.float32)
graph = np.array([0, 0, .1, 0, .9, .9, .9, .9, 0, .5, 0, 0], np.float32)
check("vlog: distinct replay highs, flat top counted once", np.flatnonzero(VR.rank(base, graph)).tolist() == [6, 9])
check("vlog: ranking leaves the fallback intact", not base.any())
scene, meta = vlog(quiet=(470, 476))
meta["chapters"] = [[0, 500, "Setup"], [500, 1200, "Next"]]
meta["heatmap"] = [[i, i + 12, .95 if i == 480 else .1] for i in range(0, 1200, 12)]
Y.apply(scene, meta)
scene.combine(0)
check("vlog: the replay centre gets a pick even without a loud moment",
      engine.pick_clips(scene, 1)[0].peak == 486)
check("vlog: the next line after a pause and the chapter are scene breaks", scene.scene_cuts == [0, 476, 500, 1200])
check("vlog: keep setup and payoff inside the scene", VR.scene_bounds(scene.scene_cuts, 469, 507, 486, 15, 45) == (476, 500))
check("vlog: a short scene cannot override the minimum", VR.scene_bounds(scene.scene_cuts, 469, 507, 486, 30, 45) == (469, 507))
fixed = engine.pick_clips(scene, 1, length=22)[0]
check("vlog: fixed length still applies", fixed.end - fixed.start == 22)
check("vlog: a graph without highs leaves the model order alone",
      np.array_equal(VR.rank(scene.rewatch, np.zeros(1200)), scene.rewatch))
scene.combine(0, {"replay": 0})
fallback, _ = vlog(quiet=(470, 476))
Y.apply(fallback, {**meta, "heatmap": []})
fallback.combine(0)
check("vlog: turning replay off removes its anchor", np.allclose(scene.score, fallback.score))
check("vlog: a subclip has its own scene times", scene.part(450, 550).scene_cuts == [0, 26, 50, 100])
same = np.zeros(300, np.float32)
check("nothing to tell apart: nothing breaks, nothing is made up", np.isfinite(VR.reorder(same, same)).all() and not VR.reorder(same, same).any())

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
