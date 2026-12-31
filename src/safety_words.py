"""
Word lists for the content check (safety.py).

Syntax of a term:
  word        that word (letters may be stretched: "fuuuck")
  word~       plus common endings (s, es, ed, er, ers, ing, in, y, z)
  word*       anything starting with it
  two words   a phrase, matched across consecutive spoken words
  term:N      overrides the category's severity (1 low, 2 medium, 3 high)

NOT_FLAGGED lists ordinary words a term's endings would otherwise catch ("spicy" isn't a slur, "cocky"
isn't sexual). SAFE_PHRASES are phrases that make a flagged word harmless ("suicide squad", "terrorists
win"): a word inside one of them isn't flagged.

Hate slurs are stored ROT13-encoded so this file doesn't read as a wall of slurs;
safety.py decodes them when it loads.
"""

TERMS = {
    "slurs_rot13": [
        "avttre~", "avttn~", "snttbg~", "snt~", "ergneq~", "gneq~", "genaal~", "puvax~", "fcvp~", "xvxr~",
        "jrgonpx~", "tbbx~", "ornare~", "enturnq~", "gbjryurnq~", "qlxr~", "pbba", "cnxv~", "avttnu~", "avtn~",
    ],
    "harassment": [
        "kill yourself", "kill urself", "kill your self", "kys", "go die", "neck yourself", "hang yourself",
        "kill myself", "suicide", "suicidal", "self harm", "cut myself", "end my life", "an hero",
        # 5.28.0: TikTok's own rules (Aug 2026). "Algospeak" spellings people use to get past TikTok's filter, which
        # TikTok reads the same way; doxxing and swatting are harassment there
        "unalive myself", "unalive yourself", "unalive urself", "unalive your self", "sewer slide", "kms:2",
        "dox~", "doxx~", "swatting", "swatted:2",
    ],
    "violence": [
        "i'll kill you:1", "ill kill you:1", "i will kill you:1", "gonna kill you:1", "shoot up the school",
        "shoot up a school", "shoot up my school", "shoot up the place", "school shooting",
        "mass shooting", "bomb threat", "behead*", "terrorist~", "terrorism", "massacre", "genocide", "murder~:1",
        "stab you", "rape~:3", "rapist~:3",
        # 5.28.0: selling or making real weapons (a game's guns aren't flagged)
        "ghost gun~", "3d printed gun~", "gun for sale", "selling guns", "buy a gun off",
    ],
    "sexual": [
        "porn*", "onlyfans", "fansly", "nude~", "naked:1", "horny", "cum", "cumming", "boobs", "tits", "titties", "dildo~",
        "blowjob~", "handjob~", "masturbat*", "cock~", "pussy", "pussies", "penis", "vagina", "sexting", "nsfw", "hentai",
        "send nudes", "strip club", "milf~", "orgasm~", "erection", "jerk off", "jerking off", "whore~", "slut~",
        # 5.28.0: TikTok removes asking for pictures and sextortion outright, and sends people off to OnlyFans
        "only fans", "send me pics", "send pics", "sextortion:3", "corn star~",
    ],
    "drugs": [
        "cocaine", "heroin", "meth", "methamphetamine", "fentanyl", "ketamine", "mdma", "ecstasy", "lsd",
        "shrooms", "xanax", "get high", "getting high", "weed", "marijuana", "smoke weed", "crack cocaine",
        # 5.28.0: pills and slang TikTok's "regulated goods" rule catches (not "lean" or "molly": ordinary words)
        "percocet~", "percs", "oxycodone", "oxycontin", "adderall", "codeine", "dmt", "pcp", "magic mushroom~",
        "acid trip~", "thc cart~", "dab pen~", "edible~:1", "nitrous", "crystal meth", "the plug sells",
    ],
    "profanity": [
        "fuck~", "motherfuck*", "fck~", "shit~", "bullshit~", "bitch~", "asshole~", "bastard~", "dick", "dicks",
        "dickhead~", "cunt~:2", "piss~", "pissed", "wanker~", "twat~", "bollocks", "prick~", "dumbass~", "jackass~",
        "dipshit~", "shithead~", "shitshow", "fuckboy~", "batshit",
        "damn~", "goddamn*", "ass", "asses", "fucking", "fuckin", "fukin", "fuk~", "shitty", "motherfucker~",
        # 6.59.0: run together with another word ("fuckass", "fanfuckingtastic", "shittalked"), and spellings that got
        # through in real transcripts. Not "hoe" (a tool in games), "mf" (MF DOOM), "knob" or "crap"
        "*fuck*", "shit*", "bitch*", "biatch~", "horseshit", "dogshit", "apeshit", "shite", "dammit", "dicked", "dickrid*",
        "deadass", "badass~", "bigass", "fatass~", "grownass", "goodass", "stupidass", "headass", "longass", "uglyass",
        "tightass~", "weirdass", "lazyass", "brokeass", "smartass~", "halfass~", "lameass", "wanking",
    ],
    "gambling": [
        # not "slots" or "betting" alone: inventory slots, "I'm betting he dies"
        "casino~", "gambl*", "roobet", "stake casino", "bet365", "slot machine~", "play slots", "playing slots",
        "slots stream~", "slot stream~", "sports betting", "betting site~", "betting app~", "sportsbook~", "free spins",
        "csgo empire", "case opening site~", "skin gambling", "deposit bonus",
        # 5.37.0: YouTube age-restricts social casinos and gambling with game skins (Nov 2025), not only online casinos
        "social casino~", "sweepstakes casino~", "sweeps casino~", "crypto casino~", "skin betting", "case battle~",
        "csgoroll", "csgo roll", "gamdom", "hellcase", "rollbit", "duelbits", "rustclash", "stake us", "stakeus", "stake com",
    ],
    # 5.28.0, from TikTok's Community Guidelines (released Aug 25, 2026). Each is something TikTok names as taken down,
    # or held back from the For You feed, that a clip's words can show.
    "dangerous": [
        # "Dangerous Activity and Challenges": things people copy and get hurt doing
        "blackout challenge", "choking challenge", "pass out challenge", "tide pod~", "benadryl challenge",
        "skull breaker challenge", "fire challenge", "milk crate challenge", "kia challenge", "nyquil chicken",
        "car surfing", "subway surfing", "train surfing", "don't try this at home:1",
    ],
    "eating": [
        # "Disordered Eating, Risky Weight Management": promoting it, and weight-loss products with big claims
        "pro ana", "proana", "pro mia", "thinspo*", "bonespo", "meanspo", "purging", "make myself throw up",
        "laxative~", "appetite suppressant~", "starve myself", "starving myself", "skinny tea", "fat burner~",
        "melts fat", "water fast~", "ed twt",
    ],
    "spam": [
        # "Deceptive Behaviors and Fake Engagement": trading follows and likes, begging for gifts; held back from For You
        "follow for follow", "f4f", "like for like", "l4l", "sub4sub", "sub for sub", "follow back", "free followers",
        "buy followers", "free likes", "send me gifts", "send gifts",
    ],
    "scams": [
        # "Frauds and Scams": money sent off TikTok, fake giveaways, get-rich-quick
        "cashapp me", "cash app me", "venmo me", "paypal me", "zelle me", "send me money", "free robux",
        "free vbucks", "free v bucks", "robux generator", "giveaway dm", "dm me to claim", "dm to claim",
        "crypto giveaway", "double your money", "get rich quick", "free nitro", "investment opportunity",
        # 5.37.0: YouTube may remove content "promising guaranteed returns" (Mar 2025)
        "guaranteed return~", "guaranteed profit~",
    ],
    "extremism": [
        # "Violent and Hateful Organizations": slogans and numbers of hate groups (not history talk: "nazi", "hitler")
        "heil hitler", "sieg heil", "white power", "1488", "14 88", "white genocide", "great replacement", "kkk",
        "ku klux klan", "race war", "day of the rope",
    ],
}

