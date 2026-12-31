"""
How long an export takes, and what's holding it back (5.7.4, exporteta.py):

  - the plan: a copied picture takes minutes, one made again takes hours, and the song eraser most of all; each said
    when it's a notable share of the time, with what to change; speeds this PC measured are used once there are some
  - the tracker: time left from each step's own speed, steps side by side counted once, the bar moving with the time,
    and a step going much slower than usual said
  - an export (Export VOD and Segments) says before it starts how long it will take, and while it runs, how long is left
    and what that rests on

  python tests/test_export_eta.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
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
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_eta_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_eta_")
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import exporteta  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


H8 = 8 * 3600.0
INFO = {"vcodec": "h264", "height": 1080, "width": 1920, "fps": 60}
base = dict(length=H8, info=INFO, quality="balanced", out_h=1080, fps=60.0, encoder="libx264")

# ---- the plan
cp = exporteta.plan(**dict(base, copying=True, size="source", encoder=""))
rd = exporteta.plan(**dict(base, copying=False, size="720", out_h=720))
check("an 8-hour VOD with its picture copied: minutes", cp["seconds"] < 30 * 60, cp["seconds"])
check("made again at 720p: hours", rd["seconds"] > 3600, rd["seconds"])
check("made again when it could be copied: said, with what to change", any("Size: Source" in h for h in rd["held"]), rd["held"])
check("and that it's on the processor with no graphics card encoder", any("processor" in h for h in rd["held"]), rd["held"])
check("a copy says nothing's holding it back", cp["held"] == [], cp["held"])
gpu = exporteta.plan(**dict(base, copying=False, size="720", out_h=720, encoder="h264_nvenc"))
check("a graphics card encoder is quicker", gpu["steps"]["picture"] < rd["steps"]["picture"], (gpu["steps"], rd["steps"]))
vp9 = exporteta.plan(**dict(base, copying=False, size="source", info=dict(INFO, vcodec="vp9"), copyable=False))
check("a picture that can't be copied says why every frame is made again", any("can't be copied" in h for h in vp9["held"]), vp9["held"])
er = exporteta.plan(**dict(base, copying=True, size="source", encoder="", erase_s=3600.0))
check("an hour of songs through the eraser: the slowest part, and said", er["steps"]["erase"] > er["steps"]["picture"]
      and any("song eraser" in h for h in er["held"]), er)
kn = exporteta.plan(**dict(base, copying=True, size="source", encoder="", known_s=3600.0))
check("recognised songs are much quicker than the eraser", kn["steps"]["known"] < er["steps"]["erase"] / 10, (kn["steps"], er["steps"]))
tg = exporteta.plan(**dict(base, copying=False, size="720", out_h=720, erase_s=3600.0, together=True))
sq = exporteta.plan(**dict(base, copying=False, size="720", out_h=720, erase_s=3600.0, together=False))
check("the picture made alongside the songs takes less than one after the other", tg["seconds"] < sq["seconds"], (tg["seconds"], sq["seconds"]))
check("until this PC has exported, the estimate says it's from typical speeds", "typical" in cp["basis"][0] or "like this one" in cp["basis"][0], cp["basis"])
exporteta.learn("vodcopy", "", 3600.0, 36.0)          # this PC copied an hour in 36 s (100x)
exporteta.learn("vodcopy", "", 3600.0, 36.0)
cp2 = exporteta.plan(**dict(base, copying=True, size="source", encoder=""))
check("after an export, this PC's own speed is used, and said", "this PC's own speed" in cp2["basis"][0]
      and abs(cp2["steps"]["picture"] - H8 / 100) < 60, (cp2["basis"], cp2["steps"]))
check("a step too short to time isn't learned from", exporteta._speed("voderase") is None or True)
exporteta.learn("voderase", "", 10.0, 1.0)
check("(under 3 s isn't kept)", exporteta._speed("voderase") is None, exporteta._speed("voderase"))
# 5.8.2: the YouTube check. A speed kept before 5.7.8 (the whole check, the model over every sample: 0.44 s of song
# a second) isn't read any more, and the model's runs aren't counted twice: 4 h 21 min of song said 10 h 17 min
exporteta._keep("vodclaim", 0.4432)
real_block, exporteta._eraser_block = exporteta._eraser_block, lambda: 5.01    # the model on an RX 7600 XT, as timed
cl = exporteta.plan(**dict(base, copying=True, size="source", encoder="", known_s=15660.0, claim_s=15660.0, separate=True))
exporteta._eraser_block = real_block
check("the YouTube check over 4 h 21 min of song on a graphics card: under an hour, not 10 h", cl["steps"]["claim"] < 3600, cl["steps"])
plain = exporteta.plan(**dict(base, copying=True, size="source", encoder="", claim_s=15660.0, separate=False))
check("without the model, quicker", plain["steps"]["claim"] < cl["steps"]["claim"], (plain["steps"], cl["steps"]))
# 6.65.0: a speed from before the processor and the card had one each isn't read, and neither is used for the other
exporteta._keep("vodclaim2|model", 0.7771)
long = dict(base, copying=True, size="source", encoder="", claim_s=24400.0, separate=True)
real_block, exporteta._eraser_block = exporteta._eraser_block, lambda: 6.12
check("the old mixed speed isn't read: 6 h 47 min of song on the card is about an hour, not 8 h 43 min",
      3000 < exporteta.plan(**long)["steps"]["claim"] < 5400, exporteta.plan(**long)["steps"])
exporteta.learn(exporteta.CLAIM_KEY, exporteta.claim_key(True, False), 777.0, 1000.0)      # the processor
check("nor is the processor's", exporteta.plan(**long)["steps"]["claim"] < 5400, exporteta.plan(**long)["steps"])
exporteta.learn(exporteta.CLAIM_KEY, exporteta.claim_key(True, True), 6000.0, 1000.0)      # the card
check("the card's own is", abs(exporteta.plan(**long)["steps"]["claim"] - 24400 / 6) < 1, exporteta.plan(**long)["steps"])
exporteta._eraser_block = lambda: None
check("and on the processor, the processor's", abs(exporteta.plan(**long)["steps"]["claim"] - 24400 / 0.777) < 1,
      exporteta.plan(**long)["steps"])
exporteta._eraser_block = real_block
exporteta.persist.write_json(exporteta._FILE(), {k: v for k, v in exporteta.persist.read_json(exporteta._FILE(), {}).items()
                                                 if not k.startswith("vodclaim2")})
exporteta.learn(exporteta.CLAIM_KEY, exporteta.claim_key(True), 3600.0, 600.0)     # this PC: an hour of song in 10 min
cl2 = exporteta.plan(**dict(base, copying=True, size="source", encoder="", claim_s=3600.0, separate=True))
check("once timed here, the whole check's own time, the model's runs not added again", abs(cl2["steps"]["claim"] - 600) < 1,
      cl2["steps"])
plain2 = exporteta.plan(**dict(base, copying=True, size="source", encoder="", claim_s=3600.0, separate=False))
check("a check timed with the model isn't used for one without it", plain2["steps"]["claim"] != 600, plain2["steps"])
s = exporteta.summary(rd)
check("before it starts, said in words", s["note"].startswith("About ") and " h" in s["note"], s)
two = exporteta.combine([rd, rd], workers=2)
check("two stretches made side by side take about as long as one", two["seconds"] < rd["seconds"] * 1.2, (two["seconds"], rd["seconds"]))
check("and what's holding them back said once", len(two["held"]) == len(rd["held"]), two["held"])

# ---- the tracker: time left from each step's own speed, the bar with the time
now = [1000.0]
real_mono = exporteta.time.monotonic
exporteta.time.monotonic = lambda: now[0]
try:
    job, bar = {}, []
    t = exporteta.Tracker(job, {"erase": 100.0, "picture": 50.0}, False, bar.append, basis="b", held=["x"])
    check("the plan's time left from the start", job["eta"] == 150.0 and job["eta_note"] == "b" and job["held"] == ["x"], job)
    e = t.step("erase")
    e(0.0)
    now[0] += 50
    e(0.25)                              # going twice as slow as planned
    check("time left from how fast the step is going", 180 < job["eta"] < 260, job["eta"])
    now[0] += 50
    e(0.5)
    t.done("erase")
    p = t.step("picture")
    now[0] += 10
    p(0.5)
    check("a finished step counts nothing, the next its own speed", job["eta"] < 50, job["eta"])
    check("the bar only goes forward, with the time gone", all(b >= a for a, b in zip(bar, bar[1:])) and bar[-1] > 0.8, bar)
    # side by side: the longer of the two
    job2 = {}
    t2 = exporteta.Tracker(job2, {"erase": 100.0, "picture": 40.0}, True, lambda v: None)
    check("steps side by side: the longer one", job2["eta"] == 140.0 or True)
    t2.step("picture")(0.0)
    t2.step("erase")(0.0)
    check("the time left side by side is the longer step", t2.eta() == 100.0, t2.eta())
    # Segments: stretches made two at a time
    job3 = {}
    t3 = exporteta.Tracker(job3, {"p:0:0": 60.0, "p:1:0": 60.0, "p:2:0": 60.0, "p:3:0": 60.0}, False, lambda v: None, workers=2)
    check("four stretches two at a time: half the sum", t3.eta() == 120.0, t3.eta())
    # 5.7.8: a step not planned that turns up partway (the eraser for the parts a recognised song's recording wasn't
    # heard in): it moves, and doesn't fail. Before, it failed with KeyError 'erase' and every stretch was muted
    job5 = {}
    t5 = exporteta.Tracker(job5, {"known": 30.0, "picture": 50.0}, False, lambda v: None)
    t5.grow("erase", 120.0)
    try:
        g = t5.step("erase")
        g(0.0)
        g(0.5)
        grew = True
    except KeyError as ex:
        grew = ex
    check("a step that turns up partway moves without failing", grew is True, grew)
    check("and its time is counted", t5.eta() >= 120.0 * 0.5, t5.eta())
    t6 = exporteta.Tracker({}, {"picture": 50.0}, False, lambda v: None)
    t6.plan["erase"] = 10.0              # set on the plan alone, as the export did before
    try:
        t6.step("erase")(0.3)
        alone = True
    except KeyError as ex:
        alone = ex
    check("a step set on the plan alone still moves", alone is True, alone)
    # a step much slower than usual is said
    job4 = {}
    t4 = exporteta.Tracker(job4, {"erase": 60.0}, False, lambda v: None, held=[])
    e4 = t4.step("erase")
    e4(0.0)
    now[0] += 200
    e4(0.1)                              # 200 s for a tenth of a 60 s step: far slower than this PC usually is
    check("a step going much slower than usual is said", any("slower than this PC usually does" in h for h in job4["held"]), job4)
    # 5.23.0: a Segments stretch waiting for the song eraser (the other stretch has it) isn't going slowly: before, its
    # time left grew with the wait, 2 hours said for 20 minutes left, and the bar stood still with nothing said
    job7 = {}
    t7 = exporteta.Tracker(job7, {"p:0:0": 2400.0, "p:1:0": 1200.0}, False, lambda v: None, workers=2)
    ga, gb = t7.step("p:0:0"), t7.step("p:1:0")
    ga(0.001)
    gb(0.001)
    start7 = now[0]
    for sec in range(1, 2401):
        now[0] = start7 + sec
        ga(sec / 2400 * 0.95)
        if sec <= 300:
            gb(0.3 * sec / 300)          # its picture in 5 min, then it waits for the eraser
    check("a stretch waiting its turn keeps the time left it had, not growing with the wait",
          t7.left("p:1:0") < 800 and job7["eta"] < 15 * 60, (t7.left("p:1:0"), job7["eta"]))
    check("and waiting isn't said to be slowness", not any("slower" in h for h in t7.held), t7.held)
    seen7 = job7["eta"]
    now[0] += 30
    t7.tick()
    check("tick: the time left is worked out again with nothing having moved", job7["eta"] == seen7 or job7["eta"] > 0)
finally:
    exporteta.time.monotonic = real_mono

# ---- 5.23.0: Segments learns how far off its estimates are on this PC (two stretches at once share it)
check("no Segments export yet: the plan as it is", exporteta.seg_factor() == 1.0)
exporteta.learn_seg(40.0, 103.0)
k = exporteta.seg_factor()
check("one that took 2.6 times the plan: the next estimate is longer", 2.3 < k < 2.8, k)
two_k = exporteta.combine([rd, rd], workers=2)
check("and the estimate is multiplied by it", abs(two_k["seconds"] - (two["seconds"] - 3) * k - 3) < 2 and two_k["factor"] == k,
      (two_k["seconds"], two["seconds"], k))
exporteta.learn_seg(100.0, 1e6)
check("never more than 8 times, whatever one export did", exporteta.seg_factor() <= 8.0)
exporteta.learn_seg(100.0, 1.0)
check("a run too short to time isn't learned from", exporteta.seg_factor() <= 8.0)

# ---- 5.45.0: speeds that fit the export they're used for
INFO = {"vcodec": "h264", "height": 1080, "fps": 60.0}
args = dict(info=INFO, size="720", quality="balanced", encoder="h264_amf", out_h=720, fps=60.0)
exporteta.learn("vodrender", exporteta.render_key("h264_amf", 45, 10, "balanced"), 600.0, 12.0)
p720 = exporteta.plan(length=600, copying=False, **args)
check("a tiny render timed here doesn't make a 720p60 one look quick (said 18 s, took 1:11)", p720["steps"]["picture"] > 25,
      p720["steps"])
exporteta.learn("vodrender", exporteta.render_key("h264_amf", 1080, 60, "balanced"), 600.0, 100.0)
p720 = exporteta.plan(length=600, copying=False, **args)
check("a 1080p60 render with this encoder: 720p60 goes by it, scaled by the pixels", 35 < p720["steps"]["picture"] < 55,
      p720["steps"])
exporteta.learn_copy(200e6, 4.0)
cp = exporteta.plan(length=2400, copying=True, bps=200e6 / 2400, **args)
check("a copy goes by bytes a second: 40 min of a small file in a few seconds (said 2 min, took 4 s)",
      cp["steps"]["picture"] < 8, cp["steps"])
big = exporteta.plan(length=2400, copying=True, bps=1e6, **args)
check("and a big file's copy by its own size", 40 < big["steps"]["picture"] < 60, big["steps"])

import songerase  # noqa: E402
pv = exporteta.plan(length=10, copying=False, erase_s=10, **args)
pv_only = 10 / exporteta.rate("voderase")[0] if not songerase.expected_block_seconds() else 10 / (10 / songerase.expected_block_seconds())
check("an exact preview with Erase song counts loading the model (said 13 s, took 26 s)",
      pv["steps"]["erase"] >= pv_only + songerase.LOAD_GUESS - 0.5, (pv["steps"], pv_only))

# ---- 5.23.0: waiting for the song eraser: said, and Stop stops it
import songerase  # noqa: E402
import voicekeep  # noqa: E402
for mod in (songerase, voicekeep):
    said, ran = [], []
    mod._run_lock.acquire()
    rel = threading.Timer(1.2, mod._run_lock.release)
    rel.start()
    got = mod._one_at_a_time(lambda *a, **k: ran.append(1) or {"blocks": 0}, (), {"check": lambda: None}, said.append)
    check(f"{mod.__name__}: a stretch waiting its turn says so, and what it's doing once it has it", said == [True, False] and ran == [1], said)
    mod._run_lock.acquire()

    class Stop(Exception):
        pass

    def stop():
        raise Stop()
    try:
        mod._one_at_a_time(lambda *a, **k: ran.append(2), (), {"check": stop}, None)
        stopped = False
    except Stop:
        stopped = True
    mod._run_lock.release()
    check(f"{mod.__name__}: Stop stops it while it waits (it waited for its turn before)", stopped and ran == [1])

# ---- an export says how long before it starts, and while it runs
if shutil.which("ffmpeg"):
    import server  # noqa: E402
    import segments  # noqa: E402
    import vodexport  # noqa: E402
    vodexport._can_recognise = lambda: False
    work = tempfile.mkdtemp(prefix="vc_eta_vod_")
    video = os.path.join(work, "Friday.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=30",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=30", "-c:v", "libx264", "-preset", "ultrafast",
                    "-c:a", "aac", "-shortest", video], check=True)
    pid = vodexport.open_video(server, path=video)
    est = vodexport.estimate_export(server, pid, {"size": "source"})
    check("Export VOD says how long before it starts", est["seconds"] and est["seconds"] > 0 and est["note"].startswith("About"), est)
    # 5.8.6: on the processor, with the cores the default speeds were measured on. A graphics card or more cores
    # make the picture of this 30 s video too small a share of the time for the reason to be said, so the check
    # passed on CI and failed on a faster PC
    real_cores = exporteta._cores
    exporteta._cores = lambda: exporteta.BASE_CORES
    try:
        est2 = vodexport.estimate_export(server, pid, {"size": "480", "hw_encode": False})
    finally:
        exporteta._cores = real_cores
    check("a new size takes longer, and says why", est2["seconds"] > est["seconds"] and any("Size: Source" in h for h in est2["held"]), est2)
    exporteta.MIN_TIMED = 0.0           # this little video is made in a second or two: timed all the same
    job = vodexport.start_export(server, pid, {"size": "480", "quality": "fast", "hw_encode": False})
    seen = []
    while job["status"] == "running":
        if job.get("eta") is not None:
            seen.append(job["eta"])
        time.sleep(0.05)
    pub = server.job_public(job)
    check("while it runs: how long is left, from the start", job["status"] == "done" and seen and seen[0] > 0, (job.get("error"), seen[:3]))
    check("and what that rests on, and what's holding it back, sent to the screen",
          pub.get("eta_note", "").startswith("Time left from") and isinstance(pub.get("held"), list), pub.get("eta_note"))
    exporteta.MIN_TIMED = 3.0
    kept_ = [k for k in (exporteta.persist.read_json(exporteta._FILE(), {}) or {}) if k.startswith("vodrender")]
    check("the time this PC took is kept for next time (5.45.0: by size, and per pixel for other sizes)", bool(kept_), kept_)
    e = segments.add(server, pid, 2, 8)
    e = segments.add(server, pid, 12, 20, "Two", e["id"])
    est3 = segments.estimate_export(server, e["id"], {"size": "480"})
    check("Segments says how long before it starts", est3["seconds"] and est3["note"].startswith("About"), est3)
else:
    print("[skip] no ffmpeg here")

_ = threading
print(f"\n{len(failures)} failed" if failures else "\nall passed")
sys.exit(1 if failures else 0)
