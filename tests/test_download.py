"""
Unit tests for the VOD download watchdog, from the real-world test of a 6-hour Twitch VOD: after
100% yt-dlp printed nothing for about 3 minutes while it joined the 18 GB file, so the download was
called stalled; and stopping it killed only yt-dlp's launcher while the real download carried on.

  - a download that is quiet but still writing its file is not stalled
  - a download that is quiet and writing nothing is stopped, with every process it started
  - after 100%, the step says the video is being put together, and how far that has got
  - the space check counts a Twitch VOD's size (from its bitrate) and the join's second copy
  - background work (chat, the early sound) runs once per project, and its errors reach the caller

  python tests/test_download.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from ci_slack import limit  # noqa: E402  (6.12.2: room for a slow CI machine)

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import engine  # noqa: E402
import acquire  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


# a stand-in for yt-dlp: prints progress to 100%, then goes quiet and either keeps growing the
# output (joining) or hangs with a child process (a wedged download), then finishes
FAKE = r'''
import os, subprocess, sys, time
mode = os.environ["FAKE_MODE"]
out = [a for a in sys.argv if "vod.%(ext)s" in a][0].replace("%(ext)s", "mp4")
folder = os.path.dirname(out)
if mode == "handoff":       # YouTube: video and sound, but the sound was on disk already (listened to ahead)
    print('VCPARTS [{"filesize": 970}, {"filesize": 30}]', flush=True)
for k in range(1, 11):
    print(f"VCPROG {k * 100} 1000 None None None 5000000 {10 - k}", flush=True)
    time.sleep(0.05)
if mode == "repeat":        # 5.29.1: stuck at one percent, printing the same numbers; a child holds the output open
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    open(os.environ["FAKE_PID"], "w").write(str(child.pid))
    for _ in range(240):
        print("VCPROG 510 1000 None 51 100 0 None", flush=True)
        time.sleep(0.5)
    sys.exit(0)
if mode == "append":       # 5.34.0: Twitch's MP4 pieces, each added to vod.mp4.part and then deleted
    n = int(os.environ["FAKE_JOIN_S"])
    for k in range(n):
        open(os.path.join(folder, f"vod.mp4.part-Frag{k}"), "wb").write(b"x" * 100000)
    with open(out + ".part", "wb") as f:
        for k in range(n):
            piece = os.path.join(folder, f"vod.mp4.part-Frag{k}")
            f.write(open(piece, "rb").read()); f.flush(); os.remove(piece); time.sleep(1)
    os.replace(out + ".part", out)
    sys.exit(0)
if mode == "skips":         # 6.45.0: two pieces given up on (one reported twice), and retries paused between
    assert "fragment:exp=1:10" in sys.argv, sys.argv
    print("[download] Got error: HTTP Error 503. Retrying fragment 7 (1/20)...", flush=True)
    print("[download] fragment not found; Skipping fragment 7 ...", flush=True)
    print("[download] Skipping fragment 7 ...", flush=True)
    print("[download] Skipping fragment 12 ...", flush=True)
    open(out, "wb").write(b"x" * 100000)
    sys.exit(0)
if mode in ("join", "handoff"):
    with open(out, "wb") as f:                     # the downloaded pieces, before they're joined
        f.write(b"x" * 100000 * int(os.environ["FAKE_JOIN_S"]))
    with open(os.path.join(folder, "vod.temp.mp4"), "wb") as f:
        for _ in range(int(os.environ["FAKE_JOIN_S"])):
            f.write(b"x" * 100000); f.flush(); time.sleep(1)
    os.replace(os.path.join(folder, "vod.temp.mp4"), out)
else:
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    open(os.environ["FAKE_PID"], "w").write(str(child.pid))
    time.sleep(120)
'''

tmp = tempfile.mkdtemp(prefix="vc_dl_")
script = os.path.join(tmp, "fake_ytdlp.py")
open(script, "w").write(FAKE)
if os.name == "nt":
    exe = os.path.join(tmp, "yt-dlp.bat")
    open(exe, "w").write(f'@"{sys.executable}" "{script}" %*\n')
else:
    exe = os.path.join(tmp, "yt-dlp")
    open(exe, "w").write(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n')
    os.chmod(exe, 0o755)

acquire.DOWNLOAD_STALL_S = 4
steps, logs = [], []


def run(mode, **env):
    work = tempfile.mkdtemp(prefix="vc_dlw_")
    os.environ.update(FAKE_MODE=mode, **{k: str(v) for k, v in env.items()})
    t0 = time.monotonic()
    try:
        r = engine._ytdlp_cli(exe, "https://www.twitch.tv/videos/1", work, "best", "", logs.append, lambda f: None,
                              steps.append, lambda: None)
        return r, None, time.monotonic() - t0
    except RuntimeError as e:
        return None, str(e), time.monotonic() - t0


# quiet for 9 s after 100% (more than twice the stall limit) but writing: not a stall
r, err, took = run("join", FAKE_JOIN_S=9)
check("quiet but still writing its file: the download finishes", r is not None and r[0].endswith("vod.mp4"), err)
check("the step says the video is being put together", any("together" in s for s in steps), steps[-3:])
pcts = [int(s.rsplit(" ", 1)[1].rstrip("%")) for s in steps if s.startswith("Putting the video together, ")]
check("and how far the joining has got", pcts and all(0 < p <= 100 for p in pcts) and pcts == sorted(pcts), steps[-5:])

# 6.45.0: pieces yt-dlp left out are counted and said, not only in the last lines of its output
logs.clear()
r, err, took = run("skips")
check("pieces left out of the download: said, with how many", r is not None and any("2 piece(s)" in m for m in logs), (err, logs[-3:]))

# 5.34.0: joining Twitch's MP4 pieces keeps the total the same (each piece added, then deleted): still progress
steps.clear()
r, err, took = run("append", FAKE_JOIN_S=9)
check("pieces joined one by one (the total never grows): not a stall", r is not None and r[0].endswith("vod.mp4"), err)

# the sound was on disk already, so only the video reports progress (to 97% of the parts): the join is
# still shown, and the bar moves while it runs (it sat still at the video's share before 4.41.2)
steps.clear()
r, err, took = run("handoff", FAKE_JOIN_S=9)
check("sound fetched ahead: the download finishes", r is not None and r[0].endswith("vod.mp4"), err)
pcts = [int(s.rsplit(" ", 1)[1].rstrip("%")) for s in steps if s.startswith("Putting the video together, ")]
check("sound fetched ahead: the join is shown, with how far it has got", len(pcts) >= 2 and pcts == sorted(pcts), steps[-5:])

# quiet and writing nothing: stopped after the limit, child processes included
pidfile = os.path.join(tmp, "child.pid")
r, err, took = run("hang", FAKE_PID=pidfile)
check("quiet and writing nothing: stopped as stalled", r is None and err and "stopped" in err and took < 30, (err, round(took, 1)))
time.sleep(1)
child = int(open(pidfile).read()) if os.path.exists(pidfile) else None


def alive(pid):
    if pid is None:
        return False
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:                                    # a zombie that hasn't been reaped yet is gone too
        return "Z" not in open(f"/proc/{pid}/stat").read().split()[2]
    except OSError:
        return True


check("and everything it started is stopped too (no download left running behind)", child and not alive(child), child)

# 5.29.1: the same numbers over and over (a piece retried for good) aren't progress, and a child left holding the
# tool's output open can't keep the download waiting: stopped as stalled, every process with it
pidfile2 = os.path.join(tmp, "child2.pid")
r, err, took = run("repeat", FAKE_PID=pidfile2)
check("stuck at 51% printing the same numbers: stopped as stalled", r is None and err and "no progress" in err and took < 30,
      (err, round(took, 1)))
check("stalled is its own kind of error (tried again once by itself)",
      isinstance(err, str) and issubclass(acquire.DownloadStalled, RuntimeError))
time.sleep(1)
check("and the child holding its output is stopped too",
      not alive(int(open(pidfile2).read()) if os.path.exists(pidfile2) else None))

# a stall is tried once more by itself, and the second try finishes (the retry itself; stall detection is above)
real_which, real_cli = acquire.which, acquire._ytdlp_cli
tries = []


def fake_cli(*a, **k):
    tries.append(k.get("out_dir"))
    if len(tries) == 1:
        raise acquire.DownloadStalled("The VOD download made no progress for 3 minutes and was stopped.")
    return os.path.join(k["out_dir"], "vod.mp4"), "title"


acquire.which = lambda name: exe if name == "yt-dlp" else None
acquire._ytdlp_cli = fake_cli
logs2, steps2 = [], []
work = tempfile.mkdtemp(prefix="vc_dlw_")
try:
    got = acquire._download_video("https://www.twitch.tv/videos/1", "1", work, 1080, "", logs2.append, lambda f: None,
                                  steps2.append, lambda: None)
except Exception as e:      # noqa: BLE001
    got = e
finally:
    acquire.which, acquire._ytdlp_cli = real_which, real_cli
check("a stalled download is tried once more by itself, and finishes", isinstance(got, tuple) and got[0].endswith("vod.mp4")
      and len(tries) == 2, (got, tries))
check("and it says so", any("Trying once more" in x for x in logs2), logs2[-3:])

# A 403 with cached metadata must re-resolve the actual URL instead of reusing stale signed URLs.
from unittest.mock import patch

fresh_tries = []


def refused_cached(*a, **k):
    fresh_tries.append(k["info_file"])
    if k["info_file"]:
        raise RuntimeError("HTTP Error 403: Forbidden")
    return os.path.join(k["out_dir"], "vod.mp4"), "title"


with patch.object(acquire, "which", side_effect=lambda name: exe if name == "yt-dlp" else None), \
        patch.object(acquire, "_ytdlp_cli", side_effect=refused_cached):
    result = acquire._download_video("https://www.youtube.com/watch?v=1", None, work, 1080, "", logs2.append,
                                     lambda f: None, steps2.append, lambda: None, info_file="cached.json")
check("a cached 403 retries exactly once with the original URL", fresh_tries == ["cached.json", ""]
      and result[1] == "title", fresh_tries)

# a tool's output is read on the side: Cancel is seen while the tool says nothing at all
quiet = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], stdout=subprocess.PIPE, text=True,
                         **({} if os.name == "nt" else {"start_new_session": True}))
t_cancel = time.monotonic() + 1.0


def cancel_soon():
    if time.monotonic() > t_cancel:
        raise engine.Cancelled()


t0 = time.monotonic()
try:
    list(acquire._lines(quiet, cancel_soon))
    cancelled = False
except engine.Cancelled:
    cancelled = True
check("Cancel is seen while the tool prints nothing, and ends it", cancelled and time.monotonic() - t0 < limit(5)
      and quiet.wait(5) is not None)

# disk space: Twitch gives no size, only the bitrate; the join keeps two copies on disk for a while
check("a Twitch VOD's size comes from its bitrate and length",
      abs(engine._size_of({"tbr": 7927.062, "duration": 33050}) - 32.75e9) < 0.01e9, engine._size_of({"tbr": 7927.062, "duration": 33050}))
check("a size yt-dlp gives is used as it is", engine._size_of({"filesize": 5e9, "tbr": 1, "duration": 1}) == 5e9)
check("no size, no bitrate: unknown", engine._size_of({}) == 0 and engine._size_of(None) == 0)
import locations  # noqa: E402
real_free = locations.free_space
try:
    locations.free_space = lambda d: 40e9
    try:
        engine._check_download_space(tempfile.mkdtemp(), 32.75e9)
        stopped = False
    except RuntimeError as e:
        stopped = "Not enough space" in str(e)
    check("40 GB free isn't enough for a 33 GB VOD (it needs room for the join's second copy)", stopped)
    locations.free_space = lambda d: 80e9
    engine._check_download_space(tempfile.mkdtemp(), 32.75e9)
    check("80 GB free is", True)
finally:
    locations.free_space = real_free

# the join's progress, from the file being written against what goes in
jd = tempfile.mkdtemp(prefix="vc_join_")
check("not joining: no join progress", engine._join_progress(jd) is None)
open(os.path.join(jd, "vod.mp4"), "wb").write(b"x" * 1000)
open(os.path.join(jd, "vod.temp.mp4"), "wb").write(b"x" * 250)
check("a quarter written: 25%", abs((engine._join_progress(jd) or 0) - 0.25) < 1e-9, engine._join_progress(jd))

# background work: one per key at a time, so a resumed download picks up its chat download still running
gate = __import__("threading").Event()
a = engine._Soon.start(("chat", "x"), lambda s: gate.wait(5) and "first")
b = engine._Soon.start(("chat", "x"), lambda s: "second")
check("started again while running: the same work, not a second copy", a is b)
gate.set()
check("its result", a.wait() == "first")
c = engine._Soon.start(("chat", "x"), lambda s: "again")
check("once it's finished, starting it again runs it again", c is not a and c.wait() == "again")
d = engine._Soon.start(("x", "y"), lambda s: 1 / 0)
try:
    d.wait()
    raised = False
except ZeroDivisionError:
    raised = True
check("an error in the background reaches whoever waits for it", raised and d.mark.is_set())

# ---------------------------------------------------------------- one bar for a video and its sound
seen = []
st = engine._Stepper(seen.append, lambda s: None, lambda s: None)
st.parts([900, 100])
for d in range(0, 901, 300):
    st.update(d, 900, None, None, None, None)
after_video = seen[-1]
for d in (0, 50, 100):
    st.update(d, 100, None, None, None, None)
check("video then sound: the bar doesn't start again for the sound", seen == sorted(seen), seen)
check("the video is its share of the bar, by size", abs(after_video - 0.9 * 0.98) < 0.01, after_video)
check("and the sound brings it to the end", seen[-1] > 0.97, seen[-1])
seen2 = []
st = engine._Stepper(seen2.append, lambda s: None, lambda s: None)
st.parts([0, 0])
st.update(500, 1000, None, None, None, None)
check("sizes unknown: the video counts for 90%", abs(seen2[-1] - 0.45 * 0.98) < 0.01, seen2)
seen3 = []
st = engine._Stepper(seen3.append, lambda s: None, lambda s: None)
for i, n in ((10, 100), (50, 100), (40, 100)):     # a piece count that goes back never moves the bar back
    st.update(None, None, i, n, None, None)
check("the bar never goes backwards", seen3 == sorted(seen3), seen3)

# ---------------------------------------------------------------- joins without +faststart
# yt-dlp adds +faststart to every MP4 it joins: a second pass that rewrites the whole file without it
# growing. On an 18 GB YouTube VOD that was over 3 minutes of no growth, and the stall check stopped it.
import yt_dlp  # noqa: E402

ppa = yt_dlp.parse_options(engine.NO_FASTSTART + ["https://example.com"]).ydl_opts["postprocessor_args"]
check("the CLI's join of video and sound turns +faststart off", ppa.get("merger") == ["-movflags", "-faststart"], ppa)
check("and Twitch's join still does", ppa.get("fixupm3u8") == ["-movflags", "-faststart"], ppa)

ff = engine.which("ffmpeg")
if ff:
    from yt_dlp.postprocessor.ffmpeg import FFmpegMergerPP
    md = tempfile.mkdtemp(prefix="vc_merge_")
    v, a, out = (os.path.join(md, n) for n in ("vod.f1.mp4", "vod.f2.webm", "vod.mp4"))
    subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=10", "-t", "2", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", v], check=True, stdin=subprocess.DEVNULL)
    subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440", "-t", "2", "-c:a", "libopus", a],
                   check=True, stdin=subprocess.DEVNULL)
    ydl = yt_dlp.YoutubeDL({"quiet": True, "ffmpeg_location": os.path.dirname(ff),
                            "postprocessor_args": {"merger": ["-movflags", "-faststart"]}})
    info = {"filepath": out, "__files_to_merge": [v, a],
            "requested_formats": [{"acodec": "none", "vcodec": "h264", "protocol": "https", "filepath": v},
                                  {"acodec": "opus", "vcodec": "none", "protocol": "https", "filepath": a}]}
    FFmpegMergerPP(ydl).run(info)
    head = open(out, "rb").read()
    check("a merged MP4 keeps its index at the end (written once, no rewrite pass)",
          0 < head.find(b"mdat") < head.find(b"moov"), (head.find(b"mdat"), head.find(b"moov")))
else:
    print("[skip] no FFmpeg: the real merge isn't checked")

# ---------------------------------------------------------------- 4.45 audit: a VOD found on disk
# A Twitch download stopped while yt-dlp joined it left vod.mp4 as MPEG-TS (and half a vod.temp.mp4);
# every later open reused it as finished. It's joined now. An MP4 FFprobe can't read is downloaded again.
if ff:
    rd = tempfile.mkdtemp(prefix="vc_reuse_")
    ts = os.path.join(rd, "vod.mp4")
    subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=10", "-f", "lavfi",
                    "-i", "sine=frequency=440", "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-f", "mpegts", ts], check=True, stdin=subprocess.DEVNULL)
    open(os.path.join(rd, "vod.temp.mp4"), "wb").write(b"x" * 5000)          # the join that was stopped
    check("before: the raw pieces are MPEG-TS", "mpegts" in (engine._container(ts) or ""), engine._container(ts))
    got = engine._reusable(ts, logs.append)
    check("a VOD stopped while being joined is joined, not reused as it was",
          got == ts and "mp4" in (engine._container(ts) or "") and "mpegts" not in engine._container(ts), engine._container(ts))
    check("and the half-written join is gone", not os.path.exists(os.path.join(rd, "vod.temp.mp4")))
    check("a finished MP4 is reused as it is", engine._reusable(ts, logs.append) == ts)
    bad = os.path.join(tempfile.mkdtemp(prefix="vc_bad_"), "vod.mp4")
    open(bad, "wb").write(b"\x00\x00\x00\x20ftypisom" + b"x" * 5000)           # stopped before its index
    check("an MP4 stopped part way is removed so it downloads again",
          engine._reusable(bad, logs.append) is None and not os.path.exists(bad))
    # 5.34.0: Twitch's VODs come in MP4 pieces, left fragmented by yt-dlp; every open read the whole file
    fd = tempfile.mkdtemp(prefix="vc_frag_")
    fr = os.path.join(fd, "vod.mp4")
    sub = os.path.join(fd, "track.srt")
    with open(sub, "w", encoding="utf-8") as sf:
        sf.write("1\\n00:00:00,000 --> 00:00:03,000\\nextra timed text\\n")
    subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=10", "-f", "lavfi",
                    "-i", "sine=frequency=440", "-f", "srt", "-i", sub, "-t", "4", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-g", "5", "-c:a", "aac", "-c:s", "mov_text",
                    "-movflags", "frag_keyframe+empty_moov", fr], check=True, stdin=subprocess.DEVNULL)
    before_streams = __import__("json").loads(subprocess.run([engine.ffprobe(), "-v", "error", "-show_entries",
        "stream=codec_type", "-of", "json", fr], capture_output=True, text=True,
        stdin=subprocess.DEVNULL, check=True).stdout).get("streams", [])
    check("fragmented source fixture includes timed text", any(s.get("codec_type") == "subtitle" for s in before_streams), before_streams)
    check("a fragmented MP4 is told from its first boxes", acquire._fragmented(fr))
    check("an ordinary MP4 isn't", not acquire._fragmented(ts))
    check("nor is something that isn't an MP4", not acquire._fragmented(os.path.join(fd, "nothing.mp4")))
    for k in (171, 172):
        open(os.path.join(fd, f"vod.mp4.part-Frag{k}"), "wb").write(b"x" * 1000)    # a stopped download's pieces
    # what was worked out from it before (moments found, the deep scan's words) is kept, not redone
    import analysis
    import numpy as np
    wk = tempfile.mkdtemp(prefix="vc_frag_work_")
    an_key = analysis._analysis_key(fr, [], 6.0, False)
    analysis._save_analysis(os.path.join(wk, "analysis.npz"), an_key,
                            analysis.Analysis(4.0, np.zeros(4), np.ones(4), False, True))
    st0 = os.stat(fr)
    json_tx = {"video": f"{st0.st_size}:{int(st0.st_mtime)}", "tx": {"small|en": {"words": [[0, 1, "hi"]], "covered": [[0, 4]]}}}
    open(os.path.join(wk, "transcripts.json"), "w", encoding="utf-8").write(__import__("json").dumps(json_tx))
    got = engine._reusable(fr, logs.append, workdir=wk)
    check("a fragmented VOD on disk is joined into one ordinary MP4", got == fr and not acquire._fragmented(fr))
    # The join must not carry Twitch's timed-text/data tracks into the resulting MP4.
    streams = __import__("json").loads(subprocess.run([engine.ffprobe(), "-v", "error", "-show_entries",
        "stream=codec_type,codec_name", "-of", "json", fr], capture_output=True, text=True,
        stdin=subprocess.DEVNULL, check=True).stdout).get("streams", [])
    check("joined VOD contains only video and audio streams",
          bool(streams) and all(s.get("codec_type") in ("video", "audio") for s in streams), streams)
    st1 = os.stat(fr)
    check("the moments found before still match the joined video (not found again)",
          analysis._load_analysis(os.path.join(wk, "analysis.npz"), analysis._analysis_key(fr, [], 6.0, False)) is not None)
    check("and so do the deep scan's words",
          __import__("json").load(open(os.path.join(wk, "transcripts.json"), encoding="utf-8"))["video"]
          == f"{st1.st_size}:{int(st1.st_mtime)}")
    dur = subprocess.run([engine.ffprobe(), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", fr],
                         capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout.strip()
    check("with the whole video still in it", abs(float(dur or 0) - 4) < 0.5, dur)
    check("and the stopped download's leftover pieces are gone",
          not [f for f in os.listdir(fd) if "Frag" in f], os.listdir(fd))
    fr2 = os.path.join(tempfile.mkdtemp(prefix="vc_frag2_"), "vod.mp4")
    subprocess.run([ff, "-v", "error", "-y", "-i", fr, "-c", "copy", "-movflags", "frag_keyframe+empty_moov", fr2],
                   check=True, stdin=subprocess.DEVNULL)
    got = engine._finish_download(os.path.dirname(fr2), "t", 4, lambda f: None, logs.append)
    check("a fresh download that came fragmented is joined before it's used", got[0] == fr2 and not acquire._fragmented(fr2))
    real_probe = engine.ffprobe
    # the download code (acquire.py) holds its own reference to engine's helper: replaced in both
    engine.ffprobe = acquire.ffprobe = lambda: "/no/such/ffprobe"
    keep = os.path.join(tempfile.mkdtemp(prefix="vc_keep_"), "vod.mp4")
    open(keep, "wb").write(b"x" * 5000)
    check("no FFprobe: a VOD on disk is reused as before (never deleted on a guess)",
          engine._reusable(keep, logs.append) == keep and os.path.exists(keep))
    engine.ffprobe = acquire.ffprobe = real_probe
else:
    print("[skip] no FFmpeg: reusing a VOD isn't checked")

# space for a download picked up again: what's on disk isn't needed twice
real_free = locations.free_space
real_dir = locations.download_dir
try:
    sd = tempfile.mkdtemp(prefix="vc_space_")
    locations.download_dir = lambda w: sd
    locations.free_space = lambda d: 50e9
    try:
        engine._check_download_space(sd, 32.75e9)
        fresh_ok = True
    except RuntimeError:
        fresh_ok = False
    check("a fresh 33 GB VOD with 50 GB free is refused (it needs room for the join)", not fresh_ok)
    real_bytes = acquire._download_bytes
    acquire._download_bytes = lambda folder: int(20e9)     # 20 GB already downloaded (a real file that big is slow on Windows)
    try:
        engine._check_download_space(sd, 32.75e9)
        resumed_ok = True
    except RuntimeError:
        resumed_ok = False
    finally:
        acquire._download_bytes = real_bytes
    check("the same VOD with 20 GB of it on disk is let through", resumed_ok)
finally:
    locations.free_space = real_free
    locations.download_dir = real_dir

# TwitchDownloader: its output only becomes vod.mp4 when it says it's done
TDL = r"""
import json, os, sys, time
out = sys.argv[sys.argv.index("-o") + 1] if "-o" in sys.argv else ""
mode = os.environ["TDL_MODE"]
if out:
    open(out + ".args", "w").write(json.dumps(sys.argv[1:]))
    open(out + ".tries", "a").write(json.dumps(sys.argv[1:]) + "\n")
