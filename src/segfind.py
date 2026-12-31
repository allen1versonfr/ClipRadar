"""
Suggest segments: Export VOD splits a stream into the parts it's made of, each a video of its own in Segments.

5.22.0: a part is one activity, as long as that activity goes on: chatting, reacting to one video, scrolling TikTok,
a game. There are no length limits any more (it was 2 to 30 minutes, set by Short / Medium / Long, so a 3-hour game
came out as a dozen parts and two short reacts as one). And it learns from the segments you make (seglearn.py).

Where a part can start (candidates), each judged on everything known about that moment:

  - screen:  the picture switching to another activity right there (segscan.switch): for minutes after, it's new
             against the 6 minutes before, and it wasn't half a minute earlier. A game's lobby between two matches, a
             TikTok swiped, a cut inside a video aren't: what comes after was there before.
  - flash:   how much the picture changes right there (30 s each side): where exactly the switch is.
  - topic:   where what's said changes (TextTiling, Hearst 1997, on Whisper's words): the words of the minutes before
             and after have little in common. No model needed, any language Whisper writes.
  - pause:   where a long silence starts or ends (a break, BRB, walking off to pick the next video).
  - game:    Twitch's chapters (the stream's game changed) or the video's chapters.
  - same:    the picture says it's clearly the same activity, so the talk alone has to be very sure.
  - kind:    the picture before looks like one of the segments you named and after like another (seglearn.py).

Those make a chance the part changes there (a small logistic model, its weights PRIOR until learning moves them).
The likeliest places are cut first, a minute apart at least, and a part under MIN_PART is joined to its neighbour.
Then the cuts the picture made are weighed against the whole stream (segscan.worth, 6.41.0): an activity that keeps
going between the same few screens for hours is one part.
Your own segments on the video (at least a minute long) are always kept as you made them.

Each part is named after the segment you named that it looks like ("plays Valorant"), else after what the streamer
is doing in it (segname.py, 5.25.0: "Pokimane plays League of Legends", "Pokimane talks about ordering lunch"), and no
two parts have the same name; scored by how much happens and how much is said; one that's mostly
quiet (a break) starts unticked.

  find(words, duration, desc=..., ...) -> [{"start", "end", "name", "words", "score", "talk", "quiet", "why", "edge",
                                            "named", "chance"}]
"""

from __future__ import annotations

import bisect
import math
import re
from collections import Counter
from typing import Optional

import numpy as np

import segname
import segscan

STEP = 30.0               # seconds between the points the topic is judged at
BLOCK = 60.0              # seconds of words a point is judged on, each side (times WINDOW)
WINDOW = 3                # blocks each side compared
PAUSE = 12.0              # silence at least this long (seconds without a word) is a natural place to cut
QUIET_TALK = 0.25         # words cover less than this share of a part: a break, starts unticked
SNAP = 30.0               # an edge found by what's said moves at most this far to a pause
SNAP_SCREEN = 8.0         # an edge found by the picture moves at most this far (the switch itself is where it is)
MIN_GAP = 60.0            # two cuts at least this far apart
MIN_PART = 120.0          # a part shorter than this joins its neighbour (a minute in a browser picking the next video)
MINE_MIN = 60.0           # your segments at least this long are kept, and learned from

FEATS = ("screen", "flash", "topic", "pause", "game", "same")
# the weights before anything is learned: the picture switching to something new (screen 0.9 and up) cuts on its own,
# a clear change of topic (1.2) does too, a smaller one with a pause, a silence of 2 minutes (a BRB) unless the
# picture says it's the same activity (a quiet stretch of a game), and a new game always does.
# Checked on made-up streams and a real 1h42 Twitch VOD (chatting, Discord, a browser game, YouTube reacts).
PRIOR = {"bias": -4.0, "screen": 4.5, "flash": 0.3, "topic": 3.5, "pause": 4.5, "game": 6.0, "same": -1.0}
KIND = 2.5                # a change from one of your named kinds of segment to another
SWITCH_TOP = 99.0          # 5.42.0: a picture switch in the stream's top 1% cuts (Evidence.switches)
SWITCH_GAP = 120.0        # and at least this far from any other cut (a room walked through isn't a part of its own; 6.56.1: was 180)
SWITCH_FLOOR = 0.2        # and only at least this much: a stream that hardly changes isn't cut on its noise

