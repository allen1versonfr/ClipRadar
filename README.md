<p align="center">
  <img src="docs/images/banner.png" alt="Clip Radar: find the best moments in your Twitch streams and turn them into ready-to-post TikToks" width="100%">
</p>

<p align="center">
  <a href="https://github.com/allen1versonfr/ClipRadar/releases/latest"><img alt="Version 6.77.0" src="https://img.shields.io/badge/version-6.77.0-2fe36f?style=flat-square"></a>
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
  <a href="#timeline">Timeline</a>
  &nbsp;·&nbsp;
  <a href="#posting-to-tiktok">Posting to TikTok</a>
  &nbsp;·&nbsp;
  <a href="docs/measurements.md">Hit rates and accuracy</a>
  &nbsp;·&nbsp;
  <a href="CHANGELOG.md">Changelog</a>
</p>

---

Clip Radar watches a Twitch stream the way your chat does. It finds the moments where chat explodes and the audio spikes, cuts them into vertical 9:16 clips with captions and a title, and lets you review and post them to TikTok. It works on a past broadcast, or live while you're still streaming. Everything runs on your own PC.

<p align="center">
  <img src="docs/images/review.png" alt="Moments: clips found in a cartoon sample stream, scored and titled, with a tall video between a Skip and a Keep button" width="100%">
</p>

## Features

- **Twitch, YouTube and X.** Open a Twitch VOD, a YouTube video, Short or finished livestream (with its chat replay, or the chat still in the picture of a reposted stream), an X video, or a file on your PC. Clip Twitch and YouTube livestreams as they happen, several at once, and follow everything on Home under **Running now**.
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
  - **Watching for** (on Home): a list of streamers Clip Radar watches for you. As soon as one goes live it starts clipping them with their own settings (it saves the whole stream too, if you like), and starts again on their next stream.
  - It can wait for the stream to start and keep watching for the next one.
  - Choose how many clips you want (Fewer, Normal, More or Lots).
  - Press <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>C</kbd> from any window to clip the last 30 seconds.
  - **No ads in your clips.** Ad breaks Twitch stitches into the stream are recognised and left out of the recording. Sign in to Twitch with Turbo (or a sub) and you get the ad-free stream.
- **Content check and censoring.** Each clip's words, title and post caption are checked for things TikTok takes down: slurs, self-harm, threats, personal info, sexual terms, drugs, swearing, gambling and your own blocked words. Switched on, it also looks at the picture for a real gun, smoking and nudity.
- **Export VOD.** A whole video saved as one wide file (no captions: YouTube makes its own), flagged words muted or bleeped, and a copyright scan that finds the music in it. Erase song takes a song out, singing and all, and keeps talking and the game's sound, like YouTube Studio's; each song is recognised (as Shazam does) and its own recording found on YouTube and taken out exactly, leaving the talking nearly untouched; a song that isn't recognised is erased by the eraser model. Or mute the stretch. Saved in a folder of its own, apart from the clips. It makes YouTube thumbnails too: six from the video's best frames, with the streamer cut out, to pick from and change, or laid out as a Discord call with names and a speech bubble, side by side, or as a reaction, with name labels.
  - Flagged words can be hidden in captions, muted or bleeped.
- **Go through the moments in TikTok format.** Each suggestion plays in a phone-sized preview with its layout, title and word-by-word captions. Keep it with <kbd>Enter</kbd>, skip it with <kbd>X</kbd>, and move between clips with <kbd>↑</kbd> <kbd>↓</kbd>.
- **Auto titles and captions.** Whisper transcribes each clip. The title is the best line said near the peak, what chat agreed on or was talking about ("Chat lost it over the haircut"), or one that fits the mood, and every clip of a stream gets its own. Each gets a post caption and hashtags: the streamer, the game being played, what chat talked about and the mood.
- **Edit like CapCut.** Drag the title and captions anywhere on the frame, fix any caption line by typing over it, and add your own captions.
  - Five caption styles: Pop, Highlight, Karaoke, Glow and Clean.
  - A colour for each person (off unless you turn it on): the voices are told apart on your PC, and the streamer keeps your normal style.
  - Four title styles.
  - 7TV emotes in the title, drawn as pictures the way emojis are, with the streamer's own emotes first.
  - Eight bundled fonts, including Montserrat, Anton, Bebas Neue and Bangers.
