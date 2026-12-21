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
