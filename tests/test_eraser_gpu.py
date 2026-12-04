"""
The song eraser on the graphics card (5.7.5, songerase._place): DirectML (NVIDIA, AMD and Intel alike) used when this copy
has it, the card gives real numbers and beats the processor; the choice kept for the card; Settings › Performance's
choice followed (Automatic, the graphics card, the CPU); a busy card left alone; and a card that fails partway handing
over to the processor. ONNX Runtime and the card are stood in for (no graphics card in CI).

  python tests/test_eraser_gpu.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_dml_")
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import numpy as np  # noqa: E402

import gpu  # noqa: E402
import songerase  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


class FakeSession:
    made: list = []

    def __init__(self, path, so, providers):
        self.on = "gpu" if any((p[0] if isinstance(p, tuple) else p) == "DmlExecutionProvider" for p in providers) else "cpu"
        self.device = next((p[1]["device_id"] for p in providers if isinstance(p, tuple)), None)
        FakeSession.made.append((self.on, self.device))
        self.runs = 0

    def run(self, _, feed):
        self.runs += 1
        x = feed["mix_spec"]
        if self.on == "gpu" and CARD["broken"]:
            return [np.full((1, 6) + x.shape[2:], np.nan, dtype=np.float32)]
        if self.on == "gpu" and CARD["dies_after"] and self.runs > CARD["dies_after"]:
            raise RuntimeError("DXGI_ERROR_DEVICE_REMOVED")
        if self.on == "gpu":
            fake_clock[0] += CARD["block"]
        return [np.ones((1, 6) + x.shape[2:], dtype=np.float32)]


CARD = {"broken": False, "block": 3.0, "dies_after": 0}
fake_clock = [0.0]
ort = types.SimpleNamespace(
    get_available_providers=lambda: PROVIDERS[0], InferenceSession=FakeSession,
    SessionOptions=lambda: types.SimpleNamespace(add_session_config_entry=lambda *a: None),
    ExecutionMode=types.SimpleNamespace(ORT_SEQUENTIAL=0))
PROVIDERS = [["DmlExecutionProvider", "CPUExecutionProvider"]]
sys.modules["onnxruntime"] = ort
import time as _time  # noqa: E402
real_pc = _time.perf_counter
_time.perf_counter = lambda: fake_clock[0]
gpu.card = lambda: {"name": "AMD Radeon RX 7800 XT", "vendor": "amd", "vram_mb": 16384}
gpu.cards = lambda: [gpu.card()]
gpu.gpu_load = lambda wait=True: LOAD[0]
LOAD = [5.0]
MODE = ["auto"]
gpu.mode = lambda: MODE[0]
songerase.model_path = lambda: "model.onnx"
songerase._cpu_block_seconds = lambda: 44.0


def place():
    songerase.release()
    songerase.session_impl[0] = None
    FakeSession.made.clear()
    return songerase._load()


try:
    m = place()
    check("an AMD card with DirectML, quicker than the processor: the song eraser runs on it", m.where == "gpu", (m.where, FakeSession.made))
    check("and says how much quicker", "3.0 s a block on the graphics card, against 44 s" in songerase.status()["why"], songerase.status())
    check("the choice is kept for this card", songerase._remembered().get("device") == "gpu")
    m = place()
    check("next time it's used without timing the card again", m.where == "gpu" and len(FakeSession.made) == 1, FakeSession.made)
    check("the export's estimate uses the card's speed", songerase.expected_block_seconds() == 3.0, songerase.expected_block_seconds())

    os.remove(songerase._device_file())
    CARD["block"] = 60.0
    m = place()
    check("a card slower than the processor: the processor", m.where == "cpu" and "processor is quicker" in songerase.status()["why"],
          songerase.status())
    m = place()
    check("and that's kept: the card isn't timed again", m.where == "cpu" and FakeSession.made == [("cpu", None)], FakeSession.made)
    MODE[0] = "gpu"
    m = place()
    check("unless you chose the graphics card in Settings", m.where == "gpu", m.where)
    MODE[0] = "cpu"
    m = place()
    check("you chose the CPU: the processor, the card not touched", m.where == "cpu" and FakeSession.made == [("cpu", None)], FakeSession.made)
    MODE[0] = "auto"

    os.remove(songerase._device_file())
    CARD.update(block=3.0, broken=True)
    m = place()
    check("a card that gives numbers that aren't numbers isn't used", m.where == "cpu" and "couldn't run it" in songerase.status()["why"],
          songerase.status())
    CARD["broken"] = False
    os.remove(songerase._device_file())

    LOAD[0] = 97.0
    m = place()
    check("a game has the card busy: the processor, this time", m.where == "cpu" and "busy" in songerase.status()["why"], songerase.status())
    LOAD[0] = 5.0

    # 5.8.4 (issue 139): on the processor, every core, and the threads don't spin between the model's steps. On a busy
    # 5600X a block took 116 s spinning against 55 s not, and the processor is used just when the PC is busy.
    seen: dict = {}

    class _Opts(types.SimpleNamespace):
        def add_session_config_entry(self, k, v):
            seen[k] = v
    rec = types.SimpleNamespace(SessionOptions=lambda: _Opts(), InferenceSession=lambda p, so, providers: so)
    so = songerase._cpu_session(rec, "model.onnx")
    check("on the processor the threads wait asleep, not spinning",
          seen.get("session.intra_op.allow_spinning") == "0" and seen.get("session.inter_op.allow_spinning") == "0", seen)
    check("and every core is used", so.intra_op_num_threads == (os.cpu_count() or 2), so.intra_op_num_threads)

    PROVIDERS[0] = ["CPUExecutionProvider"]
    m = place()
    check("a copy without DirectML: the processor, and says why", m.where == "cpu" and "can't use the graphics card" in songerase.status()["why"])
    PROVIDERS[0] = ["DmlExecutionProvider", "CPUExecutionProvider"]

    CARD["dies_after"] = 3          # two runs to time it, then one real block, then the driver resets
    m = place()
    x = np.zeros((1, 2, 1025, 1034), dtype=np.float32)
    out1 = m.run(x)
    out2 = m.run(x)
    check("a card that stops partway: the block is done on the processor, and the export goes on",
          m.where == "cpu" and out1.shape == out2.shape and np.isfinite(out2).all(), m.where)
    check("and it says so", "goes on on the processor" in songerase.status()["note"], songerase.status())
    check("and the processor is used for now on this card", songerase._remembered().get("device") == "cpu")
    # 5.7.6: a run that never comes back (a wedged driver) is given up on, never waited for for good
    import threading as _th  # noqa: E402
    import time as _tm  # noqa: E402

    class Wedged:
        def __init__(self, on):
            self.on = on

        def run(self, _, feed):
            _tm.sleep(30)
            return [np.ones((1, 6) + feed["mix_spec"].shape[2:], dtype=np.float32)]
    songerase.RUN_MIN, held_times = 1.0, songerase.RUN_TIMES
    songerase.RUN_TIMES = 0.0
    _time.perf_counter = real_pc
    try:
        cpu_calls = []
        m = songerase._Model(Wedged("gpu"), "gpu", lambda: cpu_calls.append(1) or FakeSession("x", None, ["CPUExecutionProvider"]))
        t0 = real_pc()
        out = m.run(np.zeros((1, 2, 1025, 1034), dtype=np.float32))
        check("a block that never comes back on the card is redone on the processor, in seconds",
              m.where == "cpu" and cpu_calls and out.shape[1] == 6 and real_pc() - t0 < 10, (m.where, real_pc() - t0))
        check("and it says the card stopped responding", "stopped responding" in songerase.status()["why"], songerase.status())
        m2 = songerase._Model(Wedged("cpu"))
        t0 = real_pc()
        try:
            m2.run(np.zeros((1, 2, 1025, 1034), dtype=np.float32))
            hung = False
        except songerase.Hung:
            hung = True
        check("on the processor too: given up on and said, so the export mutes that stretch instead of waiting for good",
              hung and real_pc() - t0 < 10, real_pc() - t0)
    finally:
        songerase.RUN_MIN, songerase.RUN_TIMES = 180.0, held_times
        _time.perf_counter = lambda: fake_clock[0]
    _ = _th

    # setting the model up on a card that wedges: the card isn't used, the processor is
    real_now = songerase._gpu_session_now
    songerase._gpu_session_now = lambda ort_, p_, d_: _tm.sleep(30)
    songerase.PROBE_MAX = 1.0
    try:
        os.remove(songerase._device_file()) if os.path.exists(songerase._device_file()) else None
        _time.perf_counter = real_pc
        t0 = real_pc()
        m = place()
        check("a card that wedges while the model is set up on it: the processor, in seconds",
              m.where == "cpu" and real_pc() - t0 < 10, (m.where, real_pc() - t0))
    finally:
        songerase._gpu_session_now = real_now
        songerase.PROBE_MAX = 90.0
    os.remove(songerase._device_file()) if os.path.exists(songerase._device_file()) else None
    songerase.release()
    check("before the card is tried, the export is told (it can take a minute or two)", songerase.needs_trial())
    MODE[0] = "cpu"
    check("not when you chose the CPU", not songerase.needs_trial())
    MODE[0] = "auto"
    st = gpu.song_eraser_status()
    check("Settings says where it runs and why", st["can_gpu"] and st["where"] == "cpu" and st["why"], st)

    # ---- 5.23.1: a card that failed once isn't left for good (an export went from 5 min to 1 h 9 min on the processor)
    import json  # noqa: E402
    import threading  # noqa: E402
    import time as _wall  # noqa: E402
    dev = songerase._device_file()

    def write(d):
        with open(dev, "w", encoding="utf-8") as f:
            json.dump(d, f)

    def fresh_start(ago=0.0):
        songerase._STARTED = _wall.time() - ago
    _status_reset = lambda: songerase._status.update(where="", why="", note="", shared="")  # noqa: E731
    os.remove(dev) if os.path.exists(dev) else None
    CARD.update(block=3.0, dies_after=0, broken=False)
    _time.perf_counter = lambda: fake_clock[0]
    fresh_start(3600)
    m = place()
    check("retry: the card is timed and used", m.where == "gpu" and songerase._remembered().get("block") == 3.0, songerase._remembered())
    m.sess.runs = 99
    CARD["dies_after"] = 1
    m.run(np.zeros((1, 2, 1025, 1034), dtype=np.float32))
    CARD["dies_after"] = 0
    rec = songerase._remembered()
    check("a failure is remembered with when, how many in a row, and the card's speed",
          rec.get("device") == "cpu" and rec.get("fails") == 1 and rec.get("at") and rec.get("gpu", {}).get("block") == 3.0, rec)
    m = place()
    check("in the same run of Clip Radar, the next export stays on the processor", m.where == "cpu", m.where)
    check("and says it's on the processor because it failed there", "failed" in songerase.status()["why"], songerase.status())
    note = songerase.slow_note(600)
    check("the export says how long the processor takes against the card, for this much song",
          "about 44 min" in note and "about 3 min" in note and "restarts" in note, note)
    check("the export's estimate goes by the processor once it's placed there", songerase.expected_block_seconds() is None,
          songerase.expected_block_seconds())
    st = gpu.song_eraser_status()
    check("Settings says how much slower and when the card is tried again",
          st["where"] == "cpu" and "15 times as long" in st["slow"] and "tried again" in st["slow"], st)

    fresh_start(-1)             # Clip Radar restarted after the failure
    _status_reset()
    songerase.release()
    check("after a restart, Settings says the card is tried again on the next export", songerase.planned()["where"] == "gpu",
          songerase.planned())
    check("without timing it again first (its speed is known)", not songerase.needs_trial())
    m = place()
    check("the next export is on the card again, without timing it", m.where == "gpu" and FakeSession.made == [("gpu", 0)],
          FakeSession.made)
    check("and says it's a second try", "tried again" in songerase.status()["why"], songerase.status())
    check("the failures in a row are kept until an export finishes on the card", songerase._remembered().get("fails") == 1,
          songerase._remembered())
    m.run(np.zeros((1, 2, 1025, 1034), dtype=np.float32))
    songerase.release()
    check("an export finished on the card forgives the failure", not songerase._remembered().get("fails"), songerase._remembered())

    fresh_start(3 * 86400)      # the same run of Clip Radar, a day and more after the failure
    write({"device": "cpu", "why": "failed on the graphics card", "failed": True, "fails": 1, "at": _wall.time() - 25 * 3600,
           "card": gpu.card()["name"], "gpu": {"id": 0, "block": 3.0, "cpu_block": 44.0}})
    m = place()
    check("24 hours after a failure the card is tried again, restart or not", m.where == "gpu", m.where)
    write({"device": "cpu", "why": "failed on the graphics card", "failed": True, "fails": 1, "at": _wall.time() - 3600,
           "card": gpu.card()["name"], "gpu": {"id": 0, "block": 3.0}})
    m = place()
    check("an hour after, in the same run, it isn't", m.where == "cpu", m.where)

    fresh_start(-1)
    write({"device": "cpu", "why": "failed on the graphics card", "failed": True, "fails": 3, "at": _wall.time() - 3600,
           "card": gpu.card()["name"], "gpu": {"id": 0, "block": 3.0}})
    m = place()
    check("after 3 failures in a row the processor keeps it, restart or not", m.where == "cpu", m.where)
    check("and the export says when the card is tried again", "3 times in a row" in songerase.slow_note(60), songerase.slow_note(60))
    write({"device": "cpu", "why": "failed on the graphics card", "failed": True, "fails": 3, "at": _wall.time() - 8 * 86400,
           "card": gpu.card()["name"], "gpu": {"id": 0, "block": 3.0}})
    m = place()
    check("and after a week it gets another try", m.where == "gpu", m.where)
    m.sess.runs = 99
    CARD["dies_after"] = 1
    m.run(np.zeros((1, 2, 1025, 1034), dtype=np.float32))
    CARD["dies_after"] = 0
    check("failing that try counts a 4th in a row", songerase._remembered().get("fails") == 4, songerase._remembered())

    # what the owner's PC has: a record from before 5.23.1, with no time on it
    write({"device": "cpu", "why": "failed on the graphics card", "card": gpu.card()["name"]})
    fresh_start(3600)
    songerase.release()
    _status_reset()
    check("a failure remembered before 5.23.1 is tried again, timed first (its speed wasn't kept)", songerase.needs_trial())
    m = place()
    check("and the card is used again", m.where == "gpu" and ("gpu", 0) in FakeSession.made, (m.where, FakeSession.made))
    write({"device": "cpu", "why": "the processor is quicker on this PC (44 s a block against 60 s)", "card": gpu.card()["name"]})
    m = place()
    check("a card measured slower than the processor stays measured slower (no failure to forgive)", m.where == "cpu", m.where)

    # the card busy: a game sends it to the processor; Clip Radar's own Whisper on the card doesn't
    os.remove(dev)
    write({"device": "gpu", "id": 0, "block": 3.0, "cpu_block": 44.0, "card": gpu.card()["name"]})
    asked = []
    gpu.gpu_load = lambda wait=True: asked.append(wait) or LOAD[0]
    LOAD[0] = 97.0
    m = place()
    check("a fresh reading of the card's load, not the last one taken however old", asked and all(asked), asked)
    check("busy with a game: the processor this time", m.where == "cpu" and "busy" in songerase.status()["why"], songerase.status())
    note = songerase.slow_note(600)
    check("and the export says why, how long, and what the card would take", "busy" in note and "44 min" in note and "3 min" in note, note)
    fake_wc = types.SimpleNamespace(_lock=threading.Lock())
    sys.modules["whispercpp"] = fake_wc
    try:
        with fake_wc._lock:     # Suggest segments' Whisper is on the card
            check("Clip Radar's own Whisper on the card is seen", gpu.own_card_work() != "")
            m = place()
        check("the card busy with Clip Radar's own Whisper: shared, not left for the processor",
              m.where == "gpu" and songerase.status()["shared"], (m.where, songerase.status()))
        check("and that export isn't warned about a slow run", songerase.slow_note(600) == "", songerase.slow_note(600))
        check("nothing of ours on the card when Whisper isn't running", gpu.own_card_work() == "")
    finally:
        sys.modules.pop("whispercpp", None)
    fake_wh = types.SimpleNamespace(_whisper_busy=[1], whisper_device=lambda: "cuda")
    sys.modules["whisper"] = fake_wh
    try:
        check("faster-whisper on an NVIDIA card counts as ours too", gpu.own_card_work() != "")
        fake_wh.whisper_device = lambda: "cpu"
        check("not when it runs on the processor", gpu.own_card_work() == "")
    finally:
        sys.modules.pop("whisper", None)
    LOAD[0] = 5.0
    gpu.gpu_load = lambda wait=True: LOAD[0]
    m = place()
    check("a note from an earlier export's failure isn't repeated on the next one", songerase.status()["note"] == "", songerase.status())
finally:
    _time.perf_counter = real_pc
    songerase.release()

print(f"\n{len(failures)} failed" if failures else "\nall passed")
sys.exit(1 if failures else 0)
