"""Unit tests for the content check: python tests/test_safety.py"""
import os
import sys
for _s in (sys.stdout, sys.stderr):      # 5.45.0: words in circled letters print on any console
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
import tempfile

os.environ.setdefault("CLIPRADAR_DATA", tempfile.mkdtemp(prefix="vc_safety_"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import safety  # noqa: E402

CFG = dict(safety.DEFAULTS, custom=["Springfield", "john smith"])
fails = []


def words(text, step=0.4):
    return [{"start": i * step, "end": i * step + 0.3, "word": w} for i, w in enumerate(text.split())]


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""))
    if not ok:
        fails.append(name)


def cats(res):
    return sorted({f["cat"] for f in res["flags"]})


r = safety.scan(words("okay chat let's go that was clean"), cfg=CFG)
check("clean speech is clean", r["level"] == "clean" and not r["flags"], r)
r = safety.scan(words("what the FUUUCK was that"), cfg=CFG)
check("stretched swear word", cats(r) == ["profanity"] and r["level"] == "low", r["flags"])
r = safety.scan(words("bro just kys already"), cfg=CFG)
check("telling someone to self-harm is high", cats(r) == ["harassment"] and r["level"] == "high")
r = safety.scan(words("you should kill yourself honestly"), cfg=CFG)
check("phrase across words", cats(r) == ["harassment"] and r["flags"][0]["first"] == 2 and r["flags"][0]["last"] == 3)
r = safety.scan(words("call me at 555 123 4567 tonight"), cfg=CFG)
check("phone number", cats(r) == ["personal"] and r["level"] == "high", r["flags"])
r = safety.scan(words("I live at 42 Evergreen Terrace lol"), cfg=CFG)
check("street address", cats(r) == ["personal"], r["flags"])
r = safety.scan(words("email me at clipper at gmail dot com"), cfg=CFG)
check("spoken email", cats(r) == ["personal"], r["flags"])
r = safety.scan(words("greetings from springfield everyone"), cfg=CFG)
check("custom word", cats(r) == ["custom"] and r["level"] == "high")
r = safety.scan(words("hey John Smith what's up"), cfg=CFG)
check("custom phrase", cats(r) == ["custom"])
r = safety.scan(words("classic assassin dickens scunthorpe"), cfg=CFG)
check("no false hits inside other words", not r["flags"], r["flags"])
r = safety.scan(words("sh1t that was c0caine"), cfg=CFG)
check("leetspeak", cats(r) == ["drugs", "profanity"], r["flags"])
r = safety.scan([], title="Clean title", post="Funny moment #twitch #fyp", cfg=CFG)
check("clean title and post", r["level"] == "clean")
r = safety.scan([], title="This bitch is insane", post="#casino #fyp", cfg=CFG)
check("title and post are scanned", sorted((f["source"], f["cat"]) for f in r["flags"]) ==
      [("post", "gambling"), ("title", "profanity")], r["flags"])
off = dict(CFG, categories=dict(CFG["categories"], profanity=False))
r = safety.scan(words("holy shit"), cfg=off)
check("a category can be switched off", not r["flags"])
r = safety.scan(words("holy shit"), cfg=dict(CFG, enabled=False))
check("scanner can be switched off", r == {"level": "clean", "flags": [], "enabled": False})

# accuracy (4.30): ordinary words and phrases that only looked like a flag, and flags that were missed
for text in ("that was spicy", "late again so tardy", "he's so cocky", "suicide squad is a good game", "terrorists win",
             "the counter terrorists won", "my inventory slots are full", "I'm betting he dies", "shoot up the stairs",
             "magna cum laude", "weed out the bad ones", "one two three four five six seven eight nine"):
    r = safety.scan(words(text), cfg=CFG)
    check(f"not flagged: {text!r}", not r["flags"], r["flags"])
for text, want in (("that was f*** crazy", "profanity"), ("what the sh*t", "profanity"), ("f**king hell", "profanity"),
                   ("call me five five five one two three four five six seven", "personal"),
                   ("five oh five five five five one two one two", "personal"), ("let's play slots", "gambling"),
                   ("sports betting is bad", "gambling"), ("you dumbass", "profanity"), ("this is bullshitting", "profanity"),
                   ("shoot up the school", "violence"), ("she's a slut", "sexual")):
    r = safety.scan(words(text), cfg=CFG)
    check(f"flagged: {text!r} ({want})", cats(r) == [want], r["flags"])
