"""
Moments it missed (6.15.0, F18 of docs/plans/clip-intelligence-future.md): what viewers clipped on Twitch, or you added
by hand, that Clip Radar hadn't suggested. Kept in the ledger (`viewer_moments`, written by ledger._import_dir each time a
project folder is read), so it's still there once the VOD is deleted. History shows it.

Viewers' clips are grouped into moments as scripts/rankmetrics.py groups them. A moment counts when two or more clips
were made of it, or it has 500+ views: one clip nobody watched says little. (The app's list doesn't say who made a clip,
so unlike the ranking test, one person clipping twice counts too.)
"""

from __future__ import annotations

import bisect
import json
import os
from typing import Optional

JOIN_S = 20.0           # clips that end this close together are of the same moment (scripts/rankmetrics.py)
PAYOFF_S = 10.0         # the end of the most viewed clip: where the moment itself is
MIN_CLIPS, MIN_VIEWS = 2, 500
LIST = 30               # how many missed moments the panel lists
NO_PEAK = 0.5           # a score up to this isn't a moment at all (analysis.moment_scores)
LOST_S = 10.0           # a recording missing this much more at one moment than at the one before has a hole between them
# why a moment wasn't suggested (6.53.0). cut: a suggestion is there and leaves its payoff out. edge: in the first or last
# minute, which an automatic list skips. merged: too close to a suggestion to be a clip of its own. below: it scored,
# under the list's bar. full: it was over the bar, and others took the places on the list
WHY = ("no_peak", "below", "full", "merged", "cut", "edge")
# 6.55.0: a live recording's reasons, from what it noted as it passed on a moment (live._pass) -> why. crowd: only one or
# two people in chat. learned: not like the clips you keep
LIVE_WHY = {"confidence": "below", "repeat": "merged", "crowd": "crowd", "learned": "learned"}
PASSED_FILE = "passed.jsonl"
PASSED_S = 5.0          # how far viewers' clips can be off in a recording (of_live, measured within 4.1 s)


