<p align="center">
  <img src="docs/images/banner.png" alt="Clip Radar: find the best moments in your Twitch streams and turn them into ready-to-post TikToks" width="100%">
</p>

<p align="center">
  <a href="https://github.com/allen1versonfr/ClipRadar/releases/latest"><img alt="Version 6.17.0" src="https://img.shields.io/badge/version-6.17.0-2fe36f?style=flat-square"></a>
  <a href="https://github.com/allen1versonfr/ClipRadar/actions/workflows/build.yml"><img alt="Build and test" src="https://img.shields.io/github/actions/workflow/status/allen1versonfr/ClipRadar/build.yml?branch=main&style=flat-square&label=build"></a>
  <img alt="Windows 10 and 11" src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-1f2329?style=flat-square">
  <img alt="Built with Python" src="https://img.shields.io/badge/python-3.12-1f2329?style=flat-square">
  <a href="CHANGELOG.md"><img alt="Changelog" src="https://img.shields.io/badge/changelog-keep%20a%20changelog-1f2329?style=flat-square"></a>
</p>

<p align="center">
  <a href="https://github.com/allen1versonfr/ClipRadar/releases/latest/download/ClipRadar-Setup.exe"><b>Download for Windows</b></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/allen1versonfr/ClipRadar_macOs"><b>macOS port and downloads</b></a>
  &nbsp;·&nbsp;
  <a href="#features">Features</a>
  &nbsp;·&nbsp;
  <a href="#then-and-now">Then and now</a>
  &nbsp;·&nbsp;
  <a href="#posting-to-tiktok">Posting to TikTok</a>
  &nbsp;·&nbsp;
  <a href="CHANGELOG.md">Changelog</a>
</p>

---

Clip Radar watches a Twitch stream the way your chat does. It finds the moments where chat explodes and the audio spikes, cuts them into vertical 9:16 clips with captions and a title, and lets you review and post them to TikTok. It works on a past broadcast, or live while you're still streaming. Everything runs on your own PC.

<p align="center">
  <img src="docs/images/review.png" alt="Moments: clips found in a CORE Friendsgiving stream, scored and titled, in a 9:16 phone preview" width="100%">
</p>

## Features

- **Twitch, YouTube and X.** Open a Twitch VOD, a YouTube video, Short or finished livestream (with its chat replay, or the chat still in the picture of a reposted stream), an X video, or a file on your PC. Clip Twitch and YouTube livestreams as they happen, several at once, and follow everything under Home › Running now.
- **Finds the moments for you.** Clips are ranked by chat surges (KEKW, POG, "clip it", `?????`), audio spikes measured against the surrounding minutes, and laughter, screams and cheering heard by a small built-in sound detector. Twitch's muted DMCA sections are ignored.
  - Chat is counted by chatters, not messages: bots, `!commands`, giveaways, sub notices, gift bombs, raids and copypasta don't create fake moments.
  - It reads how chat reacts, not just how much it types: laughter in many languages ("hahaha", "jajaja", "kkkk", "ㅋㅋㅋ", "草") and stretched words ("LMAOOOO", "noooo"). Chat answering a question the streamer asked ("germany", "2 hours ago", "50") counts for less, and a moment where the streamer and chat react together counts for more.
  - The 7TV emotes chat uses most are read for what they mean (CAUGHT, AINTNOWAY, xdd, HUH, DIESOFCRINGE, o7...), even on YouTube or when the channel's emote lists don't load; emotes for vibing, greetings and sleep (catJAM, peepoHey, Bedge) never make a moment.
  - Awkward moments and confusing ones are clips too, and told apart: "uhhh", "ummm", 😬 and "yikes" make an *awkward moment*; "???", "huh" and "wdym" mean *chat confused*. Each gets a title and hashtags to match.
  - On a Twitch VOD, the clips viewers made from it count too: a moment several people clipped ranks higher, and its reason says so ("clipped by 4 viewers, 12k views").
  - Ordinary YouTube videos have no chat, so they're ranked with YouTube's Most replayed graph and the timestamps people leave in the top comments ("3:45 when he fell"), next to the sound. YouTube's own captions title the clips straight away, and comments people agree on can title them too.
  - Each clip gets its own length (15 s to 2 minutes): it starts with the setup, runs until the reaction dies down, and never cuts mid-sentence.
  - Quality over quantity: on Automatic it suggests only the moments that stand out against the stream's own best ones, not a set number per hour.
  - **Deep scan** (optional) transcribes the whole stream and finds *quiet gems*: lines that landed even though chat and volume stayed calm.
  - **Gaming streams:** the game's own gunfire and explosions don't pass for the streamer reacting, a clip of a clutch starts where the fight started, and gaming chat counts ("CLUTCH", "1v4", "he threw", "skill issue", "JUMPSCARE").
  - It learns from the clips you keep, skip and post, separately for each streamer.
  - **YouTube too:** each clip you keep is also made as a 16:9 YouTube video, and you can edit that one on its own (its own cut, title, description, captions and layout) with the same editor.
