"""
Static mockups for docs/plans/learning-from-views.md, built on the app's real stylesheet (web/src/styles/tokens.css
and app.css) plus mock.css (the classes the plan proposes). Writes one HTML file per screen next to this script.

    python docs/images/plans/learning-from-views/mockups/build.py
    node docs/images/plans/learning-from-views/mockups/shoot.mjs      # PNGs into the folder above, at 2x

The pages load /web/src/styles/*.css and fonts from /ui/fonts/, so serve them with serve.py (repo root, /ui -> src/ui).
The streamers, accounts, titles and numbers are made up.
"""

import os

HERE = os.path.dirname(os.path.abspath(__file__))
RAIL = [("home", "Home"), ("review", "Moments"), ("exports", "Exports"), ("results", "Results"),
        ("vod", "Export VOD"), ("segments", "Segments"), ("settings", "Settings")]


def page(title: str, on: str, body: str, status: str = "Ready", badge: dict | None = None) -> str:
    badge = badge or {}
    rail = "".join(
        f'<a href="#{i}" class="{"on" if i == on else ""}"'
        f'{" aria-current=page" if i == on else ""}>{label}'
        + (f'<b class="badge" aria-label="{badge[i][1]}">{badge[i][0]}</b>' if i in badge else "")
        + "</a>" for i, label in RAIL)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<link rel="stylesheet" href="/web/src/styles/tokens.css">
<link rel="stylesheet" href="/web/src/styles/app.css">
<link rel="stylesheet" href="mock.css">
</head><body><div id="root"><div class="app">
<header class="top"><span class="brand">Clip Radar</span><span class="top-acts"><button class="btn ghost sm">Quit</button></span></header>
<nav class="rail" aria-label="Screens">{rail}</nav>
<main class="main">{body}</main>
<footer class="status-bar">{status}</footer>
</div></div></body></html>"""


def chip(p: str) -> str:
    return f'<span class="plat {p}">{"YouTube" if p == "youtube" else "TikTok"}</span>'


def vs(pct, text=None) -> str:
    if pct is None:
        return f'<span class="coll">{text}</span>'
    word = text or (f"Better than {pct}%" if pct >= 50 else f"Better than {pct}%")
    cls = "" if pct >= 50 else "lo"
    return (f'<div class="vs" title="Compared with your last 60 posts on this platform, at 7 days">'
            f'<span class="track"><u></u><b style="left:calc({pct}% - 1px)"></b></span>'
            f'<span class="{cls}">{word}</span></div>')


HEAD = """
<header class="view-head">
  <h1 id="res-title">Results</h1>
  <span class="muted">{summary}</span>
  <label class="ex-source">Account
    <select class="input"><option>All accounts</option></select></label>
  <div class="seg" role="radiogroup" aria-label="Platform">
    <span class="tip"><button role="radio" class="on" aria-checked="true">Both</button></span>
    <span class="tip"><button role="radio">TikTok</button></span>
    <span class="tip"><button role="radio">YouTube Shorts</button></span></div>
  <label class="ex-source">Posted in
    <select class="input"><option>Last 90 days</option></select></label>
  <span class="grow" style="flex:1"></span>
  <span class="tip"><button class="btn ghost">Check now</button></span>