_WORD = re.compile(r"[^\W\d_]{3,}", re.UNICODE)
# words that say nothing about the topic (English; other languages' fillers weigh little anyway, being everywhere)
_STOP = set("""the and that this with you your for are was were what when where which who whom whose why how have has had
not but all any can could would should will just like yeah yes okay really very about from they them their there then
than these those into out our ours she her him his its it's i'm don't didn't doesn't can't won't that's there's
gonna wanna gotta kinda sorta also some more most much many such only even still well right now here because been
being does did doing going get got getting know think thing things something anything everything nothing want make
made said say says see look looking one two lot way back over too off let let's chat guys guy man bro dude lol lmao
okay oh uh um hmm huh ah yo hey hi bye thank thanks please sorry actually literally basically honestly maybe
mean means kind sure stuff time today tonight people someone feel felt went come came take took tell told""".split())


def inside(s: dict, others: list, slack: float = 1.0) -> bool:
    """5.23.0: whether a segment is a smaller part inside another (longer) one: one round of a game played for hours,
    marked on Export VOD's third row. Those aren't activities: they're kept out of the parts and out of learning."""
    a, b = float(s["start"]), float(s["end"])
    return any(float(o["end"]) - float(o["start"]) > b - a + slack and float(o["start"]) - slack <= a and b <= float(o["end"]) + slack
               for o in others)


def outer_only(segs: list) -> list:
    """The segments that aren't inside another one (inside())."""
    return [s for s in segs if not inside(s, segs)]


def tokens(text: str) -> list:
    return [w for w in (m.group(0).lower() for m in _WORD.finditer(text or "")) if w not in _STOP]


