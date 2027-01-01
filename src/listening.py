"""
Listening: what's said in a project's video, heard with Whisper and kept (moved from server.py, hardening phase 5b;
no changes). Each stretch of the VOD is transcribed once and the words reused for titles, the caption preview and
the render; the deep scan hears the whole VOD and finds quiet moments worth a clip (gems).

  ensure_words(pr, a, b, model, lang, …)   the words of a stretch, heard now or from the transcript cache
  start_listening(pid, …)                  a job that hears the clips (titles, captions)
  start_deep_scan(pid, …), deep_status(pr) the whole VOD heard, and the gems in it

Everything shared (projects, jobs, the job helpers…) stays in server.py and is read here as S.<name> at call time
(server.py's docstring says why). A test that swaps a name defined here swaps listening.<name>.
"""

from __future__ import annotations

import sys
if "server" not in sys.modules:
    # imported before server: server imports this module itself (at its end), so server is imported first
    # and this copy steps aside (the import then gives back the copy server loaded in full)
    del sys.modules[__name__]
    import server  # noqa: E402,F401
import json
import os
import time
from typing import Optional
import engine
import procjob
import analysis
import whisper
import ytextra
import streamsearch
import exports
import gamehold
import gems
import persist
import timing

import autopilot  # noqa: E402
import server as S  # noqa: E402  shared state and helpers, read as S.<name> at call time
import live_glue  # noqa: E402


# ---- deep scan: transcribe the whole VOD, then find quiet gems

def _deep_model(choice: str) -> str:
    if choice and choice != "auto":
        return choice
    # small only where Whisper really runs on the GPU: a CUDA device without NVIDIA's libraries ran "small" on
    # the CPU, several times slower than "base" (4.36)
    import gpu
    return "small" if gpu.whisper_gpu_ok() or gpu.vulkan_usable() else "base"


def deep_status(pr: dict) -> dict:
    j = S.jobs.get(pr.get("deep_job", ""))
    st = {"state": "none", "progress": 0.0, "step": "", "model": pr.get("deep_model", ""), "error": "",
          "gems": len(pr.get("gems", [])), "can": whisper.whisper_available() and pr["info"].get("has_audio", False),
          "eta": None, "estimate": None, "stalled": False, "cancelling": False}
    if pr.get("deep_done"):
        st["state"] = "done"
        st["progress"] = 1.0
    if j:
        st.update(progress=j["progress"], step=j["step"])
        if j["status"] == "running":
            st["state"] = "running"
            st["cancelling"] = bool(j.get("cancelling"))      # 5.24.0: Stop pressed, still finishing
            st["eta"] = j.get("eta")
            # 5.21.0: no progress for a while says so, instead of a bar that just sits there
            st["stalled"] = time.time() - float(j.get("moved") or j.get("started") or time.time()) > STALL_AFTER
        elif j["status"] == "error":
            st.update(state="error", error=j.get("error") or "")
        elif j["status"] == "cancelled" and not pr.get("deep_done"):
            st["state"] = "cancelled"
    if st["state"] != "running" and st["state"] != "done" and st["can"] and "analysis" in pr:
        try:
            model = pr.get("deep_model") or _deep_model("auto")
            st["estimate"] = round(_left(pr, model, pr.get("deep_lang", ""), 0.0) / speed(model), 0)
        except Exception:
            pass
    return st


# ---- 5.21.0: how long a Deep scan takes on this PC

SCAN_STEP = 300.0       # seconds of the stream heard in one go (it was 60: a fresh read of the sound, and Whisper's speech
                        # detector, every minute)
SMALL_STEP = 60.0       # a stretch whose sound can't be read is tried again a minute at a time, so only those minutes go
LISTEN_WAIT = 120.0     # at most this long waiting for the clips' titles before the scan starts anyway (it waited for ever)
STALL_AFTER = 300.0     # no progress for this long: Results says so, with what to do
SAVE_EVERY = 120.0      # what's been heard is saved at least this often, so a scan stopped part way carries on from there
TOO_MUCH_BAD = 0.5      # more than this share of the stream unreadable: an error; less: skipped, and said in the log
# seconds of stream heard per second, before this PC has been measured (beam 1, with the speech detector skipping quiet)
GUESS = {"cuda": {"tiny": 80, "base": 60, "small": 35, "medium": 15, "large-v3": 8},
         "vulkan": {"tiny": 40, "base": 30, "small": 15, "medium": 6, "large-v3": 3},
         "cpu": {"tiny": 35, "base": 20, "small": 7, "medium": 2.5, "large-v3": 1}}
