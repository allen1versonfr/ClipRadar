# Changelog

All notable changes to Clip Radar (called VodClipper before 4.0) are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Development
Nothing in the app changes: the checks on every pull request get faster, with every check still there.

- **A round of checks is shorter.** The end-to-end test has a job of its own (it was 13 of the build job's 24 minutes, with the
  installer and install tests waiting behind it), and the media and upload tests run in two halves each. The render jobs no longer
  each run the screens' Vitest tests; one does. The installed Python packages are kept between runs (installed again when
  `requirements.txt` or the setup changes, and weekly), instead of being installed in every job.
- **A flaky test file no longer costs a whole round.** Every render, app and upload part runs its files through
  `scripts/ci_tests.py`, as the unit tests do: a file that fails is run once more, only a second failure fails the part, and a
  re-run that passed is named in a warning. Every file runs, so one round shows all that fail.
- **`scripts/dev.py pr` runs `check` first** (`--no-check` skips it), and won't push to a pull request whose checks are still
  running with none failed, which would cancel them and start every one again (`--restart` pushes anyway).
- **`scripts/dev.py release` waits for the release before it** to be built, instead of stopping.
- **`scripts/dev.py timings`** says how long a round of checks takes now: the round, each job and the slowest steps.
- **`scripts/dev.py update`** brings the main checkout up to GitHub's main, and changes nothing when a file that isn't
  committed is in the way.
- **`scripts/dev.py clean` finds more that's finished:** song files left by checks no longer keep a checkout, nor does being at
  an earlier commit of a merged pull request. Without `--yes` it also lists the branches of the checkouts that would go.
- **`scripts/dev.py release` tests the merge more fairly.** It builds the screens before tests that open them in a browser, and a
  test that fails for a tool the PC doesn't have (FFmpeg, yt-dlp, ...) is skipped and named, instead of stopping the merge.
- The YouTube speed test no longer has a time limit, which a busy PC could miss: it checks that the comments and the sound are
  fetched while the video downloads.
- **Short test runs go ahead.** `scripts/dev.py test` no longer waits for another session's long work when it has under two minutes
  of tests, as last timed: one such run at a time goes beside it, unless it's a bench, whose times that would change.
- **`scripts/dev.py clean` compares files too:** a branch whose commit was amended after its pull request was pushed is finished
  when its files are exactly those of a merged one.
- **`scripts/dev.py release` takes turns.** Once a pull request's checks passed it has its turn until it's merged and its release
  is out; another session's release waits, so main no longer moves while one is being tested.
- **`scripts/dev.py facecams` has a score.** 50 real clips with their webcams checked by hand are kept in a folder of their own:
  it says how many each version has right, which are wrong, and fails when one got worse.
- YouTube Studio's upload page and Related video, checked on 1/1/2027: every part is there.

## [6.77.0] - 01/01/2027

### Added
- **A reminder for compilations you make every week or month.** In Compilations, next to its name, pick how often and the day. When
  it's due, the bar at the bottom says so on every screen, and Compilations opens with the clips since your last one picked
  already, except any that are in a compilation. A video you had started is left alone, with a button to add them. Making one, or Not this
  time, clears it until the next. Clip Radar has to be open to remind you; a day you missed is still due when you open it.

## [6.76.1] - 01/01/2027

### Fixed
- **Reading your posts in YouTube Studio no longer misses 20 of them.** With more than 30 videos or Shorts, Clip Radar could go
  to the second page before the first had all its rows, skip numbers 31 to 50, and still call the list complete. It now waits
  for them, and says so if a page wasn't read whole.
- **What you type in a segment's YouTube box stays.** Its title and description, chapters too, were lost when you left Segments,
  and Upload all then sent the segment's own name. They're kept on this PC now, also after a restart.

## [6.76.0] - 01/01/2027

### Added
- **Search whole streams.** History has a new tab, Whole streams, that searches everything said on your saved streams and their
  chat, not only the moments Clip Radar found.
  - Put a phrase in "quotes" to find those words in a row. Search what was said, chat, or both, and narrow it by streamer and dates.
  - Each result shows its stream, its time and the line with the words marked. Click it to play from 5 seconds before.
  - **Make a clip here** makes the clip and opens it in Moments. Tick several lines and **Make a compilation** makes them all,
    renders them in your current style and adds them to your compilation. One the content check flags waits in Moments instead.
  - A stream that was only partly heard says how much was, and **Hear the rest** listens to the rest in the background.
  - It's filled in the background from what Clip Radar already has, by a process of its own at the lowest priority, so it stays
    out of a recording's way, and it waits while you play a game. Who wrote a chat message is never kept in it.
  - A stream leaves the search with its project folder, or when you Forget its streamer with their history.
  - Streams Clip Radar recorded live are found by what was said only: their chat isn't saved yet.

### Changed
- Compilations says which clips are still rendering, and they join the video when they're done. It used to say their file
  wasn't on this PC any more.

## [6.75.1] - 01/01/2027

### Fixed
- **The last two hard facecam clips.** All 50 real clips with a webcam now get a box on every webcam and nothing else; the other
  48, and 61 more clips, are as they were.
  - **A webcam with nobody in it is found** when it sits in a corner over a scene and its picture moves. One showing an empty
    room where nothing moves still isn't: it looks the same as a picture on the page.
  - **The webcam in a stream you're watching gets no box.** It's away from all four edges of the picture and there for less of
    the clip than the streamer's own. A guest's webcam, put against an edge, keeps its box.
  - One of the two clips named under 6.72.1 was right all along: the second person was a guest in a call, whose webcam the
    streamer had put on the stream. The clip with a watched stream's webcam boxed had been counted as right.

### Development
- **`scripts/studio_check.py --related`** also says which Related video the Short has now, as the app reads it.

## [6.75.0] - 01/01/2027

### Added
- **Add chapters for exported segments.** In Segments, each exported video's YouTube box has Add chapters: it puts them at
  the end of the description, where you can change them before uploading.
  - **Where they come from:** the moments you kept, then where the activity or game changes, then the best moments found.
    At most 12, a minute or more apart, timed without the stretches you cut out. Moments you skipped aren't used.
  - **YouTube's rules are checked** (the first at 0:00, at least three, each 10 seconds or longer). When a segment can't meet
    them, no chapters are added and the box says which rule. If you change them into something YouTube wouldn't take, the
    box says so as you type, and they're left out when it goes up.

### Changed
- **Upload all to YouTube sends what's in each segment's box**, its title and description. It used to send the file's name
  and no description, whatever you had typed.

### Fixed
- **A clip with captions and sound effects no longer sometimes waits 45 seconds before it's made.** Since 6.70.0 the
  captions are drawn on a thread of their own, and with a sound effect mixed in FFmpeg could wait there for good: after
  45 seconds the clip was made again in one go, so it came out right, only late. The sound now goes in a part of its
  own. On the test machines this happened in about half the renders of a 15 fps clip; after the change, none in 52.
- **Cancelling a clip with captions no longer starts FFmpeg a second time** to make it another way before it stops.
- When drawing the captions apart does fail, the log and the clip's details say FFmpeg's reason.

## [6.73.1] - 01/01/2027

### Fixed
- **VOD downloads and live recordings never take a stream's vertical version when there's a horizontal one.** A Twitch
  Dual Format stream is sent both ways, and at Best available or 2160p the 1080 × 1920 picture could be taken over the
  1920 × 1080 one. The horizontal versions are now looked at first, at every quality, as the backup download does since
  6.71.0. A stream that's only vertical still downloads and records.
- **A 1080p version is no longer skipped because of its format.** H.264 goes first, so a stream whose 1080p only comes in
  HEVC was taken at 720p. Now H.264 goes first only when it has 1080p too.

## [6.73.0] - 01/01/2027

### Added
- **Where a post's views are heading.** From its first hour, Results shows each post's likely views at 7 days as a range,
  under its views ("heading for 9.1k to 18k") and in the post's panel with the most likely number. The range narrows at
  3, 6 and 12 hours and at 1 day, then stops changing; the panel shows the guess at each check, so it can be seen
  narrowing, and once the week is done, what the post got and whether it landed in the range.
  - **How it guesses:** from how much your earlier posts on the same account grew from the same point to 7 days, and
    what set the bigger growers apart (likes, comments and shares so far, and how late the check was).
  - **It learns by itself:** every post that reaches 7 days is worked in, and recent posts count more, so it follows
    when your posts start doing better or worse. The range is where most of its own recent guesses landed, so it widens
    after misses and narrows when it's been right.
  - **It says how good it is:** "At 6 hours, 24 of its last 30 guesses landed in the range; the middle one was usually
    22% off." Those are the guesses it would have made at the time, from only the posts whose week was done by then.
  - It needs 15 posts with a week of views on the platform to guess at all, and calls the guess early under 50. Older
    posts found in Studio, VOD, Segments and Compilations uploads, and posts taken down aren't guessed or learned from.
  - Worked out in the background when the numbers change (under a second for 3,000 posts), never while you wait.
- **`scripts/dev.py estimate [FILE]`:** how the estimate's guesses would have done on a performance.json, read only.

### Changed
- **Posts are also checked at 3, 6 and 12 hours** (1 hour, 1 day, 3 days and 7 days as before), for the estimate.
  The 1-hour check now counts until 3 hours (it was 6): a post first read later than that is read as its 3-hour check.
  On TikTok that's up to three more page reads a post, inside the same 30 an hour.

## [6.72.2] - 01/01/2027

### Development
Nothing in the app changes: this is about how it's made and checked.

- **Two branches with the same version are caught and put right.** `scripts/dev.py bump` warns when main, an open pull request or
  another checkout has the version. `renumber` merges main, keeps both changelog parts and changes the version on every line the
  branch wrote, code comments too.
- **`release` waits for the checks itself**, tests the pull request merged with the newest main, and stops when main moved meanwhile or
  already has that version or a newer one.
- **One heavy job at a time.** Tests, renders and timings wait for the session that's busy and say which. `bench` times a script with
  two versions in alternating pairs and gives the median and range. `--low` keeps work light while a stream is recorded.
- **`test` runs the slowest files first** and has `--exact`. The facecam test is split in three, so its parts run side by side.
- **`ci` shows the failed test's own lines, with their times. `web` builds the screens also when a unit test fails**, and says when
  they're old.
- **`clean` also removes merged branches**, and every command says when the main checkout is behind GitHub.
- **`facecams` compares the boxes of two versions on real clips**, with a picture of every clip whose box changed.
- **`scripts/studio_check.py --site youtube --related LINK`** now picks another video and checks that Save lights up, then leaves
  without saving.

## [6.72.1] - 31/12/2026

### Fixed
- **The facecam box is right on more of the hard clips.** On the same 50 real clips with a webcam, 48 now get a box on every webcam in
  the clip, up from 42, and no clip got worse. What was behind it:
  - Profile pictures in a row (an audience, a member list) aren't taken for webcams.
  - A second webcam is found when the person in it sits far back or moves about in it.
  - Someone who moves across the room keeps one box, not two on top of each other.
  - A call with people side by side gets a box on each whole picture.
  - A dark room on a dark page is boxed along the webcam's real edges.
- **Fixed starts from the boxes on screen.** Switching the facecam box from Follow by itself to Fixed brought back the last box you
  drew, from any video. It now keeps the ones found in this clip; your own is used when nothing was found.

### Known
- **Two of the 50 clips are still wrong:** a webcam with nobody in it isn't found, and when the streamer watches someone else's stream,
  that person's webcam can get a box too. Drag the box, or remove the extra one.

## [6.72.0] - 01/01/2027

### Changed
- **Clips with both captions and a title render faster again, with the same picture.** 6.70.0 drew the captions beside the
  cropping, blur and colours; now the title is drawn beside the captions too, instead of right after them. Measured on an
  RX 7600 XT with a 1080p60 video while two streams were being recorded: a Square blur clip renders at 2.2 times real time
  instead of 1.9 (the middle of ten pairs). Clips without captions or without a title, and clips that open with the payoff,
  are as before. A render that fails this way is made again the way it was before.

## [6.71.0] - 01/01/2027

### Added
- **Related video on the Shorts you've already uploaded.** Results › Related video on older Shorts lists them with the long video each
  one is from. Change any of them or pick None, then set them all with one button. Clip Radar sets them in its own YouTube Studio
  window, one at a time with a pause between them. A Short that has a Related video keeps it. It waits while a live stream is
  recorded, lets uploads go first, and stops if three Shorts in a row fail. Started again, it goes on with the rest.

### Changed
- **Deleting a VOD keeps its chat log.** Delete VODs took the chat with the video, and Twitch deletes a VOD's chat with the VOD, so
  it often couldn't be downloaded again. The video, its analysis and its thumbnails still go. A VOD with no clips keeps a small
  folder for its chat and your review, and opening its link again uses them.
- **Clip volume and Open with the payoff are at the top of Moments › Clip.** They were below the title and the post caption, off
  the bottom of a smaller window.

### Fixed
- **Related video finds more long videos.** A clip made during a live stream is found in the video saved from that stream, also when
  the VOD's scan didn't find the same moment. A segment uploaded before 6.69.0 is matched by the stretch Segments learned under its
  name. A full VOD whose project folder is gone is known by its file's name. A video whose length shows it was linked to the wrong
  upload is no longer offered.
- **Two uploads no longer get the same YouTube link in Results.** When YouTube's window still showed the video before, its link was
  kept for the next upload too. Results now asks for that upload's own link.
- **The Content check box says one thing at a time.** A clip you edited before it was ever checked said both that it hadn't been
  checked and that it had changed since its check, with a button for each. "Not checked" no longer shows above it while it's checking.
- **The backup Twitch download gets the right picture.** When yt-dlp can't download a VOD, TwitchDownloader is tried. It was only
  told a height, like 1080p, so it could take 30 frames a second over 60, the best quality when the VOD doesn't have that height,
  or, in an older TwitchDownloader, the vertical picture of a Dual Format stream. Clip Radar now reads the VOD's list of versions
  first and asks for the exact one. A vertical picture that comes anyway is refused.
- **A stream isn't deleted before its horizontal backups are made.** If the list of waiting backups was looked at just as it was
  being saved, Windows refused, and it looked as if none were waiting. It's now read after the save.

### Development
- **`scripts/dev.py`:** `ci` waits up to 40 minutes (it was 9, and the checks take about 24) and says a check failed as soon as it
  does. `bump` takes the changelog's parts (`bump 6.72.0 Changed Fixed`) and writes Added for a new minor version instead of always
  Fixed. `check` fails on a commit with a personal email.
- **Two test runs at once don't clash.** Eight tests talked to a fixed port, which could be another run's app. They now use the port
  their own app got.

## [6.70.1] - 01/01/2027

### Fixed
- **Pick a layout with a facecam and the box is on the facecam, by itself.** With Follow by itself on, Cam + game, Cam only and
  Square blur cam only first showed the last box you drew, from any video, and often kept it. On 50 real clips with a webcam, 43
  now get a box on exactly the webcam (every webcam in the clip, and nothing else), up from 2. Why it kept coming back: earlier
  fixes were measured on a clean setup, and these only go wrong once the app has been used for a while:
  - A box drawn on one video is a setting for all of them, and it beat what was found in the clip. It's now used only when nothing
    is found, or with Fixed.
  - Boxes you corrected on other videos changed the size of the box even when the webcam's own border had been measured, and cut
    the webcam. A measured border now wins; a correction on the same video still wins over that.
  - Every moment of a live stream got the first moment's answer about where the facecam is. Each has its own now.
- **No box from another video while the clip is looked at.** The Layout tab and the preview wait for the facecam, and say so. The
  look starts when you open the Layout tab, before you pick a layout, so the box is often there right away. A box you draw in the
  meantime is kept, and corrects what's found.
- **A door or a mirror behind the streamer isn't taken for the webcam's edge**, and someone sitting very still isn't
  taken for a photo.

### Known
- **Seven of the 50 clips are still wrong:** the camera inside a stream being watched instead of the streamer's own (2), a call with
  two people side by side, a dark room, a webcam bottom right that isn't found, a guest boxed without the streamer, and extra boxes
  on avatars. Drag the box there to fix it.

### Development
- The facecam tests now run on a setup that has been used: an old drawn box, shapes learned on other videos, and a layout without a
  facecam before one with it. 6.67.0 fails 15 of these checks.

## [6.70.0] - 01/01/2027

### Changed
- **Clips with captions or a title render faster, with the same picture.** Captions were drawn on each frame after its cropping,
  blur and colours, one step waiting for the other. Now FFmpeg does both at once. Measured on an RX 7600 XT with a 1080p60 video:
  a Square blur clip renders at 2.1 times real time instead of 1.5, a Cam + game clip at 2.2 instead of 1.9. Several
  clips rendering at once, or a busy PC, gain less. A long export is as before (the graphics card's encoder is its limit). An
  older FFmpeg that can't do this, a render that fails this way, and a clip that opens with the payoff draw them the way it was
  before.

## [6.69.0] - 31/12/2026

### Added
- **A Short links to your long video of the same stream.** Exports › YouTube Shorts has Related video, filled in with the uploaded
  segment the clip is in, else a compilation it's in, else the stream's full VOD. Pick another of your long videos, or None. A
  scheduled post keeps what was shown when you scheduled it. Clip Radar sets it in YouTube Studio's upload dialog when the field
  is there, else on the Short's own page once it's out. Only videos known to be on your own channel are offered, and Clip Radar
  picks the video by its id, never by its title alone. If YouTube Studio doesn't have the field (it needs advanced features),
  Exports says so once and the Short goes up without it.

### Development
- **`scripts/studio_check.py --site youtube --related LINK`** also checks Related video on one of your Shorts, without picking or
  saving anything. Run from a checkout, it now uses the installed app's browser window; it opened a new one that wasn't signed in.

## [6.68.0] - 31/12/2026

### Added
- **Open with the payoff**, a switch beside Clip volume in Moments › Clip, off by default. The clip starts with 1.5 to 2.5 seconds
  of its reaction, rewinds for a third of a second, then plays from its start. The opening ends on the reaction and never in the
  middle of a word, and it has the clip's captions, mutes and framing. If that makes the clip longer than your longest clip, its
  end is cut to fit, never the payoff. The preview plays it that way too (without the rewind) and says which seconds it opens
  with, or why it can't: the payoff is already in the first seconds, say. Each clip has its own switch, kept with it like its
  volume. Only vertical TikTok and Shorts clips: 16:9 YouTube videos and backups are as before.
- **What's working compares clips that opened with the payoff with those that didn't.** Each post keeps which it was, starting
  with clips made in this version, and nothing is said until there are enough of both, as with everything else there.

## [6.67.0] - 31/12/2026

### Changed
- **Live clips run 10 seconds longer, so the best part is in them.** Live often had a clip of the right moment and ended it
  before the part people clipped: that was half of what it missed. Clips now go on 10 seconds past where the reaction dies down,
  never past the longest length you chose. Replayed on 19 streams, Live caught 49% of the moments viewers clipped most, up from
  32%, and on nine streams kept aside for this 41%, up from 29%. More of its clips match one a viewer made, too. A typical Live
  clip is 33 seconds instead of 22 and arrives 6 to 7 seconds later. Clips of a set length and clips from a VOD are as before.

### Development
- **`scripts/eval_live.py` compares Live with an Automatic VOD list on the same recordings**, both with sound events and channel
  emotes, and says why Live missed what it missed. The first comparison (`docs/measurements.md`) had both off for Live.
- **Pull requests that change only notes and the dev tool skip the render tests and the Windows build.** Lint and the unit tests
  still run. Notes are `.md` files at the top, in `docs/` and `anti-slop/`, and `.claude/`; the dev tool is `scripts/dev.py` and
  its test. Anything else (the app, the tests, the installer, the workflows, the other scripts) still gets every check. The same
  holds for the merge on main, which then has nothing to release. The gate job decides, with `scripts/dev.py app-change`.
- **`scripts/dev.py check` installs ruff when it's missing**, at the version CI uses, and if it can't, skips lint and says why
  instead of failing.
- **`scripts/dev.py ci` says how the checks stand each minute and stops after 9 minutes** (`--wait MIN` to change it), with exit
  code 2 and what's still running, so a command time limit doesn't cut it off with nothing said.

## [6.66.0] - 31/12/2026

### Fixed
- **YouTube's daily upload limit is remembered for 24 hours.** Only the upload that met it stopped: Upload all pressed again a few
  minutes later put more videos in, and the ones YouTube wouldn't publish were left as drafts in Studio. Now every YouTube upload
  waits until YouTube lifts the limit, 24 hours after it said so, and says until when; nothing is put in before. A scheduled post
  is tried again then, instead of twice in the next half hour and then Needs you. Settings › YouTube says when uploads start
  again, with Upload again now to go before that.
- **Lowering the lowest score while a stream records no longer tries to clip moments that are gone.** It brought back moments
  from hours before, whose video the rolling buffer had already cleared, and each ended "Couldn't cut a moment". Only moments
  whose video is still recorded come back now, and the log says how many are from too long ago.

### Changed
- **A low memory warning in the diagnostics names the programs holding the memory**: the five that hold the most, how many of
  each run, and whether they're Clip Radar's own, its browser window included. Names only. Clip Radar's own process and helpers
  were about 1 GB while the PC had a few MB left and recordings froze, and the rest couldn't be told apart.

### Tests
- `tests/test_youtube_limit.py` (new): the limit remembered for 24 hours, a clock that went back, Upload again now, an unreadable
  file, the limit read from YouTube's dialog, and an upload stopped before anything opens.
- `tests/test_post_all.py`: a batch started after the limit puts nothing in. `tests/test_poster.py`: a scheduled post waits for
  the limit to lift, then goes out. `web/src/features/settings/YouTubePanel.test.tsx` (new): the limit and Upload again now.
- `tests/test_moment_finding.py`: only moments whose pieces are still on disk come back when the lowest score is lowered.
- `tests/test_diagnostics.py`: the programs in a low memory warning, Clip Radar's own apart, no command lines, at most every 5 minutes.
- `scripts/dev.py ci` and `release` use GitHub's REST API where `gh pr checks`, `pr view`, `pr merge` and `release view` can't run (no GraphQL); ci did this instead of
  saying it has none while they run. `tests/test_dev_tool.py` covers it.

## [6.65.0] - 31/12/2026

### Fixed
- **The check of the erased songs no longer says they're gone when Shazam didn't answer.** With no internet, a minute of song or less
  came back as clear, and so did the rest of a stream when the connection dropped partway. Parts with no answer are now asked again
  after 20 seconds, and the export lists the ones that still couldn't be checked. With no answers at all it says the check couldn't run.
- **The check's time estimate fits where the song eraser runs.** One speed was kept for the processor and the graphics card, so a
  check of about an hour on the card could say almost 9. Each has its own now, and the old one isn't used.

### Changed
- **Check YouTube won't still hear them is now Check the erased songs with Shazam**, in Export VOD and the automatic export. It asks
  Shazam, and YouTube has its own check, so YouTube can still catch a song Shazam misses. The export's steps and warnings say so too.

### Tests
- `tests/test_song_speed.py`: no answer isn't an all-clear, the second try, a connection lost partway, sound that can't be read.
- `tests/test_export_eta.py`: the processor's and the card's speeds apart, the old mixed one not read.
- `tests/test_vodexport.py`: parts that couldn't be checked are listed in the export's warning.

## [6.64.0] - 31/12/2026

### Fixed
- **A stream that stalls reconnects** when FFmpeg records it. The recording could end there.
- **Laughter is at the right time after a restart** in the middle of a recording. It was counted from the start of the stream.
- **A moment clipped just before a restart isn't clipped again** after it.
- **Closing Clip Radar during an automatic export** no longer cancels it. It's made the next time Clip Radar opens.
- **Restoring a settings backup leaves the automatic exports that are waiting alone.** It put the list from the backup in their place.
- **Open videos stay in Review's list.** They left it after about an hour.
- **Slow answers from YouTube about your targets don't hold up the screens.**
- **Two exports at once of streams with the same title** get a file name each.
- **Upload all in Segments doesn't send a segment twice** when the upload breaks off after Publish.
- **Segments says when a save failed**, and tries again. It stayed on "Saving…".
- **Undo takes back No captions and Remove watermark.** It took back the edit before them.
- **A song download you cancel isn't kept half finished.**
- **Your reviews and the list of past posts have a backup copy** too, for a file that can't be read.

## [6.63.0] - 31/12/2026

### Fixed
- **No second post after an upload is cut off.** When Clip Radar was closed, cancelled or hit an error after it had pressed Post or
  Publish, it forgot that it had. A scheduled post then went out again. It now says the clip may be out already and doesn't repeat it by
  itself. Uploading a whole VOD again asks you first.
- **Post now pressed twice at the same moment** starts one upload, not two.
- **Captions, titles and descriptions you type in Exports are kept as you type.** Schedule, Schedule all and Post selected used the old
  words.
- **Clear temporary files and the automatic cleanup leave the recorded pieces of a stream alone** until the stream is saved as a video,
  also after a failed save and a restart. Clear temporary files says how much it left and where.
- **Delete clips and Delete VODs keep your review** of recorded streams and of videos opened from your PC, as long as the video is there.
- **Finished clips stay in Exports when their drive isn't plugged in** as Clip Radar starts.
- **Your targets and your Exports list survive a failed read of their file.** Both have a backup copy now.

## [6.62.0] - 31/12/2026

### Added
- **Unselect all on Compilations**, next to Select all. It takes every clip out of your video, and Undo puts them back in the order you
  had them. Take all out, under the clip list, has Undo now too.

## [6.61.0] - 31/12/2026

### Added
- **YouTube chapters on compilations** (issue 332). The description ends with one chapter per clip, from the clips' titles and where they
  start in the finished video. If an edit breaks YouTube's rules, you're told why, and the chapters are left out of the upload; the rest
  of the description stays. YouTube needs at least 3 chapters of 10 seconds or more. Compilations made before this version get none,
  because where their clips start wasn't saved.
- **Duplicate warnings.** Compilations says when the same moment is in twice, and when a clip was in an earlier compilation, and which
  one. You can still use it.
- **Best of last month.** Pick a streamer and press it: last month's 10 best clips, as a horizontal video, with the name, description
  and thumbnail filled in. It asks before replacing clips you picked, and nothing is uploaded until you press Upload.

## [6.60.0] - 31/12/2026

### Changed
- **Look at the picture finds more real guns and smoking** (issue 187). On test pictures it catches 89% of real guns (it was 53%) and
  70% of smoking (it was 14%), when they're large and clear. It still misses most small ones, like a gun across the room.
- **It keeps less of your PC busy at once.** It uses 2 processor threads instead of 4, and gives its memory back after each clip instead of
  holding it until the app closes. It does more work in all: about 5 seconds for a minute of clip, and up to 30 on some close-ups.
- **It downloads 209 MB instead of 118**, for one more nudity model. With the setting already on, press Finish the
  download under it in Settings; pictures aren't looked at until then.

### Fixed
- **White clothes in a white room are no longer flagged as nudity.** A second nudity model now has to agree.

## [6.59.0] - 31/12/2026

### Added
- **Mute only the voice.** With Mute it on, a flagged word in a clip or compilation is taken out of the voice and the game's sound plays
  on. It needs the music remover (Settings › Downloads and tools); without it, everything goes silent for that moment as before. To
  switch it off: Settings › Content check › Keep the game sound under muted words. Export VOD and Segments still go silent.

### Changed
- **Mutes and bleeps land on the word** when captions are made on the graphics card. Whisper's own word times are read more exactly. On 22
  real clips, checked against a second speech model, 2 of 40 swears could still be heard for over 50 ms, down from 15 of 38, and less
  of the words beside them is muted. Captions take longer to make: up to about 1.8 times in tests. Videos heard on the graphics card
  before this update are heard again when you make captions.

### Fixed
- **A shouted swear is caught.** "!" was read as the letter i, so "shit!" was never flagged, muted or hidden in captions.
- **Swears joined to another word are caught**: "big-ass", "piece-of-shit", "fuckass", "deadass", "dogshit".
- **An amount of money isn't taken for a street address** ("$10,000 to St. Jude").
- **A mute set in Review covers the word** when the final captions time it a little differently.

## [6.58.0] - 31/12/2026

### Changed
- **Suggest segments looks again inside very long parts** (issue 348). A stream recorded live has no Twitch category saved, and one where the
  camera is carried around came out as parts of over 2 hours. A part over an hour with no game played in it is now cut where the place
  changes.
- **The same room isn't cut in two** when the camera stays put and nothing new is on screen.

## [6.57.0] - 30/12/2026

### Changed
- **Suggest segments cuts a recording less often** (issue 348). When the picture goes back to what was on a few minutes before (a chat
  between two matches, a giveaway's window and back), the way back isn't a new part. For streams with no Twitch category saved, such as
  the ones recorded live.
- **Fewer vague names**: a word has to belong to its part. One said just as much in the rest of the stream isn't its topic any more, and
  the part is "chats".

## [6.56.1] - 30/12/2026

### Fixed
- **Suggest segments follows the camera on a stream that never changes category** (issue 212). The better splitting from 6.33.0 only ran
  when the Twitch category changed during the stream, so one that was Just Chatting all through could have a part of over 2 hours.
- **A minute or two of silence no longer ends a part on its own** (issue 212): the picture has to change a little as well.
- **Two changes of place 2 to 3 minutes apart are both found**; the second was dropped.
- **Parts are named after what keeps coming up**, not a word said many times in one breath: a line of a song, or a word speech recognition
  repeated. When nothing does, the name is just "chats".

## [6.56.0] - 30/12/2026

### Added
- **Delete one recorded stream or exported VOD** (issue 213). Settings › Storage › Show videos lists each with its size, and
  deletes the one you pick with its subtitles. It works while a stream is being clipped.
- **A warning when a video is still open.** Before deleting one, or all of them, Storage names the program that has it open.

### Changed
- **Exporting a VOD again replaces its last export** once the new one is finished, instead of adding a "(2)" copy. It keeps the
  last one's file name. If that file is open or in use, or it's another stream with the same title, both are kept.
- **Export names keep the time readable**: "10-12 PM", as recorded streams have it, not "1012 PM".

## [6.55.0] - 30/12/2026

### Added
- **"What it missed" says why for live recordings too.** While it records, Clip Radar notes each moment it passes on: when,
  why, its score and its signals. A day later, when viewers' clips are looked up, each missed one gets its reason. Two are new:
  only one or two people in chat, and not like the clips you usually keep. Recordings started before this version have none.

## [6.54.1] - 30/12/2026

### Fixed
- **Clip Radar tells you when a stuck copy keeps it from opening.** If the copy already open froze, or Windows couldn't finish
  closing it, every new start quit without a word. After 15 seconds without an answer it now says so, and what to do.
- Notes typed the moment a streamer's page opens are no longer wiped.
- Clip Radar's own tests close the browsers they open. They stayed open, hidden, and used up the PC's memory.

## [6.54.0] - 30/12/2026

### Added
- **What it missed now counts live recordings.** A day after a Twitch recording ends, Clip Radar looks up which clips viewers
  made of that broadcast and compares them with the moments it found. It allows for ads and lost connections, and leaves out
  clips it can't place. The first start does this for recordings from the last 60 days, in the background. These clips never
  change how a recording's moments are ranked. It needs the broadcast to be saved as a VOD on Twitch.

## [6.53.0] - 30/12/2026

### Added
- **Why a moment was missed is saved with it.** For each moment viewers clipped, or you added, that Clip Radar hadn't
  suggested, it now saves its score, what each signal gave it and the reason: nothing stood out there, it scored too low, the
  list was already full, it was too close to another clip, a suggested clip left its payoff out, or it was in the first or last minute.
  "What it missed" in History shows the reason, also after the VOD is deleted. Moments saved before this version have none.

### Fixed
- **Edits in Moments no longer wait behind content checks.** Each edit starts a check that can take half a minute, and after a
  few edits in a row nothing more was saved until one finished. Closing Clip Radar in that time lost those edits. It now runs
  one check at a time, then one for what you changed meanwhile.

### Changed
- History's database has a new layout. If you go back to 6.52.2 or older, History is shown but not added to.

## [6.52.2] - 30/12/2026

### Fixed
- **History no longer forgets clips you kept or skipped.** When Clip Radar read a stream's file from before you pressed Keep
  or Skip, it put the clip back to undecided in History. An older file no longer changes a newer decision, and the decisions
  lost this way come back the first time this version starts.
- **Keeps, skips and edits on a live stream's moments are saved right away, also after the stream ended.** They were only
  written to disk when the stream found another moment or ended, so a restart could bring those moments back as not reviewed.

## [6.52.1] - 30/12/2026

### Fixed
- **Edits in Moments are saved right away again.** After a few trims or layout changes in a row, Clip Radar searched for the
  facecam several times at once. Until those searches finished, no edit was saved, including Undo all edits, and closing Clip
  Radar in that time lost it. It now searches once at a time and skips the searches that are already out of date.

## [6.52.0] - 30/12/2026

### Changed
- **A stream and its exported VOD are one stream.** Opening either one shows the moments you kept, skipped and edited in the
  other, and Home lists the stream once. This works for downloaded VODs as well as live recordings, and for exports made
  before this version when their name and length match. The flagged words, the suggested segments and your edit in Segments
  come along too.
- **New edits in Segments add the stream's date to their names**, and so to their YouTube titles. Untick Add the stream's date
  for an edit without it. An exported VOD's YouTube title starts with the stream's own title and date.

### Fixed
- **A stream you worked on in the evening is still there in the morning.** A live stream of six hours or more left Moments as
  soon as it ended, and an opened VOD left it half an hour after it was ready. Open videos now stay listed, and a stream that
  ended stays for three days, also after Clip Radar restarts or updates itself.
- Hide on Home no longer takes a stream out of Moments too.
- **The content check keeps working on saved streams.** Flags you muted or dismissed on a live moment came back empty in the
  saved stream, and a clip nobody had listened to yet said nothing was flagged. It now says it hasn't been checked.
- **YouTube: Publish anyway is pressed, not Got it.** Clip Radar now finds the button by its words, in whichever window YouTube
  asks. If Got it is the only button, it is pressed and Publish is tried again while YouTube checks the video, for up to five
  minutes.
- **YouTube: buttons are only pressed in the upload window your video is in**, not in one left over from the video before.
- **YouTube: a thumbnail counts as added only once YouTube shows it.** It's put in again if YouTube drops it, and you're told
  when it may be missing.
- YouTube: an upload stops right away, and says why, when YouTube closes its window or the day's upload limit is reached.
- YouTube: dates in titles use normal slashes, so searching for the date finds the video, and a long title keeps its date.
- YouTube: the description of a VOD opened from a file on your PC no longer includes where that file is.
- Your edits in Segments have a backup copy, so a file that can't be read no longer empties the list.

## [6.51.1] - 30/12/2026

### Fixed
- Auto-frame finds a webcam that's only on screen for part of a stream, when the rest is a full-screen camera.
  From half the video on it picks Cam + game. With less, it keeps following the person, and Cam + game or
  Cam only get the right box when you pick them.
- Auto-frame no longer boxes a tiny avatar when a real webcam is there.
- A webcam's box no longer takes in a thin strip of the page, like a scroll bar, between it and the screen's edge.

## [6.51.0] - 30/12/2026

### Fixed
- Windows follows the display scale when moving Clip Radar between monitors.
  Paused previews draw titles and boxes at the screen resolution up to 1920 px.
- Facecam tracking checks for changing thumbnails and stationary props beside a moving streamer.
  Layout uses the current video frame when available so you can draw the box immediately.
- Auto-frame measures the edges of a desktop webcam and keeps its full box as the streamer
  leans or turns away. It checks for size changes and ignores brief browser and game portraits.
  The box stops above a taskbar under the webcam and isn't narrowed by the outline of someone who sways.
- 7TV searches load the channel and public results together. Repeat searches reuse recent results,
  and titles with several emotes can load their pictures together.

## [6.50.0] - 29/12/2026

### Changed
- **Vlog ranking now works up to five hours.** For uploads longer than an hour, captions must cover at least half the
  seconds. Videos with chat keep their stream ranking.
- **When Most replayed is missing**, a timed comment and the surrounding half minute help distinguish a scene
  from a brief spike. With the graph hidden on the same 57 vlogs, automatic picks covered 111 of 275 peaks
  (109 before). At five 30-second clips per video, 71 peaks were covered (68 before).
- When automatic captions run together for minutes and the first pass finds no standout lines, Clip Radar tries
  shorter phrases. This can recover a reaction without changing the original captions.

## [6.49.0] - 29/12/2026

### Changed
- **Vlog picks follow Most replayed and scene breaks.** On captioned uploads without chat that use vlog ranking, a
  high point in YouTube's replay graph can earn a clip even during quiet action. Automatic cuts use nearby chapters
  and pauses in the captions to keep the setup and reaction together. On 57 vlogs with the graph available, the
  clips covered 259 of 275 replay peaks, up from 232, with fewer clips. With the graph hidden both covered 109.

## [6.48.0] - 29/12/2026

### Changed
- **Better automatic picks on vlogs and other YouTube videos without chat.** They were ranked mostly by how loud each moment is,
  which says little on an edited video. Now it counts where comments point, where the talking stops because something is happening,
  the captions and the sound together. On 57 vlogs, more of the moments viewers rewatch most are caught (109 of 275, 97 before) with
  fewer clips, and 33% of clips land on a rewatched part (27% before). Most are still missed. It needs YouTube's captions and a
  video of up to an hour. Streams with chat are picked exactly as before.

## [6.47.0] - 29/12/2026

### Added
- **Why a clip was picked.** Review now says, in a line or two, what made a clip stand out (for example a chat spike or a big
  reaction), from the clip's own scores, with the line that was said when Deep scan heard it. Nothing about how clips are picked changes.
- **OBS recordings come in by themselves.** Under Home › Finished video › OBS recordings, choose the folder OBS records to. Each new
  recording is opened and looked through for moments once OBS has finished writing it, one at a time, and shows up in Your streams.
  Recordings already in the folder are left alone (open them with Browse), nothing is copied, moved or uploaded, and only a folder on
  this PC's own drives can be chosen. Stop watching turns it off.

## [6.46.1] - 28/12/2026

### Security
- **Emergency Twitch sign-in fix.** In 6.46.0, the backup VOD downloader could expose a saved or browser sign-in
  in its process arguments. TwitchDownloader now runs signed out and Clip Radar omits its raw output from errors.
  Subscriber-only downloads depend on yt-dlp with your Twitch cookies. If you suspect exposure, revoke the affected Twitch session.

### Fixed
- TwitchDownloader remembers a 403 or Forbidden anywhere in the attempt, even before many more lines of output,
  so Best, 1440p and 2160p can retry once at 1080p.
- Manual and automatic yt-dlp updates share a lock. If the new executable can't move into place, Clip Radar tries
  to restore the previous copy. Failed checks and installs can retry before the usual daily check.

## [6.46.0] - 28/12/2026

### Fixed
- **Best, 1440p and 2160p downloads that Twitch refused now come down at 1080p.** When the backup downloader is asked for the best
  quality, 1440p or 2160p and Twitch refuses it (it can hold 2K and 4K back from a viewer who isn't signed in), it tries once more
  at 1080p instead of failing, and the log says so.

### Changed
- **The backup Twitch downloader uses your browser's Twitch sign-in.** With nobody signed in under Settings › Twitch, it now uses
  the sign-in from the browser chosen under Settings › Downloads and tools › Use cookies from, as the main downloader already
  does. It's read on this PC and only given to Twitch. Firefox works; Chrome and Edge on Windows keep their cookies from other
  programs, so pick Firefox there, or sign in under Settings › Twitch.

## [6.45.0] - 28/12/2026

### Changed
- **yt-dlp keeps itself up to date.** It's checked about once a day and updated when there's a newer release, and a download that
  fails the way an old yt-dlp does is tried once more after an update. The newest copy is always the one used: after you'd pressed
  Update downloader once, that copy was used for ever, even when an app update brought a newer one.
- **Quality and Speed work on the graphics card.** They only changed the picture when the processor made it; NVIDIA, Intel and AMD
  always got the same settings. Balanced makes the same file as before.
- **Speech to text spells names and emotes right all the way through.** The streamer's name, your words and the emotes were only used
  for the first 30 seconds of each stretch. The emotes are now the ones this stream's chat used most, not the shortest ones.
- **Long exports keep every piece on the graphics card.** A long video is made in pieces side by side, and on a PC with many cores one
  piece always went to the processor, several times slower, holding up the rest. Pieces now wait for the graphics card.
- **Downloads pause between tries** when Twitch or YouTube has a moment of trouble, instead of using up every try at once, and say how
  many pieces of the video couldn't be downloaded.

### Fixed
- **A YouTube Short could be posted twice.** One that failed after Publish was pressed was uploaded again 15 minutes later. It now goes
  to Needs you with "check your profile", as TikTok posts already did.
- **A VOD's chat could stop downloading for good.** A chat download stopped by closing Clip Radar left a file behind, and every later
  try quit on it, so moments were found by sound alone. Cleanup removes these files too.
- **Updating the downloader while it was in use failed** with "Access is denied", and the message blamed your internet connection.
  It now updates while yt-dlp runs (even when an older copy is still busy with a long live recording), checks the new copy first,
  and says what went wrong.
- **The backup Twitch downloader could fill drive C:.** It kept its pieces in Windows' temporary folder, whatever drive your projects
  are on. They now stay beside the download. It also uses your Twitch sign-in (for subscriber-only VODs) and Download quality, and
  isn't tried after a download that failed because the drive is full.
- **A stopped Segments export left a half-made video** with the segment's name in the folder. It's now only named once it's finished.
- **Two saves at once could undo the note that Post was pressed,** so a crash straight after could post a clip again.

## [6.44.2] - 28/12/2026

### Fixed
- **Deleting a compilation you've just made no longer says another program has it open.** Clip Radar itself was still reading the
  file, to make its picture for the Made tab. Delete now waits up to 5 seconds for a file that's in use. One that another
  program really keeps open is still refused, with the same message.


## [6.44.1] - 28/12/2026

### Changed
- **The menu is a little wider** (84 px, 76 before), so "Compilations" is the same size as every other name in it.
- **Buttons, tabs and boxes line up.** Paddings, corners and small text that were a pixel or so apart now share the same sizes.
- **Play, pause, the music note and the clock on a scheduled clip are drawn**, so they look the same whatever fonts the PC has.
- **Results says "No data"** where a number is missing, instead of a dash.
- Titles still being written in Moments' clip list are upright, not slanted.

### Fixed
- The streamer's name on a post in Results was the browser's violet. It's the same light colour as every other link.
- "Your usual at 7 days" on a post's chart no longer sits under the post's own line when there's a clear place for it.

## [6.44.0] - 28/12/2026

### Changed
- **YouTube videos come down in HD again.** YouTube now holds back its better versions (often leaving only 360p) unless yt-dlp
  can run a JavaScript program called Deno to work out its player. Clip Radar fetches Deno once (about 45 MB) the first time you
  open a YouTube link, and Settings › Downloads and tools › Update downloader fetches it too when it's missing. It sits next to
  yt-dlp in the tools folder. If it can't be downloaded, YouTube works as before, and the log says so. Twitch and X don't need it.
- **Deep scan hears long stretches about twice as fast.** Its 5 and 10 minute stretches are now heard in batches (faster-whisper's
  batched mode): pieces of up to 30 seconds, cut at pauses, heard several at once. faster-whisper's own benchmark puts it at about
  2x on the CPU and almost 4x on NVIDIA cards. It uses more memory while it runs, so the CPU hears 4 pieces at once, and only when
  4 GB of memory is free; otherwise it hears the old way. A clip's captions (under a minute) are heard as before.
- **Clip volume is steadier.** Each clip's loudness is measured first, while its captions and faces are worked out, and then the
  whole clip is turned up or down once to your level (-14 LUFS by default). Before, the volume was evened out as it went, which
  squeezed loud moments and often missed the level: a test clip with a quiet and a loud part came out at -11.2 LUFS before and
  -14.5 LUFS now, with its loud and quiet parts kept. A clip whose peaks would go too high, or that can't be measured, is evened
  out the old way.
- **The app opens a little quicker.** Home and Moments come with the app, and every other screen loads the first time you open it,
  so the window reads about a third less before it shows anything (1.3 MB down to about 0.84 MB).

### Developers
- `faster-whisper>=1.1.0` (batched mode) and `yt-dlp[default]>=2025.11.12` (JavaScript runtimes) in requirements.txt.
- New `src/jsruntime.py` (Deno on PATH, fetched when missing) and `tools_setup.get_deno`; `whisper._hear` takes the device and
  batches from `BATCH_FROM` seconds; `render.measure_loudness`, `render.loudnorm` and `audio_filter(o, measured)`.
- New tests: `tests/test_jsruntime.py`, `tests/test_whisper_batched.py`, `tests/test_loudness.py` (in CI).

## [6.43.0] - 28/12/2026

### Changed
- **Things move instead of jumping.** On the Exports wall, a poster slides to its new place when its clip is finished or
  posted, and the others close up behind it. A message in the corner rises into place and fades as it goes, and the ones still
  showing slide up. An "Are you sure?" box fades away after you answer, and the Schedule's panel slides away when you close it.
  Each move is short (a sixth of a second at most), and only ever answers something you did or a clip moving on.
- **"Show animations" off in Windows turns all of it off.** Things then just appear and go, as before.

## [6.42.0] - 28/12/2026

### Added
- **Call thumbnails.** A new style that looks like a Discord video call: one face in a big tile, or two side by side, with their names,
  a green ring on whoever's talking and your words in a speech bubble. Pick it under Streamer, Call. One of the six is made this way
  (two when two people are on screen). The second person can be someone in the same frame or a face from another moment of the video.
- **Side by side and Reaction thumbnails.** Two faces filling half the picture each, or your face huge on one side over what you're watching.
- **Bottom words and name labels** on thumbnails: a second big shout along the bottom (with FULL STREAM, FULL VOD and DAY 1 a press away), and up to three names you drag to the right people.

### Changed
- **Fewer words on thumbnails.** The words filled in from a title are three at most.

## [6.41.1] - 27/12/2026

### Fixed
- **A folder Windows refuses to open no longer stops Clip Radar finding its tools** (WinError 448, a link to an
  untrusted mount point). It's skipped, and the next place is tried.

## [6.41.0] - 26/12/2026

### Added
- **The facecam box follows someone who walks about.** When a camera fills the picture, or slides across it, the box now glides after the
  person in it, in the preview and in the export. It holds still while they only lean about.
- **Two cameras on Cam only.** A video call side by side is now found as two cameras; before, only one was. In a 9:16 clip they're one above the
  other, in a wide one side by side. Add a facecam and Auto-frame now say what they do when you point at them.

### Fixed
- **Facecam boxes that were too big.** A box cut the way you usually cut them could run past the camera's border and show the page or game
  behind it. It now stays inside the camera, and what's shown is centred on the face. A close face is no longer cropped at the forehead.
- **The box staying on an empty corner.** When a scene changed from a small facecam to a camera filling the picture, the box stayed where the
  facecam had been. It now goes to the person. A poster with a face on it and the tiny pictures in a list of people aren't taken for facecams.
- **A box you drew for one camera landing on another.** A box dragged around someone else was kept for the camera that was selected, and then
  used in every clip. It now goes to the camera it's around, or only to that clip when no face is in it.
- **Upload all to YouTube breaking after a video or two.** YouTube's "Video published" also says it's still checking the video. Clip Radar took
  that for a question, waited a minute on every video and then said it wasn't out. A big video still being sent could also be cut off by the
  next one, a page left open overnight stopped the first upload, and drafts weren't waited for.
- **Titles that were too small.** Auto size only made a title bigger when it fitted on one line. It now goes up to 30% bigger on two lines, and
  long titles go on a fourth line before they get hard to read on a phone. Turn Auto size off to use exactly the Size you set.
- **One long activity cut into dozens of segments.** Suggest segments judged each cut on the few minutes around it, so a giveaway of 3 hours
  that kept going between the same screens came out as 33 parts. Each cut now has to make sense for the whole stream: that giveaway is 4 parts.

## [6.40.3] - 24/12/2026

### Fixed
- **Thumbnails beside a video aren't taken for facecams.** On a page with other videos down its side, each face on a thumbnail could get a box of
  its own. A face that stays exactly the same from one look to the next is now known to be a picture and left out, in clips and in Auto-frame. A paused video
  or a poster is left out the same way.
- **The facecam is right from a clip's first moment.** Clip Radar now also looks at a few seconds before the clip, so a camera that moves just
  after it starts is boxed where it was until then. In the preview, a clip that is still being looked at uses the box of the nearest clip instead
  of the one in Layout, so the picture no longer starts in the wrong place and jumps.
- **The box no longer cuts someone off on one side.** When a streamer swayed in their chair, the outline of their head could be taken for the camera's
  border, so the box ended right beside their face. And a box close to the edge of the picture was slid over to it, off the streamer; now it's only stretched to it.
- **Captions stay one size through a clip.** Auto size sized each caption by its own length, so they grew and shrank from line to line, and one of
  17 letters came out bigger than the size you set. A long caption now gets a second line at the same size, or is at most a tenth smaller to stay on one.
  It only gets smaller than that when it would need a third line or a word is too wide.

## [6.40.2] - 24/12/2026

### Fixed
- **Thumbnails with "Clear face" and no face in them.** The face was looked for in a picture up to a few seconds before the one that was
  saved, so by then the streamer could have moved or be out of the picture. Both are now the same picture. This also puts the box and the
  cut-out where the face really is.
- A parcel, a sleeve or a bottle that looks like a face at first gets a second look, nearer, from further away and mirrored, and is mostly
  found out.
- **A piece of the TV cut out along with the streamer.** Dark hair in front of a dark TV fooled the cut-out. An edge as straight as a TV's
  beside or above the head is now noticed, and the face goes in a box instead.
- Cut-outs that lost the top of the head or a shoulder, in videos where the streamer walks around and a facecam was seen that isn't there.

## [6.40.1] - 24/12/2026

### Fixed
- **A live recording no longer loses footage while the PC is busy cutting a moment.** Downloading the stream and cutting moments took turns, and
  a live stream only offers its last 30 seconds or so: a slow cut could leave a hole of up to half a minute in the recording. The stream is now
  downloaded on its own, up to about 2 minutes ahead.
- Stopping a recording yourself keeps what was already downloaded.

### Changed
- If some of a stream is missed anyway (the connection dropped, or Clip Radar was closed), the recording's log says about how much.

## [6.40.0] - 24/12/2026

### Added
- **Thumbnails for segments and compilations.** The same maker as in Export VOD, in each one's YouTube box: Make 6 thumbnails, pick one, change
  it, and the upload puts it on the video.
  - **Make all thumbnails**, next to Upload all to YouTube in Segments, puts one on every segment that has none. Upload all then takes each
    segment's own. Change any of them in its own box.
  - The frames come from the clips in the video: a compilation's own clips, or the stream's clips in a segment while that stream is open.
    Compilations and segments made before this version use frames spread over the video.
  - A vertical video of 3 minutes or less goes up as a Short. YouTube takes no thumbnail for those, so none is offered.
  - If YouTube doesn't take a thumbnail, the video still goes out, and Clip Radar says which one.

## [6.39.0] - 24/12/2026

### Added
- **Thumbnails in Export VOD.** Once a video is exported, Make 6 thumbnails finds the best frames in it: around your best clips, where the
  streamer's face is big, sharp and well lit. Pick one, change it, and Upload to YouTube Studio puts it on the video.
  - The streamer is cut out, with a white edge and a glow. Or put their face in a box, or use the whole picture.
  - Change the words, lettering, colour, side and face size, darken the background, or drag an arrow and circle to what matters.
  - Use the moment on screen makes one from wherever the player is stopped. Make 6 more finds other moments.
  - The part that cuts the streamer out is a 13 MB download, the first time only. Everything runs on your PC, only when you ask, and it waits
    for a game.
  - After cutting parts out of an export, new frames come from the cut video, so nothing you removed is offered.
  - If YouTube doesn't take the thumbnail, the video still goes out, and Clip Radar says so. YouTube wants a checked phone number for these.

## [6.38.0] - 24/12/2026

### Changed
- **Horizontal compilations are made of your horizontal backups**, as the clips were streamed. None of a clip's own mutes, bleeps, sounds,
  colours or watermark is carried over any more. A clip with no backup gets one from its stream while that's on your PC; with neither, its
  finished version is used, and Compilations says how many.
  - Auto picks Horizontal when most of the clips have a backup or can get one.
  - Backups are brought to the same volume as each other in the video. Watch it through plays them too.
  - Clips that are wide already, or have a YouTube edit, get a backup as well.

### Added
- **Compilations are censored afresh.** Clip Radar listens to every clip in the video and mutes or bleeps the words it finds, by the words in
  Settings › Content check. Pick Mute, Bleep or Leave in under Censoring. It's on Mute to start with, or Bleep if that's what Content check uses.
  - Each clip has to be listened to, so a compilation takes longer. If one can't be, the video isn't made, so nothing goes in unchecked.

## [6.37.0] - 24/12/2026

### Added
- **Upload compilations to TikTok and YouTube**, from Compilations › Made. The same buttons as a clip in Exports: Upload to TikTok, Upload to
  YouTube, or open either Studio with the video ready.
  - A horizontal one starts on YouTube and a vertical one on TikTok. The other is one click away.
  - The title, caption, your hashtags and the streamer (when they're all one streamer's clips) are filled in, ready to change.
  - Results follows its views. On YouTube it's compared with your other videos, not with your Shorts.

### Changed
- A big video gets longer than 15 minutes to go up to TikTok before Clip Radar gives up on it.

## [6.36.0] - 24/12/2026

### Changed
- **Horizontal backups are uncensored and unedited.** A backup is now the clip as it was streamed: nothing muted or bleeped, and none of the
  clip's sound effects, volume, colours or watermark. It had those in 6.35.0.
  - Compilations stay censored: the clip's mutes, bleeps and other edits are put on a copy when one goes in a compilation. If what's
    censored in a clip can't be worked out, its backup is kept but no compilation uses it.
  - Backups from 6.35.0 are made again by themselves, for clips still in Exports whose stream is still on your PC. The others stay as they are.

## [6.35.0] - 24/12/2026

### Added
- **Horizontal compilations show the whole picture.** Vertical clips had black bars at the sides. Now, when a compilation is Horizontal, each
  clip uses its wide version if there is one. If not, one is made from its stream while that's on your PC, which takes longer. A clip whose
  stream is gone goes on a blurred background. Compilations says how many of each before you make the video.
- **Save horizontal backups**, in Settings › Export format, on by default. Each clip that renders also gets a wide copy with no captions or
  title, so a horizontal compilation has it even after the stream is deleted.
  - Pick 720p or 1080p, and Smaller files, Balanced or High.
  - They're saved after your clips are done and never while you're in a game. What you muted or bleeped in a clip stays so in its backup.
  - Clips that are wide already, or have a YouTube edit, don't get one. Clips rendered before this update don't either, but can still be made
    wide while their stream is on your PC.
  - They use disk space: Settings › Storage shows how much, and can delete them. With under 5 GB free, none is saved.
  - Deleting VODs, by hand or automatically, waits for backups still to be saved from them.
- A clip you deleted can still go in a compilation from its horizontal backup.

### Changed
- A vertical compilation uses a clip's vertical version when it has a YouTube edit too. It used whichever was made last.

## [6.34.0] - 24/12/2026

### Added
- **Compilations has a Select all button.** It adds every clip that matches your search, streamer, time and score, in the order shown.
- **Compilations can show only high scores.** Pick 50, 60, 70, 80 or 90 and up beside the streamer and time. Clips with no score are left
  out then. Select all and Add the best 10 follow it.
- **Compilations can show one month.** The time list has every month you have clips from, by when the stream was: pick a streamer and
  December 2026, press Add the best 10 or Select all, and you have their best of December.

### Changed
- **A compilation holds as many clips as you like.** It was 60 at most. A long one takes longer to make and needs free disk space for about
  2.5 times its clips; Clip Radar checks that before it starts. Show more goes on past 200 clips, and the list of picked clips scrolls on its
  own, so Make the video stays in reach.

## [6.33.0] - 24/12/2026

### Changed
- **Suggest segments follows a camera out and about.** On a stream that goes from a room to a car, a court and a shop, it found few of the
  changes: one part of a real 9-hour stream ran 2 hours 20 minutes, through a house, a car and a basketball court. It now looks at the light
  and colours of the whole stream at once and cuts where they change and stay changed.
  - On three real streams it was measured on, 24 of 29 changes of place were found (10 of 29 before), with 7 cuts too many (13 before).
  - It still misses changes between places that look alike, such as one room to the next.
  - It's used when the stream's Twitch category is known, and outside games. Other videos are split as before. How it was measured:
    `docs/audits/segment-splits-2026-12-24.md`.

### Fixed
- Suggest segments no longer names a part after a number or a doing word ("talks about wear and picture").

## [6.32.0] - 24/12/2026

### Added
- **The content check can look at the picture.** Turn on Look at the picture in Settings › Content check. It looks at a frame every 2 seconds for
  a real gun, smoking or vaping, and nudity, and flags them in Moments with the time to jump to and a fix that cuts around it. Nudity counts as
  Serious, so hands-free posting holds that clip. It's off until you turn it on, which downloads 118 MB once. Nothing leaves your computer.
  - A game's guns aren't flagged: 16 gameplay videos and 516 game pictures got no flags.
  - It misses a lot: it caught about half of the real guns and a third of the smoking in test pictures. No flag doesn't mean a clip is clear.
  - It doesn't look for blood, fights or pills. How it was measured: `docs/audits/picture-check-2026-12-24.md`.

### Fixed
- **Suggest segments called every part of a stream with no talking "Takes a break".** A quiet part whose picture keeps moving is now named
  "Watches or plays something". A still waiting screen is still a break. Both still start unticked.

## [6.31.1] - 23/12/2026

### Fixed
- **YouTube uploads stopped on the last step with Publish not pressed.** While YouTube still checks a new video, pressing Publish makes it ask
  "Go back" or "Publish anyway", and Clip Radar pressed Go back. It now presses Publish anyway. This was in every YouTube upload:
  Segments, Shorts, YouTube edits, Export VOD and scheduled posts.
- **Upload to YouTube and Upload to TikTok could look as if they did nothing.** The upload window now opens again when the browser was
  still running with its window closed, and it's opened up and put in front when it was minimised or behind Clip Radar. Scheduled posts
  leave it where it is, and a batch brings it forward once.
- Publish is pressed again when YouTube's page doesn't react to it.
- An upload that should have gone out but didn't is now in the error log, with what the page looked like and nothing personal.

## [6.31.0] - 23/12/2026

### Changed
- **Uploads go all the way by themselves.** Press Post for me is now on for TikTok and YouTube, and it's turned on once if you had it off
  or never chose. Turn it off again under Settings › TikTok or Settings › YouTube, or beside the upload buttons in Exports, and it stays off.
  A whole stream exported on its own after a live recording is still left for you to publish.
- **YouTube uploads share one page.** Upload all, Shorts, YouTube edits and Export VOD each opened a new tab per video. Now the next video goes
  in on the same page while the last is still being sent, without loading it again. Another tab only opens when that isn't possible.
- Press Post for me on YouTube uses who can see it and made for kids as set in Settings › YouTube. It was always Public before. Scheduled posts
  still go out as Public.
- Each upload shows how long Clip Radar's own steps took, without the time the video took to be sent. clipradar.log has it step by step.

### Fixed
- **Upload all to YouTube left every segment unfinished** when YouTube's Video language list wasn't found: it stopped on the Details step. Export
  VOD had the same fault. The language is now set when it can be, and never stops an upload.
- A dropped connection to YouTube Studio picks up in the same dialog instead of giving up, and never presses Publish twice.
- Upload all tries a segment that couldn't start once more after the others, stops with the reason at YouTube's daily upload limit, and is
  finished only once YouTube has every video.
- One clip that fails in Exports' Post selected no longer stops the clips after it, and Stop works at once.
- TikTok's pop-ups (tours, the offer to turn on content checks, cookies) are closed when they cover the caption box. A clip left in TikTok Studio
  for you to post is no longer thrown away by the next upload.
- **"Couldn't transcribe the clip to censor it (Some of the clip's audio could not be read)"** came after one failed try at reading the sound. It's
  now read again, then the clip is tried once more, and the log says why it failed.

## [6.30.0] - 23/12/2026

### Changed
- **Upload all to YouTube stands out in Segments.** Once an edit's segments are exported, it's the big green button, right under "Saved … videos"
  instead of below the list of files. Export turns grey and says "again", so it isn't pressed by mistake.
  Each video's own Upload to YouTube is grey too.

## [6.29.0] - 23/12/2026

### Added
- **Split a segment in two.** On Segments, right-click a segment on the timeline to split it right there, or in the list to split it at
  the playhead. There's a Split button under the timeline too. The second half is a new segment, named "… part 2", with its own share of
  the cuts, and the same volume and tick. Ctrl+Z undoes it.
- **The same for the parts Suggest segments finds** on Export VOD: right-click one on the timeline or in its list. Merge ↓ puts the two
  back together. A part that's already in Segments has Open in Segments there instead.

## [6.28.0] - 23/12/2026

### Added
- **Sound effects** on clips, in a new **Sounds** tab on Moments. Off until you turn them on.
  - **By itself:** Clip Radar looks for moments that suit a sound ("wait, what?", "let's go", a scream, everyone laughing at a line) and adds
    one. Just one, a few or lots, and never two on top of each other. Change, move or remove any of them.
  - **By hand:** only the sounds you add, at the playhead.
  - Ten sounds come with it, all made by Clip Radar, so there's nothing to license. Your own MP3 or WAV files can go in a folder.
  - The preview plays them where they'll be, and they're marked on the timeline.
- **A colour for each person** (Text › Captions). Clip Radar tells the voices in a clip apart, and everyone but the main person gets their
  own caption colour. Off until you turn it on; the first time, it downloads a 28 MB voice model. The Captions tab shows who says each line,
  where you can change it or say who the streamer is.
- **A warning when a recording goes wrong:** no new video for 3 minutes (and when it's back, with how much is missing), a recording stopped
  by an error, or a disk running out of room for the full stream. It's told the ways picked under Home › Targets › Alerts, for every
  stream you record, and shown on the recording. On by default.

### Fixed
- **The preview showed text bigger than the finished video has it.** Titles, captions and text watermarks came out 15 to 45% smaller in the
  video than in the preview, depending on the font. The preview now shows their real size, place and line breaks, in Moments and in
  Settings › Watermark. Finished videos are exactly as before: if the text now looks small, turn up its size in the Text tab.
- A text watermark on the 16:9 YouTube edit was previewed bigger than it is, too.
- **Glow captions with Highlight strong words on:** a strong word was drawn in the same colour as its glow in the finished video, so it
  couldn't be read. It's now white like the rest, as the preview shows it.
- **An edit could be undone by the one before it:** on a busy PC, the save of an edit could arrive after the save of the next one to the same
  clip and overwrite it. A save that arrives late is now ignored.


## [6.27.0] - 23/12/2026

### Changed
- **Facecams are known by the room behind the streamer, not only the face.** The room stays the same all stream; what's behind someone in a
  video being watched doesn't. It takes about as long as before.

### Fixed
- **React content:** the box went on the person in the video instead of the streamer. It now stays on the streamer, also when they look away.
- **Cameras that move:** one that's moved and put back is followed there and back, and one that's nudged along or made a bit bigger gets a
  box for each place instead of one big box around both.
- **Boxes too big:** when the game is paused or the page beside the camera is still, the camera's border is taken from the rest of the
  stream. A camera with no border at all (a green screen) gets a closer box.
- A chin or a hairline was sometimes taken for the camera's border, which cut into the head.
- The box Auto-frame draws for the whole video counted as one you drew, so a clip's own, closer look was ignored. Boxes you draw still win.

## [6.26.0] - 23/12/2026

### Added
- **7TV emotes in titles**, drawn as pictures among the words like emojis. Press **7TV** beside the title to pick one, or type its name
  between colons, like `:KEKW:`. The streamer's own emotes come first. The preview and the finished video show the same picture.
  - Animated emotes show as a still picture. In the post caption, the file name and lists an emote is written as its name.
  - Up to six pictures in one title. Without a connection, or for a name 7TV doesn't have, the title says the name.
- **Exports: Select all unposted** ticks every finished clip that hasn't been posted or scheduled and isn't on its way, ready for the
  buttons that post them together.
- **Streamers:** a "?" beside **Status** says what it is: your own note of where you are with a streamer about posting their clips.

### Changed
- **Facecam boxes fit the camera better.** Clip Radar looks for where the moving game meets the camera's picture, whatever the colours,
  so less of the game shows around the edge.
- **Following a face is quicker.** The crop keeps up better with someone who moves fast, and no longer waits a second and a half when the
  only person in the picture jumps to another spot.

### Fixed
- Sometimes the whole screen was taken as the facecam. A person filling the picture is no longer boxed as a camera, and a box that covers
  the whole screen is never used.

## [6.25.0] - 23/12/2026

The last of four parts of [the new look](docs/plans/fresh-look.md): Results, and a tidy of the other screens. Clips are made and posted as before.

### Added
- **Results opens with one very big number**: the views of the posts from the time you pick, and how that compares with the same
  length of time before it. **3 months** and **1 year** join the times you can pick.
- **Your posts from best to worst**, each with its place, its picture and a bar against your best one. **Newest first** goes by day as
  before, and Clip Radar remembers which you like. It shows ten at a time, with **Show more**.

### Changed
- The list shows the posts from the time picked at the top, the last month to start with. **All time** shows every post.
- The usual tiles, **Posts missing?** and the charts are under the list. **Posted in** is beside the charts it changes.
- A post's page opens on your best post of that time, on a card that stays in view while you scroll.
- A post can be opened from the keyboard.
- **Export VOD, Segments, Settings and Moments:** the last of the old greys and blues are gone, every tick is green, and the line beside
  the list goes all the way down.
- New pictures in the README, taken from the app on a cartoon stream drawn for it.

### Fixed
- Settings: the "?" for **Tell me when exports end** and the three **at once** choices sat on a line of their own.
- Export VOD: the "?" for the timeline's rows dropped onto a line of its own.
- Compilations: after deleting the video you had just made, **New** still said it was saved, with a player that couldn't play it.

## [6.24.0] - 22/12/2026

### Added
- **Compilations has its own screen**, in the menu above Export VOD. It was a bar in History.
  - **Pick clips from a wall of posters**, with search, streamer, time and best first. **Add the best 10** fills it for you.
  - **Put them in order** by dragging or with arrows, or by oldest, newest or best. It says how long the video will be.
  - **Watch it through** plays the clips one after another before anything is made.
  - **Made** lists your compilations, with a player, **Show in folder**, **Delete**, and **Change clips** to make another from the same ones.
  - What you've picked is kept when you leave the screen or close Clip Radar, and one being made carries on.

### Changed
- History's **Make a compilation** is now **Pick for a compilation**: ticked clips go to the Compilations screen, so its filters and
  running jokes can still be used to find them.

### Fixed
- **Settings › About:** "Diagnostic journal size" was pressed up against its box.
- Half-made parts of a compilation, left behind when Clip Radar was closed while making one, are cleared the next time you make one.

## [6.23.1] - 22/12/2026

### Fixed
- **Clips stopped with "Caption listening timed out" while their captions were still being heard.** Hearing had 3 minutes (or 4
  times the clip's length), and waiting for another job's turn and loading the speech model counted too. Now a clip only stops
  when the speech model shows no progress for 15 minutes, or the job it's waiting for sits on one part for 45.
- Captions that do get stuck are tried once more on their own, and the message says what to do.
- **A live stream's clips could be forgotten when Clip Radar closed.** It now writes down where each live recording is every
  minute and after every clip. After a crash or a forced close it carries on from there if the stream is still live, instead
  of starting over or going back to an old place. What you kept, skipped or renamed comes back too.
- Quitting could end the app before live recordings were saved, because it shut down twice at the same time.
- Closing Clip Radar just after opening it no longer ends a recording it was picking up again.
- A stream that was being saved as one video when Clip Radar closed is saved the next time it opens.
- Captions being heard ahead of a clip's turn can no longer get stuck and hold the clip back.

## [6.23.0] - 22/12/2026

The third of four parts of [the new look](docs/plans/fresh-look.md): Exports and Schedule. Clips are made and posted as before.

### Added
- **Exports is a wall of posters**, in groups: being made, ready to post, scheduled and posted. A clip being made fills with colour
  from the bottom as it renders. One held back by a game says so.
- **Schedule is a week:** seven days side by side, with each clip's picture at its time and your free times dashed. **Drag a clip**
  to a free time or another day to move it, with Undo. From the keyboard, the arrows go by post and by day, and `M` still moves.
- **Wall | List** on Exports and **Week | List** on Schedule. List is the view from before, and the app remembers which you use.

### Changed
- The Schedule button says when: **Schedule for 9:15 PM**. It's the main button on a finished clip while a platform it can go to
  has posting times.
- The panel beside Exports is narrower, with TikTok and YouTube Shorts behind two tabs. What you've typed in one stays while
  you look at the other.
- **Schedule all** and **Retry failed** sit on the group they act on in the wall.
- On Schedule's week, what needs you is one line at the top with the button that fixes it.
- Posters show a frame of the finished clip instead of the wide picture from the stream, taken again after the clip is rendered again.

### Fixed
- **Settings › Posting schedule** asks again when it can't load, and says why, instead of showing "Loading…" for good.

## [6.22.0] - 22/12/2026

The second of four parts of [the new look](docs/plans/fresh-look.md): Moments. Clips are found and made as before, and every
keyboard shortcut is the same.

### Changed
- **The video on Moments is much bigger:** about 60% taller in a 1440 × 900 window, and more than twice as tall on a small laptop.
  Behind it is a soft blur of the clip instead of black. It plays as smoothly as before.
- **Skip and Keep are tall buttons either side of the video**, or under it when the video is wide. They stay in the same place
  from clip to clip.
- **Everything about time is in one bar along the bottom:** playing, volume, trimming, the timeline and the whole stream, the full
  width of the window.
- **Look is picked from six small pictures of your clip** instead of six words.
- **After a skip, "why?" is asked under Skip** for a few seconds, instead of in a message in the corner. Still optional.
- The clip list shows taller pictures. In a small window it's behind **Clips**, so the video keeps its room.
- Messages on Moments come up over the clip list, so they don't cover the trim buttons.
- **The app's logo is at the top of the menu** instead of its name.
- Some buttons on Moments moved. **Detection settings**, the deep scan and the stream's details are behind **⋯** beside the
  stream's name. **Previous**, **Next** and **YouTube too** are at the top of the panel on the right. **No captions** is beside
  **Remove watermark**, and **Clip volume** is in the **Clip** tab.

### Removed
- The capital lettering that came with 6.21.0. Screen names and big numbers use the app's normal lettering again.

## [6.21.0] - 22/12/2026

The first of four parts of [the new look](docs/plans/fresh-look.md). Only how the app looks: clips are found and made as before.

### Added
- **Home shows where your clips are:** how many are left to go through, rendering, ready to post, scheduled, and posted in the
  last 7 days. Click one to go there. Clips waiting for a game to close are counted apart.
- **Your streams on Home have a picture and a signal:** how loud the stream was from start to end, with its clips in green.
  Videos from before this update get a picture where there is one, and the signal once you open them again.

### Changed
- **One box on Home for any link.** Paste a link, a channel or a file: it works out whether it's a finished video or a live
  stream, and you can switch it yourself. The settings for each are behind **Change**, and none are gone.
- **Recent** is now **Your streams**, and **Targets** on Home is now **Watching for**. **Add** adds someone; turning a target off or
  removing it is in its **Settings**.
- **A new menu:** an icon with its name under it, half as wide, so every screen has more room.
- **New colours and lettering:** a slight green tint instead of plain grey, solid shapes instead of thin outlines, and screen names
  in one of the caption fonts. Red text is easier to read.
- The bar at the bottom only shows when it has something to say.

## [6.20.0] - 22/12/2026

### Added
- **Settings › Performance › Make titles while I play.** Off, titles wait until you've left the game. On, they're made during
  it, and the game can freeze for moments at a time while each one is made. Everything else still waits.

### Fixed
- **Full exports wait for a game too.** An Export VOD that makes the picture again now waits to start while a full-screen game
  is in front, and a Segments export waits before its next stretch. What's already rendering finishes, and an export that
  only copies the picture doesn't wait.
- **A video you paused and resumed right away could end up cancelled.** The resumed one took over a step the paused one was
  still stopping. It now starts its own.

## [6.19.0] - 22/12/2026

### Changed
- **Titles need far less of the graphics card.** With the **Best** Whisper size, titles made on the card now use a lighter
  model: about 4 seconds each instead of 16, and 0.65 GB of the card's memory instead of 3.6 GB (measured on a Radeon RX
  7600 XT). It's downloaded once, in the background (574 MB); until it's here, titles go on with the full one.
- Captions and Deep scan keep the size you picked. A caption never reuses words the lighter model heard for a title.

## [6.18.2] - 22/12/2026

### Fixed
- **Time estimates after a game.** An export that waited for a game counted the wait as its own work, so the next ones were
  estimated far too long. A step that waited is no longer used for estimates.
- Recognising songs, and checking that YouTube won't still hear them, now wait for a game like the song eraser does.

## [6.18.1] - 22/12/2026

### Fixed
- **Clip Radar's window stops drawing behind a game.** Left open behind a full-screen game, it went on drawing up to 180 times
  a second that nobody could see. It now stops, and is back as soon as you pick it or the game goes. On another screen
  than the game's it keeps drawing, since you can see it there.
- Closing a game could make Clip Radar take the program behind it for a game for a few seconds.

## [6.18.0] - 22/12/2026

### Changed
- **Heavy work waits while you play.** With **Keep the PC responsive** (the default), new renders, titles, Deep scan, Suggest
  segments, compilations and song erasing wait while a full-screen game is in front, and go on a minute after you leave
  it, live moments strongest first. Live streams are still recorded and their moments found, and a clip that's already
  rendering finishes. A full-screen browser or video player doesn't count as a game.
- **Gaming mode** holds all of that too, not only renders, until you pick another option. **Finish faster** never waits.
- The bar at the bottom says how many clips and titles are waiting, and for what.
- When a game starts, speech and song eraser models nobody is using give their memory back at once, not 10 minutes later.

## [6.17.0] - 22/12/2026

### Added
- **Looks.** Layout › **Look** changes a clip's colours: **Brighter** lifts dark games and dim rooms, **Vivid** and **Punchy**
  make the picture stronger, **Soft** calms it, and **No colour** is black and white, each with a strength. The title,
  captions and watermark keep their own colours. It shows in the preview at once and applies to clips you keep from then
  on. It's off until you pick one, and off costs nothing; with one on, an export took about 4% longer in a test on
  the processor.
- **Save picture.** Clip › **Save picture** saves the moment on screen as a JPG at the video's full size, for a thumbnail or a
  post, without the title, captions or watermark. Pictures go in a Pictures folder next to your projects, so Delete VODs
  and Delete all clips leave them alone.
- Results and History compare how clips did by their look, like the other edit settings.

### Changed
- The "very dark" warning on a finished clip says where to make it brighter.

## [6.16.0] - 22/12/2026

### Added
- **Facecams follow by themselves.** In Cam + game, Cam only and Square blur cam only, Clip Radar finds the camera in each
  clip and keeps the box on it: when it's moved or made bigger partway through, the clip changes with it at that moment, in
  the preview and the export. A guest's camera gets a box of its own, up to four. A face in a video being watched doesn't.
  It's on for everyone. Layout › Facecam › **Fixed** goes back to one box, exactly where you draw it.
- **Fix a box and it's remembered.** Drag a new box, or add or remove one, and it holds for every clip of that video where
  the camera is there. Clip Radar learns how you cut that streamer's camera and does it on their next videos. **Back to
  automatic** undoes it, and what was learned from it. A box you drew before is still used while the camera is in it.
- **Pick who to follow.** Whole frame › **Pick someone** shows everyone in the picture: click a person and the crop follows
  them from there until the picture cuts. Picking the same spot in two videos makes it the usual one for that streamer.
- **The chat in the picture.** A VOD reposted to YouTube has no chat replay, but the streamer's chat box is often still on
  screen. Clip Radar finds it, follows it when it's moved or resized, and ranks moments higher where it suddenly speeds
  up. It measures speed and doesn't read the words. Chat too fast to measure is left alone, and videos with a real chat don't
  use it. Home › Advanced › **Use the chat in the picture** turns it off. Tested on made-up streams, not yet on a set of real
  reposted VODs.

### Changed
- **Notifications look like Clip Radar's.** They carry its name and icon in place of Windows PowerShell's. A finished
  export shows a picture of the video and an **Open folder** button, and a streamer going live has a **Watch** button.
- The picture in the Layout tab shows the moment you're paused at.

### Fixed
- Switching a clip to Whole frame starts following the face in the preview at once. It could wait for another change first.

## [6.15.0] - 22/12/2026

### Added
- **Running jokes.** In History, pick a streamer and open **Running jokes**: unusual phrases they came back to on different
  streams that no other streamer you clip says. Click one to see its moments. Greetings and habits said on nearly every
  stream are left out. It counts words, with no AI, and only knows moments whose words Clip Radar has.
- **Callbacks.** When a clip has one of those phrases, Review says so, with the date it was said before and a link to that
  moment. A moment opened in History shows what it **connects to**.
- **Compilations.** In History, **Make a compilation** lets you tick rendered clips and join them into one video, oldest,
  newest or best first, vertical or horizontal. Your ticks stay while you search. It's saved in VODs › Compilations, and the
  clips aren't changed. Settings › Storage shows how much space compilations take and can delete them.
- **What it missed.** In History, the moments viewers clipped on Twitch, or you added yourself, that Clip Radar hadn't
  suggested, with a link to each on Twitch, and how many of the viewers' moments it did suggest. It fills in from the VODs
  you still have, and stays after a VOD is deleted. VODs where you asked for a set number of clips are left out.
- Searching History for words "in quotes" finds them in a row.

### Changed
- **A reaction that keeps going counts for more than a quick spike.** On 8 Twitch streams kept aside for the test, the top 20
  found 41% of the moments viewers clipped (33% before), and Automatic suggested about 22 clips a stream (25 before). It
  applies to streams with chat, not to live clipping. Details: `docs/audits/ranking-held-2026-12-22.md`.

## [6.14.0] - 22/12/2026

### Added
- **Why you skipped a clip is kept with the clip.** The buttons after a skip were only counted before; now the reason
  is saved with the clip and shown in History when you open its row. There's a new one, **Needs context**.
- **Which version found each clip.** Every clip found from now on remembers the Clip Radar version that found it.
- History › How they did shows **Why you skipped**, and **Kept, by version**: the share you kept of what each version
  found, once it has 20 picks. Clips found before this version, and ones you added yourself, have no version.

### Changed
- A clip skipped as a **bad cut** or a **duplicate** is no longer learned from: that says nothing against that kind of
  moment. Those skips used to push similar moments down. Reasons given before this version weren't tied to a clip, so
  those skips still count.
- History's file moves to layout 5. Going back to an older version still shows History, but doesn't add to it.

## [6.13.0] - 22/12/2026

### Changed
- **The untouched recording leaves the list once its stream is done.** When a target's stream is exported on its own, the
  finished video takes the recording's place on Export VOD, with its suggested segments, streamer and date. The recording
  isn't deleted: it's under On this PC, labelled as the original. Recordings already exported this way give their place up
  the next time Clip Radar opens. The recording stays when its export was made at a smaller size and segments were
  suggested, so segments keep the full-size picture.
- **A streamer's YouTube channel is that streamer.** A video from @JasonTheWeenVODs gets jasontheween's name, hashtags and
  per-streamer tags when jasontheween is one you clip on Twitch, and Streamers counts the two as one. Split takes a channel
  back out for good. A clips or VODs channel named after nobody known goes by the one streamer its video's title names. A
  channel that belongs to nobody known gets its own name as a hashtag.

### Fixed
- **Spelling knows names.** Yugi, Marlon, Jdab, Cinna, streamers you clip and the names in Settings › Caption words are no
  longer "fixed" into other words. Typed in lower case, Fix spelling gives them their capital ("yugi's" → "Yugi's"). They're
  also added to the app window's own dictionary when it opens, so it doesn't underline them; Windows' dictionary isn't changed.
- A video with the YouTube watermark already on it doesn't get it a second time when segments are cut from it.

## [6.12.8] - 21/12/2026

- Cutting a cleaned VOD now copies intact H.264 and HEVC picture groups and re-encodes short cut edges at high quality when the video's timing and format allow it. The app checks the joined frame count and playback and retains the existing exact-cut fallback.

## [6.12.7] - 21/12/2026

- More natural, properly capitalized clip titles and captions, based on the transcript and actual viewer/chat wording. Automatic captions no longer add stock engagement questions, and automatic hashtags use the known creator, game, relevant topic and source. Your configured tags take priority.
- Export VOD can cut sections directly from an already cleaned export, including one reopened from Exported VODs. A separate trimmed file keeps song muting and other audio changes. Copy the picture at exact keyframes when possible, otherwise make the cuts accurately without running the audio models again.

## [6.12.6] - 21/12/2026

- Segment editing and VOD selection support Ctrl+Z. Storage can clear exported segments while keeping their edits.
- Title generation supports emoji, and censoring recognizes more swearing and covers slightly more of each flagged word.
- Improve Studio upload tab recovery, link capture, and Results tracking for exported VODs.
- Caption preparation prioritizes clips over other listening work, reports speech-model waits, and retries once if listening stalls. Censoring also covers words that cross the clip boundary.

## [6.12.5] - 21/12/2026

### Added
- Settings › About › Export AI Diagnostics: a local ZIP with a summary, structured errors and activity, resource samples,
  system details and investigation guidance for Claude or Codex.
- Bounded asynchronous activity journals and automatic warning detection for missing live segments, prolonged lack of
  progress, unusual completed-job durations, low memory or disk space and render fallback. Windows GPU counters are
  sampled in the background when supported; unavailable readings stay unavailable.
- Configurable diagnostic journal storage, automatic compressed rotation and stronger credential and URL redaction.
  No media, browser profiles or settings files are included in the export.

## [6.12.4] - 20/12/2026

### Fixed
- Live moments restored after an update or restart can be trimmed, checked, transcribed and rendered even when their
  signal analysis wasn't saved. The timeline shows empty signals and uses the video's measured duration.
- When automatic censoring needs speech, an unavailable speech model or unreadable audio no longer silently passes
  the clip as clean. The existing YouTube caption fallback still works; otherwise the render stops and explains why.
- YouTube no longer treats the disappearance of its upload wizard as proof of publication or scheduling. Check Studio
  before retrying an uncertain upload. TikTok detects upload errors before typing and doesn't resend a file after
  losing contact once selection has started.
- A cached download link refused with HTTP 403 gets one fresh lookup; failures explain what to check.
- Tool errors include the exit code even when FFmpeg prints nothing; the full-stream save retains its one safe retry.

### Changed
- Review records whether playback reloaded or the playable copy loaded, failed, or could not play, along with the
  jobs and render stages active at the time. A delayed reload cannot seek a different clip.

## [6.12.3] - 18/12/2026

### Fixed
- Clip Radar in the notification area, or minimized, no longer keeps drawing its page. Closing the window to the
  notification area only hid the window around the page, so the page still counted as on screen and redrew every
  frame, about 180 times a second on a 180 Hz monitor. That kept the GPU busy, and videos playing in other apps
  could stutter or flicker on another monitor. Now the page is told it's hidden, so it stops drawing until you open
  Clip Radar again (`src/window_vis.py`, `tests/test_window_vis.py`).

## [6.12.2] - 17/12/2026

### Added
- **Pick a time…** in Exports › a clip's Schedule now shows your best posting times for the platform you're
  scheduling, as **Move…** on the Schedule screen has since 6.12.1: the strip of the day's 24 hours, whether the time
  picked is a best hour, **Next best time**, and "not enough posts yet" or "worked out once clipping and rendering
  finish" when there's no answer. They're asked for when you point at or focus the button, not with every panel,
  and while clipping or rendering only the last answer is looked up.

### Changed
- CI: a test file that fails in the unit-test job is run once more by itself, and only a second failure fails the
  job. Every file that passed on the re-run is named in a warning and in the job summary
  (`scripts/ci_tests.py`). No job is re-run whole.
- CI: tests that time themselves against a fixed limit allow 3 times as long on GitHub's runners
  (`CLIPRADAR_TIME_SLACK`, `tests/ci_slack.py`). On your PC the limits are as before. Lower bounds and comparisons
  (faster than real time, faster than one by one) aren't scaled.

## [6.12.1] - 17/12/2026

### Added
- **When your posts did best** on the Schedule screen, under your posting times: one line per platform in plain
  words ("TikTok: best 10 PM–1 AM", "Shorts: best 9 PM–midnight") with how sure it is (*clear pattern* or *early
  sign*), and a "?" that says where the times come from. Below 20 posts with a week of views it says "not enough
  posts yet (12 of 20)"; with enough posts and no stretch that holds up, "no time of day stands out yet".
- **Move…** marks your best hours on a strip of the day's 24 hours, says whether the time picked is one, and
  **Next best time** fills in the next free posting time inside one (or the next whole hour in one). Free times
  inside a best hour say so.

### Changed
- The best times are the same ones Results shows (worked out from your posts' views, on this PC's clock). Nothing
  is worked out while a clip downloads or renders: the Schedule screen uses the last answer, or says they're
  worked out once that finishes. How posts are scheduled and held hasn't changed.

## [6.12.0] - 17/12/2026

### Added
- **What's working** on Results: up to three differences between your posts that did better and those that didn't,
  from what the moment had, the kind of title, the length, the streamer, the label, the game and the edit settings.
  Each says both sides' numbers ("Usually better than 64% of your posts, against 41% for the rest · 38 and 33
  posts") and how sure it is (*Clear pattern* or *Early sign*). A difference that isn't sure enough isn't shown, and
  "Nothing stands out yet" is a real answer. It starts at 20 posts with a week of views.
- **When your posts did best** on Results: the 3-hour stretch your posts did best in, when one holds up, and a bar
  for each hour of the day they went up in, with **Show as table**.
- **Use views when ranking clips** in Settings › Views (Off, A little, More): moments like your posts that did
  better move up Clip Radar's list, by at most 1.5 or 2.5 points. It starts at 20 posts with a week of views and
  only while it puts the better-viewed post first more often than a coin toss on your newest posts; otherwise it
  moves nothing. **Off by default**: on the posts it was checked on, views didn't yet beat a coin toss.
- **Ranking uses views** tile on Results: Off, Not yet, Paused (it didn't pass the check) or how much of its full
  effect it's at.
- **What views taught it** in Settings › Clip ranking › What it learned: what the views model learned, or why it
  isn't used yet, on its own line next to what keeps and skips taught it.
- Posts from before Clip Radar kept a history count too, once they're linked to a moment, and a streamer's merged
  channels count as one streamer.

### Changed
- Forget everything in Clip ranking says that views from your posts are kept (forget those in Settings › Views).
- Results' "Not enough posts yet" no longer says these come in later versions.

## [6.11.0] - 17/12/2026

### Added
- **History**, a new screen in the menu: every moment Clip Radar has found, kept, rendered or posted, even after the
  video is deleted. Search what was said, titles, reasons, streamers and games, and filter by stage (Found, Kept,
  Rendered, Posted, Tracked, Skipped), streamer, game, account, label and date. Sort by newest or best: a posted
  moment's best post against your usual, otherwise its score out of 100, and each row says which.
- Each row shows where the moment sits in its stream, its labels, its stage and its number. Open it to see its
  family (every version rendered and every post, each post opening in Results) and a button that opens the source at
  that second.
- **Labels:** Clip Radar labels moments from what it heard and how chat reacted (Funny, Rage, Unexpected, Awkward,
  Chat interaction, Gameplay). Add your own to any moment; take any label off and it stays off.
- **Saved questions:** save the filters you're using under a name. Two are built in: *Kept, never posted*, and *Did
  well, never posted elsewhere* (above your usual on TikTok or YouTube and not on the other yet).
- **How they did:** a panel with the middle "better than N%" of the filtered moments' posts, split by label,
  streamer, game and, for one streamer, edit setting and clip length. A group needs 8 posts to be shown, and "above"
  or "below your usual" is said only when it's at least 10 points from the middle and more than chance.
- **To confirm:** posts made before Clip Radar kept a history that it wasn't sure of. Say yes or no to each suggested
  moment, and give posts with no streamer one, a whole hashtag group at once. Answers are kept.
- **Merge streamers** in Streamers: a streamer's VOD, clips or YouTube channel counted as the streamer. Tick two or
  more and press Merge, or use Merge with… on a page, and pick the name to keep (its status stays). Moments, posts,
  views, channels and the log are then counted together, in History too, and new posts from a merged channel go to
  the kept streamer. Split on the page puts a name back exactly as it was.
- **Possibly the same streamer** at the top of Streamers: names that look like one streamer's channels
  (jasontheween and @jasontheweenvod), with Merge and Not the same. Nothing merges unless you say so.
- **Posted before** in Review: a suggestion that's the same moment as one you already posted, or the same words
  from another upload of the stream, says when it was posted and how many views it has.

### Fixed
- A streamer known only by a YouTube handle (@name) had a page that wouldn't open, and History's streamer filter
  found none of their moments.
- The keyboard focus ring on switches like Sort by and Platform showed only one edge. It now goes all the way round,
  just inside the button.

### Changed
- History's file moves to layout 4 when 6.11.0 first opens it. Going back to an older version keeps it readable, but
  6.10.0 and older only show it without adding to it.

## [6.10.0] - 17/12/2026

### Added
- **Go back to an older version**, for when an update breaks something. Settings › Updates › All versions has a
  **Go back** button on each older release. Before anything changes, it tells you what happens: Clip Radar copies your
  settings, lists and History to `rollback-backups` in the data folder (the last 3 are kept), downloads that version's
  installer, checks its size and GitHub's checksum, then installs it like an update. A portable copy unpacks the older
  version next to itself instead and opens it; the copy you had stays as it was.
- Automatic update checks turn off when you go back, so the older version isn't updated straight back. Settings ›
  Updates says which version you went back from, where the copy of your data is, and has **Resume updates**.
  Updating again (or ticking "Check for updates automatically" in the older version) turns them back on.
- The dialog says what going back does to History: versions before 6.1.0 don't keep one, and 6.1.0 to 6.8.x show it
  without adding to it, because a newer version made it. 6.9.0 has the same layout as 6.10.0 and keeps adding to it.
  Clips from that time are added from your project folders when you update again.

### Fixed
- History made by a newer Clip Radar is now checked before it's opened for writing, so nothing is set on it at all
  (before, its journal mode was set first).
- A release missing its installer, a download that's cut short or doesn't match GitHub's checksum, and no internet each
  say so in Settings › Updates, and nothing is installed.

## [6.9.0] - 16/12/2026

### Added
- **Streamers**, a new screen: every streamer Clip Radar has found moments of or posted, with their status, posts,
  median views, and how your posts of them do against your usual. Sort it by posts, status, against your usual or
  name, and find one by name.
- A page for each streamer, opened from Streamers, from a target's name in Home and from a post's streamer in
  Results. It shows what Clip Radar knows: their channels, games, moments found, kept and posted, your posts of them
  (made here or matched by caption), median views, takedowns, what Clip Radar learned from your picks, and the
  average views of their last 20 Twitch VODs (asked at most once a day). You fill in their status (not contacted,
  contacted, replied, approved, declined), notes, collaborators, who else clips them, and a dated log. The status is
  for your own records: it changes nothing about posting.
- **Forget** a streamer: deletes what you filled in. Tick "Also their history" to delete their moments, posts and
  views from Clip Radar's history too; reading your files again doesn't bring them back.
- Results › **Import a Studio report** takes several files at once: pick or drop TikTok's Overview, Content, Viewers
  and Followers zips together. Each file is read on its own, so a refused file doesn't stop the others, and the
  result lists what each one added. The same file twice is read once.

## [6.8.0] - 16/12/2026

### Added
- Results has a second YouTube button, **Find YT video links in YouTube Studio**. It reads Studio's long-form Videos
  list once, a page at a time, and links the videos you uploaded from Export VOD and Segments by title and length.
  Their views then show in Results. They're never linked to a moment. Hover each button to see which videos it
  looks for.
- **Import a Studio report** reads every TikTok Studio download, not only Overview: Viewers, Followers (followers a
  day, gender, where they are, when they're online) and Content. A zip can hold several files; each is recognised by
  its columns. The year comes from the day the zip was exported. Results shows the last 30 days: profile views,
  likes, comments, shares, viewers a day, the share of new viewers, followers gained, and your audience.
- A Content report's totals show on each post it lists, with the day you downloaded it. They never count
  as a milestone reading. TikTok's Content download lists only your top 15 posts, and Results says so. A LIVE report
  is refused by name.
- Segments: **Upload all to YouTube** uploads every exported segment of an edit in order, each in its own Studio
  tab, and shows where each one is: waiting, uploading, in YouTube Studio, or failed and why. A failed one doesn't
  stop the rest, and segments already in YouTube Studio are skipped.
- Export VOD: **Add chapters from Segments** puts your Segments edit's names and start times into the full VOD's
  YouTube description. You can edit them before you upload. YouTube's rules apply: the first chapter at 0:00, at least
  3, each at least 10 seconds long. When the edit doesn't meet them, the upload box says why and adds none.

### Changed
- Results' "Find links in YouTube Studio" is now **Find Shorts links in YouTube Studio**. It works as before.

### Fixed
- Reading Studio's Shorts list no longer marks a long video uploaded from Export VOD or Segments as gone from Studio.

## [6.7.2] - 16/12/2026

### Added
- Segments: each edit has an **Add the stream's date** switch. When it's on, each exported video's file name ends with
  the day the stream started, written like `12∕14∕2026`, not today's date. The date comes from when the stream went
  live, or else the VOD's own date. A name with a date you typed in keeps it as you typed it. You can also write
  `{date}` anywhere in a segment or edit name and it's filled in on export. Videos exported before this update are
  still found under their old names.
- Exports and Schedule warn you when a clip's moment is already posted on the account it would go to, with that
  post's date and views ("Posted on this account on 3 Dec, 41k views"). A post of the moment on another account or
  platform is a quieter note. A clip already posted itself is said plainly, without the warning colour. Nothing is
  blocked: Schedule's button reads "Schedule anyway". The check uses the history's links, including older posts
  matched to a moment in 6.7.0.

### Changed
- A scheduled post is held under Needs you, the way a risky clip is held, when its moment was posted on the same account
  after you scheduled it. It's only posted after you press Post now. A repeat you were already shown when you
  scheduled it goes out as planned.

## [6.7.1] - 16/12/2026

### Fixed
- The posting-schedule UI test (`tests/test_web_schedule.py`) no longer fails when it runs in the half hour before
  18:30. It used 18:30 as the posting time, so close to it the first post was already in its sign-in check. It now
  picks a time at least about six hours from the scheduler's clock. Only the test changed; Clip Radar behaves the same.

## [6.7.0] - 16/12/2026

### Added
- Clip Radar's history now links posts made before it kept a ledger. A caption that names a streamer (their hashtag, "#<name>clips", an @mention, or "<name> on Twitch") links the post to that streamer. A caption that repeats a kept clip's title, from the same streamer within 14 days of keeping it, links the post to that moment. So does a post whose length and cover match a rendered clip still on disk. Weaker or tied matches are stored as suggestions for History to show later. Every link records how sure it is and why, and a link you confirm or reject is never changed by a later run.
- The history records whether each post is a Short or an Export VOD or Segments upload, and whether each views reading was taken on time or as a late total. VOD and Segments uploads are recorded on their stream and are never matched to a clip.

### Fixed
- Changing a post's link in Results, or forgetting an account's posts, now updates the history as well.

## [6.6.6] - 16/12/2026

### Fixed
- Segments: exported videos no longer disappear from an edit when the screen has been open a while. The last export of
  each edit is kept with it, so its files and their YouTube buttons stay until you export again or the files are deleted,
  also after a restart. A finished export's result was let go of an hour after the export *started*, so a long export
  vanished soon after it finished. Segments exported before this update are found again in their folder.
- A date with a two-digit year in a segment's name (12/14/25) kept its slashes out of the file name and came out as
  121425; it's now 12∕14∕25, as four-digit years already were.
- Results: importing a Studio report no longer hides your other posts. It switched Results to the report's account,
  platform and last day, so after a TikTok report every YouTube post (and anything newer) was out of sight and looked
  deleted. Nothing was deleted; the filters now stay as you set them.

## [6.6.5] - 16/12/2026

### Fixed
- **Uploading several videos to YouTube no longer cancels the one before.** Each upload used to open YouTube Studio's
  upload page again in the same tab, which reloaded it while the last video was still being sent. A tab is now left
  alone until its video has had time to finish, and the next upload uses another tab.
- **Segments and Export VOD uploads stop less often at "YouTube did not confirm English".** When adding tags had
  already opened Show more, pressing it again closed the Video language list before it appeared. Show more is now
  pressed only while it's closed, and choosing English is tried three times.
- **A dropped connection to YouTube Studio is retried three times, not twice,** each in a new tab, before the upload is
  handed back to you. This only happens before the video is put in, so it can't make a second draft.

## [6.6.4] - 15/12/2026

### Added
- Import TikTok and YouTube Studio reports in Results. Reported daily views replace estimates for the matching account and date.

## [6.6.3] - 15/12/2026

### Added
- Plot posts published and estimated views together by calendar day. Results shows how many posts contributed to each day's estimate.

### Fixed
- Use recorded view changes across post ages and reuse counts from existing TikTok profile checks.

## [6.6.2] - 15/12/2026

### Added
- Search Your posts in Results by clip title, streamer, or platform.

### Fixed
- Export VOD uses Settings › YouTube to fill in the upload and publish when Press Post for me is enabled.
- Segments and Export VOD verify that YouTube Studio has selected English before continuing.

## [6.6.1] - 13/12/2026

### Changed
- Keep the PC responsive waits briefly for an available hardware encoder and limits CPU clip-render threads when a fullscreen app is in front. Exports shows when a clip fell back to CPU encoding.
- Use a compact queue summary for badges and the status bar.

### Fixed
- Wait for the first hardware capability check to finish before selecting an encoder for concurrent renders.

## [6.6.0] - 13/12/2026

### Added
- Gaming mode holds queued clip exports and caption prefetch while live recording and moment detection continue. Switch modes to resume the queue.
- Performance settings allow up to five simultaneous clip renders, downloads, and live streams.

## [6.5.1] - 13/12/2026

### Changed
- Match the Moments clip-length picker to the other sliders with one track for both handles.

## [6.5.0] - 13/12/2026

### Added
- Set a minimum and maximum clip length up to five minutes with a two-handle slider in Moments detection settings, including VODs, live streams and watched targets. Set both handles to the same value for a single length.

## [6.4.1] - 13/12/2026

### Fixed
- Use month/day/four-digit year for generated export dates, preserving readable slashes in Windows filenames.
- Reopen YouTube Studio when its connection drops before upload. Export VOD prevents repeated clicks while starting and reports when Studio fails to keep the title or description.
- Select English as the video language from Export VOD and Segments, even when adding tags already opened Show more.

## [6.4.0] - 13/12/2026

### Added
- Results tracks YouTube uploads from Export VOD and Segments, including links that still need to be supplied.
- Results compares early views from the first hour and shows a summary of measured views while comparisons are still sparse.

### Fixed
- Keep Windows awake during live capture. Retry a silent FFmpeg save failure once and verify the MP4 before cleaning up recording parts.
- Keep Home navigation and the status bar in view while content scrolls.
- Older view checks get a turn even during a busy posting period. Missed view checks can recover a current total without treating it as a seven-day reading.

## [6.3.0] - 13/12/2026

### Added
- Resume active Twitch and YouTube recordings and live clipping after reopening Clip Radar when the broadcast ID still matches. Saved recording parts are joined as one video when the session ends.
- Combine compatible files in Export VOD in the order selected, using stream copy.

## [6.2.5] - 13/12/2026

### Fixed
- Schedule all excludes clips already posted to TikTok or YouTube Shorts from its count and batch.

## [6.2.4] - 13/12/2026

### Fixed
- Upload to TikTok works again. Since 6.2.1, clearing the caption box crashed TikTok Studio's editor, the page fell back
  to its error screen (Upload and Retry), and every upload stopped at "Typing the caption". The box is cleared with keys
  again, and a caption box that goes missing now gives a clear message.
- TikTok gets 12 seconds again (4 since 6.2.1) to take the video before Clip Radar puts it in a second time.

## [6.2.3] - 12/12/2026

### Added
- Post selected exports to TikTok or YouTube Shorts in one batch.

## [6.2.2] - 12/12/2026

### Added
- Upload to YouTube selects English as the video language for clips and Shorts.

## [6.2.1] - 12/12/2026

### Fixed
- Exports keeps Posted and Remove visible beside the preview on 1080p displays. Long warnings and titles stay in their columns, and the list scrolls separately from the selected clip.
- YouTube waits for the active upload step and enabled buttons. It checks the title and description before publishing and looks for the video link while moving through the dialog.
- TikTok handles an editor that ignores Backspace and a delayed Post now confirmation. Both platforms recover from stalled tabs before attaching a file and guard against duplicate upload requests.
- Upload waits for the Press Post for me setting to finish saving.

## [6.2.0] - 12/12/2026

### Added
- Square blur cam only centers the selected facecams on a blurred copy of the cameras.

### Fixed
- Fit the desktop window and review controls to 1080p displays with Windows scaling.

## [6.1.1] - 12/11/2026

### Fixed
- **Games no longer stutter while live clipping titles a moment.** With a game in front, titles and Deep scan were
  moved to the processor, because the graphics card looked busy and the processor didn't. Whisper then ran on every
  core beside the game for about 25 seconds per title. Now they stay on the graphics card while a full-screen program
  is in front. Captions still need the processor, and Settings › Performance › CPU still wins.
- **Choosing the graphics card in Settings › Performance holds during a game.** Two titles that took longer than their
  sound because a game shared the card counted as the card failing, and turned it off for 10 minutes. A slow title
  while a game is in front no longer counts.

## [6.1.0] - 12/10/2026

### Added
- **A lasting history of your clips** (`ledger.db` in the data folder). Every moment Clip Radar finds, what you
  decided about it, the clips rendered from it, and your posts and their views are kept in one place. Deleting VODs or
  clips no longer loses a video's review: Clip Radar reads the folder into the history before deleting anything. There
  is no screen for it yet; History comes in a later update.
- The first start after updating reads what's already on disk into the history, in the background and at low
  priority. Your project folders, Exports list and views are read, never changed.
- A video file on your PC is recognised by its size and length, so moving or renaming it keeps its moments.
- A live moment is linked to the same moment in the saved stream, and in the broadcast's Twitch VOD when both know
  when the stream started.
- `GET /api/ledger`: the history's state and how far its first import has got.

### Changed
- A downloaded VOD's `meta.json` keeps when the stream started (`started_at`), and a live session's keeps when its
  recording began. Older Twitch VODs get it from Twitch once each, at most one request every 2 seconds.
- The history file is checked at every start and backed up (three copies). A damaged one is set aside, the newest good
  backup is put back, and whatever is still on disk is read in again.

### Notes
- If the history can't be opened, or is turned off with `CLIPRADAR_LEDGER=0`, finding, reviewing, rendering and
  posting work exactly as before. A problem with it is logged (`Outcome ledger result=failed`) and never stops what you
  were doing.

## [6.0.0] - 12/10/2026

### Removed
- **Campaigns are gone.** Settings › Campaigns, the campaign notice and Submit panel in Exports, a campaign's own
  watermark, post text, hashtags and length rules, and sending clips to a campaign's Discord.
- **Hands-free clipping is gone.** Live clipping and Targets have no Mode any more: every moment waits for you in
  Moments and you keep the ones you want. The Hands-free switch on a live session, Settings › Posting schedule ›
  Schedule hands-free clips, Content check's hands-free hold and Storage's "a hands-free clip's file when you skip
  it" are gone too.
- **What happens to what you have:**
  - `campaigns.json` stays in your data folder. Clip Radar doesn't read it.
  - A target saved as hands-free opens as review, with all its other settings.
  - Posts and clips from a campaign keep their campaign details. Clips from before still say what Clip Radar did with
    them on its own.
  - Hands-free posts already on the schedule still post, and are still checked again before they go.
  - Importing a shared campaign file now says it isn't a watermark file. Watermark files and images import as before.
- **Kept:** live clipping with review, Targets, Keep watching, scheduled posting, Export when saved, go-live alerts on
  Discord, the content check, and the ready sound.

### Changed
- **Uninstalling asks whether to keep your history**: your views, what Clip Radar learned and your settings.
  Keep is the default, and a silent uninstall keeps it, so installing again picks up where you left off. It used to
  delete them without asking.

### Fixed
- **A file that can't be read doesn't wipe your views or what Clip Radar learned.** `performance.json` and
  `learning.json` each keep a backup copy. If one can't be read, Clip Radar loads the backup, keeps the unreadable
  file next to it, and says so in Settings › About › Error log. Before, the next save wrote an empty file over it.
- **YouTube views stop marking posts as deleted when YouTube is only busy.** Many quick reads in a row get "This
  content isn't available, try again later", which was read as the video being gone. It's now a limit that's tried
  again later. What the site said is kept with each failed reading.
- **Each post keeps its video's length**, read along with its views. A clip that had no length gets it.
- The same moment has the same key when you keep or skip it and when it renders, so what Clip Radar learns from
  each matches up.
- The build checks that the packaged app's SQLite has full-text search (FTS5), which the next versions use.

## [5.46.0] - 12/10/2026

### Added
- **Replay a saved video as if it were live.** Home › Live stream › Replay a saved video reads a video file, or a past
  broadcast you've opened before, through live clipping at 1×, 2×, 4× or 8×, with the same settings. Its saved chat is
  read along with it. You see what live clipping would have clipped without waiting for a stream.
- **A notification when an export ends.** Settings › Export format › Tell me when exports end. By default Export VOD
  and Segments say when they're ready, and any export says when it fails. You can also pick every clip, only
  failures, or never.
- **Tick several rows at once.** In Exports you can render the failed ones again or take them off the list. In
  Results you can stop tracking them.
- **Settings backup.** Settings › Backup saves every setting to one file, including what Clip Radar learned if you
  want, and restores it on this PC or another. Sign-ins, this PC's folders and your clips are never in it. Your
  settings are saved before a restore, so you can undo it.

## [5.45.0] - 12/10/2026

### Added
- **Clear recorded and exported VODs.** Settings › Storage lists VODs › Recorded streams and VODs › Exported VODs, with
  how much each takes, and deletes them after asking. Delete VODs never reached those two folders.
- **Captions on segment exports.** Segments can add a subtitle file next to each video, or draw the captions on the
  picture. None is still the default, and YouTube still makes its own.
- **Remove from Recent.** A × on each row of Home's Recent list takes it off. Nothing is deleted, and it comes back
  when you open it again.
- **Lowering the lowest score brings moments back.** Lower it while a stream is live, and the moments passed on for a
  score under the old one that clear the new one are clipped now. The log says how many, and how many stay passed on.
- Suggest segments lists the names it learned from your segments, not only how many.
- The log says when comments were read but none mentions a time in the video.

### Fixed
- **Export time estimates.** A 720p export said 18 s and took 1:11: it went by the only render this PC had timed, a
  tiny one, so speeds are now kept for each size and scaled by the pixels. A copy said 2 min and took 4 s: copying goes
  as fast as the drive reads, so it's timed by the file's size. Loading the song eraser model is counted (an exact
  preview said 13 s and took 26 s), and so is its speed on real exports on the graphics card.
- **Song recognition's time left comes down.** The quick first round and the slow one with the music pulled out moved
  the bar alike, so the time left grew from 2 min to 9 while it took 11:41. The bar now moves with the time each round
  takes, and never goes back.
- **Topic listening's time counts starting Whisper.** It said "under a minute" for 2:43. Anything from 45 s on now
  says "about 1 min".
- **The live header says when a moment is in the list**, about 11 s after it happens, and when its video is made, apart.
  It said "Ready about 77 s after", which was the video.
- **"Moment forming" doesn't stay up** once that moment is in the list.
- **Titling doesn't hold up other jobs.** A new stream type re-titled every clip, even ones whose cut didn't move, and
  the flagged-words check waited behind all of them. Now only a clip whose cut moved is heard again, titles let a waiting
  job go first, and a wait names the other video.
- **Cuts in Segments cut what you chose.** A copied stretch after a cut started up to a second late. Further than a
  quarter second from a keyframe, that segment is made exactly. A cut can also be chosen backwards.
- **Show in folder selects the file**, in Exports, Export VOD and Segments.
- **Exports rows show their thumbnail** after the recorded VOD is deleted: a frame of the clip itself.
- **A cut-off file is said.** Suggest segments on a file that says 30:00 but stops at 25:42 says so, and its parts end there.
- Segments says the picture is made again when your YouTube watermark goes on it, not "copied as it is".
- Segments follows the video's own seek bar while paused.
- A stopped live session doesn't show a red "Chat not connected".
- A flagged word in circled or bold letters (ⓕⓤⓒⓚ) is masked like the rest.
- Home's Stream type explains it's for the next stream, and Your usual from explains that Better than N% changes with it.

## [5.44.0] - 12/10/2026

### Fixed
- **Suggest segments splits IRL streams where the picture changes.** A cut needed a picture change of a size that
  a game against a desktop makes. One camera carried from the kitchen to the street to a basketball court never
  made one, so a part ran 2 hours. Now a clear change for that stream cuts. Checked against two real streams, by
  hand frame by frame, it finds 17 of the 30 changes, where it found 12, with fewer parts that shouldn't be there.
- **A game isn't cut at its lobbies.** Inside one game's Twitch category, a pause or a change of topic doesn't start
  a new part: Fortnite came out as four parts, cut at each lobby, and now it's one.
- **One part at a change of category.** A new category could cut twice, two minutes apart.
- **Parts start on time.** A part found by the picture or a new category started 20 to 55 seconds late. It moves
  back to where the picture actually changed.
- **Part names don't make up a game.** "plays GTA" on a stream with no game, "plays Fortnite" on an hour of cooking
  and "plays Roblox" on reading chat. Saying a game's name now needs that game's own words around it ("storm",
  "victory royale"). A name learned from your segments that names a game only goes on a part whose words or Twitch
  category say that game.
- **Part names don't use filler or flagged words.** No more "talks about they're", "i'll never" or "you're and
  he's". A word the content check flags, a slur or swearing, is never in a part's name.
- **"ace" in chat isn't hype when Ace is someone.** In a stream where chat says "respect ace" and "@ace", a lone
  "ACE" is a greeting. "ACE ACE ACE" counts as an ace now.
- **Gaming takes down more gunfire.** It started at a level a real Fortnite stream's gunfire is mostly under.
- A break whose music stops and starts (a BRB screen) is one part, not one for each gap.

## [5.43.0] - 12/10/2026

### Fixed
- **Only one Clip Radar runs at a time.** Opening it again while it's running brings the open window to the front.
  Two copies used to watch the same targets, so a streamer was recorded twice, a saved stream was exported twice,
  and each copy wrote its settings over the other's.
- **A target's settings reach its stream while it's live.** Changing a live target's lowest score, how often it clips,
  stream type, clip length, hands-free or Export when saved now changes the recording that's running, not only their
  next stream. Save the whole stream and Recognise songs can't start part way through, so the target's row says they
  start with the next stream.
- **Websites are checked by their name.** A link in a title, caption or on screen ("onlyfans.com/bob", "roobet.com",
  "stake.us") was read as one long word and never flagged. Now its words are checked like any others. Fansly is
  flagged as sexual, and stake.com as gambling.
- **Export VOD's YouTube box starts with Settings › YouTube's title and description**, and Open YouTube Studio
  copies them to paste there, as Segments and Exports already did.
- **Live moments aren't listed under your lowest score.** A session on "Score 50+" showed moments at 44 and 46. A
  moment was saved with a score that left out what Clip Radar learned from your clips, and each new moment scored the
  earlier ones again lower. A moment kept for passing your lowest score now stays at or above it. One you clip
  yourself keeps whatever it scores.
- **Merging two segments with different volumes says which volume it kept.** It's the first one's. The second
  one's used to be dropped without a word.

## [5.42.0] - 12/10/2026

### Changed
- **Moments: a stopped stream shows what it found.** Score, How many clips, Hands-free, Clip last 30s and the chat and
  delay notes only show while a stream is live. The header of a stream that has ended is two lines instead of four.
  The saved stream is named by its file, with the whole path on hover.
- **Moments: one flag, one Mute it.** A clip with one flagged word no longer shows Mute it and Bleep it twice. The
  clip-wide buttons show for two or more and say how many ("Mute all 3").
- **Moments: the key list is behind a "?"** under the clip, instead of a line of small print.
- **Long Settings notes are shorter.** Titles from what chat said, Views, If it can't post, Clean up, Learn from my
  picks, Twitch and Campaigns show their first sentence; the rest is behind a "?". Notes that warn you about something
  stay in full.
- **Export VOD and Segments: names take two lines** before they're cut, so a VOD keeps its date and time. Segments'
  list of edits is no longer underlined.
- **Merge ↓ is quiet until you point at its row** in Suggest segments and Segments (with a mouse; on touch it stays).
- A main button that can't be pressed yet ("Send 0 parts to Segments") looks like a plain button, not a dimmed green one.

### Fixed
- **Moments said "Live" for streams that had stopped.** The list of open streams says Stopped (or Stream ended) for
  those, and "so far" only for one still going.

## [5.40.0] - 12/9/2026

### Added
- **Results says when view checks are paused.** If TikTok or YouTube turns away too many checks, Results shows it at
  the top: which site, and until when ("TikTok turned away too many view checks, so its numbers are paused until
  6:43 PM"). It was only in Settings › Views before.

### Fixed
- **Results posts stop sitting with no views for a day.** One refusal from TikTok used to slow down only that post:
  the next post was asked about a minute later, refused too, and three minutes in every TikTok check stopped for 24
  hours. Now the whole site waits 10 minutes after a refusal, then 30. A pause is 2 hours the first time, then 6, and
  a day only after that. TikTok gets 30 checks an hour instead of 60, since its posts are read many at a time from the
  profile. A day-long pause from before this version is cut to 2 hours.
- **YouTube videos get their comments again.** With your browser's cookies, yt-dlp couldn't work out the video's
  formats and the comment read failed. Every YouTube video since had no comments. Comments are what point at a
  video's moments when there's no chat.
- **Calm vlogs get their clips.** A video without chat dropped every moment scored under 50, so a levelled, edited vlog
  lost most of what stood out in it (a 23-minute Disneyland vlog got 3 clips of 10). Moments close to the video's
  own best are kept now. A video with a couple of strong moments still isn't padded out with weak ones.
- A censored preview no longer stops with "Couldn't transcribe the clip to censor it ('id')".

## [5.39.0] - 12/9/2026

### Added
- **Moments shows when a forming moment will be ready.** Each forming moment counts down ("in the list in 12 s"),
  going by how long the last few moments took to get through. The live header also shows how far behind the stream
  clipping is.

### Fixed
- **Small streams get their clips back.** Since 5.29.0 a stream with a quiet chat (a few messages a minute) put its
  moments in a better order, but also scored every one of them about 20 points lower. Its clips came out at 30 to 45
  and your lowest score threw most of them away. The order stays and the scores are back where they were: on real
  small-stream VODs the middle clip now scores about 50 to 56 (it was 32 to 41). Busy streams aren't affected.
- **VOD downloads are much faster on a hard drive.** When the project folder is on a hard drive and there's room on
  an SSD, a VOD downloads and joins on the SSD and is copied to the hard drive once. Putting a 20 GB VOD together had
  been taking 7 to 30 minutes.
- **Screen text flags are fewer and real.** Text read off the screen no longer flags chat-overlay swearing (only
  serious words in chat do), captions or anything the streamer said aloud (that's already checked as speech, where it
  can be muted), or dates and times taken for phone numbers. Swearing is never a screen flag.
- **Results stops leaving TikTok posts at "waiting".** Posts found in TikTok Studio before their account was known
  were read one at a time, a few an hour, and missed their 1 hour and 1 day readings. They're now read together from
  the profile, in one request.
- **Results knows when a YouTube Short was deleted.** A deleted Short came back from yt-dlp as an empty page, which
  Results kept reading again as an unexplained failure. Now it says it's gone, after the usual double check.

## [5.38.0] - 12/9/2026

### Added
- **Joining a VOD shows how far it's got.** Home › Running now said "Putting the video together · 0%" for minutes on a
  20 GB Twitch VOD. It now says how much of the joined copy is written and the time left ("7.4 of 19.8 GB · about
  3:00 left"), and when a VOD is opened again the bar moves with it.
- A VOD opened again from Recent shows its title in Running now while it's opened, not its link.

### Changed
- **Targets are quiet while nobody's live.** A target waiting for its streamer says "Offline" (the card already says
  each starts on its own), its row is dim, and Settings and Remove are plain words until pointed at. Targets are
  rows with a line between them, not a box each, so a live one stands out.
- **Recent gives the name the room.** Source is one word (Twitch, YouTube, X, Kick, Link or File), with the full link
  or path on hover; names were cut off after 18 letters.
- **New project keeps Find clips in sight.** The long notes under Deep scan, Save the whole stream and Recognise
  songs while recording are behind a ? now, with a short line left under each.
- **Settings › Export format.** The file-name parts ({title}, {streamer}, ...) are small code chips instead of buttons.
  The settings list has tighter rows, so it fits a normal window, and a thin, quiet scrollbar on a short one.

### Fixed
- The checkboxes in Settings › Export format › Sound (and Home's Advanced options) sat above their own words. They're
  box-then-words again, like every other checkbox.

## [5.37.1] - 12/6/2026

### Fixed
- **TikTok upload failures caused by an extra timed-text/data stream in joined Twitch VODs.** The fragmented-VOD
  join previously used FFmpeg's `-map 0`, which explicitly copied every stream; `-dn` did not remove a data
  stream that had already been explicitly mapped. The join now carries only the primary video and audio streams,
  excluding subtitle and data tracks while preserving the original picture and sound without re-encoding.


## [5.37.0] - 12/5/2026

### Added
- **Each content check flag says what TikTok and YouTube would do with it**, under the flag in Review: "TikTok: kept
  off For You", "TikTok: likely taken down", "YouTube: age-restricted", "YouTube: limited ads" or "YouTube: no ads",
  with why when it's where the flag is ("swearing in the title"). It comes from TikTok's Community Guidelines (25 Aug
  2026) and YouTube's advertiser-friendly guidelines and Community Guidelines (policy updates to Nov 2026). Point at
  it for what it's based on. A flag neither set of rules names (swearing said in a clip, gamer trash talk, your own
  words) shows nothing there. Clips checked before this show it after their next check.
- YouTube's rules on swearing: said in a clip it's fine for ads; **stronger swearing ("f\*ck") in a title or post
  caption means no ads, so it now counts as Medium** (milder swearing there, limited ads, stays Mild); and swearing
  all through a clip (5 or more, about one every 10 seconds) says limited ads.
- Talking about your own feelings ("kill myself", "suicide") says held back, not taken down, unlike telling someone
  else to hurt themselves.
- New words: social and sweepstakes casinos, crypto casinos, skin betting and case battles, and skin gambling sites
  by name (YouTube age-restricts these since Nov 2025); "guaranteed returns" and "guaranteed profit" as scams
  (YouTube may remove content promising guaranteed returns).

### Changed
- Settings › Content check: the hover on Swearing and Gambling says what YouTube does with them too. Review's content
  check says it's not TikTok's or YouTube's decision.
- The new words change the check's rules, so flags you dismissed come back once to be looked at again.

## [5.36.1] - 12/5/2026

### Added
- **`scripts/readme_shots.py --scores-only`** prints each clip's score and the colour it gets in Review (green,
  yellow, grey or red), best first, with a count per colour and how long finding them took, and takes no pictures:
  a quick way to try a stretch of a VOD or a `--count` before a retake. Every run prints this report, and the
  analysis log, before its pictures.
- When a red score sits below the visible list in Moments, `readme_shots.py` also takes `review-scores.png`: the
  first red clip picked and scrolled into view, so the yellow, grey and red ones above it show together.
- TikTok Studio and YouTube Studio page fingerprints from the test PC, 2 Dec 2026 (taken with 5.14.0's selectors);
  every part an upload relies on is still found.

### Fixed
- `readme_shots.py` stops with the reason when the analysis fails, rather than a KeyError on its missing result.
- The Studio sign-in browser profile a source checkout keeps in `src/studio-browser/` is ignored by git.

## [5.36.0] - 12/4/2026

### Added
- **Views today on Results.** A tile beside Total views with the views all your posts got since midnight, whenever
  they went up, and yesterday's under it. It's worked out from the view readings Clip Radar already takes (about 1
  hour, 1 day, 3 days and 7 days after a post), with the views between two readings spread evenly over the time
  between them, so it's close rather than exact and can still grow when a later reading comes in. Point at it for
  the full explanation. Nothing new is read from TikTok or YouTube for it.

- **Then and now in the README.** The first screenshot of the app, VodClipper 2.0.0 on its first day, next to the
  same screen today, with what changed between them.

### Changed
- **Views a day is now Views a day on average**, so it isn't mixed up with Views today.
- **New README screenshots** of the current app on a real CORE stream (jasontheween's Friendsgiving), with green and
  yellow scores and content flags showing. `scripts/readme_shots.py` takes `--streamer` (the name a user types under
  Title B, when there's no chat file to name it) and `--count` (how many clips to ask for).

### Fixed
- **Home's Live stream card:** How many clips' Lots button ran into the Stream type box beside it. It has its own row
  now, and a choice of buttons in a narrow form column wraps rather than spill over.

## [5.35.0] - 12/4/2026

### Added
- **Exports and Schedule show where each clip came from.** A thin strip under the clip's source, with a tick at its
  place in the video and quarter marks for scale (point at it for the time, "At 30:00 of 2:00:00"). It's on clips
  from a finished video, kept from now on: a stream still being recorded has no length yet, so its clips get no strip
  rather than a guess.
- **Empty screens say what to do next.** Moments with no video, Exports with nothing yet and Segments with no edits
  each say what the screen is for, with a button to the screen where it starts.

### Changed
- **More room for the video.** The bar across the top is gone: it held only the name and Quit. The name now heads
  the menu and Quit sits at its foot, so every screen is about 37 px taller.
- **Home has one place to start.** The video card is wider and Live stream sits beside it. The lines under **The
  video is**, **Mode** and the live card's intro are behind a "?" now, with the same words.
- **Results leads with Total views.** It's the one big number at the top, with Views a day beside it; your usual and
  the counts follow.
- **Export VOD's panels say it in one line.** Songs and music and Suggest segments each have a one-line summary, with
  the full explanation behind a "?".
- **A session that ended isn't an error.** Moments says "This session has ended", with a button to open it again from
  Recent, instead of a red box.
- **Lighter progress bars.** They look the same, but stretch instead of changing width, so the page isn't laid out
  again on every step while clips render. Results' covers load as they scroll into view.

### Fixed
- A test of Suggest segments that failed now and then: the made-up stream it learns from had TikTok colours picked at random each run. It's the same every time now.

## [5.34.0] - 12/4/2026

### Fixed
- **Twitch VODs are quick to open and clip again.** Twitch now sends its VODs in MP4 pieces, and they were left as
  one file of about 200,000 small pieces. Every step that opened it read the whole file first: on a 7-hour, 20 GB
  VOD on a hard drive that was 2 minutes each time, so **Finding the best moments** stopped with "ffprobe timed out",
  Moments showed no thumbnails (10 minutes making them, none made) and a black preview, the deep scan said "Nothing
  has moved for 5 minutes", and clips were slow to cut. A new download is now joined into one ordinary video (a few
  minutes, once), and a VOD you downloaded before is joined the next time you open it. The moments already found
  and the deep scan's words are kept, so nothing is worked out again.
- **A download isn't stopped while it's being joined.** Joining Twitch's pieces adds each one to the video and
  deletes it, so the files never got bigger, and on a slower drive Clip Radar said "The VOD download made no
  progress for 3 minutes" and stopped a join that was working. Pieces being added or deleted now count as progress.
- **Leftover pieces are cleared.** A download that was stopped and then finished left its pieces next to the video
  (433 of them, 4 GB, on one VOD). They're removed when the finished video is opened.

### Changed
- **Green points at what to do.** Ready and Posted in Exports and Schedule are plain text, so the green on a screen
  is its main button and the screen you're on in the menu.
- **What's waiting on you stands out.** In Exports' Posted column, **In Studio, press Post** and **In Studio, press
  Publish** are now yellow, so a clip that still needs you is easy to spot among the posted ones.
- **Bigger thumbnails** in Exports and Schedule, and the clip's name leads each row (a little bigger and bolder, with
  the length and details dimmer). Thumbnails load as they scroll into view, so a long list opens no slower.
- **Calmer platform names.** TikTok and YouTube are a dim word instead of a box; the red outline on every YouTube tag
  looked like an error.

## [5.33.0] - 12/4/2026

### Added
- **Targets can suggest segments on their own.** Under a target's **Export the stream when it's saved**, a new
  **Then suggest segments** box splits the stream into its parts (a game, a react, just chatting) once it's exported,
  so they're waiting on Export VOD to tick and send to Segments. It's on Home › Live stream too.
- **It never slows your clips down.** While it listens to the stream, it stops before each 2 minutes of it whenever a
  clip is rendering or waiting to, and says "clips go first". If Clip Radar closes part way, the stream isn't exported a
  second time next time: only the segments are left to suggest.
- **Upload to YouTube presses Publish anyway.** With **Press Post for me** on, pressing Publish while YouTube is still
  checking the video brought up "We're still checking your content", and the upload stopped there ("YouTube didn't say
  it's out"). Clip Radar now presses **Publish anyway** and waits for it to go out (on a scheduled upload too).

### Changed
- **Find segments is now called Suggest segments** (and Find again is Suggest again), since it suggests parts for you
  to pick from.
- **Suggest segments is quicker.** The picture is read while the stream is listened to, instead of first: the 1 to 2
  minutes of "Looking at the picture" on a 6-hour VOD are gone. Working out where each part starts is about a third
  quicker too (3.4 s instead of 4.9 s on a 6-hour test stream), with the very same parts.
- **Recorded streams and exported VODs are in folders of their own.** The whole-streams folder is now **VODs**, with
  **Recorded streams** inside it (a live stream saved whole) and **Exported VODs** (what Export VOD made), so you can
  tell them apart. Streams saved before stay where they were, so their songs and segments are still found.
- **Exports shows TikTok and YouTube side by side.** The selected clip's panel is now in columns: the one preview, then
  a TikTok column (Upload to TikTok and the caption) and a YouTube column (Upload to YouTube, the title and description),
  where YouTube was down below the TikTok caption. On a narrower window the panel goes under the list, and on a very
  narrow one the columns go one under another.

## [5.32.0] - 12/4/2026

### Added
- **Total views on Results, for 1 wk, 2 wks, 3 wks, 1 month or all time.** A **Views from** row picks which posts
  count, and the **Total views** box adds up the views they have now (TikTok and YouTube Shorts shown apart). It's
  worked out on your PC, so switching is instant, and your pick is kept for next time.
- **Views a day on Results.** Next to it, **Views a day** is that total over the days picked: on average, how many
  views a day your posts bring in. If you started posting more recently than the time picked, it counts from your
  first post, so it isn't made to look lower than it is.

### Fixed
- **Find segments no longer sits at "Looking at the picture" for hours.** When FFmpeg stopped giving frames part way
  (a damaged file, a network drive gone), the read waited for half the video's length (3 hours on a 6-hour VOD) and
  then tried decoding every frame, which sat there again. It now gives up after 2 minutes without a frame, says where
  the picture stopped, and splits the rest by what's said, pauses and game changes.
- **A picture read that got stuck isn't kept as the whole video.** It was saved and reused, so everything after where
  it stopped looked like one frozen frame and was never split, on every Find again. It's now read again next time.
- **Find segments and a Deep scan at the same time no longer hear everything twice.** Each waited for the other's
  5 minutes of the stream, then heard those same 5 minutes again: twice the work, twice as long. A stretch the other
  one heard while it waited is now skipped, and doesn't count toward this PC's listening speed.
- **Find segments finishes listening in the quickest Whisper size.** It used whichever size had heard half the video,
  so captions heard in a big, slow size had it hear the rest in that size too (on the processor, about as long as the
  stream itself). It now picks the size that gets the whole video heard soonest, counting what each has heard.
- **Whisper failing part way no longer ends Find segments with an error.** (Out of memory, a model that won't load.)
  It says so and splits with what's been heard, the picture, pauses and game changes.
- **The bar no longer jumps back to the start** while Find segments reads a video whose keyframes aren't marked.
- Find segments works out where each part starts a little quicker on a long VOD (the same parts as before).

## [5.31.0] - 12/4/2026

### Added
- **Results counts your posts each day.** A **Posted today** box shows how many posts went up today (and how many
  yesterday), and the list of your posts has a heading over each day with how many went up that day ("Today · 3
  posts"). A clip posted on TikTok and on YouTube counts as 2; posts still waiting for their link count too.
- **Mute or Bleep a flagged word right from its caption line.** Review and edit takes you to the Captions tab, where
  the line with the flagged word was only outlined; it now has **Mute** and **Bleep** next to it, and once done,
  "Muted · Undo" to put the sound back.

### Changed
- **Segment exports go in a folder for each stream or VOD.** Settings › Storage › Segment exports now has a folder
  named after each stream; a single segment and a joined video go straight in it, and "a video for each segment"
  goes in a folder named after the edit, inside it. Exports made before stay where they are.
- **Auto size keeps a long title off the picture.** A very long title only shrank so far and could still run to 4 or
  5 lines over the video. Auto size now works out how the words will really wrap and keeps shrinking (to 40% of
  Text › Size at most) until the title is on 3 lines and a caption on 2. Short titles and captions are the same
  size as before, and the preview still matches the video.

### Fixed
- **A swear word that was flagged always has Mute and Bleep.** A clip whose video looked silent when it was first
  read (a live recording still being written can) got flags with no Mute or Bleep at all. A word that was heard
  was said, so they're always offered now. And a flag you chose to **Leave as is** (or dismissed) still offers
  Mute and Bleep, so you can change your mind without undoing first.

## [5.30.1] - 12/4/2026

### Fixed
- **Moments: the clip list no longer spills under the whole-stream bar.** With a clip open on a wide window, a long
  list of clips ran out of its column, behind the bar of the whole stream at the bottom, and its last rows peeked out
  under that bar. The list now ends above the bar, and its clips scroll inside it.
- **The time you hover on the whole-stream bar isn't cut in half at the ends.** Near the start or the end of the
  bar, the little time label was half off the screen; it now stays inside, next to the pointer.

## [5.30.0] - 12/4/2026

### Changed
- **Dates in file names keep their slashes: 10∕11∕26.** Exported clips (the {date} in Settings › Export format ›
  File name), live recording folders and saved full streams ("name stream 11∕21∕2026 8-05 PM.mp4") now show the
  date with slashes instead of dashes. Windows won't allow a real "/" in a name (it means "a folder"), so it's a
  look-alike slash (∕) that Windows does allow. The time still uses "-", as ":" isn't allowed either.
- **Every score list is the same: Any, then 50 to 90 in fives.** Lowest score on Home › Live and on a followed
  channel, the score list at the top of a live stream in Moments, and Moments' "Skip scored under" all offer the
  same choices from one shared list, with an explanation on hover. A score saved before (like 40) moves to the
  nearest choice (50), and what the list shows is what's used.

### Fixed
- **Deep scan shows the time left from the start.** It only appeared once it had heard its first 5 minutes; while
  it waited for the clips' titles, got Whisper ready (which can mean a download) or waited for another job's
  Whisper, there was no time at all. It now shows one from the moment it starts, from how fast this PC went before.

## [5.29.1] - 12/4/2026

### Fixed
- **Clearing Exports put your clips back in Moments.** Moments took "not in Exports" to mean "not kept", so Clear queue
  (or Remove) sent every clip you'd already been through back to To review. A kept clip now stays kept; if its render
  was taken off Exports, its button says **Render again** (with an explanation on hover), and Skip says Move back to
  review.
- **A VOD download stuck at 51%.** 51% is where a Twitch download's pieces are all in and they're joined into one
  video. Three things could hold it there for good:
  - the stall check counted any line yt-dlp printed as progress, so a piece retried over and over (the same numbers
    printed again and again) was never called stuck. Only new bytes, on screen or on disk, count now;
  - a download the stall check stopped could still be waited on for good if anything it started kept its output open.
    Its output is now read on the side: once it has stopped, Clip Radar stops listening within 5 seconds;
  - a stalled download now tries once more by itself, carrying on from the pieces it has, before saying it failed.
  The sound-only copy downloaded alongside is no longer waited for without end either (a minute at most).
- **Cancel still didn't always stop.** A step that never looks at Cancel left "Cancelling — finishing the current
  step" on screen for good. Now a job (or a render in Exports) that's still going 20 seconds after Cancel ends as
  cancelled anyway; whatever that step finishes later is thrown away. Opening the same video again right after Cancel
  or Pause also works now: it used to hand back the job being cancelled, so it seemed to do nothing. (Cancel is now
  also seen while a download prints nothing at all.)
- **Home › Running now filled up with things that weren't running.** It shows only what's going on now (videos being
  opened, streams being recorded). Ready, failed, paused and cancelled ones, and streams that ended, are folded under
  **Finished and stopped (n)**, with **Clear all**. Hide on a ready video takes it off Home only: it stays open in
  Review. A finished one leaves the list half an hour after it ended (it was after it started, so a long download
  dropped out the moment it finished).
- **Results kept asking for links.**
  - It opened on "paste the link" whenever any link was needed. It opens on your newest post now; the notice at the
    top still says how many are needed, with Show.
  - A post Find links in Studio had read on its own (before its clip was matched) counted as taken, so that clip
    could never be matched to it and was asked about for good. Those posts are free to be matched now, and take the
    clip's details when they are.
  - A clip is linked without asking when its best match is good (half its caption) and well ahead of the rest, and no
    other clip waiting has the same post as its best. The clip's own title counts as well as the caption sent, for a
    caption rewritten in Studio.
  - A clip opened in Studio once and posted days later is matched from the last time it was sent, not the first.
  - A clip only opened in Studio (never uploaded by Clip Radar), 3 or more days ago, with nothing like it anywhere on
    the account when Find links in Studio reads it, wasn't posted: Results stops asking. Sent to Studio again, it's
    asked about again.

### Also found and fixed
- **Screens that never updated on a slow PC.** A screen asked again every second or two, and an answer slower than
  that was always overtaken by the next question and thrown away (Results on a big account), while the questions
  piled up. A new one now waits for the last answer.
- **A failed GET sent no answer at all**, so the screen just said it lost the connection and the log said nothing.
  It answers with the error, like everything else, and writes it to the log.
- **Saving could fail half way**: a value JSON can't hold, or a clip changed by a render while the list was saved,
  stopped the save (and could stop a Studio read with it) and left a `.tmp` file behind. Saves are made in full
  first, and read again if something changed them meanwhile.
- **A long download that had just finished vanished** from Running now and Review's list of open videos as soon as
  anything else started: finished jobs were forgotten an hour after they started. It's an hour after they end now.
- **Results › Change link** showed another post in the panel for a moment, until the list was read again; a quick
  Stop tracking then stopped that one. The list is read first now.
- Lists of jobs, live streams and open videos that other parts change at the same time are copied before they're
  gone through (a rare "changed size during iteration" error on Home).

### Tests
- `tests/test_download.py`: stuck at 51% printing the same numbers, with a child holding the output open, is stopped
  as stalled with everything it started; a stall is tried once more by itself and finishes; Cancel is seen while the
  tool prints nothing.
- `tests/test_cancel.py`: a step that never stops ends as cancelled anyway, its late result thrown away; a render
  whose step never stops leaves Exports after Cancel.
- `tests/test_results_links.py`: a post read on its own is matched later and takes the clip's details; a clear best
  match is taken, a close one or one two clips share isn't; a clip only opened in Studio days ago with nothing like it
  stops being asked about (and is asked again when sent again); sent once and posted days later is found.
- `tests/test_running_now.py` (new, in CI): Running now's finished-at time, a finished job kept an hour after it ended, Hide keeping a ready video in Review, Clear all,
  a failed GET answering with its error, and opening a video again right after Cancel.
- Web: Moments keeping a clip taken off Exports, with Render again; Running now apart from Finished and stopped, with
  Clear all; Results not opening on a needed link; a slow poll's answer shown.

## [5.29.0] - 12/4/2026

### Changed
- **Live moments are cut sooner.** While a moment is happening (forming, waiting for its reaction to end, or a "clip
  that"), the recording is looked at every 4 seconds instead of every 10, so a moment is cut as soon as its reaction
  is over: about 3 s sooner on average, up to 6 s. The rest of the time it stays every 10 s. On the made-up stream in
  the tests, moments came 16 s after they happened instead of 20 (median), with the same moments, starts and ends, and
  only about a fifth more looks; one look takes 17 ms on an hour of stream and 94 ms on six.
- **Small streams.** A chat of only a few messages a minute counts for less: at 4 a minute or fewer, half of what
  Rank by says, all of it from 20 a minute (most streams with a few hundred watching are well over, and score as
  before). The streamer's own sound gets the rest, and laughter and screams count up to a quarter more. One regular
  typing three times no longer outranks the streamer laughing. Chat speeding up and emote waves count by the same
  share.
- **A slow chat isn't taken for one that dropped.** Live, a chat that went silent for 2 minutes was treated as gone
  (and moments were scored without it until the next message). Now it's 6 of that chat's usual gaps between messages,
  2 minutes at least: a message every 50 s can be quiet for 5 minutes.
- **IRL / Just Chatting: the place isn't a reaction.** Loudness that stays up for 20 s or more with nobody laughing,
  screaming or cheering in it (walking down a busy street, into a club, the wind) counts for less, shown as its own
  part of the score ("ambient"). A short shout, and laughing in the street, count as before. The stream type's hover
  text says so. (The ranking baseline of 2026-11-18 found IRL the weakest kind of stream: plenty of loud stretches
  nobody clipped.)
- **Videos without chat** (a YouTube upload, a file): laughter, screams and cheering count a quarter more, since
  nothing else tells a reaction from a loud bit.
- **A quiet second doesn't pull down a reaction.** Where chat (or the sound detector) clearly reacted, a stream quieter
  than usual no longer takes points off; elsewhere quiet still counts as quiet. The ranking baseline's worst miss was
  chat's biggest reaction over a quiet stream.
- Rank by (Home and Review) explains on hover how a small chat counts; Settings › Clip ranking lists the new rules.

### Tests
- `tests/test_moment_finding.py`: pieces of 4 s while a moment happens, 10 s otherwise, through the recorder itself;
  the same moments cut sooner on a replayed stream; a small chat's share, a busy chat scoring exactly as before, a
  live moment keeping its stream's share; a slow chat silent for minutes still there, a busy one gone quiet as before;
  a long loud street stretch counting for less with IRL and not with Any stream, a shout and laughing in the street
  as before; laughter counting more without chat; quiet not pulling down a laugh or a chat explosion; re-ranking a
  6-hour stream still taking milliseconds. `tests/live_replay.py` can follow the recorder's own timing (`step="auto"`).
  Web test for Rank by's explanation. `tests/e2e.py` checks the live rolling buffer by the seconds of video kept on
  disk rather than by counting pieces as 10 s each.

## [5.28.0] - 12/4/2026

### Added
- **Clip Radar learns from posts TikTok takes down.** Results now asks, on a post that's gone, whether TikTok (or
  YouTube) took it down or you deleted it yourself; on a post that's still up you can say it's held back (kept off the
  For You feed, or 18+ only), and pick the reason the notice gave. Find links in TikTok Studio also reads each post's
  status on Studio's list ("Violation", "Not eligible for For You", age-restricted) and marks it for you, and unmarks a
  post that's no longer held back; what you said yourself always wins. A post that comes back up (an appeal won) is
  unmarked on its own. The list shows "Taken down", "Held back" or "You deleted it" instead of "Post gone".
- **What it learns.** From the posts taken down or held back, and the ones that stayed up:
  - a word or two-word phrase that came up in 2 or more taken-down posts and in none (or almost none) of the ones that
    stayed up is flagged from then on, as "Like a post that was taken down" (Medium). It waits for 5 posts that stayed
    up 2 days to compare with, so your name, your game or your catchphrase isn't taken for the reason;
  - a kind of flag (Gambling, Drugs, …) that 2 or more taken-down posts had, and that isn't just in everything you
    post, counts one step more serious (Mild is Medium, Medium is Serious), so "Skip mild" no longer leaves it out and
    hands-free mode can hold it back. The reason TikTok gave counts twice.
  Posts you deleted yourself are never learned from. To keep this, a post now keeps what its clip said, its caption and
  its flags (from clips rendered from now on).
- **Settings › Content check › Learning from posts that were taken down**: on/off, how many posts it has learned from,
  the kinds of flag that count more serious now, and each learned word with × to forget it (and a button to learn the
  forgotten ones again).
- **More of TikTok's rules** (Community Guidelines released Aug 25, 2026), as new kinds of flag: Dangerous challenge or
  stunt (blackout challenge, subway surfing, tide pods…), Disordered eating (pro-ana, thinspo, laxatives, fat burners),
  Spam or fake engagement (follow for follow, like for like, begging for gifts), Scam or money off TikTok ("cashapp me",
  free Robux or V-Bucks, fake giveaways), Hate group or extremism (their slogans and numbers). And in the old ones:
  "algospeak" self-harm ("unalive myself", "sewer slide"), doxxing and swatting; selling or making real guns; asking
  for pictures, sextortion; pills and drug slang by name; skin gambling and case-opening sites. Ordinary stream talk
  stays plain ("gift me a sub", "send pics of your setup", a game's guns, history class).
- Every kind of flag in Settings › Content check explains what it looks for, and what TikTok does about it, on hover.
- **The content check reads the text on screen.** A frame every 2 seconds of the clip is read with Windows' own text
  reader (Windows 10 and 11, nothing to download), and every line on it is checked like the words said: a chat
  overlay, an alert's message, a username, a website, an email or a street address. A flag says "on screen" and when
  (click the time to play from there). Text that stays up (an overlay, a game's HUD) is one line, flagged once. What's
  on screen can't be bleeped, so its fixes are ending the clip before it shows or starting it after it's gone. A
  scoreboard's digits aren't taken for a phone number: on screen, only one written like one ("555-123-4567") is. It's read when you press Check now in Review, and while a clip encodes, alongside it, so a render
  takes no longer (never for the quick preview); then again only when the clip's start or end changes. Cancelling a
  render stops it too, and a render never waits more than 30 s past its encode for it. A post keeps its clip's text on screen, so posts that were taken down are learned
  from with it too.
- **Settings › Content check › Read the text on screen** (on by default). Where Windows' text reader isn't there it
  can't be switched on, and its explanation says why.

### Changed
- **Words written to get past a filter are caught.** Fancy fonts (𝐟𝐮𝐜𝐤, ⓕⓤⓒⓚ, full-width letters), letters from
  other alphabets that look the same (a Cyrillic "с" in "fuсk"), accents ("fûck"), hidden zero-width characters, and
  words spelled out a letter at a time ("k y s", "f u c k") now read as the word they spell, in what's said, on
  screen, in titles and in captions. Single letters that don't spell a flagged word ("a b c") stay plain.
- **The content check is about three times faster.** Each word is now tried only against the flagged words that start
  with the same letter (it was every word against every one of them), and a word it has cleaned up before isn't
  cleaned up again. On a 4,000-word stretch it took 55 ms (171 ms before); on a clip, 2.4 ms (6.4 ms before). It flags
  exactly what it did before: the same 3,000 test sentences give the same flags.
- Marking a post taken down, or switching Read the text on screen, no longer brings back the flags you dismissed on
  every clip: what's learned and what's on screen come up as flags of their own.
- `tests/test_takedowns.py`: the new kinds of flag and what stays plain; Studio's status words; learning words and
  more serious kinds (2 posts needed, not from posts you deleted, not your usual words, forgotten words stay
  forgotten, the reason counts twice); through the content check, Skip mild and the on/off switch; marking a post and
  Studio's list marking it (never over what you said, not from a caption that says "removed"). Web tests for
  Results' question and Settings' list.
- `tests/test_screen.py`: the tricks above, and what stays plain; lines merged across frames; flags from the screen
  (a game's HUD and a scoreboard aren't, a written phone number and a scam are), switched off, through Review (the
  clip's own lines, times from its start, the fixes, the fingerprint, End the clip before it), kept with a post and
  learned from; a real video's frames read every 2 s, kept on the clip and read again only once it's trimmed. Web
  tests for the setting.

### Fixed
- Two checks at the same moment (Review and a render, say) could both rebuild the content check's word list and one
  of them could fail. It now reads it once.

## [5.27.0] - 12/3/2026

### Changed
- **Gaming streams: the game being loud no longer passes for a moment.** Loudness counted the same whether it was
  the streamer yelling or the game's gunfire and explosions, so a long firefight nobody reacted to could come up as a
  clip, ahead of the streamer and chat really losing it. The sound detector now also listens for gunfire, machine
  guns, explosions and booms, and loudness that's clearly them counts for less: a quarter of itself on the Gaming
  stream type, half on the others. The streamer screaming or laughing over the gunfire still counts in full. Gunfire
  right after a quiet stretch is no longer a "sudden reaction", and chat going off during gunfire no longer counts as
  chat and the streamer reacting together. A moment's breakdown shows what was taken off as its own part. A stream
  you opened before 5.27 keeps its old sound scan, so this applies to streams opened from now on and to live
  clipping.
- **A clip of a fight starts where the fight did.** When gunfire and explosions lead into a moment (a clutch, a
  1v4, a team wipe), the clip starts a few seconds before the shooting began, so it shows the play and not only the
  shout at the end. The reaction may come up to 12 s after the last shot (in a real Valorant stream the shout came
  8–12 s after it: the round ends, then the streamer reacts). Short pauses in the shooting (reloading, running to
  cover) don't end the fight, and it goes back no further than the clip length allows.
- **Gaming chat is read as reactions.** "CLUTCH", "clutched", "cracked", "outplayed", "1v3"–"1v5", "headshot",
  "noscope", "what a play" are hype; "threw", "choked", "griefed", "skill issue", "nice try" are a fail;
  "JUMPSCARE" is shock. "ACE", "rip", "sold", "diff", "nt" and "washed" count only as a whole message, so "an ace
  player" and "rip my sub" stay plain talk. Stretched spellings count too ("CLUTCHHH", "riiip").
- The Gaming stream type's explanation says what it does with gunfire and fights, and Settings › Clip ranking ›
  What it learned lists the new rule.
- `tests/test_gaming.py`: gunfire nobody reacted to scores less (Gaming most), a scream with chat beats a louder
  firefight, gunfire isn't a sudden reaction or chat agreeing, a clip starts as the fight did (through a reload
  pause, no further than allowed, unchanged without a fight or on an old analysis), and the gaming chat words, with
  the ones that stay plain talk.

## [5.26.2] - 12/3/2026

### Fixed
- **Settings › Watermark could put back text you had just typed.** Typing a text layer's words and then quickly
  clicking where it goes (Centre, say) sometimes saved the old text ("@yourchannel") with the new place, and a
  campaign made from it got the old text too. A save that finished late was mistaken for your newest one, so the
  screen took the server's older copy before your typing was saved. Each change now has its own number that never
  repeats, and only the newest one's save counts as done. The same fix is in On YouTube videos.

## [5.26.1] - 12/3/2026

### Fixed
- **Open Clip Radar when Windows starts: its explanation was always on screen** (Settings › Posting schedule, on
  Windows). From the moment Settings opened it sat in the window's top-left corner, over the menu, and once you'd
  hovered the box it stayed next to it for good: clicking, moving away or pressing a key didn't close it. The style for
  the words beside a checkbox applied to the explanation inside the row too, and it was stronger than the one that
  hides an explanation until you hover. Now that style is only for the words, and nothing on any screen can show a
  closed explanation or move an open one away from its setting.
- **A link to a Settings section from another screen landed above it** (`#settings/about` and the like). It scrolled
  to the section while the ones above it were still loading, and they pushed it down off the screen. Now the section
  you went to stays in place while they load, until you scroll, click or press a key.
- `tests/test_web_settings.py`: with Open Clip Radar when Windows starts shown (kept in memory, never the registry), no
  explanation is up before anything is hovered, its explanation shows next to its box on hover and goes after a click
  and a key, the box turns it on and off; `#settings/about` from another screen lands on About.
- **Settings' menu marked the wrong section near the bottom.** Clicking Server mode marked Storage, and scrolling to the
  end never marked Server mode, Updates or About. The page can't scroll the last sections up to the top, and the menu
  marked whichever section was highest on screen. Now a section you click stays marked until you scroll yourself, and
  the menu goes by the section that's come up past 40% of the window, or, scrolled all the way down, the last one on
  screen. Opening Settings no longer flashes Titles and captions in the menu for a moment while the sections load.
- **The marked section could be out of sight in the menu** (a window too short for the whole menu): reading Storage or
  About left the mark below the menu's bottom edge. The menu now scrolls itself to keep it in view.
- `web/src/features/settings/sections.test.ts`: which section is marked, mid-page and at the end;
  `tests/test_web_settings.py`: clicking Server mode, Updates, About and Storage marks each, the mark stays in sight in
  the menu, and scrolling to the end marks About.

## [5.26.0] - 12/3/2026

### Changed
- **Your usual is a range, not one number** (Results). The tiles show where the middle half of your posts landed at
  7 days old ("4.7k – 14k": a quarter of your posts did better, a quarter worse), with the middle one underneath. It
  was only the middle one, which says nothing about how far apart your posts are: 1.5k is a sure thing on an account
  whose posts all get about 1.5k, and almost meaningless on one that swings from 200 to 40k. On the charts it's a
  shaded band around the dashed middle line.
- **Each post says Above usual, Normal or Below usual** next to "Better than N%": better than 75% of the posts it's
  compared with is above, worse than 75% of them below. The bar under it shows the middle half.

### Added
- **Your usual from: 1 wk, 2 wks, 3 wks, 1 month, All time** (Results, a month unless you pick another). Which of your
  posts count: the ones that reached 7 days old in that time, however many there are. It was your newest 60 posts,
  whatever their dates, so an account that grew was held against posts from when it was smaller. Each post's "Better
  than N%" is against the posts that went up in the same stretch of time before it, so it still never changes later.
  Too few posts in the time picked and the tile says so ("only 3 posts reached 7 days old in the last week: pick a
  longer range") instead of reaching further back; a post with too few before it says "Too few posts before it".
  Each button explains itself on hover.

## [5.25.0] - 12/3/2026

### Changed
- **Find segments names each part after what the streamer is doing in it** (Export VOD). A part was named after the
  words said most in it ("nyc · trip · flight"), or, once you'd named one segment, after that one name with words
  tacked on, so a stream's parts all read alike. Now each says what's going on, in a sentence: "Pokimane plays League
  of Legends", "Pokimane talks about ordering lunch", "Pokimane reacts to a video about aliens", "Pokimane scrolls
  TikTok", "Pokimane takes a break". It goes by the stream's Twitch category (a game is "plays …"; the stream's first
  category counts too, it was left out), then what's said: TikTok talk, react talk ("this video", "let's watch"), a
  game said by name with its own words around it ("jungle", "baron" for League), else what they talk about, two words
  said side by side when there are some ("ordering lunch"). With no streamer known (a file on this PC with no Twitch
  chat), it starts with what's done: "Plays Minecraft". Nothing leaves the PC. A name you gave a kind of segment still
  wins.
- **No two parts have the same name.** A name more than one part would get has what that part's about added
  ("… plays League of Legends: baron"), then a number.

### Added
- **Merge ↓ in Segments.** Each segment but the last has a Merge ↓ button that joins it with the one under it, named
  like the first. It runs from the earlier start to the later end; anything between them that wasn't in either is cut
  out, so it plays the same, and stretches cut out stay cut. Its explanation shows on hover.
- **Merge ↓ in Find segments' parts.** Joins a part with the next when Find segments split one activity in two, kept
  with the video (the timeline shows it too) and learned from like any part you fix. Find again undoes it.

### Fixed
- **Segments side by side ran together into one grey bar** (Export VOD's and Segments' timeline, Segments' strip).
  A part's outline was the same grey as its fill, so back-to-back parts read as one. Now every other part is a lighter
  shade, there's a dark seam between two parts, and a bright line where one ends and the next starts. Parts and
  segments are numbered, the same number in the list and on the timeline, with a line between rows in the lists.
- **One learned name could end up on a whole stream.** With only one name learned there's nothing to tell it from,
  and a facecam over everything makes a stream look a little alike: a part now has to look twice as close to get it.
  And a learned name with words added ("Just chatting · lunch") was learned as a new name of its own, so the next
  stream got more of them; a made-up name is no longer learned.
- `docs/api-routes.md` lists the new `/api/vodexport/found_merge`. `tests/test_segname.py` (new): each kind of part is named for what's done in it, none twice, Merge with next in
  Find segments' list is kept; `tests/test_segfind.py`: one learned name doesn't spread, a name with words added isn't
  learned; `web/src/features/segments/model.test.ts`, `SegmentsView.test.tsx`, `VodExportView.test.tsx`,
  `VodTimeline.test.ts`: merging, numbering, and segments drawn apart.

## [5.24.1] - 12/3/2026

### Fixed
- **An explanation could jump away from its setting** (Settings, and any other screen). Each screen slides in for a
  moment as it opens, and an explanation that came up during that moment was placed from the sliding screen's corner,
  not the window's. When the slide ended it jumped by as much as the screen is from the window's corner, and by how far
  the screen was scrolled: off to the side, near the bottom, or into the window's top corner. Now an open explanation
  is placed again whenever something on the screen finishes moving, so it stays on its setting.
- **Nine settings had no name, and clicking their name went to the "?"** (Settings: Schedule's At most a day, At least
  apart, Posts missed while Clip Radar was closed and Also tell me on Discord; Performance's Clips rendering, Downloads
  and Live streams at once). A setting's name and its box are one label, and a label belongs to the first button, box
  or list in it: that was the "?" next to the name. A screen reader read the box with no name, and clicking the name
  went to the "?" instead of the box. The "?" is no longer a button underneath (it still shows its explanation on
  hover, on a tap and with Tab), so the name is the box's again, and clicking the "?" doesn't change the box.
- `web/src/components/Tip.test.tsx`: an explanation opened while its screen slides in is placed again on its setting
  when the slide ends, and a closed one isn't moved; a name with a "?" in it names its box, and clicking the "?"
  leaves the box alone.

## [5.24.0] - 12/3/2026

### Fixed
- **Find links in TikTok Studio read only about 34 posts.** TikTok Studio's list only keeps the rows near the screen in
  the page (about 30) and drops the rest as they scroll away, and Clip Radar kept only the most the page held at once:
  the newest 34 posts, though it scrolled all the way down. Now it adds up every post as it goes past, scrolls the
  list's own box less than a screen at a time so none is skipped, and stops only when the bottom of the list stops
  loading more (or says there are no more), not after a pause. 900 posts take about 3 minutes; a read gets 20.
- **YouTube Studio was read one page at a time.** Find links in YouTube Studio sets Rows per page to 50 and reads every
  page of your Shorts with Next page; before, it only read the first page of 30.
- **Black boxes for older posts in Results.** Posts that weren't made from a Clip Radar clip (found in Studio or on your
  profile) had no picture. Now each gets its own cover: the one Studio's list shows, read while its row is on screen,
  else YouTube's own image of the video or TikTok's. It's saved in Clip Radar's folder, as TikTok's addresses stop
  working after a few hours, and removed with the post. Posts found before this version get theirs in the background,
  one every few seconds; a post whose cover can't be had shows a placeholder instead of a black box.
- **An explanation that could still show in the window's top corner** (Settings). One that opened before its setting
  had a place on screen kept the window's corner as its place and showed there once the setting came back. Now an
  explanation only shows once it's been placed on its setting, and it goes when the window loses the front, the page
  changes, the window is resized, or there's a click.
- **Erasing songs went from about 5 minutes to over an hour, and stayed that way.** The song eraser runs about 14
  times quicker on the graphics card than on the processor. One failure on the card (a driver hiccup, or the card
  shared with Whisper at that moment) made Clip Radar keep it on the processor for every export after, for good,
  with no second try: on the test PC, an export's songs took 1 h 9 min instead of 5 min. Now:
  - a failure on the card is remembered with when it happened. The card is tried again on an export after Clip Radar
    restarts, or 24 hours later. After 3 failures in a row it's left for a week. An export that finishes on the card
    forgives earlier failures. A failure partway through an export still goes on on the processor, as before;
  - a PC that's already stuck this way (a failure remembered by an earlier version) gets the card back on its next
    export;
  - Clip Radar's own Whisper on the card (Find segments, Deep scan, titles) no longer counts as "the card is busy":
    the song eraser shares the card with it, which takes about as long as one after the other and far less than the
    processor would. A game with the card busy still sends it to the processor;
  - the card's load is read fresh when the eraser starts. It used the last reading taken, however old, so one taken
    while Whisper had the card could send an export to the processor long after;
  - a note about a failure on the card was repeated as a warning on every export after it. It's only on the export
    it happened in.
- **Find segments looked stuck at 15%.** It wasn't stuck: after reading the picture (0 to 15%) it listened to the
  whole stream the careful way captions are heard (Whisper's beam 5, the captions' size), 10 minutes of stream at a
  time, and the bar only moved when each 10 minutes was done. Measured on 4 processor cores with "small": 141 s for
  each 10 minutes, so the bar sat at 15% for over 2 minutes (longer on a slower PC), and a 6-hour VOD took about
  85 minutes of listening. A quiet stretch could be heard a second time on the graphics card too, and words a Deep
  scan had already heard were heard again. Now:
  - it listens the way Deep scan does (beam 1, Deep scan's size for this PC: "base" on the processor, "small" where
    Whisper runs on the graphics card). It only needs the topics, not exact captions. Measured on 10 minutes of
    talking: "base" beam 1 took 18 s, "small" beam 5 141 s, with the same number of words heard;
  - words already heard by a Deep scan, captions or the flagged words check are used, in whichever size heard most
    of the video, not heard again;
  - the bar and the step move while each 5 minutes of stream is heard: **Listening for the topics (1:20:00 of
    6:00:00)**, with the time left (this PC's speed, the same one Deep scan's time left uses) and what it's based on;
  - waiting for another job that has Whisper says so: **Waiting for the Deep scan to finish hearing 1:20:00 to
    1:25:00…** (Deep scan, the clips' titles and captions say it too). Stop works while it waits, and part way
    through a stretch being heard;
  - after listening, finding the parts (95 to 100%) says what it's doing and moves. Measured on a 6-hour VOD (10,800
    frames, 48,000 words): about 4 s;
  - measured end to end on a 6-hour VOD with talking all through it, 4 processor cores: **16.5 minutes** (the
    picture 19 s, listening 15 min 50 s, the parts 6 s), the bar moving every 10 seconds or so all the way;
  - like Deep scan, **Nothing has moved for 5 minutes** shows under the bar if it ever really stops; what's been
    heard is saved every 2 minutes, so Find segments started again carries on from there.
- **Flagged words and captions heard for Export VOD** move their bar while each 10 minutes is heard, and say when
  they're waiting for another job's Whisper.
- **Deep scan's time left** no longer counts time spent waiting for another job's Whisper as slowness.
- **Cancel took minutes, or did nothing.** Cancel only raised a flag, and a job looked at it between steps; anything
  that didn't look ran to its end first. Every long step now stops within about two seconds of Cancel, and the tools
  it started (FFmpeg, yt-dlp, TwitchDownloader, whisper-cli) are ended at once, with whatever they started themselves:
  - **Whisper on the processor** heard a whole stretch before stopping: 10 minutes of the VOD in Find segments, 5 in
    Deep scan, minutes of work. It now stops at the sentence it's on, and the job ends as cancelled straight away.
    Waiting for Whisper (a render or another listening has it) looks at Cancel too.
  - **Find segments** after listening (the picture compared across a 6-hour VOD, the topic changes, what's learned
    from your segments) looks at Cancel as it goes. Reading the picture no longer starts over "without keyframes"
    when Cancel ended its FFmpeg, and the bar moves while a stretch is heard instead of sitting still. One
    calculation can't stop part-way (the picture's main directions): on a busy PC it can hold Cancel up for a few
    seconds, and Cancel then says it's finishing that step.
  - **The song eraser and the music remover:** one block through the model (45 s or more on the processor) can't be
    interrupted. The export now ends as cancelled at once, the block finishes on its own and is thrown away, and the
    next export waits for it before using the model. A cancelled block on the graphics card is no longer taken for a
    card that failed (which moved the eraser to the processor).
  - **Tools run to their end** (cutting the sound out for Whisper, probing a file, a render's checks and thumbnails,
    yt-dlp asking for a video's details): Cancel ends them at once. A tool ended by Cancel reads as cancelled, not as
    "FFmpeg failed", and isn't tried again another way (another downloader, the processor instead of the card).
  - **Downloads** quiet for minutes while yt-dlp joins a long VOD, and waiting for the chat download, the sound-only
    copy or YouTube's extras, now stop at once. Pause does too.
  - **TikTok and YouTube Studio uploads** waited up to 20 seconds on each step of the page; now half a second.
  - **Renders:** removing a clip that's rendering ends every tool its render started, not only the encode.
- **A step that can't stop at once says so.** "Cancelling — finishing the current step (what it's doing)" instead of a
  bar that looks frozen.
- **The Cancel buttons said nothing when pressed.** Every Cancel and Stop (Export VOD, Find segments, the music scan,
  flagged words, the exact preview, Segments, Home's downloads, Deep scan) now says "Cancelling…" or "Stopping…" the
  moment it's pressed, until the job has stopped, and comes back if the request fails. Pointing at it says what happens
  to a step that can't be interrupted.
- **Cancelling a step of a hands-free export didn't stop it.** Cancelling the song recognition, the look for songs
  everywhere or the flagged words on Export VOD went on to export anyway; it now ends the hands-free export there.
- **Cancel on a paused download** ended nothing; it now ends it as cancelled.

### Changed
- **Find links in Studio says how far back it read**: "Read 900 posts, back to Mar 2024: …", and as it goes ("412 so
  far, back to Jul 2026"). If it stops before the end of the list (the 20-minute limit, or 3000 posts), it says so and
  which posts weren't read, in the warning colour, instead of looking complete.

### Added
- **`scripts/studio_check.py --list`** (a developer tool): reads your list of posts as Find links in Studio does, adding
  and changing nothing, and says how many it read, how far back, the most the page held at once, and how many came
  with their cover.
- **The export says when the song eraser runs on the processor on a PC whose card has done it**, why, and how long
  that takes against the card ("about 44 min. The graphics card took about 3 min for this much on this PC"), and when
  the card is tried again. Settings › Performance › Graphics card says the same, and its time estimate is for where
  the eraser really runs.
- **Cancel for uploads.** An upload to TikTok or YouTube Studio from Exports or Segments can be cancelled while it
  goes.

## [5.23.0] - 12/3/2026

### Added
- **A third row on Export VOD's timeline, for smaller parts inside a segment.** Find segments' parts and the parts
  already in Segments are on the second row; a part inside one of them (one round of a game played for hours, the best
  minute of a react) is on the third, under its segment. Shift and drag on the third row to mark one, which stays
  inside the segment it was started in, or press Start here and End here inside a segment. Send to Segments says
  which segment it's inside, and it's a video of its own; the segment around it stays as it is. Find segments keeps
  your segment whole (a smaller part inside it doesn't split it) and doesn't learn activity edges from smaller parts.
- **An alert when a target goes live.** Home › Targets › Alerts: a Windows notification (even with Clip Radar hidden
  in the notification area), a message in Clip Radar on whatever screen is open, and a message in a Discord channel
  when you give a webhook, with the link to the stream. Once for each stream, not again when Clip Radar is opened
  during it. Each target has **Alert me when they go live** in its settings (on unless turned off), and **Send a
  test** shows what it looks like.
- **Titles and post captions learn from how you change them.** Each clip you keep is compared with the title and
  caption Clip Radar wrote for it: which title you go with (a line said on stream, what viewers called their clip,
  chat's phrase, title B, your own), the ready-made titles you always replace, how you write titles (capitals, lower
  case, no full stop, an emoji you add) and what you take out of captions (the question, whose stream it is, the quote
  marks, or a caption that's just the title). Captions you change in Exports count too. After 5 clips new titles and
  captions are written that way, per streamer once they have 5 of their own. Settings › Titles and captions says
  what it learned, in words, with **Learn from how I change them** and **Forget**. Nothing leaves the PC.

### Changed
- **The made-up test streams and the examples in the code and docs use plain names** ("plays Valorant", "scrolls
  TikTok"), not a person's.

### Fixed
- **A segments export said 2 hours or more left, and looked stuck.** Segments makes two stretches at once, but the
  song eraser (and the music remover) takes one at a time. The stretch waiting for it sat with nothing moving, and
  its time left was worked out as if it were crawling: it grew by about two minutes for every minute it waited.
  Reproduced: 93 minutes said for 20 left. Now:
  - the time left comes from each stretch's speed while it was moving, so waiting isn't counted as slowness, and
    isn't reported as "going slower than this PC usually does" either;
  - the stretch says **Waiting for the song eraser: another segment is using it, one at a time**;
  - **Stop** stops it while it waits (it did nothing until the stretch got its turn);
  - the time left counts down while nothing reports, instead of standing still.
- **Segments' estimate was far too short at first.** It took the two stretches made at once as running at full
  speed each; they share the processor, the drive and the song eraser. Measured: 40 s said, 103 s taken. Segments
  now learns how far off it was on this PC: the next export said 96 s and took 102 s. A Segments stretch no longer
  teaches Export VOD its picture speed (it shares the PC with the other stretch, so Export VOD's estimates came out
  too long after a Segments export).


## [5.22.0] - 12/3/2026

### Changed
- **Find segments splits a stream into its activities, each as long as it really is.** Chatting, reacting to one
  video, scrolling TikTok, a game: a part starts where the activity starts and ends where it ends, whether that's
  3 minutes or 3 hours. There's no length to choose any more (Short / Medium / Long made every part 2 to 30 minutes
  long, so a 3-hour game came out as a dozen parts, and two short reacts as one).
- **It looks at the picture**, not only at what's said. Where the screen switches to something it hasn't shown in the
  last 6 minutes (a browser with a video in it, TikTok's tall video between black bars, a game's HUD), a new part
  starts. A game's lobby between two matches, a TikTok swiped, a cut inside a video, a minute picking the next video
  don't split anything: what comes after was there before. The picture is read once (keyframes only, a minute or two
  for a 6-hour VOD) and kept with the video. It also works without the speech model now: the picture, pauses and game
  changes split the stream, and the talk tells apart two reacts that look alike.
- **A long silence (a BRB) is a place to cut** unless the picture says it's the same activity (a quiet stretch of a
  game).
- Each part says why it starts there: the screen changes, the topic changes, after a long pause, the game changes.

### Added
- **Find segments learns from your segments.** Every segment a minute or longer that you make in Segments, or send
  there from Find segments and fix (move its edges, join parts, rename it), teaches it where you start and end parts.
  A name you type ("plays Valorant", "scrolls TikTok") is given to the parts of later streams that look
  like it, for that streamer. The panel says how many of your segments it has learned from, and Forget clears it.
  Nothing leaves the PC.
- **Your own segments on a video are kept** when you press Find segments on it again: exactly where you put them, with
  your names, and nothing is cut inside them.
- **Credits in the README.** Every creator whose streams or videos Clip Radar was built and tested on is named, with
  links: the screenshots' and title tests' VODs, the stream Find segments was checked on, the speed audit's video
  and the ranking tests' Twitch VODs.

## [5.21.0] - 12/3/2026

### Added
- **Deep scan says how long it takes.** Next to its button in Moments: how long it would take on this PC (a guess the
  first time, then from how fast your earlier scans went). While it runs: the time left, from the start (it only
  showed once 2 minutes of the stream were done).
- **A Deep scan that hasn't moved for 5 minutes says so**, with what to do: stop it and start it again.

### Changed
- **Deep scan is about 1.7 times faster.** It hears with Whisper's quick setting (one guess at a time instead of
  five; measured on 4 CPU cores: 718 words heard against 722, in 12 s instead of 21.5 s). Captions of a gem still hear
  that stretch the careful way. It also hears 5 minutes of the stream at a time instead of 1, and its bar moves while
  each stretch is heard.
- **What a Deep scan has heard is saved as it goes.** Stopped part way, or with Clip Radar closed, the next scan
  carries on from where it got to. It used to be saved only at the end.

### Fixed
- **Deep scan stuck before it started.** It waited for the clips' titles to finish with no limit, showing "getting
  Whisper ready"; now it waits at most 2 minutes, then starts anyway.
- **Deep scan stopping with "Couldn't read the video's sound from 4:17:00".** Three unreadable minutes in a row
  (a VOD still downloading, or sound that ends before the picture) ended the whole scan. Now the unreadable minutes
  are skipped and the rest is scanned, and the log says where the sound stops. It's still an error when most of the
  stream can't be read.
- **An explanation stuck in the window's top corner** (Open Clip Radar when Windows starts, and others). A clicked
  checkbox got the keyboard's focus back when a key was pressed or the window came back to the front, and the
  stylesheet showed its explanation unplaced. Explanations now show only when they're opened and placed: the pointer
  resting on the setting, or the keyboard moving to it.

 - 12/3/2026

### Added
- **Results › Views each week (or month).** All the views of the posts that went up each week, TikTok and YouTube
  Shorts stacked, past half a year by month. Point at a bar for its numbers.
- **What did better says what did best**, in a sentence ("Best so far: clips under 20 s"), and its bars go either
  side of an ordinary post: better than usual to the right, worse to the left.
- **Posted in › Last year.**

### Changed
- **Results' charts are drawn at the size they're shown.** They were a fixed drawing stretched to the panel, so their
  text was huge in a wide window and tiny in a narrow one.
- **Views on each post** (it was Views by the day they went up) is on an ordinary scale instead of a log one, with a
  date every month (or week) along the bottom and your usual on each platform named where its line ends. A viral post
  far above the rest sits on the top line with its count, so it doesn't flatten everything else.
- **How views build up** has round numbers up its side and each line named at its end.
- **Results reads your whole account.** Find links in TikTok Studio / YouTube Studio reads every post on the account,
  scrolling to the oldest (it stopped at the newest 60, or after 45 seconds), so the posts from before Clip Radar or
  Results was around count too. Results shows everything by default (it was the last 90 days, which hid those posts).
- **Older posts' views are read together**, from your public TikTok profile or your channel's Shorts list, instead of
  one post at a time (at most 60 an hour, so a big account took days), and after the newer posts' own checks, which
  they used to hold up. Results says how many are still waiting.

 - 12/2/2026

### Fixed
- **Explanations that got stuck on screen.** A "?" or a setting that was clicked kept its explanation up after the
  pointer left, and it stayed where it was when the page scrolled, or sat in the window's top corner once its setting
  was gone (another page of Settings). An explanation now shows while the pointer rests on its setting (or the
  keyboard is on it), goes when anything scrolls under it, and never shows for a setting that isn't on screen.

## [5.19.0] - 12/2/2026

### Added
- **A watermark for YouTube videos.** Settings › Watermark › On YouTube videos: **Same as clips**, **Its own** (a
  second set of layers, placed on a 16:9 frame: a different @handle, logo or place) or **None**. It goes on the
  YouTube edit of each clip. **On Export VOD and Segments too** puts it on whole streams and their parts as well; their
  picture is then made again instead of copied, which takes much longer, and Export VOD says so.
- **Remove watermark, under the TikTok edit and YouTube edit switch in Moments.** It used to be "No watermark" in the
  editor's toolbar. Each edit has its own: removing it from the YouTube edit leaves the TikTok edit's.

### Changed
- **The YouTube edit has no captions or title drawn on it.** YouTube makes its own captions, and the title is the
  video's title there. In Moments its Captions and Text tabs say so instead of offering settings that did nothing
  useful. The TikTok edit is unchanged.

### Fixed
- **Upload to YouTube put the title in the wrong place.** The video kept the name YouTube gives it from its file
  (like "clip") and the title text ended up in the description. YouTube names the video after its file while it reads
  it, sometimes after the title was typed, and the title box could be missed for the description's. The title box is
  now never the description's, and the title is checked again once the description is in, and typed again if YouTube
  replaced it.

## [5.18.0] - 12/2/2026

### Added
- **Export the stream when it's saved.** A new choice on Home › Live stream and in each target's Settings (it needs
  Save the whole stream): once the stream ends and is saved, it's exported on its own, the way Export VOD would.
  It waits for the songs still being recognised from the recording, then deals with the music (**Erase songs** as
  Export VOD suggests, **Mute all music**, or **Leave it**), with **Look for songs everywhere** and **Check YouTube
  won't still hear them** if you want them. Flagged words can be muted or bleeped (the whole stream is heard for
  them, which takes a while), and the size and quality are yours to pick. **Then put it in YouTube Studio** puts the
  export in and types its title; the audience, visibility and Publish are still yours. Hover any choice for what it does.
- **A target goes from live to exported without you.** With Export the stream when it's saved on, each of a target's
  streams is clipped as it airs, recorded whole, its songs erased or muted, and exported once it ends.
- Export VOD shows a stream being exported on its own: each step as it runs (the same jobs as when you start them),
  with **Don't export it**, and afterwards whether it worked and why not. Exports still waiting when Clip Radar closes
  go on the next time it opens, one at a time in the order the streams ended.

### Changed
- **Live stream no longer has "Wait for the stream to start".** Targets watches a streamer and starts clipping as
  soon as they go live, so Live stream is now for a channel that's live now. Starting it on an offline channel says
  so and points to Targets. Keep watching after the stream ends still waits for the channel's next stream.

## [5.17.0] - 12/2/2026

### Added
- **A recorded live stream opens with its live moments and a fresh scan together.** Opening the stream Clip Radar saved
  while it was live used to give you either the moments found live or a new scan of the recording, never both. Now the
  live moments come back at their place in the recording (kept, skipped and titled as you left them), and the scan adds
  the moments the live session didn't clip. A moment found both ways appears once, as the live one. Clips found live
  say **Live** in the Moments list and **Found live** above the player; hover either to see which live moment it was.
- **Streams recorded before 5.8.1 get their live moments back too.** Those sessions kept only each moment's short
  video, not where it was in the stream, so each one is found in the recording by its sound (the first time the
  recording is opened; about half a second for each minute of stream). A moment you rendered keeps its cut and title.
- **An Export VOD of a recorded stream ("... (full VOD).mp4") opens with the same live moments.** It's the whole
  stream with only its sound changed, so the moments are at the same times. New exports keep the link; ones made
  before are matched to their recording by name and length.
- A recorded stream you opened before this version gets the other half once: its live moments, or the scan's, join as
  clips to review. Nothing you did to a clip changes, and a clip you removed stays removed.

### Fixed
- **A recording moved or copied to another folder lost its live moments.** It opened as a new video with no link to
  its live session. Now the project its first place had (same file name, same length) is found, and the link is kept.
- **A live session's folder moved with the Projects folder (Settings › Storage) lost its moments.** The recording
  pointed at where the folder used to be; now a folder of the same name in the project folders is used.
- **Live moments after a missing recorded piece were a little late in the saved stream.** A piece that was gone when
  the stream was saved left a hole, and every moment after it was placed that much too late. The holes are noted
  when the stream is saved and allowed for.

## [5.16.0] - 12/2/2026

### Added
- **Results: Find links in TikTok Studio and Find links in YouTube Studio.** Each opens that Studio in Clip Radar's own
  window, where you're already signed in to upload, reads your newest 60 posts and takes their links. A clip waiting for
  its link gets it when one post matches its caption. Clips posted before Clip Radar kept links (before 5.9.0) are
  matched the same way. Your other posts there are added too, so "your usual" is ready sooner. A post past its first
  week is read once, for the views it has by then. It only reads: it never clicks a post or changes anything, and it
  waits for an upload in that window to finish first. A clip whose link is needed has **Find it in TikTok Studio** (or
  YouTube Studio) next to the posts found for it.
- **Results says something before a full week.** Once 3 posts have been checked at 1 day (or 3 days), each newer post
  is compared with them at that point. These reads are marked **early**: they're rougher and change when the post's
  week is done. Until 5 posts have a week, "Your usual" is given at 1 or 3 days, and says so.
- **Results has charts:** every post's views by the day it went up (log scale, with your usual on each platform; click
  a mark to open that post), how views build up over the first week on TikTok and YouTube Shorts, and what did better
  (the middle post by title, length and what the moment had, against your usual).

### Fixed
- **A TikTok post's link could be for the wrong post.** After an upload, the new post was picked out of TikTok
  Studio's list by its caption alone, so an older or pinned post with the same hashtags could be taken for it (seen on a
  clip posted on 2 Dec linked to a post from 10 Nov). TikTok's post ids carry the time they were made, so a post older
  than the upload is never taken now, and of several that match the newest is. Links read wrong before are dropped once,
  at start, and found again.
- **The look on your profile for a missing link often found nothing.** It left out every post whose listing had no
  time, which TikTok's listing often doesn't give; the time now comes from the post's id. On a busy day the look could
  also wait behind readings for hours: it now gets a turn at least every 10 minutes.
- **Fix spelling barely showed.** It only knew about 200 common mistakes. It now also asks Windows' own spell checker
  (the one that underlines words in the window), so any typo Windows has a close fix for shows, while slang, names,
  emotes, shouting and hashtags are left alone. The suggestion is easier to see, and each caption line in Moments ›
  Captions shows one too when it has a typo.

## [5.15.1] - 12/2/2026

### Changed
- **Moments: the preview and the settings scroll separately.** With a clip open on a wide enough window, the player
  with its timeline and the panel of settings on its right each scroll by themselves, so the preview stays in view
  while you change things further down the panel.

### Fixed
- **The explanations behind the "?" are no longer cut off.** One near the edge of a panel that scrolls, or near the
  top or side of the window, was clipped and couldn't be read. It now always shows in full inside the window, and
  goes below the "?" when there isn't room above it.

## [5.15.0] - 12/1/2026

### Changed
- **Segments uses the exported VOD instead of cleaning the music and words again.** When Export VOD has exported the
  full VOD with the music taken out or flagged words muted, Segments makes its parts from that file. It doesn't erase
  the same songs or mute the same words a second time, which was slower and could make voices sound worse.
  **Deal with music** or **Mute flagged words** is then shown ticked and greyed, with "Already taken out in the
  exported VOD". Whatever the export didn't do is still a choice: for example, an export that only took the music out
  still lets Segments mute the flagged words.
- The exported VOD is only used while it still matches Export VOD. If a music stretch or a flagged word was changed
  there after the export, or the exported file was changed or deleted, Segments goes back to the original video and
  does both itself. Clip Radar remembers this after a restart (vod_clean.json, next to the video's other data).

## [5.14.0] - 12/1/2026

### Changed
- **Upload to YouTube is quicker.** Clip Radar now presses Next as soon as YouTube Studio moves to the next step. Before,
  it waited up to 6 seconds after each Next, and on the two steps before Visibility it always waited the full 6: about
  12 seconds on every upload. The new video's link is read once who it's for and the tags are set. It has nearly always
  appeared by then, so reading it no longer holds up the rest.
- **Views are on Results only.** Exports no longer has a Views column or a How it's doing box. Each post's box under
  Links to the posts has **See its views in Results** instead.
- **Exports › Posted says which platform.** Each line starts with TikTok or YouTube (Posted, Uploading…, In Studio,
  Upload stopped, In the platform's schedule). A clip sent to both has a line for each. This replaces the old
  "Shorts ✓". A clip's YouTube edit now shows its YouTube state too, which it didn't before.
- **Results: one row per clip, with both counts.** A clip posted on TikTok and as a YouTube Short is one row. Views and
  Against your usual show a line for each platform. The panel on the right switches between the two posts.
- **Segments: music and flagged words are two choices.** **Deal with music** and **Mute flagged words** each go on or
  off by themselves (they were one checkbox). A choice saved before starts both the same way.

### Added
- **Export VOD's timeline shows the parts already in Segments**, from every edit of that video. They're outlined on the
  lower row and on the strip above it, with a link to open Segments. A part Find segments suggested that's already sent
  is drawn once.

### Fixed
- **Segments: the list of edits, the preview and the settings each scroll on their own.** Scrolling the settings no
  longer moves the video or the list. This applies with the two columns side by side; narrower windows scroll as one
  page.

## [5.13.0] - 12/1/2026

Scheduled posting, phase B ([plan](docs/plans/scheduled-posting.md)): a post can go to TikTok's or YouTube's own
schedule, so your PC can be off when it goes out.

### Added
- **Who posts it** (Settings › Posting schedule, for TikTok and for YouTube Shorts): **Clip Radar** (the default, as
  before: it posts at the time, so the PC has to be on) or **TikTok (new)** / **YouTube (new)**: Clip Radar uploads the
  clip ahead and sets TikTok Studio's or YouTube Studio's own schedule for its time, and the platform posts it. Each
  choice is explained on hover. It's new and not yet checked on every account's page, so it's off until you choose it.
- **The time is checked before anything final.** Clip Radar writes the date and time into the platform's boxes the way
  they show their own (12/01/2026, 01.12.2026, Dec 1, 2026; 6:30 PM or 18:30), reads back what they show, and presses
  Schedule only when it's exactly the time meant.
- **It never loses a post.** If the platform's page doesn't have a Schedule option, doesn't take the time, or anything
  fails before Schedule is pressed, Clip Radar posts it itself at its time instead (as before), and the Schedule screen
  says why. A failure is recorded with what the page looked like, for a fix.
- **TikTok's window:** TikTok schedules only up to 10 days ahead. A post further out waits on the Schedule screen until
  it's in range, then goes over; one too close to its time is posted by Clip Radar itself.
- **Never posted twice.** A post handed over shows as **In TikTok's schedule** (or YouTube's). Clip Radar never posts
  it itself, after a restart either. Pressing Schedule is saved before the click: if Clip Radar is cut off after that,
  the post is treated as handed and checked on, never posted again. Unschedule, Move and Post now on a handed post say
  to change it in TikTok Studio or YouTube Studio; **Forget it here** takes it off Clip Radar's list after saying the
  platform still posts it.
- **Results:** after its time, a handed post is looked for on your profile; once found it's Posted, with its link,
  and its views are followed in Results. Not found within two days: Needs you, still never posted by Clip Radar.
- `scripts/studio_check.py --file test.mp4 --schedule` checks TikTok Studio's schedule boxes on your PC (it chooses
  Schedule and looks; nothing is typed or scheduled), so the page's boxes can be confirmed before relying on them.

## [5.12.0] - 12/1/2026

Scheduled posting, phase A2 ([plan](docs/plans/scheduled-posting.md)): hands-free clips are scheduled on their own as
they render.

### Added
- **Schedule hands-free clips as they render** (Settings › Posting schedule): Off (the default), TikTok, Shorts or Both,
  each explained on hover. Turned on for the first time, it asks that Clip Radar may post for you, as the first clip
  you schedule does. Each clip a hands-free session renders then takes the next free posting time on each platform,
  in the order they render, keeping your cap per day and your gap; when there are more clips than free times, they
  fill the next ones further ahead.
- **Never scheduled on their own:** clips the content check holds back, clips with flags nobody has decided on (when
  Settings › Content check blocks those), clips outside their campaign's length, and clips you rendered yourself. Each
  says why: in Exports ("Not scheduled on its own: …") and on the Schedule screen, under **Not scheduled on their
  own**.
- **Checked again before it posts.** A post scheduled on its own is checked against the same rules before its sign-in
  check and before it goes out: anything that would now hold the clip back (a flag reopened in Moments, a campaign
  changed) sends it to Needs you instead of out. Posts you schedule yourself aren't held back this way.
- The Schedule screen says **how far ahead the posts reach** on each platform ("Scheduled up to TikTok Thu 9:00 PM"),
  marks posts scheduled on their own, and shows when hands-free clips are being scheduled.
- Everything else is as for any scheduled post: the sign-in check, the offset of up to 4 minutes, Pause posting,
  surviving a restart, and never posting twice.

## [5.11.0] - 12/1/2026

Scheduled posting, phase A ([plan](docs/plans/scheduled-posting.md)): pick your posting times, schedule clips, and
Clip Radar posts them to TikTok and YouTube Shorts at those times while it's open.

### Added
- **Schedule**, a new screen between Exports and Results. Every scheduled post by day and time, with its state: Next
  (and when its sign-in check is), Posting now (and the step it's on), Posted, Trying again at… Posts that **need you**
  are at the top, each with why and the button that fixes it (Sign in to TikTok, for example). The free posting times
  of the next two days are shown too, where Schedule all would put clips. Pick a post for **Post now**, **Move…** and
  **Unschedule** (with Undo), or use the keyboard: ↑/↓, P, M and Delete. **Pause posting** stops everything until you
  resume. The rail's Schedule shows a red count of the posts that need you, and a toast says when one does.
- **Schedule in Exports.** A clip's panel has a **Schedule** box: TikTok, Shorts or Both, at the next free time or
  **Pick a time…**. A time that breaks your cap per day or your gap says why and can be kept anyway. **Schedule all**
  puts every clip not yet scheduled into the next free times, oldest first. The Posted column says when each clip goes
  out ("TikTok 9:00 PM", "Shorts Tue 5:30 PM"). Removing a scheduled clip asks first; Clear queue keeps scheduled clips.
- **Settings › Posting › Posting schedule.** For TikTok and for YouTube Shorts: **Post on a schedule**, the times
  (**Post at**), the days, **At most a day** and **At least apart**, with the next free times shown as you change them.
  Also **Keep the PC awake while a post is due**, what happens to **posts missed while Clip Radar was closed**, and
  **Also tell me on Discord** (your own webhook, told when a post needs you). Every setting explains itself on hover.
  Nothing posts until you turn a platform on and add times.
- **The notification area.** With posts scheduled, closing Clip Radar's window hides it next to the clock and it keeps
  posting; **Open Clip Radar** and **Quit** are on its icon's menu. If the icon can't be shown, closing asks first.
- **Open Clip Radar when Windows starts** (Settings › Posting schedule, off by default, also asked the first time you
  schedule): it opens by itself in the notification area when the PC starts, so posts after a restart still go out.

### If Clip Radar closes, any way at all
- Everything about the schedule is saved the moment it changes, so quitting, a crash, the process being killed or a
  power cut loses nothing: the posts, their times and offsets, Pause posting, what needs you and why, what was tried,
  and what was posted. Next time Clip Radar opens, it carries on by itself; missed posts move as above.
- **An upload that was cut off never posts twice.** If Post hadn't been pressed yet (each step of an upload is saved,
  the press before the click), the post goes again at the next chance, checked first. If it may have been pressed,
  Clip Radar looks for it on your profile: found, it's Posted (and its views are followed in Results); not found, or
  the profile can't be read, it waits under Needs you, saying it may have posted.
- A damaged schedule file is read from the copy kept beside it, or starts from the defaults, never an error.

### How a scheduled post goes
- 10 minutes before, Clip Radar checks you're still signed in, in its own browser window, without typing or pressing
  anything; if you weren't, once more 5 minutes later. Signed out twice: the post waits under Needs you and nothing is
  uploaded.
- At its time, give or take up to 4 minutes (so posts don't land on the same minute every day), it runs the same
  upload as Upload to TikTok or Upload to YouTube and presses Post (Publish, as Public and not made for kids). Your own
  Press Post for me setting isn't changed. One upload at a time: a post due while another upload runs waits for it.
- A failure before Post was pressed is tried once more 15 minutes later. After Post was pressed it's never tried again
  on its own: the clip may have gone out. A failed scheduled post doesn't open File Explorer or your browser.
- From 15 minutes before a post until it's done, Windows is kept awake (the screen can still turn off). Clip Radar
  doesn't wake a PC that's asleep.
- Posts missed while Clip Radar was closed (or the PC slept) move to the next free times, never all at once, and the
  Schedule screen says where they went; missed by more than a day, they wait for you. A post that was uploading when
  Clip Radar closed is never posted again on its own.
- Times are your PC's clock: a 6:30 PM post stays at 6:30 PM when the clocks change or you change time zone.
- A scheduled post's link and views are followed in Results like any other.

### Changed
- Upload to TikTok's job moved into `src/posting.py`, shared with scheduled posts (no change in what it does).
- New dependency: `pystray` (the notification-area icon; LGPL-3.0, used unchanged), which brings Pillow.

## [5.10.0] - 11/30/2026

Learning from views, phase 2 ([plan](docs/plans/learning-from-views.md)): a screen for how your posted clips did, and
finding the post of a clip you finished by hand.

### Added
- **Results**, a new screen after Exports. Every post Clip Radar tracks, newest first, with its views and how it did
  **against your usual**: "Better than 91%" means more views at 7 days than 91% of your last 60 posts on the same
  platform (each post is compared only with your own posts from before it, so a growing account is judged fairly).
  Tiles show your usual 7-day views on TikTok and on YouTube Shorts. Pick a post for its first week as a chart (with
  your usual as a dashed line) and as a table of views, likes and comments at 1 hour, 1 day, 3 days and 7 days, and
  what the moment had (where its title came from, its length, its signals, its grade). **Open post**, **Change link**
  and **Stop tracking** are there too. Filter by account, platform and how long ago it was posted; **Check now** reads
  what's due straight away.
- **Not enough posts yet:** until 20 posts have a week of views, Results shows how far along it is, and roughly when
  it'll get there at the pace you post. What's working, and ranking with views, come in later versions.
- **Finding a post you finished by hand.** A clip you posted yourself in TikTok Studio or YouTube Studio is looked for
  on your public profile (TikTok) or your channel's Shorts (YouTube) 30 minutes after it was handed over, then a few
  more times over 2 days, by its caption (or title), its length and when it went up. Clip Radar links it on its own
  only when exactly one post matches clearly; otherwise **Which post is it?** shows what it found, to pick with **This
  one**, or paste the link. It never signs in to do this.
- The rail's **Results** shows how many posted clips still need their link. Exports' **How it's doing** has **See in
  Results**. A post keeps its own copy of the clip's thumbnail, so it still shows after the project is cleaned up.

### Changed
- After Upload to TikTok, the new post's link is looked for among the first 9 posts on TikTok Studio's list instead
  of 6: up to 3 pinned posts come first there.

## [5.9.2] - 11/30/2026

### Fixed
- **A live recording's pieces could stay on disk after the stream was saved** (on Windows). When the stream ended
  while the song recogniser was still reading a piece, Windows wouldn't delete that open file, and Clip Radar tried
  only once, so the whole folder of pieces was left behind. It now tries again every 2 seconds for up to a minute,
  and says so in the log if they still can't go. This was also why a test of songs recognised while recording failed
  now and then on Windows.

## [5.9.1] - 11/30/2026

### Fixed
- **Reading a YouTube post's link has a working backup again.** YouTube Studio renamed the part of the page that
  holds a video's link, so the second of the two ways Clip Radar reads it after an upload stopped matching. The
  first way still worked, so links were still found. The backup now matches YouTube's current page and the old one,
  checked on a real YouTube Studio page.

## [5.9.0] - 11/30/2026

The first part of learning from views ([plan](docs/plans/learning-from-views.md), phase 1): Clip Radar now knows
where each posted clip went and collects its public numbers. Data takes weeks to build up, so this ships first;
what's working, and using it in ranking, come in later versions.

### Added
- **Views in Exports.** After you post a clip, Clip Radar reads its post's public view, like and comment counts on
  TikTok and YouTube after about 1 hour, 1 day, 3 days and 7 days, while it's open (missed readings are caught up
  when you open it, within each one's window). A new **Views** column shows the latest number, with "7 days",
  "2 days so far", "First check at 13:02" or **Link needed** under it; the clip's panel has **How it's doing**
  (views, likes and comments per platform, and Open post).
- **Where each clip went.** Upload to TikTok reads the new post's link from TikTok Studio's list of posts once TikTok
  confirms it; Upload to YouTube reads the video's link from YouTube Studio's dialog before Publish. A clip finished
  by hand gets **Links to the posts** in its panel, one box per platform (a TikTok clip has a YouTube Shorts box too),
  to paste the link into; **I didn't post it** stops asking and counts the clip as kept rather than posted.
  A campaign's "Link to your post" counts too, and links already pasted for campaigns are picked up once.
- **Settings › Posting › Views:** Check how my posts do (on by default), the accounts the posts are on with
  **Forget** for each and **Forget everything**, and **Check now**. Every setting explains itself on hover.

### How it reads, and what stays on this PC
- Public pages only, with yt-dlp (the standalone yt-dlp.exe first, which has what TikTok's pages need): never signed
  in, no cookies. One request at a time per site, at least 20 seconds apart and at most 60 an hour; a site that
  refuses three times in a row is left alone for a day, and Settings › Views says so. A post that reads as deleted or
  private is read again 6 hours later before that's believed.
- A renamed account stays one account (TikTok's and YouTube's own ids, not the handle), and old links keep working.
- The numbers are kept in `performance.json` in the data folder, with a copy of what the clip was (its streamer,
  signals, grade, length and where its title came from), so they outlive Exports' list. Nothing else leaves the PC.

## [5.8.8] - 11/30/2026

### Fixed
- **A video cleared from Export VOD's list came back after a restart** when it was also open in Moments: Clip
  Radar opened it again in Moments where you left off, and it showed up on Export VOD's list too. It now stays off
  that list until you open it again, on Export VOD or on Home.

## [5.8.7] - 11/30/2026

### Added
- **Clear list on Export VOD.** Takes every video off the list at once, after asking. Nothing is deleted: the files
  stay on this PC (under On this PC, to open again) with their music scans and flagged words. A video opened only to
  export is closed and isn't opened again next time; one open in Moments stays open there. A video with something
  running on it (a scan, a check, the export, an upload, or a Segments edit of it exporting) stays.
- **Clear list on Segments.** Deletes every edit and its segments at once, after asking. The videos and anything
  already exported stay on this PC; an edit exporting or being listened to right now stays.

## [5.8.6] - 11/30/2026

A clean-up pass over the whole project. Nothing you see in the app changes.

### Fixed
- **A test that never ran now runs on every change.** `tests/test_live_songs.py` (songs recognised while recording,
  5.8.0) wasn't listed in the build, so nothing checked it. It runs with the render tests, which have FFmpeg.
- **The export time check depended on the PC.** "A new size takes longer, and says why" passed on CI's 4-core
  runners and failed on a faster PC, where the picture of the 30 s test video is too small a share of the time for
  the reason to be said. It now uses the processor and the 4 cores the default speeds were measured on.
- **`songref.overlap_add` refuses frames that aren't a whole number of hops** instead of quietly leaving out the
  rest of each frame. Nothing calls it that way today; `voicekeep` (7680 / 1024) keeps its own loop, which is also
  faster for its few large frames (7 ms against 32 ms, measured).

### Removed
- **Code nothing used:** the `GET /api/vodexport/words` route and its schema (the Export VOD preview's captions read
  it, and they went in 5.1.2; the `POST` that listens for flagged words stays), `framing.read_frames`,
  `outcome.RESULTS`, `titles.NEUTRAL_HOOKS`, `vodexport.CAPTION_MODES` and `vodexport._int`, and `lineAt` in the
  Segments screen.
- **`web/tsconfig.tsbuildinfo`** from the repository. It's a TypeScript build file that hadn't changed since the
  Review screen was ported, and it's ignored now.

### Changed
- `docs/plans/README.md` says where each plan stands: hardening is done (phases 1 to 6), and the efficiency audit's
  phase 1 report is out. Two comments in `render.py` pointed at the old page's `app.js`, removed in 4.43.0.

### Tests
- `tests/test_ci_coverage.py`: every `tests/test_*.py` is run by a workflow, and every test a workflow runs exists.
- `tests/test_api_contract.py`: `docs/api-routes.md` matches the routes in `routes.py`, and the unused `GET` route
  stays gone.
- `tests/test_songref.py`: `overlap_add` matches adding the frames one by one, and refuses uneven frames.

## [5.8.5] - 11/29/2026

### Changed
- **Spell check everywhere you write something people will read.** The YouTube title and description in Exports
  (the YouTube edit and the Short), Export VOD's YouTube title and description, and the part names, segment names,
  style and watermark names, campaign notes and Settings › YouTube's defaults now get the app window's red
  underlines. The YouTube titles and descriptions also suggest the quick fixes as you type ("dont → don't",
  Fix spelling), like the TikTok caption and Moments' titles already did. Links, channel names, file paths, the
  word lists and the search box are left unchecked: a red line under `twitch.tv/name` is just noise.
- **Exports: the selected clip stays in view while you scroll the list.** The preview and its buttons sit still on
  the right; when they're taller than the window they scroll on their own.

### Tests
- `web/src/features/exports/spellcheck.test.tsx`: the YouTube title and description are spellchecked and Fix spelling
  works; the preview is sticky, scrolls on its own, and doesn't shrink the video to nothing.

## [5.8.4] - 11/29/2026

Checked on a Windows test PC (issue 139): `docs/audits/local-audit-2026-11-29.md`.

### Fixed
- **The song eraser on the processor was twice as slow as it needed to be on a busy PC.** 5.7.5 had its threads spin
  while waiting for the model's next step, timed on an idle 4-core machine. With anything else running (here: two live
  streams recording), a thread below normal priority gets paused and the others spin waiting for it: 116 s for each 10 s
  of song on the test CPU, against 55 s without spinning. The processor runs the song eraser just when the PC is busy
  (a game holding the graphics card, with Automatic), so it now waits without spinning, still on every core.

### Changed
- **The YouTube check says in the export's log when it starts** (and on how much sound) **and how long it took.** One
  export here logged nothing for the check at all, so whether it ran couldn't be told afterwards.
- **Export VOD's Original size says how long a copy takes:** a few minutes for each hour of stream (it said "minutes even
  for a long stream"; 4 hours took 7 to 12 minutes here, from and to a hard drive).
- **More settings explained on hover** (DESIGN.md): each Layout (Cam + game, Whole frame, Cam only, Blur fit, Square blur)
  and each How many clips (live, and each target in Home › Targets) says what it does.

### Tests
- `tests/test_eraser_gpu.py`: on the processor, every core and no spinning.
- `tests/test_vodexport.py`: the YouTube check's start and its time in the export's log.
- `web/src/components/Tip.test.tsx`: every layout and How many clips option carries its explanation.

## [5.8.3] - 11/29/2026

### Added
- **Press Post for me on YouTube** (Exports, beside Upload to YouTube, for a clip's YouTube edit, a TikTok clip going up
  as a Short and each exported segment), like TikTok's. On, Clip Radar chooses Public and "No, it's not made for kids",
  then presses Publish, so the Short goes out instead of staying a draft. It's the same setting as Settings › YouTube's
  (now called Press Post for me there too); with it off, that page's choices are used and you press Publish.

### Fixed
- **Publish is only pressed once YouTube shows it's set.** Clip Radar now checks that "not made for kids" and the
  visibility really are chosen on YouTube's page, and tries a click YouTube didn't take again. Before, a click
  YouTube didn't take was counted as done, and the video could be left as a draft. If who it's for still isn't
  chosen, Publish isn't pressed, and the upload says what's left to do. It also waits up to 30 s (was 10 s) for
  YouTube to ask who the video is for.
- **The YouTube check's time estimate was hours too long.** Export VOD said 7 to 10 hours for checking YouTube won't
  still hear the songs. It used a speed timed before 5.7.8, when the check ran the song eraser model over every
  sample, and then added the model's time again on top. The check's whole time is now kept under a new name, with or
  without the model, and the old speed isn't read. For 4 h 21 min of song on the AMD GPU, the estimate is now about 40 minutes (not yet timed on a real export).

### Changed
- **The YouTube check is quicker.** Each sample goes to Shazam as soon as the model has pulled the music out of it,
  while the model goes on to the next one. Before, the model stopped and waited for Shazam's answers every ten samples.
- **Recognise songs is quicker.** Every music stretch is first heard as it is, three at a time, so most songs are
  named in minutes. Only the stretches Shazam didn't recognise then go through the song eraser model: two samples
  each, one model run per sample. Before, it was up to four samples, two runs each, in between the other stretches'
  requests, which held them all up behind the model.

### Tests
- `tests/test_song_speed.py`: the YouTube check's model and Shazam side by side; recognising in two rounds, every
  stretch as it is before the model runs, and the model only for the ones not named.
- `tests/test_export_eta.py`: an old YouTube check speed isn't read, the model isn't counted twice, and the check's
  own time is used once it has been measured on this PC (kept apart with and without the model).
- `tests/test_youtube_auto.py`: the fake YouTube page's choices show when they're chosen, and when YouTube doesn't
  take who it's for, Publish isn't pressed.
- `tests/test_youtube_clips.py`: Press Post for me uploads as public and not made for kids, whatever is set.
- `web/src/features/exports/ExportsView.test.tsx`: Press Post for me beside a Short's Upload to YouTube, saved to
  Settings › YouTube.

## [5.8.2] - 11/29/2026

### Fixed
- **A clip uploaded as a YouTube Short is called by the caption you wrote, not by the title on its cover.** A
  TikTok clip goes to YouTube as a Short, and Settings › YouTube's title (`{title}`) was filled with the clip's
  title on the video: the short yellow hook burned onto the picture ("LOL", "OME"), which became the Short's name.
  `{title}` is now the clip's post caption without its hashtags ("Jason blitz the whole lobby in Valorant"), and the title
  on the video only when the caption is just hashtags or empty. A title you type in Exports' YouTube Shorts box
  still wins, and the YouTube edit (16:9, with no title card) keeps the title you gave it.

## [5.8.1] - 11/29/2026

### Fixed
- **A saved stream opens with the moments found while it was live.** With Save the whole stream on, the stream
  was saved as one video with a project of its own, so opening it from Recent found its moments again from scratch,
  and the moments you had reviewed while it was live couldn't be opened once the session was gone. Each moment is
  now kept in the session's folder (`moments.json`) as it's found and as you change it. The first time the saved
  stream is opened, those moments become its clips, at their place in the stream: kept, skipped, trimmed and titled
  as you left them. If the disk filled up and the saved stream stops early, a moment past its end is left out and
  one running past it is cut short there (a moment you kept stays while any of it is left; another needs 5 seconds).
  Captions are heard again, since their timings were for the moment's own short video. Streams
  recorded before 5.8.1 didn't keep this, so they open as before.

### Changed
- **Dates are written the American way.** A saved stream is named "name stream 11/21/2026 8:15 PM" (its file
  "name stream 11-21-2026 8-15 PM.mp4", since a file name can't hold "/"), a live session's folder starts with
  the month, the `{date}` file name field gives 11-21-2026, and the dates in Settings and Exports read month first
  whatever the PC's language. Changelog dates are month first from this version on.

### Tests
- `tests/test_live_moments.py` (also run by CI): each moment placed in the stream (with a trim made while live),
  moments past the end of a stream that stopped early, what carries over
  and what doesn't, kept for the whole session as one moment changes, a saved stream opening with its live
  moments, and the American dates.
- `tests/test_autopilot.py`: the session's end goes through `live_glue._session_ended`, which still calls
  `autopilot.session_ended`.

## [5.8.0] - 2026-11-25

### Added
- **Recognise songs while recording** (Home › Live stream, and each target's settings in Home › Targets; on by
  default, and only with Save the whole stream). While a stream records, each music stretch is recognised as soon as
  it ends, or once it has played for a minute: a few 12-second samples go to Shazam, and the song's recording is
  found on YouTube, in the background. When the stream is saved, it opens in Export VOD with its songs already named,
  so Erase song can take each recording out without the Recognise songs step first. The song eraser model isn't run
  while recording (it would compete with the recording for the processor); a song it would have been needed for is
  recognised in Export VOD as before. The live session's header counts the songs named so far.

### Changed
- **A saved stream opens in Export VOD with its copyright scan already done.** The live session already ran the sound
  model on everything it recorded (for laughter), and that model hears music too. The music it heard is now saved
  with the stream as its copyright scan, so Export VOD doesn't listen to the whole stream again. This needs the sound
  model (Settings › Downloads and tools), and doesn't depend on the new setting.

### Fixed
- **A refused request could lose its answer on Windows.** A request whose body isn't JSON is refused (415), but its body
  was left unread, and closing a connection with unread data resets it on Windows, so the refusal could arrive as a
  broken connection instead. The body is now read before the answer.

### Tests
- `tests/test_live_songs.py`: when a stretch is recognised (over, or a minute in), only once, without the eraser model,
  from the recorded pieces and then the saved stream; the scan saved with the stream, with its songs; a scan made in
  Export VOD meanwhile isn't overwritten; the setting reaches the session.
- `tests/test_targets.py`, `TargetsCard.test.tsx`, `ReviewView.test.tsx`: the setting on targets, and the song count.
- `tests/test_studio_handoff.py` waits for Press Post for me to be saved before uploading, instead of a fixed 400 ms
  that a slow test machine could miss.

## [5.7.8] - 2026-11-22

### Fixed
- **"The song eraser failed ('erase')", and hours of talking muted.** When a recognised song's recording wasn't
  heard in some parts, the export handed those parts to the song eraser, a step it hadn't planned on. The time
  estimate (5.7.4) took the step on without starting its progress, so the eraser's first move failed, and every
  one of those stretches was muted instead, the talking with it: 325 stretches in one export here. Since 5.7.4, on
  any export where the recognised songs didn't line up everywhere. The eraser now runs on them, and its time is
  counted at the graphics card's speed when it runs there.
- **Exports with a lot of music took hours longer than they needed to (Segments up to 5 hours).** The check that
  YouTube won't still hear the songs ran the song eraser model over all the erased music a second time, to pull out
  what was left of it, so it took as long as erasing it did. On a stream with music throughout (4 h 51 min of it on
  one of yours), that was about 2.5 hours more on the graphics card, and over 8 hours on the processor.
  - Now the model goes over one 12 s sample in four, and every sample either side of one where a song is still
    heard, outward until one isn't, and either side of one Shazam knew as it was. A song left recognisable for 48 s
    in a row is always found, and all of it is muted, as before.
  - Each sample is one run of the model, not two.
  - About a quarter of the time it took. The export's time estimate counts it that way. Timed on a stream's music:
    2 minutes of it took 702 s, now 161 s.
- **The YouTube check could wait hours for Shazam.** With Shazam not answering at all (no network, or it changed),
  each 12 s sample waited 30 s for nothing: about 4 hours over a stream with music throughout. It now gives up after
  6 requests with no answer and none answered, and the export says the check couldn't run.

### Tests
- `tests/test_export_eta.py`: a step that turns up partway, or is set on the plan alone, moves without failing.
- `tests/test_song_speed.py`:
  - an hour of erased music with nothing left pulls out a quarter of the samples;
  - a minute still recognisable in ten is found whole, without pulling out the rest;
  - beside a sample recognised as it is, the quieter rest of the song is found;
  - every four samples in a row hold one that's probed, for short runs and the end of a run too.

## [5.7.7] - 2026-11-22

### Fixed
- **Two Export VODs of the same stream spoiled each other's song removal.** While taking the recognised songs out,
  each export kept its cleaned sound in a file named only by Clip Radar's process, in a folder every export of that
  stream shares. So two exports at once used the same file, and the first to finish deleted it while the other was
  still reading: "No such file or directory: known_..._0.f32". The export then fell back to the song eraser model for
  every song, hours longer. Each export now keeps its own files.

### Tests
- `tests/test_songref.py`: two exports into one folder never share a temporary file.

## [5.7.6] - 2026-11-22

### Fixed
- **An Export VOD stuck for good.** Three places could wait forever, with Stop doing nothing:
  - **A run of the song eraser's model that never came back.** Each 10 s block is one call into the model that can't
    be interrupted. A graphics driver that wedges partway (5.7.5 put the model on the graphics card), or a processor
    run stuck behind it, held the export at the same percent for good. Each block is now given up on after 3 minutes,
    or 8 times as long as a block usually takes here if that's longer. On the graphics card, that block and the rest
    are done on the processor, and the export says the card stopped responding. On the processor, those stretches are
    muted instead (as with any song eraser failure since 5.7.1), so the export still finishes.
  - **Setting the model up on the graphics card, or testing it the first time.** Both are given up on after 90 s, and
    the processor is used.
  - **Getting a recognised song's recording from YouTube** (yt-dlp) had no network time limit: a stalled connection
    held the export. It now gives up after 30 s without data, with a few retries, and the eraser model does that song.
- **The first time the song eraser runs**, the graphics card is tried, which can take a minute or two with the bar
  standing still. The export now says so ("Trying the song eraser on the graphics card"), so it doesn't look stuck.

### Tests
- `tests/test_eraser_gpu.py`:
  - a block that never comes back on the card is redone on the processor within seconds, and said;
  - one that never comes back on the processor is given up on;
  - a card that wedges while the model is set up on it isn't used;
  - the export is told before the card is tried, and not when you chose the CPU.

## [5.7.5] - 2026-11-22

### Added
- **The song eraser on the graphics card: NVIDIA, AMD and Intel.** It ran on the processor only, the slowest part of
  an export by far (about 45 s for each 10 s of song on 4 cores), with the graphics card idle. It now runs through
  DirectML, Windows' own way to run models on any DirectX 12 card, the way Whisper uses AMD and Intel cards through
  Vulkan.
  - **Tried once for each card:** one block timed and its numbers checked. It's used only if it works and is quicker
    than the processor, and the choice is kept for that card. A PC with two cards (a laptop's built-in one and a
    dedicated one) uses the faster.
  - **Settings › Performance › "runs on"** (Automatic, Graphics card, CPU) is the song eraser's choice too. Automatic
    leaves the card alone while a game has it busy. Settings says where the song eraser runs and why.
  - **A card that stops partway** (a driver reset, out of memory) hands over to the processor without losing the
    export, and the export says so.
  - The export's time estimate uses the card's speed.
- **Settings explain themselves.** Rest the pointer on a setting (or give it the keyboard's focus) and a short line says
  what it does and what it costs:
  - **Export VOD:** Size, Quality (Fast, Balanced, Best), Flagged words (Mute, Bleep), each music action, Find
    segments' lengths.
  - **Segments:** how the segments are exported, Size, Quality.
  - **Settings › Performance:** renders, downloads and live streams at once; Keep the PC responsive or Finish
    faster; where Whisper and the song eraser run.

  From now on every setting whose effect isn't obvious gets one (DESIGN.md).

### Changed
- **The song eraser uses the whole processor when it runs there.** It used one core fewer than the PC has, and its
  threads went to sleep between the model's steps: 2.2 of 4 cores busy. Now it uses every core and keeps them busy:
  3.9 of 4, 41.3 s a block instead of 51.8 s (measured on 4 cores). With Keep the PC responsive it still runs below
  normal priority, so whatever you're doing goes first.
- **Builds use ONNX Runtime's DirectML build** in place of the plain one (CI, `build_exe.bat`, `install.bat`). It runs
  everything else exactly as before on the processor (the music scan, face framing), and CI checks it's the one built.

### Tests
- `tests/test_eraser_gpu.py` (new, in CI). With ONNX Runtime and the card stood in for, it checks:
  - **Placement:** a quicker AMD card used, and the choice kept; a slower card not used unless you chose it; the CPU
    when you chose it; a card that gives broken numbers, a busy one, and a copy without DirectML all left alone.
  - **Failure partway:** a card that fails mid-export hands over to the processor, says so, and isn't tried again.
  - **Settings:** says where it runs and why.
- `src/components/Tip.test.tsx`: each option's explanation goes with it and is read out with it, and a "?" for a
  setting without one.

## [5.7.4] - 2026-11-22

### Added
- **How long an export will take, and what's holding it back.** Export VOD and Segments now say how long an export will
  take before you press Export, with what you've chosen, and update it as you change the size, quality or music.
  While it runs, the time left and a short line on what that rests on (typical speeds until this PC has exported
  something, then this PC's own), and anything notable that makes it slower than it could be:
  - **The picture made again when it could be copied**, with how long copying would take instead (Size: Source).
  - **A picture that can't be copied** (a VP9 or AV1 download), so every frame is made again.
  - **No graphics card encoder**, so the picture is made on the processor.
  - **Songs going through the song eraser model**, the slowest part, and how long they take.
  - **The YouTube check**, and that it can be turned off.
  - **A step going much slower than this PC usually does** (another program using the processor, the graphics card
    or the drive, or the PC short of memory), noticed while it runs.
- **Exports (clips) say it too.** Under the queue: what the time left rests on, and anything notable: clips made on
  the processor with no graphics card encoder, one clip at a time on a PC that could do more (Settings ›
  Performance), or clips waiting because the PC is short of memory.

### Changed
- **The time left is right, and the bar moves at an even pace.** Before, the time left came only from how fast the bar
  had been moving, and the bar's parts were fixed shares that didn't match where the time goes. Erasing an hour of
  songs is most of an export, but it got a quarter of the bar, so the estimate was off by hours and jumped at each
  step. Each step is now planned from this PC's own measured speed, its time left follows its own speed as it runs,
  steps that run side by side count once (the longer one), and the bar shows the share of the time that has gone.
  Each export's speeds are kept for the next estimate (`export_speeds.json` in the data folder).

### Tests
- `tests/test_export_eta.py` (new, in CI):
  - **The plan:** minutes for a copy and hours when the picture is made again, each held-back reason said when it
    matters, the picture and songs made side by side taking less time, and this PC's own speeds used once there are
    some.
  - **The tracker:** time left from each step's own speed, steps side by side counted once, Segments' two at a time,
    the bar only moving forward, and a slow step said.
  - **The screens' data:** Export VOD's and Segments' estimate before starting, and the time left, what it rests on
    and what's holding it back sent while exporting.
- `VodExportView.test.tsx`: the estimate and held-back reasons before an export, and the time left and why during one.

## [5.7.3] - 2026-11-22

### Fixed
- **Songs still left in exported VODs.** Three reasons, each fixed:
  - **Songs found after you changed the music list were left out.** Once you changed anything in Export VOD's
    music list (one action pressed was enough), the export used your list as it was. The songs Recognise the songs
    and Look for songs everywhere found after that went into the scan but never into your list, and stayed in the
    video. Segments did the same. Now your list is kept as you set it, and every stretch the scan gains that your
    list doesn't cover is added to it.
  - **Look for songs everywhere only ran when its button was pressed**, and the songs the music scan can't hear
    (quiet under talking) are most of what YouTube still catches. The music scan now does it every time, after
    recognising the songs: every song heard anywhere is found everywhere it plays and erased.
  - **A stretch the scan was unsure about, with nobody talking, started as Keep.** With the song eraser it now starts
    as Erase song: the eraser keeps the talking and the game's sound, so a stretch that wasn't music loses nothing.

### Changed
- **Export VOD and Segments use the whole PC.**
  - **Every core.** The picture was made with one core left free (Settings › Performance › Keep the PC responsive).
    Exports now use them all, still below normal priority with that setting on, so whatever you're doing still goes
    first. Measured on 4 cores: 51 s to 42 s for 90 s of 1080p60 made at 720p.
  - **The picture made while the songs are erased**, not after. The two ran one after the other, the CPU half idle
    through each. The picture is made at the same time, then the finished sound is put on it without making the
    picture again.
  - **A long video's picture in pieces side by side**: 2 on 4 to 7 cores, 3 on 8 to 15, 4 on 16 or more. One FFmpeg
    can't keep every core busy (its decoding and filters run on few of them): two halves side by side took 12.5 s
    where one FFmpeg took 15.0 s on 4 cores, and the gap grows with the cores. Each piece is an exact number of
    frames, so not one frame is lost or doubled, and the sound stays in step: a beep and a flash made together
    still land within a frame of each other at the end.
  - **Segments made two at a time**, across all the segments of an export. Each file is joined as soon as its parts
    are made, and the bar adds up every part's progress. The song eraser runs on one part at a time (two side by side
    were measured no faster, with twice the memory), and the other part's picture goes on being made meanwhile.
- Settings › Performance says that exports use every core either way.

### Tests
- `tests/test_vodexport.py`: an export made in pieces while a song is erased, with every frame there and none twice,
  the song erased and no pieces left; a flash and a beep within a frame of each other after an export made in pieces;
  a scan that recognises the songs and looks for them everywhere on its own; Segments using a stretch the scan
  gained after your list was set, and not one your list covers; a weak detection erased with the song eraser.
- `tests/test_segments.py`: stretches made two at a time, each segment whole and in order, the bar only forward.
- `VodExportView.test.tsx`: songs found after you changed the list are in the export, with what you set kept.
  `spans.test.ts`: a stretch covered by your list.

## [5.7.2] - 2026-11-21

### Fixed
- **The songs and music steps stuck at a percent.** Seen as the bar sitting still for minutes, or for good:
  - **Erase song sat at 99%** after the last song while the rest of a long VOD's sound was read and written (the bar
    only went as far as the last song). It now covers the whole sound track, mostly the songs being erased, since
    they're most of the time.
  - **A recognised song's erase sat at 90%** through its last pass over the whole sound. That pass moves the bar now.
  - **Recognise the songs sat on one stretch** for as long as its tries took (up to eight Shazam requests). The bar
    moves with each request now.
  - **A stalled FFmpeg held the music scan, Erase song or a recognised song's erase at one percent for good**, and
    Stop did nothing (Stop was only checked between reads). Each is now watched from the side: Stop ends it at once,
    and a read that has waited 2 minutes ends it and says so. Time spent erasing between reads doesn't count, however
    long a block takes.
  - Reading a few seconds of a video's sound (to recognise a song, or check it) can't wait for good either.

### Changed
- **The songs and music steps are faster.** Measured on a 20-minute video on 4 cores, with Shazam answering in a
  second:
  - **Look for songs everywhere:** 62 s to 22 s. Shazam is asked three samples at a time instead of one by one.
  - **Check YouTube won't still hear them:** 225 s to 117 s. The samples go to Shazam three at a time, and the
    music is pulled out from under the talking only for the samples that aren't recognised as they are, a run of
    them in one pass of the model (it was two passes for every 12-second sample).
  - **Recognise the songs:** 120 s to 86 s. Stretches are recognised three at a time, and the slow model pass runs
    only when the sample as it is isn't recognised.
  - **Taking a recognised song out:** 40 s to 22 s for two 3-minute songs. The fit is worked out faster (the same
    result), two pieces at a time.
  - **Finding a recognised song everywhere it plays:** 9.3 s to 4.8 s. The sound is read once straight through
    (it was a new FFmpeg for every 50 seconds), and the recording's transform is worked out once.
- **The song eraser holds about 3 GB instead of 5** while it works (measured), at the same speed, so a PC with 16 GB
  isn't pushed into swapping, which is what makes the whole PC crawl. The model itself is the time it takes (about 45
  s for each 10 s of song on 4 cores here); running it on several blocks at once was measured and wasn't faster.

### Tests
- `tests/test_song_speed.py` (new, in CI): Stop and a hang caught on a tool that has gone quiet, and time spent
  working not taken for a hang; Shazam asked a few at a time, in order, faster, and stopped; no model pass for a sample
  recognised as it is, and one pass for a run of samples in the YouTube check; the fit the same as 5.7.1's and faster;
  Erase song's and a recognised song's bar moving to the end of the sound track; the whole-video search reading the
  sound once and still finding the song.

## [5.7.1] - 2026-11-21

### Fixed
- **Segments out of step on recordings that don't start at 0.** On a video whose timestamps start late (an OBS .ts
  or .flv, a stream recorded from the middle), Segments started each copied picture on the wrong frame: the
  keyframes were read in the file's own timestamps and used as the video's times. The picture came out up to a
  second or two off from the sound (0.65 s measured on a recording starting at 11 s). The keyframes are now in the
  video's own time, and rounded up to the millisecond, never down: a start a hair before a keyframe copied from the
  one two seconds earlier.
- **An Export VOD or a Segments join stuck at the same percent for good, with Stop doing nothing.** The copy of the
  picture and the joining of segments only checked for Stop when FFmpeg printed a line, and nothing checked whether
  it was stuck. Both are now watched from the side: Stop stops them at once, and an FFmpeg that says nothing for 90
  seconds, or whose position doesn't move for 2 minutes, is stopped and the export says so.
- **One step failing threw away the whole export.** Each one now has a way through, and the export says what
  happened:
  - **A copied picture that fails or comes out wrong** (FFmpeg refusing a source whose timestamps jump, or a copy
    cut short) is made again the slow way instead of failing.
  - **The song eraser failing** (a graphics card driver resetting, out of memory) mutes its stretches instead, so
    YouTube still won't catch them.
  - **Taking a recognised song out failing** hands its stretches to the eraser model, or mutes them without it.
    Parts where the recording wasn't heard are muted too when there's no eraser model, rather than left as they
    were with the song still in.
  - **The check that YouTube won't still hear the songs** failing no longer fails the export; the songs are still
    erased.
  - **A Segments join that comes out short or without its sound** is made into one video again.
  - A full disk still stops the export, with that said: making it another way would fail the same.
- **Every warning shown.** An export with more than one thing to say showed only the last one; now it shows them all.
- **Not enough room for the sound being made again** is said before the songs are erased, not an hour into it.
- **A segments export failing over another export's leftover files** being cleaned up at the same moment.
- Many hundreds of segments no longer make a keyframe lookup Windows refuses (too long a command line), and a
  lookup that fails or takes too long makes those segments the slow way instead of failing the export.

### Changed
- **Every whole video saved in Exported VODs.** A live stream saved with Save the whole stream went into the
  Downloads location as a `vod.mp4` in a folder of its own, not where Export VOD saves. It's now saved in Settings ›
  Storage › Exported VODs too, named after the stream and when it started ("name stream 2026-11-21 20-15.mp4"), and
  the room for it is checked on that disk before the stream starts. It still opens in Export VOD and Segments with
  its scan and music kept. Streams saved before stay where they are.
- An exported VOD, a segment and a joined edit are checked when they're made: there, readable, as long as asked,
  with sound when the video has it. A copy that isn't is made again the slow way; anything else says so.
- Two song recordings left behind by a test run (10 MB) taken out of the source, and the folder they were in ignored.

### Tests
- `tests/test_vodexport.py`: an eraser, a recognised-song erase and the YouTube check that fail, each giving a
  finished export muted or erased where it should be and saying so; a copy that comes out short and one FFmpeg
  refuses, both made again in full; a full disk said, not retried; Stop and the stall checks on an FFmpeg that hangs
  silent or keeps reporting the same place; a .ts recording starting at 11 s, its keyframes in the video's time and
  a segment copied from one with the picture and sound starting together.
- `tests/test_segments.py`: a join that comes out wrong made again, and one still wrong kept and warned about.

## [5.7.0] - 2026-11-20

### Added
- **Exports YouTube doesn't catch.** YouTube was still claiming songs in exports. The usual reasons: a song the
  music scan never heard (quiet under talking), the ends of a song past its stretch, a song played again later, and
  songs only the eraser model took out. Three things make sure those go too:
  - **Every place a recognised song plays.** Once a song is recognised, the whole video is searched for its
    recording (about a minute an hour of video), and every place it plays becomes an Erase song stretch: under
    talking, past the stretch's edges, played again later. Runs with Recognise the songs, by itself.
  - **Look for songs everywhere** (Export VOD, under the scan): listens to the whole video, a 12-second sample every
    30 seconds, not only where the music scan heard music. Every song it hears is found everywhere it plays and
    added. A few minutes an hour of video.
  - **Check YouTube won't still hear them** (on by default): after erasing, every song stretch is listened to again,
    as it is and with whatever is left of the music pulled out from under the talking (YouTube hears music under
    talking better than plain Shazam does). Anything still recognisable is muted in those seconds, and the export
    says where. Measured: after taking the recording out, Shazam recognised the song in 0 of 5 samples, against 4
    of 5 before.

### Tests
- A recognised song found everywhere it plays, quiet under talking too, and not where another song plays; the
  music scan's stretches getting the places it missed, with no overlaps; still-recognisable samples found; an
  export where a song is still recognised after erasing comes out muted there and says so, and without the check
  it doesn't. Export VOD's Look for songs everywhere and the check sent with the export.

## [5.6.0] - 2026-11-20

### Added
- **No captions and No watermark in Moments.** Two buttons under the clip's preview take the captions or your
  watermark off the clip you're on, without changing your style for the others. The preview shows it at once,
  Keep and render makes it that way, and it's kept with the clip (Undo puts it back). With YouTube too on, the
  YouTube edit follows the TikTok one until you press them for it, so one can have captions and the other not.
  Flagged words are still muted or bleeped in a clip without captions.

### Tests
- The buttons pressed for the clip on screen, saved with it and sent when it renders, the next clip unchanged;
  the YouTube edit following the TikTok one until changed for it; a clip queued with them rendered without
  captions and without the watermark while the others keep both (`tests/test_youtube_clips.py`).

## [5.5.0] - 2026-11-20

### Added
- **Targets: streamers clipped as soon as they go live.** A third box on Home, under Past broadcast and Live
  stream. Add a Twitch channel (a name or twitch.tv/name) or a YouTube channel (youtube.com/@name), and Clip Radar
  watches them for you: the moment one goes live, it starts clipping them on its own, and starts again on their
  next stream.
  - Each target has its own live clipping settings: Hands-free or Review each clip, how many clips, stream type,
    lowest score, clip length, and **Save the whole stream** (the full recording saved as one video when the stream
    ends, ready in Export VOD). A new one starts with the settings Live stream is on.
  - Your render style, captions model and the rest come from what you use now, brought up to date each time Home
    opens.
  - Each shows what's going on: offline, live and being clipped (with **Open** to watch its moments), or why it
    isn't (switched off, no free slot). A **Watch** switch turns one off without removing it.
  - Watching costs almost nothing: every Twitch target is asked about in one request a minute, each YouTube target
    every three minutes. A target that isn't live takes no slot under Settings › Performance › Live streams at
    once; one that goes live with no free slot says so and starts as soon as one frees up.
  - Stop on a target's session stops it for that stream; it's clipped again on their next one.
  - Clip Radar has to be open (it can sit in the background) for its targets to be watched.
- **You can see when the full stream is being saved.** With Save the whole stream on, a red **REC · Saving the
  full stream** badge shows on the stream in Home › Running now, on its live session's page and on its target, and
  the status bar at the bottom of every screen says "Recording … · saving the full stream" with a red dot. After the
  stream it says when the recording is being joined into one video and when it's saved, and warns if it stopped
  saving because the disk was nearly full.

### Tests
- `tests/test_targets.py` (new, in CI): what can be a target; the list kept with its settings; with Twitch's and
  YouTube's answers made up, an offline target starts nothing, a live one starts clipping once with its own
  settings, stopped by you not again that stream but on the next, a stream that just ended not restarted from an
  out-of-date answer, no free slot said and started when one frees up, a switched-off one never; and the routes.
- The REC badge for every state of the recording; Running now and the status bar showing it only for a stream
  being saved.
- Home's Targets box: the list with what's going on and Open, adding with the Live stream settings and your style,
  a channel it can't watch, switching one off and changing its settings, every target brought up to date.

## [5.4.3] - 2026-11-20

### Fixed
- **A clip render frozen partway (at 95% on a clip from X) while the PC stuttered.** FFmpeg reports its progress
  twice a second even when it's stuck, the same position each time, and Clip Radar took those reports as signs of
  life: a frozen render was never stopped. A render is now stuck when its position stops moving for 45 seconds:
  FFmpeg is stopped and the clip made again.
  - When it froze while decoding the video on the graphics card (the likeliest cause with a video like that X one,
    1280x720 at 60 fps with an unusual 9 MHz clock in the file), it's made again decoding on the processor, and
    the graphics card isn't asked to decode again this session: a driver that wedges is also what made the whole
    PC stutter.
  - The clip's details say how far it got before it was stopped.

## [5.4.2] - 2026-11-19

### Fixed
- **A clip render that sat at 100% and never finished.** Once a clip's last frame was made, nothing stopped FFmpeg
  if it then didn't finish the file (a graphics-card encoder that hangs while finishing, seen on a clip from X),
  or if it kept making video past the clip's end: the bar sat at 100%, every core busy, and the stall check never
  fired because FFmpeg kept reporting progress.
  - 45 seconds after the last frame, FFmpeg is stopped and the clip made again on the CPU (the graphics card is
    left out for the rest of the session if it fails again), without first retrying the decoding.
  - A render still going far past the clip's end is stopped too, not left to run.
  - Either one says what happened in Exports › the clip › details.
- **The whole PC stuttering while a clip was made.** Only the render's FFmpeg ran below normal priority. Captions
  (Whisper), finding the face, the music scan, the song eraser and the checks after each render ran at normal
  priority on most of the cores, and games, the browser and Windows itself had to fight Clip Radar for them. With
  Settings › Performance on **Keep the PC responsive** (the default), all of Clip Radar's background work now runs
  below normal, so whatever you're doing goes first; Clip Radar's own window stays at normal priority. **Finish
  faster** runs it all at normal, as before.

### Tests
- `tests/test_priority.py` (new, in CI on Windows): Clip Radar at normal priority until a background job starts,
  the job and what starts after it below normal, Finish faster putting it back.

## [5.4.1] - 2026-11-19

### Fixed
- **An export stuck at 100% while the PC crawled.** The end of Export VOD and Segments did slow work with the bar
  full and nothing said, at full speed on every core and the disk:
  - **The file was written a second time.** Every export asked FFmpeg to put the file's index at the front
    (+faststart), which it does by rewriting the whole file once it's made: for a VOD, gigabytes and minutes of the
    disk flat out, with the bar at 100%. An export longer than 10 minutes now skips it (YouTube and players take
    the file either way); clips are unchanged.
  - **Joining segments ran blind.** Joining the parts of a Segments export showed no progress and couldn't be
    stopped, and when the parts wouldn't join as they were, the whole video was quietly made again: as long as
    the export itself, every core busy, at 100%. Now the bar moves, Stop works, it says when it has to make the
    parts again, and it runs at the render priority.
  - **A copy across drives at the end.** Segments' parts were made in the temp folder and the finished video
    copied to the Segments folder, gigabytes at a time when that's on another drive. The parts are now made in a
    hidden folder next to where the video ends up, so the end is a rename. Parts left by an export Clip Radar was
    closed during are cleared later.
  - **Export VOD's FFmpeg ran at full priority.** It now uses Settings › Performance's priority, like clip renders
    (below normal on "Keep the PC responsive", so what you're doing goes first).
  - **The song eraser busy-waited.** Its threads spun on every core but one even between blocks; they now wait
    idle. Same speed, measured.
  - **Taking a known song out held the whole stretch in memory** (a 30-minute stretch, gigabytes). It now works
    about four minutes at a time and keeps the result on disk: about 200 MB however long the stretch, with the
    same result.

### Tests
- `tests/test_segments.py`: a long export isn't written twice, a short one still is; joining moves the bar and
  Stop stops it; the parts folder is gone when the export is done.
- `tests/test_songref.py`: a stretch cleaned block by block comes out as in one go (within 1 dB), its temporary
  files deleted.

## [5.4.0] - 2026-11-19

### Added
- **Edit the YouTube clip the way you edit the main one.** With **YouTube too** on in Moments, an **Editing: TikTok
  edit | YouTube edit** switch sits above the tabs. Pick **YouTube edit** and the whole editor works on the YouTube
  video: the preview shows it 16:9, and everything you change there is for YouTube only.
  - **Its own cut:** trim it longer or shorter than the TikTok clip (the buttons, I and O, dragging on the
    timeline, Undo and Redo). **Restore original cut** goes back to the TikTok edit's cut.
  - **Its own title and description:** the YouTube title and description it uploads with (Exports › Upload to
    YouTube and Open YouTube Studio use them). Left empty, Settings › YouTube's templates fill them in, as before.
  - **Its own volume and captions:** fix a caption line for YouTube without changing the TikTok one.
  - **Its own Text and Layout:** caption and title style, layout (whole frame, blur fit, cam only, cam + game,
    follow the face, punch-in) for the YouTube edit, over the TikTok edit's settings. The shape is always 16:9.
  - Anything you haven't changed for YouTube follows the TikTok edit, so a moment you don't touch comes out as in
    5.1. The YouTube edit is saved with the clip and comes back when you open the video again.
  - Keep and render renders both, each as you made it. The content check, Keep and Skip are for the moment, on
    either edit.

### Fixed
- A 16:9 clip's preview in Moments was squeezed into the column; a wide picture is now sized by its width.

### Tests
- `tests/test_youtube_clips.py`: the YouTube edit kept with the clip (a cut under a second refused), and both edits
  rendered, each with its own cut (6 s and 12 s), the YouTube one 16:9 whatever its settings said, with its own
  settings, title and description.
- `tests/test_web_review.py` (a real browser): the YouTube edit's preview 16:9, its own layout leaving the TikTok
  edit's alone, its own title saved with the clip, the TikTok edit back at 9:16 with its own title.
- Moments' screen and model: switching edits, its own cut, title and description; Keep sending both edits as made;
  a round trip changing nothing; kept and the content check staying with the moment; captions fixed on their own.

## [5.3.0] - 2026-11-19

### Added
- **Erase song now works like YouTube Studio's: it knows the song.** YouTube's Erase song is so clean because Content
  ID has already recognised the song, so it can take that exact recording out. Clip Radar now does the same, by
  itself:
  1. The copyright scan finds the music, as before, and then **recognises each song** the way Shazam does: 12-second
     samples from across the stretch, the music pulled out of the talking first when the song eraser is installed,
     so a song under talking is recognised too.
  2. It **finds that song's own recording on YouTube** (the artist's official audio first; live versions, covers,
     remixes, slowed edits and loops left out) and checks it really is the recording in the stream.
  3. **Erase song takes that exact recording out**, following how the stream changed it: where it is (to the
     sample, so a song skipped, paused or started from the middle is followed), the streamer's EQ, and its volume
     moment to moment.
  - Each stretch shows the song it was recognised as ("♪ M83 – Midnight City"). **Not this song?** lets you paste the
    right link (or a song file) instead.
  - A song that isn't recognised, isn't on YouTube, or a part where its recording isn't heard (a remix, a live
    version) is erased by the eraser model, as in 5.0. Without the eraser model, a recognised song is still erased.
  - Measured on talking over a song with singing, the song delayed, EQ'd, compressed and AAC-encoded like a stream:
    the song **28 to 30 dB quieter between sentences** and **17 dB quieter under the talking**, the talking almost
    untouched (SI-SDR 25 dB). The eraser model alone: 11 dB, 6 dB and 14 dB. About 15 times faster than real time.
  - Recognised with the music 3, 6 and 10 dB under the talking.
  - A video scanned before 5.3 shows **Recognise the songs** on Export VOD. Segments uses the recognised songs too.
  - Only the 12-second samples' Shazam fingerprints leave the PC, during the scan. New package: `shazamio`
    (installed by install.bat and in the app).

### Tests
- `tests/test_songref.py` (new, in CI): a made-up song under made-up talking, the song delayed, EQ'd and its volume
  riding: found and taken out (at least 18 dB between sentences, 10 dB under the talking, the talking kept); a
  different song left untouched sample for sample; in an export only the stretch changes. Recognition with Shazam's
  answer and YouTube's search made up: the artist's Topic upload tried first, live versions, slowed edits, other
  songs and loops never taken; a wrong upload passed over for the one really in the stream; 12-second samples sent,
  none for a stretch too short; Segments using the recognised recordings, through moved edges and a song you named.
- Export VOD's screen: a recognised song shown and its recording sent; a song named by hand wins; an older scan
  offers Recognise the songs; without the eraser model a stretch can still be erased once its song is named.

## [5.2.0] - 2026-11-19

### Added
- **Server mode: Clip Radar in Safari.** Settings › Server mode lets you use Clip Radar from Safari (or any browser) on an
  iPhone, iPad or another computer on the same Wi-Fi, while it keeps running on your PC. Turn it on and Settings shows
  the address to open (like http://192.168.1.20:7870) and an eight-digit access code.
  - The first time, the other device asks for the code; it then stays signed in for 30 days. **Make a new code** signs
    every device out.
  - Five wrong codes in a minute from one device and it has to wait a minute.
  - Only Clip Radar's own page can use a signed-in device's sign-in: another site open in Safari can't.
  - Turning it on or off, the code and the port are only on the PC itself, and so is Quit (it would stop Clip Radar
    on the PC); a device on the network never sees the code.
  - Off by default, and nothing changes for Clip Radar's own window either way. It's plain http, for your home network:
    Settings says not to use it on public Wi-Fi. Windows may ask once whether Clip Radar can use the network.

### Tests
- `tests/test_remote.py` (new, in CI): off by default; on, the network sends you to sign in and nothing else answers
  (no video either); a wrong code refused, the right one signing in with an HttpOnly, SameSite=Strict cookie; another
  site refused; the switch, the code and Quit not reachable from the network; five wrong codes make the address wait;
  a new code signs everyone out; this PC's window unchanged; turned off, the listener gone; a port under 1024 refused.

## [5.1.3] - 2026-11-19

### Added
- **Upload to YouTube for every clip, and for segments.** 5.1's Upload to YouTube only showed for the YouTube edit a
  clip gets with Moments › YouTube too, and Segments had none, though its videos are made for YouTube.
  - Exports: every TikTok clip now has a YouTube Shorts box under its TikTok buttons: title and description (from
    Settings › YouTube's templates, changeable), Upload to YouTube and Open YouTube Studio.
  - Segments: once an edit is exported, each video has its own YouTube box, its title the segment's name. Only a file
    Segments saved can be sent.

  Both work as for the YouTube edit: Upload to YouTube fills in YouTube Studio in Clip Radar's own window with Settings ›
  YouTube's visibility, audience and tags, and presses Publish only when Publish for me is on; Open YouTube Studio copies
  the title and description, shows the file and opens the upload page.

### Fixed
- Copy buttons no longer stop what they're part of when the page isn't allowed the clipboard: the text is shown to copy
  by hand and the rest goes on.

### Tests
- `tests/test_segments.py`: an exported segment sent to YouTube Studio (the file shown, the page opened, the title made one
  YouTube takes, the screen told), and a file Segments didn't save refused.
- `ExportsView.test.tsx`: a TikTok clip's Upload to YouTube; `SegmentsView.test.tsx`: a YouTube box for each exported
  segment, sending that file.

## [5.1.2] - 2026-11-19

### Removed
- **Captions on Export VOD and Segments.** YouTube makes its own captions for every video, so these exports have none:
  nothing burned in, no subtitle file, and nothing listened to for them. Gone from the screens: Export VOD's Captions
  panel (burned in, subtitle file, the look) and the captions drawn over its preview, and in Segments the captions
  choice and each segment's caption editor. The flagged words check and Find segments still listen, for what they need.
  Clips (Moments) keep their captions.

### Changed
- **So both exports are quick at the Original size:** with nothing drawn on the picture it's always copied as it is and
  only the sound is made again (before, the default of burned-in captions meant every frame was made again).

### Tests
- `test_vodexport.py`, `test_segments.py`: no captions and no subtitle file even when asked for, and asking for
  burned-in captions no longer stops the picture being copied. `VodExportView.test.tsx`: no captions offered or sent.

## [5.1.1] - 2026-11-19

### Changed
- **Segments export many times faster when nothing is drawn on the picture.** With captions as a subtitle file or off
  and the Original size, each segment's picture is now copied as it is and only the sound is made again (erased songs,
  muted words), as Export VOD already did for a whole video. A copied picture can only start on a keyframe, so a segment
  starts on the keyframe just before where you set it (Twitch and YouTube VODs have one every 2 seconds; never more than
  2.5 seconds), and after a cut on the keyframe just after it, so nothing you cut is shown. A segment with no keyframe
  that close is made the usual way, exactly where you set it. Measured on 2 minutes of 1080p in two segments
  (4 cores): 54 s before, 7.4 s now.
- **Rendering a segment (or a whole VOD) is about a fifth quicker** when every frame has to be made again (burned-in
  captions, a new size). Balanced uses x264's "faster" preset with a little more quality to make up for it, for the same
  picture: on 40 s of 1080p, SSIM 0.9981 against 0.9979 before, in 14.0 s against 18.3 s. The same 2 minutes of
  segments: 54 s before, 43 s now. Fast and Best, and clips, are unchanged.
- The Segments export panel says which choices make it quick.

### Tests
- `tests/test_segments.py`: on a video with a keyframe every 2 s, both segments copied, each as long as asked plus at
  most the keyframe before, the frames matching the source where they should (the cut stretch not shown), and the sound
  as long as the picture; an edge too far from a keyframe isn't copied, and the earlier exact tests (keyframes 8 s apart)
  still make it the usual way.

## [5.1.0] - 2026-11-19

YouTube gets what TikTok has: a YouTube edit of every moment you keep, uploaded for you or handed over, with settings
of its own.

### Added
- **YouTube too, in Moments.** Turn it on next to Keep, and each clip you keep is made twice: the TikTok edit as you set
  it up, and a YouTube edit of the same moment in standard YouTube shape, 1920 × 1080: the whole picture (on a blurred
  background when the stream isn't 16:9), captions as you styled them, no TikTok title card (YouTube shows the title
  under the video). It's named like the clip with "(YouTube)", in the same folder. Skipping a kept clip takes both edits
  out of the queue.
- **Upload to YouTube, in Exports,** for a YouTube edit, the way Upload to TikTok works: Clip Radar's own browser window
  opens YouTube Studio, puts the video in, types the title and description, sets who it's for, adds the tags, goes on to
  the visibility step and picks public, unlisted or private. It presses Publish only when Publish for me is on.
  Anything YouTube's page doesn't show is left for you, and it says what's left.
- **Open YouTube Studio** (the pass-through, like Open TikTok Studio): the title and description copied, the video
  selected in File Explorer, and YouTube's upload page opened in your browser.
- **Settings › YouTube**, ready-made and changeable: Public, not made for kids, the title `{title}`, the description
  `{caption}` plus a link to the stream at that moment, tags, and Publish for me (off). The title and description are
  templates filled in for each clip, and can be changed for one clip in Exports before it goes.
- **Exports sorted by platform**: a Platform list (TikTok and YouTube, TikTok, YouTube, with how many of each), and each
  clip says which edit it is. A YouTube edit shows the YouTube buttons, a TikTok one the TikTok buttons.
- A **YouTube** export preset (1920 × 1080) in Settings › Export format.

### Fixed
- **Upload to TikTok showed up a moment after the rest of a clip in Exports**, with Open TikTok Studio sitting in its
  place until then, so people pressed the wrong one. Whether Clip Radar can upload now comes with the list itself, so the
  buttons are right from the first moment and never move.

### Tests
- `tests/test_youtube_clips.py` (new, in CI): a moment kept with YouTube too renders twice, 1080 × 1920 and 1920 × 1080,
  named apart; the YouTube edit's settings; Settings › YouTube ready-made, saved and tidied; the title and description
  from the templates (and what you typed for one clip winning); Open YouTube Studio showing the file and opening the page.
- `tests/test_youtube_auto.py`: against the stand-in YouTube Studio page, a clip's upload sets not made for kids, types
  the tags (behind Show more), goes to the visibility step and picks unlisted, and leaves Publish to you; with Publish
  for me on, made for kids when set, public, and published. Export VOD's upload still stops after the description.
- `tests/test_studio_fingerprints.py`: the saved fingerprint of YouTube's real upload page (taken 2026-11-17) predates
  the new dialog steps, so they're kept apart (`youtube_auto.YT_DIALOG`) and the test says they still need checking
  against YouTube. A fingerprint records them from now on: save one with `scripts/studio_check.py --site youtube`.
- `ExportsView.test.tsx`: Upload to TikTok there before the TikTok settings have answered; the Platform list, a YouTube
  edit's panel with its filled-in description, and Upload to YouTube sending what you typed. `model.test.ts`: YouTube
  too asks for the YouTube edit, and a clip follows its TikTok render.

## [5.0.3] - 2026-11-19

### Added
- **Find segments, in Export VOD.** It splits a stream into the parts it's made of, so each can be a video of its own
  in Segments:
  - where the topic changes, from what was said (the same transcript captions and the flagged words check use;
    the whole video is listened to first, reusing what's been heard);
  - at long pauses (a break, BRB), and wherever the game changed (Twitch's chapters) or a YouTube chapter starts;
  - into parts of the length you choose: Short (2 to 8 min), Medium (5 to 15) or Long (10 to 30). Each edge sits in
    a pause, so no part starts or ends mid-sentence.

  Each part is named from the words that set it apart ("nyc · trip · pizza", or the game's name), and you can rename
  it. Parts that are mostly quiet start unticked. Send the ticked ones to Segments in one go: they become a new edit,
  one segment each, and Export there saves each as its own video. The parts are drawn on the timeline under the
  preview. Without the speech model, pauses and game changes still split it (`src/segfind.py`).
- **Clip Radar opens where you left off.** Close it and open it again, and:
  - the videos you had open in Moments are opened again in the background, your review with them (kept, skipped,
    trims, titles), from the analysis already saved, so it's quick. The newest 3 come back;
  - the videos you had open in Export VOD are back, with their copyright scan, flagged words and the music you set;
  - it opens on the screen you were on, with the same video picked, and a part you'd marked for Segments is still
    marked.

  Only videos still on your PC are opened: one you've deleted is never downloaded again. While they're being opened,
  Moments says so and waits instead of saying the session expired (`src/session.py`, kept in `session.json`).

### Fixed
- **Exporting a segment failed when the Segments folder was on another drive** than Clip Radar's temporary folder
  (for example D:\Segments), with "The system cannot move the file to a different disk drive". A segment made in
  one piece was renamed into place, which Windows can't do across drives; it's moved now, copied when it has to be.
  Checked by `tests/test_segments.py` with the rename across drives refused, as Windows does.

### Tests
- `tests/test_segfind.py` (new, in CI): a made-up 45-minute stream (life, a trip, a break, a game) split where each
  starts, every part within the length asked for, edges in pauses, parts named from their own words and never
  filler, a break marked quiet, a game change always a cut, and a video with nothing heard still split.
- `tests/test_segments.py`: Find segments listens to the whole video once, splits it at the topic change, names the
  parts, keeps them with the video, and the ticked ones go to a new edit together.
- `VodExportView.test.tsx`: the parts are listed as found, renamed, unticked and sent together; the length chosen is
  asked for.
- `tests/test_session.py` (new, in CI): a VOD opened for Moments with a clip kept and two videos opened in Export
  VOD; then Clip Radar "closes" and opens again: the VOD is back under the same id with the clip still kept, the
  export video is back, and the one deleted in between isn't opened.
- `web/src/App.test.tsx`: the app opens on the screen it was on, but never on a live session.

## [5.0.1] - 2026-11-19

### Changed
- **Each segment is a video of its own.** Segments used to join an edit's segments into one video. Now Export makes
  a video for each ticked segment, named after the segment, in a folder named after the edit inside the Segments
  folder. Each segment also has **Export this segment**, which saves just that one (ticked or not) straight into
  the Segments folder. Joining them into one video is still there: choose **All joined into one video** above the
  Export button.

### Tests
- `tests/test_segments.py`: each ticked segment exported as its own file, as long as what it keeps, cuts left out,
  each with its own subtitle file, in the edit's folder; one segment exported on its own; joined as before.
- `web/src/features/segments/SegmentsView.test.tsx` (new): a video for each segment by default, one segment on its
  own, and all joined into one.

## [5.0.0] - 2026-11-19

Clip Radar 5.0 turns toward YouTube, now that TikTok is in a good place. Erase song takes a song out of a VOD and keeps
the talking and game sound, music can be moved and marked on a new timeline, Export VOD and Segments get a bigger
preview you can scroll and zoom like Moments (Review's new name), exported VODs and segments get folders of their
own, and Segments has no length limit.

### Added
- **Erase song, the way YouTube Studio does it.** Export VOD's "Remove music" kept every voice in a stretch, so a
  song's singing stayed: measured on speech over a pop song with vocals, the song came out only 3.6 dB quieter,
  which you can hardly hear. It's now **Erase song**, with a new model that tells talking, music and everything
  else apart (TIGER, Divide and Remaster; Apache 2.0, 7 MB, `src/songerase.py`, credited in
  `src/models/CREDITS-song-eraser.txt`). The whole song goes, singing too, and people talking, the game and alerts
  stay. Stereo stays stereo. Get it in Settings › Downloads and tools › Song eraser. Without it, Erase song uses the
  older music remover (voices only) as before. Nobody talking over confident music now starts as Erase song when
  the song eraser is there, since muting would also lose the game's sound.
- **Music you can see, move and mark yourself.** Export VOD's timeline shows how much each second sounded like music
  to the scan, so songs it didn't list can be found. Drag a stretch's edges to where the song really starts and
  ends, Shift and drag to mark one it missed, or press Mark music from here. Your changes are kept for the video,
  and the stretches you marked survive a new scan. **Hear it** on any stretch makes ten seconds of the result.
- **A Moments-style timeline in Export VOD and Segments.** Wheel to scroll along it, Ctrl and wheel to zoom, it
  follows the playhead while the video plays, and Zoom in, Zoom out and Whole video buttons do the same without a
  wheel. The strip of the whole video above it jumps the timeline to where you click. In Segments, drag the picked
  segment's edges to trim it, drag a cut's edges, and Shift and drag to add a segment.
- **The preview stays in view.** Export VOD and Segments put the player and timeline beside the settings on a wide
  window, and they stay put while the settings scroll, as in Moments.

### Changed
- **Review is now called Moments.** Same screen and the same address (`#review` still works, and so does
  `#moments`).
- **Exported VODs and segment exports have folders of their own**, apart from your clips: "Exported VODs" and
  "Segments", next to the project folders, each changeable in Settings › Storage. Before, they were saved with a
  video's clips, so Settings › Storage › Delete all clips deleted them too. Files already exported stay where they
  are.
- **Segments has no length limit.** An edit was capped at 30 minutes; it can now be as long as you like.

### Fixed
- **Changing a folder in Settings › Storage could fail on Windows** with "Access is denied" when the settings file
  was being read at the same moment. It's saved the way the app's other files are now (atomically, with a temporary
  file of its own, tried again while Windows holds it), and a read that meets a save tries again.

### Tests
- `tests/test_vodexport.py`: the song eraser with a stand-in model (sound with no music comes through as it was,
  stereo stays stereo, all-song is erased, strength pushes an unsure song down further), an export erasing one
  stretch through it ahead of the older remover and only the blocks it touches, the new suggestions, and the export
  saved in the Exported VODs folder.
- `tests/test_segments.py`: no length limit, and the export saved in the Segments folder.
- `tests/test_locations.py`: the two new folders, their defaults next to the projects, never taken for a project,
  changeable and back to the default, and shown in Settings › Storage.
- `web/src/features/vodexport/VodTimeline.test.ts` (new): the edge or stretch under the pointer, and a dragged edge
  kept inside the video. `VodExportView.test.tsx`: music marked by hand is erased in the export and survives a new
  scan, and Hear it makes the exact preview from that stretch.

## [4.53.0] - 2026-11-18

The clips viewers made of a Twitch VOD now count where they really happened, and more of them are found. Turning Press Post for me on or off can't fail any more. Under the hood, the two biggest files are split into smaller ones with nothing working differently, and a failed upload now records what TikTok's or YouTube's page looked like.

### Changed
- **The YouTube Studio upload moved out of studio_auto.py into its own file, with no changes** (`src/youtube_auto.py`: `upload_youtube`, the title YouTube takes, and how YouTube Studio's dialog is recognised). It uses the browser window, tabs and failure fingerprint it shares with TikTok's upload from `studio_auto.py`, so a change to one site's page can't break the other's code. `studio_auto.upload_youtube` still works.
- **Previews moved out of server.py into their own file, with no changes** (`src/previews.py`: the preview copy of a video, Auto-frame's pick, a clip's preview extras and the exact preview render). That completes the split of `server.py`, which went from 3,160 lines to 1,652: the state the app shares, opening a video, project helpers, and starting the server.
- **Live mode's glue moved out of server.py into its own file, with no changes** (`src/live_glue.py`: starting a live session, turning its moments into clips, Home › Sources, and the clip hotkey). `server.py` is now 1,818 lines.
- **Listening moved out of server.py into its own file, with no changes** (`src/listening.py`: the transcripts of a video, `ensure_words`, listening to clips for titles and captions, and the deep scan). `server.py` is now 2,041 lines.
- **The render queue moved out of server.py into its own file, with no changes** (`src/render_queue.py`: adding clips to the queue, the workers that render them, hearing the next clips' captions ahead, the checks of a finished file, and why a render failed). This is the first step of splitting `server.py`, which is now 2,384 lines (3,160 before). The state the app shares (projects, jobs, the queue itself, live sessions, the projects folder) stays in `server.py`, written down at its top. The new file reads that state from `server` each time, so it never works on an old copy.
- **The analysis and clip-picking code moved out of engine.py into its own file, with no changes** (`src/analysis.py`: `analyze`, `Analysis`, `pick_clips`, `smart_bounds`, `measure_audio`, how chat reacts and the thumbnails). That completes the split of `engine.py`, which went from 4,805 lines to 296: the helpers every part shares (running FFmpeg, finding the tools, `Cancelled`), and the names it re-exports so `engine.analyze` and the rest still work. The app's own code now calls `analysis.analyze` and the rest directly.
- **The render code moved out of engine.py into its own file, with no changes** (`src/render.py`: `RenderOpts`, `render_clip`, `build_filter`, the captions, titles and watermarks drawn on a clip, the encoders and the checks of a finished file). `engine.py` is now 1,514 lines. Nothing works differently, and `engine.render_clip` and the rest still work. The app's own code now calls `render.render_clip` and the rest directly.
- **The Whisper code moved out of engine.py into its own file, with no changes** (`src/whisper.py`: `transcribe`, `extract_audio`, `whisper_available`, `release_whisper`, loading models and the graphics card fallback). `engine.py` is now 3,112 lines. Nothing works differently, and `engine.transcribe` and the rest still work. The app's own code now calls `whisper.transcribe` and the rest directly, so a stand-in a test puts there reaches every caller.
- **The download code moved out of engine.py into its own file, with no changes** (`src/acquire.py`: `acquire`, `probe_url`, the yt-dlp and TwitchDownloader downloads, and reading chat replays). This is the second step of splitting `engine.py`, which is now 3,335 lines. Nothing works differently, and `engine.acquire` and the rest still work.
- **The storage code moved out of engine.py into its own file, with no changes** (`src/storage.py`: `storage_summary`, `delete_vods`, `delete_clips`, `recent_projects` and their helpers). This is the first step of splitting the 4,800-line `engine.py` into smaller files. Nothing works differently. `engine.storage_summary` and the rest still work, and Settings › Storage and automatic cleanup now call `storage` directly.
- **A failed TikTok or YouTube Studio upload records what the page looked like.** Before, the error log only had the message, so each fix to the upload was worked out afterwards from what you remembered seeing. Now the failure in `errors.jsonl` (Settings › About › Error log) comes with a fingerprint of the page: which of the parts Clip Radar looks for were there, visible and pressable, TikTok's own marks on the page, the words on up to 40 buttons, the page's address without its query, its language, the window size and Clip Radar's version (`studio_auto.fingerprint`). Nothing personal is in it: your caption, title, description, the file's name and your account's name are blanked, and so is anything that looks like an @handle, hashtag, number or e-mail. Taking it never holds up the hand-off by more than 2 seconds, and if the page won't give one the failure is recorded without it.
- **A check of TikTok Studio's page that uploads nothing, for developers** (`scripts/studio_check.py`, `studio_auto.check_page`). It opens the upload page in Clip Radar's own browser window, waits for it, takes the same fingerprint and says PASS or FAIL for each part an upload looks for. Nothing is typed and nothing is pressed. `--file` (TikTok only, off by default) also puts a short video in to check the caption box and Post appear, then opens the upload page again so the video is left behind, never posted. YouTube is checked without a video, because YouTube makes a draft as soon as a file goes in. Each run is saved to `tests/assets/studio_fingerprints/<date>.json`, and comparing two of them shows what TikTok changed. The one there now is from the stand-in page, not TikTok: the first real one has to be taken on the test PC, signed in.
- **clipradar.log says how each upload, download, live start, render and Discord send ended.** Until now only failures were written down, so there was no way to tell how often something fails. Each attempt now writes one `Outcome` line, shaped like the `Timing` lines, for example `Outcome upload site=tiktok step="caption box" result=failed` (`src/outcome.py`). It says ok, failed or cancelled, which site or platform, and where it failed. It never has a title, caption, file name or link in it. Nothing you see in the app changes.
- **A reliability report for developers** (`scripts/reliability_report.py LOGDIR --days 14`). It reads the `Outcome` lines and `errors.jsonl` and writes a Markdown table for each feature: attempts, how many went through, the failure rate and the failures by step. Under the table it lists the 5 most common messages for each feature, and the newest page fingerprint for each upload step that failed. The owner runs it on their PC and commits the report under `docs/audits/`.

### Fixed
- **The clips viewers made of a Twitch VOD were placed a clip-length late.** Twitch gives where a clip ends (where the clip button was pressed), and Clip Radar took it as where the clip starts, so each viewer clip counted 10 to 60 seconds after the moment it shows. That moved the boost they give the ranking, "clipped by 4 viewers" in a clip's reason, and which viewer titles are offered as title ideas. Now each clip ends where Twitch says. Checked by matching the sound of 20 viewer clips from 4 streams against their VODs: each is within a second of where Clip Radar now puts it. A VOD's saved list from before is moved when it's opened, so nothing needs fetching again.
- **More of the clips viewers made of a VOD are found.** As well as the channel's 100 most viewed clips of the day, week or month, which every VOD of the channel shares, Clip Radar now reads the VOD's own list of clips, from its start and from its end. On three VODs still being streamed, their own lists had 75 to 200 clips, where the channel's lists had 43 to 73. If Twitch refuses the VOD's own list, the channel's lists are used as before.
- **Turning Settings › TikTok › Press Post for me on or off could fail** with an error on Windows, when the settings file was being read at the same moment (an upload starting, or the page reading it back). The save now tries again the way the app's other files do, two saves at once no longer share one temporary file, and a read that meets a save tries again instead of reading Press Post for me as off.

### Tests
- `tests/test_twitchclips.py`: a clip ends at Twitch's offset and starts its length before (at 0 at the earliest), the VOD's own list asked for from both ends and each clip counted once with the channel's lists, the channel's lists still used when the VOD's own is refused, and a list saved before the fix moved once and only once (not one from `eval_ranking.py`, which was always right). `tests/test_chattitles.py`'s stand-in list is marked as the new format.
- `tests/test_engine_split.py` (new): `engine` re-exports every moved name as the same object, `engine.py` no longer defines them and imports the new file at its top level (so the app build finds it). No test, script or module replaces a moved name through `engine`, because a fake put there would no longer reach the code that calls it.
- `tests/test_youtube_auto.py` now tests `youtube_auto` directly, and `tests/test_engine_split.py` checks the YouTube names the same way.
- `tests/test_preview_extras.py`: the Auto-frame stand-in now replaces `previews._framing_for`.
- Tests that stand in for starting a live session or a live moment's render (`test_autopilot`, `test_autopilot_pin`) now replace `live_glue.<name>`.
- Tests that stand in for hearing words or saving transcripts (`test_deepscan`, `test_captions_ahead`, `test_retry`, `test_timing`, `test_vodexport`, `test_segments`, `test_gpu_choice`, `test_autopilot_pin`, `test_web_review`, `test_web_a11y`, and `scripts/readme_shots.py`) now replace `listening.<name>`.
- `tests/test_engine_split.py` also checks what moves out of `server.py`, and that it reads the shared state from `server` instead of copying it. Tests that stand in for rendering a clip, a render stage, a sound or the free-space check (`test_autopilot`, `test_autopilot_pin`, `test_campaigns`, `test_captions_ahead`, `test_live_vod`, `test_render_lifecycle`, `test_retry`) now replace `render_queue.<name>`.
- `tests/test_autopilot_pin.py`: the thumbnail stand-in now replaces `analysis.make_thumb`, and `tests/test_engine_split.py` checks the analysis names too.
- Tests that stand in for parts of a render (`test_render_lifecycle`, `test_layout_geometry`, `test_black_cover`, `test_retry`, `test_web_exports`, `test_gpu`) now replace `render.<name>`. `test_gpu`'s stand-in for running FFmpeg is set on `engine.run` and `render.run`, because the render code holds its own reference. `tests/test_engine_split.py` checks the render names too.
- Tests that stand in for Whisper (`test_timing`, `test_deepscan`, `test_gpu_choice`, `test_memory`, `test_gpu`, `test_retry`, `test_captions_ahead`, `test_autopilot_pin`, `test_vodexport`, `test_web_vodexport`) now replace `whisper.<name>`, and `tests/test_engine_split.py` checks the Whisper names too.
- `tests/test_engine_split.py`: also checks the download names, and that each new file can be imported on its own, before `engine`.
- `tests/test_download.py`, `tests/test_youtube_speed.py`: the download stall time and the bytes-downloaded stand-in now replace `acquire.DOWNLOAD_STALL_S` and `acquire._download_bytes`. The stand-ins for `which` and `ffprobe` replace them in both `engine` and `acquire`, because the download code holds its own reference to them.
- `tests/test_cleanup.py`: the two stand-ins for deleting files and listing project folders now replace `storage._remove` and `storage._project_dirs`.
- `tests/test_web_settings.py`: Press Post for me waits for the save's answer from the server, then reads the setting once. Before, it waited a fixed half second, and on a busy runner "and turned off again" read the setting before the save landed. Reading `studio.json` while the server replaces it also fails the save on Windows.
- `tests/test_studio_fingerprints.py` (new, no browser): the newest saved fingerprint still has every part an upload relies on.
- `tests/test_studio_check.py` (new): the check against the stand-in page passes and puts nothing in; with a video, the caption box and Post pass, Post isn't pressed and the page is empty again; a redesigned page fails on the file box; signed out fails; the script saves a dated file and exits 1 on a failure.
- `tests/test_studio_auto.py`: a page without the upload box records a fingerprint saying so; an upload TikTok refuses records the caption box showing and Post not pressable yet, with no word of the caption, the file's name or the account (now in the stand-in page's header, `tests/fake_studio.py`) in the record; a page whose own script breaks the fingerprint (`"throws"`) still has its failure recorded; a page that doesn't answer is given up on after 2 s.
- `tests/test_youtube_auto.py`: the same for YouTube Studio's page asking to create a channel first.
- `tests/test_errorlog.py`: a fingerprint is kept as JSON with secrets blanked, and one that can't be written doesn't stop the failure being recorded.
- `tests/test_reliability_report.py` (new): `Outcome` lines read back from a sample log, dated from the start line and past midnight, counted per site or platform with failures by step. An upload failure isn't counted twice (the job's record and the upload's own). The newest fingerprint is used for each step, and `--days` leaves older lines out.
- **A score for how well Clip Radar picks a VOD's moments** (`scripts/eval_ranking.py score`, docs/plans/ranking-eval.md, phase 1). On Twitch VODs, the clips viewers made are the answer key: clips of the same moment are grouped together, and a moment counts when two or more people clipped it or it has 500+ views. The score says how many of those moments are among Clip Radar's top 5, 10 and 20 clips (10 is the headline, shown with the most it could be: with 25 moments, 10 clips can find 10 at most; also weighted so big moments count more), how many of the top 10 overlap anything viewers clipped, whether a clip that found a moment kept its reaction (the last 10 s of the most viewed clip), where the biggest moment came, and how many clips Automatic suggested against how many moments there were. It uses the app's default settings with nothing learned from what you kept, and the viewers' clips are never part of the ranking while it scores, so it doesn't read its own answers. `--baseline REF` compares a git ref with this checkout, and `--ablate` switches off each part of the score in turn (chat, sound, laughter, screams, cheering, emotes, chat speeding up, reactions after quiet, chat and sound together, chat that's just talking) to show which ones matter. It writes a report with the biggest misses and links to watch them. It measures the moments people noticed on Twitch, not what will do well on TikTok, and the report says so. A developer tool that doesn't ship; nothing in the app changed.
- **The VODs it's scored on** (`scripts/ranking_corpus.txt`, `scripts/eval_ranking.py build`, phase 2). The list is kept in the repository: 29 public Twitch VODs in English, German, Spanish, Portuguese and French, chosen from 1,523 surveyed. Subscriber-only VODs, and VODs with parts Twitch muted for music, can't be downloaded a stretch at a time, so they're left out; `build` now says so instead of keeping an empty video. What's downloaded isn't (chat and video are other people's). For each VOD, `build` downloads the chat and a stretch of the video at 160p, and saves every clip viewers made with who made it, so two clips by the same person count once. It also saves the channel's emotes. The clips and emotes are saved once and never fetched again: viewers keep clipping, and the answer key mustn't move. A stretch is 60 to 120 minutes, or the whole VOD when it's under 3 hours. It's picked at random, but the same every time, rather than where the most clips are, which would pick the easy part. A VOD needs at least 8 moments viewers clipped to be scored. A third of the list is held out, and `score` leaves it out unless asked (`--holdout`), so changes aren't tuned to the VODs they're checked on. A build that stops can be started again, and `--write-manifest` records each stretch, the build date and the counts in the list. It reuses `scripts/title_corpus.py`'s chat reading and download, which now saves the chat whole or not at all.
- **Where the answer key comes from.** The app reads a channel's 100 most viewed clips of the day, week or month (`twitchclips.fetch`), shared between all its VODs, so most VODs get only a handful: of 382 VODs surveyed that way, 1 had 8 moments to score against. `build` asks for each VOD's own list instead, from its start and from its end (Twitch gives 100 of each to a signed-out app, and no more). That's every clip of a VOD with up to 200, and of a busier one, its start and end. The stretch is only ever picked where every clip is known. A clip is placed where it really is: Twitch's offset for a clip is where it ends, not where it starts (matching the sound of 22 clips from 5 channels against their VODs, each started one clip-length before Twitch's offset, within 2 seconds). The app still reads clips the way it did, taking that offset as the start.
- **The first ranking score** (`docs/audits/ranking-baseline-2026-11-18.md`, phase 3), for 4.52.1 on 19 VODs with 306 moments viewers clipped. A quarter of those moments are in Clip Radar's top 10 (three quarters could have been), 7 of its top 10 are moments viewers clipped too, and a VOD's most viewed moment isn't in its top 20 on 12 of 19 VODs. Games do best (half found), IRL worst. Chat carries the ranking: without it, a 40% drop. Loudness helps where clips start and end but not which moments are picked. Automatic suggests about 25 clips whatever the VOD. It also found that Twitch's offset for a clip is where the clip ends, so the viewers' clips signal the app adds (4.45) is a clip-length late; that's for a later change, since fixing it changes ranking. Nothing in ranking changed.
- **A rule for changes to how moments are ranked** (`docs/plans/README.md`, "Changing how moments are ranked"; ranking-eval phase 4). A change to how moments are found or cut has to show, on the VODs in `scripts/ranking_corpus.txt` against `main`, that weighted recall@10 doesn't drop by more than 0.02, that no category with at least 3 VODs drops by more than 0.05, and that payoff kept doesn't drop by more than 0.02. The held-out VODs are looked at once, when the change is otherwise ready. `eval_ranking.py score --baseline` now says whether a change passes, with each check in a table (`rankmetrics.rule_check`, checked by `tests/test_rankmetrics.py`).
- **What fewer Automatic clips would cost** (an addendum to `docs/audits/ranking-baseline-2026-11-18.md`, ranking-eval phase 5). Automatic's later suggestions find fewer of the moments viewers clipped: 36% of its first 5 clips find one, 9% of clips 21 to 30. Every setting that suggests fewer clips also finds fewer moments. A cap of 30 looked free on the main VODs but cost a moment or two on the held-out ones, so nothing was changed. The table of settings is there for deciding how many clips Automatic should suggest.
- `tests/test_ranking_corpus.py` (new), with Twitch and yt-dlp stood in for: the list's format, where every clip is known from the two ends of a VOD's list, the stretch the same every time, within 60 to 120 minutes and only where every clip is known, each clip once with its creator and ending at Twitch's offset, only clips inside the stretch, a video that comes down empty refused before the chat is read, a failed download resumed without asking Twitch for the clips again, a built VOD left alone, and the corpus refused inside the repository.
- `tests/test_rankmetrics.py` (new): clips grouped into moments, a payoff just outside a clip is a miss, one moment found by two clips counts once, nothing to find, ties, and every number in the report; with FFmpeg, the score on a made-up 10-minute VOD where viewers also clipped a quiet stretch: the loud moments come first, the quiet one doesn't (it does when the viewers' clips are mixed in the way the app mixes them), and a git ref against itself changes nothing.
- `tests/test_studio_settings.py` (new, in CI): the setting saved and read back with the file held open for a moment, and saves and reads at the same time.

## [4.52.1] - 2026-11-17

Small fixes to how the app looks: links in empty screens, and the Settings tables in a narrow window.

### Fixed
- Links in empty screens (Exports, Review, Segments) were the browser's default blue, purple once visited. They're white and underlined like the app's other links, and turn green on hover.
- Settings › Content check: in a narrow window the Censor column was pushed out of view. The category names now wrap so all three columns fit.
- Settings › Downloads and tools: in a narrow window the tools table made the whole Settings page scroll sideways.

## [4.52.0] - 2026-11-17

Pick parts of a long stream and edit them into one video of up to 30 minutes in the new Segments screen, and live clipping saves the whole stream as a VOD.

### Added
- **Segments.** In Export VOD, play to where a part starts and press Start here, then End here, and Send to Segments: it goes on the end of an edit of that video, or starts a new one. In Segments, each edit lists its parts in the order they'll play. Preview one part, or Play the edit (the ticked parts in order, cut stretches skipped). Rename a part, move its start and end (a second at a time, or to where the player is), cut stretches out of it and put them back, tick or untick it, drag it or use the arrows to change the order, and make it quieter or louder (-12 to +12 dB). Captions: see what was heard in a part (or listen to it now), then Edit captions to change the words, remove a line or add one. Edits save as you go, so an unfinished one is there next time, and a part sent from Export VOD while an edit is open is added without anything being lost. Export makes each part the way Export VOD does (music removed or muted as the copyright scan suggests, flagged words muted, captions in your Export VOD look) and joins them into one file, up to 30 minutes.
- **Save the whole stream** (live clipping, on by default). Every recorded piece is kept instead of only the last 15 minutes, ad breaks still left out, and when the stream ends they're joined into one video that opens in Export VOD (and from there, Segments). It needs room for about an hour of stream before it starts (about 3 GB an hour at 1080p) and stops keeping, saving what it has, if the disk gets nearly full. Turn it off on the Live card for the old rolling buffer.

### Tests
- `tests/test_segments.py` (new): what a part keeps once stretches are cut out, a part checked as the screen sent it, edits kept on disk and a save from an older version refused, a typed caption line as timed words; with FFmpeg: an edit exported in its own order with the cut stretch left out, an unticked part left out, a part turned down, edited captions in the subtitle file, and more than 30 minutes refused.
- `tests/test_live_vod.py` (new): every piece kept and saved as one video, the rolling buffer with the setting off, a nearly full disk, a join that fails keeping the pieces, and the room check before starting.
- `tests/e2e.py`: the YouTube live session saves the whole stream when stopped; the Twitch one turns it off so the rolling buffer is still checked.
- `web`: the Segments sums (`segments/model.test.ts`: kept stretches, the edit's length and play order, moving, cuts, caption lines) and the live card.

## [4.51.0] - 2026-11-17

Export VOD takes the music out from under people talking instead of silencing them, opens any VOD on this PC, lists flagged words to tick, has a preview and caption settings, uploads to YouTube Studio, and is much quicker without burned-in captions.

### Added
- **Remove music, keep voices.** Each music stretch the copyright scan finds can now have its music taken out with the voices left in (`src/voicekeep.py`), be muted whole as before, or be kept. A vocal separation model (MDX-Net "UVR-MDX-NET-Voc_FT" from Ultimate Vocal Remover, MIT licence, credited in `src/models/CREDITS-music-remover.txt`; about 64 MB, hash-checked, Settings › Downloads and tools › Music remover) runs on onnxruntime, only over the stretches you choose; the rest of the sound isn't touched. On a mix of speech and instrumental music it made the music 47 dB quieter with the speech within 0.1 dB of the original, at about twice real time on the CPU. Singing counts as a voice, so a song with vocals keeps its vocals: Mute all is still there for those. Each stretch starts as a suggestion from how sure the scan is and how much of it has someone talking (the scan now also measures that).
- **VODs from this PC.** Export VOD lists the VODs Clip Radar downloaded before and files opened before, and Choose a video on this PC picks any video file on any drive. A video opened only to export is probed, not searched for clips, so it's ready in a second or two.
- **Flagged words queue.** Check for flagged words listens to the whole video and lists everything the content check flags, with the words around it (masked) and a time to jump to. Ticked words are muted or bleeped and masked in the captions; the ones in the categories Settings › Content check mutes start ticked. The check is remembered per video and says when the rules changed since.
- **Preview.** The video plays with the captions drawn on it in the chosen look, and a strip shows the music and the muted words. Exact preview renders ten seconds from the playhead the way the export will.
- **Caption settings for the VOD**: look (Plain, Boxed, Outlined, Karaoke), position, font, colour, size, words at once and capital letters, kept apart from the clips' style.
- **YouTube Studio.** Once exported, Upload to YouTube Studio puts the file in and types the title and description in Clip Radar's own browser window, the way TikTok uploads work. Audience, visibility and Publish are never pressed. Open YouTube Studio opens the upload page with the file shown in File Explorer.

### Changed
- **With captions off, nothing is listened to.** Before, an export with captions off still heard the whole video when word muting was on. Muting now uses the flagged words queue, which you run when you want it.
- **Much quicker without burned-in captions.** At the Original size with no burned-in captions, the picture is copied as it is and only the sound is made again. A 10-minute 1080p video took 18 s instead of 100 s on the test PC (5.4 times quicker); a long stream gains the same way. Size now starts at Original (the video's own size).

### Tests
- `tests/test_vodexport.py`: how much of a music stretch is speech, the suggestion is always one of the choices, the queue (masked context, a flagged word next to another masked in both lines), the caption style sent, the picture copied only when nothing is drawn on it; with FFmpeg: nothing listened to with captions off, every frame copied, a stretch through the music remover (a stand-in model) with the sound before and after it unchanged, the exact preview, a file opened from another folder and listed again once closed, and YouTube Studio opened with the file shown.
- `tests/test_youtube_auto.py` (new): the YouTube upload against a stand-in for YouTube Studio's dialog in a real browser: the file, the title (without angle brackets), the description, Publish and the audience question left alone, signing in first, a page without the upload box.
- `tests/test_web_vodexport.py`: a file opened from another folder, a stretch kept, the flagged word queue, the exact preview played, the ticked word silent in the export, YouTube Studio offered.
- `web`: the Export VOD screen (`VodExportView.test.tsx`), the music summary and the preview caption (`spans.test.ts`).

## [4.50.2] - 2026-11-11

A TikTok upload can no longer post a clip with its title more than once.

### Fixed
- **A TikTok upload could post a clip with its title three times.** TikTok's caption editor can learn about a select-all a moment late, so Backspace deleted one letter instead of the caption TikTok fills in. The caption then went in after what was there, once per try (from the first user report: the Nov 7 clip). The box is now checked empty before anything is typed: Ctrl+A again with a longer pause, then the box's contents selected directly. If it still can't be emptied, nothing is typed and it says so.

### Tests
- `tests/fake_studio.py` "laggy": an editor that learns about Ctrl+A late. Before the fix the box ended with the caption three times after TikTok's file name.

## [4.50.1] - 2026-11-11

Uploading to TikTok no longer stops at "The caption didn't go in as written".

### Fixed
- **Uploading to TikTok stopped at "The caption didn't go in as written".** Clip Radar put the caption in the same way three times, and TikTok's editor changed it the same way each time:
  - Its hashtag list was still open after the last hashtag, and leaving the box picked its top suggestion, so `#fyp` became another tag. Escape doesn't close TikTok's list. The caption now ends with a space after a closing hashtag or mention, which closes the list.
  - A rich editor can drop typed line breaks, gluing the hashtags to the words before them (`it#gaming`).

  Each try now puts the caption in a different way: typed, then pasted (the editor keeps pasted line breaks), then a line at a time with Enter (`studio_auto.PUT_CAPTION`).
- **Export VOD: a click on a music stretch made as the screen appeared could be undone.** The ticks were cleared by an effect that could run after the click. They now belong to the scan they were made on, and a new scan still starts them over. Found by the Windows build, where the test for it failed on a busy runner.

### Tests
- `tests/test_studio_auto.py`: the stand-in TikTok page (`tests/fake_studio.py`) picks a hashtag suggestion when the box is left, drops typed line breaks, and ignores pasting. All three failed with this message before the fix, and post the caption as written now.

## [4.50.0] - 2026-11-11

A new screen, Export VOD, saves a whole video as one file with captions, flagged words muted, and a copyright scan that finds the music in it so it can be muted. Scrolling the Review timeline is smooth.

### Added
- **Export VOD, a new screen for exporting a whole video** (`src/vodexport.py`, `web/src/features/vodexport/`). Any open video is saved as one wide (16:9) file with the muting system and captions:
  - **Captions**: burned in at the bottom a sentence at a time, saved as a `.srt` file next to the video, or both. The whole video is heard in 10-minute stretches through the same transcript cache as clips, so stretches already heard for clips aren't heard again. A YouTube video with its own captions uses those.
  - **Flagged words** are muted or bleeped, and hidden in the captions, with the categories chosen in Settings › Content check.
  - Size (1080p, 720p, 480p) and quality (Fast, Balanced, Best). The stream keeps its own volume; only peaks are limited.
- **Copyright scan** (on the Export VOD screen): finds the stretches where music plays, the usual cause of copyright claims and muted VODs, shows them on a strip across the video and as a list, and mutes the ones you leave ticked in the export. It uses the sound model that already hears laughter (the music it heard while the video was opened, when it can), and is remembered per video. It hears *that* music is playing, not which song, so it can't tell licensed music from a claimed track: a safety net, not a guarantee.

### Changed
- **Scrolling the Review timeline is smooth.** The view glides to where the wheel sends it instead of jumping, a trackpad pinch zooms in proportion to the pinch, mice that scroll by lines (Firefox) move as far as others, quick turns add up instead of restarting, following the playhead while it plays glides a page on, and the loudness and events for where the view is going are loaded before it gets there (before, a fast scroll could show an empty strip until the next turn of the wheel). Fit, a new clip and "reduce motion" in Windows still move at once.
- **Many muted spans are passed to FFmpeg as a commands file** (`engine.mute_commands`) instead of one long expression. A whole VOD's muting would pass Windows' 32,767-character command line limit. Clips with up to 24 muted spans render exactly as before.

### Tests
- `tests/test_vodexport.py` (new, in CI): music stretches from the sound model's music level, the export's settings, overlapping spans joined, flagged words muted, and with FFmpeg, a whole video exported with 30 muted music stretches and a muted word, checked by its sound, with a subtitle file.
- `tests/test_web_vodexport.py` (new): the Export VOD screen in a browser against the real server, a stretch kept, the export run and its sound checked, and the screen at 390 px wide.
- `web`: the Export VOD screen and its wording (`VodExportView.test.tsx`, `spans.test.ts`), and the timeline's wheel, zoom and glide (`timelineScroll.test.ts`).

## [4.49.1] - 2026-11-09

Nothing changes in how Clip Radar works: the app is the same as 4.49.0. This release carries the efficiency audit's write-up and a fix for a web test that could time out on a busy build machine.

### Added
- **The efficiency audit run on a real PC** (`docs/audits/efficiency-audit-2026-11-08.md`, PR #86): a week of real use measured against the plan's budgets, the findings worst first, and a ranked fix list. 4.49.0 already shipped the fixes from it that don't change the finished clips.

### Tests
- **The web tests build their test browser (jsdom) once per worker instead of once per test file** (`web/vite.config.ts`, PR #88). On Windows build machines those 34 builds took 40% of the run and starved the first tests of CPU. One test went past its 5-second limit with nothing to wait on. The tests also run faster: 7.0 s instead of 10.1 s on Linux.

## [4.49.0] - 2026-11-09

Kept clips finish sooner, and opening a downloaded video as a file no longer takes over another project's folder. These are the fixes from both speed audits that change nothing in the finished clips: the speed audit (`docs/audits/speed-audit-2026-11-08.md`) and the efficiency audit run on a real PC (PR #86). The audit script itself is fixed too.

### Changed
- **Captions are heard ahead.** A render used to stop, listen for its captions, then encode, so the graphics card waited while Whisper listened, and the clips behind it waited for both. Over a week of real use, that listening was 79% of render time, and clips spent 56 minutes waiting in the queue. Now, while one clip renders, the clips queued behind it have their captions heard, in order, so their renders go straight to encoding. The words are the same; only when they're heard changes. A clip with nothing ahead of it renders at once, as before.
- **Whisper on the CPU uses every core.** faster-whisper uses 4 threads unless told otherwise, so a 6-core CPU heard captions on two thirds of it. It now uses one thread per physical core. It isn't measured yet on a 6-core PC; the next speed audit will show it.
- **Fewer FFmpeg runs per render.**
  - The moment of each scene cut, when a clip follows a face, is found in one FFmpeg run instead of one per cut, one after another. On a cut-heavy clip that was 9 runs and nearly half of finding the face. Same cut times.
  - The black first frame check is one run instead of three. Same frames.

### Fixed
- **Opening a downloaded video as a file used another project's folder.** Every Clip Radar download is called `vod.mp4`, and a video opened as a file got a project folder named after the file, so they all shared one `vod` folder, and opening one replaced the other project's details. A file called `vod` now gets a folder named after its own folder, and a folder that belongs to another video gets a short suffix. The same file opened again finds its own project.

### Not in this update
These need a quality check or a measurement on a real PC first:
- **Titles with greedy decoding or a smaller model.** Titles on the card took 329 minutes in the audited week. A blind test (`scripts/eval_titles.py`) decides it.
- **Captions from the card's words**, instead of hearing them again on the CPU. That changes captions, so it's the owner's call after a comparison.
- **Twitch downloads kept as MPEG-TS**, without the 9-minute rewrite to MP4. Seeking in a TS has to be measured first.
- **Loudness without single-pass `loudnorm`.** The result has to stay at −14 LUFS.
- **Opening a long video from a hard drive.** It's disk-bound: about 35 of 57 s was waiting for the drive. There's no code fix; an SSD would help.

### Speed audit script
`scripts/audit_speed.py`'s own problems, found on the test PC (efficiency audit §6):
- **No more hangs.** It no longer replaces `subprocess.Popen`, which hung the app in 3 of 4 runs. An audit hook notes each launch, and a watcher outside the app times it. Each run also has a deadline.
- **Only settings are copied.** Before, a run wrote its projects into the real projects folder and loaded the real render queue. Where things go, the queue, cleanup and the hotkey are never copied now.
- **Whisper on the graphics card works in a run**, as it does in real use (`whisper-vulkan` and `cuda` are linked too).
- **GPU load is sampled with `Get-Counter`**, so processes started later are counted. Before, it always read 0.
- **py-spy writes its profile** (`profile.txt`, collapsed stacks) for the first run of each input.
- **A relative `--out` works.**
- **The summary names projects that have chat but whose video was removed**, and the cleanup setting that removed them.

### Tests
- `tests/test_captions_ahead.py` (new, in CI): the clips behind a render are heard in order; a clip with nothing ahead, captions fixed by hand, or captions off isn't heard; a render waits for its clip's hearing instead of hearing it twice; cancelling and removing work.
- `tests/test_memory.py`: Whisper's CPU threads, per number of logical processors.
- `tests/test_framing.py`: three cut times from one FFmpeg run, the same as one run each.
- `tests/test_sources.py`: a project folder for a video file, including a downloaded `vod.mp4` next to another project's `vod` folder; neither project's details change.

## [4.48.1] - 2026-11-08

Each clip waits less after it's encoded, and a render cut short can't be counted as done any more. From the speed audit in `docs/audits/speed-audit-2026-11-08.md`.

### Fixed
- **A render cut short could count as a finished clip.** Renders are written with their index at the front, so a file cut short by a crash or a full disk still showed the right length, and FFmpeg read its end without failing (it only printed errors). The check now reads the whole file and stops at the first error.

### Changed
- **The first frame is checked once per render.** Every render checked the finished file for a black first frame twice, 3 FFmpeg runs each time, while the clip waited. It's now checked once, and again only after a render done over.
- **The end-of-file and sound checks are one pass.** They were two FFmpeg runs, one of them decoding up to 8 seconds of 1080×1920 video. Now one run copies the video's packets and measures the sound: about a fifth of the CPU (0.15 s against 0.72 s on a 30 s clip, development container). With the change above, the FFmpeg runs a clip waits for after encoding go from 9 to 5.
- **Thumbnails take the nearest keyframe** instead of decoding up to the exact frame: a third less CPU each. A frame a second or two earlier looks the same in the clip list. The frame picker still shows the exact frame.

### Tests
- `tests/test_black_cover.py`: the first frame is looked at once on a GPU and a CPU render, and a GPU decoder that blacks the first frame is caught and decoded again on the CPU, on the same encoder.
- `tests/test_render_lifecycle.py`: a render cut short with its header intact is refused, and the sound's peak comes from the same read.

## [4.48.0] - 2026-11-08

Titles and post captions say what happened in the clip more often: what viewers called it, what chat kept typing, and a caption with a line from the clip and a question, instead of a mood line that fits any stream.

### Changed
- **Specific beats generic.** A line said on stream used to be the title whenever there was one, however flat ("She burned a lot of energy"). Now only a strong line comes first. After it come what viewers called their clips of the moment and what chat agreed on, then a line that's only fair, then the templates. On a real boxing stream, "Did y 'all see that?" is now "TKO", and on Kai Cenat's Japan stream "Three, two, one Cut it!" is now "Kai got smacked".
- **Viewers' clip titles that only react are skipped.** "Yup", "LMFAOOOOO", "GGs……" and "OMFG" said nothing about the clip and still won when nobody spoke. "TKO", "ninja" and "theres a villager" are still used.
- **Chat's phrase is found on big streams.** It needed 12% of everyone who chatted, and on a big stream most of them only type LOL, so it was almost never used. It now counts against the chatters who typed something. On HasanAbi's stream, "Oh Baking soda baking soda take baking" became "How tf you make crack?" (a viewer's title), and the caption now leads with Chat: "Baking soda".
- **One word chat kept typing can be the title**, when chat agreed on no phrase and nobody said a good line: Chat kept saying "Mexico", Chat kept saying "Pollo". It needs at least 6 chatters and a tenth of those talking, and is shown the way chat typed it most (Chat: "Call it", not "call"). Everyday reactions ("yes", "perfect", "GG"), names, swearing and emotes never count.
- **Chat typing the stream's name back isn't a title.** On NMS BOXING 5 the title was Chat: "Nmsboxing", the channel's emote and the event's name. The stream's title and game, hashtags, a word repeated on its own, Twitch's own emotes (Jebaited, PogChamp) and channels' sub emotes ("caseohHamster") are left out now.
- **Post captions say something specific.** 81 of 84 captions on the test streams were mood lines ("Chat could not stop laughing at this one · jasontheween's stream 😂"). A caption now leads with something the title doesn't say: a good line said on stream, a viewer's clip title or chat's phrase. Then it asks a question for comments ("Who laughed first?", "Did you see that coming?") and says whose stream it is, with the hashtags at the end as before. For example "This one never gets old · KaiCenat's stream 😂" is now '"Jesus make this s*** out of me bro!" 😂 Rate this from 1 to 10 (KaiCenat on Twitch)', and "The whole chat lost it · caseoh_'s stream 😂" is now 'Chat: "Pig dawg" 😂 Did you laugh too? (caseoh_ on Twitch)'. With nothing specific it's still a line about chat, with the question. The question only asks; it never says what happened. A caption doesn't repeat the title in other words, or a line another clip of the stream already used.
- **Two sentences run together aren't a title.** Whisper often leaves out a full stop but starts the next sentence with a capital, and titles took both halves: "Kiss your lips No!", "He's already fluent in Korean Holy f***" (now "Oh my god, he's already fluent in Korean"). A line said over and over ("Bar Bar Bar Go bar"), or one that stops on "after" or "the", scores lower. Whisper's spacing is tidied: "Did y 'all see that?", "1 ,000 yen".

Blind test, two raters, 84 clips from 7 public Twitch VODs: the new titles won 63% of the comparisons that weren't the same (47 to 28), the new captions 85% (143 to 25). Details in `docs/plans/titles-v2.md`.

### Tests
- `tests/test_titles.py`: where Whisper's sentences split, the spacing, lines that stop mid-thought or repeat a word, viewer titles that only react, what beats what (a strong line, a viewer's title, chat's phrase, a fair line, one word chat kept typing, the templates), and captions: what they lead with, the question, whose stream, hashtags last, no repeats across clips, masking, and TikTok's length.
- `tests/test_chattitles.py`: the event's name, hashtags, a repeated word, sub emotes and Twitch's emotes are never a title; one word many chatters typed is, shown as typed; everyday reactions, names and a few people aren't; the share counts chatters who said something; and through the app, the VOD's title and game are left out.
- `scripts/eval_titles.py --baseline REF`: rates a git ref's built-in titles and captions against this checkout's, blind, titles and captions apart. `scripts/title_corpus.py` builds test projects from public Twitch VODs. Neither ships.

## [4.47.1] - 2026-11-08

Review's preview shows punch-in and a title moved off the face as the clip plays, the way the export has them.

### Fixed
- **Punch-in didn't show in Review's preview.** Since 4.45 the push toward the streamer was only in the exact preview and the export, so you couldn't see it while trying Subtle or Strong. The preview now pushes in on the same moments, with the same curve and the same amount: on Cam + game the facecam, on Whole frame and Cam only the picture, toward the face, and on Blur fit and Square blur the whole frame. The moments are worked out once per clip, so scrubbing stays smooth.
- **The preview showed a title on the streamer's face** where the export had moved it off. In a Whole frame clip that follows the face, a title you haven't moved now sits above or below the face in the preview too, by the same rule. Drag it and it stays where you put it, as before.

### Tests
- `tests/test_preview_extras.py` (new, in CI): what the preview is told about a clip (`POST /api/preview/extras`): the beats are the render's, none with Punch-in off, the face the render follows or none, and asking again works nothing out again.
- `web/`: the preview's zoom checked against the render's at known times, the title against the render's placement in each case (both worked out in Python), and which part of each layout pushes in.

## [4.47.0] - 2026-11-07

On a Twitch VOD, a clip can now be titled with what viewers called the clips they made of the same moment, and the download is smaller again.

### Added
- **Viewers' clip titles as title ideas.** Since 4.45 Clip Radar reads the clips viewers made from a Twitch VOD, but only used them for ranking. Their titles were written by people who watched the moment ("TKO", "scripted??", "AURA"), so now they're title ideas too. A viewer's clip counts when at least half of it is inside your clip, and the most viewed one is tried first. Titles that are only the streamer's name, the stream's own title (what Twitch fills in when nobody named the clip) or under 3 characters are skipped. It comes after a strong line said on stream and before chat's phrase, is tidied like every other title (no shouting, swearing masked, your content check's masking), and isn't given to two clips of the same stream. It follows Settings › Titles and captions › "Titles from what chat said", so switching that off turns these off too. **T** in Review still cycles through the other titles.

### Changed
- **A smaller download.** The installer is down to 187 MB (4.46.0's was 238 MB) and Clip Radar takes 482 MB on disk (was 626 MB). 4.46.0 picked up a test build of FFmpeg by accident, with two programs of 162 MB each. Clip Radar now always ships the same FFmpeg release, 9.0.2, checked against a fingerprint, in the build where ffmpeg and ffprobe share one set of libraries. Settings › Downloads and tools gets the same build, and replaces the old FFmpeg files cleanly.

### Tests
- `tests/test_twitchclips.py`: which viewer clips count (at least half inside the clip), most viewed first, and the titles left out.
- `tests/test_titles.py`: a viewer's title beats the templates and chat's phrase, loses to a strong line said on stream, is tidied and masked, and isn't reused across clips.
- `tests/test_chattitles.py`: a clip of a Twitch VOD gets the viewer's title, the next clip of the same moment gets chat's phrase, and switching chat titles off turns it off.
- `tests/test_llm_prompts.py` (new): the prompt and answer checks for the local-AI title test (`scripts/eval_titles.py`, issue #49 phase 0). Nothing in the app uses them yet.
- `tests/test_tools_setup.py`: the FFmpeg download is pinned and checked, falls back to the mirror when it doesn't match, and an update from the old build, to a newer one or back to the mirror's never leaves a mix of files.

## [4.46.0] - 2026-11-07

Hands-free never sends a clip the content check held back to your campaign's Discord on its own, and each clip says what Clip Radar did with it.

### Changed
- **A clip the content check holds back isn't sent to Discord on its own any more.** A campaign set to send each clip as it renders sent every render, flagged or not. Now a clip with a high-risk flag you haven't decided on (with Settings › Content check › "Hands-free: hold back clips with serious flags" on), or with flags you haven't reviewed (when unreviewed flags block renders), waits for you. So does a clip shorter or longer than its campaign allows. Exports says why under "What happened". Flags you accepted, dismissed or fixed in Review don't hold it. The Discord button in Exports sends it as before, and is never held back.

### Added
- **What happened.** Under a live moment in Review, and for a clip in Exports, a short list of what Clip Radar did with it on its own, newest last: sent to be captioned and titled, queued to render, sent to Discord. Anything it held back or that failed says why, for example "Not sent to Discord on its own: Held for review: Hate slur". Clips nothing happened to show no list. The same record is at `GET /api/autopilot/<project>/<clip>` for bug reports.

### Tests
- `tests/test_autopilot.py`: the gate for a rendered clip (the campaign's length, flags you decided on in Review, a clip whose project isn't open after a restart), the Discord step held by the content check, held by the campaign's length, sent when clean and never held when you send it by hand, and the new API.
- `tests/test_autopilot_pin.py`: a new case 12 for the one behaviour this release changes on purpose: a held clip you render yourself isn't sent to Discord on its own. Cases 1 to 11 are unchanged.
- `tests/test_campaigns.py`: a clip shorter than the campaign wants renders but isn't sent on its own (sending it from Exports still works); one the right length is sent with the video.
- `web/`: the "What happened" lines, in Exports and under a live moment in Review.

## [4.45.1] - 2026-11-05

Opening a video with a big chat is a few seconds quicker, and reopening it too.

### Changed
- **Chat is read once per open.** After finding the moments, Clip Radar weighed every chat message a second time to work out how fast chat was speeding up, and did it again each time you reopened a video. For a 9-hour stream with 300,000 messages that was about 3.3 seconds each time, in plain Python. The chat's per-second reaction is now kept with the analysis (and saved with it), so that step takes 0.05 s. Clips, scores and reasons are the same as before. A video opened with an older version reads its chat once more the first time, then not again.

### Tests
- `tests/test_chat_once.py` (new, in CI): opening weighs each message once and reopening none, every signal comes out as before, an analysis saved by an older version still opens, and a video without chat.

## [4.45.0] - 2026-11-05

The clips viewers made from a Twitch VOD now help rank it, an optional punch-in zoom, titles that keep off the streamer's face, Upload to TikTok fixes, and fixes from an audit of VOD downloading (`docs/audits/vod-download-audit-2026-11-05.md`).

### Added
- **Clips viewers made count when ranking a Twitch VOD.** When people watch a stream or its VOD, some of them clip what they liked. Clip Radar reads the clips made from the VOD you open, with how many views each got, and moments several people clipped rank higher. The clip's reason says so: "clipped by 4 viewers, 12k views". This finds what chat and sound miss: a quiet clutch play, or a moment chat was too busy to react to. It needs no sign-in. Twitch only shows the channel's 100 most watched clips for each period, so on an older VOD it's the clips that stood out. It's looked up again after 6 hours, since clips keep being made from a VOD for days. Without clips, or offline, ranking is as before.
- **Punch-in** (Review › Layout): a short push toward the streamer on the clip's biggest moments (up to 4, at least 4 seconds apart), fast in, held for a second, then slowly back out. **Subtle** goes 8% closer, **Strong** 14%. On Cam + game it pushes in on the facecam. The moments come from the clip's own score peaks, so a flat clip gets none. It shows in the exact preview and the export. Off by default.
- **A warning when a video is only on offer in low resolution.** YouTube sometimes offers only 360p to a client it doesn't trust, and the whole video downloaded before the blur showed. The link check now says so up front, with what to do. The download goes on, since some videos really are 360p.

### Changed
- **A title you haven't moved keeps off the streamer's face** in Whole frame clips that follow the face. When the face sits under the title, the title goes above the face if there's room under TikTok's top buttons, or below it if that stays clear of the captions. A title you dragged stays where you put it. The Review preview still shows the title where it starts (fixed in 4.47.1).

### Fixed
- **A Twitch VOD stopped while it was being put together was reused broken.** yt-dlp joins a Twitch download in place: the pieces become `vod.mp4` first, then FFmpeg rewrites it into a real MP4, which takes about 6 minutes on a 9-hour VOD. Pausing, cancelling, a stall, closing Clip Radar or a crash during that left the unjoined file, and every later open said "VOD already downloaded, reusing it". The preview wouldn't play it, seeking was off, and clips could come out blank. It's joined now when it's opened again, and the half-written copy is removed.
- **A VOD downloaded by TwitchDownloader and stopped part way was reused as finished.** It writes to its own file now, which only becomes the VOD when TwitchDownloader says it's done. A file left like that by an older version, which can't be read, is downloaded again. Nothing is deleted when Clip Radar can't check the file.
- **A stuck TwitchDownloader download waited for ever.** It now has the same stall check as yt-dlp: 3 minutes with nothing printed and nothing written stops it.
- **A stuck sound-only download held the whole job** after the video had finished. It now gets 3 more minutes, then the video itself is listened to.
- **Resuming a big download on a nearly full drive was refused**, because the space check asked for the whole VOD twice, including what was already downloaded.
- **Twitch chat downloads** end with Clip Radar, like the video's, and a chat download stopped part way no longer leaves a cut-off `chat.json`.
- **Download errors pointed to controls that are gone** ("Home › Advanced › Sign in with", "More options"). They now say Settings › Downloads and tools › Use cookies from, Settings › Twitch, and Update downloader.
- Settings › Storage's cleanup of old temporary files also removes a stopped join and TwitchDownloader's unfinished file.
- **Upload to TikTok said "Upload stopped" for the wrong reasons, and could upload a clip twice.**
  - When a script on TikTok's page failed (TikTok changed something), it was taken for the TikTok window going away: the whole upload started again, so the video went up a second time. Then it said "Lost Clip Radar's TikTok window" and opened TikTok Studio in your own browser as well. It now says which step stopped (putting the video in, typing the caption, pressing Post) and leaves the window as it is for you to finish.
  - It never starts again once Post has been pressed, which could have posted the clip twice. If the window goes away after that, it says to check your TikTok profile first, since the clip may have been posted.
  - An upload that was stopped (Clip Radar closing) or failed in an unexpected way stayed "Uploading…" for good. It now ends as stopped, with the reason.
  - One status check that didn't get an answer (the app busy for a moment) ended the progress shown under the button while the upload carried on. The button came back on, and the panel said Clip Radar had been closed. It now keeps checking, and only gives up after 10 seconds without an answer.

### Tests
- `tests/test_download.py`: a real MPEG-TS joined on reuse, an unreadable MP4 downloaded again, nothing deleted without FFprobe, the space check for a resumed download, a stand-in TwitchDownloader that fails, finishes and hangs, and the low-resolution warning.
- `tests/test_twitchclips.py` (new, in CI): which of Twitch's periods, only this VOD's clips, each clip once, a stand-in Twitch, saved and reused, Twitch unreachable, the signal, the ranking and the reason.
- `tests/test_punch.py` (new, in CI): the beats, off and no beats leaving the filter as it was, and every layout rendered with the same length, size and frame count, pushing in from the centre and back out.
- `tests/test_title_place.py` (new, in CI): where the title goes for a face under it, a face clear of it, a dragged title and a face that fills the frame.
- `tests/test_studio_retry.py` (new, in CI): Upload to TikTok starts again only when the window went away, never after Post was pressed, and a page that changed is named as the step that failed. `web/`: the stopped and after-Post messages.

## [4.44.0] - 2026-11-05

Review is easier to scan: scores coloured by grade, a red or yellow flag on clips to check, a wider clip list and a calmer header.

### Changed
- **Clip scores are coloured by grade** in Review's clip list and the clip's header: 80 and up green, 70 to 79 yellow, under 50 red, 50 to 69 plain. The number is always shown with it.
- **A clip with content flags shows a small flag** before its title: red when one of its open flags is serious, yellow otherwise. It replaces the yellow "!", which looked like a yellow score next to it.
- **Review's clip list is wider** (250 to 340 px), titles get two lines before they're cut, and the To review / Skipped / All / Flagged tabs never break mid-label.
- **Keep or skip several at once** is folded under one line above the list. It's an occasional action, so it no longer pushes the clips down every time.
- **Review's header** keeps the stream's facts on the left and its tools on the right: Tuned to your picks, Detection settings (now a button, with the current settings in its tooltip), Deep scan and Writing titles.
- **Home:** Past broadcast or video is the wider card, with Live stream beside it.
- **README screenshots** are new, taken from the app on a generated sample video. `scripts/readme_shots.py` retakes them. The live clipping picture is replaced by the Layout tab, since without a real stream it could only show a session still connecting.

## [4.43.0] - 2026-11-05

The previous UI is gone, and fixes from a second design audit, this time of the running app (`anti-slop/audit-002-2026-11-05.md`).

### Removed
- **The previous UI.** The page you could still open with "Previous UI" (top bar and Settings › About) is removed, along with that button and the `CLIPRADAR_UI=legacy` setting. Your clips and settings were always shared, so nothing is lost. An old `/legacy/` link now opens the app.

### Fixed
- **On a narrow window, Exports and Settings › Content check scrolled sideways.** Their tables were 12 to 15 px wider than a phone-width window. Now only the table scrolls when it has to, and Exports' columns are tighter there.
- **Home › "The video is" cut off its first choice mid-word.** The choices are short now (Automatic, A stream or long video, Already a clip), and what the chosen one does is written underneath.
- **Green only means "do this" or "selected".** High clip scores in Review are bright and bold instead of green, and the overview draws the loudest moments in light grey. The selected clip and kept clips stay green.
- **Home › Running now** mixed buttons and underlined links for the same kind of action. Open, Pause, Cancel, Stop and Hide are all buttons now (Cancel in red).

### Changed
- **Review with no video open** lists each open video with how many clips are left to review, how long it is and what it is, instead of a bare file-name button. Live sessions show how many moments they have so far.
- **Exports, empty:** "Review" in "Keep a clip in Review" is a link.

### Tests
- `tests/test_api_contract.py`: with no React build, `/` says how to build it (503), `/legacy/` opens the app, and `/ui/app.js` is gone.
- `tests/test_preview_fallback.py` runs in the React UI (it ran on the previous page); `test_studio_handoff.py`, `test_live_switch.py`, `test_web_*` drop their previous-UI passes. CI runs `tests/test_ui.py` once.
- `web/src/prefs.test.ts`: the render defaults are pinned in the test, since the page they were compared with is gone.

## [4.42.1] - 2026-11-04

Small visual fixes from a design audit (`anti-slop/audit-001-2026-11-04.md`): fewer decorative chips, and content-check severity you can read without colour.

### Fixed
- **A content-check flag's severity was shown only by colour.** A red or amber stripe down its left edge was the only sign of how serious it was. Each flag now says Serious, Medium or Mild, the same words Settings › Content check uses, in that colour.
- **Settings group headings** (Clips, Posting, Finding clips, App) were small spaced-out capitals. They're now ordinary text, set apart by weight and grey.
- **Settings › Clip ranking** marked its lists with small capsule chips (FACTS, LEARNED, BUILT IN). They're now plain text in brackets after the heading.
- **Fully rounded tags everywhere.** The Active campaign tag, clip scores, the version tags in Updates, "Tuned to your picks", the exact preview's close button and the Settings menu on a narrow window now use the app's normal corner. Only the live indicator and the menu's counts stay round.
- **README:** a plainer banner (the logo and name on graphite, without the grid, glow and chips), and the version badge is green like the app instead of the old yellow.

### Removed
- An unused style for the old "preview" tag.

## [4.42.0] - 2026-11-04

Auto-frame is quicker and works with every layout, and titles and captions size themselves to fit.

### Fixed
- **Auto-frame was slow.** It read 24 frames one after another, each with its own FFmpeg that opened the whole video (a 9-hour VOD's index is tens of MB) and then decoded up to 2 s of frames to reach the exact moment. Now 4 read at once, and each decodes only the keyframe it lands on (a facecam doesn't need the exact moment). On a 5-minute 1080p60 test video reading took 0.7 s instead of 3.3 s, and a long VOD saves more. The look also starts while a new video opens, so pressing Auto-frame (or the automatic run) usually gets its answer at once. A file whose keyframes can't be found that way is still read exactly.
- **Auto-frame only worked with Cam + game.** It always switched to Cam + game or Whole frame, so on Cam only, Blur fit or Square blur pressing it threw your layout away, and a new video was only framed by itself while you were on Cam + game with the box in its default corner. Now it frames the layout you're on:
  - **Cam + game and Cam only:** the box goes around the facecam. With no facecam the box stays where it is, and it says so.
  - **Whole frame:** follows the person on screen.
  - **Blur fit and Square blur:** the picture is centred on the person.
  - If you haven't chosen a layout (or the camera box is still in its default corner), it picks one, as before.
  - Opening a new video runs it in every layout, but it only fills in what nobody set: a box you drew, Follow face turned off and a focus point you moved stay as they are. The new UI runs it too (it only ran when you pressed the button).
- **A long word in a big title or caption ran off the sides of the frame.** A single word can't wrap, so at 300% "UNBELIEVABLE" was cut off on both sides.

### Added
- **Auto size (Text › Title and Text › Captions, on by default).** A short title gets up to 30% bigger and a long one smaller (to 60%) so it stays within three lines. A caption gets smaller when its longest word wouldn't fit, and never bigger. Text › Size is still the size it starts from; turn Auto size off to use exactly that. The preview in both UIs picks the same size as the render. Auto size is kept in saved caption styles.

### Tests
- `tests/test_framing.py`: Auto-frame for each layout (keeps Cam only, Blur fit and Square blur; boxes the facecam; centres on the person; on opening a video, leaves a drawn box, Follow face and the focus point alone), the frames read at once find the facecam, a file whose keyframes can't be read the fast way is read exactly, and the look is saved.
- `tests/test_captions_anim.py`: a short title grows, a long one shrinks, off is Text › Size, a long word at 300% fits in every font, a caption only shrinks. Rendered with libass, the long word ran off both sides before and is inside now.
- `web/src/features/review/draw.test.ts`: the preview's sizes are the render's (the same numbers).
- `tests/e2e.py`: Auto-frame on Cam only and on Square blur through the app.

## [4.41.2] - 2026-11-04

Long YouTube videos that stopped while their video and sound were being joined.

### Fixed
- **A long YouTube video's download stopped near the end with "The VOD download stopped for 3 minutes with nothing written".** YouTube sends the video and its sound as two files, and yt-dlp joins them with FFmpeg's +faststart: once the joined file is written, it's rewritten in full to move its index to the front, and the file doesn't get any bigger while that happens. On a 9-hour, 18 GB video that took over 3 minutes, so the stall check stopped a join that was nearly done. The join is now written once, with the index at the end, as Twitch's has been since 4.30; Clip Radar plays the video from disk, where the index's place doesn't matter.
- **The bar froze for the whole join.** When the sound was already down (listened to while the video downloads), only the video reported progress, which reached about 97% of the download, short of the 99% that switches the bar to "Putting the video together". It now switches when the joined file appears, and shows how far the join has got.

## [4.41.1] - 2026-11-04

Review clips that stopped instead of looping, and blank clips that now leave a trace in the error log.

### Fixed
- **A live moment's clip could stop at the end of its file in Review.** A moment's analysis can run up to about 1 s past its MP4. Writing the title moves a cut to the end of a sentence, and that end was only kept inside the analysis, so it could land past the end of the file, and a hand trim could too. Cuts now stop at whichever is shorter, the file or the analysis. A clip that still reaches the end of its file loops from its start instead of stopping.

### Changed
- **The Review player's media errors go to the error log** (Settings › About › Error log), once per video: the error code, what the window said, whether the video had played, and how often it was reloaded. A clip that goes blank now leaves a record next to whatever titles, captions or renders were doing at the time (issue 42).

## [4.41.0] - 2026-11-04

"Your PC ran out of memory" only when it did, face following that keeps up with cuts and finds people standing back, fewer clips called too dark, titles that say what happened, and radar sounds.

### Fixed
- **"Your PC ran out of memory" on PCs with plenty free.** Any error with "out of memory" or "Cannot allocate memory" in it was called the PC's memory. Two were not:
  - **The graphics card's memory.** Since 4.38.2 a render's captions run Whisper on the card alongside titles, Deep scan and the GPU encoder. The card running out part-way through a clip went straight to the render, with censoring on as "Your PC ran out of memory" (with censoring off, the clip lost its captions). Now that clip is heard again on the CPU, and Whisper stays on the CPU for 10 minutes before the card gets another try. A render that still fails on the card's memory says so: close games or other programs using the graphics card, or turn off "Use the GPU to encode".
  - **FFmpeg's "Cannot allocate memory"**, which it also says for failures that have nothing to do with memory. With your PC's memory not short, the message says how much was free, and that it's FFmpeg refusing the clip. A layout that couldn't be built is reported as the layout again, where an extra "Cannot allocate memory" line had made it a memory error.
  - Your PC's memory is blamed only for Python's own MemoryError, or when free memory really is under 0.75 GB. All three can be retried.
- **"Most of this clip is very dark" on almost every clip.** A frame counted as too dark when its average brightness was under 38 of 255, which a streamer lit by their screen in a dark room is (about 31), as are a night scene with a HUD and an RGB-lit room. Now it's too dark only when it's dim and under 3% of the picture is bright enough to see: those three pass, nearly black footage is still caught. A dim picture is also checked for blur at its own contrast, so a sharp low-light clip isn't called blurry, and a blurred one still is.

### Changed
- **Follow face (Layout › Whole frame):**
  - **Cuts.** In an edited video the crop panned across a cut at its usual speed, so after a cut to someone on the other side they were out of the picture for up to 2 seconds. Cuts are found now (the picture and its colours change at once; a camera moving doesn't count), timed to the frame, and the crop jumps with the video. Each shot is framed on its own, and a shot with nobody in it goes to your Focus point.
  - **Faces further away.** A face under about an eighth of the picture's height (someone standing back, a wide shot) was too small to find: 1 to 3 frames in 16 with a face 90 px tall in 1080p. When the first look misses the face in some frames, it looks again at twice the size, a quarter at a time: 15 to 16 in 16. That look takes about 5x as long, so it only runs when needed; framing is still saved per clip.
  - **A turned head** scores lower with the face finder: a weaker find now keeps the face already followed, but a weak one somewhere else still doesn't move the crop.
  - On a test video with a cut and a wide shot, the whole face was in the crop in 48% of frames, and is in 100% now. Frames are read and looked at 32 at a time: a long clip's frames, and 4x their size again while being looked at, were all held in memory at once.
- **Titles say what happened.** A line counted as a good title for being 3 to 8 words long and said near the peak, so "Let's see if that's true" could be one. Lines with something specific in them (a spider, a cliff, the queen) now come first, and a flat line with nothing specific isn't used as a title. YouTube's automatic captions (no punctuation) were cut into pieces every few words ("In my life it's literally the size", "One of those faces"); now they're cut where a clause starts or the speaker pauses ("It's literally the size of my head"), and "he goes" before a quote is dropped ("Are you famous"). On 10 sample clips, 10 titles say what happened, where 6 did.
- **Post captions** no longer repeat the title in quotes when there was no chat reaction to describe: they use the next best line said, else "A moment from X's stream" (or "video", for YouTube and X).
- **Caption lines** are balanced and don't end on a word that leads into the next. They were cut every N words (Text › Words per line), so "I went to the | store" and a word left on its own were common. Lines are still at most N words; a comma is a good place to break. The preview in both UIs breaks lines the same way as the render.
- **Notification sounds are radar sounds**, made by Clip Radar instead of Windows' standard beeps: a blip when a clip is added to the queue, two pings locking on when it's ready, a blip when Ctrl+Alt+C grabs a clip and a falling tone when it can't. They're saved once as small WAV files in Clip Radar's data folder. Settings › Export format › Sounds still turns them off.

### Tests
- `tests/test_render_lifecycle.py`: with 12 GB free, the graphics card's memory, FFmpeg's "Cannot allocate memory" and a layout failure aren't "Your PC ran out of memory"; with 300 MB free, they are. These failed before the fix, with the reported message.
- `tests/test_gpu.py`: Whisper running out of graphics memory mid-clip hears it again on the CPU, and stays there for a while.
- `tests/test_quality.py`: a dark room with the streamer lit isn't too dark or blurry; blurred, it's blurry; nearly black with a small overlay is still too dark.
- `tests/test_framing.py`: the crop jumps at a cut and holds each shot, a weak detection keeps the followed face but doesn't pull the crop elsewhere, cuts are found but a moving camera isn't one, and on a real video (with FFmpeg) both cuts are found and the face stays in the crop.
- `tests/test_titles.py`: automatic captions cut on clauses, what happened over a reaction to it, no flat line as a title, a caption that doesn't repeat the title.
- `tests/test_captions_anim.py` and `web/src/features/review/draw.test.ts`: the same caption-line cases in the render and the preview.
- `tests/test_sounds.py` (new): each sound is short, ends cleanly, is a WAV Windows can play and is written once; "ready" rises, "lost" falls.

## [4.40.0] - 2026-11-02

Upload to TikTok is quicker and stops less often on the caption, and Skip in Review goes up to scored under 90.

### Added
- **Skip clips scored under 75 or 90** (Review › To review). The new UI only offered 40, 50 and 60; the original page had 75 but not 90.

### Changed
- **Upload to TikTok is quicker.** The first upload after the TikTok window opened loaded TikTok Studio twice: the window opens on the upload page, and Clip Radar loaded it again. A page that's still empty is used as it is. The panel also shows each step, and the end, sooner (it checked every 0.7 s; now every 0.25 s).

### Fixed
- **"The caption didn't go in as written" stopped uploads whose caption was fine.** TikTok's editor gives the caption back with invisible characters around hashtags, and an editor can draw emoji as pictures its text leaves out, so a caption with an emoji or a hashtag could never read back the same. The words and hashtags still have to match exactly. When they don't, the log now has what TikTok's box showed.
- **Clicking Upload to TikTok twice started two uploads of the clip.** The button only turned off once Clip Radar answered; it turns off on the click now (both UIs).
- **Switching clips during an upload showed its steps on the other clip** (new UI).
- **Copy caption under a finished clip copied the caption without your edits** from the TikTok caption box. The new UI has the one in the TikTok panel only; the original page's copies the caption as edited.

### Tests
- `tests/test_studio_auto.py`: a caption TikTok's editor redraws (emoji as pictures, invisible characters around hashtags) is posted; a different word or hashtag is still a different caption. It failed before the fix, as on TikTok.

## [4.39.1] - 2026-11-02

Clips from YouTube videos without chat start and end on whole sentences, and keep a scene together.

### Fixed
- **Clips cut on YouTube's captions started or ended inside a sentence.** YouTube times each word to end where the next begins, and a cut moved to a sentence's end was padded 0.35 s past it, into the next sentence's first word ("...massage experience. We got"). The padding now stops where the next word starts (and where the last one ends, at the start). On a 28-minute vlog, 5 of 7 clips started or ended a word into the next sentence; now none do.
- **A setting could undo another saved at the same moment.** Two saves at once (leaving one Caption words box for the other, say) each read the settings before the other had written, so the last one put the first back. In a test, 39 of 40 such pairs lost one; now saves take turns.
- **`>>` in YouTube's captions.** It marks someone else speaking. It was a word in captions and titles; now it isn't, and cuts and lines that land treat it as the end of a sentence.

### Changed
- **One scene, one clip.** In a talked-through video without chat, two moments up to 10 s apart are one clip (up to your longest clip length): the same vlog's "before the massage" and "after it" were two clips 9 s apart, and are one 51 s clip now. With chat, or with nothing said, they stay apart as before.

### Tests
- `tests/test_ytextra.py`: cuts on back-to-back caption words, `>>` as a sentence end, and one scene across a pause.
- `tests/test_exports.py`: two settings saved at the same moment are both kept.
- `tests/test_retry.py`: waits for the ready sound after a retried render shows done (it could be checked in between on a slow machine).
- `tests/test_ui.py`: Keep and render for the top 3 waits until all three are queued, not a fixed 2.5 s (a slow CI runner had queued 1).

## [4.39.0] - 2026-11-02

More clips from YouTube videos without chat.

### Changed
- **YouTube videos without chat found only 3 clips, all graded low.** Without chat, Most replayed or timestamped comments, a clip could only come from the sound, and an edited upload's volume barely moves. A 28-minute vlog's best moment graded 53, and anything under 50 was left out after the first 3. Now YouTube's captions help rank: lines that land (short and punchy, laughed at, or said in a sudden change of voice) count, and the clip says "a line that lands". Captions only rank where there's no chat. Videos without chat are also graded on the scale they can reach, since chat alone can add up to 6 points to a stream's moment. On the same vlog: 7 clips graded 52 to 73, where there were 3 graded 39 to 53. Twitch VODs and videos with chat replay are ranked and graded as before.

### Fixed
- A swear YouTube's captions hide (`[ __ ]`) was three words in titles and captions: it's one word now.

### Tests
- `tests/test_ytextra.py`: a line that lands is where the score peaks, captions don't rank with chat, and a video without chat is graded on its own scale.
- `tests/test_signals.py`: weak moments in a video without chat are still not added to fill the count.

## [4.38.3] - 2026-11-01

Captions catch more clips with loud backgrounds.

### Fixed
- **Captions still thin on some loud clips.** 4.38.1 listened again on the card only when the speech detector had kept under half of a clip, which missed a 24 s clip it had kept 77% of: 23 words on the CPU against 60 on the card. Now the words decide. Captions of 20 s or more with under 1.2 words a second are heard on the card as well, and its words are used when it heard at least 1.5 times as many. A clip that really is quiet keeps the CPU's words, and costs about 20 s more. Across 12 real clips, 2 used the card, 3 were checked and kept the CPU's words, and 7 never needed it.

### Tests
- `tests/test_gpu_choice.py`: which captions are heard on the card and whose words are kept.

## [4.38.2] - 2026-11-01

Renders no longer wait behind titles and Deep scan.

### Fixed
- **Renders crawled while titles or a Deep scan were running.** A render's captions had to wait their turn behind any Whisper work on the same video, even though they run on a different part of the PC. Replaying a real session on a 4.6-hour VOD (31 titles and a Deep scan, then 3 renders), the wait went from 35 to 62 s per clip to none, and the renders from 120, 89 and 74 s to 97, 56 and 35 s. Titles and Deep scan still run side by side with renders, and a title heard at the same time never replaces a caption's more exact words.

### Changed
- The render's `Timing` line now shows the time spent waiting for other listening, reading the sound and in Whisper.

### Tests
- `tests/test_gpu_choice.py`: a caption doesn't wait for a title being heard, and a title heard meanwhile gives way to the caption's words, in part or whole.

## [4.38.1] - 2026-11-01

Captions no longer stop partway through a loud clip.

### Fixed
- **Captions missing from clips with loud backgrounds.** faster-whisper's speech detector can take people talking on a busy street or over music for noise, and Whisper then never hears them. On one 73 s clip it kept 19 s, so the captions stopped after about 10 s. When it keeps less than half of a stretch of 20 s or more and Whisper can run on your card, that stretch is now heard again on the card: the same clip went from 21 words to 87, reaching its end. Other clips stay on the CPU, whose timing is more exact. This takes a little longer on those clips (about 25 s for that one), and the log says when it happens. It needs Automatic under **Whisper runs on**, on an AMD or Intel card with that model already there.

### Tests
- `tests/test_gpu_choice.py`: when a caption is heard again and when it isn't, and that a failure on the card keeps what the CPU heard.

## [4.38.0] - 2026-11-01

Clip Radar now records how long each step takes.

### Added
- **Step timings.** Opening a video, titling clips and each render now write one `Timing` line to `clipradar.log`, with the time for each step, such as waiting for other moments, reading the sound, Whisper on the card or the CPU, finding the face, captions, encoding and checking the file. A hands-free moment's render line also includes how it got there. `GET /api/timings` lists the recent ones. This only measures: nothing runs differently.

### Tests
- `tests/test_timing.py`: what adds up, what a job's steps report, and that nothing has to be timed.

## [4.37.3] - 2026-11-01

Live titles stay on the graphics card while a game is running.

### Fixed
- **Live titles took up to 17 minutes while a game was running.** A game slowed Whisper on the card past the length of the sound, and after two such runs Clip Radar left the card until it restarted. The titles then went to a CPU the game had already filled. Measured with Cyberpunk 2077 and large-v3 on an AMD GPU: 59 s on the card for 45 s of sound, against 154 to 1042 s per title on the CPU. A slow run now counts against the card only when the CPU has room.
- **The card comes back.** When Whisper does leave the card, it gets another try after 10 minutes instead of waiting for a restart, so closing a game or a driver recovering no longer leaves the CPU doing the work all session.
- **Saying why.** The log now records when Whisper leaves the card and the reason, and Settings says the card stopped instead of "no GPU support installed".

### Tests
- `tests/test_gpu_choice.py`: a slow run with a full CPU stays on the card, a slow run with room moves to the CPU, the card gets another try, and one more failure turns it off again.
- `web/`: the Settings message (Vitest).

## [4.37.2] - 2026-11-01

Captions no longer download a Whisper model they don't use.

### Fixed
- **A 3 GB download nothing used.** On AMD and Intel cards, burning captions with a model not yet on the card downloaded that model in the background, up to 3.1 GB for large-v3, even though captions stay on the CPU unless you choose Graphics card under **Whisper runs on**. They no longer fetch it or check how busy the card is, and Settings gives the real reason captions run on the CPU.
### Tests
- `tests/test_gpu_choice.py`: a caption fetches no model and reads no load in Automatic, and still fetches its model when you put Whisper on the card.

## [4.37.1] - 2026-10-31

Upload to TikTok gets past the browser failing to open, and the app fits big monitors.

### Fixed
- **Upload to TikTok stopped with "The browser window didn't open".** A browser could hold Clip Radar's TikTok profile with no way for Clip Radar to drive it, sometimes with nothing on screen, and every start was handed to it and lost, so closing Edge windows didn't help. That browser is now closed, found by the exact profile so your everyday Edge or Chrome is left alone, and the window opens again. If it still can't open, TikTok Studio opens in your own browser, with the video selected and the caption copied, so there's somewhere to finish.
- **Upload to TikTok stopped with "Lost Clip Radar's TikTok window" on Edge signed in to an account.** Edge lists its own sync dialog as a page, and Clip Radar could pick it as its tab. The browser's own pages are never used now.
- **Big monitors.** On 1440p, 4K and larger screens at Windows' 100% scale, everything was drawn tiny with most of the screen empty. The whole app now scales up with its window (1.25× to 2.25×), Home and Settings sit in the middle, the Exports preview is bigger, and the window opens maximized on a big screen. The timelines stay sharp at every scale. Ultrawides that aren't tall keep their working height. This is the current UI; the Previous UI is unchanged.
- The tabs above Review's clip list no longer wrap or cut off "Flagged".

### Tests
- `tests/test_studio_auto.py` (in a real browser): a browser holding the profile is closed and the upload goes on, a browser on a similar profile is left alone, and the browser's own pages are never picked as the tab.
- `web/`: where the failed upload message sends you (Vitest).

## [4.37.0] - 2026-10-31

Whisper now runs on AMD and Intel graphics cards, and Clip Radar picks the card or the CPU for each job.

### Added
- **Whisper on AMD and Intel cards.** Settings › Performance › Graphics card offers a download of about 0.5 GB: whisper.cpp built with Vulkan, checked by SHA-256 and removable. Measured on an AMD GPU with large-v3: about 2x real time against 1.5x on the CPU, and about 94% less CPU time, which keeps a live session from falling behind on titles. Not yet tried on an Intel card.
- **The card or the CPU, per job.** Clip Radar finds your card and reads how busy it and the CPU are. Titles and Deep scan run on the card. Final captions stay on faster-whisper on the CPU, because its words and timing are more exact. While a game or full render slots have the card and the CPU has room, titles move to the CPU. Settings shows where each job last ran and why, and **Whisper runs on** can fix it to Automatic, Graphics card or CPU. NVIDIA cards with GPU support work as before.

### Changed
- A bigger Whisper model for the card downloads in the background the first time it's asked for, while the CPU carries on.
- Whisper on the card falls back to the CPU on its own: for one clip after a failure, and until a restart if it fails twice in a row or runs slower than the sound.
- Deep scan's automatic model is 'small' when the card runs Whisper, as on NVIDIA.

### Fixed
- A caption rendered after a title reused the title's transcript. Words the card heard for a title are now heard again on faster-whisper before they're burned into a clip.

### Known limits
- Whisper on the card doesn't use the names and emotes prompt, so a title can misspell them. A context big enough to keep the prompt scored lower in testing.
- Choosing **Graphics card** for captions loosens their word timing (about 220 ms against 80 ms in testing).

### Tests
- `tests/test_gpu_choice.py` (new, in CI): finding the card, reading load, every choice by task and load, the stand-in whisper-cli's words, failures and the CPU taking over, a title's words never reaching a caption, and the download.

## [4.36.0] - 2026-10-30

Better titles, captions and hashtags; Upload to TikTok gets past more of what used to stop it; the graphics card does more of the work; and Clip Radar lets go of memory it held on to.

### Changed
- **Titles and captions.**
  - The mood is read the way clip detection reads chat, each chatter once: a laughing wave with some "L"s in it is funny, not a fail.
  - What chat was talking about becomes part of the title when chat clearly agrees on it ("Chat lost it over the haircut", "Can someone explain the car"): a thing at least 4 people mention, and say "the hair" or "his phone" about, never a reaction, emote, slang ("cap"), name or swear word.
  - Larger pools for every mood, and title B and the post caption no longer repeat across a stream's clips: on 25 clips from a real IShowSpeed stream, 25 different titles, 24 titles B and 24 captions, against 20, 6 and 5 in 4.35. The caption credits the streamer a few different ways.
- **Hashtags.** The streamer, the game being played at the clip (Twitch's chat replay says which, chapter by chapter, for a stream that changed game; #gta5, #minecraft, #justchatting), what chat was talking about, the mood (#funny or #funnymoments, #awkward or #cringe...), the streamer's clips tag (#ishowspeedclips) when there's room, then the platform. #gaming only on a game (every YouTube video got it), no #twitchclips on every clip, and no #lol (it's League of Legends too).
- **The graphics card does more.**
  - H.265 clips encode on the GPU (NVIDIA, Intel or AMD); they were always encoded on the CPU, the slowest way.
  - The GPU decodes the source video too. A video it can't decode, or a black first frame, is redone with the CPU decoding.
  - At most 3 clips encode on the GPU at once (NVIDIA's cards refuse more); more renders encode on the CPU alongside instead of failing.
  - Whisper tries float16, then int8_float16 (half the graphics memory), then the CPU; a card float16 didn't fit on went straight to the CPU.

### Added
- **Settings › Performance › Graphics card**: what runs on it (encoding, decoding, Whisper), and with an NVIDIA card **Download GPU support for Whisper**. Whisper only runs on the GPU with NVIDIA's CUDA libraries (cuBLAS, cuDNN 9), which Windows doesn't have and Clip Radar doesn't ship: about 1.3 GB, downloaded once from NVIDIA's packages on PyPI (each checked against PyPI's SHA-256), with only their library files kept. Without them Whisper ran on the CPU and didn't say why; now the log says so and points here. It can be removed again. `GET /api/gpu`, `POST /api/gpu/install`, `POST /api/gpu/remove`.

### Fixed
- **One GPU hiccup turned the GPU off until Clip Radar restarted.** Any failed GPU encode, even the GPU being busy for a moment (several renders at once, a game holding its memory), sent every later clip to the CPU. Now that clip is redone on the CPU and the next one tries the GPU again; only two failures in a row that aren't "busy" turn it off. The CPU redo keeps the clip's codec and speed: an H.265 clip came out H.264.
- **Deep scan picked the bigger Whisper model whenever a CUDA device was there**, even when Whisper couldn't use it, so it ran on the CPU slower than the right one.
- **Upload to TikTok:**
  - After Clip Radar restarted with its TikTok window still open, every upload failed ("The browser window didn't open"): the browser hands a second start to the open window and exits. That window is found and used again.
  - A clip left in TikTok's editor made the next upload's fresh page ask "Leave site?", which stopped everything until someone answered. It's answered as soon as it shows.
  - TikTok saying it couldn't take a video (couldn't upload, too large, format not supported) is said at once, with TikTok's words. Before, Clip Radar waited 15 minutes for Post.
  - A caption past TikTok's limit is shortened on a whole word, keeping its hashtags. TikTok's editor cut it off wherever it hit the limit and the upload failed at the caption.
  - Post and Post now are found when TikTok is in another language.
- **Memory:**
  - Every video opened stayed in memory with all its chat until Clip Radar closed (a big stream's chat is a few hundred MB). A video's chat now goes to disk after 10 minutes unused (not the 2 used last, not one being worked on) and comes back the moment anything reads it. In a test with 5 videos open, Python's memory went from 60 to 26 MB once 3 were unused.
  - An ended live session kept its whole chat, its loudness ten times a second and every chatter it had seen, and "Keep watching" starts a new session for every stream: a hands-free setup grew stream after stream. It now keeps what its page shows (curve, totals, moments): in a test, each 1-hour stream added about 0.7 MB instead of about 7 MB.
  - Finished jobs are cleared after an hour on their own (only when a new job started, before), and the small projects rebuilt to render clips after a restart once nothing queued needs them (they were kept for good).

### Tests
- `tests/test_titles.py`: mood per chatter, topics and what isn't one, 12 clips of one mood with 12 titles and 10+ titles B and captions, game tags, #gaming only for games, the game per chapter from a chat replay, YouTube's category.
- `tests/test_studio_auto.py` (against the stand-in TikTok page, in a real browser): after a restart, "Leave site?", an upload TikTok refuses, a caption past the limit, TikTok in Spanish. Each failed before its fix.
- `tests/test_gpu.py` (new, in CI): failures that do and don't turn the GPU off, H.265 on the GPU, the CPU redo keeping H.265, decoding on the GPU and its fallback, the 3-clip limit and its slots given back, Whisper's fallbacks and Deep scan's model, and the GPU support download from a stand-in PyPI (the major version Whisper needs, a damaged download refused, only library files kept, reinstall, remove). There's no GPU in CI: the GPU encoder is a stand-in, so real NVENC, QSV, AMF, hardware decoding and CUDA weren't run.
- `tests/test_memory.py`: a project's chat set aside and read back the same, its memory freed, what trim_memory keeps; an ended live session's memory let go with its page unchanged.
- `web/`: the Graphics card panel (Vitest).

## [4.35.0] - 2026-10-30

Finding clips got a lot better at telling a real moment from a busy chat: fewer clips and better ones, clips up to 2 minutes, chat read for how it reacts (laughter in many languages, awkward and confused moments told apart, 7TV's most used emotes), and a chat that could make Find clips hang for ever no longer does. Tried on a real 4.4-hour IShowSpeed YouTube stream (its chat replay; the sound couldn't be downloaded for the test).

### Changed
- **Quality over quantity.** On Automatic, the clips suggested are the moments that stand out against the stream's own best ones: Normal takes moments at least half as strong as its third-best moment (More under a third; Fewer two thirds, and the best 60% of those), at least 3 and at most 40. Moments 20 s apart are still clips of their own. Before, at least 3 an hour were suggested (5 at least), up to 60, however few good moments there were. A number you choose is still met.
- **Clips up to 2 minutes.** Automatic lengths now go from 15 s to 2 minutes for every stream type (90 s before; 60 s for Gaming and Reactions; Podcasts stays at 2½ minutes). A clip is only long when the reaction keeps going: it can run 90 s past the peak (45 s before) and start a minute before it. Clip length has a **2 min** choice, on Home and for live clipping, which also gains 90 s.
- **Chat is read for how it reacts, not just how much it types.**
  - Laughter typed out, in the languages chat is in: "hahaha", "hehehe", "jajaja", "kkkkk", "wwww", "草", "ㅋㅋㅋ", "хахаха", "mdr", "ptdr", "哈哈哈", "XDDD", "LOOOL", "LMFAOOO". Before, all of these counted like "hello".
  - Stretched words count like the word: "LMAOOOO", "POGGGG", "KEKWWW", "LETSGOOOO", "WTFFFF". Ordinary words react only when stretched: "noooo", "whaaat", "yesss" count, "no", "what" and "yes" don't.
  - More reactions: 😭, 🤯, "NO SHOT", "oh my god", "holy", "sheesh", "bruh".
  - One message repeating itself ("KEKW KEKW KEKW KEKW KEKW KEKW") counts a little more than one KEKW, not six times as much: it's one person.
  - A number on its own ("50", "5,000", "$20", "4k") is an answer, a vote or a price, and counts for nothing, like "F".
- **Chat answering a question counts for less.** When the streamer asks chat something, everyone answers ("germany", "texas", "2 hours ago") and chat surges with nothing to clip. Clip Radar looks at what the extra chat in a surge is made of: when it's plain talk, well beyond how much this chat usually just talks, chat and its speeding up count for as little as a third. A chat that rarely uses emotes isn't marked down for it. The score breakdown shows it as **Chat just talking**. Live clipping too.
- **Chat and the stream agreeing counts for more.** When the streamer laughs, screams or gets loud and chat reacts within 10 seconds, the moment gets a bonus (**Chat and stream agree** in the score breakdown), more for Gaming and Reactions, less for Interviews and Podcasts. A loud song or chat reacting alone gets nothing from it, and nothing is taken away from them.
- An emote's kind comes from Clip Radar's table first, then from its name, which now also knows confused, awkward, fail and calm emotes.
- Detection v4: a video's analysis is worked out again the first time it's opened, and Find clips uses the new rules; clips already in a project stay as they are. Reading chat is about 15% slower (100,000 messages: 0.97 s to 1.12 s).

### Added
- **Awkward moments**, and **confused chat told apart from them.** "uh", "uhhh", "ummm", "erm", 😬, 😐, "yikes", "cringe", "awkward", "ayo", "bro what" are an awkward reaction; "?", "???", "huh", "what?", "wdym", "wait what", "hmm", 🤔 are confusion. A question mark is the tell: "uhh?" is confused, "uhhh" awkward. A question or a filler inside a sentence ("what game is this?", "uh i think he left") is still talk. A wave of 40 people typing "uhhh" scored 1.4 and wasn't a clip; now 8.9, about as high as a laughing wave of the same size.
- **Each moment says which it was.** Every chatter counts once, by how they reacted; when one kind clearly leads (at least 5 people, a third of everyone reacting, half again as many as the other), the reason starts with **Awkward moment** ("uhh ×28, 😬 ×6") or **Chat confused** ("??? ×27, huh ×13"), or **Awkward and confusing** when chat is split. Titles, captions and hashtags match: "This got awkward fast", 😬, #awkward #cringe; "Chat was so confused", 🤔, #confused.
- **98 of 7TV's most used emotes (from its top 300 of all time), each with the reaction it means**, by exact name ("CAUGHT" is the emote, "caught" a word):
  - Laughing: OMEGALUL, KEKW, ICANT, PepeLaugh, xdd, xdding, peepoGiggles, sadKEK, KEKL, LOL...
  - Hype: GIGACHAD, LETSGO, POGGERS, PogU, Pog, PagMan, HYPERCLAP, LETHIMCOOK, BASED, BANGER, WICKED...
  - Shock: CAUGHT, CaughtIn4K, NOOOO, AINTNOWAY, NOWAYING, monkaW, WHAT, D:, FLASHBANG, OOOO, AAAA, Madge, RAGEY, Aware...
  - Confused: HUH, Hmm, modCheck, Thinking, monkaHmm, buh, wuh, WOT, Shruge
  - Awkward: DIESOFCRINGE, uuh, Awkward, Weirdge, WeirdChamp, Susge, Nerdge, WhoAsked, AYOOO, Concerned, MLADY
  - It went wrong: Sadge, PepeHands, Deadge, RIPBOZO, Despairge, SAJ, and **o7**, chat saluting after a death or a loss (it counted for nothing before, like "F"; F still does).
  - They count even when the channel's 7TV/BTTV/FFZ lists aren't loaded, and on YouTube and X. A wave of 40 people typing CAUGHT scored 1.4 without the lists; now 10.5, a clip. Titles read them too.

### Fixed
- **Find clips could hang for ever on a stream's chat.** A message made of a long run of f's followed by anything else ("ffff…f!") made the rule that ignores F waves backtrack: about a second at 24 f's, doubling with each more. That IShowSpeed stream has one with 120, so Find clips never got past "Finding the best moments". Every chat check was tried with 200-character messages of every kind and now takes milliseconds.
- **A song, a raid saying hi or the stream ending could be a "moment".** Any channel emote counted toward an emote wave, and catJAM, VIBE and peepoHey were even called hype: with the channel's lists loaded, a wave of catJAM, peepoHey or Bedge scored 5.9 and was a clip. Emotes for vibing, dancing, greeting, leaving, sleeping and watching (44 of 7TV's top 300) now never make a moment.

### On the real stream (chat only)
| | 4.31 | 4.35 |
|---|---|---|
| Clips on Automatic | 60 | 25 |
| Chat in a clip's window that is reacting (laughs, W/L, NOOO, WTF, 💀) | 29.5% | 45.8% |
| ...that is begging, numbers or demands (add me, my epic, call him, 500) | 13.9% | 5.8% |
| Clips where under a quarter of chat reacts | 32 | 6 |
| Longest clip | 90 s | 110 s |

Measured with a simple pattern, not by watching the clips; 4.31 had the hang fixed for this. One of the new picks is an awkward moment (71 people sending 😐), which that pattern doesn't count as reacting.

### Tests
- `tests/test_reactions.py` (new, in CI): laughter in 20 forms, stretched and plain words, repeats in one message, numbers; a long run of f's (where it used to hang); plain talk counting for less and reactions in full; agreement for a laugh with chat, none for a loud song, ordinary sound or chat alone; the cache keeping what talk needs; 3-hour simulated streams with real moments and decoys (chat answering a question with more people than any real moment, loud songs, blips, a spammer): the old rules found 71% and 92% of the real moments and picked 15 and 4 question decoys, the new ones 100% and 98% and none (a simulation made for this, not real streams); a 4-hour stream with 3 big moments getting those 3, not 12; four moments 25 s apart in a 2-minute video getting four clips; Fewer < Normal < More, also when every moment is about as strong; 2-minute clips for a long reaction and short ones for a short one; awkward, confused, laughing and mixed waves named right; 24 popular emotes, "caught" as a word, 10 calm emotes, a catJAM wave not a clip, a CAUGHT wave a clip without the channel's lists; live clipping of question bursts; titles and hashtags for every mood.
- `tests/test_signals.py`, `tests/test_detect.py`: a very long moment cut to 2 minutes or the longest you set; o7 counts, F and poll votes don't; catJAM is calm.

## [4.31.0] - 2026-10-30

Ordinary YouTube videos open sooner (nothing waits for the download any more, and nothing is downloaded twice), and a clip in Review that stayed blank, sound but no picture, now plays.

### Changed
- **Ordinary YouTube videos open sooner.** Before, everything happened one after the other: the link was checked, YouTube was looked up again for the download, the video came down and then its sound, then the comments, captions and Most replayed graph were read (another lookup, often ten seconds or more), and only then was the sound listened to. Now:
  - The downloads start from what the link check already found, instead of looking the video up again (a few seconds each). If those links don't work any more, yt-dlp looks it up by itself.
  - Comments, captions and Most replayed are read while the video downloads.
  - The sound downloads on its own beside the video and is listened to (loudness, laughter) during the video's download. The video's download then uses that file as its sound instead of fetching it again, so nothing is downloaded twice. If the video's download gets to the sound first, it fetches its own and the early copy is thrown away.
  - With a stand-in yt-dlp timed like YouTube (lookups, comments, video, then sound), opening a video went from 7.3 s to 3.4 s, about as long as the link check plus the video's download, and the sound is already listened to when the download ends. That's a simulation: real times depend on the video and the connection. The clips found are the same: listening to the sound alone gives the same loudness, second by second, as listening to the downloaded video.

### Fixed
- **Review: a clip could be blank and never play.**
  - One player shows clips from several videos (each live moment is its own). Once one video needed Clip Radar's playable copy, the player asked for that copy for every clip after it, from any video. A video with no copy was sent as it was; if the window couldn't play it either, nothing happened and no message showed. What a video needs is now kept per video.
  - A copy that finished while you were on another clip is used when you come back.
  - A video that played and then hit a decode error (the window's decoder can lose the graphics card for a moment, for example while Whisper loads onto it to write titles) is loaded again where it was, up to twice. Before, it went straight to making a 480p copy of the whole video, which takes minutes on a long VOD, and the clip stayed blank meanwhile. Whether that's what blanks clips while titles are written is still being looked into ([#42](https://github.com/allen1versonfr/ClipRadar/issues/42)).

### Tests
- `tests/test_web_live_moments.py` (new, in CI): two live moments in a codec the browser can't play, in Review in a real browser: each one plays with its own copy, back and forth (the second stayed blank before). `tests/browser.py` also finds Playwright's newer `chrome-linux64` Chromium.
- `web/`: 153 Vitest tests, including the player: a copy for one video not used for the next video, a copy finished while you're on another clip, and a decode error after playing (loaded again twice, then the copy).
- `tests/test_youtube_speed.py` (new, in CI): a stand-in yt-dlp. Checks that YouTube is only looked up for the link check and the comments, that the comments are read during the download, that the early sound is handed over and the video's download joins it, that listening early hears the same as listening to the video, that a video download that gets to the sound first is left alone and nothing is left behind, and that the whole open takes about as long as the link check plus the video.

## [4.30.0] - 2026-10-30

More title looks (yellow on black among them) and much bigger text, Mute all and Bleep all in the content check, which also flags fewer harmless words and misses fewer real ones, spelling fixes, and Clear queue in Exports.

### Added
- **Titles: Yellow on black** (yellow text with a black border), a text colour for the Outline title (white, yellow, green, blue, pink, orange or any colour), and **Border** to make the outline thinner or thicker (0 to 300%). The preview and the render match.
- **Bigger text:** a title's Size goes up to 300% (it stopped at 150%) and captions' Text size up to 250% (140%), and down to 50%.
- **Content check: Mute all and Bleep all.** On a clip, they silence or bleep every flagged word that's said in it at once; in the Flagged tab, every flagged word in every listed clip. Flags in a title or post caption stay for you to look at, and each fix can be undone on its own, as before.
- **Spelling.** Under a title, a post caption and the TikTok caption in Exports, Clip Radar points out common mistakes and chat-style typing ("dont" → "don't", "teh" → "the", a lone "i" → "I", "definately" → "definitely") with a **Fix spelling** button. Only words on its list change: slang, names, emotes, hashtags, @names and links stay as they are. Titles made from chat come out fixed, and those boxes underline anything else misspelled (right-click for suggestions). `GET /api/spelling`.
- **Exports › Clear queue**: takes every clip off the list (the rendered files stay in your clips folder) and cancels the ones waiting to render, after asking; a clip rendering right now finishes. With a Source picked, only that video's clips. `POST /api/queue/clear`.

### Fixed
- **The content check flagged harmless words:** "spicy" and "tardy" as slurs and "cocky" as sexual (a flagged word plus an ending), Suicide Squad, "suicide mission", "terrorists win" and "counter terrorists" (Counter-Strike), inventory "slots", "I'm betting he dies", "shoot up the stairs", "weed out" and "cum laude". A list of ordinary words and of phrases that make a word harmless now keeps them clear; your own blocked words are flagged whatever is around them.
- **…and missed real ones:** swear words Whisper wrote with stars ("f***", "sh*t", "f**king"), phone numbers said one digit at a time ("five five five, one two three…", "oh" for zero), and "dumbass", "dipshit", "shithead", "bullshit" with endings, "whore", "slut". Gambling now looks for "play slots", "sports betting" and betting sites rather than "slots" or "betting" alone, and violence for "shoot up the school" rather than "shoot up". Earlier decisions on flags are looked at again, since what counts as a flag changed.

### Tests
- `tests/test_safety.py`: 12 harmless lines not flagged and 11 real ones flagged; a masked title isn't flagged again. `tests/test_checkflow.py`: Mute all and Bleep all (title flag left, one span each, undo one, refused without sound). `tests/test_captions_anim.py`: Yellow on black, the Outline colour, Border 0 to 300%, titles to 300% and captions to 250%, and a rendered yellow title measured on the frame. `tests/test_spelling.py` (new, in CI). `tests/test_errorlog.py`: Clear queue, all and per source. `web/`: 149 Vitest tests, including Clear queue and the spelling rules (the same cases as Python).

## [4.29.0] - 2026-10-30

Upload to TikTok is faster and gets past more hiccups, clips can have up to four facecams, and a clip someone already cut (an X post) opens ready for captions and a layout.

### Changed
- **Upload to TikTok is faster**: about 6½ seconds less of Clip Radar's own waiting per clip (measured against the stand-in page: 8.6 s to 2.0 s, on top of TikTok's upload). It no longer waits 4 seconds every time to see whether TikTok asks you to sign in (it carries on as soon as the upload box or the sign-in page shows), presses "Post now" as soon as TikTok asks instead of after a fixed pause, and checks more often whether Post can be pressed.

### Fixed
- **Upload to TikTok is more reliable:**
  - When TikTok's page ignores the video (its upload box swapped while the page loaded), the video is put in again instead of the upload stopping. The video only counts as in once TikTok shows the caption box; before, a caption box hidden in the page could pass for it.
  - The caption is checked after TikTok's editor settles and typed again (up to three times) if the editor dropped or changed it; a hashtag or mention list it opened is closed first. It's checked again just before Post, in case the page changed it while the video went up.
  - If you closed the tab in Clip Radar's TikTok window (or the window itself), it opens a new one and carries on, instead of failing.
  - Two uploads at once go one after the other ("Waiting for the upload before it to finish"), instead of fighting over the same tab.

### Added
- **More than one facecam.** Layout › Facecam › **Add a facecam** (up to four), for duos, podcasts and co-streams. Drag a box around each camera (Cam 1, Cam 2, ... pick which one you're drawing; Remove takes one out). In Cam + game they sit side by side above the gameplay; in Cam only they're stacked, one above the other, with the captions on the first seam. The preview shows them as they'll render, and saved framings keep them.
- **Clips that are already cut.** Home › **The video is**: *Automatic*, *A stream or long video: find the clips in it*, or *Already a clip: just add captions and crop it*. Already a clip opens the whole video (up to 15 minutes) as one clip in Review, with nothing to find: captions, a layout, then Keep and render. Automatic does this for an X video under 3 minutes with no chat, since those are mostly clips cut from a stream already. A whole-video clip has no score.

### Tests
- `tests/test_studio_auto.py`: a page that ignores the first file and drops the first typing (both done again, then posted), a closed tab (a new one, then posted), and two uploads at once (one after the other).
- `tests/test_layout_geometry.py`: Cam + game with 3 facecams and Cam only with 2 on every source (landscape, portrait, square, odd, tiny, VFR, rotated, changing size) and shape, rendered in the layout chosen; the filter for 1, 2, 3 and 4 facecams; an empty extra box named as a setting to fix.
- `tests/test_precut.py` (new, in CI): when a video is taken as a clip, and the real job opening a 20-second clip whole, reopening it, and rendering it with two facecams.
- `web/`: 146 Vitest tests, including the preview with several facecams, adding and removing them in the Layout tab, and Home's "The video is".

## [4.28.0] - 2026-10-30

Scores mean something again on long streams, Exports keeps each video's clips apart, downloads have no limits, every failure is written down for fixing, and progress bars tell the truth.

### Fixed
- **A long stream could grade 60 clips 90+.** A clip's score came only from how strong its moment was, so a busy 9-hour stream had dozens of moments past the 90 mark. A score is now also where the moment stands in its stream: 90+ is only its best few (about 8% of its separate moments, at most 5) and 75+ its top quarter (at most 20). A weak stream's clips aren't pushed up, and the order of clips doesn't change. Projects saved before are graded again when they open, and so are clips you add and clips found again with new detection settings (these kept their old score before). **Live clipping is graded the same way**: a moment is scored against the stream so far and the moments already clipped (forming moments, Lowest score and the clip itself), and every moment's score is worked out again as each new one arrives, so a 4-hour session full of big moments keeps 90+ for its best few.
- **Progress bars:**
  - YouTube and other sites send the video and its sound as two files: the bar ran to 100% for the video and started again from 0 for the sound. It's now one bar, each file its share by size.
  - A file on your PC, or a VOD downloaded before, jumped straight to 62% when Find clips started. Finding moments now uses the whole bar when there's nothing to download, and after a download it gets a share closer to how long it really takes (78% downloading, 19% finding moments).
  - Reading a big chat (67,000 messages) sat at the end of "Finding the best moments"; it now has its own part of the bar.
  - Making thumbnails moves the bar for each one instead of sitting at 94%.
  - No download bar ever goes backwards, so the time left stays sensible.

### Added
- **Exports › Source**: when you clip more than one video, a dropdown shows one video's clips at a time (or all of them, with how many each has). It remembers your choice, and Retry failed only retries the video you're looking at.
- **Error log.** Every failure (downloads, finding clips, renders, live clipping, requests, the UI, crashes on any thread) goes to `errors.jsonl` next to `clipradar.log`, with the version, where it happened, what Clip Radar was doing (the job's last steps, the clip, the channel) and the technical details, with tokens and keys blanked. It keeps 5 MB and one older file, far longer than `clipradar.log`. Settings › About › Error log shows the latest, opens the logs folder and copies them for a bug report. `GET /api/errors`, `POST /api/client_error` (the UI's own errors, at most 30 a minute).
- Settings › Downloads and tools › Download quality: **Best available** (no height limit, whatever the codec).

### Changed
- **Downloads are uncapped.** Settings › Performance › Downloads at once is **No limit** by default (1 was the default before; a copy that only had that default saved is changed to No limit, a number you chose later is kept). Each download fetches 16 pieces at once instead of 8 (the sound-only copy 16 instead of 4, TwitchDownloader 16 threads), no speed limit is set anywhere, and a site that slows a download down below 100 KB/s gets a fresh link (`--throttled-rate`).

### Tests
- `tests/test_live.py`: a 4-hour live session with dozens of moments strong enough for 90+ on their own grades only its best few 90+.
- `tests/test_detect.py`: 60 clips from a busy 6-hour stream, only the best few 90+, at most 20 at 75+, still in order; a weak stream isn't pushed up. `tests/test_download.py`: video then sound on one bar, by size or 90/10, never backwards. `tests/test_errorlog.py` (new, in CI): jobs, crashes on a thread and UI errors recorded with context and secrets blanked, newest first, the file starting over, at most 30 UI errors a minute, Retry failed for one source, and Downloads at once. `web/`: 141 Vitest tests, including Exports › Source.

## [4.27.0] - 2026-10-29

Twitch VODs are ready sooner: on a 9-hour, 32 GB VOD, pasting the link to seeing clips went from about 21 minutes to under 14, with the same clips. About 5½ minutes of that doesn't depend on how fast Twitch sends the video.

### Changed
- Chat replay downloads alongside the video instead of after it (a minute sooner on that VOD).
- Clip Radar listens to a Twitch VOD's sound while the video downloads. It fetches Twitch's sound-only copy (about 1 GB, a minute), listens to it, and deletes it, so Find clips no longer waits 2½ minutes after the download. The result is the same as listening to the video: identical loudness, laughter and timing.
- Putting a downloaded VOD together is about a third quicker and writes half as much to the drive: it no longer rewrites the whole file a second time to put the video's index first, which only matters for streaming it over the internet (355 s and 65 GB written before, 215 s and 31 GB now).
- While it's being put together, the step shows how far it has got ("Putting the video together, 58%") and the bar keeps moving, instead of sitting at the end for minutes.

### Fixed
- The free space check for a Twitch VOD only asked for 2 GB, because Twitch doesn't say how big a VOD is. It now works the size out from the VOD's bitrate and length, and asks for room for two copies, since putting the video together writes a new copy before deleting the old one (a 9-hour VOD needs about 65 GB free). Before, a download could run for many minutes and then fail at the end. YouTube and other videos count the second copy too.

### Tests
- `tests/test_download.py`: the join's progress, the size estimate and space check, and background downloads running once per project.

## [4.26.1] - 2026-10-29

Find clips is about a quarter faster on long streams, and each render finishes about 2 seconds sooner. Measured on a 9-hour, 32 GB Twitch VOD with 67,000 chat messages: 244 s to 184 s, with the same clips, scores and titles as before.

### Changed
- Listening for loud moments and laughter: FFmpeg reads the next stretch of sound while the laughter detector works on the last one, instead of waiting for it (186 s to 145 s on that VOD).
- Clip thumbnails are made four at a time (24 s to 11 s for 60 clips).
- Titles from chat look only at the chat around each clip, not the whole stream's chat for every clip (18 s saved for 60 clips, and again each time titles are rewritten).
- The check for clips that are too dark or blurry to watch runs while the clip renders instead of after it.

### Tests
- `tests/test_chattitles.py`: the chat found near a clip is the same as filtering the whole chat.
- `scripts/bench_startup.py` reports its numbers and memory use on Windows (it printed nothing, then 0 MB).

## [4.26.0] - 2026-10-29

Review keeps your place when you go to another screen, its clip panel is back on the right, Exports puts the TikTok buttons first, and Settings is grouped with a menu and a search.

### Fixed
- **Review lost your place when you went to another screen.** Going to Exports (or Home, or Settings) closed the video in Review; coming back showed the list of open videos, and the clip you were on, the list, the tab and undo were gone. Review now stays as you left it, and Review in the menu goes back to it. While you're on another screen its keys are off (Enter or X there doesn't keep or skip a clip) and its preview stops.
- Review: "This video needs a copy the window can play" showed at the bottom of the window instead of on the player.
- Press Post for me (in Exports and Settings) shows its new state as soon as you click it, not after the server answers.

### Changed
- Exports: **Upload to TikTok, Open TikTok Studio and Copy caption are at the top** of the clip's panel, above the video, with what happened last time and Press Post for me. The caption they use is at the bottom.
- Review: **the clip's panel is back on the right**, as in the previous UI: Previous / Next, Skip and a larger Keep and render, the Clip / Captions / Text / Layout tabs and the title sit beside the preview, not under it. The preview and timeline stay in the middle (a little shorter, so the timeline is in view), and the clip list and the panel narrow on smaller windows; below 1000 px wide the panel goes under the player.
- **Settings is easier to find your way around.** Its sections are in four groups (Clips, Posting, Finding clips, App), with a menu beside them that follows where you are and jumps to any section, and a search that finds a section by its name, the words people use for it ("logo", "turbo", "webhook") or what it says. On a narrow window the menu sits above the sections. `#settings/<section>` opens Settings at that section.

### Added
- Settings › Posting › **TikTok**: how Upload to TikTok works on this PC, and Press Post for me (also in Exports).
- Settings › About: **Open the previous UI**.

### Tests
- `web/`: 140 Vitest tests, including going to Exports and back to Review (the place, list and tab kept, nothing opened again, Enter and X on Exports not reaching Review), the settings search and the TikTok section. `tests/test_web_settings.py` jumps with the menu, searches, and sets Press Post for me in Settings; `test_web_a11y.py` waits for dialogs to fade in before checking their colours.

## [4.25.0] - 2026-10-29

The new UI is now Clip Radar's UI. The previous one stays at `/legacy/` for a while ("Previous UI" in the top bar), with your clips and settings shared. Before the switch, an audit checked that everything the previous UI did is in the new one, and that it's accessible (`docs/audit-new-ui.md`).

### Changed
- **The new UI opens by default** (at `/`, in the app window). "Previous UI" in its top bar opens the previous one, and "Back to the new UI" there comes back.

### Added
- New UI, Exports: **posting**. TikTok: the caption with its count, Open TikTok Studio, Upload to TikTok in Clip Radar's own TikTok window, Press Post for me, and what happened last time. A campaign's clip: the link to your post (saved as you type), Copy submission and Send to Discord. A Posted column (Opened in Studio, In Studio, Posted, Upload stopped, Discord). Copy caption, Copy source link and Remove in the clip's panel, and the active campaign at the top.
- New UI: **Quit** in the top bar, and closing the window while something runs asks first, as in the previous UI. Before, closing the window during a render or download did nothing.
- New UI: badges on Review (clips to review) and Exports (renders running), and the status bar shows what's running (each a link to it) and an update when there is one.
- New UI, Review: a clip's own **volume** (Much quieter to Louder) and the **Hashtags** switch by the post caption.
- New UI: live clipping running when the window opens is shown, and Keep watching's next stream is followed, as in the previous UI.

### Fixed
- Upload to TikTok could hang after an earlier upload: it only loaded TikTok Studio's upload page if Clip Radar's TikTok window wasn't already on it, so the next clip waited for an upload box that wasn't there and stopped after a minute. Every upload now starts from a fresh upload page.
- New UI: text boxes, dropdowns and video players show a clear focus ring, and on touch screens every control is at least 44 px each way.
- New UI: "Sign in to Twitch" on Home opens the new UI's Settings at Twitch sign-in.

### Tests
- `tests/test_web_a11y.py` (in CI): axe-core's WCAG 2.2 A and AA rules on every screen and dialog of the new UI, the focus ring on every control Tab reaches, and 44 px controls on a touch screen.
- `test_ui.py`, `test_live_switch.py` and `test_studio_handoff.py` run on both UIs.

## [4.24.0] - 2026-10-29

Home in the new UI now opens videos and live sessions in the new UI's own Review. Nothing changes unless you open the new UI (`/next/`).

### Changed
- New UI: Home opens videos and live sessions in the new UI's Review, no longer in the current UI's. The new Review keeps the whole UI test contract (`tests/test_ui.py` passes on both UIs).
- New UI: the Exports preview plays at the level you set for the Review preview, and its own volume control sets that level, as in the current UI. The mouse wheel over Review's volume turns it up or down.

### Fixed
- New UI: leaving Review while it was still loading (the editing timeline's data, for example) logged "Clip Radar sent an answer this screen doesn't understand". An answer cut off on the way is now treated as a lost request, and an answer that really doesn't match says which fields in the log.

### Tests
- `tests/test_ui.py` checks the preview volume through `data-testid`s and `ClipRadarTest.volume()`, so the same checks run on both UIs. `web/`: 128 Vitest tests, including an answer cut off on the way.

## [4.23.0] - 2026-10-29

Every part of Review is now in the new UI: Exact preview and live sessions join it. Nothing changes unless you open the new UI (`/next/`).

### Added
- New UI, Review: **live sessions** (`#review/live/<session>`, also listed under Review). The session's state, what's recorded, chat per minute, moments and ads skipped; lowest score, how many clips, Hands-free, Clip last 30s (C) and Stop; new moments appear as they're clipped, and the overview shows the whole stream so far with the live edge.
- New UI, Review: **Exact preview**. A few seconds around the playhead rendered exactly like the export, played over the preview until you close it (or press Esc).

### Tests
- `web/`: 127 Vitest tests. `tests/test_web_review.py` makes an exact preview and closes it, and opens a live session on the real `/api/live` routes (Clip last 30s, how many clips, Hands-free, Stop).

## [4.22.0] - 2026-10-29

Review in the new UI now has the content check and the whole stream: the overview, detection settings, deep scan and title A / B. Nothing changes unless you open the new UI (`/next/`).

### Added
- New UI, Review: the **content check**. A Flagged tab (with a filter, and Leave all, Dismiss all, Exclude all), and on each clip its flags: try a fix before making it (mute, bleep, cut, hide in the title or post caption), dismiss, undo a fix, leave as is, review and edit the words, exclude or include, remove the clip (with Undo), and the history. Muted and bleeped words sound that way in the preview, as they'll render.
- New UI, Review: **the whole stream**. Under the clip, the stream's hype from start to end with every clip on it: click a clip to open it, or any other moment to preview it and Make a clip here. The header's facts (where it's from, chat, about how many strong moments, Tuned to your picks), Detection settings (stream type, how many moments, clip lengths, how many clips, chat or audio) with Try to compare before Apply, Suggest 5 more, Deep scan with its progress (quiet gems arrive in the Gems tab as it goes), and title A or B with the streamer's name.

### Tests
- `web/`: 123 Vitest tests. `tests/test_web_review.py` blocks a word in a suggested title and tries, makes and undoes the fix, excludes and includes the clip, removes it and brings it back; previews a moment from the overview and makes a clip there, opens a clip from it, tries and applies other detection settings (your clip stays), and sets the streamer's name for title B.

## [4.21.0] - 2026-10-28

Review in the new UI can now trim, preview the clip as it will render, and change text, layout and captions. Nothing changes unless you open the new UI (`/next/`).

### Added
- New UI, Review: the **Captions** tab. Fix what Whisper heard line by line, add a caption at the playhead, delete one, or Undo all edits; the line being said is highlighted as the clip plays, flagged lines are marked, and the content check looks again after each edit.
- New UI, Review: the **Text** and **Layout** tabs. Title and caption styles, fonts, highlight colour, sizes, words at once, outline, shadow, animation, line spacing, timing, templates and saved styles; the shape, layout, Auto-frame, following the face, the camera box (drag it on a frame), focus, zoom and saved framings. The same settings as the current UI, shown in the preview as you change them. Keep and Skip stay in view on every tab.
- New UI, Review: the **clip preview** shows the clip as it will render (every layout and shape, following the face, the title, captions with their style and animation, the watermark), drawn exactly like the current UI's. Drag the title, the captions or a watermark layer to move it, and Show what TikTok covers.
- New UI, Review: **trimming and the timeline**. Drag the clip's edges on the timeline (they snap to words and the playhead; Alt doesn't), or use Start / End (±1 s, ±1 frame, Set at the playhead), Restore original cut, Undo / Redo (Ctrl+Z, Ctrl+Shift+Z), frame steps and playback speed. The timeline shows loudness, the words heard, laughter, screams, cheers and chat. The current UI's editor keys work too.

### Fixed
- New UI, Review: an edit saved after a short pause (a title, a trim) could undo a Keep or Skip made within that half second, so the clip showed as to review again. The delayed save now sends the clip as it is when it's saved.
- New UI, Review: while titles were still being written, Restore original cut (or another edit) could be undone by the server's older copy of the clip arriving before the edit was saved. Background updates now leave a clip alone while one of your edits to it is waiting to be saved.

### Tests
- `web/`: 111 Vitest tests. `tests/test_web_review.py` also compares the new preview with the current UI's on the same frame (identical, with a title style, font and layout picked in the new UI), drags the title, sets the camera box and saves a framing, adds and fixes a caption line and undoes it, trims a clip (buttons, undo / redo, dragging the end, I, Restore) and checks Keep renders the trimmed cut.

## [4.20.0] - 2026-10-28

Every Settings section and the first part of Review in the new UI. Nothing changes unless you open the new UI (`/next/`).

### Added
- New UI, **Review** (first part): open a video from the list of open videos, go through its clips with the player, change the title or post caption, Keep and render, Skip, and keep or skip many at once (with Undo). The same keys as the current UI. Trimming, the layout preview, captions and live sessions open in the current UI on the same clip (Edit in the current UI).
- New UI, Settings › **Campaigns**: choose the active campaign, make and edit one (rules, caption text and hashtags, clip length, its own watermark or a copy of yours, the Discord webhook with Test, the message), Delete (asks first), Share, Import and From link. Every Settings section is now in the new UI.
- New UI, Settings › **Watermark**: text and image layers, where they go, size, opacity, rotation, font, colours, box and when they show, with a preview of a 9:16 clip you can drag a layer on to place it. Saved watermarks, Import…, From link… and Share… as in the current UI, and while the active campaign has its own watermark, that one is edited.
- New UI, Settings › **Export format**: the preset and quality with their notes, Advanced (your changes on top of the preset, with a way back to it; VP9 makes the file WebM), captions, loudness and voice clean-up, and the file-name template with token buttons and a preview.
- New UI, Settings › **Caption words**: replacements in captions and the words to recognise, saved when you leave the box.
- New UI, Settings › **Titles and captions**: which title new clips get, titles from what chat said, and hashtags on post captions (the Hashtags preview follows it).
- New UI, Settings › **Hashtags**: tags for file names and for post captions, per streamer and per platform, the suggestions, and the preview for a streamer. What you type is saved after a short pause, with the same settings as the current UI's.

### Tests
- `web/`: 96 Vitest tests. New `tests/test_web_review.py` (real server, generated video, real browser). `tests/test_web_settings.py` also checks the watermark (made, placed, dragged on the preview, shown by the current UI), a campaign (made with a copy of the watermark, active, Use mine instead), Export format, Caption words, Titles and captions and Hashtags against the real server and the current UI.

## [4.19.0] - 2026-10-28

Content check in the new UI's Settings. Nothing changes unless you open the new UI (`/next/`).

### Added
- New UI, Settings › **Content check**: what's checked and censored for each kind of word, sensitivity, mute, bleep or hide in captions, holding back flagged hands-free clips, how flags are reviewed, and your own blocked words. The same settings as the current UI's.

### Tests
- `web/`: 58 Vitest tests. `tests/test_web_settings.py` also checks Content check against the real server and the current UI.

## [4.18.3] - 2026-10-25

### Fixed
- Update checks, downloads and model provisioning use the renamed ClipRadar repository.
- Releases publish only the ClipRadar installer, portable ZIP and source archive. Removed the duplicate VodClipper-named installer; release validation rejects unexpected filenames before publication.
- Existing 4.x releases have a maintenance job to remove duplicate VodClipper executables when the ClipRadar installer exists. Genuine pre-4.0 archives remain intact.
- Updates no longer offer installation while a release is still missing its installer.

### Compatibility
- Copies still branded VodClipper (before 4.0) must install ClipRadar-Setup.exe manually to move to current releases. Their original installers remain archived.

### Tests
- Added release asset validation and cleanup policy tests; extended updater availability checks. React tests and production build pass.

## [4.18.2] - 2026-10-24

### Fixed
- With two streams being clipped at once, opening the second one (from Running now) jumped back to the first after a few seconds, so its clips couldn't be reviewed. The page took "a live stream is running and you're on another one" to mean that Keep watching had moved on to a new stream. Now the stream you open stays open; the page only moves on when the stream you're looking at ends and Keep watching starts its next one.

### Tests
- `tests/test_live_switch.py`: two streams running at once in a real browser: the second one, once opened, stays open through several status checks, switching back works, and Keep watching's next stream is still followed.

## [4.18.1] - 2026-10-24

### Fixed
- **The Review preview didn't play some videos**: it showed a still frame ("this video can't play in the preview"), or played the sound without the picture. Twitch's enhanced streams send HEVC or AV1 video, and so do OBS recordings made with NVENC or AV1, which the app window can only play with Windows' own codec for it. Rendering was never affected. Now:
  - Live clipping asks Twitch for H.264 first (as VOD downloads already did), so live recordings play in the preview. Only a stream that has nothing else uses HEVC or AV1.
  - When the preview can't play a video, Clip Radar makes a copy it can play (480p H.264, made once, in its temporary files) and switches to it at the same moment, showing its progress meanwhile. Clips still render from the original, at full quality.

### Tests
- `tests/test_preview_fallback.py`: a video no browser plays (MPEG-4 in an AVI) gets a preview copy that plays, without asking; the copy is made once, in the temp files, never larger than the source; clips still render from the original; a video that can't be read fails with a reason.

## [4.18.0] - 2026-10-24

Upload to TikTok for you, a Square blur layout, and a volume slider for the preview.

### Added
- **Upload to TikTok** (Exports): Clip Radar opens TikTok Studio in a browser window of its own (Edge, or Chrome), puts the video in and types the caption, so there's nothing to drag in. Sign in to TikTok in that window the first time; it remembers you, apart from your everyday browser. You check the post and press Post yourself, or turn on **Press Post for me** (off by default) and Clip Radar presses it too, confirming TikTok's "Post now" if it asks. Exports shows each step while it works, then "In Studio, press Post", or "Posted" only once TikTok confirmed it. TikTok's page isn't made for this: if a step stops working (when TikTok changes its page, for example), Clip Radar says which step, selects the video in File Explorer and copies the caption so you can finish by hand. TikTok's terms don't allow automated use, so heavy use with Press Post on could get an account flagged. **Open TikTok Studio** still does it the manual way.
- **Square blur** layout (Review › Layout): a square crop of the picture, centred on a blurred copy of itself, in a 9:16 frame (or any shape). Focus and Zoom pick which part of the picture goes in the square.
- A **volume slider** for the preview in Review, beside the speaker: drag it, use the arrow keys, or scroll over it. The speaker shows the level, mute keeps it (unmuting comes back to the same level), and it's remembered. The Exports preview plays at the same level. Only the preview: a clip renders at its own Volume setting.

### Changed
- The caption you edit in Exports is kept with the clip, and is the one TikTok gets.

### Tests
- `tests/test_studio_auto.py`: the TikTok upload against a stand-in for TikTok Studio's page in a real browser (Edge on Windows CI): waiting for you to sign in, the clip's own file going in, the caption replacing TikTok's, Post left for you or pressed and confirmed, and a changed page named as the step that stopped.
- `tests/test_studio_handoff.py`: Upload to TikTok from Exports, end to end, through the real server and the current UI.
- Square blur renders in every shape from every source in `tests/test_layout_geometry.py` and the media matrix, with its square's position read from the pixels; the smoke test covers the volume slider.

## [4.17.0] - 2026-10-23

Most of Settings in the new UI. Nothing changes unless you open the new UI (`/next/`).

### Added
- The new UI's **Settings** screen (at `/next/#settings`): Performance, Twitch sign-in, Clip ranking (what was learned for each streamer, "What it learned", Forget), the clip hotkey, Downloads and tools, Storage (folders, Delete VODs and clips, automatic cleanup), Updates (including All versions and a private-repository token) and About. The other sections, such as Export format and Hashtags, open in the current UI. Both UIs use the same settings, so a change in one shows in the other.
- New UI: actions that can't be undone, like Uninstall, ask first in a dialog that starts on Cancel and closes with Escape.

### Changed
- New app icon: the green radar logo, in the window, the taskbar, the installer and the README banner.

### Tests
- `web/`: 54 Vitest tests, including what each Settings panel saves, Storage's folder changes and deletes, Clip ranking's explain and forget, and the confirm dialog's keyboard behaviour.
- `tests/test_web_settings.py`: the new Settings in a real browser against the real server: choices saved on the server and shown by the current UI, a rejected Twitch token explained, a failed update check, Clip ranking explained and forgotten, Delete VODs (asks first, deletes only the VODs), and a 420 px window without sideways scrolling.

## [4.16.0] - 2026-10-23

A bug-fix release: black TikTok covers from GPU renders, and face-following clips that fell back to a blurred background. It also brings the new electric-green look.

### Fixed
- TikTok covers could still come out black on a PC that renders on the GPU (AMD). The fix in 4.12.2 had only been tested on the CPU encoder, so as a safeguard every render now checks its own first frame, read the way TikTok reads it. If it's black while the picture right after it isn't, that clip is rendered again on the CPU, and the GPU encoder isn't used for the rest of the session. The clip's details in Exports say when this happened. If a first frame is still black after that, Exports warns you, so you can pick a cover when you upload. If your clips' first frames look right in a video player but TikTok Studio still shows a black cover, try uploading from a private browser window: a browser extension can block the cover upload.
- Clips in the **Whole frame** layout that follow the streamer's face came out as the whole picture on a blurred background, with "This clip's layout couldn't be built from the video", whenever the clip was longer than about 48 seconds. The cause was the crop that follows the face. It was one long FFmpeg expression with a step every half second, and the FFmpeg builds Clip Radar now downloads refuse expressions nested more than about 100 levels deep. The expression now picks its step by halving the clip (a few levels even for an hour-long clip) and keeps the crop inside the picture on every frame. Retry a clip that showed the warning to get it in its layout.
- Every crop a layout makes is checked before FFmpeg runs: inside the picture, with an even size, and a face-following crop held inside it for the whole clip. A crop that doesn't fit is reported as a Clip Radar bug instead of quietly falling back to blur-fit. Face paths with repeated times, missing or broken values are cleaned first.
- A facecam box that's empty or unreadable (from older or edited settings) now fails with "The facecam box in the Layout tab is empty…", which says what to fix, instead of rendering a few blown-up pixels. A zoom, focus or camera size saved as something other than a number falls back to the default; zoom is held to 4x.
- When FFmpeg still refuses a layout whose crop fits, a Whole frame clip first tries again without following the face, and only then uses blur-fit. The warning names the layout. The clip's attempt keeps the first failure (the layout, FFmpeg's exit code and reason, the filter graph), so it's no longer replaced by the fallback's. A finished clip with a warning shows these under Technical details in Exports. If blur-fit fails too, the error says both failed.
- A filter graph FFmpeg can't build no longer counts as a GPU encoder failure. Before, the same graph was run again on the CPU, and the GPU encoder was turned off for the rest of the session.
- **Delete VODs** and cleanup could leave a live moment or a video behind as "in use" when its preview had been loaded in the app. While a video streamed to the page, Clip Radar kept the file open until the page let go of it, which on Windows means it can't be deleted. Clip Radar now only opens the file to read each piece it sends. Found by the busy-file diagnostics added in 4.15.0, which named Clip Radar itself as the program holding the file.
- Opening a screen of the current UI from the new UI, or from a link that only changes the `#`, now always lands on that screen.

### Changed
- **New look: electric green.** Clip Radar's accent is now electric green instead of yellow, in both the current and the new UI. As before, it marks only the main action on a screen, what's selected and progress. Ready and done states use the same green. The design direction is written down in `DESIGN.md`.
- Dim text is brighter, so labels and hints meet the WCAG AA contrast minimum on every panel. They were below it before.
- Links are underlined white text rather than coloured, so the green only ever means "do this" or "this is selected".
- On the timeline, laughter is drawn in cyan, so it can't be mistaken for the selection.
- Home has one main action: **Find clips** stays green and **Start live clipping** is now an outlined button, so the two no longer compete.
- New UI: bigger type (14 px body, bolder screen titles) and short transitions when you switch screens, which turn off when Windows is set to reduce motion.

### Tests
- `tests/test_file_serving.py`: a video request that stalls like a paused `<video>` doesn't keep the file open, and the file can be deleted meanwhile; whole and ranged requests still get exactly their bytes.
- `tests/test_black_cover.py`: a stand-in GPU encoder that blacks the first frame is caught and the clip re-rendered on the CPU; a GPU encoder that works is left alone; a clip that really opens on black isn't touched.
- `tests/test_layout_geometry.py` (real FFmpeg, generated videos): every layout and shape on landscape, portrait, square, odd, tiny, 59.94 fps VFR, rotated and size-changing sources, checked to render in the chosen layout; facecam boxes at every edge, tiny, empty and malformed; face paths from first to last frame, with repeated times, long gaps, the picture's edges and broken keyframes, with the crop's position read from the pixels; a 54.5 s 1:1 clip following a face; the original failure, then the corrected render; an invalid crop reported before FFmpeg; blur-fit when FFmpeg refuses a crop; no GPU retry for a broken graph; nothing left behind after success, cancel or failure.
- `tests/test_media_matrix.py` now fails a row that fell back to blur-fit (the output is the same size, so before it passed). `tests/test_render_lifecycle.py` checks a fallback's attempt record, and a facecam box that's a setting to fix.

## [4.15.0] - 2026-10-23

### Added
- The new UI's **Home** screen (at `/next/`; "Try the new Exports" in Exports gets you there): Find clips with every option, Running now, Recent and live clipping, as in the current UI. The options you pick are shared with the current UI. Opening a video or a live session takes you to the current UI's Review, which isn't in the new UI yet, so you can already go from Home to finished clips.
- The current UI opens a video, a live session or a screen from a link (`#open=`, `#live=`, `#view=`), which the new UI uses to hand over.

### Fixed
- When Delete VODs or a cleanup can't remove a file because it's open, the log now names the program that has it open (Windows), so a file that stays busy can be traced.

### Tests
- `web/`: 33 Vitest tests, including what Home sends to Clip Radar and a check that the new UI's render defaults match the current UI's exactly.
- `tests/test_web_home.py`: the new Home against a real video in a real browser, through to Review with its clips, and Recent opening it again.
- `tests/test_filelocks.py` (Windows CI): the program holding a file is named.
- The full UI smoke test now passes against the new UI too, and CI fails if it doesn't.

## [4.14.0] - 2026-10-23

The first screen of the new UI, to try alongside the current one. Nothing changes unless you open it.

### Added
- **Try the new Exports** (a button in Exports): the render list in the new UI, being rebuilt screen by screen in React. It shows each render's stage, a percentage only while FFmpeg is encoding, every attempt of a failed render with what went wrong, and Retry, Retry failed, Cancel, Remove and Show in folder. Home, Review and Settings link back to the current UI for now. Posting to TikTok Studio and Discord stays in the current UI.
- The new UI checks every answer from Clip Radar before showing it, and says so plainly if it can't reach Clip Radar or gets an answer it doesn't understand.

### Changed
- The new UI is opt-in until it covers every screen: the current UI stays at `/`, the new one is at `/next/`. `CLIPRADAR_UI=web` puts it at `/`; `CLIPRADAR_UI=legacy` turns it off. `/api/status` reports `next`.

### Tests
- `web/`: 21 Vitest tests (API client, answer checks, polling that drops out-of-order answers, the Exports screen).
- `tests/test_web_exports.py`: the built Exports screen in a real browser against real renders: stages through to Ready, no percentage outside encoding, a real FFmpeg failure explained and retried, a reload showing the same clips once each.
- CI runs the Vitest tests before building the UI, and the browser test with the bundled FFmpeg.

## [4.13.1] - 2026-10-23

### Fixed
- If Clip Radar crashed or was ended from Task Manager on Windows, FFmpeg, yt-dlp and TwitchDownloader kept running: a render went on writing a file nobody would use, a live recording kept the drive busy, and the leftovers couldn't be cleaned up on the next start. They now end with Clip Radar, however it ends. The update installer, File Explorer and browser windows Clip Radar opens are not affected. Tested by `tests/test_child_cleanup.py` on Windows.
- CI: a suite that failed in the middle of the unit-test or render-test step went unnoticed, because only the step's last command decided its result. Each step now stops at the first failing suite.

## [4.13.0] - 2026-10-23

Renders you can trust and diagnose. See `docs/audits/engineering-overhaul-2026-10-23.md`.

### Changed
- Exports show where each render is: checking the source, getting captions ready, rendering, checking the file. The percentage is FFmpeg's own progress and appears only while it encodes; the other steps show how long they've taken, so a long Whisper run no longer looks like a render stuck at 5%.
- A failed render's details list every attempt: how it ended, how far it got, the encoder, FFmpeg's exit code, any fallback, and for failures FFmpeg's command and last messages (sign-in tokens removed, your user folder shown as ~).
- Failures are sorted by cause. Only a stalled FFmpeg is tried again by itself, and only once. A layout, encoder, caption or damaged-source failure would fail the same way again, so it waits for you, with what to change.

### Fixed
- A clip starting after the end of its video (a recording replaced by a shorter one) "rendered" into an empty file, was retried, and then reported "came out broken twice". It now fails at once and says why.
- Before rendering, Clip Radar checks that the source can be read, the clip lies inside it, and the clips folder can be written to.
- A finished file must also have sound when the source has it and play to its last frame. A broken file is deleted, never shown as ready.
- A clip that was rendering when Clip Radar crashed or was closed twice in a row is no longer restarted on every launch; it waits for Retry.

### Tests
- `tests/test_media_matrix.py`: 73 real renders across portrait, odd-size, tiny, silent, variable-frame-rate, HEVC 10-bit, VP9, rotated and size-changing sources, every layout and export format, plus damaged files.
- `tests/test_render_lifecycle.py`: stages, attempt records, failure kinds, automatic retry limits, cancelling (FFmpeg stops, nothing left behind), broken-output refusal, crash-loop guard, token redaction.
- CI runs both with the FFmpeg the Windows app ships, and lints with Ruff.

## [4.12.2] - 2026-10-23

### Fixed
- TikTok covers came out black. TikTok takes the cover from the frame at 0:00 and ignores the MP4 edit list, and without it the first frame sat one frame in. Exports now have a frame at exactly 0:00 either way, and a clip whose video starts a moment after its sound repeats the first frame from 0:00 instead of opening on nothing. Clips already exported keep the black cover: pick a cover in TikTok, or render them again.

## [4.12.1] - 2026-10-23

### Fixed
- Hashtags in exported file names are separated by spaces, not underscores: `Chat lost it #KaiCenat #Mafia #TwitchClips.mp4`.

## [4.12.0] - 2026-10-22

Groundwork for the new React UI. Nothing changes on screen.

### Added
- The app can serve a React build of its UI (`src/web`, built from `web/`) at `/`, with the current page kept at `/legacy/`. `CLIPRADAR_UI=legacy` or `web` picks one. CI and `build_exe.bat` build and package it once `web/` exists. See `docs/react-migration.md`.
- `/api/status` reports the API version and which UI is served.
- `tests/test_api_contract.py`: every API path a UI calls exists, every GET answers JSON, and the server's request checks and file serving behave. `scripts/api_routes.py` lists the routes (`docs/api-routes.md`).

### Changed
- The app server's request handling (every route) moved from `server.py` to `routes.py`. Routes and answers are unchanged.
- `/api/job/{id}` returns only a job's progress and outcome (`id`, `kind`, `status`, `step`, `progress`, `eta`, `log`, `result`, `error`, `started`), not the app's internal flags or the request it started from.
- `tests/test_ui.py` talks to the page only through `data-testid` attributes and `window.ClipRadarTest`, so it runs unchanged against the new UI. Its skip-by-score check no longer depends on where clips sit in the list.

### Fixed
- JavaScript, CSS and font files are served with fixed content types. Windows sometimes reports `.js` as plain text, which would stop a React build from loading on those PCs.
- Requests to the app's server must send JSON and stay under 16 MB; larger or other bodies are refused without being read.
- A test of the render queue's "ready" sound could fail now and then because it checked a moment too early.

## [4.11.1] - 2026-10-22

### Fixed
- A clip could start a few hundredths of a second into a word (after a pause), clipping its first sound. Cuts now move to just before the word, and likewise past a word at the end.
- CI: the app server smoke test waits at most 90 seconds in all, so a server that accepts connections but never answers fails quickly with its diagnostics instead of running the job out of time.

## [4.11.0] - 2026-10-22

Working with clipping campaigns and clipping Discords, and watermarks you can move and share.

### Added
- **Campaigns** (Settings › Campaigns): one clipping organisation's rules kept together, and one click to switch between them.
  - Text and hashtags every post must carry, at the end or the start of the post caption. They're added after the content check, so they're never masked, and hashtags you already have aren't repeated.
  - The shortest and longest clip it accepts: clips outside get a warning in Exports.
  - Its own watermark, used instead of yours while it's active.
  - Its Discord channel (a webhook). Finished clips can be sent there as soon as they render, or from Exports › Submit, with the video attached (up to 10 MB) until you paste the link to your post, then with the link. The message is a template ({title}, {caption}, {post_url}, {campaign}, {source}, {file}) and never pings anyone. Test sends a message to check the webhook.
  - Share a campaign as one file (rules and watermark images inside) to hand to clippers, and import it from a file or a Discord link. The webhook is only included when you tick Include the webhook.
- **Watermark layers:** up to 6, each text or an image, instead of one.
  - Drag a layer on the clip preview in Review to put it anywhere (Where › Anywhere); corners and centre still work as before.
  - Rotation for every layer; font, colour, outline and box colour for text.
  - Save as… keeps a set of layers under a name; Share… saves them as one file with the images inside; Import… and From link… bring in a watermark file, a campaign file or a logo image (PNG, JPG, WebP).

- **Skip many clips at once** (Review › To review): Skip clips skips every clip left in the list, or only those scored under 40, 50, 60 or 75. Clips you made yourself stay, Undo brings them back, and a bulk skip isn't taught to the ranking.

### Changed
- Watermark settings from earlier versions become one layer, in the same place. Clips already in the render queue keep their watermark.
- Watermark images are kept in Clip Radar's own folder and only those are used or shown, so a watermark can't point at another file on your PC.

### Fixed
- Text watermarks in the clip preview could be drawn half their width to the left of where the export puts them.

## [4.10.1] - 2026-10-22

### Fixed
- A clip whose layout FFmpeg couldn't build ("Failed to configure input pad on Parsed_crop" / "Error reinitializing filters") no longer fails. It renders with the whole picture on a blurred background, and Exports says so, with Reset + Retry for the layout you chose.
- When a render does fail, the error keeps FFmpeg's reason line instead of only the last 10 lines, which left it out.

## [4.10.0] - 2026-10-22

Fixes from the first real-world test: a 6-hour Twitch VOD (89,208 chat messages) and a 28-minute YouTube video, opened, titled and rendered on a Windows PC.

### Changed
- New videos are auto-framed when they open (unless you picked a layout or drew a camera box yourself). Before, they started in the stacked camera + game layout, and on a stream without a webcam the top panel showed the chat printed on the video.
- Titles: garbled speech ("5, 4, 5, 5…") is never used as a title; titles from YouTube's captions are whole sentences; template titles take turns instead of repeating (the most repeated title on the test stream went from 16 clips to 4).
- YouTube clips get #YouTubeClips (not #TwitchClips), and their post text no longer mentions Twitch.
- Every line of the app's log has a time, and titling and each render are logged.
- Automatic clip counts for videos without chat (ordinary YouTube videos, files) no longer pad with weak moments: after the first 3, clips scoring under 50 are left out. A number you choose is still filled.
- `scripts/real_world_test.py` renders as soon as the clips it renders are titled, instead of waiting for every suggested clip.

### Fixed
- Long VODs: after 100% yt-dlp can go quiet for minutes while it joins the file (3 minutes for the 18 GB test VOD, 7 s short of the stall limit), and the download was called stalled. A download whose file is still growing now counts as progress, and the status says the video is being put together.
- A stalled or cancelled download is stopped with everything it started. Before, only yt-dlp's launcher was stopped and the real download carried on in the background.
- Chat delay on long streams: a 6-hour stream whose chat clearly followed it 4 s behind read as "couldn't tell how late chat reacts". The check now allows for a reaction spread over several seconds and for how little a long stream shows by chance. Random data is still never "sure" of a delay.
- Clips that are mostly very dark or blurry get a warning in Exports. They still render.
- A live recording that changes resolution part-way (crossing a Twitch ad break) no longer fails its clips' renders: every layout first brings frames back to the size it was worked out for.
- Live clipping: a moment passed on (too weak, a repeat, only one or two chatters) is logged and counted once, not again on every rescan of the last minute.
- Automatic cleanup of stalled downloads only touches Clip Radar's own download files in its own project folders, even when the projects folder is a whole drive, and skips folders it can't read (System Volume Information) instead of stopping.
- A download the watchdog stopped right as it finished is no longer reported as failed, and Cancel also stops TwitchDownloader's FFmpeg.

## [4.9.0] - 2026-10-22

Better clips from YouTube, and a script for testing on real links.

### Added
- Ordinary YouTube videos (no chat) are ranked with what YouTube knows about them, next to the sound:
  - the Most replayed graph: where viewers rewatch;
  - timestamps in the top comments ("3:45 when he fell"): each commenter counts once per moment and likes count as agreement, so one comment can't make a clip but a moment many people point at stands out;
  - chapters, named in each clip's reason.
  Each clip's reason says which it came from ("most replayed", "5 comments point here").
- Titles from YouTube comments: a phrase several commenters used about a moment can title it, shown as Comments: "...", the same way chat phrases do (Settings › Titles from chat turns both off).
- YouTube's own captions (uploaded or automatic) title clips and place their cuts straight away, without waiting for Whisper. Burned-in captions still use Whisper.
- YouTube livestreams: their chat is read while clipping live (through yt-dlp), the same way as Twitch chat. Before, YouTube streams were clipped from their sound only.
- `scripts/real_world_test.py`: give it one or more links; it opens each in a throwaway copy of the app, finds and titles the clips, renders the best few and writes a report with times, scores, reasons, titles and the rendered files.

### Fixed
- YouTube chat emoji were read as their names (":face-with-tears-of-joy:"), so laughing emoji didn't count. Standard emoji are now the real character (😂 counts like on Twitch) and a channel's own emoji keep their name.
- A render no longer fails when the speech model can't run (often because its first download failed): the clip renders without captions, says why, and has a Retry button. A YouTube video's own captions are used instead when it has them. With automatic censoring on, the render still stops, since censoring needs the words.

## [4.8.0] - 2026-10-22

Closing the gaps left against the Clip Radar 5 brief, with measurements against 4.1.5.

### Added
- Keep the top 3, 5, 10, 15, 20 or all clips in one go (To review list › Keep and render): each renders with the current export settings, in the order shown, with one queue sound for the batch. Clips with content flags to review are left for you.
- Captions: Line spacing for two-line captions, and Timing, which moves every caption earlier or later (up to a second) when they don't line up with the voice. The preview shows both.
- Auto-framing with more than one person: two people of similar size who fit in the crop together are framed together. When they don't fit, it stays on one person and only moves to the other once the first has gone, instead of jumping between them when a face is missed for a moment.
- The render bar moves while captions are being transcribed (it used to sit still until Whisper finished).
- `scripts/bench_pipeline.py`: scan and render time, peak memory and the export presets on a made-up 30-minute stream, to compare two versions on one PC.

### Changed
- Keep the PC responsive (Settings › Performance) now leaves one CPU core free instead of using half of them. Renders still run at lower priority on Windows. A 30 s clip on a 4-core PC: 23.8 s before, 18.2 s now.
- High frame rate is folded into Balanced: both made the same file, since Balanced already keeps 50 and 60 FPS. A saved High frame rate setting becomes Balanced.
- The quality notes give measured differences (High takes about 1.5 times as long as Balanced; Fast is about a third quicker).

### Fixed
- On Windows, a clip whose title has letters like é or 名前 failed with "came out without sound": the sound check couldn't read FFmpeg's answer, which repeats the file name. Everything Clip Radar reads from FFmpeg and the other tools is now read as UTF-8.

## [4.7.0] - 2026-10-21

Release preparation: updating is tested from the previous Clip Radar, and the guide covers everything new.

### Changed
- The user guide (README.txt next to the app) covers what changed since 4.1: titles from chat, What it learned, F-spam, clip counts, automatic cleanup, quality and frame rate, the watermark, caption animations and templates, Show what TikTok covers, and each clip's volume.
- Every build now also installs the previous Clip Radar release, uses it a little, updates it from inside the app and checks that settings, the Exports list and the old clips carry over, the old TikTok sign-in is removed, and the new settings start at their defaults. Updating from VodClipper 3.11 was already tested this way.

### Fixed
- Delete VODs (Settings › Storage) gives a file Windows still has open, such as a live moment that just finished, a few more seconds before reporting it couldn't be deleted. It used to try only once more.

## [4.6.0] - 2026-10-21

A cleaner, flatter look with a yellow accent, and quicker editing.

### Added
- Caption templates (Text tab): Signature yellow, Karaoke, Boxed, Bold bounce, Clean subtitles and Word by word. Pick one, then change anything; your own saved styles sit next to them.
- Reset to default (Text tab) puts captions and the title back to how they look out of the box, without moving them.
- Show what TikTok covers (Text tab): keep the areas under TikTok's buttons, caption and top bar shaded in the preview while you place text and watermarks, not only while dragging.
- Volume for each clip (Clip tab): from much quieter to louder, on top of Even out volume. Peaks stay under -1 dB, so the loudest steps are held back a little.
- More yellow highlight colours for captions.

### Changed
- A flat look: the accent is now a restrained signature yellow (primary buttons, selection, progress, switches) with dark text on it, and decorative gradients and heavy shadows are gone.
- The leftover TikTok posting settings code is removed.

## [4.5.0] - 2026-10-21

Better-looking exports: the stream's real frame rate, quality presets, a watermark, animated captions, and blur-fit that works with any video shape.

### Added
- Quality (Settings › Export format): Fast export, Balanced (recommended), High quality and High frame rate, each with a note on what it trades. High quality renders take about twice as long.
- Watermark (Settings › Export format): text or an image, in a corner or the centre, with size, opacity, distance from the side, an optional dark box behind text, and when it appears and disappears. It's added to exports only, never to your videos, and shows in the clip preview. Top positions sit below TikTok's top bar and bottom ones above its caption area, so it doesn't land under TikTok's own buttons.
- Caption animations (Text tab): pop in, word pop, bounce, fade in, slide up and word by word, with a speed setting, plus Highlight strong words ("no way", "insane", shouted words) in your highlight colour, and options to leave out "um"/"uh" and punctuation. They work with every caption style and layout, and the preview shows them.

### Changed
- Clips render at the stream's own frame rate (up to 60) instead of always 30, so 60 FPS streams stay smooth. A higher frame rate than the stream had is never used: turning 30 FPS into 60 only repeats frames, it can't add motion. Advanced › Frame rate has "Same as the stream" and still lets you pick a lower one.

### Fixed
- Blur-fit with a tall or narrow video (phone recordings, vertical streams): the picture was cut off at the top and bottom, and very narrow videos failed to render. It's now fitted inside the frame, centred, on its blurred background.

## [4.4.0] - 2026-10-21

Hashtags, posting through TikTok Studio, automatic cleanup, and sounds.

### Added
- Hashtags in file names: each exported file's name ends with the real tags, # included, like `Chat lost it_#KaiCenat_#Mafia_#TwitchClips.mp4`. The streamer's own tag, your tags for that streamer (so a streamer's community tags only go on their clips), then your general tags; no repeats; up to the number you set. Long names drop tags from the end before the title is cut. A retry keeps the same name. Settings › Hashtags (on by default; the tags are #TwitchClips plus the streamer's name until you change them).
- Default hashtags for posts, separate from the file-name ones: your tags for every post, per streamer and per platform (TikTok, Shorts, Reels, X), on top of Clip Radar's own tags for each clip (which you can leave out). A preview shows the file name and each platform's tags.
- Clean up automatically (Settings › Storage): old temporary files (on), the file of a hands-free clip you then skip (off), and a downloaded VOD once you're finished with it (off): every clip kept or skipped, every kept clip rendered, no render waiting or failed, and not opened for the days you choose. Rendered clips and your review always stay. The last run's result, and anything it couldn't remove, is shown there.
- A short sound when you add a clip to the render queue and when a clip is ready, once each, also while Clip Radar is minimised. Settings › Export format turns them off.

### Changed
- Posting to TikTok now goes through TikTok Studio, TikTok's own upload page, with nothing to set up: in Exports, Open in TikTok Studio copies the caption, selects the video in File Explorer and opens the upload page. Clip Radar only says it opened TikTok Studio, never that a clip was posted. Posting through a TikTok developer app, its settings and hands-free "send to drafts" are gone, and the old TikTok sign-in is removed from your PC when you update. Twitch and GitHub sign-ins are kept.

## [4.3.0] - 2026-10-21

Better picks and titles: F-spam no longer makes clips, titles can come from what chat said, and the number of clips you ask for is the number you get.

### Added
- Titles from what chat said: when at least three different chatters type the same short phrase about a moment, it's offered as a title, shown as Chat: "…". One viewer spamming, emote walls, F's, links, numbers and usernames never count. A strong line said on stream still comes first. Settings › Titles and captions › Titles from what chat said (on by default).
- Settings › Clip ranking › What it learned, for each streamer: the decisions stored, how the clips you kept differed from the ones you skipped, what ranking moves up or down because of it, and the rules every clip is scored on. It says when there isn't enough data yet and what's missing, and that it's a small statistical model worked out on your PC, not an AI.
- Clips to suggest goes from 5 to 60 in steps of 5, then 70, 80, 90 and 100.
- Live clipping counts waves of the channel's 7TV, BTTV and FFZ emotes, like videos already did.

### Fixed
- A wave of "F" (or o7, or poll votes like "1" and "2") in chat no longer makes a moment on its own, for videos and live. Before, 60 chatters typing F scored almost as high as 60 chatters laughing. It no longer decides a clip's mood ("fail") for titles either.
- Choosing a number of clips could quietly return fewer: on a quiet stream, asking for 20 gave 4. Now you get the number you asked for, and when a video really doesn't have that many separate moments, Clip Radar says so.
- A chat message with no text could stop titles being written for a clip.

## [4.2.0] - 2026-10-21

Lighter and steadier: a smaller download, less memory held between jobs, and Deep Scan that says when something's wrong.

### Changed
- Smaller app: the installer is 182 MB instead of 203 MB (494 MB instead of 570 MB once installed). It no longer carries an extra copy of FFmpeg's libraries (PyAV) or Hugging Face's optional download accelerator; speech recognition gets its audio from the FFmpeg that was already included.
- The speech recogniser (0.3 to 3 GB of memory) is let go after 10 minutes without use, and at most two model sizes are kept loaded. The next transcription loads it again, which takes a few seconds.
- While the window is minimised, it stops asking the app for updates every second or two; it catches up as soon as you're back. Rendering and clipping carry on as before.
- Unused code removed.

### Fixed
- Deep Scan no longer finishes with "no quiet gems" when it couldn't read the video's sound: it stops with an error that says so, so Retry means something. A short unreadable stretch is skipped and mentioned in the log.
- Deep Scan on a video of zero length failed with the message 'gems'.
- Reading a clip's sound, and reading a video's details, can no longer wait forever on a damaged file or a disconnected drive.
- A render that fails because the layout's crop doesn't fit the video now says so in plain words (and what to do), instead of FFmpeg's error.
- A long live stream no longer keeps piling up cached file details.

## [4.1.6] - 2026-10-21

Faster start, less memory while idle. First checkpoint of the Clip Radar 5 work (audit and measurements).

### Fixed
- Opening Clip Radar no longer loads the speech recogniser, the downloader and the laughter detector just to show that they're installed. They load when they're first used. On a test machine the app answers about 130 ms sooner after opening and uses about 46 MB less memory while idle (see docs/audits/clip-radar-5-audit.md for how this was measured).
- The changelog's introduction is back at the top.

### Changed
- Every build reports its package size (biggest parts) and how long the packaged app takes to answer after starting, with its memory once idle, so later changes can be compared against real numbers.
- scripts/bench_startup.py measures the same startup numbers when running from source.

## [4.1.5] - 2026-10-20

Reliability fixes for stalled processing and failed clip renders.

### Fixed
- Clamp facecam crop geometry to valid, even-sized dimensions so tiny or edge-positioned crops cannot create invalid FFmpeg crop filters.
- Show progress during render preparation instead of remaining at 0% while captions and safety checks are prepared.
- Clear stale progress, ETA and error state when retrying a failed render while preserving its output name.
- Prevent the secondary render worker from looping when memory is low and no jobs are queued.

### Changed
- Add inactivity watchdogs for yt-dlp acquisition and FFmpeg rendering so stalled work fails with an actionable error instead of running forever.
- Add network socket timeouts and retry bounds to yt-dlp acquisition paths.
- Add crop-boundary regression coverage.

## [4.1.0] - 2026-10-14

All versions, and every version archived on GitHub.

### Added
- Settings › Updates › All versions: every version of Clip Radar (and VodClipper before it), newest first, with what changed in each. Install any version newer than yours from there. Going back to an older version isn't offered.
- Every version is on GitHub's Releases page with its source code attached, including VodClipper 1.0.0 to 1.3.0 from before releases were automated (marked as archives; no installer was published for them). New releases include their source code too.

## [4.0.0] - 2026-10-14

VodClipper is now Clip Radar.

### Changed
- New name everywhere: the app, its window, shortcuts, the installer (ClipRadar-Setup.exe), Settings › Apps, the help and the logs.
- Updating from VodClipper in the app just works: Clip Radar installs over it, the old program folder and shortcuts are removed, and on first start your settings and data move to %LOCALAPPDATA%\ClipRadar and your clips folder to Videos\Clip Radar. Exports, projects, sign-ins and settings carry over; saved paths are updated. Folders you chose yourself (Settings › Storage) stay where they are.
- If the old folders are in use at that moment, Clip Radar keeps using them and moves them next time it starts.
- Releases carry the installer under both names, so older VodClipper copies still find the update.

### Fixed
- Delete VODs tries busy files again after a moment instead of leaving them behind.

## [3.11.0] - 2026-10-14

Storage folders and resource controls.

### Added
- Settings › Storage › folders: choose where projects, downloaded videos, rendered clips, temporary files and logs go, each with the free space on its drive. Folders are checked before use (must be writable). New work goes to the new folder; nothing already saved is moved, and projects in a previous Projects folder still show up.
- A folder on a drive that isn't plugged in falls back to the default until it's back, and VodClipper says so.
- Clear temporary files: exact previews, framing data and finished live buffers. It never touches your videos, projects or clips. Old half-finished downloads are cleared too.
- Downloads stop before they start when the drive doesn't have room, and say how much is needed.
- A second render at once waits while memory is short. Settings › Performance shows free memory.

### Changed
- Upgrading changes nothing: every folder starts where it always was. Exact previews and framing data move to the temporary folder.
- The live recording buffer is kept with the temporary files and deleted when a stream ends (the moments are already cut out).
- Running out of memory says so in plain words.

## [3.10.0] - 2026-10-14

More sources: YouTube and X, several at once.

### Added
- YouTube: ordinary videos, Shorts and finished livestreams open in Past broadcast. A finished livestream brings its chat replay, so chat counts like it does for Twitch.
- YouTube livestreams in live clipping (a video link, youtube.com/live/…, or a channel's /live page). YouTube live chat isn't read, so they're clipped from what's on stream.
- X: posts with a video open in Past broadcast.
- VodClipper says what a link is before downloading (an ordinary video, a finished livestream, one that's live now or hasn't started) and explains in plain words when it can't be used: private, age-restricted, members-only, removed, not in your country, a post with no video, or the site limiting downloads.
- Start times in links (?t=1m30s) open the preview there. Each clip has a link back to that moment in the original (Clip tab, and Copy source link in Exports), for crediting the source. The header shows where the video came from.
- Home › Running now: every video being opened and every stream being clipped, with progress, and Open, Pause, Resume, Cancel or Stop for each. Open another video while one is still being opened.
- Clip up to three streams at once (Settings › Performance › Live streams at once; two by default). Downloads at once now goes up to three.

### Changed
- Each source gets its own folder by its ID (yt_…, x_…), so opening the same video again reuses the download.
- Opening the same link twice while it's still opening joins the first one instead of starting again.

## [3.9.0] - 2026-10-14

Framing: follow the streamer's face, find the facecam, and pick the layout for you.

### Added
- Follow the streamer's face (Layout tab, Whole frame layout): the crop moves with the face, smoothly, never faster than a slow pan, ignoring small wobbles and one-off misdetections. It holds still while the face is hidden for a moment and eases back to Focus if it's gone. When it isn't sure (face seen only now and then, or only a facecam overlay), the crop stays at Focus.
- Who to follow: automatic (biggest face), left-most or right-most person, or nearest to a focus point you set.
- Auto-frame: looks at the video and picks Cam + game with the facecam boxed (a face sitting still in a corner), Whole frame following the face (a person filling the frame), or the middle of the frame (no face).
- Cam only layout: the facecam filling the frame.
- Saved framings: keep a layout, facecam box, focus, zoom and follow settings and reuse them in one click.
- Captions in the automatic position move off the face. The preview follows the face the same way the render does.
- Faces are found by a small built-in detector (UltraFace RFB-320, MIT licence, about 1 MB) on the onnxruntime VodClipper already ships.

### Fixed
- Live: the "spotting" time could come out negative when a moment was seen forming before its peak arrived, and then went missing from the status line.

## [3.8.0] - 2026-10-13

Live clipping: more accurate, measured, and quicker to show what's coming.

### Added
- Lowest score for live clipping (on Home and in the live header): moments under it aren't clipped.
- A live status line: moments as they form, how late chat reacts, how long each step takes (recording, spotting, waiting for the reaction, cutting, captions and title, rendering) and how soon after it happens a clip is ready, and how many moments were passed on and why.
- The chat delay is worked out live from the stream and kept up to date (leave Chat delay empty), instead of a fixed 6 seconds.
- A replay tool (tests/live_replay.py) that runs a recorded stream through live detection against known moments and reports precision, recall, false positives, misses, boundaries and delay.

### Changed
- When chat disconnects or goes quiet, live clipping finds moments from the stream's sound until chat is back.
- A moment carried only by chat needs more people than usual reacting; one or two people spamming no longer make a clip. Repeated messages from one person count less and less.
- Two automatic moments less than 20 seconds apart are one moment, whatever the clip amount.
- When moments compete for the same stretch, or wait for captions or rendering, the strongest goes first (and a clip you asked for before all of them).
- Moving a clip's start or end to a pause no longer makes it shorter than the shortest clip length you set.

## [3.7.0] - 2026-10-13

Export formats, better captions and sound, honest time estimates, and performance settings.

### Added
- Export presets for TikTok, YouTube Shorts, Instagram Reels and X (Settings › Export format), each with its size, frame rate, quality, sound and longest clip. A clip longer than the platform takes gets a warning in Exports.
- Advanced export settings: resolution, frame rate, H.264, H.265 or VP9 (.webm), quality or bitrate, audio bitrate and file type, with Reset.
- Captions burned in, burned in plus a .srt file, or only a .srt file.
- File name templates with {title}, {streamer}, {number}, {date}, {platform}, {source}, {hashtags}, {project} and {preset}, with a live example.
- Sound: every clip evened out to the preset's loudness (−14 LUFS by default), optional background noise reduction and clearer voices.
- Caption words: replace words everywhere in captions, and a list of words for Whisper to expect. The streamer's name and the channel's emotes are passed along too.
- Caption Outline and Shadow sliders, and saved caption styles you can apply to any clip.
- Time left for each render and the whole queue (Exports, Home, status bar), based on how fast this PC rendered before.
- Settings › Performance: renders at once (1–3), downloads at once (1–2), and keep the PC responsive or finish faster.

### Changed
- Whisper no longer captions silence or music with invented lines ("thanks for watching").
- The same clip sent twice renders once.
- A render that comes out without sound is redone; an almost silent one gets a warning. Render steps show what's happening (getting captions ready, rendering, checking the file).
- Learned trims never make a clip shorter or longer than the clip lengths you set.

## [3.6.0] - 2026-10-13

Titles and captions: two titles for every clip, a separate description, optional hashtags.

### Added
- Two titles for every clip: A, the best line said or how chat reacted, and B, the same idea with the streamer's name worked in. Both show under the title box; click one to use it. Both are saved with the project.
- Set how the streamer's name is written (for example JasonTheWeen); title B and the descriptions update. Without a name, B is a second, different kind of title.
- Post captions are now a description of their own, not a copy of the title: what was said or how chat reacted, and whose stream.
- Up to five hashtags that fit the clip (the platform, the streamer, the mood), and a Hashtags switch to leave them off.
- Settings › Titles and captions: which title new clips use (A or B), and hashtags on or off.

### Changed
- Titles are tidied: no shouting in capitals, no stammered repeats, no trailing filler, one "!" at most, and long lines end on a word.
- Title templates only describe what the clip shows. Lines that claimed things the signals can't know ("Absolutely clutch", "The cleanest play of the stream") are gone.
- Generic tags (#fyp, #streamer) are no longer added.

## [3.5.0] - 2026-10-13

Better clip finding: more signals, scores you can read, settings for each kind of stream.

### Added
- A 0–100 score on every clip, with a breakdown of what made it (chat, volume, laughter, screams, emotes, chat surge, sudden reaction). Scores rank moments within a stream; they can't promise views.
- 7TV, BetterTTV and FrankerFaceZ emotes: the channel's emote names are downloaded (cached for a day), and waves of them from many chatters count as reactions. Without them, or offline, it carries on.
- Stream types: Gaming, IRL / Just Chatting, Reactions, Interviews, Podcasts and Any stream, each weighing the signals differently with its own clip lengths. Also "How many moments" (Fewer, Normal, More) and shortest/longest clip.
- The chat delay is worked out from the stream itself (leave Chat delay empty), instead of always 6 seconds.
- Detection settings in the Review header: change them, and Try first to see how many clips would be new, dropped or the same. Your kept, skipped and edited clips stay. Settings are saved with the VOD.
- After a skip you can say why (not interesting, bad cut, duplicate, just noise). Settings › Clip ranking shows how many suggestions you keep, why you skip, and how many moments you added by hand.
- New clips learn from your trims: after five, they start and end where you usually move them to (shown in the header; Forget undoes it).
- The editing timeline shows emote activity next to chat.

### Changed
- When chat reacts late, the clip starts before what it was reacting to.
- Two detections of the same moment become one clip instead of two near-identical ones.
- A sudden reaction right after a quiet stretch counts more; a short loud blip nobody reacted to counts less.
- Live clipping uses the stream type you choose and the channel's 7TV/BTTV/FFZ emotes too.

## [3.4.0] - 2026-10-13

Editing: a real timeline, frame-accurate trims, undo, and previews that match the export.

### Added
- An editing timeline under the player: the clip's stretch of the stream with its sound, captions, laughter/screams/cheers, chat activity and content check flags. Drag the clip's edges to trim (they snap to word edges; hold Alt to stop), click to jump, scroll to move, Ctrl+scroll or − Fit + to zoom. Times are stream times, to the hundredth of a second.
- Trim by a single frame (−1f/+1f), or press I and O to start or end the clip at the playhead.
- Restore original cut: back to the cut VodClipper found, any time.
- Undo and Redo (Ctrl+Z, Ctrl+Shift+Z or Ctrl+Y) for trims, titles, post captions and caption edits.
- Frame back and forward (, and .), playback speed from 0.25× to 2× (< and >), jump to the clip's start or end ([ and ]), and a shortcut sheet (?).
- Square (1:1, 1080×1080) and wide (16:9, 1920×1080) clips next to vertical, in Layout › Shape. The preview shows exactly that shape, and the export matches it.
- Exact preview: renders a few seconds around the playhead through the same pipeline as the export (captions, title, censoring, shape), so you can check an edit without exporting the clip.

### Changed
- The shortest clip is now 1 second (was 3).
- Clip times in Review show hundredths of a second.

## [3.3.0] - 2026-10-13

Content Check review: decide what happens to each flag, and keep track of it.

### Added
- A Content check box in Review lists each flag with what was said and when; click the time to hear it.
- Fixes for a flag, each explained first with a Preview, and Undo afterwards: Mute it, Bleep it, End the clip before it, Start the clip after it, Hide it in the title or post caption. They apply when the clip renders; your video is never changed.
- Leave as is, Dismiss, Review and edit (jumps to the words in the Captions tab), Exclude from export (the clip stays but won't render until you include it again), and Remove from the project with Undo. A removed clip doesn't come back when you change the sliders.
- Statuses on every clip: Needs review, Reviewed, Corrected, Dismissed, Excluded from export, plus "changed since it was checked".
- A Flagged tab with a status filter and Leave all, Dismiss all and Exclude all (each asks first).
- History on each clip of what was decided, saved with the VOD.
- Settings: sensitivity (Everything, Skip mild, Only serious), check clips by themselves, show flags right away or collect them, what happens when you render a clip with unreviewed flags (Ask me first, Not until reviewed, Just render it), remember dismissed flags, and check again after edits.

### Changed
- A decision sticks to its flag: it comes back only when the words change, when you check again from scratch, or when you change what the check looks for.
- Flags you left as they are or dismissed aren't censored by automatic censoring.
- Rendering a clip with flags you haven't reviewed asks first by default. Settings › Content check can switch that off.
- Hands-free also holds back clips when rendering is set to "Not until reviewed".

## [3.2.0] - 2026-10-13

Nothing gets lost: your review, your clip numbers and your renders survive changing the sliders, closing the app and crashes.

### Added
- Your review of each VOD is saved as you go: kept and skipped clips, trims, titles, post captions and caption edits. Open the same VOD again and everything is where you left it, sliders included.
- Opening a VOD you've opened before is instant: the analysis is reused instead of listening to the whole stream again.
- Exports and the render queue are kept when you close VodClipper. Renders that hadn't finished start again by themselves next time.
- The Recent list on Home shows how far you got with each VOD.

### Changed
- Every clip has a number (#7) that stays with that moment for good. Moving the Clips, Length or Chat-vs-audio slider no longer renumbers clips, and a moment that comes back gets its old number.
- Clips you kept, skipped, trimmed, retitled or added yourself never drop out of the list when you ask for fewer clips.

### Fixed
- A kept clip could vanish from the list after lowering the Clips slider, and its number could then be given to a different moment that showed up as "Rendered".
- Retrying a failed render replaces its own file instead of leaving a "(2)" copy.
- Every finished file is checked before it counts as done; a broken one is rendered again automatically.
- VodClipper warns that the drive is full before a render starts, not halfway through.
- Temporary files left behind by a render that was cut off are cleaned up.

## [3.1.2] - 2026-10-13

### Fixed
- Exported clips are named after their title only (`core starts their taco bell mukbang.mp4`), without a number in front. A second clip with the same title gets " (2)" instead of overwriting.

## [3.1.1] - 2026-10-13

### Fixed
- Live mode no longer makes a "moment" out of the first minute of a stream, when chat is just saying hi.

## [3.1.0] - 2026-10-13

Smarter clip finding, and live recording without ads.

### Added
- **No ads in live clips.** VodClipper now reads the live stream itself and recognises the ad breaks Twitch stitches in (its `twitch-stitched-ad` markers). Ad breaks are left out of the recording, so they can never end up in a clip; the recording just pauses while an ad would play, and the live header shows how much was skipped.
- **Twitch sign-in** in Settings › Twitch sign-in, through Twitch's own login page in a small window or by pasting your token. With Turbo (or a sub to the channel) Twitch sends the ad-free stream, so recording never pauses. The sign-in also opens subscriber-only VODs, is stored encrypted, and is only sent to Twitch.
- **Laughter, scream and cheering detection.** A small sound detector (about 20 MB, bundled) listens to the whole stream. Moments where the streamer cracks up or screams rank higher even when chat is quiet, and loud music counts for less. It runs on the CPU and adds roughly a minute per hour of video; you can switch it off under Advanced.
- **Clips get their own length (15–90 s).** Each clip starts far enough back to show the setup and runs until the reaction dies down, instead of a fixed 30 seconds. Once a clip has been listened to, its start and end move to the nearest sentence boundary, so nothing starts or stops mid-sentence. Fixed lengths are still available.
- **Deep scan** (optional). Transcribes the whole stream and scores every line: laughter right after it, chat reacting, a sudden change in voice, and how punchline-like it is. Lines that land but that chat and volume missed show up as **quiet gems** in their own Gems tab. You can start reviewing straight away while it runs, and a VOD you deep scanned before opens with its gems ready.
- **Learns what you like, per streamer.** The clips you keep, skip and post teach the ranking. After about eight decisions, moments like the ones you keep move up the list, and hands-free live mode passes on the kind you always skip. See or reset it in Settings › Clip ranking.
- **How many clips are worth it.** The review header shows an estimate like "≈21 strong moments in this 7-hour stream". **Clips to suggest** is now Automatic by default and scales with the stream's length and how much happened.

### Changed
- **Cleaner chat signal.** Chat is now counted by chatters, not messages. Bots (Nightbot, StreamElements and friends), `!commands` and giveaway entries, sub and gift-sub notices, gift-bomb and raid floods, and copypasta no longer create fake moments.
- Live chat reads usernames and Twitch's sub and raid notices.
- Moment reasons mention laughter, screaming or cheering when that's what stood out.
- Re-ranking keeps clips that are still suggested exactly as they were (title, captions, cuts, kept or skipped).

### Fixed
- Live chat timing no longer drifts after the stream reconnects.
- A problem while cutting or adding a live moment no longer stops the recording.
- Rendering can't stall on a long ffmpeg error output.
- Unexpected server errors now come back as a message instead of a dropped request.
- Two live sessions started in the same minute no longer share a folder.

## [3.0.1] - 2026-10-12

### Fixed
- Updates keep working now that the GitHub repository has moved to allen1versonfr/vodclipper.
  - VodClipper points at the new address.
  - It follows GitHub's redirect for a moved repository, and keeps the access token for private ones.

## [3.0.0] - 2026-10-12

VodClipper 3. Live mode is now hands-free: start it, go watch the stream, and clips are titled, checked and rendered on their own while you watch.

### Added
- **Hands-free live mode** (the new default).
  - Every moment is titled, run through the content check, and rendered with your Text and Layout style without you touching anything.
  - Finished clips appear in Exports as the stream goes on.
  - **Review each clip** mode keeps the old way of working.
- **Wait for the stream to start.** Start VodClipper before you go live (or before the streamer you clip does) and recording begins by itself.
- **Keep watching after the stream ends.** VodClipper waits for the channel's next stream and starts again.
- **Clip hotkey, Ctrl+Alt+C.** Clips the last 30 seconds from any window while you watch or play, with a sound to confirm it. You can turn it off in Settings › Live clipping.
- **How many clips.** Choose Fewer, Normal, More or Lots, before or during a stream.
  - Each level sets how big a moment has to be and how far apart automatic clips are.
  - Past broadcasts can now suggest up to 100 clips.
- **Content check** (the "TOS scanner"), optional, in Settings › Content check.
  - Checks what each clip says, its title and its post caption for hate slurs, self-harm and harassment, personal info (phone numbers, emails and street addresses), violence, sexual terms, drugs, swearing and gambling, plus your own blocked words.
  - Flags show on each clip and in Exports.
- **Censoring.** Flagged words can be hidden in captions and titles ("f***"), muted, or bleeped in the audio. You choose which categories get censored.
- Hands-free holds back clips with serious flags so you can look at them first, instead of rendering them.
- Optionally send finished hands-free clips to your TikTok drafts automatically. You still finish each post in the TikTok app.
- **Failed renders explain themselves.**
  - Each failure says what went wrong in plain words (drive full, file open in another program, encoder or captions problem, damaged source…) and what to do about it, with the technical details underneath.
  - Retry from the clip, from Exports, or retry everything that failed at once.
- **Updates from a private repository.** Add a read-only GitHub token in Settings › Updates and the built-in updater can see private releases. The token is stored encrypted.

### Changed
- The live controls are now a **How many clips** menu and a **Hands-free** switch, replacing Sensitivity and Auto-render.
- The live status shows when it's waiting for the stream, and the Live button in the title bar takes you back to live clipping from anywhere.
- Lists in Review and Exports update in place, so thumbnails no longer flicker while a stream is running.

### Fixed
- Live sessions started from a stream link now use the channel name as their title.

## [2.2.0] - 2026-10-12

Editing tools inspired by CapCut.

### Added
- **Move the title and captions.** Drag either one on the phone preview to place it anywhere.
  - A guide shows when the text is centred, and the parts of the frame that TikTok's own buttons cover are marked.
  - **Reset positions** puts both back in their usual places.
- **Fix captions by hand.** The new **Captions** tab lists every caption line with its time.
  - Click a line to jump to it, then type to correct what Whisper heard, delete a line, or add your own caption at the playhead.
  - A line you edit stays together as one caption, and **Undo all edits** brings back the original transcript.
  - Rendered clips use your corrected captions.
- **Caption styles:** Pop, Highlight (a colour box behind the spoken word), Karaoke, Glow and Clean, plus an option to switch off the pop-in animation.
- **Title styles:** white box, dark box, colour box or outline, with a size slider.
- **Eight fonts for titles and captions:** Classic, Montserrat, Poppins, Inter, Anton, Bebas Neue, Bangers and Luckiest Guy. They're bundled with the app, so clips look the same on every PC.
- The self-test now renders a clip with hand-edited captions, a bundled font and moved text, and checks where the text lands.

### Changed
- The clip inspector is split into **Clip**, **Captions**, **Text** and **Layout** tabs.
- README badges no longer depend on GitHub's API, so they show up while the repository is private. CI checks that the version badge and changelog match `src/version.py`.
- Updated the GitHub Actions used by the build to their Node 24 versions.

### Fixed
- Clips whose title contains an apostrophe or quotes now render. The subtitles file now gets a plain internal name instead of one built from the title.
- When the repository can't be reached for updates, the message now explains why.

## [2.1.0] - 2026-10-12

### Added
- **Automatic updates.** VodClipper checks GitHub for new releases when it starts and every few hours after that.
  - When there's a new version, the status bar shows **Update to x.y.z** and Settings › Updates lists what's new.
  - **Update now** downloads the new installer, checks it against GitHub's checksum, closes VodClipper, upgrades it in place and opens it again. Your clips, projects, settings and TikTok sign-in are kept.
  - Portable copies link to the download page instead.
  - Automatic checks can be turned off in Settings › Updates.
- CI updates an installed copy of the app to a new release and checks that it reopens.

### Changed
- Settings has a separate Updates section, and About now holds only the uninstaller and the log location.

## [2.0.0] - 2026-10-12

The live update. VodClipper can now clip a channel while it's on air and post straight to TikTok. The whole interface has also been rebuilt.

### Added
- **Live mode.** Paste a channel name to record the stream in 10-second segments while it's on air.
  - Chat is read anonymously, and audio and chat are scored the same way as for VODs.
  - Every strong peak becomes a titled moment ready to review. There's no limit on the number of clips.
  - **Clip last 30s** grabs a moment by hand.
  - Optional auto-render renders every moment as soon as it's found.
  - A rolling 15-minute buffer keeps disk use flat during long streams.
- **TikTok posting**, using TikTok's official Content Posting API.
  - Sign in through the browser. Your tokens are encrypted with Windows DPAPI.
  - Post directly or send to TikTok drafts, with upload and processing status shown in the app.
  - The post form follows TikTok's content sharing guidelines: creator info, privacy with no default, interaction toggles, commercial content disclosure and the required declarations.
- **A new desktop interface.**
  - Sidebar with Home, Review, Exports and Settings, a docked hype timeline, a clip inspector and a status bar.
  - Neutral graphite palette with line icons, set in Inter (bundled, so it looks the same on every PC).
- **End-to-end tests.** They drive the real app against a simulated live stream, fake Twitch chat and a mock TikTok API, and run in CI against the built exe.
- Versioned releases. Each new version publishes the installer and a portable zip, with notes taken from this changelog.

### Changed
- Repository reorganised into `src/`, `scripts/`, `installer/`, `docs/` and `tests/`.

### Fixed
- Live: finished segments are now detected from the recording folder, not from ffmpeg's segment list, which the Windows build doesn't update while recording.
- Live: the recorder now reconnects if no new video arrives for 45 seconds, and it detects the end of the stream from the playlist.
- Moments from the same live session no longer get duplicate titles.
- Clips you kept no longer reappear after a slow queue refresh.
- Enter keeps the current clip even right after you've clicked a button.

## [1.3.0] - 2026-10-12

### Added
- **9:16 review queue.** Suggested clips play one at a time in a phone-sized preview, showing the layout, the title and word-by-word captions drawn live over the VOD.
  - Keep or skip with buttons or the keyboard, and move between clips TikTok-style with up and down.
- **Render queue.** Kept clips render in the background, and finished clips play back in the phone preview.
- **Auto titles.** A title is picked from the transcript and the chat reaction, either the best quote near the peak or a title that matches the mood.
  - You can cycle through alternatives.
  - Each export gets a post caption with hashtags, saved next to the video as a `.txt` file.
- Exported files are named after their titles.

### Changed
- The transcript is cached per VOD and reused for titles, the preview and rendering.

## [1.2.0] - 2026-10-12

### Added
- **Windows installer.** A per-user setup with Start menu and desktop shortcuts, listed in Settings › Apps.
- **Uninstaller.** It removes app data and asks before deleting your clips.
- **Storage panel** showing disk usage, with **Delete VODs**, **Delete all clips** and **Uninstall** buttons.
- CI installs and uninstalls the app on Windows on every build.

### Changed
- Caption models are now stored in VodClipper's own data folder, so uninstalling removes them too.

### Fixed
- The TwitchDownloader download no longer fails when GitHub's API rate limit is hit.

## [1.1.0] - 2026-10-12

### Added
- **Standalone Windows app.** VodClipper ships as an exe in its own window, so you don't need Python.
- Missing tools (FFmpeg, yt-dlp, TwitchDownloader) can be downloaded from inside the app.
- A built-in self-test (`VodClipper.exe --selftest`), run on every CI build.

### Fixed
- Captions work again with PyAV 19. Audio is now decoded with FFmpeg and passed to Whisper as samples.

## [1.0.0] - 2026-10-12

First release.

### Added
- Takes a Twitch VOD link or a local video and finds its best moments.
  - **Chat:** surges in messages and in reactions like KEKW, POG or "clip it".
  - **Audio:** spikes measured against the surrounding minutes, ignoring muted DMCA sections.
- Review and trim clips on a hype timeline, or add your own.
- Three vertical layouts: facecam above gameplay, full crop, and blurred fit.
- Word-by-word captions with Whisper.
- 1080×1920 MP4 export using your GPU's video encoder, with automatic fallback to the CPU.

[3.0.1]: https://github.com/allen1versonfr/vodclipper/compare/v3.0.0...v3.0.1
[3.0.0]: https://github.com/allen1versonfr/vodclipper/compare/v2.2.0...v3.0.0
[2.2.0]: https://github.com/allen1versonfr/vodclipper/compare/v2.1.0...v2.2.0
[2.1.0]: https://github.com/allen1versonfr/vodclipper/compare/v2.0.0...v2.1.0
[2.0.0]: https://github.com/allen1versonfr/vodclipper/releases/tag/v2.0.0
[1.3.0]: https://github.com/allen1versonfr/vodclipper/commit/dcb1473
[1.2.0]: https://github.com/allen1versonfr/vodclipper/commit/76be94b
[1.1.0]: https://github.com/allen1versonfr/vodclipper/commit/bb53c2c
[1.0.0]: https://github.com/allen1versonfr/vodclipper/commit/b40b498
