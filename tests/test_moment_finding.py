"""
5.29.0: moments sooner while live, and better found on small streams, IRL streams and videos without chat.

  live      a piece is closed after 4 s instead of 10 while a moment is happening, so it's cut sooner
  small     a chat of a few messages a minute counts for less and the stream's sound for more; a slow chat
            isn't taken for one that dropped
  IRL       a long loud stretch nobody laughed or screamed in (a street, a club) counts for less
  no chat   laughter and screams count more; a quiet second doesn't pull down a moment something reacted to

  python tests/test_moment_finding.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
from ci_slack import limit  # noqa: E402  (6.12.2: room for a slow CI machine)

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import numpy as np  # noqa: E402

import detect  # noqa: E402
import analysis  # noqa: E402
import engine  # noqa: E402
import live  # noqa: E402
import live_replay as lr  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


# ---------------------------------------------------------------- live: moments sooner
N = 1800
TRUTH = [300, 520, 800, 1100, 1400]
DELAY = 7


def stream(seed=3):
    rng = np.random.default_rng(seed)
    loud = (-30 + rng.normal(0, 1.5, N)).astype(np.float32)
    chat = []
    for t in range(N):
        for _ in range(rng.poisson(1.5)):
            chat.append((t + rng.random(), "hello chat", f"u{rng.integers(0, 400)}"))
    for t in TRUTH:
        loud[t:t + 3] = -6
        for k in range(70):
            chat.append((t + DELAY + rng.random() * 6, "KEKW KEKW", f"r{t}_{k}"))
    return loud, sorted(chat)


s0 = lr.ReplaySession(tempfile.mkdtemp())
check("pieces are 10 s while nothing is happening", s0.piece_seconds() == live.SEG_SECONDS == 10)
s0.forming[120] = {"at": 120.0, "quality": 60, "since": 0, "early": True}
check("and 4 s while a moment is forming", s0.piece_seconds() == live.FAST_SEG_SECONDS == 4)
s0.forming.clear()
s0.pending.append(200)
check("or waiting for its reaction to end", s0.piece_seconds() == 4)
s0.pending.clear()
s0.manual.append((100.0, 130.0))
check("or for a \"clip that\" to be recorded", s0.piece_seconds() == 4)

s1 = live.LiveSession("t", "x.m3u8", tempfile.mkdtemp(), events=False, temp_root=tempfile.mkdtemp())
check("6.55.0: a recording that buffers in Temporary files starts, and has its notes file", os.path.isfile(s1.passed_file))

loud, chat = stream()
truth = [{"at": t} for t in TRUTH]
old = lr.replay(loud, chat=chat, step=live.SEG_SECONDS)
new = lr.replay(loud, chat=chat, step="auto")
r_old, r_new = lr.score(old.found, truth), lr.score(new.found, truth)
mid = lr.replay(loud, chat=chat, step="auto", end=False)
stale = [p for p in mid.forming if any(ts - 2 <= p <= te + 2 for ts, te in mid.taken)
         or any(abs(p - q) < mid.DUP_GAP for q in mid.auto_peaks)]
check("5.45.0: no moment is still \"forming\" once one in the list covers it", mid.found and not stale, stale)
pk = int(mid.auto_peaks[0]) + 3
mid.forming[pk] = {"at": float(pk), "quality": 60, "since": 0, "early": True}
mid._detect(final=False)
check("5.45.0: and one spotted early is dropped once a listed moment covers it", pk not in mid.forming)
# 5.45.0: lowering the lowest score while it runs brings back the moments passed on for their score, and says so
hi_ = lr.replay(loud, chat=chat, step="auto", end=False, min_quality=max(engine.SCORE_STEPS))
had = len([f for f in hi_.found if not f["manual"]])
low_n = len(hi_.low)
hi_.set_min_quality(0)
hi_._detect(final=True)
got = len([f for f in hi_.found if not f["manual"]])
check("5.45.0: moments passed on for their score are clipped once the lowest score is lowered",
      low_n > 0 and got > had and not hi_.low, (had, low_n, got))
check("... and the log says so", any("Lowest score now 0" in m and "clipped now" in m for m in hi_.log_lines), hi_.log_lines[-4:])
# 6.66.0: only those whose recorded pieces are still on disk: the rest were cut from nothing ("Couldn't cut a moment")
import types  # noqa: E402
lo_ = lr.replay(loud, chat=chat, step="auto", end=False, min_quality=max(engine.SCORE_STEPS))
lo_._can_cut = types.MethodType(live.LiveSession._can_cut, lo_)
pieces = tempfile.mkdtemp(prefix="vc_pieces_")
lo_.segments = []
for k in range(0, N, 10):
    path = os.path.join(pieces, f"seg_{k:05d}.ts")
    if k >= N - 400:                         # the rolling buffer: only the last few minutes are still there
        open(path, "wb").close()
    lo_.segments.append({"path": path, "start": float(k), "dur": 10.0, "name": os.path.basename(path)})
waiting = sorted(lo_.low)
recent = [p for p in waiting if p - lo_._history() >= N - 400]
old_ones = [p for p in waiting if p not in recent]
before = len(lo_.found)
lo_.set_min_quality(0)
check("6.66.0: lowering the lowest score brings back only moments whose video is still recorded",
      sorted(int(p) for p in lo_._back) == sorted(int(p) for p in recent) and old_ones, (lo_._back, recent, old_ones))
check("... the others stay passed on, and the log says why",
      sorted(lo_.low) == old_ones and any("too long ago" in m and "cleared from the buffer" in m for m in lo_.log_lines),
      (sorted(lo_.low), lo_.log_lines[-2:]))
lo_._detect(final=False)
check("... and none of them ends \"Couldn't cut a moment\"", not any("Couldn't cut" in m for m in lo_.log_lines), lo_.log_lines[-6:])
check("... a piece that's still there counts; one with no file doesn't", lo_._can_cut(N - 100) and not lo_._can_cut(300))
for g in lo_.segments:                       # saving the whole stream keeps every piece
    open(g["path"], "ab").close()
check("... once its pieces are kept, as when the whole stream is saved, an old moment can come back", lo_._can_cut(300))
check("live: the same moments are found", r_new["recall"] == r_old["recall"] == 1.0
      and r_new["precision"] >= r_old["precision"], (r_old, r_new))
print(f"  live: cut {r_old['delay_median']} s after the moment before, {r_new['delay_median']} s now (median); "
      f"at most {r_old['delay_max']} s before, {r_new['delay_max']} s now")
check("live: each is cut sooner (median at least 2 s sooner)",
      r_new["delay_median"] <= r_old["delay_median"] - 2, (r_old["delay_median"], r_new["delay_median"]))
check("live: and never later", r_new["delay_max"] <= r_old["delay_max"], (r_old["delay_max"], r_new["delay_max"]))
by_old = {round(f["peak"] / 20): f for f in old.found}
same = [f for f in new.found if round(f["peak"] / 20) in by_old]
check("live: with the same start and end (within a second or two)",
      same and all(abs(f["start"] - by_old[round(f["peak"] / 20)]["start"]) <= 2.5 and
                   abs(f["end"] - by_old[round(f["peak"] / 20)]["end"]) <= 2.5 for f in same),
      [(f["start"], f["end"]) for f in same])
check("live: only a few more looks for moments (not 2.5x)", new.passes <= 1.35 * old.passes, (old.passes, new.passes))


class _NoWait:
    """stop_flag that never waits: the recorder's pauses between playlist reads take no time here."""
    def is_set(self):
        return False

    def wait(self, t=None):
        return False


