"""The website in docs/: its release data follows the changelog, and every link inside it goes somewhere."""
import os
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]
import site_data  # noqa: E402
from version import VERSION  # noqa: E402

DOCS = ROOT / "docs"
PAGES = ["index.html", "timeline.html", "thanks.html"]
REPO = "https://github.com/allen1versonfr/ClipRadar/blob/main/"
failed = []


def check(ok, what):
    print(("[ok] " if ok else "[FAIL] ") + what)
    if not ok:
        failed.append(what)


data = (DOCS / "releases.js").read_text(encoding="utf-8")
check(data == site_data.build(), "releases.js follows the changelog (python scripts/site_data.py makes it again)")
check(f'"latest": "{VERSION}"' in data, "the newest version on the timeline is this one")
rel = site_data.releases((ROOT / "CHANGELOG.md").read_text(encoding="utf-8-sig"))
check(all(a[1] <= b[1] for a, b in zip(rel, rel[1:])), "every version is dated on or after the one before it")
check(site_data.day((5, 11, 0), "12/1/2026").month == 12 and site_data.day((6, 5, 0), "13/12/2026").month == 12,
      "both ways the changelog has written dates are read")

for name in PAGES:
    html = (DOCS / name).read_text(encoding="utf-8")
    missing = []
    for url in re.findall(r'(?:href|src)="([^"]+)"', html):
        if url.startswith(REPO):
            path = ROOT / url[len(REPO):].split("#")[0]
        elif url.startswith(("http:", "https:")):
            continue
        elif url.startswith("#"):
            if f'id="{url[1:]}"' not in html:
                missing.append(url)
            continue
        else:
            path = DOCS / url.split("#")[0]
        # the exact name: GitHub's site cares about capitals, Windows doesn't
        if not path.exists() or (path.is_file() and path.name not in os.listdir(path.parent)):
            missing.append(url)
    check(not missing, f"{name}: every link inside the site goes somewhere {missing or ''}")
    check(all('alt="' in img for img in re.findall(r"<img [^>]*>", html)), f"{name}: every picture has a description")
    check("\u2014" not in html, f"{name}: no em dashes")

# Nothing private in what people read: the site, the plans and notes, and the Markdown files at the top.
PRIVATE = {"an email address": r"[\w.+-]+@(?!users\.noreply\.)[\w-]+\.(?:com|net|org|me|co)\b",
           "a user folder": r"(?i)(?:[a-z]:[\\/]+|/[a-z]/|/)users[\\/]+(?!me\b|you\b|name\b|twitch\b)[a-z]\w+",
           "a key": r"ghp_\w{20}|github_pat_\w{20}|sk-[\w-]{20}|AKIA[0-9A-Z]{16}|BEGIN [A-Z ]*PRIVATE KEY"}
found = []
for path in [*ROOT.glob("*.md"), *(p for p in DOCS.rglob("*") if p.suffix in (".md", ".txt", ".html", ".js", ".css", ".svg"))]:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    if not path.name.startswith("OFL"):
        found += [f"{path.relative_to(ROOT)} has {what}" for what, rx in PRIVATE.items() if re.search(rx, text)]
check(not found, f"nothing private in the site or the docs {found or ''}")
check(re.search(PRIVATE["a user folder"], r"C:\Users\Somebody\code") and re.search(PRIVATE["an email address"], "a.b@example.com"),
      "the private check catches a user folder and an email address")

print("FAILED" if failed else "PASS")
sys.exit(bool(failed))
