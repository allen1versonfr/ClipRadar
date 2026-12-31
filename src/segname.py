"""
What each part Suggest segments finds is called (5.25.0): what the streamer is doing in it, in a few plain words.

  "Pokimane plays League of Legends", "Pokimane reacts to a video about aliens", "Pokimane scrolls TikTok",
  "Pokimane talks about ordering lunch", "Pokimane takes a break"

Before, a part was named after the words said most in it and in few other parts ("nyc · trip · flight"), or, once
you'd named one segment, often after that one name with words tacked on, so a stream's parts all read alike.

What the streamer is doing comes from, in this order:
  - Twitch's chapters (the stream's category): a game is "plays <game>";
  - what's said: TikTok talk ("tiktok", "fyp"), react talk ("this video", "let's watch"), a game said by name often
    enough, with its own words around it ("jungle", "baron" for League);
  - else they're talking, about the words that set the part apart, two side by side when they're said together
    ("ordering lunch"), else one or two words ("lunch and pizza").
A part that's mostly quiet is a break, unless its picture keeps moving (6.32.0): then something is played or watched. No model, no network: nothing leaves the PC.

  activity(text, chapter) -> ("game", "League of Legends") | ("react", "") | ("tiktok", "") | ("talk", "") | ...
  topic(raw_words, df, n_parts, avoid) -> "ordering lunch"
  title(who, kind, what, topic) -> "Pokimane plays League of Legends"
  distinct(names, topics) -> the same names, none twice
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Optional

_WORD = re.compile(r"[^\W\d_][^\W_]*(?:'[^\W\d_]+)?", re.UNICODE)

# Twitch categories that aren't games: what the streamer does in them (anything else is a game)
CATEGORY = {
    "just chatting": "talk", "irl": "talk", "talk shows & podcasts": "talk", "special events": "talk",
    "pools, hot tubs, and beaches": "talk", "science & technology": "talk", "politics": "talk",
    "music": "music", "art": "art", "makers & crafting": "art", "beauty & body art": "art",
    "food & drink": "food", "travel & outdoors": "outside", "sports": "sports", "fitness & health": "fitness",
    "watch parties": "watch", "asmr": "asmr", "software and game development": "code",
}
VERB = {"music": "makes music", "art": "makes art", "food": "cooks and eats", "outside": "is out and about",
        "sports": "watches sports", "fitness": "works out", "watch": "has a watch party", "asmr": "does ASMR",
        "code": "codes", "tiktok": "scrolls TikTok", "quiet": "takes a break",
        "silent": "watches or plays something"}      # 6.32.0: nobody talks, but it isn't a break

# games said by name: (name, what it's called, words heard while it's played, whether the name alone is too common a
# word to go on: "league", "rust" and "apex" need their game's words around them)
GAMES = [
    ("League of Legends", ["league of legends", "league", "lol"], "jungle jungler gank baron drake lane laner mid adc "
     "support champ champion inhib nexus ult flash smite lp ranked feeder", True),
    ("Valorant", ["valorant", "valo"], "spike plant defuse jett reyna sage omen agent eco round ranked", False),
    ("Fortnite", ["fortnite"], "storm zone build builds victory royale chapter", False),
    ("Minecraft", ["minecraft"], "creeper diamonds nether villager enderman redstone craft", False),
    ("GTA", ["gta", "grand theft auto", "gta rp"], "cops heist server rp", False),
    ("Counter-Strike", ["counter strike", "csgo", "cs2", "cs go"], "bomb plant defuse awp rush round eco", False),
    ("Apex Legends", ["apex legends", "apex"], "ring legend squad loot wraith pathfinder", True),
    ("Overwatch", ["overwatch"], "tank healer dps payload push ult", False),
    ("Call of Duty", ["call of duty", "warzone", "cod"], "loadout gulag squad killstreak", True),
    ("Elden Ring", ["elden ring"], "boss tarnished runes grace", False),
    ("Dark Souls", ["dark souls"], "boss bonfire souls", False),
    ("Rocket League", ["rocket league"], "boost aerial goal kickoff", False),
    ("Among Us", ["among us", "amogus"], "impostor imposter vent sus crewmate emergency", False),
    ("Roblox", ["roblox"], "obby robux", False),
    ("Chess", ["chess"], "checkmate pawn knight bishop rook queen elo opening gambit", True),
    ("Pokémon", ["pokemon", "pokémon"], "gym trainer shiny evolve", False),
    ("Marvel Rivals", ["marvel rivals"], "tank healer ult", False),
    ("Dota 2", ["dota", "dota 2"], "mid carry roshan creep", False),
    ("Rust", ["rust"], "base raid wipe scrap", True),
    ("Escape from Tarkov", ["tarkov"], "raid extract loot scav", False),
    ("Mario Kart", ["mario kart"], "shell banana lap", False),
    ("Super Smash Bros.", ["smash bros", "smash ultimate"], "stock combo", False),
    ("GeoGuessr", ["geoguessr", "geo guesser", "geoguesser"], "country flag road map", False),
    ("Lethal Company", ["lethal company"], "quota ship scrap", False),
    ("Phasmophobia", ["phasmophobia", "phasmo"], "ghost evidence ouija", False),
    ("Rainbow Six Siege", ["rainbow six", "siege"], "operator drone breach", True),
    ("PUBG", ["pubg"], "zone squad chicken", False),
    ("Fall Guys", ["fall guys"], "round crown", False),
    ("Teamfight Tactics", ["teamfight tactics", "tft"], "comp augment carousel", False),
    ("Hearthstone", ["hearthstone"], "deck card mana", False),
    ("World of Warcraft", ["world of warcraft", "warcraft"], "raid dungeon mythic", False),
    ("Destiny 2", ["destiny 2", "destiny"], "raid guardian", True),
    ("Terraria", ["terraria"], "boss biome", False),
    ("Stardew Valley", ["stardew"], "farm crops", False),
    ("The Sims", ["the sims", "sims"], "build household", True),
    ("Baldur's Gate 3", ["baldur's gate", "baldurs gate", "bg3"], "roll dice party", False),
    ("Palworld", ["palworld"], "pal pals", False),
    ("Helldivers 2", ["helldivers"], "democracy stratagem", False),
    ("Clash Royale", ["clash royale"], "elixir tower", False),
    ("Hollow Knight", ["hollow knight", "silksong"], "boss", False),
]

REACT = ["this video", "the video", "that video", "watch this", "let's watch", "lets watch", "react", "reacting",
         "reaction", "youtube", "youtuber", "pause it", "rewind", "skip ahead", "the comments", "this guy", "documentary"]
TIKTOK = ["tiktok", "tiktoks", "tik tok", "tik toks", "fyp", "for you page", "next one", "swipe", "scroll"]
TIKTOK_SURE = {"tiktok", "tiktoks", "tik tok", "tik toks", "fyp", "for you page"}

# words that don't make a topic: what the activity is already called, and what's said everywhere on stream
_NOT_TOPIC = set("""video videos youtube tiktok tiktoks react reacting reaction watch watching stream streaming
streamer chat chatter chatters twitch subs sub subscribe follow follows followers live clip clips game games play
playing played gonna wanna gotta yeah okay alright guys bro dude wait rewind pause skip next scroll swipe insane
crazy funny cursed comments documentary fyp hungry music""".split())


# 5.42.0: everyday words that said "talks about i'll never" and "you're and he's" ("never", "again"); and any word with
# an apostrophe (they're, i'll, y'all) is filler, never a topic
_FILLER = set("""never ever always again already yet maybe probably definitely sure gonna other another first last next
little big good bad best worst great nice cool shit fuck fucking damn hell bitch ass god omg wow yes nope
someone anyone everyone nobody somebody anybody everybody somewhere anywhere thing things stuff whatever
cause cuz like literally actually today tomorrow yesterday tonight morning night day days week year years
hello welcome goodbye though although however anyway put puts keep kept give gave find found try tried trying
use used start started call called work whole part every each word words
one two three four five six seven eight nine ten twenty thirty fifty hundred thousand million
saying says telling asking wear wearing move moving drive driving walk walking turn turned picture pictures
size mode easy hard mmm girl girls boy boys man men woman women booty
exclamation question upbeat chuckles laughs duh buh dun""".split())      # 6.33.0: the last four lines; 6.56.1: the last, "exclamation point"
                                                        # being a chat command read out and "upbeat music" what Whisper hears in a song


_FLAGGED: dict = {}


def flagged(word: str) -> bool:
    """5.42.0: a word the content check flags (a slur, swearing, anything it looks for), never a part's topic: a name
    becomes a video's title. It said "plays GTA: n****" on a real stream."""
    got = _FLAGGED.get(word)
    if got is None:
        import safety
        cfg = dict(safety.DEFAULTS, categories={c: c != "learned" for c in safety.CATEGORIES}, custom=[])
        try:
            got = bool(safety._scan_tokens([word], cfg))
        except Exception:       # noqa: BLE001  the word lists can't be read: the topic is left out to be safe
            got = True
        _FLAGGED[word] = got
    return got