def group(clips: list, duration: Optional[float] = None) -> list:
    """Viewers' clips as moments that count, in time order: {start, end, payoff: (a, b), clips, views, title}."""
    cs = []
    for c in clips or []:
        try:
            a, b, v = float(c["start"]), float(c["end"]), int(c.get("views") or 0)
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        if b > a and (not duration or a < duration):
            cs.append((a, b, v, str(c.get("title") or "")))
    parent = list(range(len(cs)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i, (a1, b1, _v, _t) in enumerate(cs):
        for j in range(i + 1, len(cs)):
            a2, b2 = cs[j][:2]
            if (a1 < b2 and a2 < b1) or abs(b1 - b2) <= JOIN_S:
                parent[root(j)] = root(i)
    groups: dict = {}
    for i, c in enumerate(cs):
        groups.setdefault(root(i), []).append(c)
    out = []
    for g in groups.values():
        top = max(g, key=lambda c: (c[2], c[1], c[0]))
        views = sum(c[2] for c in g)
        if len(g) >= MIN_CLIPS or views >= MIN_VIEWS:
            out.append({"start": min(c[0] for c in g), "end": max(c[1] for c in g),
                        "payoff": (max(top[0], top[1] - PAYOFF_S), top[1]), "clips": len(g), "views": views,
                        "title": top[3][:140]})
    return sorted(out, key=lambda m: (m["start"], m["end"]))


def _over(d: dict, a: float, b: float) -> bool:
    try:
        return min(float(d["end"]), b) - max(float(d["start"]), a) > 0
    except (KeyError, TypeError, ValueError):
        return False


def of_project(proj: dict, viewers: dict, duration: Optional[float] = None) -> Optional[list]:
    """The ledger's rows for one project: (start, end, title, views, clips, found, added). found: Clip Radar suggested
    it. added: you made a clip of it by hand. clips is 0 for one only you added. None when it says nothing about what
    Clip Radar misses: you asked for a set number of clips, or the video was already a clip."""
    st = proj.get("settings") if isinstance(proj.get("settings"), dict) else {}
    clips = [d for d in proj.get("clips") or [] if isinstance(d, dict)]
    if st.get("count") or any(d.get("whole") for d in clips):
        return None
    mine = [d for d in clips if d.get("manual")]
    found = [d for k in ("clips", "gems", "removed") for d in proj.get(k) or [] if isinstance(d, dict) and not d.get("manual")]
    rows, taken = [], set()
    for m in group((viewers or {}).get("clips") or [], duration):
        a, b = m["payoff"]
        by_me = [i for i, d in enumerate(mine) if _over(d, a, b)]
        taken.update(by_me)
        rows.append((m["start"], m["end"], m["title"], m["views"], m["clips"], int(any(_over(d, a, b) for d in found)),
                     int(bool(by_me))))
    for i, d in enumerate(mine):
        try:
            a, b = float(d["start"]), float(d["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if i not in taken and not any(_over(f, a, b) for f in found):
            rows.append((a, b, str(d.get("title") or "")[:140], 0, 0, 0, 1))
    return rows


def of_live(moments: list, started_at: float, viewers: dict, suggested: Optional[list] = None) -> list:
    """6.54.0: of_project's rows for a live recording, from the clips viewers made of the broadcast's VOD. Only to see what
    was missed: nothing here ranks a recording. suggested: more moments Clip Radar found ({start, end} in the recording).

    A recording is shorter than the broadcast: ads are left out, and a lost connection leaves a hole (53 minutes on one
    stream), so a VOD's time minus the recording's start is wrong after one. Each live moment knows when it aired (created
    less its latencies), which gives how much was missing by then. A clip between two moments that disagree by more than
    LOST_S may be in the hole, and one after the last moment may be after the recording ended: both are left out. Measured
    2026-12-30 by matching sound on 7 streams: within 4.1 s (docs/plans/ledger-full-use.md)."""
    marks = [(0.0, 0.0)]            # (seconds since started_at when it aired, seconds missing by then)
    ds, end = [], 0.0
    for d in moments:
        try:
            a, b, at = float(d["abs_start"]), float(d["abs_end"]), float(d["at"])
            ds.append({"start": a, "end": b, "manual": d.get("manual"), "title": d.get("title")})
            lat = d["lat"]
            aired = float(d["created"]) - sum(float(lat[k]) for k in ("ingest", "detect", "context")) - started_at
        except (KeyError, TypeError, ValueError):
            continue
        marks.append((aired, aired - at))
        end = max(end, aired + b - at)
    if len(marks) < 2:
        return []
    marks.sort()
    lead = started_at - float(viewers.get("created") or started_at)
    clips = []
    for c in viewers.get("clips") or []:
        t = float(c["end"]) - lead
        if not 0 < t <= end:
            continue
        i = bisect.bisect_right(marks, (t, float("inf")))
        before, after = marks[i - 1], marks[min(i, len(marks) - 1)]
        if abs(after[1] - before[1]) > LOST_S:
            continue
        lost = min(before, after, key=lambda m: abs(m[0] - t))[1]
        clips.append(dict(c, start=max(0.0, float(c["start"]) - lead - lost), end=t - lost))
    return of_project({"clips": ds + list(suggested or [])}, {"clips": clips}) or []


def note_passed(path: str, an, p: float, why: str):
    """A live recording passed on the moment at p: a line in its folder. Never stops the recording."""
    try:
        import detect
        if os.path.isfile(path):
            line = {"at": float(p), "why": why, "score": round(float(an.score[int(p)]), 2), "signals": detect.breakdown(an, int(p))}
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(line) + "\n")
    except Exception as e:      # noqa: BLE001
        print(f"  Couldn't note a moment passed on: {e}", flush=True)


def live_reasons(folder: str, rows: list, suggested: list) -> list:
    """6.55.0: explain's list for a live recording: what it noted nearest the end of each missed clip, where the moment is.
    Nothing noted there: nothing stood out. suggested: {start, end} of what it did suggest."""
    try:
        with open(os.path.join(folder, PASSED_FILE), encoding="utf-8") as f:
            noted = []
            for line in f:
                try:
                    d = json.loads(line)
                    noted.append((float(d["at"]), LIVE_WHY[d["why"]], d.get("score"), d.get("signals") or {}))
                except (ValueError, KeyError, TypeError):
                    continue                    # cut short by a crash
    except OSError:
        return []                               # recorded before 6.55.0
    out = []
    for a, b, *_rest in (r for r in rows if not r[5]):
        near = [d for d in noted if a - PASSED_S <= d[0] <= b + PASSED_S]
        # the last word on it when one moment was passed on twice
        _at, why, score, signals = min(reversed(near), key=lambda d: abs(d[0] - b)) if near else (0, "no_peak", None, {})
        if any(_over(d, a, b) for d in suggested):
            why = "cut"
        elif not near and b < 60:
            why = "edge"
        out.append({"start": a, "end": b, "why": why, "score": score, "signals": signals})
    return out


def explain(an, proj: dict, viewers: dict) -> list:
    """6.53.0: why each moment of_project calls missed was missed: [{start, end, why, score, signals}]. Worked out while the
    video's analysis is there and saved in project.json, which the ledger reads. Never stops the project being saved."""
    try:
        return _explain(an, proj, viewers)
    except Exception as e:      # noqa: BLE001
        print(f"  Couldn't work out why moments were missed: {e}", flush=True)
        return []


def _explain(an, proj: dict, viewers: dict) -> list:
    import analysis
    import detect
    rows = [r for r in of_project(proj, viewers, an.duration) or [] if not r[5]]
    s = an.score
    n = 0 if s is None else len(s)
    if not rows or n < 5:
        return []
    det = (proj.get("settings") or {}).get("detect") or detect.settings({})
    bar = max(analysis.standout_bar(an, det["sensitivity"]), 0.15 * float(s.max()))      # as pick_clips' floor
    edge = min(60, int(n * 0.03))
    found = [d for k in ("clips", "gems", "removed") for d in proj.get(k) or [] if not d.get("manual")]
    out = []
    for a, b, *_ in rows:
        i = min(int(a), n - 1)
        peak = i + int(s[i:max(i + 1, min(n, int(b) + 1))].argmax())
        score = float(s[peak])
        if any(_over(d, a, b) for d in found):
            why = "cut"
        elif score <= NO_PEAK:
            why = "no_peak"
        elif peak < edge or peak > n - 1 - edge:
            why = "edge"
        elif score <= bar:
            why = "below"
        else:
            trig = detect.find_trigger(an, peak, detect.preset(det["preset"])["back"])
            st, en, _ = analysis.smart_bounds(an, peak, None, det["min_len"], det["max_len"], trigger=trig)
            why = "merged" if any(_over(d, st - 4, en + 4) for d in found) else "full"
        out.append({"start": a, "end": b, "why": why, "score": round(score, 2), "signals": detect.breakdown(an, peak)})
    return out


def store(c, sid: str, rows: Optional[list], reasons: Optional[list] = None):
    """On the ledger's writer: this stream's rows, in place of the ones it had. reasons: explain's list."""
    by = {(d.get("start"), d.get("end")): d for d in reasons or [] if isinstance(d, dict)}

    def why(r: tuple) -> tuple:
        d = by.get((r[0], r[1])) if not r[5] else None
        return (str(d.get("why") or ""), d.get("score"), json.dumps(d.get("signals") or {})) if d else ("", None, "{}")
    c.execute("DELETE FROM viewer_moments WHERE stream_id=?", (sid,))
    c.executemany('INSERT INTO viewer_moments(stream_id, start, "end", title, views, clips, found, added, '
                  "why, score, signals) VALUES (?,?,?,?,?,?,?,?,?,?,?)", [(sid, *r, *why(r)) for r in rows or []])


def summary(streamer: str = "") -> dict:
    """History's "What it missed", for one streamer or all: how many of the moments viewers clipped Clip Radar suggested,
    and the missed ones, most viewed first, then the ones only you added."""
    import history
    out: dict = {"streams": 0, "clipped": 0, "found": 0, "added": 0, "missed": []}
    c = history._conn()
    if c is None:
        return out
    try:
        fam, _best = history._family_sets(c, history._numbers())
        merged = fam.get("merged") or {}
        where, args = "", []
        if streamer:
            names = history._group(streamer, merged)
            where, args = f" WHERE lower(s.streamer) IN ({history._in(names)})", list(names)
        frm = f" FROM viewer_moments v JOIN streams s ON s.stream_id = v.stream_id{where}"
        n = c.execute("SELECT count(DISTINCT CASE WHEN v.clips > 0 THEN v.stream_id END), sum(v.clips > 0), sum(v.clips > 0 AND v.found), "
                      f"sum(v.clips = 0){frm}", args).fetchone()
        out.update(streams=n[0] or 0, clipped=n[1] or 0, found=n[2] or 0, added=n[3] or 0)
        for a, b, title, views, clips, added, why, who, src, stitle, when in c.execute(
                'SELECT v.start, v."end", v.title, v.views, v.clips, v.added, v.why, lower(s.streamer), s.source, s.title, '
                f"coalesce(s.started_at, s.first_seen){frm}{' AND' if where else ' WHERE'} v.found = 0 "
                "ORDER BY v.clips = 0, v.views DESC, v.clips DESC, v.start LIMIT ?", args + [LIST]):
            out["missed"].append({"start": a, "end": b, "title": title, "views": views, "clips": clips, "added": bool(added),
                                  "why": why, "streamer": history._shown(who or "", merged), "stream": stitle or "", "when": when,
                                  "link": history.source_link(src or "", a)})
    except Exception:       # noqa: BLE001  a ledger from before 6.15.0, opened read-only
        return {"streams": 0, "clipped": 0, "found": 0, "added": 0, "missed": []}
    finally:
        c.close()
    return out