# (measured 5.21.0, base on 4 CPU cores: 40x with half the stretch quiet, 23x the old way; a stream talks more than that)


def _where() -> str:
    import gpu
    try:
        if gpu.whisper_gpu_ok():
            return "cuda"
        if gpu.mode() != "cpu" and gpu.vulkan_usable():
            return "vulkan"
    except Exception:
        pass
    return "cpu"


def _speed_file() -> str:
    import paths
    return os.path.join(str(paths.DATA_DIR), "deepscan_speed.json")


def speed(model: str, where: str = "") -> float:
    """Seconds of stream a Deep scan hears per second on this PC with this model: measured on earlier scans, or a guess."""
    where = where or _where()
    got = persist.read_json(_speed_file(), {})
    v = got.get(f"{where}|{model}") if isinstance(got, dict) else None
    if isinstance(v, (int, float)) and v > 0:
        return float(v)
    return float(GUESS.get(where, GUESS["cpu"]).get(model, 4))


def _remember(model: str, rate: float, where: str = ""):
    where = where or _where()
    got = persist.read_json(_speed_file(), {})
    got = got if isinstance(got, dict) else {}
    k = f"{where}|{model}"
    old = got.get(k)
    got[k] = round(rate if not isinstance(old, (int, float)) else 0.5 * old + 0.5 * rate, 2)
    try:
        persist.write_json(_speed_file(), got)
    except OSError:
        pass


START_GUESS = 20.0      # seconds to load Whisper and start reading the sound, until it's been timed here (5.45.0)


def start_seconds(model: str) -> float:
    """Seconds before hearing gets going: loading the model (unless it's loaded) and reading the sound out."""
    import whisper
    if model in getattr(whisper, "_whisper_cache", {}):
        return 3.0
    got = persist.read_json(_speed_file(), {})
    v = got.get(f"start|{_where()}|{model}") if isinstance(got, dict) else None
    return float(v) if isinstance(v, (int, float)) and v > 0 else START_GUESS


def note_start(model: str, seconds: float) -> None:
    """The first stretch took `seconds` more than hearing it should: loading, kept for start_seconds."""
    if not 0 < seconds < 600:
        return
    got = persist.read_json(_speed_file(), {})
    got = got if isinstance(got, dict) else {}
    k = f"start|{_where()}|{model}"
    old = got.get(k)
    got[k] = round(seconds if not isinstance(old, (int, float)) else 0.5 * old + 0.5 * seconds, 1)
    try:
        persist.write_json(_speed_file(), got)
    except OSError:
        pass


def _left(pr: dict, model: str, lang: str, at: float) -> float:
    """Seconds of the stream from at to its end that haven't been heard with model yet."""
    dur = pr["analysis"].duration
    tx = pr.get("tx", {}).get(f"{model}|{lang}") or {}
    done = sum(max(0.0, min(b, dur) - max(a, at)) for a, b in tx.get("covered", []))
    return max(0.0, dur - at - done)


def fmt_left(seconds: float) -> str:
    """"about 25 min", "about 1 h 10 min", "under a minute"."""
    if seconds < 45:        # 5.45.0: 89 s rounded down to "under a minute"
        return "under a minute"
    m = max(1, int(round(seconds / 60)))
    if m < 60:
        return f"about {m} min"
    return f"about {m // 60} h" + (f" {m % 60} min" if m % 60 else "")


def _covered(pr: dict, model: str, lang: str) -> float:
    tx = pr.get("tx", {}).get(f"{model}|{lang}")
    if not tx:
        return 0.0
    return sum(b - a for a, b in tx["covered"]) / max(1.0, pr["analysis"].duration)