def _norm(text: str) -> str:
    return " " + " ".join(m.group(0).lower().replace("’", "'") for m in _WORD.finditer(text or "")) + " "


def _hits(text: str, phrases) -> int:
    return sum(text.count(f" {p} ") for p in phrases)


def spoken_game(text: str, minutes: float) -> str:
    """The game the words say is being played, '' when none clearly is."""
    best, score = "", 0.0
    for name, aliases, cues, strict in GAMES:
        said = _hits(text, aliases)
        if not said:
            continue
        around = _hits(text, cues.split()) if cues else 0
        # 5.42.0: the game's own words around its name, always. "GTA" said 3 times in 78 minutes of cooking with no
        # GTA word named it "plays GTA"; the real Fortnite hour had 31 Fortnite words
        ok = (said >= 2 and around >= 3) if strict else (said >= 1 and around >= 3)
        s = said + around / 3
        if ok and s > score:
            best, score = name, s
    return best


def activity(text: str, minutes: float, chapter: str = "", quiet: bool = False,
             moving: bool = False) -> tuple:
    """(kind, what): ("game", "League of Legends"), ("react", ""), ("tiktok", ""), ("talk", ""), ("quiet", ""), ("silent", ""), or a
    category's kind ("music", "art", ...). text: _norm() of what's said in the part. moving: a
    quiet part's picture keeps changing, as a game's or a video's does and a break's doesn't."""
    cat = CATEGORY.get((chapter or "").strip().lower())
    if chapter and cat is None:
        return "game", chapter.strip()
    if quiet:
        return ("silent" if moving else "quiet"), ""
    minutes = max(1.0, minutes)
    tik = _hits(text, TIKTOK)
    if _hits(text, TIKTOK_SURE) >= 2 and tik >= max(3, minutes / 4):
        return "tiktok", ""
    if _hits(text, REACT) >= max(4, minutes / 3):
        return "react", ""
    game = spoken_game(text, minutes)
    if game:
        return "game", game
    return (cat or "talk"), ""


