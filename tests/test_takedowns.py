"""
Learning from posts that were taken down (5.28.0, takedowns.py), and the content check's TikTok-rule kinds of flag.

  python tests/test_takedowns.py
"""
import os
import sys
import tempfile
import time

os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_takedowns_")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import performance as P  # noqa: E402
import safety  # noqa: E402
import takedowns as T  # noqa: E402

fails = []
NOW = time.time()
DAY = 86400


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""))
    if not ok:
        fails.append(name)


def words(text):
    return [{"start": i * 0.4, "end": i * 0.4 + 0.3, "word": w} for i, w in enumerate(text.split())]


def cats(text, cfg=None):
    return sorted({f["cat"] for f in safety.scan(words(text), cfg=cfg or dict(safety.DEFAULTS))["flags"]})


# ---------------------------------------------------------------- TikTok's rules (Community Guidelines, Aug 2026)
safety._compiled.clear()
check("a dangerous challenge", cats("chat should I do the blackout challenge") == ["dangerous"])
check("subway surfing", cats("he was subway surfing on the A train") == ["dangerous"])
check("disordered eating", cats("pro ana tips thinspo") == ["eating"])
check("follow for follow is spam", cats("follow for follow guys") == ["spam"])
check("asking for money off TikTok is a scam", cats("just cashapp me twenty bucks") == ["scams"])
check("free robux is a scam", cats("free robux in my bio") == ["scams"])
check("hate group slogans", cats("he typed sieg heil in chat") == ["extremism"])
check("1488 is a hate number", cats("his gamertag had 1488 in it") == ["extremism"])
check("algospeak self-harm is flagged", cats("i want to unalive myself") == ["harassment"])
check("doxxing is harassment", cats("they doxxed him live") == ["harassment"])
check("pills by name", cats("he took a percocet") == ["drugs"])
check("asking for pictures is sexual", cats("send me pics") == ["sexual"])
check("a real ghost gun is flagged", cats("he built a ghost gun") == ["violence"])
# what streams say all the time stays plain
for plain in ("gift me a sub please", "nice shot with the sniper rifle", "I lean around the corner",
              "send pics of your setup", "we talked about hitler in history class", "the fire was crazy",
              "follow me on twitch", "use my code for ten percent off", "that clutch was insane"):
    check(f"plain talk isn't flagged: {plain!r}", cats(plain) == [], cats(plain))
info = {c["key"]: c for c in safety.public_config()["category_info"]}
check("every kind of flag has its explanation", all(c["hint"] for c in info.values()), [k for k, c in info.items() if not c["hint"]])
check("the new kinds are in Settings", {"dangerous", "eating", "spam", "scams", "extremism", "learned"} <= set(info))

# ---------------------------------------------------------------- Studio's status on a post
check("Studio: a violation is removed", T.status_of("Clip title 1.2K views Violation · See details") == "removed")
check("Studio: community guidelines is removed", T.status_of("Removed for violating Community Guidelines") == "removed")
check("Studio: not eligible for For You is held back", T.status_of("Not eligible for For You feed") == "restricted")
check("Studio: age-restricted is held back", T.status_of("Age-restricted 340 views") == "restricted")
check("Studio: an ordinary row says nothing", T.status_of("He really thought that would work 3.4K views Public") == "")


# ---------------------------------------------------------------- learning
def post(i, said, *, verdict="", why="", flags=(), age=5, state="done"):
    p = {"platform": "tiktok", "video_id": str(7700000000000000000 + i), "state": state, "posted_at": NOW - age * DAY,
         "snaps": [{"views": 1000, "t": NOW}], "clip": {"said": said, "title": "", "post": "",
                                                       "flags": [list(f) for f in flags]}}
    if verdict:
        p["takedown"] = {"verdict": verdict, "why": why, "how": "you"}
    return p


kept = [post(i, f"chat that was the craziest round ever number {i} gg") for i in range(6)]
down1 = post(10, "yo check out shadyskins dot gg for free cases", verdict="removed", flags=[("gambling", "case opening site~")])
down2 = post(11, "everyone go to shadyskins right now", verdict="removed", flags=[("gambling", "gambl*")])
got = T.learn(kept + [down1, down2], NOW)
check("a word in 2 taken-down posts and no kept ones is learned", any(w["term"] == "shadyskins" for w in got["words"]), got["words"])
check("words the kept posts say too aren't learned", not any(w["term"] in ("chat", "round") for w in got["words"]))
check("ordinary words aren't learned", not any(w["term"] in ("right", "now", "everyone") for w in got["words"]), got["words"])
check("a kind of flag in 2 taken-down posts counts more serious", got["bumps"].get("gambling") == 2, got["bumps"])
got1 = T.learn(kept + [down1], NOW)
check("one taken-down post teaches nothing", not got1["words"] and not got1["bumps"], got1)
got_few = T.learn(kept[:2] + [down1, down2], NOW)
check("no words without enough kept posts to compare with", not got_few["words"] and got_few["bumps"], got_few)
mine = [dict(down1, takedown={"verdict": "mine"}), dict(down2, takedown={"verdict": "mine"})]
check("posts you deleted yourself aren't learned from", T.learn(kept + mine, NOW)["removed"] == 0)
check("a word you said to forget isn't learned", not any(w["term"] == "shadyskins"
                                                         for w in T.learn(kept + [down1, down2], NOW, ["ShadySkins"])["words"]))