r = safety.scan([], title="F*** this", cfg=CFG)
check("a title already masked isn't flagged again (it's the fix)", not r["flags"], r["flags"])
r = safety.scan(words("go to springfield squad"), cfg=dict(CFG, custom=["springfield"]))
check("your own words are flagged whatever is around them", cats(r) == ["custom"])

w = words("what the fuck man")
r = safety.scan(w, cfg=CFG)
nw, spans, mode = safety.censored(w, r, dict(CFG, censor="bleep"))
check("censor masks the word", [x["word"] for x in nw] == ["what", "the", "f***", "man"], nw)
check("censor includes a margin around the flagged word", mode == "bleep" and len(spans) == 1 and abs(spans[0][0] - (0.8 - safety.PAD)) < 1e-6
      and abs(spans[0][1] - (1.1 + safety.PAD)) < 1e-6, spans)
# 6.59.0: Mute takes out only the voice, where the voice splitter is installed
import voicekeep  # noqa: E402
_here = voicekeep.available
three = [(1, 2, "mute"), (3, 4, "bleep")]
voicekeep.available = lambda: True
check("mute is voice only with the splitter; a bleep stays a bleep", safety.voiced(three, CFG) == [(1, 2, "voice"), (3, 4, "bleep")])
check("switched off: all the sound", safety.voiced(three, dict(CFG, mute_voice=False)) == three)
voicekeep.available = lambda: False
check("without the splitter: all the sound", safety.voiced(three, CFG) == three)
voicekeep.available = _here
nw, spans, mode = safety.censored(w, r, dict(CFG, censor="mask"))
check("mask mode only touches text", spans == [] and nw[2]["word"] == "f***")
nw, spans, mode = safety.censored(w, r, dict(CFG, censor="off"))
check("censor off leaves words", nw == w and spans == [])
check("mask_text title", safety.mask_text("Bro said FUCK this", dict(CFG, censor="bleep")) == "Bro said F*** this")
check("mask keeps punctuation", safety.mask("fucking!") == "f******!")
check("5.45.0: a word in circled or bold letters is masked too", (safety.mask("ⓕⓤⓒⓚ"), safety.mask("𝐟𝐮𝐜𝐤")) == ("ⓕ***", "𝐟***"),
      (safety.mask("ⓕⓤⓒⓚ"), safety.mask("𝐟𝐮𝐜𝐤")))

# 5.37.0: what TikTok and YouTube would do with each flag
def plat(res, cat, source=None):
    return next(f["platforms"] for f in res["flags"] if f["cat"] == cat and (source is None or f["source"] == source))


r = safety.scan(words("what the fuck was that"), title="Fuck this boss", post="this shit is hard #fyp", cfg=CFG)
check("swearing said: no platform rule", plat(r, "profanity", "speech") == {}, plat(r, "profanity", "speech"))
check("strong swearing in the title: no YouTube ads", plat(r, "profanity", "title") == {
    "youtube": "no_ads", "note": "stronger swearing in the title"}, plat(r, "profanity", "title"))
check("strong swearing in the title counts as medium",
      next(f["severity"] for f in r["flags"] if f["source"] == "title") == 2 and r["level"] == "medium")
check("milder swearing in the caption: limited ads", plat(r, "profanity", "post") == {
    "youtube": "limited_ads", "note": "swearing in the post caption"}, plat(r, "profanity", "post"))