</header>"""

# ---------------------------------------------------------------- 1. Results, with numbers

ROWS = [
    ("a", "He really thought that would work", "nova_plays", "tiktok", "Tue 26 Nov, 19:40", "84.2k", 91, "7-day"),
    ("b", "CHAT CALLED IT 😭", "nova_plays", "youtube", "Tue 26 Nov, 19:52", "31.0k", 77, "7-day"),
    ("c", "“Don't you dare press that button”", "jessjams", "tiktok", "Sat 23 Nov, 21:05", "12.9k", 48, "7-day"),
    ("d", "The scream at the end 💀", "nova_plays", "tiktok", "Thu 28 Nov, 18:30", "22.4k", None, "so far · 2 days"),
    ("a", "Nobody saw that coming", "rhinogg", "youtube", "Fri 29 Nov, 20:10", "1.8k", None, "so far · 1 day"),
    ("b", "She went quiet for a reason", "jessjams", "tiktok", "Sat 30 Nov, 12:02", "—", None, "first check at 13:02"),
    ("c", "When the lag hits at the worst time", "rhinogg", "tiktok", "Fri 22 Nov, 17:15", "3.1k", 22, "7-day"),
]


def row(r, sel=False):
    th, title, streamer, plat, when, views, pct, basis = r
    vcell = (f'<td class="r views">{views}<div class="t2">{basis}</div></td>')
    vscell = vs(pct, None if pct is not None else ("Collecting" if views != "—" else "Waiting"))
    return (f'<tr class="{"sel" if sel else ""}"><td><span class="thumb {th}"></span></td>'
            f'<td><div class="t1">{title}{chip(plat)}</div><div class="t2">{streamer}</div></td>'
            f'<td class="t2" style="white-space:nowrap">{when}</td>{vcell}<td>{vscell}</td></tr>')


TABLE_HEAD = ('<thead><tr><th aria-label="Thumbnail"></th><th>Clip</th><th>Posted</th><th class="r">Views</th>'
              '<th>Against your usual</th></tr></thead>')

CHART = """
<svg class="chart" viewBox="0 0 288 130" role="img" aria-label="Views over the first week: 9.1 thousand after 1 hour, 41 thousand after 1 day, 72 thousand after 3 days, 84.2 thousand after 7 days. Your usual at 7 days is 18 thousand.">
  <line class="grid" x1="34" y1="10" x2="282" y2="10"/><line class="grid" x1="34" y1="43.3" x2="282" y2="43.3"/>
  <line class="grid" x1="34" y1="76.7" x2="282" y2="76.7"/><line class="grid" x1="34" y1="110" x2="282" y2="110" style="stroke:var(--line2)"/>
  <text x="28" y="13" text-anchor="end">90k</text><text x="28" y="46.3" text-anchor="end">60k</text>
  <text x="28" y="79.7" text-anchor="end">30k</text><text x="28" y="113" text-anchor="end">0</text>
  <line class="usual" x1="34" y1="90" x2="282" y2="90"/>
  <text x="120" y="104" text-anchor="start">your usual at 7 days: 18k</text>
  <polyline class="line" points="40,99.9 120,64.4 200,30 272,16.4"/>
  <circle class="dot" cx="40" cy="99.9" r="4.5"/><circle class="dot" cx="120" cy="64.4" r="4.5"/>
  <circle class="dot" cx="200" cy="30" r="4.5"/><circle class="dot" cx="272" cy="16.4" r="4.5"/>
  <text x="262" y="13" text-anchor="end" style="fill:var(--tx0);font-weight:600">84.2k</text>
  <text x="40" y="126" text-anchor="middle">1 hour</text><text x="120" y="126" text-anchor="middle">1 day</text>
  <text x="200" y="126" text-anchor="middle">3 days</text><text x="282" y="126" text-anchor="end">7 days</text>
</svg>"""

DETAIL = f"""
<aside class="res-detail" aria-label="Selected post">
  <div class="phone"></div>
  <div><div class="t1">He really thought that would work{chip('tiktok')}</div>
    <div class="t2">nova_plays · posted Tue 26 Nov, 19:40 · 0:27</div></div>
  <h2>Views in its first week</h2>
  {CHART}
  <table class="table compact static"><thead><tr><th>After</th><th class="r">Views</th><th class="r">Likes</th><th class="r">Comments</th></tr></thead>
  <tbody><tr><td>1 hour</td><td class="r tnum">9.1k</td><td class="r tnum">610</td><td class="r tnum">22</td></tr>
  <tr><td>1 day</td><td class="r tnum">41.0k</td><td class="r tnum">3.2k</td><td class="r tnum">118</td></tr>
  <tr><td>3 days</td><td class="r tnum">72.0k</td><td class="r tnum">5.9k</td><td class="r tnum">201</td></tr>
  <tr><td>7 days</td><td class="r tnum">84.2k</td><td class="r tnum">6.8k</td><td class="r tnum">236</td></tr></tbody></table>
  <p class="fine">Better than 91% of your last 60 TikTok posts at 7 days. Counts are TikTok's public ones, rounded the way TikTok shows them.</p>
  <h2>What the moment had</h2>
  <dl class="kv"><dt>Title</dt><dd>A line said on stream</dd><dt>Length</dt><dd>27 s</dd>
  <dt>Signals</dt><dd>Chat reaction, laughter</dd><dt>Score</dt><dd>84</dd></dl>
  <div class="row wrap">
    <button class="btn sm">Open post</button><button class="btn sm">Change link</button>
    <span class="tip"><button class="btn sm ghost">Stop tracking</button></span></div>