def _blocks(words: list, duration: float, step: float) -> list:
    """A Counter of the topic words said in each `step` seconds."""
    n = max(1, int(math.ceil(duration / step)))
    out = [Counter() for _ in range(n)]
    for w in words:
        i = int(float(w["start"]) // step)
        if 0 <= i < n:
            out[i].update(tokens(w.get("word", "")))
    return out


def _cos(a: Counter, b: Counter) -> float:
    if not a or not b:
        return 0.0
    dot = sum(v * b.get(k, 0) for k, v in a.items())
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def topic_shifts(words: list, duration: float, step: float = STEP, block: float = BLOCK, window: int = WINDOW) -> np.ndarray:
    """How strongly the topic changes at each point i * step (0 = not at all), TextTiling's depth score.
    Words before a point (window * block seconds) are compared with the words after it."""
    per = max(1, int(round(block / step)))
    blocks = _blocks(words, duration, step)
    n = len(blocks)
    sims = np.zeros(n + 1, dtype=np.float32)
    span = per * window
    check = segscan._check(None)
    for i in range(1, n):
        if i % 200 == 0:
            check()
        left, right = Counter(), Counter()
        for b in blocks[max(0, i - span):i]:
            left.update(b)
        for b in blocks[i:i + span]:
            right.update(b)
        sims[i] = _cos(left, right)
    depth = np.zeros(n + 1, dtype=np.float32)
    for i in range(1, n):
        if i % 200 == 0:
            check()
        lp = sims[i]
        for j in range(i - 1, 0, -1):            # climb to the peak on the left
            if sims[j] < lp:
                break
            lp = sims[j]
        rp = sims[i]
        for j in range(i + 1, n):
            if sims[j] < rp:
                break
            rp = sims[j]
        depth[i] = (lp - sims[i]) + (rp - sims[i])
    # a point where nothing much was said on either side (a break) isn't a topic change by itself: pauses() does that
    return depth


def pauses(words: list, duration: float, at_least: float = PAUSE) -> list:
    """Silences of at least `at_least` seconds: [(start, end)], from the gaps between the words."""
    out, last = [], 0.0
    for w in sorted(words, key=lambda w: w["start"]):
        if float(w["start"]) - last >= at_least:
            out.append((last, float(w["start"])))
        last = max(last, float(w["end"]))
    if duration - last >= at_least:
        out.append((last, duration))
    return out


def snap(t: float, words: list, duration: float, within: float = SNAP) -> float:
    """t moved to the middle of the longest pause near it (never into a sentence)."""
    if t <= 0 or t >= duration or within <= 0:
        return t
    near = sorted((w for w in words if t - within - 30 <= float(w["start"]) <= t + within + 30), key=lambda w: w["start"])
    best, gap = t, 0.0
    prev_end = max(0.0, t - within)
    for w in near + [{"start": t + within, "end": t + within}]:
        a, b = prev_end, float(w["start"])
        lo, hi = max(a, t - within), min(b, t + within)
        if hi > lo and b - a > gap:
            gap, best = b - a, (lo + hi) / 2
        prev_end = max(prev_end, float(w["end"]))
    return round(best, 2)


def name_for(counts: Counter, others: Counter, n_parts: int, df: Counter, k: int = 3) -> str:
    """The words that set a part apart: said often in it and in few other parts (tf-idf)."""
    if not counts:
        return ""
    scored = sorted(((c * math.log((1 + n_parts) / (1 + df[w])), w) for w, c in counts.items() if c >= 2), reverse=True)
    return " · ".join(w for _, w in scored[:k])


# ---------------------------------------------------------------- what's known about each moment

class Evidence:
    """Everything Suggest segments knows about a video, to judge any moment of it (features_at). Kept with the video
    (to_dict, without the picture, which segscan keeps), so the segments you make on it later can be learned from."""

    def __init__(self, duration: float, topic: np.ndarray, silences: list, games: list, heard: bool,
                 desc: Optional[np.ndarray] = None, look: Optional[np.ndarray] = None,
                 whole: Optional[np.ndarray] = None):
        self.duration = float(duration)
        self.topic = np.asarray(topic, np.float32)
        self.silences = [(float(a), float(b)) for a, b in silences]
        self.games = sorted(float(g) for g in games)
        self.heard = bool(heard)
        self.desc = desc if desc is not None and len(desc) >= 10 else None
        self.x = segscan.reduce(self.desc) if self.desc is not None else None
        self._flash: Optional[np.ndarray] = None
        self._switch: Optional[np.ndarray] = None
        self.look = look if look is not None and len(look) >= 10 else None        # segscan.looks() of its frames
        self._stretches: Optional[list] = None
        # 6.41.0: the same, for judging the cuts over the whole stream (segscan.worth), its categories known or not
        self.whole = whole if whole is not None and len(whole) >= 10 else self.look

    def switches(self) -> list:
        """5.42.0: where the picture switches clearly for this stream: the peaks of segscan.switch (2 minutes apart at
        least) in its top SWITCH_TOP share, and at least SWITCH_FLOOR. One camera carried room to room (a kitchen, the
        street, a basketball court) switches far less than a game against a desktop, so the fixed bar (a switch of
        about 0.9) missed every change of an IRL stream; measured on two real ones, against frame-by-frame lists of
        what changed, this finds 18 of 30 changes with 12 extras, where the fixed bar found 12 with 14."""
        if self.look is not None:       # 6.33.0
            if self._stretches is None:
                self._stretches = [k * segscan.STEP for k in segscan.stretches(self.look)]
            return self._stretches
        if self.x is None:
            return []
        if self._switch is None:
            self._switch = segscan.switch(self.x, np.arange(len(self.x)))
        sw = self._switch
        thr = max(SWITCH_FLOOR, float(np.percentile(sw, SWITCH_TOP))) if len(sw) else 1.0
        return [k * segscan.STEP for k in _peaks(sw, int(60 / segscan.STEP), thr)]

    @classmethod
    def build(cls, words: list, duration: float, desc: Optional[np.ndarray] = None, games: Optional[list] = None,
              heard: Optional[bool] = None, look: Optional[np.ndarray] = None, whole: Optional[np.ndarray] = None):
        """heard: the whole video was listened to (so no words is silence); by default, whether any words are known."""
        return cls(duration, topic_shifts(words, duration), pauses(words, duration), [float(g.get("start", 0)) for g in games or []],
                   bool(words) if heard is None else heard, desc, look, whole)

    def to_dict(self) -> dict:
        return {"duration": self.duration, "topic": [round(float(v), 3) for v in self.topic], "silences": self.silences,
                "games": self.games, "heard": self.heard}

    @classmethod
    def from_dict(cls, d: dict, desc: Optional[np.ndarray] = None):
        return cls(d["duration"], d.get("topic") or [], d.get("silences") or [], d.get("games") or [], d.get("heard", False), desc)

    def _frame(self, t) -> np.ndarray:
        n = len(self.x) if self.x is not None else 0
        return np.clip(np.round(np.asarray(t, np.float64) / segscan.STEP).astype(int), 0, max(0, n - 1))

    def features_at(self, times) -> np.ndarray:
        """FEATS at each time, as rows."""
        t = np.asarray(list(times), np.float64)
        out = np.zeros((len(t), len(FEATS)), np.float32)
        if not len(t):
            return out
        if self.x is not None:
            k = self._frame(t)
            out[:, 0] = segscan.switch(self.x, k)
            out[:, 1] = segscan.novelty(self.x, segscan.SHORT, k)
            out[:, 5] = (segscan.novelty(self.x, segscan.LONG, k) < 0.3).astype(np.float32)
        if len(self.topic):
            # the topic changing here: the top of a peak of the topic curve within 30 s (a minute or two either side
            # of a change the curve is still high, but the change isn't there)
            tp = self.topic
            tops = [(i * STEP, float(tp[i])) for i in range(len(tp))
                    if tp[i] > 0.05 and tp[i] >= (tp[i - 1] if i else 0) and tp[i] >= (tp[i + 1] if i + 1 < len(tp) else 0)]
            for j, tt in enumerate(t):
                out[j, 2] = max([v for at, v in tops if abs(at - tt) <= 30] or [0.0])
        for j, tt in enumerate(t):
            if self.heard:                     # nothing heard at all: no word isn't silence
                # where a long silence starts or ends (or anywhere in a short one): not deep inside a long one
                out[j, 3] = max([min(1.0, (b - a) / 120.0) for a, b in self.silences
                                 if (b - a < 60 and a - 10 <= tt <= b + 10) or abs(tt - a) <= 10 or abs(tt - b) <= 10] or [0.0])
            out[j, 4] = 1.0 if any(abs(g - tt) <= 60 for g in self.games) else 0.0
        return out

    def flash(self) -> np.ndarray:
        """How much the picture changes at every frame (30 s each side)."""
        if self._flash is None:
            self._flash = (segscan.novelty(self.x, segscan.SHORT, np.arange(len(self.x)), gap=3) if self.x is not None
                           else np.zeros(0, np.float32))
        return self._flash

    def candidates(self) -> list:
        """The moments a part could start at: where the picture switches, where the picture is newest, where the topic
        changes most, the middle of each long pause, a new game. In seconds, in order, a few seconds apart at least."""
        d, at = self.duration, []
        if self.x is not None:
            f = self.flash()
            for k in _peaks(f, 10, 0.6):                      # the picture switches (20 s apart at least)
                at.append(k * segscan.STEP)
            grid = np.arange(5, len(self.x), 5)               # the picture newest: every 10 s, peaks 2 minutes apart
            sc = segscan.novelty(self.x, segscan.LONG, grid)
            at += [float(grid[i]) * segscan.STEP for i in _peaks(sc, 12, 0.8)]
        if len(self.topic):
            at += [i * STEP for i in _peaks(self.topic, 2, 0.2)]
        for a, b in self.silences:                            # a short pause: its middle; a long one: its ends
            at += [(a + b) / 2] if b - a < 60 else [a + 2, b - 2]
        at += list(self.games)
        at += self.switches()
        out: list = []
        for t in sorted(at):
            if MIN_PART / 2 <= t <= d - MIN_PART / 2 and (not out or t - out[-1] >= 4):
                out.append(round(t, 2))
        return out


def _peaks(v: np.ndarray, radius: int, floor: float) -> list:
    """Indexes of v that are the highest within `radius` either side, and at least `floor`."""
    out = []
    for i in np.argsort(-v):
        if v[i] < floor:
            break
        if all(abs(int(i) - j) > radius for j in out):
            out.append(int(i))
    return sorted(out)


def chance(feats: np.ndarray, model: Optional[dict] = None, kind: Optional[np.ndarray] = None) -> np.ndarray:
    """The chance a part changes at each row of FEATS, with the learned weights (or PRIOR)."""
    w = dict(PRIOR, **(model or {}))
    z = np.full(len(feats), w["bias"], np.float64)
    for j, f in enumerate(FEATS):
        z += w[f] * feats[:, j]
    if kind is not None:
        z += KIND * kind
    return 1.0 / (1.0 + np.exp(-z))


# ---------------------------------------------------------------- the kinds of segment you named

def kind_of(ev: Evidence, a: float, b: float, bank: list, limit: float) -> tuple:
    """Which of your named segments a..b looks like: (index into bank, how far), or (-1, inf). The nearest one, if it's
    near enough (limit) and clearly nearer than any segment you named something else (NAME_RATIO): a kind of part you
    never named stays unnamed rather than taking the least unlike name."""
    if ev.desc is None or not bank:
        return -1, math.inf
    fa, fb = int(a / segscan.STEP), int(math.ceil(b / segscan.STEP))
    per: dict = {}
    for i, ex in enumerate(bank):
        d = segscan.likeness(ev.desc, fa, fb, ex["sig"])
        if d < per.get(ex["name"], (math.inf, -1))[0]:
            per[ex["name"]] = (d, i)
    ranked = sorted(per.values())
    far, best = ranked[0]
    # 5.25.0: with only one name learned there's nothing to tell it from, and a facecam over everything makes most of
    # a stream look a little alike: it had to be much nearer, or every part got that one name
    if len(ranked) == 1:
        limit *= ONE_NAME
    if far > limit or (len(ranked) > 1 and far > NAME_RATIO * ranked[1][0]):
        return -1, math.inf
    return best, far


def _kind_changes(ev: Evidence, times: list, bank: list, limit: float) -> np.ndarray:
    """1 where the 2 minutes before a time look like one of your named kinds and the 2 after like another."""
    out = np.zeros(len(times), np.float32)
    if len({x["name"] for x in bank}) < 2 or ev.desc is None:
        return out
    check = segscan._check(None)
    for j, t in enumerate(times):
        check()
        before = kind_of(ev, max(0.0, t - 120), t, bank, limit)[0]
        after = kind_of(ev, t, min(ev.duration, t + 120), bank, limit)[0]
        if before >= 0 and after >= 0 and bank[before]["name"] != bank[after]["name"]:
            out[j] = 1.0
    return out


# ---------------------------------------------------------------- the parts

EDGE_WHY = {"screen": "The screen changes here", "flash": "The screen changes here", "topic": "The topic changes here",
            "pause": "After a long pause", "game": "The game changes here", "kind": "Looks like another of your segments",
            "mine": "Where your segment starts"}


def _edge_reason(row: np.ndarray, kind: float, model: Optional[dict]) -> str:
    w = dict(PRIOR, **(model or {}))
    parts = {f: w[f] * float(row[j]) for j, f in enumerate(FEATS) if f != "same"}
    parts["kind"] = KIND * kind
    best = max(parts, key=lambda k: parts[k])
    return "screen" if best == "flash" else best


FLASH_BACK = 60.0         # 5.42.0: a cut found by the picture or a new category moves back this far at most


LONG_PART = 3600.0        # 6.58.0: a part longer than this gets a second look (_second_look); 45 to 75 minutes gave the same
LONG_EDGE = 300.0         # and is cut no nearer than this to its ends


def _second_look(ev: "Evidence", cuts: dict, by_start: list, starts: list, duration: float) -> list:
    """6.58.0 (issue 348): more cuts inside the very long parts of a stream with no category known. Someone carrying the
    camera around never switches the picture enough for the cuts above: whole evenings came out as parts of 2 hours. Not
    where the words say a game is played: a map isn't a new activity. Two streams with their category hidden went from 11
    of 28 changes found to 18, with 2 more cuts too many; four from one desk didn't change."""
    edges, far, out = [0.0] + sorted(cuts) + [duration], None, []
    for a, b in zip(edges, edges[1:]):
        said = by_start[bisect.bisect_left(starts, a):bisect.bisect_left(starts, b)]
        if b - a < LONG_PART or segname.spoken_game(segname._norm(" ".join(str(w.get("word", "")) for w in said)), (b - a) / 60.0):
            continue
        if far is None:
            far = [k * segscan.STEP for k in segscan.stretches(ev.whole)]
        for t in far:
            if a + LONG_EDGE <= t <= b - LONG_EDGE:
                t = _to_flash(ev, t)
                near = by_start[bisect.bisect_left(starts, t - SNAP_SCREEN - 30):bisect.bisect_right(starts, t + SNAP_SCREEN + 30)]
                out.append(snap(t, near, duration, SNAP_SCREEN))
    return out


def _to_flash(ev: "Evidence", t: float) -> float:
    """5.42.0: the moment the picture actually changes, in the minute before t. The switch is surest once the new
    activity has been on for a while, and Twitch's category is changed after the stream has: these parts started 20
    to 55 s late (the kitchen at 1:07:36 for 1:07:00, off Fortnite at 4:05:45 for 4:05:00)."""
    f = ev.flash()
    if not len(f):
        return t
    a, b = int(max(0.0, t - FLASH_BACK) / segscan.STEP), int((t + SNAP_SCREEN) / segscan.STEP) + 1
    seg = f[a:min(b, len(f))]
    if not len(seg) or float(seg.max()) < 0.3:
        return t
    # a sharp change right here already: the cut stays (the biggest in the minute can be a shot inside what came before)
    here = f[max(0, int((t - SNAP_SCREEN) / segscan.STEP)):int((t + SNAP_SCREEN) / segscan.STEP) + 1]
    if len(here) and float(here.max()) >= 0.8 * float(seg.max()):
        return t
    return round(float((a + int(np.argmax(seg))) * segscan.STEP), 2)


def _game_spans(chapters: list, duration: float) -> list:
    """The stretches Twitch's category is a game (not Just Chatting, IRL, Music...): [(start, end)]."""
    ch = sorted(((float(c.get("start", 0)), str(c.get("game") or "")) for c in chapters or []), key=lambda x: x[0])
    out = []
    for i, (a, g) in enumerate(ch):
        b = ch[i + 1][0] if i + 1 < len(ch) else duration
        if g and g.strip().lower() not in segname.CATEGORY:
            out.append((a, b))
    return out


BREAK_ALIKE = 0.12        # segscan.likeness under this: two quiet parts show the same screen (one BRB, one break)


def _join_breaks(cuts: dict, words: list, duration: float, ev: "Evidence") -> None:
    """5.42.0: two quiet parts side by side that show the same screen are one break. A BRB screen with music came out
    as four parts, cut at each gap in the music. Your own cuts stay."""
    if ev.desc is None:
        return
    talk = np.zeros(int(duration) + 2, np.float32)
    for w in words:
        talk[int(max(0, w["start"])):int(min(duration, w["end"])) + 1] = 1.0

    def quiet(a, b):
        return float(talk[int(a):int(b)].mean()) < QUIET_TALK if b - a >= 1 else False

    def frames(a, b):
        return int(a / segscan.STEP), int(math.ceil(b / segscan.STEP))

    while True:
        edges = [0.0] + sorted(cuts) + [round(duration, 2)]
        drop = None
        for a, t, b in zip(edges, edges[1:], edges[2:]):
            if cuts[t][1] in ("mine", "game") or cuts[t][0] > 1.0 or not (quiet(a, t) and quiet(t, b)):
                continue
            sig = segscan.signature(ev.desc, *frames(a, t))
            if sig and segscan.likeness(ev.desc, *frames(t, b), sig) < BREAK_ALIKE:
                drop = t
                break
        if drop is None:
            return
        cuts.pop(drop)


def find(words: list, duration: float, desc: Optional[np.ndarray] = None, score: Optional[np.ndarray] = None,
         games: Optional[list] = None, model: Optional[dict] = None, bank: Optional[list] = None,
         mine: Optional[list] = None, ev: Optional[Evidence] = None, name_limit: float = 0.0, progress=None,
         who: str = "", chapters: Optional[list] = None) -> list:
    """The parts of a stream, in order: [{"start", "end", "name", "words", "score", "talk", "quiet", "why", "edge",
    "named", "chance"}].
    words: [{"start", "end", "word"}] (absolute seconds). desc: segscan.describe() of its frames, if read.
    score: per-second interest (Moments' score), optional. games: [{"start", "game"}].
    model: learned weights (seglearn.model). bank: your named segments' signatures [{"name", "sig"}].
    mine: your own segments on this video [{"start", "end", "name"}], kept as they are.
    who: the streamer's name, to start each part's name with ("" when not known). chapters: Twitch's categories over
    the whole video [{"start", "game"}], the first one included (games is only where they change); defaults to games.
    progress: gets 0-1 as it goes (5.23.1; measured on a 6-hour VOD, 10,800 frames: about 5 s in all)."""
    progress = progress or (lambda f: None)
    if duration <= 0:
        return []
    games = games or []
    bank = bank or []
    limit = name_limit or NAME_LIMIT
    ev = ev or Evidence.build(words, duration, desc, games)
    # your segments: their edges are cuts, and nothing is cut inside them
    mine = sorted(({"start": max(0.0, float(m["start"])), "end": min(duration, float(m["end"])), "name": str(m.get("name") or "")}
                   for m in outer_only(list(mine or [])) if float(m["end"]) - float(m["start"]) >= MINE_MIN), key=lambda m: m["start"])
    inside = lambda t: any(m["start"] + 1 < t < m["end"] - 1 for m in mine)       # noqa: E731
    fixed = {}
    for m in mine:
        for t, why in ((m["start"], "mine"), (m["end"], "end")):
            if 1.0 < t < duration - 1.0 and not inside(t):
                fixed.setdefault(round(t, 2), why)

    cand = [t for t in ev.candidates() if not inside(t) and all(abs(t - f) >= MIN_GAP for f in fixed)]
    progress(0.5)
    feats = ev.features_at(cand)
    progress(0.8)
    kind = _kind_changes(ev, cand, bank, limit)
    p = chance(feats, model, kind)
    chosen: dict = {}
    in_game = _game_spans(chapters if chapters is not None else games, duration)
    strong = ev.switches()
    forced: set = set()
    for i, t in enumerate(cand):
        # 5.42.0: a clear switch for this stream cuts, outside a game (inside one, it's a lobby or a death screen)
        if p[i] < 0.5 and any(abs(t - k) < 1 for k in strong) and not any(a < t < b for a, b in in_game):
            p[i] = 0.55
            feats[i][FEATS.index("screen")] = max(feats[i][FEATS.index("screen")], 1.0)
            forced.add(i)
    used_games: set = set()
    for i in np.argsort(-p):
        if p[i] < 0.5:
            break
        t = cand[i]
        why = _edge_reason(feats[i], float(kind[i]), model)
        # 5.42.0: one cut for each change of Twitch category: a minute either side of it every candidate counts as
        # that change, and two of them were cut two minutes apart (2:00:34 and 2:02:42 around Fortnite starting)
        g = next((g for g in ev.games if abs(g - t) <= 60), None) if feats[i][FEATS.index("game")] else None
        if g is not None and g in used_games:
            continue
        # 5.42.0: inside one game's category, a pause or a change of topic is a lobby, a death or a quiet round, not a
        # new activity: Fortnite was cut three times at its lobbies. The picture switching still cuts.
        if why in ("pause", "topic") and any(a + 60 < t < b - 60 for a, b in in_game):
            continue
        if all(abs(t - c) >= (SWITCH_GAP if i in forced else MIN_GAP) for c in list(chosen) + list(fixed)):
            chosen[t] = (float(p[i]), why)
            if g is not None:
                used_games.add(g)
    # each found edge moved into a pause near it, so a part doesn't start mid-sentence. 5.32.0: only the words near it
    # are looked through (every word of the stream was, for every edge: seconds on a long VOD, the bar standing still)
    by_start = sorted(words, key=lambda w: float(w["start"]))
    starts = [float(w["start"]) for w in by_start]
    cuts: dict = {}
    for t, (pp, why) in chosen.items():
        if why in ("screen", "game"):
            t = _to_flash(ev, t)
        within = SNAP_SCREEN if why in ("screen", "kind") else SNAP
        near = by_start[bisect.bisect_left(starts, t - within - 30):bisect.bisect_right(starts, t + within + 30)]
        tt = snap(t, near, duration, within)
        cuts[tt] = (pp, why)
    for t, why in fixed.items():
        cuts[t] = (2.0, "mine" if why == "mine" else "screen")     # yours: never dropped
    # a part too short: the weaker of its edges goes
    while True:
        edges = [0.0] + sorted(cuts) + [round(duration, 2)]
        short = [(a, b) for a, b in zip(edges, edges[1:]) if b - a < MIN_PART and not any(abs(m["start"] - a) < 1 and abs(m["end"] - b) < 1 for m in mine)]
        drop = None
        for a, b in short:
            opts = [t for t in (a, b) if t in cuts and cuts[t][0] <= 1.0]
            if opts:
                drop = min(opts, key=lambda t: cuts[t][0])
                break
        if drop is None:
            break
        cuts.pop(drop)
    if ev.whole is not None:
        # 6.41.0: what the picture alone says has to hold for the whole stream, not only the minutes around it: one long
        # activity that keeps going between a few screens is one part
        # 6.56.1: a silence too, at half the price: a minute or two without a word while the same thing goes on isn't a new part
        half = {t for t, (pp, why) in cuts.items() if pp <= 1.0 and why == "pause"}
        stay = set(segscan.worth(ev.whole, list(cuts), {t for t, (pp, why) in cuts.items() if pp > 1.0 or why not in ("screen", "pause")}, half=half))
        cuts = {t: c for t, c in cuts.items() if t in stay}
        if ev.look is None:             # with the category known the stretches are cut better already, and this lost one
            more = _second_look(ev, cuts, by_start, starts, duration)
            cuts.update({t: (0.55, "screen") for t in more})
            # nothing more found: the camera stays put, and a cut with the same room either side isn't one
            back = {t for t in segscan.returns(ev.whole, list(cuts), 0.0 if more else segscan.SAME_ROOM) if cuts[t][0] <= 1.0 and cuts[t][1] != "game"}
            cuts = {t: c for t, c in cuts.items() if t not in back}
    _join_breaks(cuts, words, duration, ev)
    edges = [0.0] + sorted(cuts) + [round(duration, 2)]
    parts = [(a, b) for a, b in zip(edges, edges[1:]) if b - a >= 1.0]
    out = _describe_parts(parts, cuts, words, duration, score, games if chapters is None else chapters, bank, mine, ev,
                          limit, who)
    progress(1.0)
    return out


NAME_LIMIT = 0.15        # segscan.likeness under this: maybe the same kind of screen as one of your named segments
NAME_RATIO = 0.6         # and at most this much as far as from any segment named something else
MOVING = 0.4             # how far a part's frames are from its usual one: a waiting screen measured 0.0 to 0.3, games 0.6 to 2.2


def _moving(desc: Optional[np.ndarray], a: float, b: float) -> bool:
    """6.32.0: the picture of a..b keeps changing. A game or a video played without a word said, on a stream whose words
    were heard, was called a break: every part of one was "Takes a break (2)", "(3)", ..."""
    if desc is None:
        return False
    d = desc[int(math.ceil(a / segscan.STEP)) + 1:int(b / segscan.STEP) - 1]      # without the frames at its edges
    if len(d) < 5:
        return False
    return float(np.linalg.norm(d - np.median(d, axis=0), axis=1).mean()) > MOVING


ONE_NAME = 0.5           # with only one name learned, this much of NAME_LIMIT


def _describe_parts(parts: list, cuts: dict, words: list, duration: float, score, chapters: list, bank: list, mine: list,
                    ev: Evidence, limit: float, who: str = "") -> list:
    counts = [Counter() for _ in parts]
    raw: list = [[] for _ in parts]
    mins: list = [[] for _ in parts]
    talked = [0.0 for _ in parts]
    check = segscan._check(None)
    firsts = [a for a, _ in parts]          # parts are in order and don't overlap: the one a word is in by bisection
    for n, w in enumerate(words):
        if n % 5000 == 0:
            check()
        mid = (float(w["start"]) + float(w["end"])) / 2
        i = bisect.bisect_right(firsts, mid) - 1
        if i >= 0 and parts[i][0] <= mid < parts[i][1]:
            counts[i].update(tokens(w.get("word", "")))
            raw[i].append(str(w.get("word", "")))
            mins[i].append(int(mid // 60))
            talked[i] += max(0.0, float(w["end"]) - float(w["start"]))
    df, total = Counter(), Counter()
    for c in counts:
        df.update(set(c))
        total.update(c)
    sc = None if score is None or not len(score) else np.nan_to_num(np.asarray(score, dtype=np.float32))
    base = float(np.median(sc)) if sc is not None else 0.0
    out, abouts = [], []
    for i, (a, b) in enumerate(parts):
        talk = min(1.0, talked[i] / max(1.0, b - a))
        busy = float(np.clip(sc[int(a):int(math.ceil(b))] - base, 0, None).mean()) if sc is not None and b > a and len(sc[int(a):int(math.ceil(b))]) else 0.0
        quiet = talk < QUIET_TALK and busy < 0.3 and ev.heard
        moving = quiet and _moving(ev.desc, a, b)
        yours = next((m for m in mine if abs(m["start"] - a) < 1 and abs(m["end"] - b) < 1), None)
        named, kind = "", ""
        # 5.25.0: what the streamer is doing ("Pokimane plays League of Legends", "... talks about ordering lunch")
        auto, kind, about = segname.describe(raw[i], b - a, segname.chapter_at(chapters, a, b), quiet, df, len(parts),
                                             _STOP, who, moving, mins[i], total)
        if yours and yours["name"]:
            name, named = yours["name"], "mine"
        else:
            k, _ = kind_of(ev, a, b, bank, limit)
            ch = segname.chapter_at(chapters, a, b)
            game = segname.activity(segname._norm(" ".join(raw[i])), (b - a) / 60.0, ch, quiet, moving)
            # only the part's own words or category can say it isn't that game: with neither, the picture decides
            if k >= 0 and (not (raw[i] or ch) or segname.learned_fits(bank[k]["name"], *game)):
                name, named = bank[k]["name"], bank[k]["name"]
            else:
                name = auto
        abouts.append(about)
        why = "Nobody talks, but the picture keeps moving" if moving else "Mostly quiet (a break?)" if quiet else ("Lots happening" if busy >= 1.0 else "Talking" if talk >= 0.5 else "")
        edge = "start" if i == 0 else cuts.get(a, (0.0, "screen"))[1]
        out.append({"start": round(a, 2), "end": round(b, 2), "name": name, "words": sum(counts[i].values()),
                    "score": round(busy + talk, 2), "talk": round(talk, 2), "quiet": quiet, "why": why,
                    "edge": edge, "named": named, "kind": kind, "about": about,
                    "chance": round(min(1.0, cuts.get(a, (1.0, ""))[0]), 2)})
    # no two parts with the same name: the second react to a video is told apart by what's said in it. Your own
    # segments keep their names as you typed them.
    free = [j for j, p in enumerate(out) if p["named"] != "mine"]
    for j, n in zip(free, segname.distinct([out[j]["name"] for j in free], [abouts[j] for j in free])):
        out[j]["name"] = n
    return out