overwrite = "--collision" in sys.argv and sys.argv[sys.argv.index("--collision") + 1] == "Overwrite"
if os.path.exists(out) and not overwrite:
    print("The file already exists. Overwrite? [Y] Yes / [N] No / [E] Exit: ", flush=True)
    sys.exit(1)            # TwitchDownloader's Prompt, with nothing to read on stdin
if sys.argv[1] == "info":
    print(os.environ.get("TDL_LIST", ""))
    sys.exit(0 if os.environ.get("TDL_LIST") else 1)
if sys.argv[1] == "chatdownload":
    open(out, "w").write(json.dumps({"comments": [{"content_offset_seconds": 1.0, "message": {"body": "W"}, "commenter": {"name": "a"}}]}))
    sys.exit(0)
q = sys.argv[sys.argv.index("-q") + 1] if "-q" in sys.argv else ""
if mode == "refuse_hi" and q in ("", "1440p", "2160p"):
    print("403" if q else "FORBIDDEN", flush=True)
    for i in range(32):
        print("cleanup", i, flush=True)
    sys.exit(1)
if mode == "secret":
    print("Authorization: OAuth syntheticSecret1234567890", flush=True)
    print("https://example.invalid/?sig=syntheticSecret1234567890", flush=True)
    sys.exit(1)
