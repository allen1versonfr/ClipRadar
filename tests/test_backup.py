"""
Settings backup (5.46.0): every setting in one file and back again. What Clip Radar learned only when asked; sign-ins,
this PC's folders and speeds, and your clips never. Restoring keeps what was there first, so it can be undone.
  python tests/test_backup.py
"""
from __future__ import annotations
import json
import os
import sys
import tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault("CLIPRADAR_DATA", tempfile.mkdtemp(prefix="vc_test_"))
os.environ.setdefault("CLIPRADAR_WORK", tempfile.mkdtemp(prefix="vc_work_"))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
import backup  # noqa: E402
import exports  # noqa: E402
import paths  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


D = str(paths.DATA_DIR)


def put(name, data):
    with open(os.path.join(D, name), "w", encoding="utf-8") as f:
        json.dump(data, f)


exports.save({"preset": "x", "sounds": False})
put("targets.json", {"targets": [{"id": "t1", "channel": "nova"}], "alerted": {"t1": "s1"}})
put("learning.json", {"clips": [1, 2, 3]})
put("remote.json", {"code": "123456", "sessions": ["secret"]})
with open(os.path.join(D, "twitch.dat"), "w") as f:
    f.write("token")
put("autoexport.json", {"items": [{"id": "tonight", "video": "v.mp4"}]})
put("locations.json", {"clips": "D:/Clips"})

out = tempfile.mkdtemp(prefix="vc_bk_")
p = backup.make({"vc_liveMinQ": "75", "other": 1}, learned=False, folder=out)
b = json.load(open(p, encoding="utf-8"))
check("one file, named for the day, with the settings in it", os.path.basename(p).startswith("Clip Radar settings ")
      and b["files"]["export.json"]["preset"] == "x" and b["files"]["targets.json"]["targets"][0]["channel"] == "nova", p)
check("the screens' own choices too (only Clip Radar's)", b["prefs"] == {"vc_liveMinQ": "75"}, b["prefs"])
check("never sign-ins, the phone link, this PC's folders; nor what it learned unless asked",
      not {"remote.json", "twitch.dat", "locations.json", "learning.json", "perf.json", "queue.json", "autoexport.json"} & set(b["files"])
      and "alerted" not in b["files"]["targets.json"], sorted(b["files"]))
p2 = backup.make({}, learned=True, folder=out)
check("what it learned, when asked; a second backup the same day gets its own name",
      json.load(open(p2, encoding="utf-8"))["files"].get("learning.json") == {"clips": [1, 2, 3]} and p2 != p, p2)

# changed since, then restored
exports.save({"preset": "tiktok", "sounds": True})
put("targets.json", {"targets": [], "alerted": {"t9": "s9"}})
put("learning.json", {"clips": []})
r = backup.restore(p)
check("restored: the settings are back", exports.load()["preset"] == "x" and exports.load()["sounds"] is False)
t = json.load(open(os.path.join(D, "targets.json"), encoding="utf-8"))
check("targets back, and which streams you were told about stays as it is now",
      t["targets"][0]["channel"] == "nova" and t["alerted"] == {"t9": "s9"}, t)
check("what it learned isn't touched by a backup without it", json.load(open(os.path.join(D, "learning.json")))["clips"] == [])
check("the screens' choices come back to the window", r["prefs"] == {"vc_liveMinQ": "75"}, r)
check("what was there before is kept, to undo it", os.path.isfile(r["undo"])
      and json.load(open(r["undo"], encoding="utf-8"))["files"]["export.json"]["preset"] == "tiktok", r["undo"])

# a file that isn't a backup, or one naming files it shouldn't
bad = os.path.join(out, "bad.json")
put_bad = lambda d: open(bad, "w", encoding="utf-8").write(json.dumps(d))  # noqa: E731
put_bad({"hello": 1})
try:
    backup.restore(bad)
    check("a file that isn't a backup is refused", False)
except ValueError as e:
    check("a file that isn't a backup is refused, in words", "isn't a Clip Radar settings file" in str(e), e)
put_bad({"kind": backup.KIND, "files": {"../../evil.json": {"x": 1}, "remote.json": {"code": "1"}}, "prefs": {}})
r2 = backup.restore(bad)
check("only the files a backup holds are written, never a name of the file's choosing",
      r2["files"] == [] and not os.path.exists(os.path.join(D, "..", "..", "evil.json"))
      and json.load(open(os.path.join(D, "remote.json")))["code"] == "123456", r2)

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
