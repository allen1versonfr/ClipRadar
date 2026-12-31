"""
scripts/eval_live.py only looks: a made-up stream gives the same picks measured and not, and Live is given sound events
no sooner than its own scanner would have them.
  python tests/test_eval_live.py
"""
from __future__ import annotations
import os
import sys
import tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault("CLIPRADAR_DATA", tempfile.mkdtemp(prefix="vc_test_"))
os.environ.setdefault("CLIPRADAR_WORK", tempfile.mkdtemp(prefix="vc_work_"))
sys.path[:0] = [os.path.join(HERE, "..", "scripts"), os.path.join(HERE, "..", "src"), HERE]
import numpy as np  # noqa: E402
import audio_events  # noqa: E402
import eval_live as el  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


# a detector that answers from the sound itself, so no model is needed
def classify(mel):
    steps = mel.shape[2] // 32
    lvl = np.clip(mel[:, :, :steps * 32].reshape(len(mel), -1, steps, 32).mean(axis=(1, 3)) / 2 + 0.5, 0, 1)
    out = np.zeros((len(mel), steps, 527), dtype=np.float32)
    out[:, :, 16] = lvl
    return out


audio_events.classify = classify
rng = np.random.default_rng(7)
SECS, AT = 1500, [200, 330, 350, 620, 900, 1200]
amp = np.full(SECS, 0.01)
for i, t in enumerate(AT):
    amp[t:t + 8] = 0.05 * (1 + i % 3)
wave = (rng.standard_normal(SECS * audio_events.SR).astype(np.float32) * np.repeat(amp, audio_events.SR).astype(np.float32))
fine = (10 * np.log10((wave.reshape(-1, audio_events.SR // 10) ** 2).mean(axis=1))).astype(np.float32)
loud = (10 * np.log10((wave.reshape(SECS, -1) ** 2).mean(axis=1))).astype(np.float32)
chat = [(float(t), "hello there", f"u{t % 9}", "") for t in range(0, SECS, 4)]
chat += [(t + 5 + k * 0.1, "LMAOOO", f"v{k}", "") for i, t in enumerate(AT) for k in range(15 + 20 * (i % 3))]
chat.sort()

whole = el.Listener()
whole.feed(wave, final=True)
heard = lambda: el.Heard(whole.times, whole.ready, whole.vals)  # noqa: E731

real, same = audio_events.Scanner(), True
for t in range(0, SECS, 10):
    real.feed(wave[t * audio_events.SR:(t + 10) * audio_events.SR])
    a, b = real.result(t + 10), heard().result(t + 10)
    same &= all(np.allclose(a[k], b[k], atol=1e-6) for k in a)
check("Live hears what its own scanner would have by then, no sooner", same)

on, off = (el.replay(loud, fine, chat, heard(), measure=m) for m in (True, False))
check("the made-up stream has picks", len(off.found) > 0)
check("same input, same picks, measured or not", on.found == off.found, (len(on.found), len(off.found)))
check("same passes and the same things passed on", (on.passes, on.passed, on.taken, on.auto_peaks) == (off.passes, off.passed, off.taken, off.auto_peaks))
check("every pick was a candidate first", all(int(f["peak"]) in on.cands for f in on.found))
check("not measured, nothing is noted", not off.seen and not off.cands and not off.blocked)
quiet = el.replay(loud, fine, chat, None, measure=False)
check("sound events reach Live's score", not np.allclose(quiet.score, off.score))

short, sooner = el.replay(loud, fine, chat, heard(), tail=0.0), el.replay(loud, fine, chat, heard(), tail=0.0, lead=10.0)
firsts = lambda s: {f["peak"]: f for f in s.found}  # noqa: E731
both = [(f, firsts(short)[p]) for p, f in firsts(on).items() if p in firsts(short)]
check("a Live clip runs 10 s past its reaction", both and any(abs(a["end"] - b["end"] - 10) < 0.02 for a, b in both)
      and all(a["end"] >= b["end"] - 0.02 for a, b in both), [(a["end"], b["end"]) for a, b in both])
check("and is only cut once those seconds are there", all(f["end"] <= f["emitted"] for f in on.found))
was, el.lr.live.analysis.MAX_LEN = el.lr.live.analysis.MAX_LEN, 20.0
tight = el.replay(loud, fine, chat, heard())
el.lr.live.analysis.MAX_LEN = was
check("never longer than the longest you asked for", tight.length_range[1] == 20.0 and tight.found
      and all(f["end"] - f["start"] <= 20.02 for f in tight.found), [f["end"] - f["start"] for f in tight.found])
check("the control starts sooner and ends the same", any(f["start"] < firsts(short)[p]["start"] - 5 and f["end"] == firsts(short)[p]["end"]
      for p, f in firsts(sooner).items() if p in firsts(short)))

moments = [{"start": float(a), "end": float(a + 25)} for a in range(0, SECS - 30, 25)]
left = [m for m in moments if not any(f["start"] < m["end"] and f["end"] > m["start"] for f in on.found)]
rows = [el.reason(m, on, on.found) for m in left]
check("each miss gets one known reason", len(rows) == len(left) > 0 and all(r["why"] in el.WHY for r in rows))
check("under the bar is never called a candidate", not any(r["candidate"] for r in rows if r["why"] in ("below", "no_peak")
      and r["score"] < on.threshold - 1))
over = {"start": on.found[0]["start"] - 20, "end": on.found[0]["start"] + 5}
check("a pick that's there without the payoff is a cut", el.reason(over, on, on.found)["why"] == "cut")

print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(bool(failures))