def hls_pieces(forming: bool) -> list:
    """The recorder reading a live playlist of 2 s segments, 3 new ones each read, 30 in all: the pieces it closes."""
    src = os.path.join(tempfile.mkdtemp(), "x.m3u8")
    open(src, "w").close()
    s = live.LiveSession("t", src, tempfile.mkdtemp(), events=False)
    if forming:
        s.forming[5] = {"at": 5.0, "quality": 50, "since": 0, "early": True}
    reads = [0]

    def get(url, timeout=15):
        if not url.endswith(".m3u8"):
            return b"\x47" * 188
        k = reads[0]
        reads[0] += 1
        first = max(0, 3 * k - 3)
        segs = "".join(f"#EXTINF:2.000,live\nseg{i}.ts\n" for i in range(first, min(30, 3 * k + 3)))
        end = "#EXT-X-ENDLIST\n" if 3 * k + 3 >= 30 else ""
        return f"#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXT-X-MEDIA-SEQUENCE:{first}\n{segs}{end}".encode()
    s._get = get
    got = []
    s._add_segment = lambda path, dur: got.append(round(dur, 2))
    s._safe_detect = lambda final=False: None
    s.log = lambda m: None
    s.stop_flag = _NoWait()
    s._run_hls("http://x/stream.m3u8")
    return got