# the reason the site gave counts twice
d3 = post(12, "whatever", verdict="removed", why="drugs")
d4 = post(13, "something else", verdict="restricted")
check("the reason given counts twice, so one post with it is enough", T.learn(kept + [d3, d4], NOW)["bumps"].get("drugs") == 1)
# a kind of flag most kept posts had too isn't to blame
common = [post(20 + i, "fuck yeah", flags=[("profanity", "fuck~")]) for i in range(20)]
swore = [post(30 + i, "fuck that", verdict="removed", flags=[("profanity", "fuck~")]) for i in range(2)]
check("a kind of flag that's everywhere in kept posts isn't bumped", "profanity" not in T.learn(common + swore, NOW)["bumps"])
check("a young post isn't counted as kept yet", T.learn([post(40, "x", age=1)], NOW)["kept"] == 0)

# ---------------------------------------------------------------- through performance.json and the content check
P.reset_cache()
d = P._load()
for i, p in enumerate(kept + [down1, down2]):
    d["posts"][f"tiktok:{p['video_id']}"] = p
P._save()
T.reset()
safety._compiled.clear()
cfg = dict(safety.DEFAULTS)
r = safety.scan(words("go to shadyskins for cases"), cfg=cfg)
check("a learned word is flagged as like a taken-down post", [f["cat"] for f in r["flags"]] == ["learned"] and r["level"] == "medium", r)
r = safety.scan(words("this casino is crazy"), cfg=cfg)
check("a bumped kind of flag counts one step more serious", r["flags"] and r["flags"][0]["severity"] == 2 and r["flags"][0]["learned"] == 2, r)
check("...and isn't left out by Skip mild any more",
      safety.scan(words("this casino is crazy"), cfg=dict(cfg, sensitivity="skip_mild"))["flags"])
sig_on = safety.rules_sig(cfg)
off = dict(cfg, learn_takedowns=False)
check("switched off: nothing learned is used", not safety.scan(words("go to shadyskins"), cfg=off)["flags"]
      and safety.scan(words("this casino"), cfg=off)["flags"][0]["severity"] == 1)
check("what it learned doesn't bring back flags you dismissed (their rules stay the same)", safety.rules_sig(off) == sig_on)
pc = safety.public_config()
check("Settings shows what it learned", pc["taught"]["removed"] == 2 and any(w["term"] == "shadyskins" for w in pc["taught"]["words"])
      and any(b["key"] == "gambling" for b in pc["taught"]["bumps"]), pc["taught"])
safety.save_config({"unlearn": ["shadyskins"]})
T.reset()
check("Forget: the word isn't flagged any more", not safety.scan(words("go to shadyskins"))["flags"])
safety.save_config({"unlearn": []})

# set_takedown and the post's view
k = f"tiktok:{kept[0]['video_id']}"
v = P.set_takedown(k, "restricted", "spam")
check("marking a post held back, with the reason", v["takedown"]["verdict"] == "restricted" and v["takedown"]["why"] == "spam")
check("deleted by you keeps no reason", P.set_takedown(k, "mine", "spam")["takedown"]["why"] == "")
check("none: forgotten", P.set_takedown(k, "")["takedown"] is None)
for bad in (("nope", ""),):
    try:
        P.set_takedown(k, *bad)
        check("a made-up verdict is refused", False)
    except ValueError:
        check("a made-up verdict is refused", True)
try:
    P.set_takedown("tiktok:1", "removed")
    check("an unknown post is refused", False)
except ValueError:
    check("an unknown post is refused", True)

# a post kept its clip's words, caption and flags
it = {"id": "i1", "title": "T", "start": 0, "end": 20, "said": "what it said", "post": "caption #fyp",
      "safety": {"flags": [{"cat": "spam", "term": "f4f"}, {"cat": "spam", "term": "f4f"}]}}
ci = P.clip_info(it)
check("a post keeps what the clip said, its caption and its flags", ci["said"] == "what it said" and ci["post"] == "caption #fyp"
      and ci["flags"] == [("spam", "f4f")], ci)

# Studio's list marks a post, and leaves alone one you've answered for
P.ITEMS = lambda: []
key2 = f"tiktok:{kept[1]['video_id']}"
rows = [{"id": kept[1]["video_id"], "url": f"https://www.tiktok.com/@me/video/{kept[1]['video_id']}", "at": NOW - 5 * DAY,
         "caption": "a clip", "status_text": "a clip 1.1K views Not eligible for For You"},
        {"id": kept[2]["video_id"], "url": f"https://www.tiktok.com/@me/video/{kept[2]['video_id']}", "at": NOW - 5 * DAY,
         "caption": "b", "status_text": "b Violation"}]
P.set_takedown(f"tiktok:{kept[2]['video_id']}", "mine")
res = P.from_studio("tiktok", rows, items=[], now=NOW)
d = P._load()
check("Studio's list: not eligible for For You marks it held back",
      (d["posts"][key2].get("takedown") or {}).get("verdict") == "restricted" and d["posts"][key2]["takedown"]["how"] == "studio")
check("Studio's list doesn't overrule what you said", d["posts"][f"tiktok:{kept[2]['video_id']}"]["takedown"]["verdict"] == "mine")
check("Find links says how many it marked", res.get("flagged") == 1, res)
rows[0]["status_text"] = "a clip 1.1K views"
P.from_studio("tiktok", rows, items=[], now=NOW)
check("held back no more on Studio's list: unmarked", not P._load()["posts"][key2].get("takedown"))
# a caption saying "removed" isn't a removal
d["posts"][key2]["clip"]["title"] = "Removed from the lobby"
rows[0]["status_text"] = "Removed from the lobby 3K views"
P.from_studio("tiktok", rows, items=[], now=NOW)
check("a post's own caption saying removed isn't read as removed", not P._load()["posts"][key2].get("takedown"))

print(f"\n{'FAILED' if fails else 'PASSED'}: {len(fails)} failure(s)")
sys.exit(1 if fails else 0)
