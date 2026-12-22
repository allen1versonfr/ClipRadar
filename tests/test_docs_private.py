"""Nothing private (email addresses, user folders, keys) in the docs, the plans or the Markdown files at the top."""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
failed = []


def check(ok, what):
    print(("[ok] " if ok else "[FAIL] ") + what)
    if not ok:
        failed.append(what)


PRIVATE = {"an email address": r"[\w.+-]+@(?!users\.noreply\.)[\w-]+\.(?:com|net|org|me|co)\b",
           "a user folder": r"(?i)(?:[a-z]:[\\/]+|/[a-z]/|/)users[\\/]+(?!me\b|you\b|name\b|twitch\b)[a-z]\w+",
           "a key": r"ghp_\w{20}|github_pat_\w{20}|sk-[\w-]{20}|AKIA[0-9A-Z]{16}|BEGIN [A-Z ]*PRIVATE KEY"}
TEXT = (".md", ".txt", ".html", ".js", ".css", ".svg", ".py", ".mjs")
found = []
for path in [*ROOT.glob("*.md"), *(p for p in (ROOT / "docs").rglob("*") if p.suffix in TEXT)]:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    found += [f"{path.relative_to(ROOT)} has {what}" for what, rx in PRIVATE.items() if re.search(rx, text)]
check(not found, f"nothing private in the docs {found or ''}")
check(re.search(PRIVATE["a user folder"], r"C:\Users\Somebody\code") and re.search(PRIVATE["an email address"], "a.b@example.com"),
      "the check catches a user folder and an email address")

print("FAILED" if failed else "PASS")
sys.exit(bool(failed))
