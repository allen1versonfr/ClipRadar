"""Run with python tests/test_obs_import.py on Windows. No access to the user's data or OBS."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from unittest.mock import patch

scratch = tempfile.TemporaryDirectory()
root = Path(scratch.name)          # left as Windows gives it (it can hold short 8.3 names, as on CI)
os.environ["CLIPRADAR_DATA"] = str(root / "data")
os.environ["CLIPRADAR_WORK"] = str(root / "work")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import obs_import as obs  # noqa: E402
import server  # noqa: E402


@unittest.skipUnless(os.name == "nt", "the writer guard requires Windows")
class Recordings(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(dir=root))
        self.file = self.folder / "recording.mkv"
        self.state = self.folder / "settings.json"
        self.w = obs.Watcher(self.state)
        self.now = 0
        self.jobs = []
        self.app = unittest.mock.Mock(SHUTTING_DOWN=[False])
        self.app.projects = {}
        self.app.busy.return_value = False
        self.app.new_job.side_effect = lambda kind: {"kind": kind, "status": "running"}
        self.app.run_job.side_effect = lambda job, fn: self.jobs.append((job, fn))
        self.app.do_analyze.return_value = {"pid": "p1"}
        self.app.save_project.return_value = None

    def tick(self, seconds=60):
        self.now += seconds
        with patch.object(obs.time, "monotonic", return_value=self.now):
            self.w.scan(self.app)

    def test_off_existing_and_stop(self):
        self.file.write_bytes(b"existing")
        self.tick()
        self.assertFalse(self.w.view()["folder"])
        self.w.configure(str(self.folder))
        (self.folder / "video.mkv.part").touch()
        self.tick()
        self.tick()
        self.assertFalse(self.jobs)
        self.w.configure("")
        self.file.write_bytes(b"another")
        self.tick()
        self.assertFalse(obs.Watcher(self.state).view()["folder"])
        self.assertFalse(self.jobs)

    def test_local_routes(self):
        srv = server.make_server("127.0.0.1", 0)
        worker = threading.Thread(target=srv.serve_forever, daemon=True)
        worker.start()
        url = f"http://127.0.0.1:{srv.server_port}/api/obs"

        def call(folder=None):
            body = None if folder is None else json.dumps({"folder": folder}).encode()
            req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=5) as response:
                return json.load(response)

        try:
            with patch.object(server, "obs", self.w):
                self.assertEqual(call()["folder"], "")
                self.assertEqual(call(str(self.folder))["folder"], str(self.folder))
                self.assertEqual(call("")["folder"], "")
                srv.remote = True
                with patch("routes.remote.signed_in", return_value=True):
                    for folder in (None, str(self.folder)):
                        with self.assertRaises(urllib.error.HTTPError) as err:
                            call(folder)
                        self.assertEqual(err.exception.code, 403)
                        err.exception.close()
                self.assertFalse(self.w.folder)
        finally:
            srv.shutdown()
            srv.server_close()
            worker.join(3)

    def test_writer_and_growth(self):
        self.w.configure(str(self.folder))
        with self.file.open("wb") as f:
            f.write(b"start")
            f.flush()
            self.tick()
            self.tick()
            self.assertFalse(self.jobs, "a paused writer must block analysis")
            f.write(b"more")
            f.flush()
        self.tick()
        self.tick(10)
        self.assertFalse(self.jobs)
        self.tick()
        self.assertEqual(len(self.jobs), 1)
        self.tick()
        self.assertEqual(len(self.jobs), 1)
        with patch.object(obs, "_check_video"):
            self.jobs[0][1]()
        self.app.do_analyze.assert_called_once()
        self.assertEqual(self.file.read_bytes(), b"startmore")
        self.file.rename(self.folder / "renamed.mkv")
        self.w = obs.Watcher(self.state)
        self.tick()
        self.tick()
        self.assertEqual(len(self.jobs), 1)

    def test_busy_and_remux(self):
        self.w.configure(str(self.folder))
        self.file.touch()
        self.file.with_suffix(".mp4").touch()
        self.app.busy.return_value = True
        self.tick()
        self.tick()
        self.assertFalse(self.jobs)
        self.app.busy.return_value = False
        self.tick()
        self.tick()
        self.assertEqual(self.jobs[0][0]["body"]["source"], str(self.file))
        self.assertEqual(self.w.view()["waiting"], 0)
        self.file.unlink()
        self.w = obs.Watcher(self.state)
        self.tick()
        self.tick()
        self.assertEqual(len(self.jobs), 1)

    def test_already_opened_by_hand(self):
        self.w.configure(str(self.folder))
        self.file.touch()
        self.tick()
        self.app.projects["p1"] = {"video": str(self.file), "analysis": object()}
        self.tick()
        self.assertFalse(self.jobs)

    def test_interrupted_analysis(self):
        self.w.configure(str(self.folder))
        self.file.touch()
        self.tick()
        self.tick()
        self.app.do_analyze.side_effect = RuntimeError("Worker stopped")
        with patch.object(obs, "_check_video"), self.assertRaisesRegex(RuntimeError, "Worker stopped"):
            self.jobs[0][1]()
        self.w = obs.Watcher(self.state)
        self.tick()
        self.tick()
        self.assertEqual(len(self.jobs), 1)
        self.app.save_project.assert_not_called()

    def test_failure_to_persist_never_starts_a_job(self):
        self.w.configure(str(self.folder))
        self.file.touch()
        self.tick()
        with patch.object(obs.persist, "write_json", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.tick()
        self.assertFalse(self.jobs)
        self.tick()
        self.assertEqual(len(self.jobs), 1)

    def test_missing_folder_does_not_stop_the_worker(self):
        self.w.configure(str(self.folder))
        moved = self.folder.with_name(self.folder.name + "-away")
        self.folder.rename(moved)
        with patch.object(obs.time, "sleep", side_effect=lambda _: self.app.SHUTTING_DOWN.__setitem__(0, True)):
            self.w.run(self.app)
        self.assertIn("unavailable", self.w.view()["note"])
        moved.rename(self.folder)
        self.app.SHUTTING_DOWN[0] = False
        self.tick()
        self.assertEqual(self.w.view()["note"], "")

    def test_inaccessible_and_recovery(self):
        self.w.configure(str(self.folder))
        with self.assertRaises(OSError):
            self.w.configure(str(self.folder / "missing"))
        self.assertEqual(self.w.folder, str(self.folder))
        self.file.touch()
        self.tick()
        self.tick()
        self.assertEqual(len(self.jobs), 1)

    def test_crash_after_claim_and_corruption(self):
        self.w.configure(str(self.folder))
        self.file.write_bytes(b"broken")
        self.tick()
        self.tick()
        self.w = obs.Watcher(self.state)
        self.tick()
        self.tick()
        self.assertEqual(len(self.jobs), 1)
        self.assertIn("interrupted", self.w.view()["note"])
        with self.assertRaises((RuntimeError, ValueError)):
            self.jobs[0][1]()
        self.app.do_analyze.assert_not_called()
        self.assertEqual(self.file.read_bytes(), b"broken")

    def test_replaced_before_worker(self):
        self.w.configure(str(self.folder))
        self.file.write_bytes(b"first")
        self.tick()
        self.tick()
        self.file.write_bytes(b"replacement")
        with self.assertRaises(OSError):
            self.jobs[0][1]()
        self.app.do_analyze.assert_not_called()
        self.tick()
        self.tick()
        self.assertEqual(len(self.jobs), 2)

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs FFmpeg")
    def test_pipeline(self):
        self.w.configure(str(self.folder))
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=10:duration=40",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=40", "-shortest", "-c:v", "libx264",
                        "-preset", "ultrafast", "-c:a", "aac", str(self.file)], check=True)
        before = self.file.stat()
        self.app = server
        with patch.object(obs, "QUIET", 0):
            self.w.scan(server)
        job = next(j for j in server.jobs.values() if j.get("obs_version"))
        job["_thread"].join(90)
        self.assertEqual(job["status"], "done", job.get("error"))
        pr = server.projects[job["result"]["pid"]]
        self.assertEqual(pr["video"], str(self.file))
        self.assertTrue((Path(pr["workdir"]) / "project.json").is_file())
        self.assertEqual(obs._version(before), obs._version(self.file.stat()))
        self.assertFalse(server.queue)
        self.assertFalse(server.session.load()["vods"])
        self.w = obs.Watcher(self.state)
        self.w.scan(server)
        self.assertEqual(self.w.view()["waiting"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
