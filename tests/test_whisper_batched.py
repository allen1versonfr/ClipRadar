"""
Batched hearing of long stretches (6.44.0, whisper._hear):

  - a stretch of BATCH_FROM seconds or more is heard by faster-whisper's BatchedInferencePipeline, with sentence-long
    segments (without_timestamps=False) and the same options as before (prompt, pauses, no carried-over text)
  - the card hears 8 pieces at once, the CPU 4, and the CPU only with BATCH_FREE_GB of memory free
  - a clip's caption (shorter), an unknown device or an older faster-whisper is heard the old way
  - the checks for made-up text still drop a single sentence, not the whole stretch
  - letting the model go lets its pipeline go too

  python tests/test_whisper_batched.py
"""

from __future__ import annotations

import os
import sys
import types
from unittest import mock

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import engine  # noqa: E402,F401
import whisper  # noqa: E402

W = types.SimpleNamespace


def seg(start, end, text, words, no_speech=0.0, logprob=-0.2):
    return W(start=start, end=end, text=text, no_speech_prob=no_speech, avg_logprob=logprob,
             words=[W(start=a, end=b, word=w) for a, b, w in words])


SEGS = [seg(0, 2, " hello there", [(0.0, 0.5, " hello"), (0.6, 1.0, " there")]),
        seg(2, 4, " thanks for watching", [(2.0, 2.5, " thanks"), (2.6, 3.0, " for"), (3.1, 3.5, " watching")]),
        seg(4, 6, " big play", [(4.0, 4.4, " big"), (4.5, 5.0, " play")])]


class Model:
    def __init__(self):
        self.calls = []

    def transcribe(self, audio, **kw):
        self.calls.append(kw)
        return iter(SEGS), None


class Pipe:
    made = []

    def __init__(self, model):
        self.model, self.calls = model, []
        Pipe.made.append(self)

    def transcribe(self, audio, **kw):
        self.calls.append(kw)
        return iter(SEGS), None


fw = types.ModuleType("faster_whisper")
fw.BatchedInferencePipeline = Pipe
plenty = W(available=16 * 1024 ** 3)
little = W(available=2 * 1024 ** 3)
psutil = types.ModuleType("psutil")
psutil.virtual_memory = lambda: plenty
long_audio = np.zeros(int(16000 * whisper.BATCH_FROM), dtype=np.float32)
short_audio = np.zeros(16000 * 30, dtype=np.float32)
WANT = ["hello", "there", "big", "play"]

with mock.patch.dict(sys.modules, {"faster_whisper": fw, "psutil": psutil}):
    # a long stretch on the CPU, memory to spare: batched, 4 at once, sentence-long segments, same options
    whisper._batched.clear()
    m = Model()
    words = whisper._hear(m, long_audio, "en", "Kai Cenat", lambda f: None, True, device="cpu")
    assert [w["word"] for w in words] == WANT, words           # the made-up sentence alone is dropped
    assert not m.calls and len(Pipe.made) == 1, (m.calls, Pipe.made)
    kw = Pipe.made[0].calls[0]
    assert kw["batch_size"] == 4 and kw["without_timestamps"] is False, kw
    assert kw["hotwords"] == "Kai Cenat" and "initial_prompt" not in kw and kw["word_timestamps"] and kw["vad_filter"], kw
    assert kw["vad_parameters"] == {"min_silence_duration_ms": 400} and kw["beam_size"] == whisper.SCAN_BEAM, kw
    assert kw["condition_on_previous_text"] is False, kw

    # the same model again: the same pipeline; on the card: 8 at once
    whisper._hear(m, long_audio, "en", "", lambda f: None, False, device="cpu")
    assert len(Pipe.made) == 1
    whisper._hear(m, long_audio, "en", "", lambda f: None, False, device="cuda")
    assert Pipe.made[0].calls[-1]["batch_size"] == 8 and Pipe.made[0].calls[-1]["beam_size"] == 5

    # the old way: a caption-length stretch, an unknown device, a CPU short of free memory
    for audio, device, mem in ((short_audio, "cpu", plenty), (long_audio, "", plenty), (long_audio, "cpu", little)):
        m2, before = Model(), len(Pipe.made)
        with mock.patch.object(psutil, "virtual_memory", lambda mem=mem: mem):
            words = whisper._hear(m2, audio, "en", "", lambda f: None, False, device=device)
        assert len(m2.calls) == 1 and len(Pipe.made) == before, (device, m2.calls)
        assert [w["word"] for w in words] == WANT
    with mock.patch.object(psutil, "virtual_memory", lambda: little):
        assert whisper._batch_size("cuda", whisper.BATCH_FROM) == 8      # the card's memory isn't the PC's

    # an older faster-whisper without the pipeline: the old way
    whisper._batched.clear()
    old = types.ModuleType("faster_whisper")
    with mock.patch.dict(sys.modules, {"faster_whisper": old}):
        m3 = Model()
        whisper._hear(m3, long_audio, "en", "", lambda f: None, False, device="cpu")
        assert len(m3.calls) == 1

    # letting the model go lets its pipeline go
    whisper._batched.clear()
    whisper._hear(Model(), long_audio, "en", "", lambda f: None, False, device="cpu")
    assert whisper._batched
    whisper._whisper_cache["small"] = object()
    with mock.patch.object(whisper, "_whisper_used", [0.0]), mock.patch.object(whisper, "_whisper_busy", [0]):
        assert whisper.release_whisper(0)
    assert not whisper._batched and not whisper._whisper_cache

print("PASSED: long stretches heard in batches (4 on the CPU with memory free, 8 on the card), sentence-long segments, "
      "the old way for captions, unknown devices, low memory and older faster-whisper, pipelines let go with models")