</aside>"""

INSIGHTS = """
<section class="panel res-panel" aria-labelledby="ins-h">
  <header><h2 id="ins-h">What's working</h2>
    <span class="tip"><button type="button" class="help-dot" aria-label="What this does">?</button></span></header>
  <ul class="ins">
    <li><span class="say">Clips where chat reacted hard did better.</span>
      <span class="num">Usually better than 64% of your posts, against 41% for the rest · 38 and 33 posts</span>
      <span class="how"><span class="sure clear">Clear pattern</span></span></li>
    <li><span class="say">Titles that quote the streamer did a little better than mood lines.</span>
      <span class="num">Usually better than 58% of your posts, against 47% · 21 and 14 posts</span>
      <span class="how"><span class="sure">Early sign</span></span></li>
    <li><span class="say">Clips under 30 seconds did better on TikTok.</span>
      <span class="num">Usually better than 61% of your TikTok posts, against 39% for 30 s and longer · 26 and 19 posts</span>
      <span class="how"><span class="sure">Early sign</span></span></li>
  </ul>
  <p class="fine">These are patterns in your own posts, not proof. A clip can do well for reasons Clip Radar can't see
    (the sound, the thumbnail, what else was trending), so treat them as hints. They get surer as more posts reach a week.</p>
</section>"""

HOURS = [3, 2, 1, 0, 0, 0, 0, 0, 1, 2, 3, 3, 4, 5, 6, 5, 6, 8, 11, 13, 12, 9, 6, 4]
HOURS_BARS = "".join(
    f'<i class="{"hi" if v >= 11 else ""}{"no" if v == 0 else ""}" style="height:{max(2, v * 4)}px"></i>' for v in HOURS)

TIMES = f"""
<section class="panel res-panel" aria-labelledby="hrs-h">
  <header><h2 id="hrs-h">When your posts did best</h2>
    <span class="sure">Early sign</span></header>
  <p class="muted" style="margin:0">Posts that went up between <b style="color:var(--tx0)">6 pm and 9 pm</b> did best on TikTok
    (better than 63% of your posts, 17 posts). Scheduled posting suggests these times.</p>
  <div class="hours" role="img" aria-label="How posts did by the hour they went up; best from 6 to 9 pm">{HOURS_BARS}</div>
  <div class="hours-ax"><span>midnight</span><span>6 am</span><span>noon</span><span>6 pm</span></div>
</section>"""

TILES = """
<div class="tiles">
  <div class="tile"><span class="k">Posts tracked</span><span class="v">71</span><span class="s">45 TikTok · 26 YouTube Shorts</span></div>
  <div class="tile"><span class="k">Your usual on TikTok
    <span class="tip"><button type="button" class="help-dot" aria-label="What this does">?</button></span></span>
    <span class="v">18.0k</span><span class="s">views at 7 days (middle of your last 60)</span></div>
  <div class="tile"><span class="k">Your usual on YouTube Shorts</span><span class="v">6.4k</span><span class="s">views at 7 days (middle of your last 26)</span></div>
  <div class="tile"><span class="k">Ranking uses views</span><span class="v">52%</span><span class="s">of the full effect · full at 100 posts</span></div>
