"""
Live against Automatic VOD on the same recordings, both with sound events, and why Live missed what it missed.
A developer tool, not shipped. It only measures: nothing in src/ is changed.

  python scripts/eval_live.py CORPUS --out OUT [--frequency normal] [--no-sound] [--only NAME ...] [--workers 2]

CORPUS is eval_ranking.py's (held-out recordings are left out). The sound is listened to once per recording, by the
detector the app uses; Live is given each reading only once the stream has got far enough for its own scanner to have
made it. Viewers' clips are only read to score.

Why a major moment was missed, one reason each, in this order (score: the highest Live gave any second of it once it could
decide on that second):
  cut      a pick is there and leaves the payoff out         edge    in the first minute, which Live skips
  no_peak  the score never passed missed.NO_PEAK             below   under the bar a pick needs (LiveSession.threshold)
  merged   over the bar, too close to another pick           crowd   over the bar, only one or two people in chat
  other    over the bar, none of the above
Live has no list to fill, so "full" can't happen.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import shutil
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "src"), os.path.join(HERE, "..", "tests")]

import eval_ranking as er  # noqa: E402  (also gives the app a data folder of its own)
import numpy as np  # noqa: E402
import rankmetrics as rm  # noqa: E402

import audio_events  # noqa: E402
import detect  # noqa: E402
import emotes  # noqa: E402
import engine  # noqa: E402
import live_replay as lr  # noqa: E402
import missed  # noqa: E402

WHY = ("no_peak", "below", "full", "merged", "cut", "edge", "crowd", "other")
WIN = 12                # LiveSession._detect: a peak is the top of this many seconds either side


class Listener(audio_events.Scanner):
    """The app's scanner, also noting how much sound had to be fed before each reading was made."""
    last = None

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.ready: list = []
        Listener.last = self

    def _run(self, starts, chunks, final_tail=False):
        for t0, c in zip(starts, chunks):       # one at a time, as Live's small pieces arrive
            super()._run([t0], [c], final_tail)
            # Live never flushes its scanner, so it never gets the readings made at the very end
            self.ready += [float("inf") if final_tail else t0 + audio_events.CHUNK_S] * (len(self.times) - len(self.ready))


class Heard(audio_events.Scanner):
    """What a scanner fed n seconds of the stream would answer, from a Listener's readings."""

    def __init__(self, times, ready, vals: dict):
        super().__init__()
        self._all, self._ready, self._vals = np.asarray(times), np.asarray(ready), {k: np.asarray(v) for k, v in vals.items()}

    def result(self, n=None):
        k = int(np.searchsorted(self._ready, n, side="right"))
        self.times, self.vals = self._all[:k], {g: v[:k] for g, v in self._vals.items()}
        return super().result(n)


class _Log(list):
    def __init__(self, xs, log):
        super().__init__(xs)
        self.log = log

    def append(self, x):
        self.log.append(int(x))
        super().append(x)


def session(heard=None, measure: bool = True):
    """live_replay's session, with sound events and, when measuring, notes on what it decided. Only looks."""
    class Session(lr.ReplaySession):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.events = heard
            self.seen, self.cands, self.blocked, self.dropped = {}, [], set(), {}
            if measure:
                self.pending = _Log(self.pending, self.cands)

        def _pass(self, p, why, msg, an):
            if measure:
                self.dropped[int(p)] = why
            super()._pass(p, why, msg, an)

        def _detect(self, final=False):
            lo = max(0, int(self._scan_from))
            super()._detect(final)
            n = len(self.loud)
            if not measure or n < 5 or (n < self.warmup and not final):
                return
            s = self.score
            for i in range(lo, n if final else n - WIN):
                v = float(s[i])
                self.seen[i] = max(v, self.seen.get(i, -99.0))
                if v >= self.threshold and i >= min(60.0, self.warmup) and v >= s[max(0, i - WIN):i + WIN + 1].max() \
                        and i not in self.cands:
                    self.blocked.add(i)         # a peak over the bar that it never took as a candidate
    return Session


def replay(loud, fine, chat, heard=None, measure=True, tail=None, lead=0.0, **kw):
    """tail: LiveSession.TAIL_S for this replay. lead: start every clip this much sooner instead, as a control."""
    import analysis
    was, cls = lr.ReplaySession, session(heard, measure)
    lr.ReplaySession, bounds = cls, analysis.smart_bounds
    if tail is not None:
        cls.TAIL_S = tail

    def sooner(*a, **k):
        st, en, done = bounds(*a, **k)
        return min(st, max(0.0, st - lead, en - k["max_len"])), en, done
    if lead:
        analysis.smart_bounds = sooner
    try:
        return lr.replay(loud, fine, chat, step="auto", chat_on=bool(chat), **kw)
    finally:
        lr.ReplaySession, analysis.smart_bounds = was, bounds


