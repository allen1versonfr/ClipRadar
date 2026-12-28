"""
Loudness in two steps (6.44.0, render.audio_filter):

  - loudnorm's JSON report is read from FFmpeg's log; a silent clip (-inf) or no report means the one-pass way
  - with a measurement, loudnorm gets it and turns the whole clip up or down once (linear=true); without one, the
    filter is what it was before
  - noise reduction and voice clarity still come first, and a level of 0 (peaks only) needs no measurement
  - with FFmpeg here: a clip with a quiet and a loud part lands nearer the target and keeps its loud and quiet
    (loudness range) in two steps, where one pass squeezes it

  python tests/test_loudness.py
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import engine  # noqa: E402
import render  # noqa: E402

REPORT = """[Parsed_loudnorm_0 @ 0x1] \n{\n\t"input_i" : "-29.33",\n\t"input_tp" : "-22.50",\n\t"input_lra" : "10.30",
\t"input_thresh" : "-39.33",\n\t"output_i" : "-14.10",\n\t"output_tp" : "-1.50",\n\t"output_lra" : "6.20",
\t"output_thresh" : "-24.10",\n\t"normalization_type" : "dynamic",\n\t"target_offset" : "0.10"\n}\n"""

m = render.parse_loudness("size=N/A time=00:00:30.00\n" + REPORT)
assert m == {"input_i": -29.33, "input_tp": -22.5, "input_lra": 10.3, "input_thresh": -39.33, "target_offset": 0.1}, m
assert render.parse_loudness(REPORT.replace('"-29.33"', '"-inf"')) is None          # silence
assert render.parse_loudness(REPORT.replace('"-29.33"', '"-80.00"')) is None        # as good as silence
assert render.parse_loudness("Error opening input") is None
assert render.parse_loudness("") is None

o = render.RenderOpts()
assert render.audio_filter(o) == "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000", render.audio_filter(o)
two = render.audio_filter(o, m)
assert two.startswith("loudnorm=I=-14:TP=-1.5:LRA=11:measured_I=-29.33:measured_TP=-22.50:measured_LRA=10.30"
                      ":measured_thresh=-39.33:offset=0.10:linear=true"), two
assert two.endswith(",aresample=48000"), two
o2 = render.RenderOpts(denoise=True, voice=True, gain_db=3)
f = render.audio_filter(o2, m).split(",")
assert f[0].startswith("afftdn") and f[1].startswith("highpass") and f[3].startswith("loudnorm") and "linear=true" in f[3], f
assert f[4] == "volume=3dB" and f[5].startswith("alimiter"), f
peaks = render.RenderOpts(loudness=0)
assert render.audio_filter(peaks, m) == "alimiter=limit=0.89:level=false,aresample=48000"
assert render.measure_loudness(peaks, "nothing.wav", 0, 10) is None                    # nothing to measure for

ff = engine.which("ffmpeg")
if not ff:
    print("[skip] FFmpeg isn't here: the measured comparison didn't run")
else:
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, "in.wav")
        subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=220:d=20,volume=0.05", "-f", "lavfi",
                        "-i", "sine=f=440:d=10,volume=0.6", "-f", "lavfi", "-i", "anoisesrc=d=30:a=0.02",
                        "-filter_complex", "[0][1]concat=n=2:v=0:a=1[s];[s][2]amix=inputs=2:normalize=0[a]",
                        "-map", "[a]", "-ac", "2", "-ar", "48000", src], check=True)
        got = render.measure_loudness(o, src, 0.0, 30.0)
        assert got and -40 < got["input_i"] < -20, got

        def result(af):
            out = os.path.join(td, "out.wav")
            subprocess.run([ff, "-v", "error", "-y", "-i", src, "-af", af, out], check=True)
            e = subprocess.run([ff, "-hide_banner", "-nostats", "-i", out, "-af", "ebur128", "-f", "null", "-"],
                               capture_output=True, text=True).stderr
            return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", e)[-1]), float(re.findall(r"LRA:\s+(-?[\d.]+) LU", e)[-1])

        one_i, one_lra = result(render.audio_filter(o))
        two_i, two_lra = result(render.audio_filter(o, got))
        print(f"  one pass: {one_i} LUFS, range {one_lra} LU; two steps: {two_i} LUFS, range {two_lra} LU "
              f"(source range {got['input_lra']} LU)")
        assert abs(two_i + 14) < abs(one_i + 14), (one_i, two_i)
        assert abs(two_lra - got["input_lra"]) < 1.0 and two_lra > one_lra, (one_lra, two_lra)

print("PASSED: loudness measured and applied in one change, the one-pass way when it can't be measured")
