"""
Export alerts (5.46.0): a desktop notification when an export ends, as Settings › Export format says: off, failures
only, long exports (Export VOD, Segments) and failures (the default), or every export.
  python tests/test_export_alerts.py
"""
from __future__ import annotations
import os
import sys
import tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault("CLIPRADAR_DATA", tempfile.mkdtemp(prefix="vc_test_"))
os.environ.setdefault("CLIPRADAR_WORK", tempfile.mkdtemp(prefix="vc_work_"))
os.environ["CLIPRADAR_FAKE_NOTIFY"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))
import exports  # noqa: E402
import notify  # noqa: E402
import server  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def sent(how):
    exports.save({"export_alerts": how})
    notify.SENT.clear()
    notify.export_ended("clip", "Funny bit", True)
    notify.export_ended("clip", "Funny bit", False, "FFmpeg failed\nmore detail")
    notify.export_ended("vodexport", "Big stream", True)
    notify.export_ended("segexport", "Best bits", False, "Disk full")
    return list(notify.SENT)


check("on by default for long exports and failures", exports.load()["export_alerts"] == "long")
check("long: Export VOD and Segments, and any failure; a finished clip says nothing", sent("long") == [
    ("Export failed: Funny bit", "FFmpeg failed. See Exports."), ("Exported: Big stream", "Ready in Export VOD."),
    ("Export failed: Best bits", "Disk full. See Segments.")], notify.SENT)
check("all: every finished clip too", len(sent("all")) == 4 and notify.SENT[0] == ("Exported: Funny bit", "Ready in Exports."))
check("failed: only failures", [t for t, _ in sent("failed")] == ["Export failed: Funny bit", "Export failed: Best bits"])
check("off: nothing", sent("off") == [])
check("an unknown choice is the default", exports.save({"export_alerts": "loud"})["export_alerts"] == "long")

# a job that ends: an Export VOD job says its video's name; a job of another kind says nothing
exports.save({"export_alerts": "long"})
notify.SENT.clear()
job = server.new_job("vodexport")
job["name"] = "Big stream"
server.run_job(job, lambda: {"path": "C:/x/Big stream.mp4"})
job["_thread"].join(10)
bad = server.new_job("segexport")
bad["name"] = "Best bits"
server.run_job(bad, lambda: (_ for _ in ()).throw(RuntimeError("No room on the drive")))
bad["_thread"].join(10)
other = server.new_job("analyze")
server.run_job(other, lambda: {})
other["_thread"].join(10)
check("a finished or failed export job is said, other jobs aren't", notify.SENT == [
    ("Exported: Big stream", "Ready in Export VOD."), ("Export failed: Best bits", "No room on the drive. See Segments.")], notify.SENT)

# 5.46.0: outside the app (a test, a script) nothing reaches the screen, even without the fake
del os.environ["CLIPRADAR_FAKE_NOTIFY"]
import subprocess  # noqa: E402
real_popen, started = subprocess.Popen, []
subprocess.Popen = lambda *a, **k: started.append(a) or (_ for _ in ()).throw(RuntimeError("no"))
try:
    shown = notify.desktop("Exported: x", "Ready in Exports.")
finally:
    subprocess.Popen = real_popen
check("5.46.0: not the app: no notification on the screen, no PowerShell started", shown is False and not started, started)

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