- **Sound effects** (Sounds tab, off unless you turn them on): a boom, a record scratch, an air horn and seven more. Clip Radar finds the moments that suit one, or you place them by hand, your own sounds too.
- **Layouts and framing:** facecam above gameplay, the whole frame (following the streamer's face), the facecam alone, or a blurred fit. The facecam box follows the camera by itself when it's moved, resized or a guest joins, and learns from the boxes you fix. On react content it stays on the streamer, not the person in the video. Auto-frame finds a facecam or a person and frames the layout you're on (or picks one). Titles and captions size themselves to fit the frame, and a title you haven't moved keeps off the streamer's face.
  - **Look** (Layout tab): Brighter for dark games, Vivid, Punchy, Soft or No colour, on the picture only, at the strength you pick.
  - **Punch-in** (Layout tab): a short push toward the streamer on the clip's biggest moments, then back out, so a clip reads as edited rather than raw footage.
- **Background render queue.** Clips render to 1080×1920 MP4 on your GPU (NVIDIA, Intel or AMD): it decodes the video and encodes H.264 or H.265, falling back to the CPU for a clip when it has to. With an NVIDIA card, Settings › Performance can add GPU support for Whisper (a one-time download), so titles, captions and Deep scan run on it too. If a render fails, Clip Radar says why in plain words and gives you a Retry button.
- **Watermarks you can move and share.** Up to six layers of text (any bundled font, colour, outline or box) and logo images, in a corner or dragged anywhere on the clip preview, each with its own size, opacity, rotation and timing. Save sets of them, and share one as a single file (images inside) or import one from a file or a Discord link.
- **Post on TikTok** through TikTok Studio: the caption is copied, the video selected in File Explorer, and the upload page opened for you to finish.
- **Hashtags in file names and posts**, set separately: real `#Tag` text in each exported file's name (the streamer's own tag, your tags per streamer, general tags), and default hashtags for post captions per streamer and per platform.
- **Updates itself.** When a new release is posted on GitHub, Clip Radar offers it in the app. One click downloads it, installs it and reopens the app.
- **A week of posts.** Set your posting times once, and Clip Radar posts your clips to TikTok and YouTube Shorts at those times. Schedule shows the week, and you drag a clip to move it.
- **See what worked.** Results shows your views on TikTok and YouTube, your posts from best to worst, and what your best ones have in common.
- **Compilations.** Pick clips, put them in order, watch them through, and join them into one video, vertical or horizontal. Each clip's wide copy is kept for the horizontal ones. Upload them to TikTok or YouTube from there, with YouTube chapters. Make one every week or month, and a reminder says when it’s due, its clips picked already. **Best of last month** fills one in for you, and you're told when a clip was used before.
- **A memory.** History keeps every moment Clip Radar found, searchable by what was said. **Whole streams** searches everything said on your saved streams and their chat, plays it, and makes clips or a compilation from what you pick.
- **A page for each streamer.** Streamers shows their streams, clips, notes and best times.
- **Tidy on disk.** Delete VODs and Delete all clips buttons are built in, and a real uninstaller is included.

## What Clip Radar keeps

Since 6.1.0 Clip Radar keeps a history file, `ledger.db`, in its data folder (`%LOCALAPPDATA%\ClipRadar`). It holds
every moment Clip Radar found and what you decided about it, what was said in it, its title, the clips you rendered from
it, your posts' links and captions, and their views. Since 6.9.0 it also holds what you write on a streamer's page:
their status, notes and log. Those exist only there, so a backup of your data folder should include it.
Forget on a streamer's page deletes them. It's built from the files Clip Radar already writes, so it stays
when Delete VODs or Delete all clips removes a video's folder. Nothing in it leaves your PC. Uninstalling asks whether to
keep it. Set `CLIPRADAR_LEDGER=0` to turn it off; everything else works the same without it.