p_quiet, p_moment = hls_pieces(False), hls_pieces(True)
check("the recorder: 10 s pieces normally", p_quiet[:-1] and all(d == 10 for d in p_quiet[:-1]), p_quiet)
check("the recorder: 4 s pieces while a moment is happening", p_moment and max(p_moment) <= 4, p_moment)


# ---------------------------------------------------------------- a slow PC doesn't lose any of the stream (6.40.1)

class _Quick(threading.Event):
    """stop_flag whose pauses are short: the stream below runs 40 times as fast as a real one."""
    def wait(self, t=None):
        return super().wait(min(t or 0.01, 0.01))


def busy_recorder(slow: float = 0.0, stop_at: int = 0, restart: bool = False, resume: int = 0, first: int = 10) -> tuple:
    """A live playlist of 2 s segments, 60 in all, that lists only the newest 15, like Twitch's. Finding moments takes
    `slow` seconds once (a playlist's whole length is 0.75 s here). Returns (the segments written, the log, the session)."""
    src = os.path.join(tempfile.mkdtemp(), "x.m3u8")
    open(src, "w").close()
    s = live.LiveSession("t", src, tempfile.mkdtemp(), events=False)
    s.stop_flag = _Quick()
    t0 = time.monotonic()
    if resume:
        s._resume_seq = resume

    def get(url, timeout=15):
        if not url.endswith(".m3u8"):
            return int(url.rsplit("seg", 1)[1][:-3]).to_bytes(4, "big")
        last = min(60, first + int((time.monotonic() - t0) / 0.05))
        seqs = range(max(0, last - 15), last)
        segs = "".join(f"#EXTINF:2.000,live\nseg{i}.ts\n" for i in seqs)
        return (f"#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXT-X-MEDIA-SEQUENCE:{seqs[0]}\n{segs}"
                + ("#EXT-X-ENDLIST\n" if last == 60 else "")).encode()
    s._get = get
    wrote, logged, naps = [], [], [slow]

    def add(path, dur):
        with open(path, "rb") as f:
            raw = f.read()
        wrote.extend(int.from_bytes(raw[i:i + 4], "big") for i in range(0, len(raw), 4))
        if stop_at and len(wrote) >= stop_at and not s.stop_flag.is_set():
            time.sleep(0.4)                          # some more is downloaded meanwhile
            s.pause_for_restart = restart
            s.stop_flag.set()

    def detect_(final=False):
        if naps:
            time.sleep(naps.pop())
    s._add_segment, s._safe_detect, s.log = add, detect_, logged.append
    s._run_hls("http://x/stream.m3u8")
    return wrote, logged, s


wrote, logged, _ = busy_recorder(slow=1.6)
check("a cut that takes longer than the playlist is long: nothing of the stream is missed",
      wrote == list(range(wrote[0], 60)) and wrote[0] <= 10, wrote)
check("... and nothing is said about missing any", not any("Missed" in m for m in logged), logged)
wrote, logged, _ = busy_recorder(resume=4, first=30, stop_at=5)
check("a hole after a restart is said, with how long it is",
      wrote[0] == 15 and "Missed about 0:20 of the stream while Clip Radar was closed" in logged, (wrote[:3], logged))
wrote, _, s_ = busy_recorder(stop_at=5)
check("stopped by you: what was already downloaded is still written", len(wrote) > 5 and wrote == list(range(wrote[0], wrote[-1] + 1)),
      wrote)