</div>"""

results = f"""
<section class="results" aria-labelledby="res-title">{HEAD.format(summary="71 posts · checked 4 min ago")}
<div class="res-body"><div class="res-main">
{TILES}
<div style="display:grid;grid-template-columns:minmax(0,1.6fr) minmax(0,1fr);gap:12px;align-items:start">{INSIGHTS}{TIMES}</div>
<h2>Your posts</h2>
<div class="table-scroll"><table class="ex-table">{TABLE_HEAD}<tbody>
{row(ROWS[0], True)}{"".join(row(r) for r in ROWS[1:])}</tbody></table></div>
</div>{DETAIL}</div></section>"""

# ---------------------------------------------------------------- 2. Exports with views

EX_ROWS = [
    ("a", "He really thought that would work", "nova_plays · Late night ranked grind", "tiktok", "0:27",
     '<span class="tt-cell ok">TikTok ✓</span><span class="tt-cell ok">Shorts ✓</span>',
     '<span class="views">84.2k</span><div class="t2">Better than 91%</div>'),
    ("d", "The scream at the end 💀", "nova_plays · Late night ranked grind", "tiktok", "0:19",
     '<span class="tt-cell ok">TikTok ✓</span>', '<span class="views">22.4k</span><div class="t2">2 days so far</div>'),
    ("b", "She went quiet for a reason", "jessjams · cozy sunday", "tiktok", "0:41",
     '<span class="tt-cell ok">TikTok ✓</span>', '<span class="t2">First check at 13:02</span>'),
    ("c", "When the lag hits at the worst time", "rhinogg · finals day 2", "tiktok", "0:33",
     '<span class="tt-cell">Opened TikTok Studio</span>', '<span class="warn-tx small">Link needed</span>'),
    ("a", "Nobody saw that coming", "rhinogg · finals day 2", "youtube", "0:52",
     '<span class="tt-cell">Not posted</span>', ''),
]


def ex_row(r, sel=False):
    th, title, src, plat, length, posted, views = r
    return (f'<tr class="{"sel" if sel else ""}"><td><span class="thumb {th}"></span></td>'
            f'<td><div class="t1">{title}{chip(plat)}</div><div class="t2">{src}</div></td>'
            f'<td class="r tnum">{length}</td><td><span class="st done">Ready</span></td>'
            f'<td>{posted}</td><td class="r">{views}</td><td><button class="ibtn">×</button></td></tr>')


exports = f"""
<section class="exports" aria-labelledby="ex-title">
<header class="view-head"><h1 id="ex-title">Exports</h1><span class="muted">5 clips · all ready</span>
  <label class="ex-source">Platform<select class="input"><option>All</option></select></label>
  <span style="flex:1"></span><button class="btn ghost">Clear queue</button><button class="btn ghost">Open clips folder</button></header>
<div class="ex-split" style="grid-template-columns:minmax(0,1fr) 320px">
<div class="table-scroll"><table class="ex-table"><thead><tr><th aria-label="Thumbnail"></th><th>Clip</th><th class="r">Length</th>
  <th>Status</th><th>Posted</th><th class="r">
  Views</th><th aria-label="Remove"></th></tr></thead>
<tbody>{ex_row(EX_ROWS[0], True)}{"".join(ex_row(r) for r in EX_ROWS[1:])}</tbody></table></div>
<aside class="ex-detail" aria-label="Selected clip" style="max-height:none">
  <div class="phone" style="background:linear-gradient(160deg,#3a3d46,#101114 75%)"></div>
  <div class="file">nova_plays - He really thought that would work.mp4</div>
  <section class="post-panel howdoing" aria-labelledby="hd-h">
    <h3 id="hd-h">How it's doing</h3>
    <div class="row" style="align-items:center"><span class="plat tiktok" style="margin-left:0">TikTok</span>
      <span class="t2">7 days · checked Tue 3 Dec</span></div>
    <div class="nums"><div><b>84.2k</b><small>views</small></div><div><b>6.8k</b><small>likes</small></div><div><b>236</b><small>comments</small></div></div>
    <span class="small">Better than 91% of your TikTok posts.</span>
    <div class="row" style="align-items:center"><span class="plat youtube" style="margin-left:0">YouTube</span>
      <span class="t2">7 days · checked Tue 3 Dec</span></div>
    <div class="nums"><div><b>31.0k</b><small>views</small></div><div><b>1.1k</b><small>likes</small></div><div><b>48</b><small>comments</small></div></div>
    <span class="small">Better than 77% of your Shorts.</span>
    <div class="row wrap"><a class="btn sm" href="#results">See in Results</a><button class="btn sm ghost">Open post</button></div>
  </section>
  <section class="post-panel"><h3>Links to the posts</h3>
    <label class="fld">TikTok<input class="input" value="https://www.tiktok.com/@novaclips.daily/video/7714..." spellcheck="false">
      <span class="hint">Found by Clip Radar after TikTok said it was posted.</span></label>
    <label class="fld">YouTube Shorts<input class="input" value="https://youtube.com/shorts/Qx81..." spellcheck="false">
      <span class="hint">Read from YouTube Studio while uploading.</span></label>
  </section>
