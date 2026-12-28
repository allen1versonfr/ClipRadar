"""
Deno for yt-dlp (6.44.0), so YouTube offers its HD versions:

  - get_deno puts deno.exe (and nothing else from the zip) in the tools folder, and checks Deno's published
    SHA-256 when there is one: a download that doesn't match is refused and nothing is installed
  - Update downloader (setup(["ytdlp"])) also fetches Deno when it's missing, and not when it's there
  - on_path puts Deno's folder at the front of PATH once, so the yt_dlp module and yt-dlp.exe find it
  - ensure fetches it only on Windows, never raises for a failed download, and waits before trying again
  - opening a YouTube link asks for Deno before the link check; a Twitch link doesn't

  python tests/test_jsruntime.py
"""

from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import zipfile
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import jsruntime  # noqa: E402
import paths  # noqa: E402
import tools_setup  # noqa: E402

ZIP_BYTES: dict = {}


def deno_zip(path: str) -> str:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("deno.exe", b"deno binary")
        z.writestr("README.md", "readme")
    return path


with tempfile.TemporaryDirectory() as td:
    out = Path(td, "tools")
    src_zip = deno_zip(os.path.join(td, "src.zip"))
    good = hashlib.sha256(open(src_zip, "rb").read()).hexdigest()

    def fake_download(url, dest, progress=lambda x: None, check=lambda: None):
        assert url == tools_setup.DENO_ZIP, url
        with open(src_zip, "rb") as a, open(dest, "wb") as b:
            b.write(a.read())
        return dest

    with mock.patch.object(paths, "TOOLS_WRITE", out), mock.patch.object(tools_setup, "download", fake_download):
        # the published checksum matches: deno.exe alone lands in the tools folder
        with mock.patch.object(tools_setup, "_published_sha256", lambda url: good):
            tools_setup.get_deno()
        assert sorted(os.listdir(out)) == ["deno.exe"], os.listdir(out)
        assert (out / "deno.exe").read_bytes() == b"deno binary"

        # a checksum that doesn't match: refused, the installed one is left as it was
        (out / "deno.exe").write_bytes(b"older deno")
        with mock.patch.object(tools_setup, "_published_sha256", lambda url: "0" * 64):
            try:
                tools_setup.get_deno()
            except RuntimeError as e:
                assert "checksum" in str(e), e
            else:
                raise AssertionError("a Deno download that didn't match its checksum was installed")
        assert (out / "deno.exe").read_bytes() == b"older deno"

        # no published checksum: installed as it came, and the log says so
        said = []
        with mock.patch.object(tools_setup, "_published_sha256", lambda url: ""):
            tools_setup.get_deno(said.append)
        assert (out / "deno.exe").read_bytes() == b"deno binary"
        assert any("checksum" in m for m in said), said

# the published checksum is read from Deno's .sha256sum file, in either format it's written in
for text in (f"{'ab' * 32}  deno-x86_64-pc-windows-msvc.zip\n", f"Hash : {'AB' * 32}\n"):
    class R:
        def __init__(self, t):
            self.t = t.encode()

        def read(self, n=-1):
            return self.t

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    with mock.patch.object(tools_setup.urllib.request, "urlopen", lambda req, timeout=0, context=None, t=text: R(t)):
        assert tools_setup._published_sha256(tools_setup.DENO_ZIP) == "ab" * 32
with mock.patch.object(tools_setup.urllib.request, "urlopen", mock.Mock(side_effect=OSError("404"))):
    assert tools_setup._published_sha256(tools_setup.DENO_ZIP) == ""

