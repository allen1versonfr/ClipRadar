"""
Whisper: hearing what's said, for captions and titles (moved from engine.py, hardening phase 4c; no changes).
faster-whisper on the CPU or the graphics card, one transcription at a time, models let go after WHISPER_IDLE
seconds unused; a stretch the card heard too few words in is heard again on the CPU.

  whisper_available()                         faster-whisper is installed
  transcribe(audio, model_size, language, …)  the words heard, with their times
  extract_audio(video, start, length)         16 kHz mono samples of a stretch, for transcribe
  release_whisper(idle)                       let loaded models go (memory)

engine.py re-exports every name here, so engine.transcribe and the rest still work. Code that calls these, and a
test that replaces one (whisper.transcribe = fake), uses this module: a fake put on engine wouldn't reach it. The
helpers (ffmpeg, probe…) stay in engine.py and are imported from it (imported on its own, this module has engine
import it first).
"""

from __future__ import annotations

import os
import re
import subprocess
import procjob  # noqa: E402
import sys
import threading
import time
from contextlib import contextmanager
from typing import Callable, Optional

import numpy as np

if "engine" not in sys.modules:
    # imported before engine: engine imports this module itself once the helpers below are defined, so engine is
    # imported first and this copy steps aside (the import then gives back the copy engine loaded in full)
    del sys.modules[__name__]
    import engine  # noqa: E402,F401
from engine import (  # noqa: E402  engine imports this module after these are defined
    CREATE_NO_WINDOW, Log, Progress, _noop, ffmpeg, probe,
)


_whisper_cache: dict = {}
_whisper_lock = threading.RLock()   # one transcription at a time (titles + renders share the model)
_whisper_used = [0.0]               # when the model last finished a job
_whisper_busy = [0]                 # transcriptions running or waiting for the model
_busy_lock = threading.Lock()
WHISPER_IDLE = 600                  # seconds unused before models are let go (each holds 0.3-3 GB)
WHISPER_KEEP = 2                    # models kept loaded at most
# 5.23.1: what each Whisper is busy with ("the Deep scan to finish hearing 1:20:00 to 1:25:00"), so a job waiting for its
# turn says what it's waiting for. "cpu": faster-whisper (_whisper_lock), "card": whisper.cpp on the card (whispercpp._lock)
_holder: dict = {"cpu": "", "card": ""}
_wanted: dict = {}                  # 5.45.0: jobs other than titles waiting for each Whisper
_caption_waiting: dict = {}          # active clip renders are served before the next background stretch
LOW_FIRST = "the clips' titles"     # who titles say they are (listening.WHO): they let others go first
WAIT_POLL = 0.5                     # seconds between looks while waiting for a turn (Stop works while waiting)


class Unneeded(Exception):
    """5.32.0: the stretch was heard by another job while this one waited for its turn (turn()'s still): not heard again."""


@contextmanager
def turn(lock, slot: str, who: str = "", check: Callable[[], None] = lambda: None,
         waiting: Optional[Callable[[str], None]] = None, still: Optional[Callable[[], bool]] = None):
    """Hold `lock` (one transcription at a time on that Whisper). While someone else has it, check() is called (so Stop
    works while waiting: it used to wait for the other job's whole stretch) and waiting(what they're doing) says so.
    still: asked once the turn is ours, after a wait; False raises Unneeded (5.32.0: Suggest segments and a Deep scan on the
    same video each waited for the other's stretch, then heard it again: every stretch twice, twice as long)."""
    low = who.startswith(LOW_FIRST)
    caption = who.startswith("captions")
    # while a game is in front everything but a render's captions waits: those have a time limit, and their render has
    # begun (captions heard ahead are held in render_queue). No name: a test run from Settings, which someone is watching
    import gamehold
    waited = bool(who) and not caption and gamehold.wait(check, waiting or _noop, "titles" if low else "")
    # 5.45.0: titles are heard clip by clip, and each clip took the next turn: a flagged-words check or Suggest segments
    # pressed on another video waited behind all 40 titles. Titles now let a job that's waiting go first.
    while low and _wanted.get(slot, 0) > 0:
        check()
        time.sleep(WAIT_POLL)
    if not low:
        with _busy_lock:
            _wanted[slot] = _wanted.get(slot, 0) + 1
            if caption:
                _caption_waiting[slot] = _caption_waiting.get(slot, 0) + 1
    try:
        while True:
            check()
            if not caption and _caption_waiting.get(slot, 0) > 0:
                time.sleep(WAIT_POLL)
            elif lock.acquire(timeout=WAIT_POLL):
                if caption or not _caption_waiting.get(slot, 0):
                    break
                lock.release()
            waited = True
            if waiting is not None:
                waiting(_holder.get(slot) or "")
    finally:
        if not low:
            with _busy_lock:
                _wanted[slot] = max(0, _wanted.get(slot, 0) - 1)
                if caption:
                    _caption_waiting[slot] = max(0, _caption_waiting.get(slot, 0) - 1)
    if waited and still is not None:
        try:
            need = still()
        except Exception:       # noqa: BLE001  can't tell: hear it
            need = True
        if not need:
            lock.release()
            raise Unneeded()
    prev = _holder.get(slot, "")
    _holder[slot] = who
    try:
        yield
    finally:
        _holder[slot] = prev
        lock.release()