</aside></div></section>"""

# ---------------------------------------------------------------- 3. Not enough posts yet

FEW = [ROWS[3], ROWS[4], ROWS[5],
       ("c", "“Don't you dare press that button”", "jessjams", "tiktok", "Sat 23 Nov, 21:05", "12.9k", None,
        "7-day")]


def few_row(r):
    th, title, streamer, plat, when, views, pct, basis = r
    note = "Week done" if basis == "7-day" else ("Collecting" if views != "—" else "Waiting")
    return (f'<tr><td><span class="thumb {th}"></span></td><td><div class="t1">{title}{chip(plat)}</div>'
            f'<div class="t2">{streamer}</div></td><td class="t2" style="white-space:nowrap">{when}</td>'
            f'<td class="r views">{views}<div class="t2">{basis}</div></td><td><span class="coll">{note}</span></td></tr>')


notenough = f"""
<section class="results" aria-labelledby="res-title">{HEAD.format(summary="14 posts · checked 2 min ago")}
<div class="res-body" style="grid-template-columns:minmax(0,1fr)"><div class="res-main" style="max-width:1080px">
<section class="panel res-panel" aria-labelledby="ne-h">
  <header><h2 id="ne-h">Not enough posts yet</h2></header>
  <div class="prog">
    <div class="row" style="justify-content:space-between"><span><b>9 of 20</b> posts have a full week of views</span>
      <span class="muted small">5 more are still in their first week</span></div>
    <span class="meter" role="progressbar" aria-valuemin="0" aria-valuemax="20" aria-valuenow="9" aria-label="9 of 20 posts with a week of views"><i style="width:45%"></i></span>
  </div>
  <p class="muted" style="margin:0">At 20, Clip Radar starts saying what's working and starts nudging the ranking a little.
    The nudge grows until 100 posts. At the pace you post (about 4 a week on TikTok) that's around <b style="color:var(--tx0)">mid-January</b>.</p>
  <div class="fine-box">Until then: views are collected for every post Clip Radar knows the link to. Each is checked after about 1 hour,
    1 day, 3 days and 7 days, while Clip Radar is open. Missed checks are caught up when you open it.</div>
</section>
<div class="tiles" style="grid-template-columns:repeat(3,minmax(0,1fr))">
  <div class="tile"><span class="k">Posts tracked</span><span class="v">14</span><span class="s">11 TikTok · 3 YouTube Shorts</span></div>
  <div class="tile"><span class="k">Links needed</span><span class="v">2</span><span class="s">posts Clip Radar couldn't find</span></div>
  <div class="tile"><span class="k">Ranking uses views</span><span class="v">Not yet</span><span class="s">starts at 20 posts with a week of views</span></div>
</div>
<h2>Your posts</h2>
<div class="table-scroll"><table class="ex-table"><thead><tr><th aria-label="Thumbnail"></th><th>Clip</th><th>Posted</th>
  <th class="r">Views</th><th>Status</th></tr></thead><tbody>{"".join(few_row(r) for r in FEW)}</tbody></table></div>