# Update downloader fetches Deno only when it's missing
ran = []
fns = {k: (lambda k: (lambda *a, **kw: ran.append(k)))(k) for k in ("ffmpeg", "twitchdownloader", "ytdlp", "deno")}
with (mock.patch.object(paths, "IS_WIN", True), mock.patch.object(paths, "ensure_dirs", lambda: None),
      mock.patch.multiple(tools_setup, get_ffmpeg=fns["ffmpeg"], get_twitchdownloader=fns["twitchdownloader"],
                          get_ytdlp=fns["ytdlp"], get_deno=fns["deno"], status=lambda: {})):
    with mock.patch.object(tools_setup, "have", lambda name: None):
        tools_setup.setup(["ytdlp"])
    assert ran == ["ytdlp", "deno"], ran
    ran.clear()
    with mock.patch.object(tools_setup, "have", lambda name: "C:/tools/deno.exe" if name == "deno" else None):
        tools_setup.setup(["ytdlp"])
    assert ran == ["ytdlp"], ran
    ran.clear()
    with mock.patch.object(tools_setup, "have", lambda name: None):
        tools_setup.setup(["ffmpeg"])
    assert ran == ["ffmpeg"], ran

# on_path: Deno's folder goes first on PATH, once; no Deno, PATH is left alone
with tempfile.TemporaryDirectory() as td:
    exe = os.path.join(td, "deno.exe")
    with (mock.patch.object(jsruntime, "deno", lambda: exe), mock.patch.dict(os.environ, {"PATH": "/usr/bin"}),
          mock.patch.dict(jsruntime._state, {"path_added": "", "failed_at": 0.0})):
        assert jsruntime.on_path() == exe
        assert os.environ["PATH"].split(os.pathsep) == [td, "/usr/bin"], os.environ["PATH"]
        jsruntime._state["path_added"] = ""
        jsruntime.on_path()                         # already on PATH: not added twice
        assert os.environ["PATH"].split(os.pathsep) == [td, "/usr/bin"], os.environ["PATH"]
    with (mock.patch.object(jsruntime, "deno", lambda: None), mock.patch.dict(os.environ, {"PATH": "/usr/bin"})):
        assert jsruntime.on_path() is None and os.environ["PATH"] == "/usr/bin"

# ensure: only Windows downloads; a failure is logged, not raised, and isn't retried straight away
got = []
with (mock.patch.object(jsruntime, "deno", lambda: None), mock.patch.dict(jsruntime._state, {"failed_at": 0.0}),
      mock.patch.object(tools_setup, "get_deno", lambda *a, **k: got.append(1))):
    with mock.patch.object(paths, "IS_WIN", False):
        assert jsruntime.ensure() is None and got == []
    with mock.patch.object(paths, "IS_WIN", True):
        jsruntime.ensure()
        assert got == [1]
with (mock.patch.object(jsruntime, "deno", lambda: None), mock.patch.object(paths, "IS_WIN", True),
      mock.patch.dict(jsruntime._state, {"failed_at": 0.0})):
    said, tries = [], []

    def fail(*a, **k):
        tries.append(1)
        raise RuntimeError("no internet")
    with mock.patch.object(tools_setup, "get_deno", fail):
        assert jsruntime.ensure(said.append) is None
        assert jsruntime.ensure(said.append) is None
    assert tries == [1], tries
    assert any("fewer formats" in m for m in said), said

# opening a link: YouTube asks for Deno before the link check, Twitch doesn't
import acquire  # noqa: E402

for link, wants in (("https://www.youtube.com/watch?v=dQw4w9WgXcQ", True), ("https://www.twitch.tv/videos/123456789", False)):
    order = []

    class Stop(Exception):
        pass

    def probe(*a, **k):
        order.append("probe")
        raise Stop()                                # nothing past the link check runs (no network)
    with tempfile.TemporaryDirectory() as td:
        with (mock.patch.object(jsruntime, "ensure", lambda *a, **k: order.append("deno")),
              mock.patch.object(acquire, "probe_url", probe)):
            try:
                acquire.acquire(link, td)
            except Stop:
                pass
    assert ("deno" in order) == wants, (link, order)
    if wants:
        assert order[:2] == ["deno", "probe"], order

print("PASSED: Deno fetched and checked, added on Update downloader only when missing, put on PATH once, "
      "never fatal, and asked for by YouTube links only")