def _update_gems(pid: str, model: str, lang: str):
    pr = S.projects[pid]
    tx = pr.get("tx", {}).get(f"{model}|{lang}")
    if not tx:
        return
    words = tx["words"]
    taken = [(c["start"], c["end"]) for c in pr["clips"]]
    found, _curve = gems.find(pr["analysis"], words, taken, chat=pr["chat"], chat_delay=pr["chat_delay"])
    old = {g["id"]: g for g in pr.get("gems", [])}
    out, used = [], {c.get("title", "").lower() for c in pr["clips"]}
    fresh = []
    S._number(pr, found, "gem")
    gone = S._removed_nums(pr)
    found = [g for g in found if g.id not in gone]
    for g in found:
        o = old.pop(g.id, None)
        if o:
            out.append(o)
        else:
            fresh.append(g)
    # gems you already did something with stay, even if a later pass ranks them out
    out += [g for g in old.values() if persist.touched(g)]
    for d in S.clip_dicts(pid, fresh, kind="gem"):
        ws = [w for w in words if d["start"] - S.TX_MARGIN <= w["start"] <= d["end"] + S.TX_MARGIN]
        d["words"] = ws
        S._title_clip(pr, d, ws, used)
        d["listened"] = True
        d["kind"] = "gem"
        out.append(d)
    out.sort(key=lambda d: -d.get("score", 0))
    pr["gems"] = out
    S.save_project_soon(pid)


def start_deep_scan(pid: str, model: str, lang: str):
    pr = S.projects[pid]
    if pr.get("analysis") is None:
        raise RuntimeError("This recording has no saved analysis. Open it with Find clips before using Deep scan.")
    if not whisper.whisper_available():
        raise RuntimeError("Deep scan needs Whisper, which isn't available in this install.")
    if not pr["info"].get("has_audio"):
        raise RuntimeError("This video has no sound to transcribe.")
    old = S.jobs.get(pr.get("deep_job", ""))
    if old and old["status"] == "running":
        return old
    model = _deep_model(model)
    job = S.new_job("deepscan")
    job["started"] = job["moved"] = time.time()
    pr.update(deep_job=job["id"], deep_model=model, deep_lang=lang, deep_done=False)
    dur = pr["analysis"].duration

    def go():
        check, log = S.job_check(job), S.job_logger(job)
        where = _where()
        log(f"Deep scan with Whisper '{model}' ({where}): transcribing the whole stream.")
        # titles for the suggested clips come first, but not for ever: a titling job that's slow (or stuck) used to
        # hold the scan at "getting Whisper ready" with nothing moving
        waited = time.time()
        # 5.30.0: a time left from the start (this PC's speed), not only once the first stretch has been heard
        job["eta"] = round(_left(pr, model, lang, 0.0) / max(speed(model, where), 0.01))

        def say(text: str):
            job["step"] = text + (f" · {fmt_left(job['eta'])} left" if job.get("eta") else "")

        while ((S.jobs.get(pr.get("listen_job", "")) or {}).get("status") == "running"
               and time.time() - waited < LISTEN_WAIT):
            say("Deep scan: letting the clips' titles finish first")
            job["moved"] = time.time()
            check()
            time.sleep(0.5)
        say("Deep scan: getting Whisper ready")
        job["moved"] = time.time()
        stats: dict = {}
        heard, spent, first = 0.0, 0.0, True       # stream seconds heard this run, and the seconds it took
        bad: list = []                             # stretches whose sound couldn't be read
        last_gems, last_save = 0.0, time.time()
        held = [0.0]                               # seconds the stretch being heard waited for another job's Whisper

        def show(at: float):
            job["progress"] = round(min(1.0, at / dur), 4) if dur else 1.0
            job["moved"] = time.time()
            rate = heard / spent if heard >= 120 and spent > 0 else speed(model, where)
            left = _left(pr, model, lang, at) / max(rate, 0.01)
            job["eta"] = round(left)
            job["step"] = f"Deep scan {int(job['progress'] * 100)}% · {fmt_left(left)} left"

        def wait(holder: str):
            # 5.23.1: another job has Whisper (Suggest segments, a render's captions): said, and not taken for a stall
            say("Deep scan: " + waiting_text(holder))
            job["moved"] = time.time()
            held[0] += whisper.WAIT_POLL           # not this PC's listening speed

        def hear(a: float, b: float) -> bool:
            """[a, b] heard (or already heard); False when its sound couldn't be read."""
            nonlocal heard, spent, first
            todo = _left(pr, model, lang, a) - _left(pr, model, lang, b)
            before = stats.get("unreadable", 0)
            t0, held[0] = time.time(), 0.0
            ensure_words(pr, a, b, model, lang, check, stats, task="scan", progress=lambda f: show(a + f * (b - a)),
                         waiting=wait)
            took = max(0.0, time.time() - t0 - held[0])
            if stats.get("unreadable", 0) > before:
                return False
            # the first stretch also loads Whisper (and may download it): it doesn't count toward this PC's speed
            if todo >= 30 and not first:
                heard += todo
                spent += took
            first = first and todo < 30
            return True

        a = 0.0
        while a < dur:
            check()
            b = min(dur, a + SCAN_STEP)
            if not hear(a, b):
                # a minute at a time, so only the minutes that really can't be read are skipped
                x = a
                while x < b:
                    check()
                    y = min(b, x + SMALL_STEP)
                    if not hear(x, y):
                        if bad and abs(bad[-1][1] - x) < 0.01:
                            bad[-1] = (bad[-1][0], y)
                        else:
                            bad.append((x, y))
                    x = y
            show(b)
            if b - last_gems >= 900 or b >= dur:
                _update_gems(pid, model, lang)           # gems show up while the scan goes on
                last_gems = b
            if time.time() - last_save >= SAVE_EVERY:
                _save_transcripts(pr)                    # stopped part way, the next scan carries on from here
                last_save = time.time()
            a = b
        if heard >= 300 and spent > 0:
            _remember(model, heard / spent, where)
        _save_transcripts(pr)
        streamsearch.wake()             # 6.74.0: what it heard can be searched
        lost = sum(y - x for x, y in bad)
        if dur and lost >= TOO_MUCH_BAD * dur:
            # not "done, no gems": say the sound couldn't be read, so Retry means something
            raise RuntimeError(f"Couldn't read the video's sound from {engine.fmt_ts(bad[0][0])}. "
                               "The file may be damaged or still downloading.")
        pr["deep_done"] = True
        job["eta"] = 0
        if bad:
            end = bad[-1][1] >= dur - 0.01
            log(f"Couldn't read the sound in {len(bad)} stretch(es), {engine.fmt_ts(lost)} in all; they were skipped"
                + (f" (the sound stops at {engine.fmt_ts(bad[-1][0])}: the file may still be downloading)." if end else "."))
        n = len(pr.get("gems", []))
        log(f"Deep scan done: {n} quiet gems.")
        return {"gems": n}
    S.run_job(job, go)
    return job


