"""
The score report scripts/readme_shots.py prints before it takes pictures (scripts/shot_scores.py, 5.36.1).

  python tests/test_shot_scores.py
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import shot_scores as S  # noqa: E402

fails = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""))
    if not ok:
        fails.append(name)


# ---------------------------------------------------------------- the colours match Review's
model = open(os.path.join(HERE, "..", "web", "src", "features", "review", "model.ts"), encoding="utf-8").read()
qclass = re.search(r"export const qClass = .*", model)
bands = tuple(int(n) for n in re.findall(r"q >= (\d+)", qclass.group(0))) if qclass else ()
check("the bands are qClass's in Review", bands == tuple(low for low, _ in S.COLOURS), f"{bands} vs {S.COLOURS}")

check("80 is green", S.colour(80) == "green")
check("79.6 is yellow", S.colour(79.6) == "yellow")
check("70 is yellow", S.colour(70) == "yellow")
check("50 is grey", S.colour(50) == "grey")
check("49.9 is red", S.colour(49.9) == "red")
check("0 is red", S.colour(0) == "red")

# ---------------------------------------------------------------- the report
clips = [{"quality": 55, "title": "mid"}, {"quality": 91, "title": "best"}, {"quality": None, "title": None},
         {"quality": 72, "title": "good"}]
lines = S.report(clips, 83.4)
check("one line per clip and a total", len(lines) == 5, lines)
check("best first", lines[0].split()[-1] == "best" and lines[1].split()[-1] == "good", lines[:2])
check("a clip without a score or title is red and last", lines[3].split() == ["0", "red"], lines[3])
check("the total counts each colour and the time",
      lines[-1] == "4 clips in 83 s: 1 green, 1 yellow, 1 grey, 1 red", lines[-1])
check("no clips", S.report([], 0) == ["0 clips in 0 s: 0 green, 0 yellow, 0 grey, 0 red"])

print("\n" + ("PASSED" if not fails else f"FAILED: {fails}"))
sys.exit(1 if fails else 0)