- **Live clipping.** Start it and go watch the stream. Every strong moment is titled and waits for you in Moments, where you keep the ones you want.
  - **Targets:** a list of streamers Clip Radar watches for you. As soon as one goes live it starts clipping them with their own settings (save the whole stream too, if you like), and starts again on their next stream.
  - It can wait for the stream to start and keep watching for the next one.
  - Choose how many clips you want (Fewer, Normal, More or Lots).
  - Press <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>C</kbd> from any window to clip the last 30 seconds.
  - **No ads in your clips.** Ad breaks Twitch stitches into the stream are recognised and left out of the recording. Sign in to Twitch with Turbo (or a sub) and you get the ad-free stream.
- **Content check and censoring.** Each clip's words, title and post caption are checked for things TikTok takes down: slurs, self-harm, threats, personal info, sexual terms, drugs, swearing, gambling and your own blocked words.
- **Export VOD.** A whole video saved as one wide file (no captions: YouTube makes its own), flagged words muted or bleeped, and a copyright scan that finds the music in it. Erase song takes a song out, singing and all, and keeps talking and the game's sound, like YouTube Studio's; each song is recognised (as Shazam does) and its own recording found on YouTube and taken out exactly, leaving the talking nearly untouched; a song that isn't recognised is erased by the eraser model. Or mute the stretch. Saved in a folder of its own, apart from the clips.
  - Flagged words can be hidden in captions, muted or bleeped.
- **Go through the moments in TikTok format.** Each suggestion plays in a phone-sized preview with its layout, title and word-by-word captions. Keep it with <kbd>Enter</kbd>, skip it with <kbd>X</kbd>, and move between clips with <kbd>↑</kbd> <kbd>↓</kbd>.
- **Auto titles and captions.** Whisper transcribes each clip. The title is the best line said near the peak, what chat agreed on or was talking about ("Chat lost it over the haircut"), or one that fits the mood, and every clip of a stream gets its own. Each gets a post caption and hashtags: the streamer, the game being played, what chat talked about and the mood.
- **Edit like CapCut.** Drag the title and captions anywhere on the frame, fix any caption line by typing over it, and add your own captions.
  - Five caption styles: Pop, Highlight, Karaoke, Glow and Clean.
  - Four title styles.
  - Eight bundled fonts, including Montserrat, Anton, Bebas Neue and Bangers.
- **Layouts and framing:** facecam above gameplay, the whole frame (following the streamer's face), the facecam alone, or a blurred fit. The facecam box follows the camera by itself when it's moved, resized or a guest joins, and learns from the boxes you fix. Auto-frame finds a facecam or a person and frames the layout you're on (or picks one). Titles and captions size themselves to fit the frame, and a title you haven't moved keeps off the streamer's face.
  - **Look** (Layout tab): Brighter for dark games, Vivid, Punchy, Soft or No colour, on the picture only, at the strength you pick.
  - **Punch-in** (Layout tab): a short push toward the streamer on the clip's biggest moments, then back out, so a clip reads as edited rather than raw footage.
- **Background render queue.** Clips render to 1080×1920 MP4 on your GPU (NVIDIA, Intel or AMD): it decodes the video and encodes H.264 or H.265, falling back to the CPU for a clip when it has to. With an NVIDIA card, Settings › Performance can add GPU support for Whisper (a one-time download), so titles, captions and Deep scan run on it too. If a render fails, Clip Radar says why in plain words and gives you a Retry button.
- **Watermarks you can move and share.** Up to six layers of text (any bundled font, colour, outline or box) and logo images, in a corner or dragged anywhere on the clip preview, each with its own size, opacity, rotation and timing. Save sets of them, and share one as a single file (images inside) or import one from a file or a Discord link.
- **Post on TikTok** through TikTok Studio: the caption is copied, the video selected in File Explorer, and the upload page opened for you to finish.
- **Hashtags in file names and posts**, set separately: real `#Tag` text in each exported file's name (the streamer's own tag, your tags per streamer, general tags), and default hashtags for post captions per streamer and per platform.
- **Updates itself.** When a new release is posted on GitHub, Clip Radar offers it in the app. One click downloads it, installs it and reopens the app.
- **Tidy on disk.** Delete VODs and Delete all clips buttons are built in, and a real uninstaller is included.