wrote, _, s_ = busy_recorder(stop_at=5, restart=True)
check("closed for an update: it stops at once, and remembers the last segment it wrote", len(wrote) == 5
      and s_._last_recorded_seq == wrote[-1], (wrote, s_._last_recorded_seq))
time.sleep(0.3)
check("the download thread ends with the recording", not any(t.name.startswith("live-get") for t in threading.enumerate()),
      [t.name for t in threading.enumerate()])

# ---------------------------------------------------------------- small streams: sparse chat
check("a chat of 2 messages a minute counts half", abs(detect.chat_share(np.full(600, 2 / 60)) - 0.5) < 1e-6)
check("one of 60 a minute counts fully", detect.chat_share(np.full(600, 1.0)) == 1.0)
check("in between, in between", 0.5 < detect.chat_share(np.full(600, 12 / 60)) < 1.0)
check("no chat known: chat keeps its weight", detect.chat_share(None) == 1.0)


def small_stream(said_per_min: float, seed=5):
    """A small stream: a few messages a minute, one regular typing three times at 600 (nothing happened), and the
    streamer laughing hard at 1200 with chat barely reacting."""
    rng = np.random.default_rng(seed)
    n = 1800
    loud = (-30 + rng.normal(0, 1.5, n)).astype(np.float32)
    rate = np.zeros(n, dtype=np.float32)
    said = np.zeros(n, dtype=np.float32)
    at = rng.choice(n, int(n / 60 * said_per_min), replace=True)
    np.add.at(rate, at, 1.0)
    np.add.at(said, at, 1.0)
    rate[600:606] += [1.0, 0.25, 0, 0.25, 0, 0]          # the regular: once, then a quarter each time (chatsignal)
    said[600:606] += [1, 1, 0, 1, 0, 0]
    loud[1200:1206] = -8                                 # the streamer laughing
    ev = {"laugh": np.zeros(n, dtype=np.float32), "scream": np.zeros(n, dtype=np.float32),
          "cheer": np.zeros(n, dtype=np.float32)}
    ev["laugh"][1200:1206] = 0.8
    an = engine.score_signals(loud, [], n, float(n), 6.0, 60, rate=rate, stats={}, events=ev, said=said,
                              talk=np.zeros(n, dtype=np.float32))
    detect.enrich(an, [], 6.0, None, rate=rate)
    an.combine(60, detect.preset("any"))
    return an


tiny = small_stream(2)
check("a tiny chat: its chat counts for half", abs(tiny._share - 0.5) < 0.1, tiny._share)
check("a tiny chat: the streamer laughing beats one regular typing three times",
      float(tiny.score[1195:1212].max()) > 1.5 * float(tiny.score[595:612].max()),
      (float(tiny.score[1195:1212].max()), float(tiny.score[595:612].max())))
# 5.39.0: sparse chat counting for less reorders a small stream's moments; it doesn't grade all of them lower
r = float(tiny.score[1195:1212].max())
check("a tiny chat: its best moment graded on the full scale, not halved with chat's weight",
      analysis.strength(tiny, r) == detect.quality(r / tiny._share), (analysis.strength(tiny, r), detect.quality(r)))
busy = small_stream(60)
check("a busy chat: graded as before", analysis.strength(busy, 3.0) == detect.quality(3.0))
before = small_stream(2)
before.pace = 1.0
before.combine(60)
check("and that regular's three messages count for less than before 5.29",
      float(tiny.score[595:612].max()) < float(before.score[595:612].max()),
      (float(tiny.score[595:612].max()), float(before.score[595:612].max())))
check("laughter counts a little more where chat says little", detect.event_boost(True, 0.5) == 1.25
      and detect.event_boost(True, 1.0) == 1.0)

# a busy chat scores exactly as it did: pace 1 either way
big = small_stream(90)
big_old = small_stream(90)
big_old.pace = 1.0
big_old.combine(60)
check("a busy chat (90 a minute) scores as before", big._share == 1.0 and np.allclose(big.score, big_old.score),
      big._share)

