"""
Open with the payoff (Moments › Clip): a vertical clip that starts with a second or two of its reaction, rewinds, then plays.

  - when the payoff is: what chat reacted to, the peak, or the strongest second left in a clip you made or trimmed
  - the teaser: 1.5 to 2.5 s, ends on the reaction, never in the middle of a word; the clip's tail is cut to fit, never the
    payoff; no teaser when the clip already opens with it, or it can't be cut or fitted
  - Exports: off unless asked, vertical clips only, never the 16:9 edit, and the post keeps whether it did
  - rendered (needs FFmpeg): the length, the order of the parts in picture and sound, captions and mutes in both places,
    and every way a clip gets its sound and framing

  python tests/test_payoff.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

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
import exports  # noqa: E402
import payoff  # noqa: E402
import performance  # noqa: E402
import render  # noqa: E402
import render_queue  # noqa: E402
import safety  # noqa: E402
import server  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def near(a, b, by=0.02):
    return a is not None and abs(a - b) <= by


def W(start, end, word="word"):
    return {"start": start, "end": end, "word": word}


def analysis_of(score=None, chat=(), audio=(), n=300):
    def track(at):
        x = np.zeros(n, np.float32)
        for t, v in at:
            x[t] = v
        return x
    return SimpleNamespace(score=track(score or ()), chat_z=track(chat), audio_z=track(audio), has_chat=bool(chat), has_events=False,
                           duration=float(n))


# ---------------------------------------------------------------- when the payoff is
loud = analysis_of([(130, 6.0), (110, 9.0), (118, 4.0)])
check("a moment's peak", payoff.second({"analysis": loud}, {"peak": 118.0}, 100, 140) == 118.0)
chat_led = analysis_of([(130, 6.0)], chat=[(130, 5.0)], audio=[(121, 4.0)])
check("led by chat: the loud bit chat reacted to", payoff.second({"analysis": chat_led}, {"peak": 130.0}, 100, 140) == 121.0)
check("... but never one outside the clip", payoff.second({"analysis": chat_led}, {"peak": 130.0}, 125, 140) == 130.0)
check("a quiet gem: its line, not a noise before it", payoff.second({"analysis": chat_led}, {"peak": 130.5, "kind": "gem"}, 100, 140) == 130.5)
check("trimmed away from its peak: the strongest second left", payoff.second({"analysis": loud}, {"peak": 118.0}, 120, 140) == 130.0)
check("one you made: the strongest second in it", payoff.second({"analysis": loud}, {"peak": 118.0, "manual": True}, 100, 140) == 110.0)
check("a live moment opened again without its analysis: its peak", payoff.second({}, {"peak": 18.0}, 0, 40) == 18.0)
check("nothing known, or nothing in it: none", payoff.second({}, {}, 0, 40) is None
      and payoff.second({"analysis": analysis_of()}, {"manual": True}, 0, 40) is None)

# ---------------------------------------------------------------- the teaser
t, why = payoff.plan(100, 140, 120.0, [], 60)
check("nobody talking: 2 s that end a second after the peak", t == {"a": 119.0, "b": 121.0, "end": 140.0} and not why, t)
talk = [W(117.0, 118.4, "wait"), W(118.6, 119.3, "for"), W(119.35, 120.2, "it"), W(120.25, 121.4, "nooo"), W(122.5, 123.0, "bro")]
t, _ = payoff.plan(100, 140, 120.0, talk, 60)
check("ends where the reaction's line ends", t and t["b"] == 121.4, t)
check("starts between words, 1.5 to 2.5 s before", t and 1.5 <= t["b"] - t["a"] <= 2.5
      and not any(w["start"] < t["a"] < w["end"] for w in talk), t)
rng = np.random.default_rng(4)
cuts = made = 0
for _ in range(400):
    x, ws = 100.0, []
    while x < 140:
        n = float(rng.uniform(0.1, 0.9))
        ws.append(W(round(x, 2), round(x + n, 2)))
        x += n + float(rng.choice([0.0, 0.05, 0.5]))
    longest = float(rng.uniform(26, 45))
    at = float(rng.integers(105, 136))
    t, why = payoff.plan(100, 140, at, ws, longest)
    if not t:
        cuts += not why
        continue
    made += 1
    inside = any(w["start"] + 0.011 < e < w["end"] - 0.011 for w in ws for e in (t["a"], t["b"]))
    tail = t["end"] < 140 and any(w["start"] + 0.011 < t["end"] < w["end"] - 0.011 for w in ws)
    size = t["b"] - t["a"]
    whole = t["end"] - 100 + payoff.lead(t)
    cuts += inside or tail or not 1.49 <= size <= 2.51 or not at <= t["b"] <= at + 3 or whole > longest + 0.01 or t["end"] < t["b"] + 0.49
check("400 made-up conversations: no word cut, right length, within the longest, payoff kept", cuts == 0 and made > 100, (cuts, made))
t, _ = payoff.plan(100, 140, 120.0, [], 40)
check("a clip already at its longest: the tail is cut by what was added", t and near(t["end"], 137.7) and near(t["end"] - 100 + payoff.lead(t), 40), t)
check("the payoff is at the very end: not cut, so no teaser", payoff.plan(100, 140, 138.0, [], 40) == (None, payoff.TOO_LONG))
check("it already opens with it", payoff.plan(100, 140, 102.0, [], 60) == (None, payoff.OPENING))
check("one long word over it all: no cut", payoff.plan(100, 140, 120.0, [W(110.0, 130.0)], 60) == (None, payoff.NO_CUT))
check("unknown says so", payoff.plan(100, 140, None, [], 60) == (None, payoff.UNKNOWN))
check("the longest: yours, a set length, or the site's", (
    payoff.most({"detect": {"max_len": 60}}, {}, 0, 40), payoff.most({}, {"len_mode": 30}, 0, 30),
    payoff.most({"detect": {"max_len": 300}}, {}, 0, 40, 180)) == (60, 30, 180))
check("one you made longer than that stays as long as it is", payoff.most({"detect": {"max_len": 60}}, {}, 0, 75) == 75)

moved = payoff.spread([W(1, 2, "a"), W(6.5, 7, "b"), W(7.5, 9, "c")], (6.0, 8.0))
check("words: the teaser's first, then all of them after the rewind", [(w["word"], round(w["start"], 2), round(w["end"], 2)) for w in moved] ==
      [("b", 0.5, 1.0), ("c", 1.5, 2.0), ("a", 3.3, 4.3), ("b", 8.8, 9.3), ("c", 9.8, 11.3)], moved)
lines = render._chunks(payoff.spread([W(0, 0.4, "start"), W(7.6, 8, "end")], (6.0, 8.0)), render.RenderOpts(words_per_line=4), 12.3)
check("a caption never runs from the teaser into the clip", [[w["word"] for w in x] for x in lines][:2] == [["end"], ["start"]], lines)

# ---------------------------------------------------------------- Exports
safety.save_config({"enabled": False})
exports.save({"sounds": False})
an = analysis_of([(8, 6.0)], n=12)
D = {"id": 1, "start": 1.0, "end": 11.0, "peak": 8.0, "listened": True, "words": []}
server.projects["p1"] = {"title": "Friday", "video": "", "workdir": tempfile.mkdtemp(prefix="vc_test_"), "live": "", "clips": [D],
                         "analysis": an, "detect": {"max_len": 60}}
clip = {"id": 1, "start": 1.0, "end": 11.0, "title": "x"}
off = server.queue_add("p1", dict(clip), {})
check("off unless asked", off["payoff"] is False and not off.get("teaser") and render_queue.queue_public(off)["duration"] == 10.0, off.get("teaser"))
check("... and its post says so", performance.clip_info(off)["payoff"] is False)
on = server.queue_add("p1", dict(clip, payoff=True), {})
check("on: another render, with what it opens with", on is not off and on["teaser"] == {"a": 7.0, "b": 9.0, "end": 11.0}, on.get("teaser"))
check("its length counts the teaser and the rewind", render_queue.queue_public(on)["duration"] == 12.3 and performance.clip_info(on)["length"] == 12.3)
check("... and its post says it opened with the payoff", performance.clip_info(on)["payoff"] is True)
check("the clip's own cut is as it was (its 16:9 backup is made from it)", (on["start"], on["end"]) == (1.0, 11.0))
yt = server.queue_add("p1", dict(clip, payoff=True), {}, platform="youtube")
check("the 16:9 YouTube edit never opens with it", "payoff" not in yt and not yt.get("teaser") and "payoff" not in performance.clip_info(yt))
wide = server.queue_add("p1", dict(clip, payoff=True), {"aspect": "16:9"})
check("nor any clip that isn't vertical", "payoff" not in wide and not wide.get("teaser"))
early = server.queue_add("p1", dict(clip, start=6.0, payoff=True), {})
check("no teaser: says why, and its post says it didn't", early["teaser"] is None and payoff.OPENING in early["warning"]
      and performance.clip_info(early)["payoff"] is False, early.get("warning"))
server._put_clip_state(server.projects["p1"], D, {"payoff": True})
check("kept with the clip, like its volume", D["payoff"] is True)

# ---------------------------------------------------------------- rendered
if not shutil.which("ffmpeg"):
    print("FFmpeg isn't here: the renders weren't checked.")
else:
    tmp = tempfile.mkdtemp(prefix="vc_test_")
    src = os.path.join(tmp, "src.mp4")
    # the picture gets brighter as it goes, so a frame's brightness says when it's from; a tone only from 7 to 9 s
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=black:s=640x360:r=30:d=12,format=gray,geq=lum='20+16*T'",
                    "-f", "lavfi", "-i", "sine=f=440:r=48000:d=12,volume=0:enable='not(between(t,7,9))'",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-g", "30", "-c:a", "aac", src], check=True)
    quiet = os.path.join(tmp, "quiet.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-an", "-c:v", "copy", quiet], check=True)

    def when(path, at):
        """The second of the source the frame at `at` is from."""
        return (render._frame_luma(path, at) - dark) / step

    def level(path, a, b):
        import re
        p = subprocess.run(["ffmpeg", "-v", "info", "-nostdin", "-ss", str(a), "-t", str(b - a), "-i", path, "-vn", "-af", "volumedetect",
                            "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
        m = re.search(r"max_volume:\s*(-?[\d.]+|-inf)", p.stderr)
        return float(m[1]) if m else None
    dark = render._frame_luma(src, 2.0)
    step = (render._frame_luma(src, 10.0) - dark) / 8
    dark -= 2 * step
    plain = dict(layout="full", track="off", hw_encode=False, captions=False, loudness=0.0, speed="fast", scale=0.5)

    def make(name, opts=None, video=src, **kw):
        out = os.path.join(tmp, name + ".mp4")
        render.render_clip(video, 1.0, 11.0, out, render.RenderOpts(**dict(plain, **(opts or {}))), opens=(6.0, 8.0), **{"words": [], **kw})
        return out
    out = make("order")
    got = engine.probe(out)
    check("rendered: teaser, rewind and clip long", near(got["duration"], 12.3, 0.1), got["duration"])
    seen = [round(when(out, t), 2) for t in (0.1, 1.0, 1.9, 2.05, 2.25, 2.4, 7.3, 12.1)]
    check("in order: the payoff ...", near(seen[0], 7.1, 0.2) and near(seen[1], 8.0, 0.2) and near(seen[2], 8.9, 0.2), seen)
    check("... run backwards ...", 6.8 < seen[4] < seen[3] < 9.2 and seen[3] - seen[4] > 0.7, seen)
    check("... then the clip from its start to its end", near(seen[5], 1.1, 0.2) and near(seen[6], 6.0, 0.2) and near(seen[7], 10.8, 0.2), seen)
    snd = [level(out, 0.3, 1.7), level(out, 2.5, 8.0), level(out, 8.6, 10.0), level(out, 10.6, 12.0)]
    check("the sound goes with the picture", snd[0] > -30 and snd[2] > -30 and snd[1] < -50 and snd[3] < -50, snd)
    muted = make("muted", censor=[(6.0, 8.0)], censor_mode="mute")
    snd = [level(muted, 0.0, 2.3), level(muted, 8.4, 10.2)]
    check("a muted word is muted in the teaser, the rewind and the clip", max(snd) < -50, snd)
    said = make("captions", {"captions": True, "caption_size": 200}, words=[W(6.1, 7.9, "HUGE")])
    diff = [abs(render._frame_luma(said, t) - render._frame_luma(out, t)) for t in (1.0, 4.0, 9.3)]
    check("captions on the teaser and on the clip, not between", diff[0] > 0.5 and diff[1] < 0.3 and diff[2] > 0.5, diff)

    song = os.path.join(tmp, "song.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "1", "-t", "10", "-i", src, "-vn", song], check=True)
    seg = {"t": 0.0, "rects": [(0.1, 0.1, 0.3, 0.3)]}
    ways = {"no sound": (dict(), dict(video=quiet)), "another sound file": (dict(), dict(audio_src=song)),
            "sound effects": (dict(sfx="manual", sfx_at=[{"t": 3.0, "s": "pop"}]), {}),
            "effects and another file": (dict(sfx="manual", sfx_at=[{"t": 3.0, "s": "pop"}]), dict(audio_src=song)),
            "effects, no sound": (dict(sfx="manual", sfx_at=[{"t": 3.0, "s": "pop"}]), dict(video=quiet)),
            "punch-in": (dict(punch="strong", punch_at=[3.0, 7.0]), {}),
            "a followed face": (dict(track="face"), dict(framing={"path": [(0.0, 0.3), (5.0, 0.7), (10.0, 0.4)]})),
            "facecams that change": (dict(layout="split"), dict(framing={"cams": [seg, dict(seg, t=5.0, rects=[(0.5, 0.1, 0.3, 0.3)])]})),
            "full size and loudness evened out": (dict(scale=1.0, loudness=-14.0), {})}
    def way(name):
        opts, kw = ways[name]
        diag = {}
        try:
            i = engine.probe(make("way_" + name.replace(" ", "_").replace(",", ""), opts, diag=diag, **kw))
        except Exception as e:      # noqa: BLE001
            return False, str(e)[-900:]
        ok = near(i["duration"], 12.3, 0.12) and i["has_audio"] == ("no sound" not in name or "effects" in name)
        return ok and not diag.get("first_failure"), (i["duration"], i["has_audio"], diag.get("fallback"))
    with ThreadPoolExecutor(3) as ex:
        for name, (ok, detail) in zip(ways, ex.map(way, ways)):
            check(f"with {name}: whole", ok, detail)

    # through Exports, from the clip to the finished file
    server.projects["p2"] = dict(server.projects["p1"], video=src, info=engine.probe(src), duration=12.0, workdir=tmp)
    for name, d in (("heard", D), ("not heard yet, without captions", dict(D, listened=False))):
        server.projects["p2"]["clips"] = [d]
        heard = []
        real, render_queue.listening.ensure_words = render_queue.listening.ensure_words, lambda *a, **k: heard.append(1) or [W(7.4, 9.2, "wow")]
        try:
            it = server.queue_add("p2", dict(clip, title=name, payoff=True), {k: plain[k] for k in ("layout", "track", "hw_encode", "captions")})
            render_queue._render_item(it)
        finally:
            render_queue.listening.ensure_words = real
        b = 9.2 if heard else 9.0
        check(f"Exports, {name}: made and checked at its full length", it.get("teaser") and near(it["teaser"]["b"], b)
              and near(engine.probe(it["path"])["duration"], payoff.length(it), 0.1), (it.get("teaser"), it.get("warning")))
    check("words are only listened for when the clip hasn't been heard", bool(heard))

print("\nAll good." if not failures else f"\n{len(failures)} failed: {failures}")
sys.stdout.flush()
os._exit(1 if failures else 0)
