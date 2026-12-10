"""
Unit tests for 5.27 gaming streams: the game's gunfire and explosions aren't the streamer reacting (they count
for less in the score, sudden reactions and chat agreeing), a clip of a fight starts where the fight did, and
gaming chat ("CLUTCH", "1v4", "he threw", a lone "rip") is read as reactions.

  python tests/test_gaming.py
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
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import numpy as np  # noqa: E402

import audio_events  # noqa: E402
import detect  # noqa: E402
import engine  # noqa: E402
import learning  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


N = 1200


def make_an(fights=(), shouts=(), chat_spikes=(), loud_at=(), quiet=(), game=True, preset="gaming", seed=3):
    """A 20-minute stream. fights: (start, end) of gunfire and explosions (loud, and the sound detector hears
    them). shouts: (t, d) the streamer screaming. chat_spikes: (t, d, amount). loud_at: (t, d, dB) plain loud.
    game: False makes it an analysis from before 5.27, whose sound scan has no "game"."""
    rng = np.random.default_rng(seed)
    loud = np.full(N, -30.0, dtype=np.float32) + rng.normal(0, 1.0, N).astype(np.float32)
    rate = rng.poisson(2, N).astype(np.float32)
    ev = {k: np.full(N, 0.02, dtype=np.float32) for k in ("laugh", "scream", "cheer", "speech", "music", "game")}
    for a, b in quiet:
        loud[a:b] = -55
    for a, b in fights:
        loud[a:b] = -8 + rng.normal(0, 1.5, b - a).astype(np.float32)
        ev["game"][a:b] = 0.85
    for t, d in shouts:
        loud[t:t + d] = -6
        ev["scream"][t:t + d] = 0.9
    for t, d, db in loud_at:
        loud[t:t + d] = db
    for t, d, amount in chat_spikes:
        rate[t:t + d] += amount
    if not game:
        del ev["game"]
    an = engine.score_signals(loud, [], N, float(N), 6.0, 55, rate=rate, stats={}, events=ev)
    detect.enrich(an, [], 6.0, None, rate=rate)
    an.combine(55, detect.preset(preset))
    return an


def peak_in(an, a, b):
    return float(an.score[a:b].max())


# ---------------------------------------------------------------- the sound detector listens for the game
check("the sound detector has a group for gunfire and explosions",
      audio_events.GROUPS.get("game") == [426, 427, 428, 429, 430, 436], audio_events.GROUPS.get("game"))
check("live clipping's scanner hands it on too", "game" in audio_events.Scanner().result(5))

# ---------------------------------------------------------------- gunfire nobody reacted to
fight = make_an(fights=[(300, 330)])
same_loud = make_an(fights=[(300, 330)], game=False)
check("a firefight nobody reacted to scores less than the same loudness before 5.27",
      peak_in(fight, 300, 330) < 0.6 * peak_in(same_loud, 300, 330),
      (peak_in(fight, 300, 330), peak_in(same_loud, 300, 330)))
bd = detect.breakdown(fight, 315)
check("and the breakdown says why: a part of its own, taken off", bd.get("game", 0) < -0.3, bd)
check("an analysis from before 5.27 (no gunfire level) scores as it did",
      "game" not in same_loud.parts and not detect.game_level(same_loud).any())
other = make_an(fights=[(300, 330)], preset="irl")
check("other stream types take gunfire down too, Gaming most",
      peak_in(fight, 300, 330) < peak_in(other, 300, 330) < peak_in(same_loud, 300, 330),
      (peak_in(fight, 300, 330), peak_in(other, 300, 330), peak_in(same_loud, 300, 330)))
check("quiet stretches aren't changed", np.allclose(fight.score[100:200], same_loud.score[100:200], atol=1e-4))

# ---------------------------------------------------------------- a real moment beats a bigger firefight
an = make_an(fights=[(300, 340)], shouts=[(700, 4)], chat_spikes=[(702, 8, 25)])
check("the streamer screaming with chat beats a louder firefight nobody reacted to",
      peak_in(an, 695, 720) > 2 * peak_in(an, 300, 340), (peak_in(an, 695, 720), peak_in(an, 300, 340)))
clips = engine.pick_clips(an, count=1, min_len=15, max_len=90)
check("and is the clip picked", clips and clips[0].start < 700 < clips[0].end, [(c.start, c.end) for c in clips])

# ---------------------------------------------------------------- sudden reactions and chat agreeing
gun = make_an(quiet=[(485, 500)], fights=[(500, 504)])
voice = make_an(quiet=[(485, 500)], loud_at=[(500, 4, -3)], game=False)
check("a gunshot after a quiet stretch isn't a sudden reaction",
      float(gun.react[500:506].max()) < 0.5 * float(voice.react[500:506].max()),
      (float(gun.react[500:506].max()), float(voice.react[500:506].max())))
ag_gun = make_an(fights=[(600, 612)], chat_spikes=[(604, 8, 25)])
ag_voice = make_an(loud_at=[(600, 12, -8)], chat_spikes=[(604, 8, 25)], game=False)
check("chat going off during gunfire isn't chat agreeing with the streamer",
      float(detect.agreement(ag_gun)[600:620].max()) < float(detect.agreement(ag_voice)[600:620].max()),
      (float(detect.agreement(ag_gun)[600:620].max()), float(detect.agreement(ag_voice)[600:620].max())))

# ---------------------------------------------------------------- a clutch: the clip shows the fight
an = make_an(fights=[(900, 945)], shouts=[(945, 4)], chat_spikes=[(946, 10, 40)])
peak = int(np.argmax(an.score[940:970])) + 940
fs = detect.fight_start(an, peak, 60)
check("finds where the fight leading into the moment began", fs is not None and 895 <= fs <= 903, (peak, fs))
st, en, _ = engine.smart_bounds(an, peak, max_len=120)
check("and the clip starts as the fight did", st <= fs - 2 and en > peak, (st, en, fs))
st2, en2, _ = engine.smart_bounds(an, peak, max_len=30)
check("a clip that has to be short still keeps the reaction", st2 < peak < en2 and en2 - st2 <= 31.6, (st2, en2, peak))
gap = make_an(fights=[(900, 915), (918, 945)], shouts=[(945, 4)], chat_spikes=[(946, 10, 40)])
check("a short pause in the shooting (reloading) doesn't end the fight",
      (detect.fight_start(gap, peak, 60) or 999) <= 903, detect.fight_start(gap, peak, 60))
late = make_an(fights=[(900, 935)], shouts=[(945, 4)], chat_spikes=[(946, 10, 40)])
lpeak = int(np.argmax(late.score[940:970])) + 940
check("the shout can come up to 12 s after the last shot (seen in a real Valorant stream: the round ends, then the "
      "reaction) and the fight still counts", (detect.fight_start(late, lpeak, 60) or 999) <= 903,
      (lpeak, detect.fight_start(late, lpeak, 60)))
too_late = make_an(fights=[(900, 925)], shouts=[(945, 4)], chat_spikes=[(946, 10, 40)])
check("but shooting that ended 20 s before isn't what led to it",
      detect.fight_start(too_late, int(np.argmax(too_late.score[940:970])) + 940, 60) is None)
calm = make_an(shouts=[(945, 4)], chat_spikes=[(946, 10, 40)])
check("no fight before the moment: nothing changes", detect.fight_start(calm, peak, 60) is None)
old = make_an(fights=[(900, 945)], shouts=[(945, 4)], chat_spikes=[(946, 10, 40)], game=False)
check("nor for an analysis from before 5.27", detect.fight_start(old, peak, 60) is None)
far = make_an(fights=[(800, 945)], shouts=[(945, 4)], chat_spikes=[(946, 10, 40)])
fs_far = detect.fight_start(far, peak, 60)
check("a long fight is only followed back as far as asked", fs_far is not None and fs_far >= peak - 61, fs_far)

# ---------------------------------------------------------------- gaming chat
w = engine.chat_weight
for msg, kind in (("CLUTCH", "hype"), ("clutchhhh", "hype"), ("1v4", "hype"), ("he's so cracked", "hype"),
                  ("ACE", "hype"), ("what a play", "hype"), ("noscope", "hype"), ("he threw", "fail"),
                  ("rip", "fail"), ("riiip", "fail"), ("skill issue", "fail"), ("choked", "fail"),
                  ("JUMPSCARE", "shock")):
    check(f"{msg!r} is a {kind} reaction", engine.is_reaction(msg) and engine.reaction_kind(msg) == kind,
          (w(msg), engine.reaction_kind(msg)))
for msg in ("an ace player", "rip my sub", "sold out", "the diff is small", "1v1 me", "germany"):
    check(f"{msg!r} is still plain talk", not engine.is_reaction(msg), (w(msg), engine.reaction_kind(msg)))
check("'clutch' said three times counts a little more, not three times as much",
      w("clutch") < w("clutch clutch clutch") < 2 * w("clutch"), (w("clutch"), w("clutch clutch clutch")))

# ---------------------------------------------------------------- the words in the app
hint = detect.PRESETS["gaming"]["hint"]
check("the Gaming stream type says what it does with gunfire and fights", "gunfire" in hint and "fight" in hint, hint)
check("What it learned lists the rule", any("Gunfire" in r for r in learning.RULES))


# 5.42.0: "ace" in a stream where Ace is someone: chat greeting them isn't a 1v5
import analysis  # noqa: E402
names = analysis.names_in([(i, "respect ace") for i in range(6)] + [(9, "ACE"), (10, "thats ace")])
check("a word chat mostly says inside sentences is a name in this stream", names == frozenset({"ace"}), names)
check("there a lone \"ACE\" is a greeting, not hype", analysis.chat_weight("ACE", names) == analysis.chat_weight("hello"))
check("elsewhere it's an ace", analysis.chat_weight("ACE") > analysis.chat_weight("hello")
      and not analysis.names_in([(i, "ACE") for i in range(9)]))
check("\"ACE ACE ACE\" is one word said three times: an ace too", analysis.chat_weight("ACE ACE ACE") > analysis.chat_weight("ACE"))
check("gunfire is taken down from the level a real Fortnite stream's mostly is (5.42.0)", detect.GAME_FROM <= 0.07)

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