def busy_with(slot: str = "cpu") -> str:
    """What that Whisper is busy with now ("" when idle or not said)."""
    return _holder.get(slot, "")


def whisper_cpu_threads() -> int:
    """Threads for faster-whisper on the CPU: one per physical core. Its default is 4, so a 6-core Ryzen heard captions
    on two thirds of its cores (efficiency audit 2026-11-08, F1: the CPU caption pass was 79% of render time). A PC with
    8 or more logical processors is taken to have two per core (SMT); hyper-threads don't speed up its int8 matrix work."""
    n = os.cpu_count() or 4
    return max(4, n // 2 if n >= 8 else n)


def release_whisper(idle: float = 0.0) -> bool:
    """Let go of the loaded Whisper model if it hasn't been used for `idle` seconds.
    Returns True when one was released. The next transcription loads it again (a few seconds)."""
    with _whisper_lock:
        if not _whisper_cache or _whisper_busy[0] or time.time() - _whisper_used[0] < idle:
            return False
        _whisper_cache.clear()
        _batched.clear()               # its pipeline holds the model too
    import gc
    gc.collect()
    return True


_release_timer = [None]


def _release_later():
    """One timer at a time: it lets the model go once it's been idle long enough, or checks again."""
    if _release_timer[0] is not None:
        return

    def tick():
        _release_timer[0] = None
        if not release_whisper(WHISPER_IDLE) and _whisper_cache:
            _release_later()
    t = threading.Timer(WHISPER_IDLE / 4, tick)
    t.daemon = True
    _release_timer[0] = t
    t.start()


def whisper_available() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except Exception:
        return False


def _load_whisper(model_size: str, log: Log):
    if model_size in _whisper_cache:
        _whisper_cache[model_size] = _whisper_cache.pop(model_size)     # most recently used last
        return _whisper_cache[model_size]
    while len(_whisper_cache) >= WHISPER_KEEP:
        # Deep Scan and title listening may use two sizes side by side; a third (switching
        # small -> medium in Settings) pushes out the one used longest ago
        _whisper_cache.pop(next(iter(_whisper_cache)))
        _batched.clear()               # a pipeline holds its model: let both go
        import gc
        gc.collect()
    import gpu
    gpu.setup_dll_path()           # GPU support downloaded in Settings › Performance (4.36)
    from faster_whisper import WhisperModel
    silence = np.zeros(16000, dtype=np.float32)
    errors = []
    tries = [("cpu", "int8")]
    if gpu.nvidia_gpu() and time.time() < _card_rest[0]:
        pass                       # the card ran out of memory mid-clip a moment ago: the CPU for now
    elif gpu.nvidia_gpu():
        if gpu.cuda_libs():
            # float16 first; int8_float16 takes about half the graphics memory, for cards float16 doesn't fit on
            # (4.36: before, a card that ran out of memory went straight to the CPU)
            tries[:0] = [("cuda", "float16"), ("cuda", "int8_float16")]
        elif not _whisper_said.get("libs"):
            _whisper_said["libs"] = True
            log(f"Whisper is on the CPU: your {gpu.nvidia_gpu()} needs NVIDIA's CUDA support files to run it. "
                "Settings › Performance › GPU support installs them (about 1.3 GB, once).")
    for device, ctype in tries:
        try:
            log(f"Loading Whisper '{model_size}' on {'GPU' if device == 'cuda' else 'CPU'} "
                f"(the first time downloads the model)...")
            model = WhisperModel(model_size, device=device, compute_type=ctype,
                                 cpu_threads=whisper_cpu_threads() if device == "cpu" else 0)
            # tiny dry run so missing CUDA libraries fail here, not mid-render
            list(model.transcribe(silence, beam_size=1, language="en", without_timestamps=True)[0])
            _whisper_cache[model_size] = model
            _whisper_device[model_size] = device
            return model
        except Exception as e:
            msg = str(e).splitlines()[0][:140] if str(e) else type(e).__name__
            errors.append(f"{device} {ctype}: {msg}")
            if device == "cuda" and ctype == "int8_float16":
                log(f"  The GPU couldn't run Whisper ({msg}); using the CPU.")
    raise RuntimeError("Couldn't load Whisper. " + " | ".join(errors))


_whisper_device: dict = {}         # model size -> "cuda" or "cpu", for the ones loaded
_whisper_said: dict = {}
# The card can run out of memory part-way through a clip (a game, the GPU encoder, titles and Deep scan share it), not
# just while loading. That went to the render as "Your PC ran out of memory" with RAM to spare; now that clip is heard
# again on the CPU, and Whisper stays on the CPU this long before the card gets another try.
CARD_REST = 600
_card_rest = [0.0]
_CARD_ERROR = re.compile(r"cuda|cublas|cudnn|out of memory|device memory", re.I)


def whisper_device() -> str:
    """Where Whisper last ran: "cuda", "cpu", or "" before it has been loaded."""
    for size in reversed(list(_whisper_cache)):
        if size in _whisper_device:
            return _whisper_device[size]
    return next(reversed(list(_whisper_device.values())), "") if _whisper_device else ""


FEW_WORDS = 1.2                    # words a second: a caption's stretch with fewer is heard on the card as well
CARD_GAIN = 1.5                    # and the card's words are used when it heard this many times as many
REHEAR_FROM = 20                   # seconds: a shorter stretch can simply be quiet
_HALLUCINATION = re.compile(r"thank(s| you) (so much )?for watching|please subscribe|like and subscribe|"
                            r"subtitles by|amara\.org|♪|\[music\]|\(music\)", re.I)


def transcribe(audio, model_size: str, language: str, log: Log, prompt: str = "",
               progress: Progress = _noop, pick: Optional[dict] = None, check=_noop, who: str = "",
               waiting: Optional[Callable[[str], None]] = None, still: Optional[Callable[[], bool]] = None) -> list:
    """audio: path or 16 kHz mono float32 numpy array. prompt: names and words to expect (the
    streamer, emotes, your own vocabulary), so Whisper spells them right. progress gets 0-1 as
    the transcript reaches further into the audio. pick: gpu.choose()'s answer for this task;
    without one this is a caption, the task that stays on faster-whisper unless you chose otherwise.
    who: what this is, for a job waiting its turn ("Suggest segments to finish hearing 0:10:00 to 0:15:00"); waiting(what):
    called every half second while another job has Whisper. still: after a wait for the turn, whether this still needs
    hearing (turn(); raises Unneeded when not)."""
    if isinstance(audio, (str, os.PathLike)):
        # decode with the bundled FFmpeg: the packaged app has no PyAV (stubs/av)
        audio = extract_audio(str(audio), 0.0, probe(str(audio))["duration"] or 0.1)
        if audio is None:
            raise RuntimeError("Couldn't read the sound in this file.")
    import gpu
    import whispercpp
    pick = pick or gpu.choose("captions", model_size, log)
    if pick["engine"] == "vulkan":
        try:
            return whispercpp.transcribe(audio, pick.get("card_size") or model_size, language, log, _HALLUCINATION, progress, check,
                                         who, waiting, still=still, exact=pick.get("task") == "captions")
        except whispercpp.Failed as e:
            log(f"Whisper on the graphics card stopped ({str(e)[:140]}); this one runs on the CPU.")
    with _busy_lock:
        _whisper_busy[0] += 1
    try:
        words = _transcribe(audio, model_size, language, log, prompt, progress, fast=pick.get("task") == "scan",
                            check=check, who=who, waiting=waiting, still=still)
    finally:
        with _busy_lock:
            _whisper_used[0] = time.time()
            _whisper_busy[0] -= 1
        _release_later()
    # faster-whisper's speech detector can take talking on a loud street for noise, and Whisper never hears it (measured:
    # 21 words of a 73 s clip against 87 on the card, 23 of a 24 s clip against 60). How much it kept doesn't show this
    # (77% on the second), and a lower threshold lost a different clip and took 200 s. The words themselves do: talking
    # ran at 2 to 3 a second. A clip that really is quiet gets about the same from the card, and stays on the CPU's.
    seconds = len(audio) / 16000
    if (pick.get("task") == "captions" and seconds >= REHEAR_FROM and len(words) / seconds < FEW_WORDS
            and gpu.can_rehear(model_size)):
        try:
            again = whispercpp.transcribe(audio, model_size, language, log, _HALLUCINATION, progress, check, who, waiting,
                                           exact=True)
            if len(again) >= len(words) * CARD_GAIN:
                print(f"  Whisper heard only {len(words)} words in {seconds:.0f} s on the CPU, so these captions use the "
                      f"{len(again)} heard on the graphics card.", flush=True)
                return again
        except whispercpp.Failed as e:
            log(f"Whisper on the graphics card stopped ({str(e)[:140]}); these captions keep what the CPU heard.")
    return words


def _transcribe(audio, model_size: str, language: str, log: Log, prompt: str, progress: Progress = _noop,
                fast: bool = False, check=_noop, who: str = "", waiting=None, still=None) -> list:
    """5.24.0: Cancel stops it within a second. Whisper on the processor heard a whole stretch (5 or 10 minutes of a
    VOD, minutes of work) before anything looked at Cancel. Now the wait for the model looks at Cancel (and says who
    has it, turn()), and the hearing goes on in its own thread: this one stops waiting at once, and that one stops at
    Whisper's next sentence (it holds the model until then, so nothing else uses it meanwhile). What it heard after
    Cancel is thrown away."""
    if check is _noop:
        return _transcribe_locked(audio, model_size, language, log, prompt, progress, fast, check, who, waiting, still)
    return procjob.detach(lambda: _transcribe_locked(audio, model_size, language, log, prompt, progress, fast, check,
                                                     who, waiting, still), check, what="whisper")


def _transcribe_locked(audio, model_size: str, language: str, log: Log, prompt: str, progress: Progress,
                       fast: bool, check, who: str = "", waiting=None, still=None) -> list:
    with turn(_whisper_lock, "cpu", who, check, waiting, still):
        check()
        model = _load_whisper(model_size, log)
        try:
            return _hear(model, audio, language, prompt, progress, fast, check, _whisper_device.get(model_size, ""))
        except Exception as e:
            if _whisper_device.get(model_size) != "cuda" or not _CARD_ERROR.search(str(e)):
                raise
            why = str(e).splitlines()[0][:140] if str(e) else type(e).__name__
            log(f"The graphics card ran out of room for Whisper ({why}); hearing this on the CPU.")
            print(f"  Whisper on the GPU stopped ({why}); this and the next {CARD_REST // 60} minutes on the CPU.", flush=True)
            _card_rest[0] = time.time() + CARD_REST
            _whisper_cache.pop(model_size, None)
            _batched.clear()
            import gc
            gc.collect()
            return _hear(_load_whisper(model_size, log), audio, language, prompt, progress, fast, check,
                         _whisper_device.get(model_size, ""))


SCAN_BEAM = 1          # 5.21.0: Deep scan hears with one guess at a time (about twice as fast); it only looks for gems,
                       # and a gem's caption is heard again the careful way (beam 5) when it's made


# 6.44.0: a long stretch (Deep scan's 5 and 10 minutes, a whole file's captions) is heard in batches: faster-whisper's
# BatchedInferencePipeline cuts it at pauses into pieces of up to 30 s and hears several at once. Its own benchmark
# (13 minutes of audio): 1 m 42 s -> 51 s on the CPU (int8, 8 threads), 59 s -> 16 s on an NVIDIA card. The words come
# the same way: no carried-over text (already off here), the same pauses, the same prompt for every piece. What it
# costs is memory while it runs (that benchmark: 1.5 -> 3.6 GB on the CPU, 2.9 -> 4.5 GB on the card), so the CPU
# hears fewer pieces at once, and a PC short of free memory hears the old way. A clip's caption (under a minute) is one
# or two pieces, which batches don't speed up, so it's heard as before.
BATCH_FROM = 60.0                  # seconds of audio: shorter stretches are heard one piece at a time
BATCH_SIZE = {"cuda": 8, "cpu": 4}  # pieces heard at once
BATCH_FREE_GB = 4.0                # free memory (GB) the CPU needs before it hears in batches
_batched: dict = {}                # id(model) -> its BatchedInferencePipeline


def _batch_size(device: str, seconds: float) -> int:
    """How many pieces to hear at once: 0 for the old way (short audio, an unknown device, little free memory)."""
    size = BATCH_SIZE.get(device, 0)
    if not size or seconds < BATCH_FROM:
        return 0
    if device == "cpu":
        try:
            import psutil
            if psutil.virtual_memory().available < BATCH_FREE_GB * 1024 ** 3:
                return 0
        except Exception:      # noqa: BLE001  no reading: the old way
            return 0
    return size


def _pipeline(model):
    """The model's BatchedInferencePipeline (made once per loaded model), or None with an older faster-whisper."""
    key = id(model)
    if key not in _batched:
        try:
            from faster_whisper import BatchedInferencePipeline
            _batched.clear()               # one pipeline at a time: a model let go takes its pipeline with it
            _batched[key] = (model, BatchedInferencePipeline(model=model))
        except Exception:      # noqa: BLE001
            return None
    return _batched[key][1]


def _hear(model, audio, language: str, prompt: str, progress: Progress, fast: bool = False, check=_noop,
          device: str = "") -> list:
    kw = dict(language=language or None, word_timestamps=True, vad_filter=True, beam_size=SCAN_BEAM if fast else 5,
              vad_parameters={"min_silence_duration_ms": 400}, condition_on_previous_text=False)
    if prompt:
        # 6.45.0: as hotwords, which faster-whisper gives the model for every 30 s window. An initial_prompt is only
        # for the first window when condition_on_previous_text is off (faster-whisper drops it after that), so names
        # and emotes were only spelled right in a stretch's first 30 seconds. The batched pipeline takes hotwords too
        kw["hotwords"] = prompt[:400]
    batch = _batch_size(device, len(audio) / 16000)
    pipe = _pipeline(model) if batch else None
    if pipe is not None:
        # without_timestamps=False: sentence-long segments, as below, so the checks for made-up text drop a sentence,
        # not a whole 30 s piece
        segs, _ = pipe.transcribe(audio, batch_size=batch, without_timestamps=False, **kw)
    else:
        try:
            segs, _ = model.transcribe(audio, **kw)
        except TypeError:                      # an older faster-whisper without some of these options
            kw.pop("condition_on_previous_text", None)
            if kw.pop("hotwords", None):
                kw["initial_prompt"] = prompt[:400]
            segs, _ = model.transcribe(audio, **kw)
    words = []
    total = max(0.1, len(audio) / 16000)
    for seg in segs:
        check()                 # segs is a generator: stopping here stops Whisper at this sentence (5.23.1/5.24.0)
        progress(min(1.0, float(getattr(seg, "end", 0) or 0) / total))
        # Whisper's own check for text made up during silence or music
        if getattr(seg, "no_speech_prob", 0) > 0.6 and getattr(seg, "avg_logprob", 0) < -1.0:
            continue
        if _HALLUCINATION.search(getattr(seg, "text", "") or ""):
            continue
        for w in seg.words or []:
            txt = w.word.strip()
            if txt:
                words.append({"start": float(w.start), "end": float(w.end), "word": txt})
    return words


def extract_audio(video: str, start: float, length: float) -> Optional[np.ndarray]:
    """16 kHz mono float32 samples of a stretch of the video's audio (None if unreadable). 6.31.0: tried twice, since a
    busy drive or a PC short of memory for a moment stopped a clip for good, and why it failed is in the log."""
    why = ""
    for n in range(2):
        if n:
            time.sleep(1.0)
        # a damaged file or a stuck network drive mustn't hold Deep Scan or a render forever
        limit = max(60.0, length * 2) * (n + 1)
        try:
            p = procjob.run([ffmpeg(), "-v", "error", "-nostdin", "-ss", f"{max(0.0, start):.3f}",
                             "-t", f"{max(0.1, length):.3f}", "-i", video, "-map", "0:a:0", "-vn", "-ac", "1",
                             "-ar", "16000", "-f", "f32le", "-"], capture_output=True,
                            stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW, timeout=limit)
        except subprocess.TimeoutExpired:
            why = f"nothing after {limit:.0f} s"
        except OSError as e:
            why = str(e)
        else:
            samples = p.stdout[:len(p.stdout) // 4 * 4]
            # FFmpeg can end with an error once everything asked for is out (a damaged packet at the very end)
            if p.returncode == 0 or len(samples) >= 0.98 * max(0.1, length) * 16000 * 4:
                return np.frombuffer(samples, dtype=np.float32).copy()
            said = p.stderr if isinstance(p.stderr, str) else (p.stderr or b"").decode("utf-8", "replace")
            why = f"FFmpeg ended with {p.returncode}: {' '.join(said.split())[-200:]}"
        if not os.path.isfile(video):
            break                               # gone: a second try can't help
    print(f"  The sound from {start:.0f} s for {length:.0f} s couldn't be read ({why})", flush=True)
    return None