## What Clip Radar keeps

Since 6.1.0 Clip Radar keeps a history file, `ledger.db`, in its data folder (`%LOCALAPPDATA%\ClipRadar`). It holds
every moment Clip Radar found and what you decided about it, what was said in it, its title, the clips you rendered from
it, your posts' links and captions, and their views. Since 6.9.0 it also holds what you write on a streamer's page:
their status, notes and log. Those exist only there, so a backup of your data folder should include it.
Forget on a streamer's page deletes them. It's built from the files Clip Radar already writes, so it stays
when Delete VODs or Delete all clips removes a video's folder. Nothing in it leaves your PC. Uninstalling asks whether to
keep it. Set `CLIPRADAR_LEDGER=0` to turn it off; everything else works the same without it.

## Screenshots

Taken from the app on 40 minutes of a real Twitch VOD from CORE: jasontheween's [Friendsgiving stream](https://www.twitch.tv/videos/2938912970) with Dub and TBanks. The clips, titles, scores and flags are what Clip Radar found in it. It was ranked by sound alone, since there's no chat file this time. Clip Radar found 14 clips, 11 of them strong moments, in about 19 seconds. Each score is coloured: 80 and up in green, 70 to 79 in yellow, under 50 in red. A red flag is a word the content check caught, here a word added to the blocked list so a flag shows up. `python scripts/readme_shots.py --video <file> --streamer <name> --count 14` retakes them (add `--chat <chat.json>` when you have the chat).

<table>
  <tr>
    <td width="50%"><img src="docs/images/layout.png" alt="Layout tab: shape, layout, Auto-frame, following the face and punch-in, on a clip with a content flag"><p align="center"><sub><b>Layout:</b> shape, layout, Auto-frame, follow the face, punch-in</sub></p></td>
    <td width="50%"><img src="docs/images/home.png" alt="Home: a past broadcast or video, and live clipping"><p align="center"><sub><b>Home:</b> a past broadcast, or live clipping</sub></p></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/images/content-check.png" alt="Content check settings: what to look for, and what to censor"><p align="center"><sub><b>Content check:</b> flag, hide, mute or bleep</sub></p></td>
    <td width="50%"><img src="docs/images/exports.png" alt="Exports: a rendered clip, ready to upload to TikTok"><p align="center"><sub><b>Exports:</b> rendered clips, ready to upload</sub></p></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/images/text.png" alt="Text tab: title and caption styles and fonts"><p align="center"><sub><b>Text:</b> title and caption styles and fonts</sub></p></td>
    <td width="50%"><img src="docs/images/captions.png" alt="Captions tab: fixing a caption line by typing"><p align="center"><sub><b>Captions:</b> fix what was heard, line by line</sub></p></td>
  </tr>
</table>

## Then and now

Clip Radar's first screenshots were taken on 12 October 2026, its first day, as **VodClipper 2.0.0** on a cartoon sample video. Here is the same screen seven weeks and over 500 changes later, on a real stream.

<table>
  <tr>
    <td width="50%"><img src="docs/images/then-2.0.0.png" alt="VodClipper 2.0.0: three clips from a cartoon sample video, a blue Keep button and a plain trim panel"><p align="center"><sub><b>Then: VodClipper 2.0.0</b> (12 Oct 2026)</sub></p></td>
    <td width="50%"><img src="docs/images/review.png" alt="Clip Radar 5.36.0: fourteen scored clips from a real Twitch stream, with titles, flags, a waveform and the whole stream's timeline"><p align="center"><sub><b>Now: Clip Radar 5.36.0</b> (4 Dec 2026)</sub></p></td>
  </tr>
</table>

