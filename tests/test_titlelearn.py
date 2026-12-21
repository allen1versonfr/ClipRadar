"""
Titles and post captions that learn from how you change them (5.23.0, titlelearn.py): each clip you keep is compared
with what Clip Radar wrote for it, and once there are enough, new titles and captions are written your way.

  python tests/test_titlelearn.py
"""

from __future__ import annotations

import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_titlelearn_")
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import titlelearn  # noqa: E402
import titles  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def gen(i, quote="", viewer="", template="Chat lost it at this"):
    """What Clip Radar wrote for a clip: the title it gave (the template, or the quote), title B, the caption."""
    a = quote or template
    return {"title": a, "shown_title": a, "title_a": a, "title_b": f"Jason had chat crying {i}", "title_b_named": True,
            "titles": [a, f"Jason had chat crying {i}", "This one broke chat", template] + ([viewer] if viewer else []),
            "title_src": {"said": quote, "viewer": viewer, "chat": ""},
            "description": f'"{quote or "No way"}" 😂 Who laughed first? (jason on Twitch)'}


def info(quote="", viewer=""):
    """titles.generate's answer for a new clip."""
    a = quote or "Chat lost it at this"
    return {"title": a, "title_a": a, "title_b": "Jason had chat crying", "title_b_named": True,
            "titles": [a, "Jason had chat crying", "This one broke chat"] + ([viewer] if viewer else []),
            "description": f'"{quote or "No way"}" 😂 Who laughed first? (jason on Twitch)', "hashtags": ["#twitch"],
            "post": "x\n\n#twitch", "quote": quote, "viewer_title": viewer, "chat_title": ""}


# ---- nothing learned until there's enough
check("nothing learned at first: titles as written", titlelearn.style("jason") is None and titlelearn.apply(info(), "jason") == info())
check("helpers: casing and the caption without its hashtags", titlelearn.casing("NO WAY BRO") == "upper"
      and titlelearn.casing("no way bro") == "lower" and titlelearn.casing("No way") == ""
      and titlelearn.body_of("Hi there 😂\n\n#twitch #fyp") == "Hi there 😂")

# ---- a clipper who writes in capitals with 💀, no ! at the end, never keeps "Chat lost it at this", and cuts the
#      question and whose stream from captions
for i in range(4):
    titlelearn.record("jason", f"k{i}", gen(i), title=f"JASON GOT COOKED {i} 💀", post=f"no way {i} 😂\n\n#twitch")
check("4 clips: not yet (5 needed)", titlelearn.style("jason") is None and titlelearn.summary()["need"] == 1, titlelearn.summary())
titlelearn.record("jason", "k4", gen(4), title="JASON GOT COOKED AGAIN 💀", post="no way again 😂\n\n#twitch")
st = titlelearn.style("jason")
check("5 clips: how you write titles is learned", st and st["case"] == "upper" and st["emoji"] == "💀", st)
check("a ready-made title replaced every time isn't given again", st and "chat lost it at this" in st["dislike"], st)
check("captions: the question and whose stream left out, as you do", st and st["drop_question"] and st["drop_credit"] and st["drop_quotes"], st)
new = titlelearn.apply(info(), "jason")
check("a new clip's title: not the one you always replace, properly capitalized, with your emoji",
      new["title"] == "Jason had chat crying 💀" or new["title"] == "This one broke chat 💀", new["title"])
check("its caption: no question, no '(jason on Twitch)', no quote marks, properly capitalized",
      new["description"] == "No way 😂", new["description"])
check("the hashtags stay on the post", new["post"].endswith("#twitch") and new["post"].startswith("No way 😂"), new["post"])
s = titlelearn.summary("jason")
check("Settings says what it learned, in words", s["edits"] == 5 and any("💀" in x for x in s["learned"])
      and any("question" in x for x in s["learned"]), s)

# ---- a line said on stream is never "disliked": only ready-made titles are
titlelearn.forget()
for i in range(6):
    titlelearn.record("kai", f"q{i}", gen(i, quote="Kai got smacked"), title="Kai got smacked", post="Kai got smacked")