Since 6.76.0 there's also `search.db` beside it: the words and chat of your saved streams, for History › Whole streams, without
the names of who wrote in chat. It's made from the files in your project folders, so it needs no backup: delete it and it's made
again. A stream leaves it when its project folder is deleted, or when you Forget its streamer with their history.

## Screenshots

Taken from the real app (6.25.0) on a short cartoon stream drawn for it, with a made-up chat, so nobody's stream or numbers are in them. The clips, titles, scores and flags are what Clip Radar found in it. The posts and views in the Results picture are made up, and nothing in the Schedule picture was posted. Each score is coloured: 80 and up in green, 70 to 79 in yellow, under 50 in red. A red flag is a word the content check caught, here a word added to the blocked list so a flag shows up. `python scripts/readme_shots.py` retakes them (add `--video <file>` and `--chat <chat.json>` to use a real stream).

<table>
  <tr>
    <td width="50%"><img src="docs/images/layout.png" alt="Layout tab: shape, layout, Auto-frame, following the face and punch-in, beside the clip"><p align="center"><sub><b>Layout:</b> shape, layout, Auto-frame, follow the face, punch-in</sub></p></td>
    <td width="50%"><img src="docs/images/home.png" alt="Home: one box for any link, how many clips are at each step, and your streams"><p align="center"><sub><b>Home:</b> one box for any link, and where your clips are</sub></p></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/images/content-check.png" alt="Content check settings: what to look for, and what to censor"><p align="center"><sub><b>Content check:</b> flag, hide, mute or bleep</sub></p></td>
    <td width="50%"><img src="docs/images/exports.png" alt="Exports: finished clips as a wall of posters, with one open beside it"><p align="center"><sub><b>Exports:</b> a wall of finished clips, ready to post</sub></p></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/images/text.png" alt="Text tab: title and caption styles and fonts"><p align="center"><sub><b>Text:</b> title and caption styles and fonts</sub></p></td>
    <td width="50%"><img src="docs/images/captions.png" alt="Captions tab: fixing a caption line by typing"><p align="center"><sub><b>Captions:</b> fix what was heard, line by line</sub></p></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/images/schedule.png" alt="Schedule: seven days side by side, with clips at their times and free times dashed"><p align="center"><sub><b>Schedule:</b> your week of posts, which you drag to move</sub></p></td>
    <td width="50%"><img src="docs/images/compilations.png" alt="Compilations: clips picked from a wall of posters, and put in order beside it"><p align="center"><sub><b>Compilations:</b> several clips in one video</sub></p></td>
  </tr>
  <tr>
    <td colspan="2"><img src="docs/images/results.png" alt="Results: one very big views number, then posts from best to worst with their pictures (made-up posts)"><p align="center"><sub><b>Results:</b> your views, and your posts from best to worst (made-up numbers)</sub></p></td>
  </tr>
  <tr>
    <td colspan="2"><img src="docs/images/history.png" alt="History: every moment found, with its score and whether it was rendered or posted"><p align="center"><sub><b>History:</b> every moment it ever found, searchable</sub></p></td>
  </tr>
</table>

## Timeline

234 versions in Clip Radar's first 73 days. [CHANGELOG.md](CHANGELOG.md) lists every change.

