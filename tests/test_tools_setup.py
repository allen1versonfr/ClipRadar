"""
Unit tests for the FFmpeg download (Settings > Downloads and tools, and the build's tools folder):

  - the download is pinned: a fixed release URL and a SHA-256, never a floating "latest"
  - a file that doesn't match its checksum is refused, and the mirror (also checked) is used
  - a shared build installs ffmpeg.exe, ffprobe.exe and its DLLs together, and nothing else (no ffplay)
  - updating a static install to the shared build, or a shared one to another version or to the static
    mirror, leaves one working set: no DLLs the new programs don't use
  - other tools in the folder (yt-dlp, TwitchDownloaderCLI) are left alone
  - finding a tool skips a tools folder or PATH entry Windows won't open (WinError 448)

  python tests/test_tools_setup.py
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import engine  # noqa: E402
import tools_setup  # noqa: E402

SHARED = {"ffmpeg.exe": b"shared ffmpeg", "ffprobe.exe": b"shared ffprobe", "ffplay.exe": b"ffplay",
          "avcodec-63.dll": b"c", "avformat-63.dll": b"f", "avutil-61.dll": b"u", "avfilter-12.dll": b"fl",
          "avdevice-63.dll": b"d", "swscale-10.dll": b"s", "swresample-7.dll": b"r"}
STATIC = {"ffmpeg.exe": b"static ffmpeg", "ffprobe.exe": b"static ffprobe", "ffplay.exe": b"ffplay"}


def make_zip(path: str, root: str, files: dict) -> str:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(f"{root}/LICENSE.txt", "license")
        z.writestr(f"{root}/doc/ffmpeg.html", "doc")
        for name, data in files.items():
            z.writestr(f"{root}/bin/{name}", data)
        z.writestr(f"{root}/lib/avcodec.lib", "import library")
    return path


def listing(d: str) -> set:
    return {f for f in os.listdir(d)}


# pinned: a versioned release and a checksum, for the main download and the mirror
for url in (tools_setup.FFMPEG_ZIP, tools_setup.FFMPEG_ZIP_MIRROR):
    assert "latest" not in url and "master" not in url, url
for sha in (tools_setup.FFMPEG_SHA256, tools_setup.FFMPEG_MIRROR_SHA256):
    assert len(sha) == 64 and int(sha, 16) >= 0, sha

with tempfile.TemporaryDirectory() as td:
    out = os.path.join(td, "tools")
    os.makedirs(out)
    shared = make_zip(os.path.join(td, "shared.zip"), "ffmpeg-n9.0.2-win64-gpl-shared-9.0", SHARED)
    static = make_zip(os.path.join(td, "static.zip"), "ffmpeg-9.0.2-essentials_build", STATIC)

    # an existing static install, plus the other tools
    for name, data in {**STATIC, "yt-dlp.exe": b"y", "TwitchDownloaderCLI.exe": b"t"}.items():
        with open(os.path.join(out, name), "wb") as f:
            f.write(data)
    os.remove(os.path.join(out, "ffplay.exe"))

    tools_setup._install_ffmpeg(shared, out)
    want = {n for n in SHARED if n != "ffplay.exe"} | {"yt-dlp.exe", "TwitchDownloaderCLI.exe"}
    assert listing(out) == want, listing(out)
    assert open(os.path.join(out, "ffmpeg.exe"), "rb").read() == b"shared ffmpeg"
    assert open(os.path.join(out, "avcodec-63.dll"), "rb").read() == b"c"

    # a later shared build with new library versions: the old ones go
    newer = {k.replace("-63", "-64"): v for k, v in SHARED.items()}
    tools_setup._install_ffmpeg(make_zip(os.path.join(td, "newer.zip"), "n", newer), out)
    assert "avcodec-63.dll" not in listing(out) and "avcodec-64.dll" in listing(out), listing(out)
    assert "avutil-61.dll" in listing(out)          # unchanged name, kept

    # the static mirror: no FFmpeg DLLs left behind
    tools_setup._install_ffmpeg(static, out)
    assert listing(out) == {"ffmpeg.exe", "ffprobe.exe", "yt-dlp.exe", "TwitchDownloaderCLI.exe"}, listing(out)
    assert open(os.path.join(out, "ffprobe.exe"), "rb").read() == b"static ffprobe"
    assert not [f for f in listing(out) if f.startswith(".ffmpeg-")], "staging folder left behind"

    # an archive without ffprobe is refused and changes nothing
    broken = make_zip(os.path.join(td, "broken.zip"), "x", {"ffmpeg.exe": b"lonely", "avcodec-65.dll": b"c"})
    try:
        tools_setup._install_ffmpeg(broken, out)
    except RuntimeError as e:
        assert "ffprobe.exe" in str(e)
    else:
        raise AssertionError("an archive without ffprobe.exe was accepted")
    assert open(os.path.join(out, "ffmpeg.exe"), "rb").read() == b"static ffmpeg"
    assert "avcodec-65.dll" not in listing(out)

    # checksums: the main download doesn't match, so the mirror is used (and checked too)
    tools_setup.paths.TOOLS_WRITE = out
    calls, logs = [], []
    real_download, real_main, real_mirror = (tools_setup.download, tools_setup.FFMPEG_SHA256,
                                             tools_setup.FFMPEG_MIRROR_SHA256)

    def fake_download(url, dest, progress=None, check=None):
        calls.append(url)
        src = shared if url == tools_setup.FFMPEG_ZIP else static
        with open(src, "rb") as s, open(dest, "wb") as d:
            d.write(s.read())
        return dest

    try:
        tools_setup.download = fake_download
        tools_setup.FFMPEG_SHA256 = "0" * 64
        tools_setup.FFMPEG_MIRROR_SHA256 = tools_setup.sha256_of(static)
        tools_setup.get_ffmpeg(log=logs.append)
        assert calls == [tools_setup.FFMPEG_ZIP, tools_setup.FFMPEG_ZIP_MIRROR], calls
        assert any("checksum" in m for m in logs), logs
        assert open(os.path.join(out, "ffmpeg.exe"), "rb").read() == b"static ffmpeg"

        # both right: the shared build, from the main download only
        calls.clear()
        tools_setup.FFMPEG_SHA256 = tools_setup.sha256_of(shared)
        tools_setup.get_ffmpeg(log=logs.append)
        assert calls == [tools_setup.FFMPEG_ZIP], calls
        assert "avcodec-63.dll" in listing(out)

        # both wrong: nothing is installed
        calls.clear()
        tools_setup.FFMPEG_SHA256 = tools_setup.FFMPEG_MIRROR_SHA256 = "f" * 64
        before = {f: open(os.path.join(out, f), "rb").read() for f in listing(out)}
        try:
            tools_setup.get_ffmpeg(log=logs.append)
        except RuntimeError as e:
            assert "checksum" in str(e)
        else:
            raise AssertionError("a download that matched no checksum was installed")
        assert {f: open(os.path.join(out, f), "rb").read() for f in listing(out)} == before
    finally:
        tools_setup.download = real_download
        tools_setup.FFMPEG_SHA256, tools_setup.FFMPEG_MIRROR_SHA256 = real_main, real_mirror

# a folder Windows won't open is skipped, whichever check raises, and the next good one is used
with tempfile.TemporaryDirectory() as td:
    bad, good = Path(td, "bad"), Path(td, "good")
    for d in (bad, good):
        d.mkdir()
        (d / "crtool.exe").write_bytes(b"x")
        (d / "crtool.exe").chmod(0o755)

    def guard(real):
        def call(p, *a, **k):
            if str(bad) in (os.path.dirname(str(p)), k.get("path")):
                raise OSError(22, "untrusted mount point", str(p), 448)
            return real(p, *a, **k)
        return call

    def found_in(folder):
        found = engine.which("crtool.exe")
        return bool(found) and os.path.normcase(found) == os.path.normcase(str(folder / "crtool.exe"))

    with mock.patch.object(engine.paths, "tools_dirs", lambda: [bad, good]):
        assert found_in(bad)                         # nothing raises: the first folder wins, as before
        with mock.patch.object(Path, "is_file", guard(Path.is_file)):
            assert found_in(good)
    with (mock.patch.object(engine.paths, "tools_dirs", lambda: []),
          mock.patch.dict(os.environ, {"PATH": os.pathsep.join([str(bad), str(good)])})):
        assert found_in(bad)
        with mock.patch.object(shutil, "which", guard(shutil.which)):
            assert found_in(good)
        with mock.patch.object(os, "stat", guard(os.stat)):
            assert found_in(good)
        assert engine.which("crtool-missing") is None

# 6.45.0: yt-dlp ------------------------------------------------------------------------------------------
import time  # noqa: E402

with tempfile.TemporaryDirectory() as td:
    app_tools, data_tools = Path(td) / "app", Path(td) / "data"
    app_tools.mkdir()
    data_tools.mkdir()
    (data_tools / "yt-dlp.exe").write_bytes(b"updated in the spring")
    (app_tools / "yt-dlp.exe").write_bytes(b"shipped with this version")
    os.utime(data_tools / "yt-dlp.exe", (time.time() - 90 * 86400,) * 2)
    with mock.patch.object(engine.paths, "tools_dirs", lambda: [data_tools, app_tools]):
        # an old updated copy no longer hides the newer one an app update shipped
        assert os.path.normcase(engine.which("yt-dlp")) == os.path.normcase(str(app_tools / "yt-dlp.exe"))
        os.utime(data_tools / "yt-dlp.exe")
        assert os.path.normcase(engine.which("yt-dlp")) == os.path.normcase(str(data_tools / "yt-dlp.exe"))
        (data_tools / "crtool2.exe").write_bytes(b"x")
        (app_tools / "crtool2.exe").write_bytes(b"y")
        os.utime(data_tools / "crtool2.exe", (time.time() - 90 * 86400,) * 2)
        assert os.path.normcase(engine.which("crtool2")) == os.path.normcase(str(data_tools / "crtool2.exe")), \
            "other tools: the first folder still wins"

    # an update is checked against the release's SHA-256 and run once before it replaces the copy you have
    tools_setup.paths.TOOLS_WRITE = data_tools
    target = data_tools / "yt-dlp.exe"
    target.write_bytes(b"old yt-dlp")
    new_bytes = b"new yt-dlp"

    def fake_dl(url, dest, progress=None, check=None):
        open(dest, "wb").write(new_bytes)
        return dest

    good_sum = __import__("hashlib").sha256(new_bytes).hexdigest()
    with (mock.patch.object(tools_setup, "download", fake_dl),
          mock.patch.object(tools_setup, "_ytdlp_sum", lambda name="yt-dlp.exe": "0" * 64)):
        try:
            tools_setup.get_ytdlp()
        except RuntimeError as e:
            assert "checksum" in str(e)
        else:
            raise AssertionError("a yt-dlp that didn't match its checksum was put in place")
    assert target.read_bytes() == b"old yt-dlp" and not (data_tools / "yt-dlp.new.exe").exists()
    with (mock.patch.object(tools_setup, "download", fake_dl),
          mock.patch.object(tools_setup, "_ytdlp_sum", lambda name="yt-dlp.exe": good_sum),
          mock.patch.object(tools_setup, "ytdlp_version", lambda exe: "")):
        try:
            tools_setup.get_ytdlp()
        except RuntimeError as e:
            assert "didn't start" in str(e)
        else:
            raise AssertionError("a yt-dlp that didn't run was put in place")
    assert target.read_bytes() == b"old yt-dlp"
    got = []
    with (mock.patch.object(tools_setup, "download", fake_dl),
          mock.patch.object(tools_setup, "_ytdlp_sum", lambda name="yt-dlp.exe": good_sum),
          mock.patch.object(tools_setup, "ytdlp_version", lambda exe: "2026.12.20")):
        tools_setup.get_ytdlp(log=got.append)
    assert target.read_bytes() == new_bytes and not (data_tools / "yt-dlp.new.exe").exists(), listing(str(data_tools))
    assert any("2026.12.20" in m for m in got), got

    # 6.45.0: the copy the last update put aside is still running (it can't be deleted): the update still goes in
    old_copy = data_tools / "yt-dlp.old.exe"
    old_copy.write_bytes(b"still recording a live stream")
    real_remove = os.remove

    def locked_remove(p, *a, **k):
        if os.path.normcase(str(p)) == os.path.normcase(str(old_copy)):
            raise PermissionError(13, "Access is denied", str(p))
        return real_remove(p, *a, **k)

    new_bytes = b"newer yt-dlp"
    good_sum = __import__("hashlib").sha256(new_bytes).hexdigest()
    with (mock.patch.object(tools_setup, "download", fake_dl), mock.patch.object(tools_setup.os, "remove", locked_remove),
          mock.patch.object(tools_setup, "_ytdlp_sum", lambda name="yt-dlp.exe": good_sum),
          mock.patch.object(tools_setup, "ytdlp_version", lambda exe: "2026.12.27")):
        tools_setup.get_ytdlp()
    assert target.read_bytes() == new_bytes and old_copy.read_bytes() == b"still recording a live stream", listing(str(data_tools))
    with (mock.patch.object(tools_setup, "download", fake_dl),
          mock.patch.object(tools_setup, "_ytdlp_sum", lambda name="yt-dlp.exe": good_sum),
          mock.patch.object(tools_setup, "ytdlp_version", lambda exe: "2026.12.27")):
        tools_setup.get_ytdlp()        # nothing running now: the copies put aside are cleared
    assert not [f for f in listing(str(data_tools)) if f.startswith("yt-dlp.old")], listing(str(data_tools))

    # Fail after the working exe was renamed. A failed restore must also leave a recoverable backup.
    real_replace = os.replace
    staged = data_tools / "yt-dlp.new.exe"
    stamp = data_tools / ".ytdlp-checked"

    def refuse_install(src, dest):
        if Path(src) == staged:
            raise PermissionError("install blocked")
        real_replace(src, dest)

    with (mock.patch.object(tools_setup, "download", fake_dl),
          mock.patch.object(tools_setup, "_ytdlp_sum", lambda: good_sum),
          mock.patch.object(tools_setup, "ytdlp_version", lambda exe: "2026.12.27"),
          mock.patch.object(tools_setup, "have", lambda n: str(target)),
          mock.patch.object(tools_setup, "_latest_tag", lambda repo: "2026.12.28")):
        target.write_bytes(b"working")
        stamp.write_text("previous check")
        # A file timestamp can be ahead of the process clock on a Windows runner.
        os.utime(stamp, (time.time() + 60,) * 2)
        with mock.patch.object(os, "replace", refuse_install):
            assert not tools_setup.update_ytdlp_if_old(min_age=0)
        assert target.read_bytes() == b"working"
        assert not staged.exists()
        assert not stamp.exists()
        assert tools_setup.update_ytdlp_if_old() and target.read_bytes() == new_bytes
        assert not tools_setup.update_ytdlp_if_old()
        with mock.patch.object(tools_setup, "_latest_tag", side_effect=OSError("offline")):
            assert not tools_setup.update_ytdlp_if_old(min_age=0)
        assert not stamp.exists() and tools_setup.update_ytdlp_if_old()
        stamp.unlink()

        def refuse_both(src, dest):
            if Path(dest) == target:
                raise PermissionError("locked")
            real_replace(src, dest)

        with mock.patch.object(os, "replace", refuse_both):
            try:
                tools_setup.get_ytdlp()
            except RuntimeError as exc:
                assert str(old_copy) in str(exc)
            else:
                raise AssertionError("rollback failure went unreported")
        assert old_copy.read_bytes() == new_bytes and not staged.exists()
        old_copy.replace(target)

    # Hold a manual download open while the automatic check tries to run.
    import threading
    from concurrent.futures import ThreadPoolExecutor
    entered, resume = threading.Event(), threading.Event()

    def paused_download(*args):
        entered.set()
        assert resume.wait(10)
        return fake_dl(*args)

    with (mock.patch.object(tools_setup, "download", paused_download),
          mock.patch.object(tools_setup, "_ytdlp_sum", lambda: good_sum),
          mock.patch.object(tools_setup, "ytdlp_version", lambda exe: "2026.12.27"),
          mock.patch.object(tools_setup, "_latest_tag") as lookup,
          ThreadPoolExecutor(max_workers=1) as pool):
        manual = pool.submit(tools_setup.get_ytdlp)
        try:
            assert entered.wait(10)
            assert not tools_setup.update_ytdlp_if_old(min_age=0)
            lookup.assert_not_called()
        finally:
            resume.set()
        manual.result(timeout=10)

    # checked on its own about once a day: only a newer release is fetched, and not again before min_age
    fetched = []
    with (mock.patch.object(tools_setup.paths, "IS_WIN", True),
          mock.patch.object(tools_setup, "have", lambda n: str(target)),
          mock.patch.object(tools_setup, "_latest_tag", lambda repo: "2026.12.27"),
          mock.patch.object(tools_setup, "ytdlp_version", lambda exe: "2026.12.20"),
          mock.patch.object(tools_setup, "_install_ytdlp", lambda log=None, *a: fetched.append(1))):
        assert tools_setup.update_ytdlp_if_old() is True and fetched == [1]
        assert tools_setup.update_ytdlp_if_old() is False and fetched == [1], "checked again within a day"
        assert tools_setup.update_ytdlp_if_old(min_age=0) is True and len(fetched) == 2
    with (mock.patch.object(tools_setup.paths, "IS_WIN", True),
          mock.patch.object(tools_setup, "have", lambda n: str(target)),
          mock.patch.object(tools_setup, "_latest_tag", lambda repo: "2026.12.20"),
          mock.patch.object(tools_setup, "ytdlp_version", lambda exe: "2026.12.20"),
          mock.patch.object(tools_setup, "_install_ytdlp", lambda log=None, *a: fetched.append(1))):
        assert tools_setup.update_ytdlp_if_old(min_age=0) is False and len(fetched) == 2, "already the latest"

    # one tool that fails says why, not always "check your internet connection"
    for deno_there in (True, False):        # Deno comes too when it's missing (6.44.0); yt-dlp's own failure is still said
        with (mock.patch.object(tools_setup.paths, "IS_WIN", True), mock.patch.object(tools_setup.paths, "ensure_dirs", lambda: None),
              mock.patch.object(tools_setup, "have", lambda n, d=deno_there: "deno.exe" if (n == "deno" and d) else None),
              mock.patch.object(tools_setup, "get_deno", lambda *a, **k: None),
              mock.patch.object(tools_setup, "get_ytdlp", mock.Mock(side_effect=PermissionError("Access is denied")))):
            try:
                tools_setup.setup(["ytdlp"])
            except RuntimeError as e:
                assert "Access is denied" in str(e) and "internet" not in str(e), str(e)
            else:
                raise AssertionError("a failed update raised nothing")

print("PASSED: pinned FFmpeg download, checksums, shared/static installs that never mix, and unreadable folders skipped; "
      "the newest yt-dlp used, updated safely, and checked on its own")