st = titlelearn.style("kai")
check("titles you keep as they are: nothing to change", st and not st["dislike"] and not st["case"] and not st["emoji"], st)
check("a caption that's the title, every time: captions are the title", st and st["caption_title"], st)
check("and that's what a new clip gets", titlelearn.apply(info(quote="He fell off the roof"), "kai")["description"] == "He fell off the roof")

# ---- the kind of title you go with
titlelearn.forget()
for i in range(6):
    g = gen(i, quote="I think there's something wrong wait", viewer=f"KAI GOT SMACKED {i}")
    titlelearn.record("kai", f"v{i}", g, title=f"KAI GOT SMACKED {i}")
st = titlelearn.style("kai")
check("you go with what viewers called their clips: learned", st and st["prefer"] == ["viewer"], st)
new = titlelearn.apply(info(quote="Oh my god what", viewer="TKO"), "kai")
check("so a new clip's title is viewers' when there is one", new["title"].startswith("TKO"), new["title"])
titlelearn.forget()
for i in range(6):
    titlelearn.record("kai", f"b{i}", gen(i), title=f"Jason had chat crying {i}")
check("you pick title B: new clips start with B", titlelearn.style("kai")["pick_b"]
      and titlelearn.apply(info(), "kai")["title"] == "Jason had chat crying")

# ---- per streamer, once that streamer has enough; everyone together until then
titlelearn.forget()
for i in range(6):
    titlelearn.record("loud", f"l{i}", gen(i), title=f"LOUD {i}")
check("another streamer with too few of their own: everyone's habits", (titlelearn.style("quiet") or {}).get("case") == "upper")
for i in range(6):
    titlelearn.record("quiet", f"s{i}", gen(i), title=f"quiet one {i}")
check("with enough of their own: theirs", titlelearn.style("quiet")["case"] == "lower" and titlelearn.style("loud")["case"] == "upper")

# ---- a caption changed later (Exports) updates the same clip
titlelearn.record("quiet", "s0", {}, post="changed later\n\n#x")
r = next(x for x in titlelearn._load()["records"] if x["key"] == "s0")
check("a caption changed in Exports updates that clip's record", r["caption"] == "changed later" and r["title"] == "quiet one 0", r)
titlelearn.record("quiet", "unknown", {}, post="nothing to compare with")
check("a caption for a clip nothing was written for isn't learned from", not any(x["key"] == "unknown" for x in titlelearn._load()["records"]))

# ---- off, forget, kept on disk
titlelearn._cache.clear()
check("kept on disk, back after a restart", titlelearn.summary()["edits"] == 12, titlelearn.summary())
titlelearn.set_enabled(False)
check("turned off: titles as written, and nothing more learned", titlelearn.style("quiet") is None
      and titlelearn.apply(info(), "quiet") == info())
titlelearn.record("quiet", "z", gen(1), title="x")
check("(nothing recorded while off)", titlelearn.summary()["edits"] == 12)
titlelearn.set_enabled(True)
check("Forget clears it", titlelearn.forget()["edits"] == 0 and titlelearn.style("quiet") is None)

# ---- with titles.generate itself
words = [{"start": 1.0 + i * 0.3, "end": 1.2 + i * 0.3, "word": w} for i, w in enumerate("oh my god he fell off the roof".split())]
chat = ["LMAO", "lmao", "LMFAO", "hahaha", "KEKW", "lol", "LMAO"] * 3
for i in range(6):
    g = titles.generate(words, chat, peak_rel=2.0, streamer="jason")
    titlelearn.record("jason", f"g{i}", dict(g, shown_title=g["title"]), title=g["title"].upper() + " 💀", post=g["title"].upper())
g = titlelearn.apply(titles.generate(words, chat, peak_rel=2.0, streamer="jason"), "jason")
check("with real titles: the next one comes out your way", g["title"][0].isupper() and not g["title"].isupper() and g["title"].endswith("💀"), g["title"])

print(f"\n{len(failures)} failed" if failures else "\nall passed")
sys.exit(1 if failures else 0)