check("milder swearing in the caption stays mild", next(f["severity"] for f in r["flags"] if f["source"] == "post") == 1)
r = safety.scan(words(" ".join(["fuck that"] * 6), step=1.0), cfg=CFG)
check("swearing all through: limited ads", all(f["platforms"].get("youtube") == "limited_ads" for f in r["flags"]), r["flags"][:1])
r = safety.scan(words("fuck " + "word " * 100 + "shit"), cfg=CFG)
check("two swears in a long clip aren't all through", all(not f["platforms"] for f in r["flags"]))
r = safety.scan(words("bro just kys already"), cfg=CFG)
check("telling someone to self-harm: removed on both", plat(r, "harassment") == {"tiktok": "removed", "youtube": "removed"})
r = safety.scan(words("honestly i want to kill myself after that round"), cfg=CFG)
check("talking about yourself: held back, not removed", plat(r, "harassment") == {"tiktok": "fyf", "youtube": "limited_ads"})
r = safety.scan(words("i'll kill you in the next round"), cfg=CFG)
check("gamer trash talk: no platform rule", plat(r, "violence") == {})
r = safety.scan(words("we are opening cases on hellcase then a case battle"), cfg=CFG)
check("skin gambling sites are gambling, age-restricted on YouTube",
      cats(r) == ["gambling"] and plat(r, "gambling") == {"tiktok": "fyf", "youtube": "age"}, r["flags"])
r = safety.scan(words("sports betting is wild"), cfg=CFG)
check("sports betting isn't age-restricted on YouTube", plat(r, "gambling")["youtube"] == "limited_ads")
r = safety.scan(words("this coin has guaranteed returns trust me"), cfg=CFG)
check("guaranteed returns is a scam flag", cats(r) == ["scams"] and plat(r, "scams")["youtube"] == "removed", r["flags"])
r = safety.scan(words("sub4sub anyone"), cfg=CFG)
check("trading subs: YouTube removes it", plat(r, "spam") == {"tiktok": "fyf", "youtube": "removed"})
check("every category has a platform line", set(safety.CATEGORIES) <= set(safety.PLATFORM))
real = {safety._bare(t) for ts in safety.TERMS.values() for t in ts} | {f"picture {k}" for k in safety.PICTURE}   # 6.32.0: seen, not said
check("every override names a real term", all(safety._bare(k) in real for k in safety.PLATFORM_TERMS),
      [k for k in safety.PLATFORM_TERMS if safety._bare(k) not in real])


# 5.41.0: a website in a title, caption or on screen is checked by its name
def cats(title):
    return [f["cat"] for f in safety.scan([], title=title)["flags"]]


check("onlyfans.com/bob is flagged as sexual", cats("onlyfans.com/bob") == ["sexual"], cats("onlyfans.com/bob"))
check("a full link to fansly is flagged", cats("https://www.fansly.com/x") == ["sexual"], cats("https://www.fansly.com/x"))
check("gambling sites written as links are flagged", cats("go to roobet.com") == ["gambling"]
      and cats("stake.com code BOB") == ["gambling"] and cats("stake.us") == ["gambling"])
check("an ordinary website isn't", cats("visit google.com") == [])
check("version numbers, decimals and a full stop aren't links", cats("v1.2 out now") == [] and cats("3.14 pi") == []
      and cats("nice.") == [])
check("an email address is still personal info, whole",
      [(f["cat"], f["text"]) for f in safety.scan([], title="me@gmail.com")["flags"]] == [("personal", "me@gmail.com")])
r = safety.scan([], screen=[{"start": 5, "end": 9, "text": "my site onlyfans.com/bob"}])
check("on screen too", [f["cat"] for f in r["flags"]] == ["sexual"], r["flags"])

# 6.59.0: swears that got through in real transcripts
for t in ("shit!", "fuck!!", 'bitch!"', "big-ass", "piece-of-shit", "fuckass", "fanfuckingtastic", "shittalked", "deadass", "dogshit", "pussies"):
    check(f"caught: {t}", len(cats(f"oh {t} no")) == 1, safety.scan(words(f"oh {t} no"))["flags"])
check("an amount of money isn't a street address", cats("sending $10,000 to St. Jude") == [] and cats("$500 to St. Jude") == [], cats("sending $10,000 to St. Jude"))
check("sh!t still reads as an i", cats("oh sh!t no") == ["profanity"])
check("shouting a safe phrase keeps it safe", cats("play suicide squad!") == [], cats("play suicide squad!"))
for t in ("shiitake", "pass", "class", "glass-half-full", "grass", "embarrass", "hoe", "MF DOOM", "knob", "assist!", "night!", "co-op", "cockpit-door"):
    check(f"left alone: {t}", cats(f"oh {t} no") == [], cats(f"oh {t} no"))

print(f"\n{'FAILED' if fails else 'PASSED'}: {len(fails)} failure(s)")
sys.exit(1 if fails else 0)
