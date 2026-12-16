"""
The ledger's real-data check (Phase 1 of docs/plans/clip-intelligence-primary.md): import a data folder into a fresh
ledger and compare its counts with the files, exactly. Run it on a COPY of your data folder, never the original:

    set CLIPRADAR_DATA=<the copy>
    python scripts/ledger_check.py

It reads the copy's locations.json for the project folders. Counts compared:
  - moments per stream, and how many are kept and skipped (project.json, or a live session's moments.json)
  - versions (finished renders in queue.json)
  - posts per account and readings per post (performance.json)
Any mismatch is listed and the script exits with 1. Nothing is sent anywhere; Twitch isn't asked (network off).
"""

from __future__ import annotations

import collections
import json
import os
import sys
import time

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def _read(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def expected(roots: list, data: str, dir_stream: dict) -> dict:
    """The same counts, from the files alone. A stream opened in more than one folder counts each moment once (by its
    learn_key), with its newest folder's decision."""
    import ledger
    per = collections.defaultdict(dict)          # stream -> {learn_key: state}
    folders = collections.defaultdict(list)
    seen = set()
    for root in roots:
        for n in sorted(os.listdir(root)) if os.path.isdir(root) else []:
            wd = os.path.join(root, n)
            meta = _read(os.path.join(wd, "meta.json"))
            k = os.path.normcase(os.path.abspath(wd))
            if not isinstance(meta, dict) or k in seen:
                continue
            seen.add(k)
            sid = dir_stream.get("dir:" + k)
            if meta.get("live"):
                ms = ((_read(os.path.join(wd, "moments.json")) or {}).get("moments")) or []
                live_id = str(meta.get("live_id") or next((d.get("live") for d in ms if d.get("live")), "") or "")
                ds = [(ledger.moment_key({"live": d.get("live") or live_id}, d), d) for d in ms if isinstance(d, dict)]
            else:
                proj = _read(os.path.join(wd, "project.json"))
                if not isinstance(proj, dict):
                    continue
                pr = {"source": proj.get("source") or meta.get("source") or ""}
                ds = [(ledger.moment_key(pr, d), d) for d in (proj.get("clips") or []) + (proj.get("gems") or [])
                      if isinstance(d, dict)]
            if not ds:
                continue
            if sid is None:
                sid = f"(no stream for {n})"
            folders[sid].append(n)
            for key, d in ds:
                per[sid][key] = d.get("state") or ""
    streams = {sid: {"moments": len(v), "kept": sum(1 for s in v.values() if s == "kept"),
                     "skipped": sum(1 for s in v.values() if s == "skipped")} for sid, v in per.items()}
    q = _read(os.path.join(data, "queue.json")) or {}
    versions = len({it.get("id") for it in q.get("items") or [] if isinstance(it, dict) and it.get("status") == "done"
                    and it.get("id")})
    perf = (_read(os.path.join(data, "performance.json")) or {}).get("posts") or {}
    acct = collections.Counter(f"{p.get('platform')}:{p.get('account') or ''}" for p in perf.values()
                               if isinstance(p, dict) and p.get("platform"))
    # a post's Content report totals (6.8.0) are readings too, one per export day
    readings = {k: len({s.get("m") for s in p.get("snaps") or [] if isinstance(s, dict) and s.get("m")})
                + len(p.get("reports") or {} if isinstance(p.get("reports"), dict) else {})
                for k, p in perf.items() if isinstance(p, dict)}
    return {"streams": streams, "versions": versions, "posts_per_account": dict(acct),
            "readings_per_post": {k: v for k, v in readings.items() if v}, "folders": dict(folders)}


def main() -> int:
    data = os.environ.get("CLIPRADAR_DATA")
    if not data or not os.path.isdir(data):
        print("Set CLIPRADAR_DATA to a COPY of your data folder first.")
        return 2
    if os.path.normcase(os.path.abspath(data)) == os.path.normcase(os.path.expandvars(r"%LOCALAPPDATA%\ClipRadar")):
        print("That's your real data folder. Copy it and point CLIPRADAR_DATA at the copy.")
        return 2
    import ledger
    import locations
    for f in ("ledger.db", "ledger.db-wal", "ledger.db-shm"):
        if os.path.exists(os.path.join(data, f)):
            os.remove(os.path.join(data, f))
    roots = locations.project_roots()
    t0 = time.time()
    ledger.start(data_dir=data, roots=roots, network=False, wait=60)
    while ledger.status()["import"]["state"] not in ("done", "failed") and time.time() - t0 < 1800:
        time.sleep(0.2)
    took = time.time() - t0
    st = ledger.status()
    rep = ledger.report()
    ledger.stop()
    exp = expected(roots, data, rep.get("dir_aliases") or {})
    bad = []
    print(f"Imported in {took:.1f} s: {st['counts']}  failures={st['failures']}  import={st['import']['state']}")
    print(f"\nProject roots: {len(roots)}; folders with moments: {sum(len(v) for v in exp['folders'].values())}")
    print("\nMoments per stream (ledger / files)")
    for sid in sorted(set(exp["streams"]) | set(rep["streams"])):
        a, b = rep["streams"].get(sid, {}), exp["streams"].get(sid, {})
        same = all(a.get(k, 0) == b.get(k, 0) for k in ("moments", "kept", "skipped"))
        many = len(exp["folders"].get(sid, [])) > 1
        print(f"  {'ok ' if same else 'BAD'} {sid[:60]:60} moments {a.get('moments', 0):4}/{b.get('moments', 0):4}  "
              f"kept {a.get('kept', 0):3}/{b.get('kept', 0):3}  skipped {a.get('skipped', 0):4}/{b.get('skipped', 0):4}"
              + (f"  ({len(exp['folders'][sid])} folders)" if many else ""))
        if not same:
            bad.append(f"stream {sid}")
    tot = lambda d, k: sum(v.get(k, 0) for v in d.values())      # noqa: E731
    print(f"  total: moments {tot(rep['streams'], 'moments')}/{tot(exp['streams'], 'moments')}, "
          f"kept {tot(rep['streams'], 'kept')}/{tot(exp['streams'], 'kept')}, "
          f"skipped {tot(rep['streams'], 'skipped')}/{tot(exp['streams'], 'skipped')}")
    print(f"\nVersions (finished renders): {rep['versions']} / {exp['versions']}")
    if rep["versions"] != exp["versions"]:
        bad.append("versions")
    print("\nPosts per account (ledger / files)")
    for a in sorted(set(exp["posts_per_account"]) | set(rep["posts_per_account"])):
        x, y = rep["posts_per_account"].get(a, 0), exp["posts_per_account"].get(a, 0)
        print(f"  {'ok ' if x == y else 'BAD'} {a or '(none)':40} {x:5} / {y:5}")
        if x != y:
            bad.append(f"posts {a}")
    rr, er = rep["readings_per_post"], exp["readings_per_post"]
    diff = [k for k in set(rr) | set(er) if rr.get(k, 0) != er.get(k, 0)]
    print(f"\nReadings: {sum(rr.values())} / {sum(er.values())} on {len(rr)} / {len(er)} posts; posts that differ: "
          f"{len(diff)}")
    if diff:
        bad.append(f"readings on {len(diff)} posts")
    print(f"\nLinks between live moments and VOD moments: {rep.get('links') or {}}")
    print("\n" + ("MISMATCH: " + "; ".join(bad) if bad else "MATCH: every count agrees with the files"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