</div></div></section>"""

# ---------------------------------------------------------------- 4. Link missing, paste a link

MISS_ROWS = [
    ('<tr class="sel"><td><span class="thumb c"></span></td><td><div class="t1">When the lag hits at the worst time'
     + chip("tiktok") + '</div><div class="t2">rhinogg</div></td><td class="t2">Fri 29 Nov, 17:15</td>'
     '<td class="r views">—</td><td><span class="warn-tx small">Link needed</span></td></tr>'),
    ('<tr><td><span class="thumb d"></span></td><td><div class="t1">Round 3 was actually insane' + chip("youtube")
     + '</div><div class="t2">rhinogg</div></td><td class="t2">Wed 27 Nov, 22:40</td>'
     '<td class="r views">4.0k<div class="t2">last read Thu</div></td><td><span class="warn-tx small">Couldn\'t read</span>'
     '<div class="t2">Trying again at 15:00</div></td></tr>'),
    ('<tr><td><span class="thumb b"></span></td><td><div class="t1">Chat was not ready for this' + chip("tiktok")
     + '</div><div class="t2">jessjams</div></td><td class="t2">Mon 18 Nov, 20:02</td>'
     '<td class="r views">2.2k<div class="t2">at 3 days</div></td><td><span class="coll">Post gone</span>'
     '<div class="t2">Deleted or made private</div></td></tr>'),
    row(ROWS[0]), row(ROWS[2]),
]

missing = f"""
<section class="results" aria-labelledby="res-title">{HEAD.format(summary="71 posts · 1 link needed · checked 4 min ago")}
<div class="res-body"><div class="res-main">
<div class="notice" role="status"><span>1 posted clip has no link, so its views can't be checked. Pick the post or paste its link on the right.</span></div>
<h2>Your posts</h2>
<div class="table-scroll"><table class="ex-table"><thead><tr><th aria-label="Thumbnail"></th><th>Clip</th><th>Posted</th>
  <th class="r">Views</th><th>Status</th></tr></thead><tbody>{"".join(MISS_ROWS)}</tbody></table></div>
</div>
<aside class="res-detail" aria-label="Selected post">
  <div><div class="t1">When the lag hits at the worst time{chip('tiktok')}</div>
    <div class="t2">rhinogg · sent to TikTok Studio Fri 29 Nov, 17:15 · 0:33</div></div>
  <section class="post-panel tt-top"><h3>Which post is it?</h3>
    <p class="muted small">You finished this one in TikTok Studio yourself, so Clip Radar didn't see the post go up.
      These posts on @novaclips.daily went up around then:</p>
    <ul class="cand">
      <li><span class="thumb c"></span><span><div class="t1">When the lag hits at the worst time 😭 #rhinogg #fyp</div>
        <div class="t2">Fri 17:31 · 0:33 · caption matches</div></span><button class="btn sm primary">This one</button></li>
      <li><span class="thumb a"></span><span><div class="t1">bro forgot the plan entirely #rhinogg</div>
        <div class="t2">Fri 19:02 · 0:21</div></span><button class="btn sm">This one</button></li>
    </ul>
  </section>
  <section class="post-panel"><label class="fld">Or paste the link to the post
    <input class="input" placeholder="https://www.tiktok.com/@you/video/…" spellcheck="false">
    <span class="hint">Open the post on TikTok, press Share › Copy link, and paste it here.</span></label>
    <div class="row wrap"><button class="btn sm">Save link</button>
      <span class="tip"><button class="btn sm ghost">I didn't post it</button></span></div>
  </section>
  <div class="fine-box">Clip Radar looks for a post by reading your public TikTok profile: the caption and the time it went up.
    It never signs in to do this, and it never picks a post for you unless only one matches.</div>
</aside></div></section>"""

# ---------------------------------------------------------------- 5. Settings: Views, and Clip ranking

NAV = [("Clips", ["Export format", "Watermark", "Titles and captions", "Caption words", "Hashtags", "Content check"]),
       ("Posting", ["TikTok", "YouTube", "Views", "Campaigns"]),
       ("Finding clips", ["Clip ranking", "Twitch sign-in", "Live clipping"]),
       ("App", ["Performance", "Downloads and tools", "Storage", "Server mode", "Updates", "About"])]
nav = "".join('<div class="set-nav-group"><span class="set-nav-label">' + g + "</span>"
              + "".join(f'<a href="#" class="{"on" if s == "Views" else ""}">{s}</a>' for s in ss) + "</div>"
              for g, ss in NAV)

settings = f"""
<section class="settings" aria-labelledby="settings-title">
<nav class="set-nav" aria-label="Settings sections"><h1 id="settings-title">Settings</h1>
  <input class="input" placeholder="Search settings">{nav}</nav>
