"""
Every failure and error Clip Radar runs into, kept for fixing them later.

One JSON object per line in errors.jsonl, next to clipradar.log (Settings › Storage › Logs): when, which
version, where it happened (a download, a render, a live session, a request, the UI, a crash), the
message the person saw and the technical details (the traceback, FFmpeg's last lines). Secrets are
blanked and the home folder becomes ~, so the file can be attached to a bug report as it is.
clipradar.log is everything the app prints and starts over at 2 MB; this file only holds failures, so
they last far longer (5 MB, then one older file).

  record(where, message, detail="", exc=None, fingerprint=None, **context)   a failure (fingerprint: what a
                                                             page looked like, kept as JSON, studio_auto.fingerprint)
  exc(where, **context)                                      the exception being handled, printed and recorded
  recent(limit)                                              newest first, for Settings › About
  install()                                                  record crashes on any thread
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
import traceback
from typing import Optional

import paths

MAX_BYTES = 5_000_000
_lock = threading.Lock()
_count = {"session": 0}

_SECRET_KEY = re.compile(r"(?i)(?:^|[_-])(?:oauth|(?:access|refresh)?token|secret|authorization|password|credentials?|cookies?|api[_-]?key|signature|sessionid|access[_-]?code|setcookie|clientsecret)(?:$|[_-])")
_SECRET = re.compile(r"""(?i)(["']?(?:oauth|(?:access[_-]?|refresh[_-]?)?token|client[_-]?secret|authorization|password|api[_-]?key|(?:set-)?cookie|signature|sessionid|access[_-]?code)["']?\s*[:=]\s*)(?:"[^"]*"|'[^']*'|[^\s"'&,;]+)""")
_HEADER = re.compile(r"(?im)(\b(?:authorization|proxy-authorization|cookie|set-cookie)\s*:\s*)[^\r\n]+")
_URL = re.compile(r"""(?i)(?:https?|wss?|rtmp[s]?)://[^\s"'<>]+""")
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")


def redact(text: str) -> str:
    """Best-effort text redaction. No full URLs (signed links can hide credentials in paths)."""
    text = str(text or "")
    text = re.sub(r"""(?i)(--(?:oauth|cookies?|password|username|token|api-key|add-header|headers)(?:=|\s+))(?:"[^"]*"|'[^']*'|[^\s]+)""", r"\1***", text)
    text = re.sub(r"""(?i)(--oauth["']\s*,\s*["']|auth-token\s+)[^\s"']+""", r"\1***", text)
    text = _HEADER.sub(r"\1***", text)
    text = re.sub(r"(?i)\b(bearer|oauth)\s+[^\s\"']+", r"\1 ***", text)
    text = _SECRET.sub(r"\1***", text)
    text = _URL.sub("[URL redacted]", text)
    text = _JWT.sub("[JWT redacted]", text)
    text = re.sub(r"(?i)\b(?:gh[pousr]_[A-Za-z0-9_]{16,}|sk-[A-Za-z0-9_-]{16,})\b", "[key redacted]", text)
    home = os.path.expanduser("~")
    if len(home) > 3:
        for spelling in {home, home.replace("\\", "/")}:
            text = re.sub(re.escape(spelling), "~", text, flags=re.I)
    return re.sub(r"(?i)([A-Z]:[\\/]Users[\\/])[^\\/\s]+", r"\1~", text)


def clean(value, depth=0):
    """Recursively sanitize structured diagnostics and bound text/collection size."""
    if depth > 12:
        return "[depth limit]"
    if isinstance(value, dict):
        return {redact(str(k))[:160]: "***" if _SECRET_KEY.search(str(k)) else clean(v, depth+1)
                for k, v in list(value.items())[:250]}
    if isinstance(value, (tuple, list)):
        return [clean(v, depth+1) for v in value[:250]]
    if isinstance(value, str):
        return redact(value)[:32768]
    if isinstance(value, float):
        import math
        return value if math.isfinite(value) else None
    if value is None or isinstance(value, (bool, int)):
        return value
    return redact(str(value))[:1000]


def path() -> str:
    return str(paths.LOG_FILE.with_name("errors.jsonl"))


def _version() -> str:
    try:
        from version import VERSION
        return VERSION
    except Exception:
        return ""


FINGERPRINT_MAX = 20_000      # characters of JSON: a fingerprint bigger than this is left out


def record(where: str, message: str, detail: str = "", exc: Optional[BaseException] = None,
           fingerprint: Optional[dict] = None, **context) -> None:
    """Add a failure to the error log. Never raises: recording an error must not cause another."""
    try:
        e = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "version": _version(), "where": str(where),
             "message": redact(str(message or (type(exc).__name__ if exc else "error")))[:2000]}
        if exc is not None:
            e["type"] = type(exc).__name__
            tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
            detail = (str(detail) + "\n" if detail else "") + tb
        if detail:
            e["detail"] = redact(str(detail))[-32768:]
        ctx = {k: ("***" if _SECRET_KEY.search(k) else redact(str(v))[:2000]) for k, v in context.items() if v not in (None, "")}
        if ctx:
            e["context"] = ctx
        if isinstance(fingerprint, dict) and fingerprint:
            try:
                json.dumps(fingerprint, ensure_ascii=False)  # reject unsupported values
                fp = clean(fingerprint)
                if len(json.dumps(fp, ensure_ascii=False)) <= FINGERPRINT_MAX:
                    e["fingerprint"] = fp
            except (TypeError, ValueError):
                pass                                # recorded without it
        try:
            import diagnostics
            e["utc"] = diagnostics._utc()
            e["session"] = diagnostics.SESSION
            e["thread"] = threading.current_thread().name
            diagnostics.event("error_recorded", level="error", where=where, message=e["message"], context=ctx)
        except Exception:
            pass
        line = json.dumps(e, ensure_ascii=False) + "\n"
        p = path()
        with _lock:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            try:
                if os.path.getsize(p) > MAX_BYTES:
                    os.replace(p, p[:-len(".jsonl")] + ".old.jsonl")
            except OSError:
                pass
            with open(p, "a", encoding="utf-8") as f:
                f.write(line)
            _count["session"] += 1
    except Exception:
        pass


def exc(where: str, **context) -> None:
    """In an except block: print the traceback to clipradar.log as before, and record it here."""
    e = sys.exc_info()[1]
    traceback.print_exc()
    if e is not None:
        record(where, str(e) or type(e).__name__, exc=e, **context)


def recent(limit: int = 200) -> list:
    """The newest failures first (this file, then the older one)."""
    out: list = []
    p = path()
    for f in (p, p[:-len(".jsonl")] + ".old.jsonl"):
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                lines = fh.readlines()
        except OSError:
            continue
        for ln in reversed(lines):
            try:
                out.append(json.loads(ln))
            except ValueError:
                continue
            if len(out) >= limit:
                return out
    return out


def view(limit: int = 50) -> dict:
    """/api/errors: where the log is, how many this session, and the newest ones."""
    items = recent(limit)
    return {"path": path(), "folder": os.path.dirname(path()), "session": _count["session"], "items": items}


def install() -> None:
    """Record crashes nobody caught, on the main thread and every other one."""
    old = sys.excepthook

    def hook(t, v, tb):
        if not issubclass(t, KeyboardInterrupt):
            record("crash", str(v) or t.__name__, exc=v)
        old(t, v, tb)
    sys.excepthook = hook
    old_t = threading.excepthook

    def thook(args):
        if args.exc_type is not SystemExit and args.exc_value is not None:
            record("crash", str(args.exc_value) or args.exc_type.__name__, exc=args.exc_value,
                   thread=getattr(args.thread, "name", ""))
        old_t(args)
    threading.excepthook = thook