| When (2026) | Versions | What happened |
| --- | --- | --- |
| 12 Oct | 1.0 to 3.0 | Day one, as **VodClipper**: finding moments, the Windows app, live clipping, editing, automatic updates |
| 13 Oct | 3.0 to 3.8 | A score out of 100 on every clip, live clips without ads, a real trimming timeline |
| 14 Oct | 3.9 to 4.1 | Renamed **Clip Radar**. YouTube and X, and framing that follows the face |
| 21 to 29 Oct | 4.2 to 4.27 | The first big real-world tests, uploading to TikTok Studio, every screen rebuilt |
| 30 Oct to 9 Nov | 4.28 to 4.49 | Fewer and better clips, viewers' own clips as a signal, better titles, AMD and Intel cards |
| 11 to 18 Nov | 4.50 to 4.53 | Export VOD and Segments |
| 19 to 29 Nov | 5.0 to 5.8 | **Clip Radar 5**: Erase song, YouTube edits, Targets, use it from your phone |
| 30 Nov to 9 Dec | 5.9 to 5.40 | Scheduled posting, Results, learning from takedowns |
| 10 to 21 Dec | 6.0 to 6.12 | **Clip Radar 6**: a lasting history, streamer pages, What's working, going back a version |
| 22 Dec | 6.13 to 6.20 | Facecams that follow by themselves, running jokes, missed moments, Looks, and staying out of a game's way |
| 22 Dec | 6.21 | **A new look**, first of four parts: colours, menu and Home |
| 22 Dec | 6.22 | **The new Moments**: a much bigger video, with Skip and Keep either side of it |
| 22 Dec | 6.23 | **Exports as a wall of posters, Schedule as a week** you can drag clips around in |
| 22 Dec | 6.24 | **Compilations** get a screen of their own: pick clips, put them in order, watch them through, make one video |
| 23 Dec | 6.25 | **The new look is finished**: Results with one very big number and your posts from best to worst, and every other screen tidied to match |
| 23 Dec | 6.26 | **7TV emotes in titles**, and facecam boxes that fit the camera better and never take in the whole screen |
| 23 Dec | 6.27 | **Facecams found by the room behind them**: right on react content, and when the camera moves |
| 23 Dec | 6.28 | **Sound effects**, found by itself or placed by hand, **a caption colour for each person**, and a warning when a recording goes wrong. The preview shows text at its real size |
| 23 Dec | 6.29 | **Split a segment**: right-click it to make two |
| 23 Dec | 6.31 | **Uploads finish by themselves**, all on one YouTube page |
| 24 Dec | 6.32 | **The content check can look at the picture**: a real gun, smoking or vaping, and nudity |
| 24 Dec | 6.33 | **Suggest segments follows a camera out and about**: from a room to a car, a court and a shop |
| 24 Dec | 6.34 to 6.38 | **Compilations of any length**, picked by month and score, and **horizontal ones that show the whole picture**, from a wide, unedited backup of each clip, censored afresh |
| 24 Dec | 6.39 to 6.40 | **YouTube thumbnails** for exported VODs, segments and compilations: six to pick from, the streamer cut out, and it goes on the upload |
| 26 Dec | 6.41 | **Facecam boxes that fit and keep up**, Upload all to YouTube that finishes, bigger titles, and long activities kept in one segment |
| 28 Dec | 6.42 | **More thumbnail styles**: a Discord-style call, side by side and reaction, with bottom words and name labels |
| 29 Dec | 6.50 | **Longer vlogs**: up to five hours, better use of timestamps without a replay graph and a second pass for captions without punctuation |
| 29 Dec | 6.49 | **Vlog scenes**: quiet replay peaks get a pick of their own and automatic cuts follow nearby chapter breaks and pauses |
| 29 Dec | 6.48 | **Better picks on vlogs**: videos without chat are ranked by what viewers go back to, not mostly by how loud they are |
| 30 Dec | 6.52 | **One stream, one place**: a VOD and its export share their review and stay in Moments overnight, and YouTube uploads that press the right button |
| 31 Dec | 6.59 | **Muted swears stay muted**: mutes land on the word, the game keeps playing under them, and shouted swears are caught |
| 31 Dec | 6.60 | **The picture check, rebuilt**: it finds far more real guns and smoking, and stops taking white clothes in a white room for nudity |
| 31 Dec | 6.67 | **Live clips keep the payoff**: they run 10 seconds longer, and Live catches half of the moments viewers clipped most, up from a third |
| 31 Dec | 6.68 | **Open with the payoff**: a TikTok or Short can start on its best two seconds, rewind, then play from the start. It's off until you turn it on |
| 1 Jan 2027 | 6.73 | **Where a post's views are heading**: from its first hour, Results guesses its views at 7 days as a range that narrows at 3, 6 and 12 hours and 1 day, learns from every post that reaches a week, and says how good its last 30 guesses were |
| 1 Jan 2027 | 6.76 | **Search whole streams**: everything said on your saved streams and their chat, played from the line, and made into clips or a compilation |