| | Then (2.0.0) | Now (5.36.0) |
| --- | --- | --- |
| Finding moments | Chat surges and audio spikes | Chat read for what it means (by chatters, 7TV emotes, laughter in many languages), a laughter, scream and cheer detector, viewers' own clips, YouTube's Most replayed, and Deep scan for quiet lines |
| Each clip | 24 seconds each, no score | Its own length (15 s to 2 min), a score out of 100 in green, yellow or red, and the reason it was picked |
| Titles and captions | A Whisper title and word-by-word captions | Two titles to pick from, captions you fix by typing or drag anywhere, 5 caption styles and 8 fonts |
| Framing | Three vertical layouts | Auto-frame, following the face, punch-in, 9:16, 1:1 or 16:9, and a YouTube edit of every clip |
| Safety | None | A content check for what TikTok takes down: flag, hide, mute or bleep |
| Live | Moments sent to you to review while the stream is on | Targets that start when a streamer goes live, ad breaks left out |
| After the clip | Render, then post to TikTok | TikTok and YouTube uploads, a posting schedule, and Results with your views |
| Whole VODs | None | Export VOD with songs found and erased, and Segments |


## Install

1. Download **[ClipRadar-Setup.exe](https://github.com/allen1versonfr/ClipRadar/releases/latest/download/ClipRadar-Setup.exe)** and run it. It installs for your user only, so there's no admin prompt, and adds Start menu and desktop shortcuts.
2. The first time you open it, Clip Radar offers to download FFmpeg, yt-dlp and TwitchDownloader for you.
3. After that, Clip Radar keeps itself up to date. New versions show up in the status bar and in **Settings › Updates**.

Prefer not to install? Use [ClipRadar-portable.zip](https://github.com/allen1versonfr/ClipRadar/releases/latest/download/ClipRadar-portable.zip) instead. Unzip it anywhere and run `ClipRadar.exe`.

> [!NOTE]
> The app isn't code-signed yet, so Windows SmartScreen may warn you the first time. Choose **More info › Run anyway**.

**Requirements:** Windows 10 or 11 (64-bit). An NVIDIA, Intel or AMD GPU speeds up rendering but isn't required. Captions download a Whisper model (a few hundred MB) the first time you use them.

## Usage

| | |
|---|---|
| **Past broadcast** | Paste a VOD link (`twitch.tv/videos/…`) or browse to a recording on your PC, then press **Find clips**. |
| **Live channel** | Enter a channel name or `twitch.tv/name`, choose how many clips you want, and press **Start live clipping**. It can start before the stream does. The first minute or two is spent learning what "normal" sounds like for the stream. |
| **Moments** | Keep (<kbd>Enter</kbd>) or skip (<kbd>X</kbd>) each suggestion. Trim it and edit the title (<kbd>T</kbd> cycles through ideas). Fix captions in the **Captions** tab, pick styles and fonts in **Text**, and set the layout in **Layout**. Drag the title or captions on the preview to move them. During a live session, <kbd>C</kbd> clips the last 30 seconds. |
| **Exports** | Kept clips render here, named after their titles, with the post caption saved next to them as `.txt`. Select one to watch it, post it, or schedule it. |
| **Schedule** | Clips you scheduled for TikTok and YouTube Shorts, by day and time. Clip Radar posts each one at its time while it's open (closing the window hides it in the notification area), and anything that needs you is at the top. Posting times are in Settings › Posting schedule, where posts can also go to TikTok's or YouTube's own schedule so your PC can be off (5.13.0). |

Clips are saved to `Videos\Clip Radar`. The full guide ships with the app as `README.txt`, and you can also read it in [docs/user-guide.txt](docs/user-guide.txt).

## Posting to TikTok

Clip Radar gets each clip ready and you post it in **TikTok Studio**, TikTok's own upload page, so there's no developer app to set up. In Exports, select a clip, check the caption, and press **Open in TikTok Studio**. The caption (with your post hashtags) is copied, the video is selected in File Explorer to drag into the page, and TikTok Studio opens in your browser.

Clip Radar can't see your browser, so it only ever says it opened TikTok Studio, never that a clip was posted. Earlier versions posted through TikTok's developer API; that sign-in is removed from your PC when you update.

With Edge or Chrome installed, **Upload to TikTok** does it in Clip Radar's own browser window instead, and **Schedule** (5.11.0) posts a clip to TikTok or YouTube Shorts at your posting times, presses Post for you, and says so when it can't. TikTok's terms don't allow automated posting, so heavy use could get an account flagged.

## Building from source

You need Windows and Python 3.10–3.13 (`install.bat` offers to install Python 3.12 with winget if it’s missing).

```bat
git clone https://github.com/allen1versonfr/ClipRadar
cd ClipRadar
scripts\install.bat      &rem create a virtualenv and install dependencies
scripts\run.bat          &rem run from source (opens in your browser)
scripts\build_exe.bat    &rem build dist\ClipRadar\ClipRadar.exe with PyInstaller
```

The installer is built from `installer/clipradar.iss` with [Inno Setup 6](https://jrsoftware.org/isinfo.php).

### Project layout

```
src/
  app.py          desktop window (pywebview / WebView2) and --selftest
  server.py       the state the app shares (projects, jobs, the queue, live sessions); starts the HTTP server
  render_queue.py the render queue: workers, rendering a clip, its checks, why a render failed
  listening.py    what's said in a video: transcripts, listening to clips, the deep scan
  live_glue.py    a live session started, and its moments turned into clips; Home › Sources; the hotkey
  previews.py     the preview copy of a video, Auto-frame, a clip's preview extras, the exact preview render
  engine.py       helpers the parts below share (FFmpeg, tools, Cancelled); re-exports their names
  procjob.py      the tools a job starts: ended with Clip Radar, and at once on Cancel; waits that look at Cancel
  analysis.py     finding the moments: chat, loudness, laughter scores, and picking the clips
  storage.py      what's on disk (VODs, clips) and deleting it, for Settings › Storage and cleanup
  acquire.py      getting the video and its chat: yt-dlp, TwitchDownloader, chat replays
  whisper.py      hearing what's said (faster-whisper) for captions and titles
  render.py       a clip cut, framed, captioned and encoded (GPU or CPU)
  live.py         live recording (own HLS reader that skips ads), chat reader, moment detection
  autopilot.py    what runs on its own: events, steps, the shared hold gate, each clip's record of what happened
  autopilot_steps.py  the steps: titling, the ready sound, cleanup, Keep watching, export when saved
  chatsignal.py   chat cleaning: chatters not messages, bots, notices, raids, copypasta
  audio_events.py laughter / scream / cheering detector (ONNX, built by scripts/export_audio_model.py)
  screenchat.py   the chat box still in a reposted VOD's picture: finds it, follows it, measures how fast it goes
  keyframes.py    a video's keyframes as small pictures, for long looks that have to be cheap
  framing.py      finding faces, following one with the crop, Auto-frame
  framecams.py    the facecam boxes through a clip: which faces are cameras, when they move, your corrections
  camlearn.py     what your corrections taught: how you cut each streamer's camera, who you follow
  gems.py         Deep scan: scores every transcribed line, finds quiet gems
  learning.py     learns per streamer from what you keep, skip and post
  ledger.py       one key per moment across the history files, and the SQLite FTS5 check
  twitchauth.py   Twitch sign-in for ad-free live recording
  studio.py       TikTok Studio handoff (caption, file, upload page)
  studio_auto.py  uploading to TikTok Studio in Clip Radar's own browser window, and the page fingerprint
  youtube_auto.py uploading an exported VOD to YouTube Studio in that window
  watermarks.py   watermark layers, and watermark files to share and import
  discordhook.py  Discord messages (go-live alerts, posts that need you), downloading shared files from a link
  hashtags.py     hashtags for file names and post captions
  chattitles.py   titles from phrases many chatters typed
  twitchclips.py  the clips viewers made from a Twitch VOD, as a ranking signal
  secret.py       encrypted storage for sign-ins (Windows DPAPI)
  titles.py       auto titles and post captions
  safety.py       content check (TOS scanner) and censoring
  vodexport.py    Export VOD: a whole video with muting and captions, and the copyright (music) scan
  songerase.py    Erase song: takes a song out of the sound and keeps talking and game sound (TIGER)
  targets.py      Targets: streamers watched and clipped as soon as they go live
  songid.py       Which song is it: recognises each music stretch (Shazam) and finds its recording on YouTube
  songref.py      Erase song with the song known: finds that recording in the stream and subtracts it
  hotkey.py       Ctrl+Alt+C clip hotkey on Windows
  updater.py      in-app updates from GitHub releases
  errorlog.py     every failure, kept in errors.jsonl for fixing later
  outcome.py      one clipradar.log line per upload, download, live start, render and Discord send
  spelling.py     common spelling fixes for titles and post captions
  tools_setup.py  downloads FFmpeg, yt-dlp and TwitchDownloader
  ui/             HTML/CSS/JS interface, Inter and caption fonts (OFL / Apache)
scripts/          install, run and build scripts
installer/        Inno Setup script
tests/            unit tests, and end-to-end tests with a fake Twitch chat and mock Twitch and GitHub APIs
docs/             user guide and images
```

### Tests

Every push builds the exe on Windows in GitHub Actions, then:

- runs the unit tests: content check (`tests/test_safety.py`), and chat cleaning, Twitch ad markers, smart cuts, learning and the sound detector (`tests/test_signals.py`);
- runs the app's built-in self-test (`ClipRadar.exe --selftest`): rendering, captions on real Whisper output, auto titles, styled text placement and bleeping;
- runs `tests/e2e.py` against the built exe: a VOD with a giveaway, a gift bomb, bots and a raid in its chat (the real moment has to win), Deep scan, learning from keeps and skips, live clipping from a pretend Twitch stream that starts late and has an ad break stitched in (no ad may be downloaded), a fake Twitch IRC chat with bots and sub notices, Twitch sign-in, the clip hotkey, the content check holding a clip back, a failed render being explained and retried, bleeping, hashtags in rendered file names, the TikTok Studio handoff, and private-repository updates;
- installs the app with the real installer, updates it in place through the app's own updater (against a mock GitHub release), then uninstalls it.

Run the end-to-end tests locally against the source:

```bash
python tests/test_safety.py
python tests/test_signals.py
python tests/e2e.py --app "python src/app.py" --ffmpeg ffmpeg
```

## Releases

Versions follow [Semantic Versioning](https://semver.org/), and changes are recorded in [CHANGELOG.md](CHANGELOG.md). To release, bump `src/version.py`, add a section for that version to the changelog, and push to `main`. CI builds and tests the app, then publishes `vX.Y.Z` with the installer, the portable zip and that version's notes.

## Credits

Clip Radar was built and tested on these creators' streams and videos. Thank you to every one of them.

- **[jasontheween](https://www.twitch.tv/jasontheween)**: [NMS BOXING 5](https://www.twitch.tv/videos/2910903624), the title tests and the README's earlier screenshots (shown with permission), and the CORE [Friendsgiving stream](https://www.twitch.tv/videos/2938912970), the README's screenshots.
- **[caseoh_](https://www.twitch.tv/caseoh_)**: [LOSING MY MIND](https://www.twitch.tv/videos/2921768812), the title tests ([docs/plans/titles-v2.md](docs/plans/titles-v2.md)).
- **[angeloDNC](https://www.twitch.tv/angelodnc)**: the Twitch stream of 9 November 2024 (the [Internet Archive's copy](https://archive.org/details/dnc241109)), used to check Find segments on a real stream (5.22.0).
- **CORE ([@createownruneverything](https://www.youtube.com/@createownruneverything))**: [$1 VS $10,000 RESTAURANTS IN JAPAN](https://www.youtube.com/watch?v=ANoZNWQXYZ4), the speed and efficiency audit.
- **The ranking tests** ([scripts/ranking_corpus.txt](scripts/ranking_corpus.txt)), public Twitch VODs from [stableronaldo](https://www.twitch.tv/stableronaldo), [hasanabi](https://www.twitch.tv/hasanabi), [plaqueboymax](https://www.twitch.tv/plaqueboymax), [jinnytty](https://www.twitch.tv/jinnytty), [realkatieb](https://www.twitch.tv/realkatieb), [e11ysa](https://www.twitch.tv/e11ysa), [itskreas](https://www.twitch.tv/itskreas), [mirssadvm](https://www.twitch.tv/mirssadvm), [peereira7](https://www.twitch.tv/peereira7), [bisteconee](https://www.twitch.tv/bisteconee), [papaplatte](https://www.twitch.tv/papaplatte), [coachlim](https://www.twitch.tv/coachlim), [indoorscream](https://www.twitch.tv/indoorscream), [ster](https://www.twitch.tv/ster), [paache_](https://www.twitch.tv/paache_), [agaamuza](https://www.twitch.tv/agaamuza), [ariathome](https://www.twitch.tv/ariathome), [tarik](https://www.twitch.tv/tarik) and [BLAST Premier](https://www.twitch.tv/blastpremier), with the clips their viewers made.

Gaming Mode testing included **Assetto Corsa** and **The Witcher 3: Wild Hunt** on a Windows 11 PC with an AMD Ryzen 5 5600X, AMD Radeon RX 7600 XT (16 GB VRAM), and 16 GB RAM.

---

<sub>Clip Radar isn't affiliated with Twitch or TikTok. Only clip streams you own or have permission to repost.</sub>
