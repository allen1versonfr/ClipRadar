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
        "jrgonpx~", "tbbx~", "ornare~", "enturnq~", "gbjryurnq~", "qlxr~", "pbba", "cnxv~",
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
        "porn*", "onlyfans", "nude~", "naked:1", "horny", "cum", "cumming", "boobs", "tits", "titties", "dildo~",
        "blowjob~", "handjob~", "masturbat*", "cock~", "pussy", "penis", "vagina", "sexting", "nsfw", "hentai",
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
    ],
    "gambling": [
        # not "slots" or "betting" alone: inventory slots, "I'm betting he dies"
        "casino~", "gambl*", "roobet", "stake casino", "bet365", "slot machine~", "play slots", "playing slots",
        "slots stream~", "slot stream~", "sports betting", "betting site~", "betting app~", "sportsbook~", "free spins",
        "csgo empire", "case opening site~", "skin gambling", "deposit bonus",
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
    ],
    "extremism": [
        # "Violent and Hateful Organizations": slogans and numbers of hate groups (not history talk: "nazi", "hitler")
        "heil hitler", "sieg heil", "white power", "1488", "14 88", "white genocide", "great replacement", "kkk",
        "ku klux klan", "race war", "day of the rope",
    ],
}

NOT_FLAGGED = {
    "spicy", "spicier", "spiciest", "tardy", "tardiness", "cocky", "cockier", "cockiest", "cockiness",
    "prickly", "dickens", "pissarro", "fagin", "shitake", "shiitake",
}

SAFE_PHRASES = [
    "suicide squad", "suicide mission", "suicide run", "suicide burn", "suicide door~", "suicide king~",
    "counter terrorist~", "terrorists win", "terrorist win", "terrorist~ win", "anti terrorist~",
    "weed out", "weed killer", "weed whacker", "weeding", "cum laude", "magna cum laude", "summa cum laude",
    "moby dick", "naked eye", "dick grayson",
    # 5.28.0
    "send pics of your setup", "send pics of the", "follow back to",
]
