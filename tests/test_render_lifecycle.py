"""
The render lifecycle through the real queue and the real FFmpeg: a render goes queued → validating →
preparing → rendering → verifying → done, each attempt is recorded, a percentage is only reported
while FFmpeg is really encoding, failures name their cause, only transient ones are retried by
themselves (once), cancelling stops FFmpeg and leaves nothing behind, a broken output is never shown
as a finished clip, and a clip that keeps crashing the app isn't restarted forever.

  python tests/test_render_lifecycle.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import engine  # noqa: E402
import render  # noqa: E402
import exports  # noqa: E402
import persist  # noqa: E402
import server  # noqa: E402
import render_queue  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


# ---- pure parts first: these run without FFmpeg
k, msg, _ = server.classify_render_error(engine.RenderInputError("source_range", "This clip starts after the end."))
check("a clip outside the video is its own kind, not retried", k == "source_range" and k not in server.RETRYABLE, k)
k, msg, _ = server.classify_render_error(RuntimeError("ffmpeg render failed:\nFFmpeg made no progress for 120 seconds and was stopped."))
check("a stalled FFmpeg is a retryable stall", k == "stalled" and k in server.RETRYABLE, (k, msg))
for raw, want in (("[Parsed_crop_0 @ 0x1] Failed to configure input pad on Parsed_crop_0\nError reinitializing filters!", "layout"),
                  ("Task finished with error code: -22 (Invalid argument)\nError reinitializing filters!", "layout"),
                  ("[vost#0:0/libx264] Could not open encoder before EOF\nError while opening encoder", "encoder"),
                  ("moov atom not found", "source_damaged")):
    k = server.classify_render_error(RuntimeError(raw))[0]
    check(f"FFmpeg's '{raw.splitlines()[0][:40]}…' is classed as {want}", k == want, k)
# 4.41: "Your PC ran out of memory" only when it did. The graphics card's memory and FFmpeg's "Cannot allocate memory"
# (which it says for things that aren't memory at all) were both called the PC's, on PCs with gigabytes free
import locations  # noqa: E402
_mem = locations.memory
try:
    locations.memory = lambda: {"free": 12 * 1024 ** 3, "total": 32 * 1024 ** 3}
    for raw, want in (("ffmpeg render failed:\n[h264_nvenc @ 0x1] OpenEncodeSession failed: out of memory (10)", "gpu_memory"),
                      ("Couldn't transcribe the clip to censor it (CUDA failed with error out of memory).", "gpu_memory"),
                      ("ffmpeg render failed:\nError while filtering: Cannot allocate memory", "ffmpeg_memory"),
                      ("ffmpeg render failed:\n[Parsed_crop_2] Failed to configure input pad on Parsed_crop_2\n"
                       "Error reinitializing filters!\nCannot allocate memory", "layout")):
        k, msg, _ = server.classify_render_error(RuntimeError(raw))
        check(f"with 12 GB free, '{raw.splitlines()[-1][:40]}…' is {want}", k == want and "Your PC ran out" not in msg, (k, msg))
    k, msg, _ = server.classify_render_error(MemoryError())
    check("Python itself out of memory is the PC's", k == "memory" and "Your PC ran out of memory" in msg, (k, msg))
    locations.memory = lambda: {"free": 300 * 1024 ** 2, "total": 8 * 1024 ** 3}
    k, msg, _ = server.classify_render_error(RuntimeError("ffmpeg render failed:\nError while filtering: Cannot allocate memory"))
    check("with 300 MB free, it is the PC's memory", k == "memory" and "Your PC ran out of memory" in msg, (k, msg))
    check("all of them can be retried", {"memory", "gpu_memory", "ffmpeg_memory"} <= server.RETRYABLE)
finally:
    locations.memory = _mem
check("deterministic failures aren't retryable", not ({"layout", "encoder", "source_damaged", "source_missing",
                                                      "captions", "disk_full"} & server.RETRYABLE))
red = server.redact("--twitch-token abc oauth:SECRET1 https://x/v?token=SECRET2&a=1 Authorization: Bearer SECRET3 "
                    + os.path.expanduser("~") + "/clips")
check("diagnostics never carry tokens", not any(t in red for t in ("SECRET1", "SECRET2", "SECRET3")), red)
check("and show the home folder as ~", os.path.expanduser("~") not in red, red)

# restarting after a crash mid-render: once it starts again, twice it waits for Retry
QV = persist.QUEUE_V
base = {"id": "c1", "pid": "p", "start": 0, "end": 5, "title": "t", "status": "rendering", "progress": 0.4,
        "history": [{"n": 1, "outcome": "running", "started": 1.0}]}
got = persist.restore_queue({"v": QV, "items": [dict(base)]})
check("a render cut off by a crash starts again after a restart", got and got[0]["status"] == "queued"
      and got[0]["interrupted"] == 1 and got[0]["history"][-1]["outcome"] == "interrupted", got)
again = dict(got[0], status="rendering")
got = persist.restore_queue({"v": QV, "items": [again]})
check("cut off twice in a row: it waits for Retry instead of crashing the app again",
      got and got[0]["status"] == "error" and got[0]["error_kind"] == "interrupted" and "Retry" in got[0]["error"], got)

# A stalled speech model must release the render attempt, without delivering a captionless or uncensored clip.
from unittest.mock import patch  # noqa: E402
import safety  # noqa: E402

fake_clip = {"start": 10.0, "end": 15.0, "title": "Clip", "id": "test"}
fake_project = {"info": {"has_audio": True}}
clock = [0.0]

def stuck_words(*args, **kwargs):
    clock[0] += render_queue.HEAR_STILL + 1        # not a sign of progress all that time
    args[5]()  # the caption-specific cancellation/deadline check
    return []

for censor in ("off", "bleep"):
    clock[0] = 0.0
    with patch.object(safety, "load_config", return_value=dict(safety.DEFAULTS, censor=censor)),             patch.object(render_queue.whisper, "whisper_available", return_value=True),             patch.object(render_queue.listening, "ensure_words", side_effect=stuck_words),             patch.object(render_queue.time, "monotonic", side_effect=lambda: clock[0]):
        try:
            render_queue._render_inputs(dict(fake_clip), fake_project, render.RenderOpts(captions=True), lambda: None, preview=True)
            check(f"caption timeout with censor {censor} stops the render", False)
        except engine.RenderInputError as exc:
            check(f"caption timeout with censor {censor} stops the render", exc.kind == "caption_timeout" and exc.kind in server.RETRYABLE)


# 6.23.1: slow isn't stuck. It used to stop after 3 minutes, however well it was going
def hear(steps):
    """_render_inputs with a Whisper that does steps(kwargs, check, wait_seconds)."""
    clock[0] = 0.0

    def fake(*args, **kwargs):
        def later(seconds):
            clock[0] += seconds
        steps(kwargs, args[5], later)
        return [{"start": 10.5, "end": 11.0, "word": "hello"}]
    with patch.object(safety, "load_config", return_value=dict(safety.DEFAULTS, censor="off")), \
            patch.object(render_queue.whisper, "whisper_available", return_value=True), \
            patch.object(render_queue.listening, "ensure_words", side_effect=fake), \
            patch.object(render_queue.time, "monotonic", side_effect=lambda: clock[0]):
        try:
            words = render_queue._render_inputs(dict(fake_clip), fake_project, render.RenderOpts(captions=True),
                                                lambda: None, preview=True)[0]
            return [w["word"] for w in words]
        except engine.RenderInputError as exc:
            return exc.kind


def slow(kw, chk, later):
    for f in (0.2, 0.4, 0.6, 0.8, 1.0):
        later(600)
        chk()
        kw["progress"](f)


def queue_of_jobs(kw, chk, later):
    for n in range(12):                     # another job's stretches, 10 minutes each: two hours
        for _ in range(10):
            later(60)
            kw["waiting"](f"the Deep scan to finish hearing part {n}")
            chk()
    later(600)                              # then our turn: loading the model
    chk()


def hung_job(kw, chk, later):
    for _ in range(100):
        later(60)
        kw["waiting"]("the Deep scan to finish hearing part 1")
        chk()


check("captions heard slowly but surely are finished", hear(slow) == ["hello"], hear(slow))
check("waiting behind other jobs that move isn't a timeout", hear(queue_of_jobs) == ["hello"], hear(queue_of_jobs))
check("waiting behind a job that hangs still ends", hear(hung_job) == "caption_timeout", hear(hung_job))

with patch.object(safety, "load_config", return_value=dict(safety.DEFAULTS, censor="bleep", sensitivity="serious")):
    words, _, _, spans, _ = render_queue._render_inputs(
        dict(fake_clip, words=[{"start": 9.8, "end": 10.3, "word": "fuck"}]), fake_project,
        render.RenderOpts(captions=True), lambda: None, preview=True)
    check("a swear word crossing the clip start is still censored even with serious-only Review flags",
          bool(spans) and spans[0][0] == 0 and words[0]["word"] == "f***", (words, spans))

# 6.59.0: Mute it in Review was pressed on a title's rough times (12.6 to 12.9); the word is said at 12.2 to 12.5
with patch.object(safety, "load_config", return_value=dict(safety.DEFAULTS, mute_voice=False)):
    late = dict(fake_clip, fix_spans=[(12.6, 12.9, "mute")], words=[{"start": 11.9, "end": 12.2, "word": "the"},
                {"start": 12.2, "end": 12.5, "word": "fuck"}, {"start": 12.6, "end": 12.9, "word": "man"}])
    words, _, _, spans, _ = render_queue._render_inputs(late, fake_project, render.RenderOpts(captions=True), lambda: None, preview=True)
    s0 = late["start"]
    check("a fix made in Review mutes the word where it was heard for the render",
          [(round(a + s0, 2), round(b + s0, 2), m) for a, b, m in spans] == [(12.12, 12.58, "mute")], spans)
    check("and only that word is hidden in the captions", [w["word"] for w in words] == ["the", "f***", "man"], words)
    words, _, _, spans, _ = render_queue._render_inputs(dict(late, words=[{"start": 11.9, "end": 12.2, "word": "the"}]), fake_project,
                                                        render.RenderOpts(captions=True), lambda: None, preview=True)
    check("not heard this time: muted where the fix was made", [(round(a + s0, 2), round(b + s0, 2)) for a, b, _ in spans] == [(12.6, 12.9)], spans)

import listening  # noqa: E402
_w = tempfile.mkdtemp(prefix="cr_tx_")
_tx = {"words": [], "covered": [[0, 30]], "rough": [[0, 20]], "light": [[0, 5]]}
for exact, want in ((None, [(0, 20)]), (True, [(0, 5)])):
    with open(os.path.join(_w, "transcripts.json"), "w", encoding="utf-8") as f:
        json.dump({"video": "", "tx": {"small|en": _tx}, **({"exact": True} if exact else {})}, f)
    _pr = {"workdir": _w, "video": os.path.join(_w, "none.mp4")}
    listening._load_transcripts(_pr)
    check(f"words the card heard before 6.59.0 are heard again for a caption (exact: {exact})", _pr["tx"]["small|en"]["light"] == want, _pr)
shutil.rmtree(_w, ignore_errors=True)

if not shutil.which("ffmpeg"):
    print("PASSED (FFmpeg parts skipped: FFmpeg isn't installed)" if not failures else f"FAILED: {', '.join(failures)}")
    sys.exit(1 if failures else 0)

TMP = tempfile.mkdtemp(prefix="vc_life_")
SRC = os.path.join(TMP, "vod.mp4")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=40",
                "-f", "lavfi", "-i", "sine=frequency=300:duration=40", "-c:v", "libx264", "-preset", "ultrafast",
                "-pix_fmt", "yuv420p", "-c:a", "aac", SRC], check=True)
exports.save({"sounds": False, "wide_backup": {"on": False}})     # no backups (6.35.0): this counts FFmpegs
# software encoding, no captions: the queue item's own options
OPTS = {"layout": "split", "captions": False, "hw_encode": False}

stages = []
real_set_stage = server.set_stage


def spy_stage(it, stage, step):
    stages.append((it["id"], stage, it.get("progress", 0.0)))
    real_set_stage(it, stage, step)


render_queue.set_stage = spy_stage
srv, url = server.start(7993)


def api(path, body=None):
    req = urllib.request.Request(url + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=10).read())
    except urllib.error.HTTPError as e:
        return {"status": e.code, **json.loads(e.read() or b"{}")}


def item(iid, start, end, **kw):
    it = {"id": iid, "pid": "life", "start": start, "end": end, "title": f"Clip {iid}", "status": "queued", "stage": "queued",
          "progress": 0.0, "step": "Waiting", "error": "", "cancel": False, "workdir": TMP, "video": SRC, "live": "",
          "opts": dict(OPTS), "created": time.time(), "words": [], "export": exports.settings(exports.load())}
    it.update(kw)
    with server.queue_lock:
        server.queue.append(it)
    server.queue_wake.set()
    return it


def wait(iid, want, timeout=120):
    end = time.time() + timeout
    it = None
    while time.time() < end:
        it = next((x for x in api("/api/queue")["items"] if x["id"] == iid), None)
        if it is None or it["status"] in want:
            return it
        time.sleep(0.1)
    return it


def ffmpeg_children():
    """FFmpeg processes started by this test (they write into TMP)."""
    if sys.platform == "win32":
        ps = ("Get-CimInstance Win32_Process -Filter \"Name='ffmpeg.exe'\" | "
              "ForEach-Object { $_.ProcessId.ToString() + ' ' + $_.CommandLine }")
        p = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=60)
        return [ln.split()[0] for ln in p.stdout.splitlines() if ln.strip() and os.path.basename(TMP) in ln]
    out = []
    for pid in os.listdir("/proc") if os.path.isdir("/proc") else []:
        try:
            cmd = open(f"/proc/{pid}/cmdline", "rb").read().decode(errors="replace")
        except OSError:
            continue
        if "ffmpeg" in cmd and TMP in cmd:
            out.append(pid)
    return out


# 1. a good render, every stage in order, a percentage only while encoding
seen = []
it = item("ok1", 5.0, 13.0)
end = time.time() + 120
while time.time() < end:
    q = next((x for x in api("/api/queue")["items"] if x["id"] == "ok1"), {})
    seen.append((q.get("stage"), q.get("progress")))
    if q.get("status") in ("done", "error"):
        break
    time.sleep(0.05)
q = wait("ok1", ("done", "error"))
check("a good render finishes", q and q["status"] == "done" and q.get("stage") == "done", q and (q.get("error"), q.get("detail", "")[-300:]))
order = [s for i, s, _ in stages if i == "ok1"]
check("through validating, preparing, rendering, verifying, done", order[:1] == ["validating"] and "preparing" in order
      and order.index("rendering") < order.index("verifying") < order.index("done"), order)
check("no percentage outside encoding", all((p or 0) == 0 for s, p in seen if s in ("validating", "preparing")), seen[:20])
check("the percentage climbs while encoding", any(0 < (p or 0) < 1 for s, p in seen if s == "rendering"), seen[-20:])
h = (q or {}).get("history") or []
check("one attempt recorded, done, with its encoder", len(h) == 1 and h[0]["outcome"] == "done" and h[0].get("encoder") == "libx264"
      and h[0]["ended"] >= h[0]["started"], h)
check("the file is a real clip", q and os.path.isfile(os.path.join(q["folder"], q["name"])))
check("no FFmpeg left running", not ffmpeg_children(), ffmpeg_children())

# 2. a clip outside the video: fails at once, names why, isn't retried
q = wait(item("past", 100.0, 110.0)["id"], ("done", "error"))
check("a clip past the end fails in validation", q and q["status"] == "error" and q.get("error_kind") == "source_range"
      and q.get("retryable") is False and (q.get("history") or [{}])[-1].get("stage") == "validating", q)
check("with one attempt, not retried by itself", q and len(q.get("history") or []) == 1, q and q.get("history"))
check("and no file", q and not q.get("path"))

# 3. the recording was deleted
gone = os.path.join(TMP, "gone.mp4")
shutil.copy(SRC, gone)
it = item("gone", 1.0, 5.0, video=gone, pid="gone")
os.remove(gone)
q = wait("gone", ("done", "error"))
check("a deleted recording is named as such", q and q.get("error_kind") == "source_missing" and q.get("retryable") is False, q)

# 4. a real FFmpeg filter failure: classed as a layout problem, with FFmpeg's command and words kept
real_bf = engine.build_filter
render.build_filter = lambda info, o, path=None, face=None: ("[0:v]crop=4000:4000:0:0,scale=1080:1920,format=yuv420p[v]", 960.0)
q = wait(item("bad", 2.0, 6.0)["id"], ("done", "error"))
render.build_filter = real_bf
h = (q or {}).get("history") or []
check("a filter that can't be built fails as a layout problem", q and q.get("error_kind") == "layout"
      and "Layout" in q.get("error", ""), q and (q.get("error_kind"), q.get("error")))
check("not retried by itself (it would fail the same way)", len(h) == 1, h)
check("the attempt keeps FFmpeg's command, exit code and reason", h and "ffmpeg" in h[-1].get("cmd", "")
      and h[-1].get("exit") not in (None, 0) and "crop" in h[-1].get("stderr", "").lower(), h)
check("no temporary files left in the clips folder", q and not [f for f in os.listdir(q.get("folder") or TMP)
                                                               if f.startswith("vc_")] if q and q.get("folder") else True)
r = api("/api/queue/retry", {"id": "bad"})
q = wait("bad", ("done", "error"))
check("Retry after the cause is gone renders it", r.get("retried") == 1 and q and q["status"] == "done"
      and [a["outcome"] for a in q["history"]] == ["error", "done"], q and q.get("history"))
check("and clears the old failure", q and not q.get("error") and "error_kind" not in q and "retryable" not in q, q)

# 4b. a layout FFmpeg refuses although its crop fits: the clip still comes out (blur-fit), the warning
# says so, and the attempt keeps the first failure's graph, exit code and reason, not the fallback's
real_cf = engine.crop_filter
render.crop_filter = lambda sw, sh, w, h, x, y: real_cf(sw, sh, w, h, x, y).replace("crop=", "crop=4000:4000:0:0,crop=", 1)
q = wait(item("fb", 2.0, 6.0)["id"], ("done", "error"))
render.crop_filter = real_cf
h = (q or {}).get("history") or []
ff = h[-1].get("first_failure") if h else None
check("a layout FFmpeg refuses still gives a clip, with a warning", q and q["status"] == "done"
      and "blurred background" in (q.get("warning") or ""), q and (q.get("status"), q.get("warning"), q.get("error")))
check("the attempt names the layout used and what failed first", h and h[-1].get("layout_used") == "Blur-fit"
      and "Cam + game failed (exit" in h[-1].get("fallback", ""), h and h[-1])
check("and keeps the first failure: the layout, FFmpeg's exit code and reason, the graph", ff and ff["layout"] == "Cam + game"
      and ff["exit"] not in (None, 0) and "parsed_crop" in ff["reason"].lower() and "crop=4000:4000" in ff["filter"], ff)
q = wait(item("fb2", 2.0, 6.0)["id"], ("done", "error"))
h = (q or {}).get("history") or []
check("once the cause is gone the same clip renders in its own layout, with no fallback",
      q and q["status"] == "done" and not q.get("warning") and h and h[-1].get("layout_used") == "Cam + game"
      and not h[-1].get("fallback") and not h[-1].get("first_failure"), q and (q.get("warning"), h))

# 4c. a facecam box that's empty is a setting to fix: said so, not called a video problem, not retried
q = wait(item("box", 2.0, 6.0, opts=dict(OPTS, cam=[1.0, 1.0, 0.0, 0.0]))["id"], ("done", "error"))
check("an empty facecam box fails as a setting, saying what to change", q and q["status"] == "error"
      and q.get("error_kind") == "layout_settings" and q.get("retryable") is False and "facecam box" in q.get("error", "")
      and "Layout tab" in q.get("error", ""), q and (q.get("error_kind"), q.get("error")))
check("and leaves nothing in the clips folder", q and not [f for f in os.listdir(q.get("folder") or TMP) if f.startswith("vc_")])

# 5. a stall is retried once by itself; a second stall stops there (no endless loop)
real_rc = engine.render_clip
calls = {"n": 0}


def stall_once(*a, **k):
    calls["n"] += 1
    if calls["n"] == 1:
        raise RuntimeError("ffmpeg render failed:\nFFmpeg made no progress for 120 seconds and was stopped.")
    return real_rc(*a, **k)


render.render_clip = stall_once
q = wait(item("stall", 2.0, 6.0)["id"], ("done", "error"))
check("a stalled render is tried once more by itself and finishes", q and q["status"] == "done"
      and [a["outcome"] for a in q["history"]] == ["error", "done"] and q["history"][0].get("kind") == "stalled",
      q and q.get("history"))


def always_stall(*a, **k):
    calls["n"] += 1
    raise RuntimeError("ffmpeg render failed:\nFFmpeg made no progress for 120 seconds and was stopped.")


calls["n"] = 0
render.render_clip = always_stall
q = wait(item("stall2", 2.0, 6.0)["id"], ("done", "error"))
time.sleep(1.0)
check("stalling again: it stops after two tries", q and q["status"] == "error" and calls["n"] == 2
      and q.get("retryable") is True, (calls["n"], q and q.get("status")))
render.render_clip = real_rc

# 6. cancelling a render stops FFmpeg and leaves nothing behind
renders: list = []                  # 6.73.2: every FFmpeg that makes a clip, to see none is started after the cancel
_real_popen = render.subprocess.Popen


class _Seen(_real_popen):
    def __init__(self, cmd, *a, **k):
        if "-progress" in cmd:
            renders.append(list(cmd))
        super().__init__(cmd, *a, **k)


render.subprocess.Popen = _Seen
it = item("cancel", 0.0, 38.0, export=dict(exports.settings(exports.load()), speed="high"))
end = time.time() + 60
while time.time() < end:
    q = next((x for x in api("/api/queue")["items"] if x["id"] == "cancel"), {})
    if q.get("stage") == "rendering" and q.get("progress", 0) > 0.02:
        break
    time.sleep(0.05)
check("the long render got going", q.get("stage") == "rendering", q.get("stage"))
had_ffmpeg = bool(ffmpeg_children())
api("/api/queue/remove", {"id": "cancel"})
q = wait("cancel", ("done", "error"), timeout=20)
end = time.time() + 10
while ffmpeg_children() and time.time() < end:
    time.sleep(0.1)
check("cancelled: gone from the queue", q is None, q)
check("its FFmpeg stopped", had_ffmpeg and not ffmpeg_children(), (had_ffmpeg, ffmpeg_children()))
render.subprocess.Popen = _real_popen
check("and it wasn't started again to make the clip another way (6.73.2: it was, when its captions were drawn apart)",
      len(renders) == 1, [" ".join(c)[-160:] for c in renders])
folder = it.get("folder") or ""
check("and no partial file left", folder and not [f for f in os.listdir(folder) if f.startswith("vc_") or f == it.get("name")],
      folder and os.listdir(folder))

# 7. a broken output is never a finished clip
probe = os.path.join(TMP, "probe_out.mp4")
shutil.copy(SRC, probe)
with open(probe, "r+b") as f:
    f.truncate(os.path.getsize(probe) // 2)
try:
    server._check_output(probe, 40.0)
    check("a file cut short is refused", False)
except server.BrokenOutput:
    check("a file cut short is refused, and deleted", not os.path.exists(probe))
# a render cut short keeps its +faststart header and the right length: 4.48's check decoded the last 1.5 s and passed it
cut = os.path.join(TMP, "cut_out.mp4")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", SRC, "-t", "4", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
                "-movflags", "+faststart+negative_cts_offsets", cut], check=True)
with open(cut, "r+b") as f:
    f.truncate(int(os.path.getsize(cut) * 0.95))
try:
    server._check_output(cut, 4.0, want_audio=True)
    check("a render cut short with its header intact is refused", False)
except server.BrokenOutput as e:
    check("a render cut short with its header intact is refused", "end doesn't play" in str(e) and not os.path.exists(cut), str(e))
mute = os.path.join(TMP, "mute_out.mp4")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", SRC, "-t", "4", "-an", "-c", "copy", mute], check=True)
try:
    server._check_output(mute, 4.0, want_audio=True)
    check("a render that lost its sound is refused", False)
except server.BrokenOutput as e:
    check("a render that lost its sound is refused", "no sound" in str(e), str(e))
good = os.path.join(TMP, "good_out.mp4")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", SRC, "-t", "4", "-c", "copy", good], check=True)
try:
    peak = server._check_output(good, 4.0, want_audio=True)
    check("a good file passes", os.path.exists(good))
    check("and its sound peak comes from the same read", peak is not None and abs(peak - engine.audio_peak(good)) < 0.2,
          (peak, engine.audio_peak(good)))
except server.BrokenOutput as e:
    check("a good file passes", False, str(e))

# 6.23.1: captions that got stuck are tried once more by themselves, then wait for Retry
tries = []


def always_stuck(it):
    tries.append(it["id"])
    raise engine.RenderInputError("caption_timeout", "stuck")


with patch.object(render_queue, "_render_item", always_stuck):
    item("stuckcap", 5.0, 9.0)
    got = wait("stuckcap", ("error", "done"), 30)
check("stuck captions get one more try by themselves", tries == ["stuckcap"] * 2, tries)
check("then say so, with Retry", got and got["status"] == "error" and got["error_kind"] == "caption_timeout" and got["retryable"], got)

# 6.31.0: a clip whose sound couldn't be read for a moment is read again, then the clip tried once more; it never goes out
# uncensored, and the message says what it was
import procjob  # noqa: E402
import whisper  # noqa: E402

real_run, runs = procjob.run, []


def busy_once(cmd, **k):
    runs.append(1)
    return subprocess.CompletedProcess(cmd, 1, b"", b"Resource temporarily unavailable") if len(runs) == 1 else real_run(cmd, **k)


with patch.object(procjob, "run", busy_once):
    heard = whisper.extract_audio(good, 0.0, 1.0)
check("sound that couldn't be read is read again", heard is not None and heard.size > 8000 and len(runs) == 2, (runs, heard is None))
with patch.object(procjob, "run", side_effect=lambda cmd, **k: subprocess.CompletedProcess(cmd, 1, b"\0" * 16000 * 4, b"bad packet")):
    check("all of it came out before FFmpeg's error: used", whisper.extract_audio(good, 0.0, 1.0).size == 16000)
runs = []
with patch.object(procjob, "run", side_effect=lambda cmd, **k: runs.append(1) or subprocess.CompletedProcess(cmd, 1, b"", b"gone")):
    check("a video that's gone isn't waited for", whisper.extract_audio(good + ".gone", 0.0, 1.0) is None and len(runs) == 1, runs)


def no_sound(*a, **k):
    k["stats"]["unreadable"] = 1
    return []


with patch.object(safety, "load_config", return_value=dict(safety.DEFAULTS, censor="bleep")), \
        patch.object(render_queue.whisper, "whisper_available", return_value=True), \
        patch.object(render_queue.listening, "ensure_words", side_effect=no_sound):
    try:
        render_queue._render_inputs(dict(fake_clip), fake_project, render.RenderOpts(captions=True), lambda: None, preview=True)
        check("unreadable sound never goes out uncensored", False)
    except engine.RenderInputError as exc:
        check("unreadable sound: not exported, can be retried, and says so", exc.kind == "audio_unreadable"
              and exc.kind in server.RETRYABLE and "sound" in str(exc), exc)

# 8. what's saved for a restart has no internal state, and comes back as it was
server.save_queue()
saved = persist.read_json(server.QUEUE_FILE)
check("the saved queue has no FFmpeg scratch state", all("_diag" not in x for x in saved["items"]))
back = {x["id"]: x for x in persist.restore_queue(saved)}
check("a finished clip comes back with its history", back.get("ok1", {}).get("history", [{}])[0].get("outcome") == "done", back.get("ok1"))
check("a failed one comes back failed, with its kind", back.get("past", {}).get("error_kind") == "source_range", back.get("past"))

# 9. 6.45.0: two saves at once land in order: the older copy can't be written last over the newer one
import threading as _th  # noqa: E402

_real_write, _entered, _calls = persist.write_json, _th.Event(), [0]


def _slow_first(path, data, *a, **k):
    _calls[0] += 1
    if _calls[0] == 1:
        _entered.set()
        time.sleep(0.4)          # the first (older) save is slow to write
    return _real_write(path, data, *a, **k)


_tgt = next(x for x in server.queue if x.get("status") != "cancelled")
with patch.object(persist, "write_json", _slow_first):
    with server.queue_lock:
        _tgt.pop("order_mark", None)
    older = _th.Thread(target=server.save_queue)
    older.start()
    _entered.wait(5)
    with server.queue_lock:
        _tgt["order_mark"] = "newer"
    server.save_queue()
    older.join(5)
_mark = {x["id"]: x.get("order_mark") for x in persist.read_json(server.QUEUE_FILE)["items"]}.get(_tgt["id"])
check("two saves at once: the newer one is what's on disk", _mark == "newer", _mark)

server.SHUTTING_DOWN[0] = True
srv.shutdown()
shutil.rmtree(TMP, ignore_errors=True)

class Same:
    """A stand-in voice splitter: all of it is voice."""
    dim_f, dim_t = 3072, 256

    def run(self, x):
        return x


class Nothing(Same):
    """No voice at all."""

    def run(self, x):
        return np.zeros_like(x)


# 6.59.0: a muted word: only the voice goes. "Same" says all of it is voice, "Nothing" none, so what's left is known
import numpy as np  # noqa: E402
import voicekeep  # noqa: E402
voicekeep.session_impl[0] = Same()
_v = tempfile.mkdtemp(prefix="cr_voice_")
_src, _out = os.path.join(_v, "a.wav"), os.path.join(_v, "b.flac")
subprocess.run([engine.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=8", "-ac", "2", _src], check=True)


def _sound(p):
    raw = subprocess.run([engine.ffmpeg(), "-v", "error", "-i", p, "-ac", "1", "-ar", "44100", "-f", "f32le", "-"], capture_output=True).stdout
    return np.frombuffer(raw, dtype="<f4")


_loud = lambda x, a, b: float(np.abs(x[int(a * 44100):int(b * 44100)]).max())      # noqa: E731
made, left = render.without_voice(_src, 0.0, 8.0, [(3.0, 3.5, "voice"), (6.0, 6.2, "bleep")], _out)
a0, b0 = _sound(_src), _sound(_out)
check("the voice is out of the whole word, and the bleep is still to do", made == _out and left == [(6.0, 6.2, "bleep")]
      and _loud(b0, 3.0, 3.5) < 0.05 * _loud(a0, 3.0, 3.5), (left, _loud(b0, 3.0, 3.5)))
check("the rest of the sound is as it was, in step", len(a0) == len(b0) and float(np.abs(a0 - b0)[:int(2.9 * 44100)].max()) < 1e-3
      and float(np.abs(a0 - b0)[int(3.6 * 44100):].max()) < 1e-3)
voicekeep.session_impl[0] = Nothing()
render.without_voice(_src, 0.0, 8.0, [(3.0, 3.5, "voice")], _out)
check("the game plays on under it", abs(_loud(_sound(_out), 3.0, 3.5) - _loud(a0, 3.0, 3.5)) < 1e-3)
_keep, voicekeep.keep_voice = voicekeep.keep_voice, lambda *a, **k: 1 / 0
check("if the splitter fails, the word is muted whole, never let through",
      render.without_voice(_src, 0.0, 8.0, [(3.0, 3.5, "voice")], _out) == ("", [(3.0, 3.5, "mute")]))
voicekeep.keep_voice = _keep
voicekeep.session_impl[0] = None
shutil.rmtree(_v, ignore_errors=True)

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