def reason(m: dict, s, found: list) -> dict:
    """Why Live missed m, and whether it was ever a candidate."""
    a, b = m["start"], m["end"]
    inside = lambda xs: [x for x in xs if a <= x <= b]  # noqa: E731
    score = max((v for i, v in s.seen.items() if a <= i <= b), default=None)
    cands, blocked = inside(s.cands), inside(s.blocked)
    if any(missed._over(d, a, b) for d in found):
        why = "cut"
    elif score is None or b < 60:
        why = "edge"
    elif score <= missed.NO_PEAK:
        why = "no_peak"
    elif score < s.threshold:
        why = "below"
    elif any(s.dropped.get(c) == "crowd" for c in cands):
        why = "crowd"
    elif blocked or any(s.dropped.get(c) == "repeat" for c in cands):
        why = "merged"
    else:
        why = "other"
    return {"why": why, "score": None if score is None else round(score, 2), "candidate": bool(cands), "blocked": bool(blocked)}


def one(wd: str, out: str, frequency: str, sound: bool, tail=None, lead: float = 0.0) -> dict:
    name, t0 = os.path.basename(wd), time.time()
    cache = os.path.join(out, "cache", name)
    os.makedirs(cache, exist_ok=True)
    cpath, npz = os.path.join(wd, "chat.json"), os.path.join(cache, "sound.npz")
    chat = engine.load_chat(cpath, {}) if os.path.exists(cpath) else []
    names = er._read(os.path.join(wd, "emotes.json"))
    es = emotes.EmoteSet(names) if isinstance(names, dict) else None
    p = detect.preset(er.PRESET)
    if not os.path.exists(npz):                 # both the analysis and Live's readings come from one listen
        shutil.rmtree(cache)
        os.makedirs(cache)
    was, audio_events.Scanner = audio_events.Scanner, Listener
    try:
        an = engine.analyze_cached(cache, os.path.join(wd, "video.mp4"), chat, chat_delay="auto",
                                   chat_weight_pct=float(p["chat"]), events=True, emote_set=es, weights=p)
    finally:
        audio_events.Scanner = was
    if not os.path.exists(npz):
        L = Listener.last
        np.savez(npz, times=L.times, ready=L.ready, **{"v_" + k: v for k, v in L.vals.items()})
    er._viewers_off(an, p)
    if not an.has_events:
        raise RuntimeError(f"{name}: no sound events, so the comparison wouldn't be fair")
    auto = er._pick(an, 0, chat, p)
    with np.load(npz) as f:
        heard = Heard(f["times"], f["ready"], {k: f["v_" + k] for k in audio_events.GROUPS}) if sound else None
    secs = int(an.duration)
    msgs = [(m[0], m[1], m[2], m[3] if len(m) > 3 else "") for m in chat]
    s = replay(an.loud[:secs], an.fine[:secs * engine.FINE_HZ], msgs, heard, tail=tail, lead=lead, sensitivity=frequency, chat_delay="auto", emote_set=es)
    picks = [f for f in s.found if not f["manual"]]
    # the answers are first read here, once both sides have picked
    vc, ms, _edge = er.truth_of(wd, an.duration)
    truth = rm.truth(ms)
    bar = max(engine.standout_bar(an, er.SENSITIVITY), 0.15 * float(an.score.max()))
    rows = []
    for m in truth:
        i, j = int(m["start"]), int(m["end"]) + 1
        r = {"start": m["start"], "end": m["end"], "payoff": m["payoff"], "views": m["views"], "clippers": m["clippers"],
             "live": any(rm.finds(c, m) for c in picks), "vod": any(rm.finds(c, m) for c in auto),
             "vod_score": round(float(an.score[i:j].max()), 2)}
        rows.append(r if r["live"] else {**r, **reason(m, s, picks)})
    miss = [r for r in rows if not r["live"]]
    app = missed.live_reasons(s.dir, [(r["start"], r["end"], "", 0, 1, 0, 0) for r in miss], picks)
    for r, a in zip(miss, app):
        r["app_why"] = a["why"]
    # every separate peak Live's score had, for how often a peak of that strength is one viewers clipped
    seen = np.array([s.seen.get(i, -99.0) for i in range(secs)])
    peaks, free = [], np.ones(secs, bool)
    for i in np.argsort(-seen, kind="stable"):
        if seen[i] <= missed.NO_PEAK:
            break
        if free[i] and i >= 60:
            free[max(0, i - 20):i + 21] = False
            c = {"start": i - 15, "end": i + 15}
            peaks.append((round(float(seen[i]), 2), int(any(rm._overlap(i - 15, i + 15, v["start"], v["end"]) > 0 for v in vc)),
                          int(any(rm.finds(c, m) for m in truth))))
    side = lambda cs: {"picks": len(cs), "hits": round((rm.precision(cs, vc, len(cs)) or 0) * len(cs)),  # noqa: E731
                       "precision": rm.precision(cs, vc, len(cs)), "seconds": round(sum(c["end"] - c["start"] for c in cs)),
                       "caught": sum(any(rm.finds(c, m) for c in cs) for m in truth),
                       "full": sum(any(rm.keeps(c, m) for c in cs) for m in truth), "recall": rm.recall(cs, truth, len(cs))}
    shutil.rmtree(os.path.dirname(s.dir), ignore_errors=True)
    return {"name": name, "duration": an.duration, "truth": len(truth), "live": side(picks), "vod": side(auto), "bar": s.threshold,
            "vod_bar": round(bar, 2), "moments": rows, "peaks": peaks, "live_picks": [{k: f[k] for k in ("start", "end", "peak", "emitted", "score")} for f in picks],
            "vod_picks": [{k: c[k] for k in ("start", "end", "peak", "score")} for c in auto], "candidates": len(s.cands), "blocked": len(s.blocked),
            "dropped": s.dropped, "took": round(time.time() - t0)}