if "--temp-path" in sys.argv:
    tp = sys.argv[sys.argv.index("--temp-path") + 1]
    os.makedirs(os.path.join(tp, "piece"), exist_ok=True)
    open(os.path.join(tp, "piece", "0.ts"), "wb").write(b"x" * 100)
print("[STATUS] - Downloading 50%", flush=True)
open(out, "wb").write(b"x" * 4096)
if mode == "fail":
    sys.exit(1)
if mode == "hang":
    time.sleep(120)
print("[STATUS] - Downloading 100%", flush=True)
"""
tscript = os.path.join(tmp, "fake_tdl.py")
open(tscript, "w").write(TDL)
tdl = os.path.join(tmp, "TwitchDownloaderCLI" + (".bat" if os.name == "nt" else ""))
open(tdl, "w").write(f'@"{sys.executable}" "{tscript}" %*\n' if os.name == "nt"
                     else f'#!/bin/sh\nexec "{sys.executable}" "{tscript}" "$@"\n')
os.chmod(tdl, 0o755)
real_which = engine.which
engine.which = acquire.which = lambda n: tdl if n == "TwitchDownloaderCLI" else None   # engine's helper, and acquire's reference
import builtins  # noqa: E402
real_import = builtins.__import__


def no_ytdlp(name, *a, **k):
    if name == "yt_dlp":
        raise ImportError(name)
    return real_import(name, *a, **k)


builtins.__import__ = no_ytdlp
try:
    for mode in ("fail", "ok", "hang"):
        os.environ["TDL_MODE"] = mode
        # starting the stand-in can take several seconds on Windows CI: only the stuck one gets the short limit
        acquire.DOWNLOAD_STALL_S = 4 if mode == "hang" else 60
        wd = tempfile.mkdtemp(prefix="vc_tdl_")
        t0 = time.monotonic()
        try:
            res = engine._download_video("https://www.twitch.tv/videos/1", "1", wd, 1080, "", logs.append,
                                         lambda f: None, steps.append, lambda: None)
        except RuntimeError as e:
            res = str(e)
        took = time.monotonic() - t0
        has_vod = engine._video_in(wd)
        if mode == "fail":
            check("TwitchDownloader stopped part way: no vod.mp4 left to be reused", has_vod is None and isinstance(res, str), res)
        elif mode == "ok":
            check("TwitchDownloader finished: its file becomes vod.mp4",
                  isinstance(res, tuple) and res[0].endswith("vod.mp4") and not os.path.exists(os.path.join(wd, engine.TDL_PART)), res)
            dl_dir = os.path.dirname(res[0]) if isinstance(res, tuple) else wd
            args = json.load(open(os.path.join(dl_dir, engine.TDL_PART + ".args")))
            # 6.45.0: never asks "overwrite?", keeps its pieces beside the download (not on C:), and takes Download quality
            check("TwitchDownloader: overwrites, its pieces beside the download, the quality asked for",
                  args[args.index("--collision") + 1] == "Overwrite" and args[args.index("-q") + 1] == "1080p"
                  and args[args.index("--temp-path") + 1] == os.path.join(dl_dir, acquire.TDL_CACHE), args)
            check("TwitchDownloader: its pieces are deleted afterwards", not os.path.exists(os.path.join(dl_dir, acquire.TDL_CACHE)))
        else:
            check("a stuck TwitchDownloader is stopped instead of waited for for ever",
                  isinstance(res, str) and has_vod is None and took < 30, (res, round(took, 1)))
    # 6.46.0: Best, 1440p or 2160p refused by Twitch: tried once more at 1080p; 1080p refused isn't tried again
    os.environ["TDL_MODE"] = "refuse_hi"
    acquire.DOWNLOAD_STALL_S = 60
    for asked, want_qs in ((1440, ["1440p", "1080p"]), (0, ["", "1080p"])):
        wd = tempfile.mkdtemp(prefix="vc_tdl_hi_")
        logs.clear()
        res = engine._download_video("https://www.twitch.tv/videos/1", "1", wd, asked, "", logs.append, lambda f: None,
                                     steps.append, lambda: None)
        dl_dir = os.path.dirname(res[0])
        tries = [json.loads(x) for x in open(os.path.join(dl_dir, engine.TDL_PART + ".tries"))]
        qs = [a[a.index("-q") + 1] if "-q" in a else "" for a in tries]
        check(f"{asked or 'Best'} refused: downloaded at 1080p instead, and said", qs == want_qs and res[0].endswith("vod.mp4")
              and any("Trying 1080p" in m for m in logs), (qs, logs[-3:]))
    check("which qualities are tried", acquire.tdl_heights(720) == [720] and acquire.tdl_heights(1080) == [1080]
          and acquire.tdl_heights(2160) == [2160, 1080] and acquire.tdl_heights(0) == [0, 1080])

    # the exact version is asked for, from TwitchDownloader's own list (as 1.56.7 writes it, without a comma after the rate)
    def listed(*rows):
        return "\n".join(f'#EXT-X-STREAM-INF:BANDWIDTH=1,CODECS="{c},mp4a.40.2",RESOLUTION={s},FRAME-RATE={f}STABLE-VARIANT-ID="x"\nhttps://x/{s}'
                         for s, f, c in rows) + '\n#EXT-X-STREAM-INF:BANDWIDTH=1,CODECS="mp4a.40.2",STABLE-VARIANT-ID="audio_only"\n'
    wide = [("1920x1080", "58.644", "avc1.64"), ("1280x720", "60.000", "avc1.4D"), ("1280x720", "30.000", "avc1.4D"), ("852x480", "30.001", "avc1.4D")]
    tall = [("1080x1920", "60.000", "avc1.64"), ("720x1280", "60.000", "avc1.4D"), ("406x720", "60.000", "avc1.4D")]
    both, pick = listed(*tall, *wide), acquire.tdl_quality
    check("Dual Format: the horizontal version, whatever the quality asked for",
          [pick(both, h) for h in (0, 2160, 1080, 720, 480)] == ["1920x1080p59", "1920x1080p59", "1920x1080p59", "1280x720p60", "852x480p30"],
          [pick(both, h) for h in (0, 2160, 1080, 720, 480)])
    check("no version of that height: the next one down, not the best", pick(listed(("1600x900", "60", "avc1"), wide[3]), 720) == "852x480p30")
    check("a stream that's only vertical still downloads", pick(listed(*tall), 1080) == "1080x1920p60")
    hevc = listed(("2560x1440", "60", "hvc1"), wide[0])
    check("H.264 first, unless Best is asked for", (pick(hevc, 1440), pick(hevc, 0)) == ("1920x1080p59", "2560x1440p60"))
    check("a 1080p that's only HEVC isn't skipped for 720p in H.264",
          pick(listed(("1920x1080", "60", "hvc1"), wide[1]), 1080) == "1920x1080p60")
    import base64  # noqa: E402
    hidden = base64.b64encode(json.dumps([{"CODECS": "avc1.64,mp4a.40.2", "RESOLUTION": "2560x1440", "FRAME-RATE": 60.0}]).encode()).decode()
    held = f'#EXT-X-SESSION-DATA:DATA-ID="com.amazon.ivs.unavailable-media",VALUE="{hidden}"\n' + listed(*wide)
    check("2K held back from the signed out is still tried, and 1080p after it",
          [pick(held, h) for h in acquire.tdl_heights(0)] == ["2560x1440p60", "1920x1080p59"] and pick(held, 1080) == "1920x1080p59"
          and pick(held.replace(hidden, "!"), 0) == "1920x1080p59")
    check("no list: the height alone, as before", (pick("", 1080), pick("", 0)) == ("1080p", ""))
    os.environ["TDL_MODE"], os.environ["TDL_LIST"] = "ok", both
    real_probe = acquire.probe
    try:
        for size, good in (((1920, 1080), True), ((1080, 1920), False)):
            acquire.probe = lambda _p, s=size: {"width": s[0], "height": s[1]}
            wd = tempfile.mkdtemp(prefix="vc_tdl_dual_")
            try:
                res = engine._download_video("https://www.twitch.tv/videos/1", "1", wd, 1080, "", logs.append, lambda f: None,
                                             steps.append, lambda: None)
            except RuntimeError as e:
                res = str(e)
            args = json.load(open(os.path.join(wd, engine.TDL_PART + ".args")))
            check(f"the backup download asks for that version, and {'keeps it' if good else 'refuses a vertical picture'}",
                  args[args.index("-q") + 1] == "1920x1080p59" and (isinstance(res, tuple) if good
                                                                   else "vertical" in res and engine._video_in(wd) is None), (args, res))
    finally:
        acquire.probe = real_probe
        os.environ.pop("TDL_LIST")

    # The fallback must not look up a token or forward private diagnostics.
    from unittest import mock as _mock  # noqa: E402
    import twitchauth  # noqa: E402
    secret = "syntheticSecret1234567890"
    with (_mock.patch.object(twitchauth, "token", return_value=secret) as saved,
          _mock.patch.dict(sys.modules, {"yt_dlp.cookies": None})):
        os.environ["TDL_MODE"] = "secret"
        wd = tempfile.mkdtemp(prefix="vc_tdl_private_")
        logs.clear()
        try:
            engine._download_video("https://www.twitch.tv/videos/1", "1", wd, 2160, "firefox", logs.append,
                                   lambda f: None, steps.append, lambda: None)
        except RuntimeError as exc:
            message = str(exc)
        else:
            raise AssertionError("the fake downloader should have failed")
        tries = open(os.path.join(wd, engine.TDL_PART + ".tries")).readlines()
        check("no OAuth argument or saved credential and no retry for an unrelated error",
              len(tries) == 1 and "--oauth" not in tries[0] and secret not in tries[0] and not saved.called)
        check("tool output excluded from logs and final error", "TwitchDownloader" in message
              and secret not in message + str(logs) + str(steps))
    check("yt-dlp diagnostics hide Twitch credentials",
          secret not in acquire._clean_ytdlp_error(f"ERROR: auth-token={secret}"))
    # 6.45.0: a chat.part.json left by a chat download that was stopped no longer stops every later one
    os.environ["TDL_MODE"] = "ok"
    wd = tempfile.mkdtemp(prefix="vc_tdl_chat_")
    open(os.path.join(wd, "chat.part.json"), "w").write('{"comments": [')
    chat = acquire._download_chat("https://www.twitch.tv/videos/1", "1", wd, logs.append)
    check("a chat.part.json left behind: the chat still downloads", len(chat) == 1 and os.path.isfile(os.path.join(wd, "chat.json")), chat)
    # 6.45.0: a full drive isn't handed to TwitchDownloader to fill the same way
    check("full drive: not tried with TwitchDownloader", acquire._DISK_FULL.search("ERROR: [Errno 28] No space left on device")
          and acquire._DISK_FULL.search("There is not enough space on the disk") and not acquire._DISK_FULL.search("HTTP Error 403"))
    check("TwitchDownloader: signed out at all qualities, Best asks for no quality",
          "-q" not in acquire.tdl_video_cmd("t", "1", "o", "c", "")
          and all("--oauth" not in acquire.tdl_video_cmd("t", "1", "o", "c", q) for q in ("", "720p", "1920x1080p60")))
finally:
    builtins.__import__ = real_import
    engine.which = acquire.which = real_which
    acquire.DOWNLOAD_STALL_S = 4

# ---------------------------------------------------------------- 5.38.0: a join says how far it's got
GB = 1e9
line = acquire._join_line("Putting the video together (Twitch sent it in pieces)", int(7.4 * GB), 19.8 * GB, 60.0)
check("a join part way says how much is written and the time left, without the bracket",
      line is not None and line[0] == "Putting the video together · 7.4 of 19.8 GB · about 1:41 left"
      and abs(line[1] - 7.4 / 19.8) < 1e-6, line)
check("nothing written yet: nothing to say", acquire._join_line("Joining", 0, 19.8 * GB, 10.0) is None)
early = acquire._join_line("Joining", int(0.1 * GB), 19.8 * GB, 2.0)
check("too early to tell the time left: the size only", early is not None and "left" not in early[0], early)
check("a copy a little bigger than the original stays under a full bar",
      acquire._join_line("Joining", int(20 * GB), 19.8 * GB, 300.0)[1] == 0.99)

# the join itself moves the step and the bar: the first look at the new file's size comes on its first half-second
if ff:
    jd = tempfile.mkdtemp(prefix="vc_slowjoin_")
    slow = os.path.join(jd, "vod.mp4")
    subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=20", "-f", "lavfi",
                    "-i", "sine=d=20", "-c:v", "libx264", "-preset", "ultrafast", "-g", "60", "-c:a", "aac", "-shortest",
                    "-movflags", "frag_keyframe+empty_moov", slow], check=True)
    steps, bars = [], []
    got = acquire._unfragment(slow, lambda m: None, steps.append, lambda: None, jd, bars.append)
    check("a join shows how much is written (MB on a small one) on the step and moves the bar",
          got == slow and not acquire._fragmented(slow) and any(" MB" in x for x in steps)
          and bool(bars) and all(0 < b < 1 for b in bars), (steps, bars))
else:
    print("[skip] no FFmpeg: a real join's progress isn't checked")

# ---------------------------------------------------------------- 5.39.0: downloaded on the SSD, landed on the hard drive
import locations  # noqa: E402
real_seek = locations.seek_penalty
try:
    locations.seek_penalty = lambda folder: False if "elsewhere" not in folder else None
    real_dl = locations.download_dir
    locations.download_dir = lambda wd: wd
    other = os.path.join(tempfile.gettempdir(), "elsewhere", "vod_1")
    real_drive, real_free = locations._drive, locations.free_space
    locations._drive = lambda p: "Z:" if "elsewhere" in p else "C:"
    locations.free_space = lambda p: int(500e9)
    st = locations.staging_dir(other, 1e9)
    check("a download headed for a drive that isn't a known SSD is fetched on the app's SSD",
          bool(st) and st.startswith(os.path.join(str(locations.paths.DATA_DIR), "downloading")), st)
    locations.seek_penalty = lambda folder: False
    check("both drives SSDs: straight to its folder", locations.staging_dir(other, 1e9) == "")
    locations.seek_penalty = lambda folder: None
    check("the app's drive not known to be an SSD: straight to its folder", locations.staging_dir(other, 1e9) == "")
    locations.free_space = lambda p: int(5e9)
    locations.seek_penalty = lambda folder: False if "elsewhere" not in folder else None
    check("too little room on the SSD for the pieces and the joined copy: straight to its folder",
          locations.staging_dir(other, 1e9) == "")
    locations._drive, locations.free_space = real_drive, real_free
    locations.download_dir = real_dl
finally:
    locations.seek_penalty = real_seek

stage_d, land_d = tempfile.mkdtemp(prefix="vc_stage_"), tempfile.mkdtemp(prefix="vc_land_")
open(os.path.join(stage_d, "vod.mp4"), "wb").write(b"v" * 300_000)
open(os.path.join(stage_d, "vod.f140.m4a"), "wb").write(b"x" * 2000)
moves = []
got = engine._finish_download(stage_d, "t", 4, lambda f: None, lambda m: None, out_dir=stage_d, step=moves.append,
                              land_in=land_d)
check("a staged download that needs no join is moved to its folder, whole",
      got[0] == os.path.join(land_d, "vod.mp4") and os.path.getsize(got[0]) == 300_000, got)
check("and the staging folder is gone with its leftovers", not os.path.exists(stage_d))
check("a stopped move leaves nothing that looks finished",
      engine._video_in(os.path.dirname(os.path.join(land_d, "x"))) == got[0]
      and not any(f.startswith("vod.landing") for f in os.listdir(land_d)))
if ff:
    stage_f, land_f = tempfile.mkdtemp(prefix="vc_stagef_"), tempfile.mkdtemp(prefix="vc_landf_")
    fsrc = os.path.join(stage_f, "vod.mp4")
    subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=4", "-f", "lavfi",
                    "-i", "sine=d=4", "-c:v", "libx264", "-preset", "ultrafast", "-g", "30", "-c:a", "aac", "-shortest",
                    "-movflags", "frag_keyframe+empty_moov", fsrc], check=True, stdin=subprocess.DEVNULL)
    got = engine._finish_download(stage_f, "t", 4, lambda f: None, lambda m: None, out_dir=stage_f, land_in=land_f)
    check("a staged Twitch download in pieces is joined straight into its folder",
          got[0] == os.path.join(land_f, "vod.mp4") and not acquire._fragmented(got[0]) and not os.path.exists(stage_f),
          got)
else:
    print("[skip] no FFmpeg: a staged join isn't checked")

# ---------------------------------------------------------------- 4.45: only a low resolution on offer
yt360 = {"requested_formats": [{"height": 360, "vcodec": "avc1"}, {"vcodec": "none"}],
         "formats": [{"height": 144, "vcodec": "avc1"}, {"height": 360, "vcodec": "avc1"}, {"vcodec": "none"}]}
w = engine.low_quality(yt360, 1080, "youtube")
check("YouTube offering only 360p: a warning, with what to do", "360p" in w and "Use cookies from" in w, w)
check("a 1080p download: no warning", engine.low_quality({"requested_formats": [{"height": 1080}]}, 1080, "youtube") == "")
check("you asked for 480p: no warning", engine.low_quality(yt360, 480, "youtube") == "")
check("better on offer but not picked: not the site's doing, no warning",
      engine.low_quality(dict(yt360, formats=yt360["formats"] + [{"height": 720, "vcodec": "avc1"}]), 1080, "youtube") == "")
check("a low-resolution X video: warned, without the YouTube advice",
      "YouTube" not in engine.low_quality({"height": 360, "formats": [{"height": 360, "vcodec": "avc1"}]}, 1080, "x"))
check("nothing known: no warning", engine.low_quality({}, 1080, "youtube") == "" and engine.low_quality(None, 1080, "x") == "")

# ---------------------------------------------------------------- the main download and Live: never a Dual Format stream's vertical version
import yt_dlp  # noqa: E402
import live  # noqa: E402


def chosen(fmt, rows):
    """What yt-dlp itself picks from a Twitch list of (size, fps, codec)."""
    hls = {"ext": "mp4", "protocol": "m3u8_native", "acodec": "mp4a.40.2"}
    formats = [{**hls, "format_id": "Audio_Only", "url": "https://x/a", "vcodec": "none"}]
    for size, fps, codec in rows:
        rw, rh = map(int, size.split("x"))
        formats.append({**hls, "format_id": size, "url": f"https://x/{size}", "width": rw, "height": rh, "fps": fps, "vcodec": codec})
    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "format": fmt}) as y:
        return y.process_video_result({"id": "1", "title": "t", "extractor": "t", "extractor_key": "T", "webpage_url": "https://x",
                                       "formats": formats}, download=False)["format_id"]


def live_format(height, youtube):
    """The format choice a live recording hands yt-dlp."""
    asked = []

    class Asked:
        def __init__(self, opts):
            asked.append(opts["format"])

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def extract_info(self, *_a, **_k):
            return {"url": "https://x/live.m3u8", "live_status": "is_live", "id": "1"}
    s = live.LiveSession.__new__(live.LiveSession)
    s.via_ytdlp, s.direct, s.channel, s.source, s.cookies, s.title, s.segments = youtube, False, "someone", "https://x", "", "t", []
    s.max_height = height or 100_000
    was, engine.which = engine.which, lambda _n: None
    ydl, yt_dlp.YoutubeDL = yt_dlp.YoutubeDL, Asked
    try:
        s._resolve()
    finally:
        engine.which, yt_dlp.YoutubeDL = was, ydl
    return asked[0]


WIDE = [("1920x1080", 58.644, "avc1.64"), ("1280x720", 60, "avc1.4D"), ("852x480", 30, "avc1.4D")]
TALL = [("1080x1920", 60, "avc1.64"), ("720x1280", 60, "avc1.4D"), ("406x720", 60, "avc1.4D")]
HEIGHTS = (0, 2160, 1440, 1080, 720, 480)
WANT = ["1920x1080"] * 4 + ["1280x720", "852x480"]
for where, choice in (("VOD", engine._video_format), ("Twitch live", lambda q: live_format(q, False)), ("YouTube live", lambda q: live_format(q, True))):
    got = [chosen(choice(q), TALL + WIDE) for q in HEIGHTS]
    check(f"{where}, Dual Format: the horizontal version at every quality, 1080p included", got == WANT, got)
    got = [chosen(choice(q), WIDE) for q in HEIGHTS]
    check(f"{where}, an ordinary stream: the same versions", got == WANT, got)
    check(f"{where}, a stream that's only vertical still works", chosen(choice(0), TALL) == "1080x1920" and bool(chosen(choice(480), TALL)))
    check(f"{where}: horizontal even when only the vertical version is H.264",
          chosen(choice(1080), [("608x1080", 60, "avc1.64"), ("1920x1080", 60, "hvc1.1")]) == "1920x1080")
    mixed = [("1080x1920", 60, "avc1.64"), ("1920x1080", 60, "hvc1.1"), ("1280x720", 60, "avc1.4D")]
    check(f"{where}: a horizontal 1080p that's only HEVC isn't skipped for a smaller H.264 one",
          [chosen(choice(q), mixed) for q in HEIGHTS[:5]] == ["1920x1080"] * 4 + ["1280x720"], [chosen(choice(q), mixed) for q in HEIGHTS[:5]])
    both_codecs = [("1920x1080", 60, "avc1.64"), ("2560x1440", 60, "hvc1.1")]
    check(f"{where}: H.264 at 1080p still goes before 1440p in HEVC", chosen(choice(1440), both_codecs) == "1920x1080")
variants = live.parse_playlist("#EXTM3U\n" + "".join(f"#EXT-X-STREAM-INF:BANDWIDTH=6000000,RESOLUTION={r[0]}\nhttps://x/{r[0]}\n" for r in TALL + WIDE),
                               "https://x/")["variants"]
got = [live.pick_variant(variants, q or 100_000).rsplit("/", 1)[-1] for q in HEIGHTS]
check("a live playlist read by Clip Radar itself: the horizontal version too", got == WANT, got)
check("a playlist that's only vertical still records", live.pick_variant([v for v in variants if v["width"] < v["height"]], 100_000) == "https://x/1080x1920")

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