def _tx_file(pr: dict) -> str:
    return os.path.join(pr["workdir"], "transcripts.json")


def _video_sig(pr: dict) -> str:
    try:
        st = os.stat(pr["video"])
        return f"{st.st_size}:{int(st.st_mtime)}"
    except OSError:
        return ""


def _load_transcripts(pr: dict):
    """Transcripts made before for this VOD (deep scans, captions) so nothing is transcribed twice."""
    try:
        with open(_tx_file(pr), encoding="utf-8") as f:
            data = json.load(f)
        if data.get("video") != _video_sig(pr):
            return
        pr["tx"] = {k: {"words": v["words"], "covered": [tuple(x) for x in v["covered"]],
                        "rough": [tuple(x) for x in v.get("rough", [])], # 6.59.0: a file from before then has no exact word times from the card: captions hear those again
                        "light": [tuple(x) for x in v.get("light" if data.get("exact") else "rough", [])]}
                    for k, v in data.get("tx", {}).items()}
    except (OSError, ValueError, KeyError, TypeError):
        pass


def _save_transcripts(pr: dict):
    if pr.get("live") or not pr.get("tx"):
        return
    tmp = _tx_file(pr) + ".tmp"
    try:
        with pr["tx_lock"]:
            data = {"video": _video_sig(pr), "exact": True, "tx": {k: {"words": v["words"], "covered": v["covered"],
                                                         "rough": v.get("rough", []), "light": v.get("light", [])}
                                                     for k, v in pr["tx"].items()}}
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, _tx_file(pr))
    except OSError:
        pass


# ---- transcript cache: each stretch of the VOD is transcribed once, then reused
#      for titles, the live caption preview, and the final render

def _tx(pr: dict, model: str, lang: str) -> dict:
    return pr.setdefault("tx", {}).setdefault(f"{model}|{lang}", {"words": [], "covered": []})


def _heard(tx: dict, task: str, on_card: bool) -> list:
    """The stretches of tx this task can use. A caption leaves out the rough ones, or, when it's heard on the card itself, only
    those heard for a title or a Deep scan: with the lighter model (6.19.0), or without exact word times (6.59.0)."""
    if task != "captions":
        return tx["covered"]
    return _without(tx["covered"], tx.get("light" if on_card else "rough", []))