### What's next

1. **A smaller job:** [phone-sized screens](https://github.com/allen1versonfr/ClipRadar/issues/214).
2. **[Bigger ideas for later](docs/plans/clip-intelligence-future.md)**, like storylines across streams and questions in plain English.

None of these have dates. All the plans are in [docs/plans](docs/plans/README.md).

## Then and now

Clip Radar's first screenshots were taken on 12 October 2026, its first day, as **VodClipper 2.0.0** on a cartoon sample video. Here is the same screen ten weeks later, on a cartoon stream too, with the [new look](docs/plans/fresh-look.md).

<table>
  <tr>
    <td width="50%"><img src="docs/images/then-2.0.0.png" alt="VodClipper 2.0.0: three clips from a cartoon sample video, a blue Keep button and a plain trim panel"><p align="center"><sub><b>Then: VodClipper 2.0.0</b> (12 Oct 2026)</sub></p></td>
    <td width="50%"><img src="docs/images/review.png" alt="Clip Radar 6.25.0: scored clips from a cartoon sample stream, a tall video between Skip and Keep, and a trimming bar along the bottom"><p align="center"><sub><b>Now: Clip Radar 6.25.0</b> (23 Dec 2026)</sub></p></td>
  </tr>
</table>

| | Then (2.0.0) | Now (6.25.0) |
| --- | --- | --- |
| Finding moments | Chat surges and audio spikes | Chat read for what it means (by chatters, 7TV emotes, laughter in many languages), a laughter, scream and cheer detector, viewers' own clips, YouTube's Most replayed, Deep scan for quiet lines, and a look back at the moments it missed |
| Each clip | 24 seconds each, no score | Its own length (15 s to 2 min), a score out of 100 in green, yellow or red, and the reason it was picked |
| Titles and captions | A Whisper title and word-by-word captions | Two titles to pick from, captions you fix by typing or drag anywhere, 5 caption styles and 8 fonts |
| Framing | Three vertical layouts | Auto-frame, facecams followed as they move, punch-in, Looks (colours), 9:16, 1:1 or 16:9, and a YouTube edit of every clip |
| Safety | None | A content check for what TikTok takes down: flag, hide, mute or bleep |
| Live | Moments sent to you to review while the stream is on | Targets that start when a streamer goes live, ad breaks left out, and a recording that picks up again after a restart |
| After the clip | Render, then post to TikTok | TikTok and YouTube uploads, a posting schedule, and Results with your views |
| Whole VODs | None | Export VOD with songs found and erased, and Segments |
| Memory | None | A history of every moment, a page for each streamer, running jokes, and what your best posts have in common |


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
| **A finished video** | On **Home**, paste a link (Twitch, YouTube or X) in the big box, or press **Browse…** for a video on your PC. Then press **Find clips**. **Change** has the settings. |
| **A live stream** | Paste the channel's link in the same box and pick **Live right now**, then press **Start live clipping**. To clip someone every time they go live, add them under **Watching for**. The first minute or two is spent learning what "normal" sounds like for the stream. |
| **Moments** | Keep (<kbd>Enter</kbd>) or skip (<kbd>X</kbd>) each suggestion. Trim it and edit the title (<kbd>T</kbd> cycles through ideas). Fix captions in the **Captions** tab, pick styles and fonts in **Text**, and set the layout in **Layout**. Drag the title or captions on the preview to move them. During a live session, <kbd>C</kbd> clips the last 30 seconds. |
| **Exports** | Kept clips render here as a wall of posters (or a list), named after their titles, with the post caption saved next to them as `.txt`. Select one to watch it, post it, or schedule it. |
| **Schedule** | Clips you scheduled for TikTok and YouTube Shorts, as a week you can drag them around in, or a list. Clip Radar posts each one at its time while it's open (closing the window hides it in the notification area), and anything that needs you is at the top. Posting times are in Settings › Posting schedule, where posts can also go to TikTok's or YouTube's own schedule so your PC can be off (5.13.0). |
| **Results** | Your views, and your posts from best to worst. Pick how far back to look at the top. |
| **Compilations** | Click rendered clips or press **Select all** or **Best of last month**, put them in order, and press **Make the video**. |

Clips are saved to `Videos\Clip Radar`. The full guide ships with the app as `README.txt`, and you can also read it in [docs/user-guide.txt](docs/user-guide.txt).

## Posting to TikTok

Clip Radar gets each clip ready and you post it in **TikTok Studio**, TikTok's own upload page, so there's no developer app to set up. In Exports, select a clip, check the caption, and press **Open TikTok Studio**. The caption (with your post hashtags) is copied, the video is selected in File Explorer to drag into the page, and TikTok Studio opens in your browser.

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

The main files (each one in `src/` starts with a line saying what it's for):

```
src/
  app.py          desktop window (pywebview / WebView2) and --selftest
  server.py       the state the app shares (projects, jobs, the queue, live sessions); starts the HTTP server
  render_queue.py the render queue: workers, rendering a clip, its checks, why a render failed
  listening.py    what's said in a video: transcripts, listening to clips, the deep scan
  live_glue.py    a live session started, and its moments turned into clips; Home › Running now; the hotkey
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
  titleemotes.py  7TV emotes in titles: finding them, and their pictures
  sfx.py          sound effects on clips: the sounds, and where one fits
  visual.py       what a clip's picture shows, for the content check (SigLIP 2, Marqo's and Freepik's nudity models)
  speakers.py     who's talking, for a caption colour for each person (CAM++)
  recwatch.py     a warning when a live recording goes wrong
  safety.py       content check (TOS scanner) and censoring
  vodexport.py    Export VOD: a whole video with muting and captions, and the copyright (music) scan
  songerase.py    Erase song: takes a song out of the sound and keeps talking and game sound (TIGER)
  targets.py      Home › Watching for (Targets): streamers watched and clipped as soon as they go live
  songid.py       Which song is it: recognises each music stretch (Shazam) and finds its recording on YouTube
  songref.py      Erase song with the song known: finds that recording in the stream and subtracts it
  segments.py     Segments: parts of a video edited together and exported as one
  compilation.py  Compilations: rendered clips joined into one video
  thumbnail.py    Thumbnails for exported VODs, segments and compilations: the best frames, and the finished picture
  cutout.py       the streamer cut out of a frame, for thumbnails (MODNet)
  widebackup.py   Save horizontal backups: a wide copy of each clip, for horizontal compilations
  schedule.py     scheduled posting's rules: posting times and the free ones
  poster.py       scheduled posting's worker: posts each clip at its time
  performance.py  Results: how posted clips do on TikTok and YouTube
  history.py      History: every moment, its versions and its posts
  streamsearch.py History › Whole streams: everything said and the chat of saved streams, and clips made from it
  streamers.py    Streamers: a page for each streamer
  hotkey.py       Ctrl+Alt+C clip hotkey on Windows
  updater.py      in-app updates from GitHub releases
  errorlog.py     every failure, kept in errors.jsonl for fixing later
  outcome.py      one clipradar.log line per upload, download, live start, render and Discord send
  spelling.py     common spelling fixes for titles and post captions
  tools_setup.py  downloads FFmpeg, yt-dlp and TwitchDownloader
  ui/             the logo, Inter and the caption fonts (OFL / Apache)
web/              the interface (React and TypeScript), built into src/web
scripts/          install, run and build scripts; dev.py has the commands development repeats
installer/        Inno Setup script
tests/            unit tests, and end-to-end tests with a fake Twitch chat and mock Twitch and GitHub APIs
docs/             user guide, plans and images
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

- **[jasontheween](https://www.twitch.tv/jasontheween)**: [NMS BOXING 5](https://www.twitch.tv/videos/2910903624), the title tests and some of the README's earlier screenshots (shown with permission), and the CORE [Friendsgiving stream](https://www.twitch.tv/videos/2938912970), others of the README's earlier screenshots.
- **[caseoh_](https://www.twitch.tv/caseoh_)**: [LOSING MY MIND](https://www.twitch.tv/videos/2921768812), the title tests ([docs/plans/titles-v2.md](docs/plans/titles-v2.md)).
- **[angeloDNC](https://www.twitch.tv/angelodnc)**: the Twitch stream of 9 November 2024 (the [Internet Archive's copy](https://archive.org/details/dnc241109)), used to check Find segments on a real stream (5.22.0).
- **CORE ([@createownruneverything](https://www.youtube.com/@createownruneverything))**: [$1 VS $10,000 RESTAURANTS IN JAPAN](https://www.youtube.com/watch?v=ANoZNWQXYZ4), the speed and efficiency audit.
- **The ranking tests** ([scripts/ranking_corpus.txt](scripts/ranking_corpus.txt)), public Twitch VODs from [stableronaldo](https://www.twitch.tv/stableronaldo), [hasanabi](https://www.twitch.tv/hasanabi), [plaqueboymax](https://www.twitch.tv/plaqueboymax), [jinnytty](https://www.twitch.tv/jinnytty), [realkatieb](https://www.twitch.tv/realkatieb), [e11ysa](https://www.twitch.tv/e11ysa), [itskreas](https://www.twitch.tv/itskreas), [mirssadvm](https://www.twitch.tv/mirssadvm), [peereira7](https://www.twitch.tv/peereira7), [bisteconee](https://www.twitch.tv/bisteconee), [papaplatte](https://www.twitch.tv/papaplatte), [coachlim](https://www.twitch.tv/coachlim), [indoorscream](https://www.twitch.tv/indoorscream), [ster](https://www.twitch.tv/ster), [paache_](https://www.twitch.tv/paache_), [agaamuza](https://www.twitch.tv/agaamuza), [ariathome](https://www.twitch.tv/ariathome), [tarik](https://www.twitch.tv/tarik) and [BLAST Premier](https://www.twitch.tv/blastpremier), with the clips their viewers made.

**Tools and models:** [FFmpeg](https://ffmpeg.org/), [yt-dlp](https://github.com/yt-dlp/yt-dlp), [TwitchDownloader](https://github.com/lay295/TwitchDownloader), [Whisper](https://github.com/openai/whisper) through [faster-whisper](https://github.com/SYSTRAN/faster-whisper) and [whisper.cpp](https://github.com/ggml-org/whisper.cpp), [ONNX Runtime](https://github.com/microsoft/onnxruntime), [EfficientAT](https://github.com/fschmid56/EfficientAT) (laughs, screams and cheers), [TIGER](https://github.com/JusperLee/TIGER) and [Ultimate Vocal Remover](https://github.com/Anjok07/ultimatevocalremovergui) (songs), [UltraFace](https://github.com/Linzaer/Ultra-Light-Fast-Generic-Face-Detector-1MB) (faces), [CAM++](https://github.com/modelscope/3D-Speaker) (who's talking), [ShazamIO](https://github.com/shazamio/ShazamIO), React, pywebview, Inno Setup and PyInstaller. Fonts under the Open Font License and Apache License: Inter, Anton, Montserrat, Poppins, Bebas Neue, Bangers and Luckiest Guy.

**Ideas** (never code) came from [CapCut](https://www.capcut.com/), YouTube Studio's Erase song, [Concat](https://github.com/jub0t/concat) and [PhotoCraft](https://github.com/storytold/photocraft).

Gaming Mode testing included **Assetto Corsa** and **The Witcher 3: Wild Hunt** on a Windows 11 PC with an AMD Ryzen 5 5600X, AMD Radeon RX 7600 XT (16 GB VRAM), and 16 GB RAM.

---

<sub>Clip Radar isn't affiliated with Twitch or TikTok. Only clip streams you own or have permission to repost.</sub>
