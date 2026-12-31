"""
Which engine each Whisper task runs on (4.37): finding the card, the choice by task and load, whisper.cpp on Vulkan and
its way back to the CPU, and captions never keeping words the card guessed for a title.

There's no GPU in CI: the card is a stand-in, and whisper-cli is a small script that answers the way the real one does.

  python tests/test_gpu_choice.py
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import threading
import time
from ci_slack import limit  # noqa: E402  (6.12.2: room for a slow CI machine)
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, os.path.join(HERE, "..", "src", "stubs"))

import numpy as np  # noqa: E402

import engine  # noqa: E402
import whisper  # noqa: E402
import gpu  # noqa: E402
import server  # noqa: E402
import listening  # noqa: E402
import whispercpp  # noqa: E402

failures = []
VK_BEFORE = {n for n in os.listdir(tempfile.gettempdir()) if n.startswith("vk_")}   # older runs, not this one


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


# ---------------------------------------------------------------- finding the card
check("makers from Windows' names", [gpu._vendor(n) for n in ("AMD Radeon RX 7600 XT", "Radeon RX 480", "Intel(R) Arc(TM) A380",
                                                              "NVIDIA GeForce RTX 3060", "Matrox G200")]
      == ["amd", "amd", "intel", "nvidia", ""])
check("virtual adapters aren't cards", all(gpu.NOT_A_CARD.search(n) for n in (
    "Microsoft Basic Display Adapter", "Parsec Virtual Display Adapter", "Microsoft Remote Display Adapter")))
gpu._cache["cards"] = [{"name": "AMD Radeon RX 7600 XT", "vendor": "amd", "vram_mb": 16368},
                       {"name": "Intel(R) UHD Graphics", "vendor": "intel", "vram_mb": 128}]
check("the card with the most memory is the one used", gpu.card()["vendor"] == "amd")
gpu._cache["cards"] = [{"name": "Matrox G200", "vendor": "", "vram_mb": 16}]
check("a card nobody can use counts as none", gpu.card()["vendor"] == "")
gpu.forget()
check("the real list reads without failing", isinstance(gpu.cards(), list))
check("the CPU's load reads", 0 <= gpu.cpu_load() <= 100)
check("whether a game is in front reads without failing", gpu.game_up() in (True, False))
gpu._load.pop("game_at", None)
real_shell = getattr(gpu.ctypes, "windll", None)
if real_shell is not None:
    def quns(state):
        class Shell:
            @staticmethod
            def SHQueryUserNotificationState(ref):
                ref._obj.value = state
                return 0
        return type("W", (), {"shell32": Shell, "kernel32": real_shell.kernel32})()
    for state, want in ((1, False), (2, True), (3, True), (4, False), (5, False)):
        gpu._load.pop("game_at", None)
        gpu.ctypes.windll = quns(state)
        check(f"Windows' notification state {state} is {'a' if want else 'no'} game", gpu.game_up() is want)
    gpu.ctypes.windll = real_shell
    gpu._load.pop("game_at", None)
line = ('"(PDH-CSV 4.0)","\\\\PC\\GPU Engine(pid_1_luid_0x0_0xC9_phys_0_eng_0_engtype_3D)\\Utilization Percentage",'
        '"\\\\PC\\GPU Engine(pid_2_luid_0x0_0xC9_phys_0_eng_0_engtype_3D)\\Utilization Percentage",'
        '"\\\\PC\\GPU Engine(pid_3_luid_0x0_0xC9_phys_0_eng_1_engtype_Compute_0)\\Utilization Percentage"\n'
        '"10/31/2026 01:00:00.000","40.5","30.0","12.0"\n')
real_run = gpu.subprocess.run
gpu.subprocess.run = lambda *a, **k: type("R", (), {"stdout": line})()
check("the card's load is its busiest engine, added up across programs", gpu._read_gpu_load() == 70.5, gpu._read_gpu_load())
gpu.subprocess.run = lambda *a, **k: type("R", (), {"stdout": "Error: no such counter"})()
check("no counters (an old Windows): the load reads 0, not an error", gpu._read_gpu_load() == 0.0)
gpu.subprocess.run = real_run

# ---------------------------------------------------------------- the choice
d = gpu.decide
check("titles go on a free card", d("titles", "auto", True, 30, False)[0] == "vulkan")
check("Deep scan goes on a free card", d("scan", "auto", True, 30, False)[0] == "vulkan")
check("captions stay on the CPU, however free the card", d("captions", "auto", True, 95, False)[0] == "whisper")
check("a busy card and a CPU with room: titles move to the CPU", d("titles", "auto", True, 30, True)[0] == "whisper")
check("both busy: the card, which takes the least CPU", d("titles", "auto", True, 90, True)[0] == "vulkan")
check("a game on the card, the CPU at 45%: titles stay on the card (6.1.1)", d("titles", "auto", True, 45, True, True)[0] == "vulkan")
check("and Deep scan too", d("scan", "auto", True, 45, True, True)[0] == "vulkan")
check("a game in front with the card free changes nothing", d("titles", "auto", True, 45, False, True)[0] == "vulkan")
check("captions still need the CPU's exact words during a game", d("captions", "auto", True, 45, True, True)[0] == "whisper")
check("you choosing the CPU still wins during a game", d("titles", "cpu", True, 45, True, True)[0] == "whisper")
check("you choosing the CPU wins", d("titles", "cpu", True, 0, False)[0] == "whisper")
check("you choosing the card wins, captions too", d("captions", "gpu", True, 95, True)[0] == "vulkan")
check("no engine on the card, nothing goes there", d("titles", "gpu", False, 0, False)[0] == "whisper")
check("the mode is kept", gpu.set_mode("cpu")["mode"] == "cpu" and gpu.mode() == "cpu")
try:
    gpu.set_mode("turbo")
    check("a made-up mode is refused", False)
except ValueError:
    check("a made-up mode is refused", gpu.mode() == "cpu")
gpu.set_mode("auto")

# ---------------------------------------------------------------- whisper.cpp, through a stand-in whisper-cli
AUDIO = np.zeros(16000 * 30, dtype=np.float32)
fake = os.path.join(tempfile.mkdtemp(prefix="cli_"), "fake_cli.py")
with open(fake, "w", encoding="utf-8") as f:
    f.write('''import json, os, sys, time
how = os.environ.get("FAKE_CLI", "ok")
print("whisper_backend_init_gpu: no GPU found", flush=True)      # its speech detector, on the CPU on purpose
if how != "nogpu":
    print("whisper_backend_init_gpu: using Vulkan0 backend", flush=True)
print("whisper_print_progress_callback: progress =  50%", flush=True)
if how == "crash":
    sys.exit(3)
if how == "slow":
    time.sleep(float(os.environ["FAKE_SLEEP"]))
words = ["hello", "there", "thanks", "for", "watching", "chat"]
json.dump({"transcription": [{"offsets": {"from": 500 * i, "to": 500 * i + 400}, "text": " " + w} for i, w in enumerate(words)]},
          open("a.json", "w"))
''')
real_command = whispercpp.command
whispercpp.command = lambda size, lang, exact=False: [sys.executable, fake]
stop = engine._HALLUCINATION
steps = []
words = whispercpp.transcribe(AUDIO, "small", "en", print, stop, steps.append)
check("whisper-cli's words come out in engine.transcribe's shape, made-up phrases gone",
      [w["word"] for w in words] == ["hello", "there", "chat"] and words[0]["end"] == 0.4, words)
check("its progress comes through", steps == [0.5], steps)
cmd = " ".join(real_command("large-v3", ""))
check("the command matches engine._transcribe's choices",
      all(x in cmd for x in ("-l auto", "-bs 5", "-mc 0", "-vsd 400", "-vspd 0", "-vp 400", "ggml-large-v3.bin")), cmd)
check("a title is heard without exact word times (quicker)", "-dtw" not in cmd and " -oj " in cmd, cmd)
cmd = " ".join(real_command("large-v3-turbo", "en", True))
check("a caption is heard with them (6.59.0)", all(x in cmd for x in ("-ojf", "-nfa", "-dtw large.v3.turbo", "ggml-large-v3-turbo")), cmd)
check("each model has its own name for them", "-dtw large.v3 " in " ".join(real_command("large-v3", "", True)) + " "
      and "-dtw small " in " ".join(real_command("small", "", True)) + " ")


def seg(text, frm, to, *toks):
    return {"text": text, "offsets": {"from": frm, "to": to}, "tokens": [{"text": t, "offsets": {"from": f}, "t_dtw": d} for t, f, d in toks]}


# DTW says where each word ends. The last two come after 3 s of silence the speech detector cut: 3000 ms on the segment's
# own time only, so their DTW times need it put back
got = whispercpp._words({"transcription": [
    seg(" what", 100, 300, (" what", 100, 30)), seg(" the", 300, 420, (" the", 300, 45)),
    seg(" fuck!", 4100, 4700, (" fu", 1100, 130), ("ck", 1300, 160), ("!", 1400, 190)), seg(" bro", 4700, 4900, (" bro", 1700, -1))]}, stop)
check("a word starts where the one before it ended", [(round(w["start"], 2), round(w["end"], 2)) for w in got[:2]] == [(0.0, 0.3), (0.3, 0.45)], got)
check("cut silence is put back, a pause isn't part of the word, nor is its punctuation",
      (round(got[2]["start"], 2), round(got[2]["end"], 2)) == (3.8, 4.6), got)
check("a word with no exact time keeps its own", (got[3]["start"], got[3]["end"]) == (4.7, 4.9), got)
hum = np.zeros(16000 * 4, dtype=np.float32)
hum[16000:19200] = hum[40000:44800] = 0.2 * np.sin(np.arange(4800) * 0.2)[:3200].max()      # sound at 1.0 to 1.2 s and 2.5 to 2.8 s
said = [{"start": 1.0, "end": 1.2, "word": "you"}, {"start": 1.9, "end": 2.3, "word": "fuck"}, {"start": 3.4, "end": 3.6, "word": "bro"}]
whispercpp._over_sound(said, hum)
check("a word timed onto the silence before it lasts through its sound", said[1]["start"] == 1.9 and 2.78 <= said[1]["end"] <= 2.9, said)
check("the ones timed right stay", said[0]["end"] == 1.2 and said[2] == {"start": 3.4, "end": 3.6, "word": "bro"}, said)
said = [{"start": 1.9, "end": 2.3, "word": "the"}, {"start": 2.4, "end": 2.8, "word": "fuck"}]
whispercpp._over_sound(said, hum)
check("sound that belongs to the next word isn't taken", said[0]["end"] == 2.3, said)
said = [{"start": 2.5, "end": 2.55, "word": "shit"}, {"start": 3.4, "end": 3.6, "word": "bro"}]
whispercpp._over_sound(said, hum)
check("a word given 50 ms lasts through its sound", 2.78 <= said[0]["end"] <= 2.9, said)
check("no leftovers in the temp folder", not [n for n in os.listdir(tempfile.gettempdir()) if n.startswith("vk_") and n not in VK_BEFORE])

os.environ["FAKE_CLI"] = "crash"
for n in range(whispercpp.STRIKES):
    try:
        whispercpp.transcribe(AUDIO, "small", "en", print)
        check("a crash is a failure", False)
    except whispercpp.Failed:
        pass
check("failing twice in a row hands it to the CPU for the session", whispercpp.turned_off())
gpu.forget()
os.environ["FAKE_CLI"] = "nogpu"
try:
    whispercpp.transcribe(AUDIO, "small", "en", print)
    check("no GPU in the end is a failure", False)
except whispercpp.Failed as e:
    check("no GPU in the end is a failure", "no graphics card" in str(e), e)
gpu.forget()
os.environ["FAKE_CLI"] = "ok"
whispercpp.transcribe(AUDIO, "small", "en", print)
check("one failure doesn't stick", not whispercpp.turned_off())
os.environ.update(FAKE_CLI="slow", FAKE_SLEEP="1.5")
short = np.zeros(16000 * 20, dtype=np.float32)
real_time = whispercpp.time.time
t0 = real_time()
whispercpp.time.time = lambda: t0 + (real_time() - t0) * 20    # as if this took 30 s for 20 s of sound
real_cpu_load, real_game_up = gpu.cpu_load, gpu.game_up
gpu.cpu_load = lambda: 20.0
gpu.game_up = lambda: False
for n in range(whispercpp.STRIKES):
    whispercpp.transcribe(short, "small", "en", print)
whispercpp.time.time = real_time
check("a card slower than the sound hands it to the CPU too", whispercpp.turned_off())
gpu.forget()
gpu.cpu_load = lambda: 98.0                  # a game has the CPU as well: it would do no better
t0 = real_time()
whispercpp.time.time = lambda: t0 + (real_time() - t0) * 20
for n in range(whispercpp.STRIKES):
    whispercpp.transcribe(short, "small", "en", print)
whispercpp.time.time = real_time
check("slow with the CPU full too: it stays on the card", not whispercpp.turned_off())
gpu.forget()
gpu.cpu_load = lambda: 45.0                  # a game on 12 threads: the CPU looks half free
gpu.game_up = lambda: True
t0 = real_time()
whispercpp.time.time = lambda: t0 + (real_time() - t0) * 20
for n in range(whispercpp.STRIKES):
    whispercpp.transcribe(short, "small", "en", print)
whispercpp.time.time = real_time
check("slow while a game is in front: it stays on the card, the CPU's load notwithstanding (6.1.1)",
      not whispercpp.turned_off())
gpu.cpu_load, gpu.game_up = real_cpu_load, real_game_up
gpu.forget()
os.environ["FAKE_CLI"] = "ok"
whispercpp._strike("a test")
whispercpp._strike("a test")
check("turned off, it's off", whispercpp.turned_off())
whispercpp.time.time = lambda: real_time() + whispercpp.RETRY_AFTER + 1
check("and the card gets another go later", not whispercpp.turned_off())
whispercpp._strike("a test")
check("one more failure then turns it off again", whispercpp.turned_off())
whispercpp.time.time = real_time
gpu.forget()


class Stop(Exception):
    pass


def cancelled():
    raise Stop()


try:
    whispercpp.transcribe(AUDIO, "small", "en", print, check=cancelled)
    check("cancelling stops it", False)
except Stop:
    check("cancelling stops it, and it doesn't count against the card", not whispercpp.turned_off())

# ---------------------------------------------------------------- the choice in practice
real = (gpu.whisper_gpu_ok, whispercpp.installed, whispercpp.has_model, gpu.card, gpu.cpu_load, gpu.gpu_load, gpu.game_up)
ran = []
real_cpp, real_cpu = whispercpp.transcribe, engine._transcribe
whispercpp.transcribe = lambda *a, **k: ran.append("card") or [{"start": 2.0, "end": 2.5, "word": "card"}]
whisper._transcribe = lambda *a, **k: ran.append("cpu") or [{"start": 2.0, "end": 2.5, "word": "cpu"}]
try:
    gpu.whisper_gpu_ok = lambda: False
    whispercpp.installed = lambda: True
    whispercpp.has_model = lambda s: True
    gpu.card = lambda: {"name": "AMD Radeon RX 7600 XT", "vendor": "amd", "vram_mb": 16368}
    gpu.cpu_load, gpu.gpu_load = (lambda: 30.0), (lambda wait=True: 5.0)
    gpu.game_up = lambda: False
    check("a Radeon: titles on the card", gpu.choose("titles", "large-v3")["engine"] == "vulkan")
    check("and Settings is told why", gpu._routes["titles"]["on"] == "gpu" and "free" in gpu._routes["titles"]["why"])
    check("and a caption stays on the CPU", gpu.choose("captions", "large-v3")["engine"] == "whisper")
    gpu.gpu_load = lambda wait=True: 96.0
    check("a full card with nothing full-screen in front: titles move to the CPU",
          gpu.choose("titles", "large-v3")["engine"] == "whisper")
    gpu.game_up = lambda: True
    check("a game in front filling the card: titles stay on it (6.1.1)", gpu.choose("titles", "large-v3")["engine"] == "vulkan")
    check("and Settings says why", "game" in gpu._routes["titles"]["why"], gpu._routes["titles"])
    gpu.game_up = lambda: False
    gpu.gpu_load = lambda wait=True: 5.0
    taken = [engine._hw_slots.acquire(blocking=False) for _ in range(engine.HW_SLOTS)]
    check("every render slot on the card taken: titles move too", gpu.choose("titles", "large-v3")["engine"] == "whisper")
    for _ in taken:
        engine._hw_slots.release()
    gpu.card = lambda: {"name": "Small card", "vendor": "amd", "vram_mb": 2048}
    check("a model too big for the card stays on the CPU", gpu.choose("scan", "large-v3")["engine"] == "whisper")
    check("titles' lighter one fits even there (6.19.0)", gpu.choose("titles", "large-v3")["engine"] == "vulkan")
    check("a smaller one fits", gpu.choose("titles", "small")["engine"] == "vulkan")
    gpu.card = lambda: {"name": "AMD Radeon RX 7600 XT", "vendor": "amd", "vram_mb": 16368}
    asked = []
    real_later = whispercpp.fetch_later
    whispercpp.fetch_later = lambda s, log: asked.append(s)
    whispercpp.has_model = lambda s: False
    check("a model not here yet: the CPU now, the download behind", gpu.choose("titles", "medium")["engine"] == "whisper"
          and asked == ["medium"])
    asked.clear()
    gpu.gpu_load = lambda wait=True: asked.append("load") or 5.0
    check("a caption stays on the CPU without fetching a model it won't use, or reading the card's load",
          gpu.choose("captions", "large-v3")["engine"] == "whisper" and asked == [], asked)
    check("and Settings is told the real reason", "exact" in gpu._routes["captions"]["why"], gpu._routes["captions"])
    gpu.gpu_load = lambda wait=True: 5.0
    gpu.set_mode("gpu")
    check("captions you put on the card still fetch their model", gpu.choose("captions", "large-v3")["engine"] == "whisper"
          and asked == ["large-v3"], asked)
    gpu.set_mode("auto")
    # 6.19.0: titles take the lighter model on the card, everything else the size you picked
    asked.clear()
    whispercpp.has_model = lambda s: s == "large-v3"
    pick = gpu.choose("titles", "large-v3")
    check("the lighter model not here yet: titles go on with yours, and it's fetched", pick["engine"] == "vulkan"
          and pick["card_size"] == "large-v3" and asked == ["large-v3-turbo"], (pick, asked))
    asked.clear()
    whispercpp.has_model = lambda s: False
    pick = gpu.choose("titles", "large-v3")
    check("neither here: only the small download", pick["engine"] == "whisper" and set(asked) == {"large-v3-turbo"}, asked)
    whispercpp.has_model = lambda s: True
    check("both here: titles take the lighter one", gpu.choose("titles", "large-v3")["card_size"] == "large-v3-turbo")
    check("Deep scan doesn't", gpu.choose("scan", "large-v3")["card_size"] == "large-v3")
    check("nor do titles with a smaller size picked", gpu.choose("titles", "small")["card_size"] == "small")
    gpu.set_mode("gpu")
    check("nor captions, even put on the card", gpu.choose("captions", "large-v3")["card_size"] == "large-v3")
    gpu.set_mode("auto")
    sizes = []
    fake, whispercpp.transcribe = whispercpp.transcribe, lambda audio, size, *a, **k: sizes.append(size) or []
    engine.transcribe(np.zeros(16000, dtype=np.float32), "large-v3", "en", print, pick=gpu.choose("titles", "large-v3"))
    whispercpp.transcribe = fake
    check("and the card is given that model", sizes == ["large-v3-turbo"], sizes)
    beam = {s: (lambda c: c[c.index("-bs") + 1])(real_command(s, "en")) for s in ("large-v3-turbo", "large-v3", "small")}
    check("the lighter model listens at beam 1, the others at 5", beam == {"large-v3-turbo": "1", "large-v3": "5", "small": "5"}, beam)
    whispercpp.fetch_later = real_later
    whispercpp._strike("a test")
    whispercpp._strike("a test")
    gpu.choose("titles", "small")
    check("Settings says the card stopped, not that nothing's installed", "stopped" in gpu._routes["titles"]["why"],
          gpu._routes["titles"])
    gpu.forget()
    gpu.whisper_gpu_ok = lambda: True
    check("NVIDIA with its libraries stays with faster-whisper on its GPU", gpu.choose("titles", "small")["engine"] == "whisper"
          and gpu._routes["titles"]["on"] == "gpu")
    gpu.whisper_gpu_ok = lambda: False

    logs = []
    pick = {"engine": "vulkan", "why": ""}

    def fails(*a, **k):
        raise whispercpp.Failed("no driver")
    whispercpp.transcribe = fails
    out = engine.transcribe(AUDIO, "small", "en", logs.append, pick=pick)
    check("the card failing: the CPU does this one, and it says so", out[0]["word"] == "cpu"
          and any("runs on the CPU" in m for m in logs), logs)
    whispercpp.transcribe = lambda *a, **k: ran.append("card") or [{"start": 2.0, "end": 2.5, "word": "card"}]

    # ------------------------------------------------------------ a caption the speech detector mostly missed
    def many(n, word):
        return [{"start": 2.0, "end": 2.5, "word": word}] * n

    def heard(cpu, card):
        whisper._transcribe = lambda *a, **k: ran.append("cpu") or many(cpu, "cpu")
        whispercpp.transcribe = lambda *a, **k: ran.append("card") or many(card, "card")
    caption = gpu.choose("captions", "large-v3")
    heard(6, 26)                                 # 30 s of sound: 2 a second would be 60 words
    ran.clear()
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        out = engine.transcribe(AUDIO, "large-v3", "en", print, pick=caption)
    check("few words on the CPU, many on the card: the card's", ran == ["cpu", "card"] and out[0]["word"] == "card", ran)
    check("and the log says so", "only 6 words" in said.getvalue() and "26" in said.getvalue(), said.getvalue())
    heard(30, 31)
    ran.clear()
    out = engine.transcribe(AUDIO, "large-v3", "en", print, pick=caption)
    check("a quiet clip the card heard no better keeps the CPU's words", ran == ["cpu", "card"] and out[0]["word"] == "cpu", ran)
    heard(60, 90)
    ran.clear()
    out = engine.transcribe(AUDIO, "large-v3", "en", print, pick=caption)
    check("a caption with plenty of words stays on the CPU", ran == ["cpu"] and out[0]["word"] == "cpu", ran)
    heard(0, 20)
    ran.clear()
    out = engine.transcribe(AUDIO, "large-v3", "en", print, pick=caption)
    check("no words at all on the CPU: the card's", out[0]["word"] == "card", out)
    heard(2, 20)
    ran.clear()
    engine.transcribe(np.zeros(16000 * 10, dtype=np.float32), "large-v3", "en", print, pick=caption)
    check("a short stretch isn't heard again", ran == ["cpu"], ran)
    ran.clear()
    engine.transcribe(AUDIO, "large-v3", "en", print, pick={"engine": "whisper", "why": "", "task": "titles"})
    check("a title on the CPU isn't either: the card is busy", ran == ["cpu"], ran)
    gpu.set_mode("cpu")
    ran.clear()
    engine.transcribe(AUDIO, "large-v3", "en", print, pick=caption)
    check("you choosing the CPU wins", ran == ["cpu"], ran)
    gpu.set_mode("auto")
    whispercpp.has_model = lambda s: False
    ran.clear()
    out = engine.transcribe(AUDIO, "large-v3", "en", print, pick=caption)
    check("no model on the card: the CPU's words", ran == ["cpu"] and out[0]["word"] == "cpu", ran)
    whispercpp.has_model = lambda s: True
    whispercpp.transcribe = fails
    ran.clear()
    out = engine.transcribe(AUDIO, "large-v3", "en", lambda m: None, pick=caption)
    check("the card failing keeps the CPU's words", out[0]["word"] == "cpu", out)
    whispercpp.transcribe = lambda *a, **k: ran.append("card") or [{"start": 2.0, "end": 2.5, "word": "card"}]
    whisper._transcribe = lambda *a, **k: ran.append("cpu") or [{"start": 2.0, "end": 2.5, "word": "cpu"}]

    # ------------------------------------------------------------ a title's words don't become a caption's
    pr = {"tx_lock": threading.Lock(), "duration": 60.0, "video": "x.mp4"}
    whisper.extract_audio = lambda v, a, n: np.zeros(int(16000 * n), dtype=np.float32)
    listening._vocab = lambda p: ""
    ran.clear()
    words = server.ensure_words(pr, 10, 20, "small", "en", task="titles")
    check("a title is heard on the card", ran == ["card"] and [w["word"] for w in words] == ["card"], (ran, words))
    tx = pr["tx"]["small|en"]
    check("and that stretch is marked rough", tx["rough"] == [(10, 20)], tx)
    ran.clear()
    server.ensure_words(pr, 10, 20, "small", "en", task="titles")
    check("a second look reuses it", ran == [])
    words = server.ensure_words(pr, 10, 20, "small", "en", task="captions")
    check("the caption hears it again on faster-whisper", ran == ["cpu"] and [w["word"] for w in words] == ["cpu"], (ran, words))
    check("and it isn't rough any more", tx["rough"] == [], tx)
    ran.clear()
    server.ensure_words(pr, 10, 20, "small", "en", task="captions")
    check("the next render reuses those words", ran == [])
    server.ensure_words(pr, 0, 30, "small", "en", task="titles")
    ran.clear()
    server.ensure_words(pr, 0, 30, "small", "en", task="captions")
    check("only the rough parts are heard again", ran == ["cpu", "cpu"] and server._without(tx["covered"], tx["rough"]) == [(0, 30)], (ran, tx))
    check("rough stretches split around what's cut out", server._without([(0, 10), (20, 30)], [(5, 25)]) == [(0, 5), (25, 30)])

    # 6.19.0: with captions put on the card, they reuse the card's words, but not the lighter model's
    gpu.set_mode("gpu")
    sizes = []
    whispercpp.transcribe = lambda audio, size, *a, **k: sizes.append(size) or [{"start": 2.0, "end": 2.5, "word": size}]
    pr = {"tx_lock": threading.Lock(), "duration": 60.0, "video": "x.mp4"}
    server.ensure_words(pr, 10, 20, "large-v3", "en", task="titles")
    tx = pr["tx"]["large-v3|en"]
    check("a title's words from the lighter model are marked", sizes == ["large-v3-turbo"] and tx["light"] == [(10, 20)], (sizes, tx))
    server.ensure_words(pr, 10, 20, "large-v3", "en", task="titles")
    check("another title reuses them", len(sizes) == 1, sizes)
    words = server.ensure_words(pr, 10, 20, "large-v3", "en", task="captions")
    check("a caption on the card hears it again with yours", sizes[1:] == ["large-v3"] and [w["word"] for w in words] == ["large-v3"]
          and tx["light"] == [], (sizes, words, tx))
    server.ensure_words(pr, 10, 20, "large-v3", "en", task="captions")
    check("once", len(sizes) == 2, sizes)
    server.ensure_words(pr, 30, 40, "large-v3", "en", task="titles")
    with tempfile.TemporaryDirectory() as folder:
        real_file, real_sig = listening._tx_file, listening._video_sig
        listening._tx_file, listening._video_sig = lambda p: os.path.join(folder, "words.json"), lambda p: "x"
        listening._save_transcripts(pr)
        back = {}
        listening._load_transcripts(back)
        listening._tx_file, listening._video_sig = real_file, real_sig
    check("the mark is saved with the words", back["tx"]["large-v3|en"]["light"] == [(30, 40)], back)
    gpu.set_mode("auto")
    whispercpp.transcribe = lambda *a, **k: ran.append("card") or [{"start": 2.0, "end": 2.5, "word": "card"}]

    # ------------------------------------------------------------ captions don't wait for titles
    hold, on_it = threading.Event(), threading.Event()

    def slow_card(*a, **k):
        on_it.set()
        hold.wait(10)
        return [{"start": 2.0, "end": 2.5, "word": "card"}]
    whispercpp.transcribe = slow_card
    pr = {"tx_lock": threading.Lock(), "duration": 200.0, "video": "x.mp4"}
    title = threading.Thread(target=server.ensure_words, args=(pr, 100, 120, "small", "en"), kwargs={"task": "titles"}, daemon=True)
    title.start()
    on_it.wait(5)
    t0 = time.time()
    other = server.ensure_words(pr, 10, 20, "small", "en", task="captions")
    check("a caption doesn't wait for a title being heard", on_it.is_set() and not hold.is_set() and time.time() - t0 < limit(5)
          and [w["word"] for w in other] == ["cpu"], other)
    same = server.ensure_words(pr, 100, 120, "small", "en", task="captions")
    check("not even on the same stretch", [w["word"] for w in same] == ["cpu"], same)
    hold.set()
    title.join(5)
    tx = pr["tx"]["small|en"]
    check("a title heard meanwhile doesn't replace the caption's words", [w["word"] for w in tx["words"] if w["start"] >= 100] == ["cpu"]
          and not tx.get("rough"), tx)
    hold.clear()
    on_it.clear()
    ran.clear()
    title = threading.Thread(target=server.ensure_words, args=(pr, 130, 150, "small", "en"), kwargs={"task": "titles"}, daemon=True)
    title.start()
    on_it.wait(5)
    server.ensure_words(pr, 140, 150, "small", "en", task="captions")
    hold.set()
    title.join(5)
    check("and only the part a caption took stays exact", tx["rough"] == [(130, 140)] and (130, 150) in tx["covered"], tx)
    whispercpp.transcribe = lambda *a, **k: ran.append("card") or [{"start": 2.0, "end": 2.5, "word": "card"}]
finally:
    gpu.whisper_gpu_ok, whispercpp.installed, whispercpp.has_model, gpu.card, gpu.cpu_load, gpu.gpu_load, gpu.game_up = real
    whispercpp.transcribe, whisper._transcribe = real_cpp, real_cpu

# ---------------------------------------------------------------- the download
FILES = {"/whisper-cli.exe": b"program", "/vad/" + whispercpp.VAD[0]: b"vad", "/m/" + whispercpp.MODELS["small"][0]: b"model" * 40}
BAD = {"on": False}


class Files(BaseHTTPRequestHandler):
    def do_GET(self):
        body = FILES.get(self.path)
        if body is None:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(b"damaged" if BAD["on"] and self.path.endswith(".exe") else body)

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), Files)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"
keep = (whispercpp.RELEASE, whispercpp.VAD_AT, whispercpp.MODELS_AT, whispercpp.BIN_SHA256, whispercpp.VAD, dict(whispercpp.MODELS))
sha = lambda b: hashlib.sha256(b).hexdigest()     # noqa: E731
whispercpp.RELEASE, whispercpp.VAD_AT, whispercpp.MODELS_AT = base, base + "/vad", base + "/m"
whispercpp.BIN_SHA256 = sha(b"program")
whispercpp.VAD = (whispercpp.VAD[0], sha(b"vad"))
whispercpp.MODELS["small"] = (whispercpp.MODELS["small"][0], 1, sha(b"model" * 40))
real_tr = whispercpp.transcribe
try:
    BAD["on"] = True
    try:
        whispercpp.install()
        check("a damaged download is refused", False)
    except RuntimeError as e:
        check("a damaged download is refused", "checksum" in str(e) and not whispercpp.exe().exists(), str(e))
    check("and leaves no part file", not [n for n in os.listdir(whispercpp.folder()) if n.endswith(".part")])
    BAD["on"] = False
    dry = []
    whispercpp.transcribe = lambda a, s, lang, log: dry.append(s) or []
    steps = []
    whispercpp.install(progress=steps.append)
    if sys.platform == "win32":
        check("the program, the detector and the first model arrive", whispercpp.installed() and whispercpp.has_model("small"))
    check("each with progress to the end", steps[-1] == 1.0 and all(a <= b for a, b in zip(steps, steps[1:])), steps)
    check("and a dry run proves it works", dry == ["small"])
    whispercpp.transcribe = real_tr
    logs = []
    whispercpp.MODELS["tiny"] = (whispercpp.MODELS["tiny"][0], 1, sha(b"tiny"))
    FILES["/m/" + whispercpp.MODELS["tiny"][0]] = b"tiny"
    whispercpp.fetch_later("tiny", logs.append)
    whispercpp.fetch_later("tiny", logs.append)       # asked twice while it's on its way: one download
    for _ in range(100):
        if whispercpp.has_model("tiny"):
            break
        time.sleep(0.05)
    check("a bigger model comes in the background", whispercpp.has_model("tiny"))
    time.sleep(0.1)
    check("once, and it says so", sum("Getting Whisper" in m for m in logs) == 1, logs)
    whispercpp.remove()
    check("it can all be removed", not whispercpp.folder().exists() and not whispercpp.installed())
finally:
    whispercpp.transcribe = real_tr
    whispercpp.RELEASE, whispercpp.VAD_AT, whispercpp.MODELS_AT, whispercpp.BIN_SHA256, whispercpp.VAD = keep[:5]
    whispercpp.MODELS.clear()
    whispercpp.MODELS.update(keep[5])
    srv.shutdown()

check("every download is pinned to a checksum", all(re.fullmatch(r"[0-9a-f]{64}", m[2]) for m in whispercpp.MODELS.values())
      and re.fullmatch(r"[0-9a-f]{64}", whispercpp.VAD[1]) and re.fullmatch(r"[0-9a-f]{64}", whispercpp.BIN_SHA256), whispercpp.BIN_SHA256)
st = gpu.status()
check("Settings gets what it needs", all(k in st for k in ("card", "vendor", "vulkan", "can_download", "mode", "routes", "cpu_load", "gpu_load")), st)
json.dumps(st)

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