def _vocab(pr: dict) -> str:
    """Names and words Whisper should expect for this stream: the streamer, the emotes its chat used most, your list."""
    es = getattr(pr.get("analysis"), "_emotes", None)
    return exports.prompt(S._streamer_name(pr), list(es.by_name) if es else None, exports.load().get("vocab"),
                          _emotes_used(pr.get("chat"), es) if es else None)


_used_cache: dict = {}


def _emotes_used(chat, es) -> dict:
    """How many chat messages used each of the channel's emotes (6.45.0), counted once per chat."""
    if not chat:
        return {}
    key = (id(chat), len(chat), id(es))
    got = _used_cache.get(key)
    if got is None:
        got = {}
        names = es.by_name
        for m in chat:
            text = m[1] if isinstance(m, (tuple, list)) and len(m) > 1 else ""
            for tok in set(str(text).split()):
                if tok in names:
                    got[tok] = got.get(tok, 0) + 1
        _used_cache.clear()
        _used_cache[key] = got
    return got


def _without(spans: list, cut: list) -> list:
    """spans with every stretch in cut taken out."""
    for ca, cb in cut:
        spans = [s for a, b in spans for s in ((a, min(b, ca)), (max(a, cb), b)) if s[1] > s[0]]
    return spans


# 5.23.1: what each kind of listening is called while another job waits for Whisper ("Waiting for the Deep scan to finish
# hearing 1:20:00 to 1:25:00…")
WHO = {"scan": "the Deep scan", "titles": "the clips' titles", "captions": "captions"}


def waiting_text(holder: str) -> str:
    """"Waiting for the Deep scan to finish hearing 1:20:00 to 1:25:00…": what a job waiting for Whisper says."""
    if holder in gamehold.SAYS.values():
        return f"Waiting for {holder}…"
    return f"Waiting for {holder or 'another job using the speech model (Whisper)'} to finish…" if " to finish " not in holder \
        else f"Waiting for {holder}…"


