"""
Targets (5.5): streamers Clip Radar starts clipping on its own as soon as they go live. Twitch's and YouTube's answers
are made up here, and so is starting a live session; the rest is real (the list, the watcher's rounds, the routes).

  python tests/test_targets.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_targets_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_targets_w_")
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
os.environ["CLIPRADAR_FAKE_NOTIFY"] = "1"
os.environ["CLIPRADAR_FAKE_DISCORD"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


import exports  # noqa: E402
import live_glue  # noqa: E402
import server  # noqa: E402
import targets  # noqa: E402

# ---- what counts as a target
p = targets.parse("twitch.tv/Shroud")
check("a Twitch link is a target", p and p["platform"] == "twitch" and p["channel"] == "shroud", p)
check("so is a bare Twitch name", (targets.parse("@xQc") or {}).get("channel") == "xqc")
p = targets.parse("https://www.youtube.com/@LudwigAhgren")
check("and a YouTube channel, watched on its /live page", p and p["platform"] == "youtube"
      and p["source"] == "https://www.youtube.com/@LudwigAhgren/live", p)
check("a single video or a VOD isn't", targets.parse("https://www.youtube.com/watch?v=dQw4w9WgXcQ") is None
      and targets.parse("https://www.twitch.tv/videos/123456789") is None)
s = targets.clean_settings({"mode": "review", "frequency": "lots", "min_quality": 500, "length": "45", "save_vod": False, "x": 1})
import autoexport  # noqa: E402
check("settings are checked (6.0.0: no mode, hands-free was removed)", s == {"frequency": "lots", "preset": "any", "min_quality": 90, "length": 45,
                                    "save_vod": False, "prep_songs": True, "auto_export": autoexport.DEFAULTS, "alert": True,
                                    "min_len": 15.0, "max_len": 120.0}, s)
check("Export when saved is off unless turned on (5.18.0)", targets.clean_settings({})["auto_export"]["on"] is False
      and targets.clean_settings({"auto_export": {"on": True, "music": "mute", "size": "9000"}})["auto_export"]
      == dict(autoexport.DEFAULTS, on=True, music="mute"))
check("Recognise songs while recording is on unless turned off (5.8)",
      targets.clean_settings({"prep_songs": False})["prep_songs"] is False and targets.clean_settings({})["prep_songs"] is True)

# ---- the list
a = targets.add("shroud", {"mode": "hands", "save_vod": False}, {"opts": {"layout": "split"}, "model": "small", "junk": 1})
check("6.0.0: a target saved as hands-free loads as review (no mode is kept; its moments wait for you)",
      "mode" not in a["settings"] and a["settings"]["save_vod"] is False, a["settings"])
targets.add("https://www.youtube.com/@somechannel")
try:
    targets.add("twitch.tv/SHROUD")
    dup = False
except ValueError:
    dup = True
check("the same streamer can't be added twice", dup)
try:
    targets.add("not a channel at all!")
    bad = False
except ValueError as e:
    bad = "Twitch channel" in str(e)
check("something that isn't a channel says what to type", bad)
ts = targets.load()
check("kept with their settings and what Live clipping sends (and nothing else)", len(ts) == 2 and ts[0]["settings"]["save_vod"] is False
      and ts[0]["params"] == {"opts": {"layout": "split"}, "model": "small"}, ts[0])

# ---- the watcher: live sessions made up
started = []


class Sess:
    n = 0

    def __init__(self, src, body):
        self.id = f"s{Sess.n}"
        Sess.n += 1
        self.source, self.body, self.status, self.extra, self.title = src, body, "recording", {}, src
        self.seg_dir = os.path.join(os.environ["CLIPRADAR_WORK"], self.id, "segments")
        self._finished = False
        self.save_vod, self.prep_songs = bool(body.get("save_vod")), bool(body.get("prep_songs"))
        self.frequency, self.min_quality, self.weights, self.length = "normal", 0, {}, 0.0
        server.live_sessions[self.id] = self

    def set_frequency(self, level):
        self.frequency = level


def fake_start(src, body):
    s = Sess(src, body)
    started.append(s)
    return s


live_glue.start_live_session = fake_start
TW = {"shroud": ""}
YT = {"html": "<html>offline</html>"}
gql = lambda q: {"data": {"users": [{"login": k, "stream": {"id": v} if v else None} for k, v in TW.items()]}}  # noqa: E731
yt = lambda url: YT["html"]  # noqa: E731
now = [1_000_000.0]


def round_(**k):
    now[0] += 61
    targets.check(server, now=now[0], twitch=gql, youtube=yt, force=True, **k)


round_()
v = {t["channel"]: t for t in targets.view(server)["targets"]}
check("offline targets start nothing and say they're waiting", not started and "Offline" in v["shroud"]["note"], v["shroud"]["note"])

TW["shroud"] = "111"
round_()
check("a target that goes live starts clipping with its own settings", len(started) == 1
      and started[0].source == "https://www.twitch.tv/shroud" and "hands_free" not in started[0].body
      and started[0].body["save_vod"] is False and started[0].body["prep_songs"] is True and started[0].body["opts"] == {"layout": "split"} and started[0].body["target"] == a["id"]
      and started[0].body["auto_export"]["on"] is False,
      started[0].body if started else None)
round_()
check("and only once while it's being clipped", len(started) == 1)
v = {t["channel"]: t for t in targets.view(server)["targets"]}
check("the screen shows it live, with its session", v["shroud"]["live"] is True and v["shroud"]["session"] == started[0].id, v["shroud"])

# 5.41.0: settings changed while it's live reach the recording it started; saving waits for the next stream
targets.update(a["id"], {"settings": {"min_quality": 50, "frequency": "lots", "preset": "gaming", "save_vod": True,
                                      "min_len": 90, "max_len": 300}})
sess = started[0]
check("a changed lowest score, frequency and stream type reach the running recording",
      sess.min_quality == 50 and sess.frequency == "lots" and sess.weights.get("key") == "gaming",
      (sess.min_quality, sess.frequency, sess.weights.get("key")))
check("changing the length range applies to active clipping and survives restart",
      sess.length_range == (90, 300) and sess.extra["params"]["max_len"] == 300)
check("Save the whole stream can't start part way: it isn't turned on", sess.save_vod is False)
v = {t["channel"]: t for t in targets.view(server)["targets"]}
check("and the screen says it starts with their next stream", "Save the whole stream starts with their next stream"
      in v["shroud"]["next"], v["shroud"]["next"])
targets.update(a["id"], {"settings": {"save_vod": False}})
v = {t["channel"]: t for t in targets.view(server)["targets"]}
check("put back: nothing waits, so nothing is said", v["shroud"]["next"] == "", v["shroud"]["next"])

# you stop it: not started again for this stream, but for the next one
started[0].extra["user_stopped"] = True
started[0].status = "stopped"
round_()
check("stopped by you: not started again during that stream", len(started) == 1)
v = {t["channel"]: t for t in targets.view(server)["targets"]}
check("and it says so", "stopped" in v["shroud"]["note"], v["shroud"]["note"])
TW["shroud"] = ""
round_()
TW["shroud"] = "222"
now[0] += targets.COOLDOWN
round_()
check("their next stream starts clipping again", len(started) == 2 and started[1].source == "https://www.twitch.tv/shroud")

# the stream ends on its own: Twitch may still say live for a moment; it's not started again straight away
started[1].status = "ended"
round_()
check("a stream that just ended isn't started again from an out-of-date answer", len(started) == 2)

# no free slot
started[1].status = "ended"
for s in started:
    s.status = "ended"
TW["shroud"] = ""
round_()
blockers = [Sess("https://www.twitch.tv/other1", {}), Sess("https://www.twitch.tv/other2", {}), Sess("https://www.twitch.tv/other3", {})]
exports_load = exports.load
exports.load = lambda: dict(exports_load(), lives=3)
TW["shroud"] = "333"
now[0] += targets.COOLDOWN
round_()
v = {t["channel"]: t for t in targets.view(server)["targets"]}
check("live with no free slot: says so and starts nothing", len(started) == 2 and "already being clipped" in v["shroud"]["note"],
      v["shroud"]["note"])
for b in blockers:
    b.status = "stopped"
round_()
for b in blockers:
    server.live_sessions.pop(b.id, None)
check("and starts as soon as a slot frees up", len(started) == 3)
exports.load = exports_load

# switched off, and YouTube
for s in started:
    s.status = "ended"
targets.update(a["id"], {"on": False})
TW["shroud"] = "444"
now[0] += targets.COOLDOWN
round_()
check("a target switched off isn't started", len(started) == 3)
YT["html"] = '<link rel="canonical" href="https://www.youtube.com/watch?v=abcdefghijk">..."isLiveNow":true...'
round_()
check("a YouTube target that goes live starts clipping its live page", len(started) == 4
      and started[3].source == "https://www.youtube.com/@somechannel/live", started[-1].source if started else None)
check("YouTube's live page read for the video it's streaming", targets.youtube_live("@x", yt) == "abcdefghijk")
check("Twitch asked once for every target", targets.twitch_live(["A", "b"], lambda q: {"data": {"users": [
    {"login": "a", "stream": {"id": "9"}}, {"login": "b", "stream": None}]}}) == {"a": "9", "b": ""})

# ---- through the app
srv, url = server.start(7997)


def api(path, body=None):
    req = urllib.request.Request(url + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=20).read())
    except urllib.error.HTTPError as e:
        return {"status": e.code, **json.loads(e.read() or b"{}")}


r = api("/api/targets/add", {"source": "twitch.tv/pokimane", "settings": {"frequency": "more"}})
check("Home › Targets adds one", any(t["channel"] == "pokimane" and t["settings"]["frequency"] == "more" for t in r.get("targets", [])), r)
check("its list comes back without what Live clipping sends", all(t.get("params") is None for t in api("/api/targets")["targets"]))
tid = next(t["id"] for t in api("/api/targets")["targets"] if t["channel"] == "pokimane")
r = api("/api/targets/update", {"id": tid, "settings": {"frequency": "lots"}})
check("changes its settings", next(t for t in r["targets"] if t["id"] == tid)["settings"]["frequency"] == "lots")
api("/api/targets/update", {"id": tid, "settings": {"auto_export": {"on": True, "words": "bleep"}}})
r = api("/api/targets/update", {"id": tid, "settings": {"auto_export": {"music": "mute"}}})
ae = next(t for t in r["targets"] if t["id"] == tid)["settings"]["auto_export"]
check("one choice of Export when saved changes and the others stay (5.18.0)", ae["on"] is True and ae["words"] == "bleep"
      and ae["music"] == "mute", ae)
check("a bad one says what to type", api("/api/targets/add", {"source": "??"}).get("status") == 400)
api("/api/targets/update", {"id": "*", "params": {"opts": {"layout": "full"}, "model": "medium"}})
check("Home brings every target up to date with the style you use now", all(
    t["params"] == {"opts": {"layout": "full"}, "model": "medium"} for t in targets.load()), [t["params"] for t in targets.load()])
r = api("/api/targets/remove", {"id": tid})
check("and removes it", all(t["id"] != tid for t in r["targets"]))
check("the watcher runs with the app", api("/api/targets").get("watching") is True)

# ---- 5.23.0: an alert when a target goes live
import discordhook  # noqa: E402
import notify  # noqa: E402
HOOK = "https://discord.com/api/webhooks/123456789012/" + "a" * 68
check("alerts: a Windows notification and one in Clip Radar unless turned off, no Discord until a webhook is given",
      targets.alerts() == {"desktop": True, "app": True, "discord": "", "trouble": True}, targets.alerts())
try:
    targets.set_alerts({"discord": "https://example.com/not-a-webhook"})
    refused = False
except ValueError as e:
    refused = "Discord webhook" in str(e)
check("a Discord link that isn't a webhook is refused, saying where to find one", refused)
check("a webhook is kept, and the targets with it", targets.set_alerts({"discord": HOOK})["discord"] == HOOK and len(targets.load()) >= 1)
for k in list(targets.state):
    targets.state[k].pop("alerted", None)
notify.SENT.clear()
discordhook.SENT.clear()
targets.recent.clear()
b = targets.add("twitch.tv/newstreamer")
TW["newstreamer"] = ""
round_()
check("offline: no alert", not notify.SENT and not targets.recent)
TW["newstreamer"] = "900"
round_()
import time as _t  # noqa: E402
for _ in range(50):
    if discordhook.SENT:
        break
    _t.sleep(0.05)
check("live: a Windows notification, saying who and where", [x for x in notify.SENT if x[0] == "newstreamer is live"]
      and "Twitch" in notify.SENT[-1][1], notify.SENT)
check("a message in Clip Radar, for every screen", any(x["name"] == "newstreamer" for x in targets.recent_alerts()), targets.recent)
check("and in Discord, with the link to the stream", any("newstreamer" in json.dumps(x) and "twitch.tv/newstreamer" in json.dumps(x)
                                                         for x in discordhook.SENT), discordhook.SENT)
n = len(notify.SENT)
round_()
round_()
check("once for each stream, not every round it's live", len(notify.SENT) == n, notify.SENT)
targets.state.clear()                     # Clip Radar opened again during the same stream
round_()
check("not again when Clip Radar is opened during the same stream", len(notify.SENT) == n, notify.SENT)
TW["newstreamer"] = ""
round_()
TW["newstreamer"] = "901"
now[0] += targets.COOLDOWN
round_()
check("their next stream: told again", len(notify.SENT) == n + 1, notify.SENT)
targets.update(b["id"], {"settings": {"alert": False}})
TW["newstreamer"] = "902"
now[0] += targets.COOLDOWN
round_()
check("a target with its alert off isn't told about (it's still clipped)", len(notify.SENT) == n + 1, notify.SENT)
targets.set_alerts({"desktop": False, "app": False, "discord": ""})
targets.update(b["id"], {"settings": {"alert": True}})
TW["newstreamer"] = "903"
now[0] += targets.COOLDOWN
round_()
check("every way off: nothing told", len(notify.SENT) == n + 1)
r = api("/api/targets/alerts", {"desktop": True, "app": True, "test": True})
check("Send a test: told every way that's on, said back", r["tested"] == {"desktop": True, "app": True} and r["alerts"]["desktop"] is True
      and notify.SENT[-1][0].endswith("(a test)"), r.get("tested"))
check("the screens see the alerts (/api/status)", any(x.get("test") for x in api("/api/status").get("live_alerts", [])))
r = api("/api/targets/alerts", {"discord": "nope"})
check("the route refuses a bad webhook with what to do", "error" in r and "Webhooks" in r["error"], r)

# ---- 6.64.0: a slow answer about a target doesn't hold up the screens
import threading  # noqa: E402
import time  # noqa: E402
asked, answer = threading.Event(), threading.Event()
targets.add("https://www.youtube.com/@slowone")
slow = threading.Thread(target=lambda: targets.check(server, force=True, twitch=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("off")),
                                                    youtube=lambda *a, **k: (asked.set(), answer.wait(10), "")[2]))
slow.start()
asked.wait(10)
t0 = time.time()
targets.recent_alerts(), targets.view(server), targets.alerts()
took = time.time() - t0
answer.set()
slow.join()
check("the screens don't wait for YouTube's answer about a target", asked.is_set() and took < 1, took)

# ---- 6.63.0: a targets.json that can't be read for a moment doesn't take the targets with it
had = [t["id"] for t in targets.load()]
real_read = targets.persist.read_json
targets.persist.read_json = lambda p, d=None: d if p.endswith("targets.json") else real_read(p, d)
targets.set_params({"model": "small"})
targets.persist.read_json = real_read
check("a failed read, then a save: every target is still there", had and [t["id"] for t in targets.load()] == had, (had, targets.load()))
with open(targets._file(), "w") as f:
    f.write('{"targets": [')                # cut off half-way
check("a damaged file: the backup is used", [t["id"] for t in targets.load()] == had, targets.load())
check("the damaged one is set aside, once", len([targets.load() for _ in range(3)]) and
      sum(".unreadable-" in f for f in os.listdir(os.path.dirname(targets._file()))) in (1, 2), os.listdir(os.path.dirname(targets._file())))

print(f"\n{len(failures)} failed" if failures else "\nall passed")
os._exit(1 if failures else 0)