<div class="set-body"><div class="set-group"><p class="set-group-label">Posting</p>
<section class="panel set" aria-labelledby="set-views">
  <header class="row"><h2 id="set-views" class="grow" style="flex:1">Views</h2>
    <label class="chk"><input type="checkbox" checked><span>Check how my posts do</span></label></header>
  <p class="muted">After you post a clip, Clip Radar reads its public view, like and comment counts from TikTok and YouTube
    a few times in its first week, while it's open. It reads public pages only: it never signs in, and nothing about you is sent anywhere.</p>
  <div class="fld"><span style="display:flex;gap:6px;align-items:center">Use views when ranking clips
    <span class="tip"><button type="button" class="help-dot" aria-label="What this does">?</button></span></span>
    <div class="seg" role="radiogroup" aria-label="Use views when ranking clips">
      <span class="tip"><button role="radio">Off</button></span>
      <span class="tip mock-hover"><button role="radio" class="on" aria-checked="true">A little</button>
        <span role="tooltip" class="tip-bubble" style="width:320px;max-width:none;bottom:auto;top:calc(100% + 8px);left:0;transform:none">Moments like your best-performing posts move up the list, by at most 1.5 points (strong moments score 3 to 8). It only starts once 20 posts have a week of views, and only if it passes a check on your own posts.</span></span>
      <span class="tip"><button role="radio">More</button></span></div></div>
  <table class="table static compact" style="margin-top:84px"><thead><tr><th>Account</th><th>Posts</th><th></th></tr></thead><tbody>
    <tr><td><b>@novaclips.daily</b><span class="plat tiktok">TikTok</span></td><td class="muted">45 posts tracked · first Sep 30</td>
      <td class="r"><button class="btn sm">Forget</button></td></tr>
    <tr><td><b>Nova Clips Daily</b><span class="plat youtube">YouTube</span></td><td class="muted">26 posts tracked · first Oct 12</td>
      <td class="r"><button class="btn sm">Forget</button></td></tr></tbody></table>
  <div class="row wrap"><button class="btn sm danger">Forget everything</button>
    <span class="muted small">Forget deletes that account's numbers from this PC and takes them out of ranking. Your posts aren't touched.</span></div>
</section>
<p class="set-group-label" style="margin-top:12px">Finding clips</p>
<section class="panel set" aria-labelledby="set-learn">
  <header class="row"><h2 id="set-learn" style="flex:1">Clip ranking</h2>
    <label class="chk"><input type="checkbox" checked><span>Learn from my picks</span></label></header>
  <ul class="lr-list"><li><div class="lr-row"><div class="lr-main"><b>nova_plays</b>
    <span class="muted small">112 decisions, 61 kept (54% of suggestions), 38 posted</span></div>
    <span class="row wrap"><button class="btn sm" aria-expanded="true">What it learned</button><button class="btn sm">Forget</button></span></div>
  <div class="explain"><p class="ex-status tuned">Ranking for nova_plays is adjusted from 112 of your decisions (100% of the full effect; full at 40).</p>
    <h4>What ranking does with it <span class="tag">(learned)</span></h4>
    <ul><li>Laughter moves clips up strongly</li><li>Loudness moves clips down slightly</li></ul>
    <h4>What views taught it <span class="tag">(learned from 52 posts with a week of views)</span></h4>
    <ul><li>Chat reaction moves clips up clearly</li><li>Clip length moves clips down slightly (shorter did better)</li>
      <li>At 52% of its full effect; full at 100 posts. Checked on your 13 newest posts: it put the better-viewed one first in 63% of pairs (a coin toss is 50%).</li></ul>
    <h4>Rules every clip is scored on <span class="tag">(built in)</span></h4>
    <ul><li>Chat reacting harder than usual for this stream …</li></ul>
  </div></li></ul>
</section></div></div></section>"""

for name, title, on, body, badge in [
    ("results", "Results", "results", results, {}),
    ("exports-views", "Exports with views", "exports", exports, {}),
    ("not-enough", "Results, not enough posts", "results", notenough, {"results": ("2", "2 links needed")}),
    ("link-missing", "Results, link needed", "results", missing, {"results": ("1", "1 link needed")}),
    ("settings-views", "Settings, Views", "settings", settings, {}),
]:
    with open(os.path.join(HERE, name + ".html"), "w", encoding="utf-8") as f:
        f.write(page(title, on, body, badge=badge))
print("written")