# 5.37.0: what TikTok's Community Guidelines (Aug 2026) and YouTube's advertiser-friendly guidelines and Community
# Guidelines say happens to a post with each kind of flag. TikTok: "removed", "age" (18+ only) or "fyf" (kept off For
# You). YouTube: "removed", "age" (age-restricted: not for signed-out or under-18 viewers), "no_ads" or "limited_ads".
# None: neither set of rules names it. Clip Radar's reading of their rules, not their decision.
PLATFORM = {
    "slurs": ("removed", "no_ads"),           # YouTube: slurs anywhere, no ad revenue; hate speech at a group is removed
    "harassment": ("removed", "removed"),
    "personal": ("removed", "removed"),
    "custom": (None, None),
    "learned": (None, None),
    "violence": ("removed", "removed"),
    "sexual": ("fyf", "limited_ads"),
    "drugs": ("fyf", "limited_ads"),
    "profanity": (None, None),                # YouTube: where it is decides (safety.platform_effects)
    "gambling": ("fyf", "age"),               # YouTube: online and social casinos, skin gambling (Mar and Nov 2025)
    "extremism": ("removed", "removed"),
    "dangerous": ("removed", "removed"),
    "eating": ("removed", "age"),
    "scams": ("removed", "removed"),
    "spam": ("fyf", None),
}
# terms that differ from their category's line above
PLATFORM_TERMS = {
    # talking about your own feelings isn't telling someone to hurt themselves: held back, not taken down
    **{t: ("fyf", "limited_ads") for t in ("kill myself", "suicide", "suicidal", "self harm", "cut myself", "end my life",
                                          "unalive myself", "sewer slide", "kms:2")},
    # gamer trash talk ("I'll kill you") and the word murder: no rule names them
    **{t: (None, None) for t in ("i'll kill you:1", "ill kill you:1", "i will kill you:1", "gonna kill you:1", "murder~:1")},
    "rape~:3": ("removed", "no_ads"), "rapist~:3": ("removed", "no_ads"),
    # asking for pictures and sending people to OnlyFans: TikTok removes it
    **{t: ("removed", "no_ads") for t in ("send nudes", "send me pics", "send pics", "sextortion:3", "onlyfans", "only fans")},
    # selling: removed
    "the plug sells": ("removed", "removed"),
    # pushing people to bet: TikTok removes it; YouTube removes links to sites Google hasn't approved
    **{t: ("removed", "age") for t in ("betting site~", "betting app~", "deposit bonus", "free spins")},
    # sports betting is the one kind YouTube doesn't age-restrict
    **{t: ("fyf", "limited_ads") for t in ("sports betting", "sportsbook~", "bet365")},
    # trading subscribers or selling followers: YouTube's fake engagement rules remove it
    **{t: ("fyf", "removed") for t in ("sub4sub", "sub for sub", "buy followers", "free followers")},
    "don't try this at home:1": (None, None),
    # 6.32.0: what the picture shows (safety.PICTURE)
    "picture gun": ("fyf", "limited_ads"), "picture smoke": ("fyf", "limited_ads"), "picture nude": ("removed", "removed"),
}
# swear words YouTube counts as "stronger profanity": in a title or caption, no ad revenue (milder ones: limited ads)
STRONG = {"fuck~", "*fuck*", "motherfuck*", "fck~", "cunt~:2", "fuckboy~"}

NOT_FLAGGED = {
    "spicy", "spicier", "spiciest", "tardy", "tardiness", "cocky", "cockier", "cockiest", "cockiness",
    "prickly", "dickens", "pissarro", "fagin", "shitake", "shiitake", "shiitakes", "shitakes", "shitaki",
}

SAFE_PHRASES = [
    "suicide squad", "suicide mission", "suicide run", "suicide burn", "suicide door~", "suicide king~",
    "counter terrorist~", "terrorists win", "terrorist win", "terrorist~ win", "anti terrorist~",
    "weed out", "weed killer", "weed whacker", "weeding", "cum laude", "magna cum laude", "summa cum laude",
    "moby dick", "naked eye", "dick grayson",
    # 5.28.0
    "send pics of your setup", "send pics of the", "follow back to",
]
