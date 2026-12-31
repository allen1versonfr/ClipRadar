"""Flight recorder regression coverage; no real accounts, videos, network, or GPU needed."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import zipfile

with tempfile.TemporaryDirectory() as root:
    # Keep the imports isolated from the user's saved data.
    os.environ["CLIPRADAR_DATA"] = root
    os.environ["CLIPRADAR_WORK"] = root
    os.environ["CLIPRADAR_NO_BROWSER"] = "1"
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

    import diagnostics
    import errorlog

    class DiagnosticTests(unittest.TestCase):
        def test_01_export_timeline(self):
            state = SimpleNamespace(jobs={}, queue=[], live_sessions={})
            sample = {"jobs": [], "renders": [], "live": [], "memory": {"free": 800000000}}
            with patch.object(diagnostics, "_snapshot", return_value=sample), patch.object(diagnostics, "_system", return_value={"version": diagnostics.VERSION}):
                diagnostics.start(state)
                diagnostics.event("job_created", job_id="test", feature="download", url="https://example.test/PRIVATEURL")
                diagnostics.event("outcome", feature="render", result="failed", kind="encoder")
                diagnostics.event("nested", data={"accessToken": "HIDDEN", "cookie": "SECRETCOOKIE", "ordinary": "yes"})
                errorlog.record("test", "Authorization: Bearer PRIVATEKEY", detail="https://host.test/PRIVATEURL?token=SECRET",
                                fingerprint={"selectors": {"file": {"match": False}}, "text": "PRIVATEPAGETEXT"})
                for _ in range(5):
                    diagnostics.duration("job:download", 2)
                diagnostics.duration("job:download", 100)
                diagnostics._health({"jobs": [{"id": "stuck", "kind": "download", "progress": 0.5}]}, 1)
                diagnostics._health({"jobs": [{"id": "stuck", "kind": "download", "progress": 0.5}]}, 700)
                deadline = time.monotonic() + 5
                while diagnostics._pending.unfinished_tasks and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertEqual(diagnostics._pending.unfinished_tasks, 0)
                path = diagnostics.export()
                with zipfile.ZipFile(path) as z:
                    self.assertEqual(set(z.namelist()), {"SUMMARY.md", "errors.jsonl", "events.jsonl", "performance.jsonl",
                                                         "system.json", "health.json", "AI_INSTRUCTIONS.md"})
                    combined = b"".join(z.read(f) for f in z.namelist())
                    for sensitive in (b"PRIVATEURL", b"PRIVATEKEY", b"HIDDEN", b"SECRETCOOKIE", b"PRIVATEPAGETEXT"):
                        self.assertNotIn(sensitive, combined)
                    events = [json.loads(x) for x in z.read("events.jsonl").splitlines()]
                    kinds = {e["kind"] for e in events}
                    self.assertTrue({"job_created", "outcome", "unusually_slow", "no_visible_progress"} <= kinds)
                    self.assertEqual(next(e for e in events if e["kind"] == "outcome")["detail_kind"], "encoder")
                    health = json.loads(z.read("health.json"))
                    self.assertGreaterEqual(health["counts"]["warnings"], 2)
                diagnostics.stop()

        def test_02_rotation(self):
            # Force a small synthetic segment limit to exercise gzip rotation.
            with patch.object(diagnostics, "_limit", 0.004):
                # _limit is normally an integer; floor the cap inside _write.
                limit = int(diagnostics._limit * 1024 * 1024 // 4)
                self.assertGreater(limit, 500)
                for i in range(10):
                    diagnostics._write("events", {"kind": "rotation", "i": i, "msg": "x" * 400})
                folder = diagnostics._folder()
                self.assertTrue((folder / "events.old.jsonl.gz").exists())
                self.assertLessEqual((folder / "events.jsonl").stat().st_size, limit)
                self.assertEqual(list(diagnostics._records("events"))[-1]["i"], 9)

        def test_03_api(self):
            from http.server import ThreadingHTTPServer
            import routes
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), routes.Handler)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            import urllib.request
            import urllib.error
            base = f"http://127.0.0.1:{httpd.server_address[1]}"
            def post(path, body):
                req = urllib.request.Request(base + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
                try:
                    with urllib.request.urlopen(req, timeout=10) as r:
                        return r.status, json.loads(r.read())
                except urllib.error.HTTPError as e:
                    return e.code, json.loads(e.read())
            try:
                code, val = post("/api/diagnostics", {"limit_mb": 16})
                self.assertEqual((code, val["limit_mb"]), (200, 16))
                self.assertEqual(post("/api/diagnostics", {"limit_mb": 0})[0], 400)
                with patch.object(diagnostics, "_system", return_value={"version": diagnostics.VERSION}):
                    code, val = post("/api/diagnostics/export", {})
                    self.assertEqual(code, 200)
                    self.assertTrue(Path(val["path"]).is_file())
                httpd.remote = True
                with patch.object(routes.remote, "signed_in", return_value=True):
                    self.assertEqual(post("/api/diagnostics/export", {})[0], 403)
            finally:
                httpd.shutdown()
                httpd.server_close()

        def test_05_low_memory_names_programs(self):
            # 6.66.0: which programs hold the memory, Clip Radar's own apart (its helpers, and its browser window found
            # by its profile), by name only
            profile = os.path.normcase(os.path.join("C:\\Data", "studio-browser"))

            class P:
                def __init__(self, pid, name, mb, line="", private=True):
                    self.pid = pid
                    mi = SimpleNamespace(rss=mb * 2 ** 20, **({"private": mb * 2 ** 20} if private else {}))
                    self.info = {"name": name, "memory_info": mi}
                    self._line = line

                def cmdline(self):
                    return self._line.split()

            procs = [P(1, "python.exe", 400), P(2, "ffmpeg.exe", 300), P(3, "ffmpeg.exe", 200),
                     P(4, "msedge.exe", 900, f"msedge.exe --user-data-dir={profile} --no-first-run"),
                     P(5, "msedge.exe", 700, f"msedge.exe --user-data-dir={profile} --type=renderer"),
                     P(6, "msedge.exe", 2500, "msedge.exe --profile-directory=Default"),
                     P(7, "Game.exe", 6000), P(8, "Discord.exe", 350, private=False), P(9, "tiny.exe", 1)]
            got = diagnostics.memory_hogs(procs, own={1, 2, 3}, profile=profile)["programs"]
            self.assertEqual(len(got), diagnostics.HOGS)
            self.assertEqual([g["name"] for g in got[:3]], ["Game.exe", "msedge.exe", "msedge.exe"])
            self.assertEqual((got[0]["bytes"], got[0]["clipradar"]), (6000 * 2 ** 20, False))
            yours, mine = got[1], got[2]
            self.assertEqual((yours["count"], yours["clipradar"]), (1, False))          # your everyday Edge
            self.assertEqual((mine["count"], mine["bytes"], mine["clipradar"]), (2, 1600 * 2 ** 20, True))
            ff = next(g for g in got if g["name"] == "ffmpeg.exe")
            self.assertEqual((ff["count"], ff["clipradar"]), (2, True))
            self.assertNotIn("tiny.exe", [g["name"] for g in got])
            self.assertNotIn("studio-browser", json.dumps(got))                       # no command lines kept
            self.assertEqual(diagnostics.memory_hogs([], own=set(), profile="").get("programs"), None)

            # in the warning: straight away, then at most every 5 minutes while it stays low, and again after it recovers
            seen = []
            with patch.object(diagnostics, "event", side_effect=lambda kind, **kw: seen.append((kind, kw))), \
                    patch.object(diagnostics, "memory_hogs", return_value={"programs": [{"name": "Game.exe"}]}):
                diagnostics._hogs["at"] = None
                low = {"memory": {"free": 100 * 2 ** 20}}
                for t in (1000, 1030, 1060, 1000 + diagnostics.HOGS_EVERY):
                    diagnostics._health(low, t)
                diagnostics._health({"memory": {"free": 4 * 2 ** 30}}, 1400)
                diagnostics._health(low, 1430)
            warned = [kw for kind, kw in seen if kind == "low_memory"]
            self.assertEqual(len(warned), 5)
            self.assertEqual(["programs" in w for w in warned], [True, False, False, True, True])

        def test_04_redaction(self):
            for value in ("Cookie: id=SECRET; session=TEST", 'Authorization: Bearer SECRET',
                          "https://signed.test/SECRET", "--password 'SECRET'",
                          "access_token=SECRET", '{"client_secret": "SECRET"}'):
                self.assertNotIn("SECRET", errorlog.redact(value))
            self.assertEqual(errorlog.clean({"refreshToken": "test"})["refreshToken"], "***")
            self.assertEqual(errorlog.clean({"api_key": "test"})["api_key"], "***")
            self.assertEqual(errorlog.clean({"nested": {"password": "test"}})["nested"]["password"], "***")

    if __name__ == "__main__":
        unittest.main()