def summary(recs: list) -> dict:
    """Each recording counts once, as docs/measurements.md does; pooled counts beside it."""
    scored = [r for r in recs if r["truth"] >= er.MIN_TRUTH]
    out = {"recordings": len(recs), "scored": len(scored), "major": sum(r["truth"] for r in scored)}
    for k in ("live", "vod"):
        ps = [r[k]["precision"] for r in scored if r[k]["precision"] is not None]
        out[k] = {"recall": statistics.fmean(r[k]["recall"] for r in scored), "precision": statistics.fmean(ps) if ps else None,
                  **{x: sum(r[k][x] for r in scored) for x in ("caught", "full", "hits", "picks", "seconds")}}
    miss = [m for r in scored for m in r["moments"] if not m["live"]]
    late = [p["emitted"] - p["peak"] for r in scored for p in r["live_picks"]]
    out["live"].update(wait=statistics.median(late) if late else None)
    out["missed"] = len(miss)
    out["why"] = {w: {"n": len(g), "candidate": sum(m["candidate"] for m in g), "blocked": sum(m["blocked"] for m in g),
                      "vod_caught": sum(m["vod"] for m in g)} for w in WHY for g in [[m for m in miss if m["why"] == w]]}
    out["app_why"] = {w: sum(m.get("app_why") == w for m in miss) for w in sorted({m.get("app_why") for m in miss}, key=str)}
    return out


def _low():
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x40)     # idle: a game may be on


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("corpus")
    ap.add_argument("--out", required=True)
    ap.add_argument("--frequency", default="normal")
    ap.add_argument("--no-sound", action="store_true", help="Live without sound events, as in the first run")
    ap.add_argument("--tail", type=float, help="seconds a Live clip runs past its reaction (LiveSession.TAIL_S)")
    ap.add_argument("--lead", type=float, default=0.0, help="start Live clips this much sooner: the same length as a control")
    ap.add_argument("--holdout", action="store_true", help="only the held-out recordings: once, when a change is ready")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args()
    if not audio_events.available():
        raise SystemExit("src/models/audio_events.onnx is missing: Live would be scored without sound events")
    wds = [wd for wd in er.projects(a.corpus, a.only) if bool((er._read(os.path.join(wd, "meta.json"), {}) or {}).get("holdout")) == a.holdout]
    os.makedirs(a.out, exist_ok=True)
    recs = []
    with concurrent.futures.ProcessPoolExecutor(a.workers, initializer=_low) as ex:
        for f in concurrent.futures.as_completed([ex.submit(one, wd, a.out, a.frequency, not a.no_sound, a.tail, a.lead) for wd in wds]):
            r = f.result()
            recs.append(r)
            print(f"  {r['name']}: Live {r['live']['caught']}/{r['truth']}, VOD {r['vod']['caught']}/{r['truth']} ({r['took']} s)", flush=True)
    recs.sort(key=lambda r: r["name"])
    res = {"checkout": er._describe(), "frequency": a.frequency, "sound": not a.no_sound, "tail": a.tail, "lead": a.lead, "summary": summary(recs), "recordings": recs}
    tag = f"{os.path.basename(os.path.normpath(a.corpus))}-{a.frequency}{'-nosound' if a.no_sound else ''}" + (f"-tail{a.tail:g}" if a.tail is not None else "") \
        + (f"-lead{a.lead:g}" if a.lead else "") + ("-holdout" if a.holdout else "")
    with open(os.path.join(a.out, tag + ".json"), "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1)
    print(json.dumps(res["summary"], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