# a live moment's own small analysis keeps its stream's share, not one from two minutes of chat
sub = tiny.part(1100, 1300)
check("a live moment's analysis keeps the stream's chat share", sub._share == tiny._share, (sub._share, tiny._share))

# live: a slow chat isn't taken for one that dropped
clock = [1000.0]
old_now = live._now
live._now = lambda: clock[0]
try:
    slow = lr.ReplaySession(tempfile.mkdtemp())
    for i in range(40):                                  # a message every 50 s
        clock[0] += 50
        slow.add_chat(float(i * 50), "lol", f"v{i % 4}")
    clock[0] += 150                                      # two and a half minutes without one
    check("a slow chat (a message every 50 s) silent for 150 s: still there", slow.chat_state() == "ok",
          (slow.chat_state(), slow.quiet_after()))
    clock[0] += 200                                      # six gaps and more: gone
    check("and silent for 6 of its gaps: gone quiet", slow.chat_state() == "quiet", slow.quiet_after())
    busy = lr.ReplaySession(tempfile.mkdtemp())
    for i in range(200):                                 # a message a second
        clock[0] += 1
        busy.add_chat(float(i), "lol", f"v{i % 40}")
    clock[0] += 130
    check("a busy chat silent for 2 minutes: gone quiet, as before", busy.chat_state() == "quiet"
          and busy.quiet_after() == live.LiveSession.CHAT_QUIET, busy.quiet_after())
finally:
    live._now = old_now

# 5.40.0: a very fast chat (a raid, a sub train, a huge channel) can't fall behind: real Twitch lines with their ~1 KB of
# tags take about 45 µs each, so 500 a second is 2% of one core. Held well under what would let the reader lag
_tags = ("@badge-info=subscriber/14;badges=subscriber/12,bits/1000;color=#FF4500;display-name=V;emotes=25:0-4;"
         "id=8d1f3a7e-4b2c-4d1e-9f3a-7e4b2c4d1e9f;mod=0;room-id=1;subscriber=1;tmi-sent-ts=1702160000000;user-id=9;user-type=")
fast = lr.ReplaySession(tempfile.mkdtemp())
fast._anchor = (live._now(), 100.0)
_lines = [f"{_tags} :v{i}!v{i}@v{i}.tmi.twitch.tv PRIVMSG #big :Kappa LUL W W {i}" for i in range(20000)]
_t = time.perf_counter()
for _ln in _lines:
    fast._on_chat(_ln)
_per = (time.perf_counter() - _t) / len(_lines)
check(f"a fast chat: {1e6 * _per:.0f} µs a line, so 500 lines a second take under a fifth of a core",
      _per * 500 < limit(0.2) and len(fast.chat) == len(_lines), (_per, len(fast.chat)))

# ---------------------------------------------------------------- IRL: the place isn't a reaction


def irl_stream(preset, laugh_in_street: bool = False):
    rng = np.random.default_rng(9)
    n = 1500
    loud = (-30 + rng.normal(0, 1.0, n)).astype(np.float32)
    loud[400:470] = -18 + rng.normal(0, 1.0, 70)         # walks down a busy street for 70 s
    loud[1000:1004] = -16                                # shouts at something
    ev = {k: np.zeros(n, dtype=np.float32) for k in ("laugh", "scream", "cheer")}
    if laugh_in_street:
        ev["laugh"][440:444] = 0.8
    an = engine.score_signals(loud, [], n, float(n), 6.0, 65, events=ev)
    detect.enrich(an, [], 6.0, None)
    an.combine(65, preset if isinstance(preset, dict) else detect.preset(preset))
    return an


street_any, street_irl = irl_stream("any"), irl_stream("irl")
check("IRL: a long loud street stretch is marked as the place",
      detect.ambient_level(street_irl)[410:460].mean() > 0.9 and detect.ambient_level(street_irl)[995:1010].max() == 0)
check("IRL: and counts for less than with Any stream",
      float(street_irl.score[420:460].max()) < 0.7 * float(street_any.score[420:460].max()),
      (float(street_irl.score[420:460].max()), float(street_any.score[420:460].max())))
