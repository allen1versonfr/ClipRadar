"""
A warning when a live recording goes wrong (6.28.0, recwatch.py): stalled, back again, stopped by an error, the disk filling up;
each told once, by the ways that are on, and nothing said when nothing is wrong.

  python tests/test_recwatch.py
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
TMP = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_DATA"] = os.path.join(TMP, "data")
os.environ["CLIPRADAR_WORK"] = os.path.join(TMP, "work")
os.makedirs(os.environ["CLIPRADAR_DATA"])
os.makedirs(os.environ["CLIPRADAR_WORK"])
sys.path.insert(0, os.path.join(HERE, "..", "src"))
import discordhook  # noqa: E402
import live  # noqa: E402
import notify  # noqa: E402
import recwatch  # noqa: E402
import targets  # noqa: E402

fails = 0


def check(name, ok, got=""):
    global fails
    fails += not ok
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {got}" if not ok else ""))


clock = [1000.0]
recwatch._now = lambda: clock[0]
told: list = []
notify.desktop = lambda title, body, *a, **k: told.append((title, body)) or True
free = [900e9]
recwatch.shutil = SimpleNamespace(disk_usage=lambda p: SimpleNamespace(free=free[0]))


class Sess:
    ENDED, VOD_RESERVE = live.LiveSession.ENDED, live.LiveSession.VOD_RESERVE

    def __init__(self, **k):
        self.id, self.channel, self.title, self.source, self.status, self.error = "s1", "streamer", "", "https://twitch.tv/streamer", "recording", ""
        self.replay, self.segments, self._media, self.ads_skipped, self.recorded = False, [1], 10.0, 0.0, 10.0
        self.save_vod, self.vod, self._vod_bytes, self.seg_dir, self.trouble, self.lines = False, {"state": "off"}, 0, TMP, {}, []
        self.__dict__.update(k)

    def log(self, m):
        self.lines.append(m)

    def _vod_root(self):
        return TMP

    def run(self, secs, moving=True):
        for _ in range(int(secs / 10)):
            clock[0] += 10
            if moving:
                self._media += 10
                self.recorded += 10
                self._vod_bytes = int(self.recorded * 1e6)
            recwatch.look(self)


real = {k for k in ("ENDED", "VOD_RESERVE", "_vod_root", "log") if hasattr(live.LiveSession, k)}
check("what it reads is really there on a live session", len(real) == 4, real)

s = Sess()
s.run(3600)
check("an hour going well: nothing said", not told and not s.trouble, told)
s.run(120, moving=False)
check("a short drop: nothing said, it reconnects by itself", not told)
s.run(90, moving=False)
check("three minutes with no video: told", len(told) == 1 and "streamer's recording has stalled" in told[0][0] and s.trouble["kind"] == "stalled", told)
s.run(1200, moving=False)
check("told once, not every few seconds", len(told) == 1)
check("and how long it's been is kept up to date on the recording", "24 minutes" in s.trouble["text"], s.trouble)
s.run(10)
check("back: told, with how much is missing", len(told) == 2 and "is back" in told[1][0] and "minutes" in told[1][1] and not s.trouble, told)
s.run(200, moving=False)
check("it stalls again later: told again", len(told) == 3)

told.clear()
s = Sess()
for _ in range(60):             # an ad break: no video kept, but the ads keep coming in
    clock[0] += 10
    s.ads_skipped += 10
    recwatch.look(s)
check("a long ad break isn't a stall", not told)
s = Sess(status="waiting", segments=[])
s.run(7200, moving=False)
check("waiting for a stream to start isn't a stall", not told)
s = Sess(replay=True)
s.run(600, moving=False)
check("a video on this PC played as if live: never", not told)

for status, n in (("ended", 0), ("stopped", 0), ("error", 1)):
    told.clear()
    s = Sess(error="Twitch said no." if status == "error" else "")
    s.run(600)
    s.status = status
    s.run(60, moving=False)
    check(f"{status}: told {n} times", len(told) == n, told)
check("an error says why, and stays on the recording", "Twitch said no." in told[0][1] and s.trouble["kind"] == "stopped", s.trouble)

told.clear()
s = Sess(save_vod=True, vod={"state": "keeping"}, recorded=3600.0, _vod_bytes=int(3600 * 1e6))
s.run(1200)
check("plenty of room: nothing said", not told)
free[0] = 2e9 + s._vod_bytes + 1.2e9 + 2 * 1e6 * 3600 * 2          # two hours of a 1 MB/s stream
s.run(1200)
check("room for two more hours: told, with how long", len(told) == 1 and "running out of space" in told[0][0] and "h" in told[0][1], told)
free[0] = 2e9 + s._vod_bytes + 1.2e9 + 2 * 1e6 * 3600 * 0.5
s.run(1200)
check("nearly full: told once more", len(told) == 2, told)
free[0] = 900e9
s.run(1200)
check("room made: the warning goes", not s.trouble and len(told) == 2, s.trouble)
s.vod = {"state": "stopped", "upto": 7200}
s.run(100)
check("the full stream stopped saving: told once", len(told) == 3 and "stopped saving" in told[2][0] and "2 h" in told[2][1], told)

told.clear()
s = Sess(save_vod=True, vod={"state": "keeping"})
s.run(100)
s.status, s.vod = "ended", {"state": "saving"}
s.run(100, moving=False)
s.vod = {"state": "failed", "note": "No room."}
s.run(100, moving=False)
check("the stream ended and couldn't be saved whole: told once, with why", len(told) == 1 and "couldn't be saved" in told[0][0] and told[0][1] == "No room.", told)

told.clear()
sent: list = []
discordhook.send = lambda url, text, **k: sent.append(text)
targets.set_alerts({"trouble": False})
check("switched off: nothing is sent", targets.tell_trouble(s, "a", "b") == {} and not told)
targets.set_alerts({"trouble": True, "desktop": False})
out = targets.tell_trouble(s, "x's recording has stalled", "No new video.")
seen = targets.recent_alerts()[-1]
check("only the ways that are on", out == {"app": True} and not told, out)
check("in Clip Radar it's a problem, not 'is live'", seen["bad"] and seen["live"] == "s1" and "stalled" in seen["text"], seen)

shutil.rmtree(TMP, ignore_errors=True)
print("PASSED" if not fails else f"FAILED ({fails})")
sys.exit(1 if fails else 0)