def topic(raw: list, df: Counter, n_parts: int, stop: set, avoid=(), minutes: Optional[list] = None,
          total: Optional[Counter] = None) -> str:
    """What a part is about, in two or three words: two words said side by side often ("ordering lunch"), else the
    one or two words said most in it and in few other parts ("lunch and pizza"). raw: its words, as said.
    minutes: the minute each was said in. 6.56.1: a word has to come back in 3 different minutes (2 in a part under 10
    minutes) and counts 3 times in each at most: a line of a song, or a word Whisper repeats ("rama", 84 times in 12
    seconds), isn't what 40 minutes are about.
    Nor is one word said in more than half of the parts ("talks about after").
    total: how often each word is said in the whole stream. 6.57.0: one word is said at least 4 times, half of them here
    ("win": 8 of 26 in the part it named; "hair": 44 of 50)."""
    bad = set(stop) | _NOT_TOPIC | {w for a in avoid for w in _norm(a).split()}
    said = [(w, m) for t, m in zip(raw, minutes or range(len(raw))) for w in _norm(t).split()]
    if not said:
        return ""
    least = 3 if minutes and minutes[-1] - minutes[0] >= 10 else 2
    keep = lambda w: len(w) >= 3 and w not in bad and w not in _FILLER and "'" not in w and not w.isdigit()  # noqa: E731
    idf = lambda w: math.log((1 + n_parts) / (1 + df.get(w, 0))) + 0.1     # noqa: E731

    def often(pairs):
        per = Counter(pairs)
        back = Counter(x for x, _ in per)
        out: Counter = Counter()
        for (x, _), c in per.items():
            out[x] += min(c, 3) if back[x] >= least else 0
        return out

    here = Counter(w for w, _ in said)
    one = often((w, m) for w, m in said if keep(w) and df.get(w, 0) <= max(2, n_parts / 2)
                and (total is None or here[w] >= max(4, total[w] / 2)))
    two = often(((a, b), m) for (a, m), (b, _) in zip(said, said[1:]) if a != b and keep(a) and keep(b))
    singles = sorted(((c * idf(w), w) for w, c in one.items() if c >= 2 and not flagged(w)), reverse=True)
    pairs = sorted(((c * (idf(a) + idf(b)), f"{a} {b}") for (a, b), c in two.items()
                    if c >= 2 and not flagged(a) and not flagged(b)), reverse=True)
    if pairs and (not singles or pairs[0][0] >= 0.6 * singles[0][0]):
        return pairs[0][1]
    if not singles:
        return ""
    if len(singles) > 1 and singles[1][0] >= 0.5 * singles[0][0]:
        return f"{singles[0][1]} and {singles[1][1]}"
    return singles[0][1]


