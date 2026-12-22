"""Takes the mock-up pictures: python shoot.py [chromium path]. Needs Playwright."""
import pathlib
import sys

from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
SIZES = {"moments-small": (1024, 680)}
with sync_playwright() as p:
    b = p.chromium.launch(**({"executable_path": sys.argv[1]} if len(sys.argv) > 1 else {}))
    for f in sorted(HERE.glob("*.html")):
        w, h = SIZES.get(f.stem, (1440, 900))
        pg = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=2)
        pg.on("pageerror", lambda e, n=f.stem: print("error in", n, e))
        pg.goto(f.as_uri())
        pg.evaluate("document.fonts.ready")
        pg.wait_for_timeout(150)
        pg.screenshot(path=str(HERE.parent / f"{f.stem}.png"))
        print(f.stem, "overflow", pg.evaluate("[document.documentElement.scrollWidth - innerWidth, document.querySelector('main').scrollHeight - document.querySelector('main').clientHeight]"))