street_before = irl_stream(dict(detect.preset("irl"), ambient=0))
check("IRL: a short shout keeps its score", abs(float(street_irl.score[995:1010].max()) -
                                              float(street_before.score[995:1010].max())) < 0.01)
check("IRL: the shout now beats the street", float(street_irl.score[995:1010].max()) > float(street_irl.score[400:470].max()))
check("IRL: the breakdown says why", detect.breakdown(street_irl, 440).get("ambient", 0) < -0.3,
      detect.breakdown(street_irl, 440))
check("Any stream: nothing taken off for the place", "ambient" not in street_any.parts)
laughing = irl_stream("irl", laugh_in_street=True)
check("IRL: laughing in the street still counts there",
      detect.ambient_level(laughing)[438:446].max() == 0 and float(laughing.score[436:448].max()) >
      float(street_irl.score[436:448].max()))

# ---------------------------------------------------------------- videos without chat


def no_chat_video(quiet_laugh: bool):
    rng = np.random.default_rng(11)
    n = 900
    loud = (-25 + rng.normal(0, 1.0, n)).astype(np.float32)
    ev = {k: np.zeros(n, dtype=np.float32) for k in ("laugh", "scream", "cheer")}
    ev["laugh"][300:305] = 0.9
    if quiet_laugh:
        loud[296:310] = -34                              # a quiet, breathy laugh: quieter than usual
    an = engine.score_signals(loud, [], n, float(n), 6.0, 60, events=ev)
    detect.enrich(an, [], 6.0, None)
    an.combine(60, detect.preset("any"))
    return an


vid = no_chat_video(True)
check("no chat: laughter counts a quarter more", abs(float(vid.parts["laugh"].max()) -
                                                    1.25 * 4.0 * float(vid.event_level("laugh").max())) < 1e-4)
check("no chat: a quiet laugh isn't pulled down by being quiet", float(vid.parts["audio"][300:305].min()) >= 0,
      vid.parts["audio"][296:312].round(2).tolist())
check("no chat: elsewhere quiet still counts as quiet", float(vid.parts["audio"][306:309].min()) < 0)

# chat exploding over a quiet stream (ranking baseline 2026-11-18, the worst miss)
n = 1200
rng = np.random.default_rng(2)
loud = (-30 + rng.normal(0, 1.0, n)).astype(np.float32)
loud[600:620] = -40
rate = rng.poisson(2.0, n).astype(np.float32)
rate[600:612] += 40
an = engine.score_signals(loud, [], n, float(n), 6.0, 60, rate=rate, stats={}, said=np.minimum(rate, 30),
                          talk=np.zeros(n, dtype=np.float32))
detect.enrich(an, [], 6.0, None, rate=rate)
an.combine(60, detect.preset("any"))
check("chat exploding over a quiet stream loses nothing to the quiet",
      float(an.parts["audio"][603:610].min()) >= 0, an.parts["audio"][603:610].round(2).tolist())

# ---------------------------------------------------------------- it costs next to nothing
rng = np.random.default_rng(4)
n = 6 * 3600
big6 = engine.score_signals((-30 + rng.normal(0, 1.5, n)).astype(np.float32), [], n, float(n), 6.0, 65,
                            rate=rng.poisson(1.5, n).astype(np.float32), stats={},
                            said=rng.poisson(1.5, n).astype(np.float32), talk=np.zeros(n, dtype=np.float32),
                            events={k: rng.random(n).astype(np.float32) * 0.1 for k in ("laugh", "scream", "cheer")})
detect.enrich(big6, [], 6.0, None)
t0 = time.perf_counter()
for _ in range(5):
    big6.combine(65, detect.preset("irl"))
ms = (time.perf_counter() - t0) / 5 * 1000
print(f"  re-ranking a 6-hour stream (IRL): {ms:.0f} ms")
check(f"re-ranking a 6-hour stream stays quick (under {limit(500):.0f} ms)", ms < limit(500), ms)

print("PASSED" if not failures else "FAILED: " + ", ".join(failures))
sys.exit(1 if failures else 0)