def who_from(login: str) -> str:
    """A Twitch login as a name to start a sentence with: "pokimane" -> "Pokimane"."""
    s = (login or "").strip()
    return s[:1].upper() + s[1:] if s else ""


def title(who: str, kind: str, what: str = "", about: str = "") -> str:
    if kind == "game":
        does = f"plays {what}"
    elif kind == "react":
        does = f"reacts to a video about {about}" if about else "reacts to a video"
    elif kind == "talk":
        does = f"talks about {about}" if about else "chats"
    else:
        does = VERB.get(kind, "chats")
    if who:
        return f"{who} {does}"
    return does[:1].upper() + does[1:]


def distinct(names: list, topics: list) -> list:
    """The names, none twice: a name more than one part has gets what that part's about ("…: aliens"), then a number."""
    count = Counter(names)
    out = []
    for n, t in zip(names, topics):
        out.append(f"{n}: {t}" if count[n] > 1 and t and t not in n.lower() else n)
    seen: Counter = Counter()
    again = Counter(out)
    final = []
    for n in out:
        seen[n] += 1
        final.append(f"{n} ({seen[n]})" if again[n] > 1 else n)
    return final


def describe(raw: list, seconds: float, chapter: str, quiet: bool, df: Counter, n_parts: int, stop: set,
             who: str = "", moving: bool = False, minutes: Optional[list] = None,
             total: Optional[Counter] = None) -> tuple:
    """(name, kind, topic) of one part. minutes, total: topic()."""
    text = _norm(" ".join(raw))
    kind, what = activity(text, seconds / 60.0, chapter, quiet, moving)
    about = topic(raw, df, n_parts, stop, [what, who], minutes, total) if kind in ("talk", "react", "game") else ""
    return title(who, kind, what, about), kind, about


def game_in(name: str) -> str:
    """5.42.0: the game a name says is played ("Pokimane plays GTA" -> "GTA"), '' when it names none."""
    m = re.search(r"\bplays\s+(.+?)(?::|$)", name or "")
    if m:
        return m.group(1).strip()
    low = _norm(name)
    return next((g for g, aliases, _, strict in GAMES if not strict and _hits(low, aliases)), "")


def learned_fits(learned: str, kind: str, what: str) -> bool:
    """5.42.0: whether a name learned from your segments can go on a part. One that names a game ("plays GTA") only
    goes on a part whose own words or Twitch category say that game is played: a part that looks like your GTA
    segment (the same facecam, the same room) was named "plays GTA" on a stream with no game in it."""
    game = game_in(learned)
    if not game:
        return True
    return kind == "game" and bool(what) and (game.lower() in what.lower() or what.lower() in game.lower())


def chapter_at(chapters: list, a: float, b: float) -> str:
    """The Twitch chapter (category) over most of a..b, '' when none is known. chapters: [{"start", "game"}]."""
    ch = sorted(((float(c.get("start", 0)), str(c.get("game") or "")) for c in chapters or []), key=lambda x: x[0])
    if not ch:
        return ""
    got: Counter = Counter()
    for i, (s, g) in enumerate(ch):
        e = ch[i + 1][0] if i + 1 < len(ch) else math.inf
        got[g] += max(0.0, min(b, e) - max(a, s))
    g, secs = got.most_common(1)[0]
    return g if g and secs >= 0.5 * (b - a) else ""