def ensure_words(pr: dict, a: float, b: float, model: str, lang: str, check=lambda: None,
                 stats: Optional[dict] = None, task: str = "captions", timer: Optional[timing.Timer] = None,
                 progress=None, who: str = "", waiting=None, include_overlap=False) -> list:
    """Transcript words (absolute times) for [a, b] of the VOD, transcribing any missing parts.
    A stretch whose sound can't be read isn't marked as done (so it's tried again later) and is
    counted in stats["unreadable"]. task: "titles", "scan" or "captions" (gpu.choose). Words from the
    Vulkan engine are marked rough: good for a title, but a caption hears that stretch again on
    faster-whisper, or the words the card guessed for a title would end up burned into the clip.
    who: what this listening is called while another job waits for Whisper (by default, from task); waiting(holder):
    called every half second while another job has Whisper (holder: what that job is doing, "" if it didn't say)."""
    dur = S._media_end(pr)
    a, b = max(0.0, a), min(dur, b) if dur is not None else b
    import gpu
    pick = gpu.choose(task, model, lambda m: print(f"  {m}", flush=True))
    on_card = pick["engine"] == "vulkan"
    rough = on_card or task == "scan"
    light = on_card and task != "captions"
    timer = timer or timing.Timer("words")
    heard = "Whisper (card)" if on_card or gpu.whisper_gpu_ok() else "Whisper (CPU)"
    # the lock covers the transcript, not the listening: a title being heard mustn't hold up a render's captions (measured,
    # 31 titles and a Deep scan: 35 to 62 s waiting for 15 to 52 s of Whisper)
    t0 = time.time()
    with procjob.held(pr["tx_lock"], check):
        timer.add("waiting for other listening", time.time() - t0)
        tx = _tx(pr, model, lang)
        gaps, cur = [], a
        for ca, cb in sorted(_heard(tx, task, on_card)):
            if cb <= cur:
                continue
            if ca > cur:
                gaps.append((cur, min(ca, b)))
            cur = max(cur, cb)
            if cur >= b:
                break
        if cur < b:
            gaps.append((cur, b))
    for ga, gb in gaps:
        if gb - ga < 0.5:
            continue
        check()
        pad_a, pad_b = max(0.0, ga - 1.0), gb + 1.0   # a little overlap so edge words aren't cut
        t0 = time.time()
        audio = whisper.extract_audio(pr["video"], pad_a, pad_b - pad_a)
        timer.add("reading the sound", time.time() - t0)
        if audio is None:
            if stats is not None:
                stats["unreadable"] = stats.get("unreadable", 0) + 1
            continue
        new = []
        if audio.size >= 1600:
            t0 = time.time()
            kw = {}
            if progress is not None:
                # how far into [a, b] Whisper has got (5.21.0: Deep scan's bar moves while a stretch is heard)
                kw["progress"] = lambda f, ga=ga, gb=gb: progress(min(1.0, (ga - a + f * (gb - ga)) / max(1e-6, b - a)))
            # 5.45.0: which video: a job waiting on another video's titles showed that video's times as if they were its own
            name = (pr.get("title") or os.path.splitext(os.path.basename(pr.get("video") or ""))[0] or "").strip()
            name = f" on {name[:40]}" if name else ""
            label = f"{who or WHO.get(task, 'captions')}{name} to finish hearing {engine.fmt_ts(ga)} to {engine.fmt_ts(gb)}"

            def still(ga=ga, gb=gb) -> bool:
                # 5.32.0: after waiting for another job's Whisper: is any of this stretch still unheard? (Suggest segments
                # and a Deep scan on the same video each heard every stretch the other had just heard)
                with pr["tx_lock"]:
                    return sum(b2 - a2 for a2, b2 in _without([(ga, gb)], _heard(tx, task, on_card))) >= 0.5
            try:
                found = whisper.transcribe(audio, model, lang, lambda m: None, prompt=_vocab(pr), pick=pick, check=check,
                                           who=label, waiting=waiting, still=still, **kw)
            except whisper.Unneeded:
                if stats is not None:
                    stats["shared"] = stats.get("shared", 0.0) + (gb - ga)
                continue
            timer.add(heard, time.time() - t0)
            new = [{"start": round(w["start"] + pad_a, 3), "end": round(w["end"] + pad_a, 3), "word": w["word"]} for w in found]
        with procjob.held(pr["tx_lock"], check):
            # heard on the card, it gives way to any part a caption finished meanwhile
            # 5.21.0: Deep scan's words are rough too (heard quickly, beam 1): a caption hears its stretch again
            for sa, sb in _without([(ga, gb)], _without(tx["covered"], tx.get("rough", []))) if rough else [(ga, gb)]:
                tx["words"] = sorted([w for w in tx["words"] if not (sa <= (w["start"] + w["end"]) / 2 < sb)]
                                     + [w for w in new if sa <= (w["start"] + w["end"]) / 2 < sb], key=lambda w: w["start"])
                tx["covered"].append((sa, sb))
                tx["rough"] = _without(tx.get("rough", []), [(sa, sb)]) + ([(sa, sb)] if rough else [])
                tx["light"] = _without(tx.get("light", []), [(sa, sb)]) + ([(sa, sb)] if light else [])
            # merge intervals
            merged = []
            for ca, cb in sorted(tx["covered"]):
                if merged and ca <= merged[-1][1] + 0.01:
                    merged[-1] = (merged[-1][0], max(merged[-1][1], cb))
                else:
                    merged.append((ca, cb))
            tx["covered"] = merged
    with procjob.held(pr["tx_lock"], check):
        return [w for w in tx["words"] if (w["end"] > a if include_overlap else w["start"] >= a) and w["start"] < b]


def start_listening(pid: str, order: list, model: str, lang: str):
    """Background job: transcribe each suggested clip and give it a proper title."""
    pr = S.projects[pid]
    old = S.jobs.get(pr.get("listen_job", ""))
    if old and old["status"] == "running":
        S.cancel_job(old)
    job = S.new_job("listen")
    pr["listen_job"] = job["id"]
    yt_words = bool((pr.get("yt") or {}).get("words"))
    can_listen = (whisper.whisper_available() and pr["info"]["has_audio"]) or yt_words

    def go():
        check = S.job_check(job)
        ver = pr.get("clips_ver", 0)
        ids = [i for i in order if any(c["id"] == i for c in pr["clips"])]
        ids += [c["id"] for c in pr["clips"] if c["id"] not in ids]
        todo = [i for i in ids if not next((c for c in pr["clips"] if c["id"] == i), {}).get("listened")]
        t_start = time.time()
        timer = timing.Timer("titles", pr.get("title") or "")
        if todo:
            how = "YouTube's captions" if yt_words else f"Whisper {model}" if can_listen else "chat only"
            print(f"  Titling {len(todo)} clips ({how})...", flush=True)
        for n, cid in enumerate(todo):
            check()
            if pr.get("clips_ver", 0) != ver:
                return
            d = next((c for c in pr["clips"] if c["id"] == cid), None)
            if not d or d.get("listened"):
                continue
            job["step"] = f"Listening to clip {n + 1} of {len(todo)}"
            words = []
            if can_listen:
                gated = bool(pr.get("live"))
                try:
                    if gated:
                        what = gamehold.says("titles")
                        job["step"] = f"Waiting for {what}" if what else "Waiting for other moments to be listened to" if live_glue.live_gate.queued() or live_glue.live_gate.busy else job["step"]
                        t0 = time.time()
                        live_glue.live_gate.acquire(live_glue._live_prio(d), check)
                        timer.add("waiting for other moments", time.time() - t0)
                        job["step"] = f"Listening to clip {n + 1} of {len(todo)}"
                    try:
                        if yt_words:
                            # YouTube's own captions: titles and cut points right away, no Whisper
                            words = ytextra.words_in(pr["yt"], d["start"] - S.TX_MARGIN, d["end"] + S.TX_MARGIN)
                        else:
                            words = ensure_words(pr, d["start"] - S.TX_MARGIN, d["end"] + S.TX_MARGIN, model, lang, check, task="titles",
                                                 timer=timer, waiting=lambda holder: job.update(step=waiting_text(holder)))
                    finally:
                        if gated:
                            live_glue.live_gate.release()
                except engine.Cancelled:
                    raise
                except Exception as e:
                    S.job_logger(job)(f"Couldn't transcribe clip: {str(e)[:160]}")
            used = {c["title"].lower() for c in pr["clips"] if c is not d and c.get("listened")}
            sess = S.live_sessions.get(pr.get("live", ""))
            if sess:   # live moments are separate projects; don't repeat titles across the stream
                used |= {S.projects[m]["clips"][0]["title"].lower() for m in sess.moments
                         if m != pid and m in S.projects and S.projects[m]["clips"] and S.projects[m]["clips"][0].get("listened")}
            if words and not d.get("trimmed") and not d.get("manual") and not d.get("userTrim") \
                    and d.get("state") != "kept":
                # never start or stop mid-sentence
                fixed = (d.get("len_mode") or pr.get("length") or 0) > 0
                limits = pr.get("detect") or {}
                low = 3 if fixed else limits.get("min_len", analysis.MIN_LEN)
                high = float("inf") if fixed else limits.get("max_len", analysis.MAX_LEN)
                a2, b2 = analysis.refine_with_words(d["start"], d["end"], d.get("peak", d["start"]), words,
                                                  max_len=analysis.MAX_LEN if fixed else high,
                                                  max_move=3.0 if fixed else 8.0)
                a2 = round(max(0.0, a2), 2)
                b2 = round(min(S._media_end(pr) or b2, b2), 2)
                if low <= round(b2 - a2, 2) <= high and (abs(a2 - d["start"]) > 0.05 or abs(b2 - d["end"]) > 0.05):
                    d["start"], d["end"] = round(a2, 2), round(b2, 2)
                    d["orig"] = [d["start"], d["end"]]
                    if d.get("abs_start") is not None and d.get("at") is not None:
                        off = d["at"] - d.get("peak", 0)
                        d["abs_start"], d["abs_end"] = round(off + d["start"], 1), round(off + d["end"], 1)
            d["words"] = words
            t0 = time.time()
            S._title_clip(pr, d, words, used)
            timer.add("writing the title", time.time() - t0)
            d["listened"] = True
            autopilot.clip_titled(pid, d)
            job["progress"] = (n + 1) / max(1, len(todo))
            if not pr.get("live"):
                S.save_project_soon(pid, 3.0)
        if todo:
            print(f"  Titled {len(todo)} clips in {time.time() - t_start:.0f} s.", flush=True)
            if timer.steps:
                timer.done()
        if not pr.get("live"):
            _save_transcripts(pr)
        return {"ok": True}
    S.run_job(job, go)
    return job
