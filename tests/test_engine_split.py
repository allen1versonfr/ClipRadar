"""
engine.py is being split into modules, one section at a time (docs/plans/hardening.md, phase 4). This checks the moves
so far kept their promises:

- engine.py still re-exports every moved name, as the same object, so callers and scripts/ keep working;
- engine.py no longer defines any of them itself (one copy of each);
- no test, script or module replaces a moved name through engine (engine.X = fake, setattr(engine, "X", …)): that
  stops working once the code calling X lives in the new module, which looks X up there. Patch the new module;
- each new module can be imported on its own, before engine, and is then the same module engine re-exports;
- the same for what moves out of server.py (phase 5, SERVER_MOVED), whose modules also read server's shared state as
  S.<name> at call time and never copy it (from server import ...);
- engine.py imports each new module at its top level, so PyInstaller's analysis (scripts/build_exe.bat and
  .github/workflows/build.yml, which freeze src/app.py) finds it without a --hidden-import.

When a section moves, add its module and names to MOVED.

  python tests/test_engine_split.py
"""

from __future__ import annotations

import ast
import glob
import importlib
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
sys.path.insert(0, os.path.join(ROOT, "src"))


# the sections moved out of engine.py so far: module -> the names it took
MOVED = {
    "storage": ["VIDEO_EXT", "_keep_history", "_folder_files", "delete_folder", "folder_use", "_with_video", "folder_videos", "video_in", "delete_video", "cover_file", "hide_recent", "storage_summary", "delete_vods", "delete_clips", "recent_projects", "_project_dirs", "_vod_files",
                "_has_vod", "_has_chat", "_clip_files", "_size", "_dir_size", "_remove", "_local_video", "_prune", "_unsearch"],
    "acquire": ["Source", "started_at", "local_workdir", "_meta", "acquire", "LOW_HEIGHT", "low_quality", "_video_format",
                "_write_info", "_sound_part", "_size_of", "_Soon", "_check_download_space", "probe_url",
                "_youtube_chat", "_download_video", "_Stepper", "_finish_download", "_ytdlp_cli", "FRAGMENTS",
                "DOWNLOAD_STALL_S", "SOUND_GRACE_S", "NO_FASTSTART", "TDL_PART", "_watch_stall", "_container",
                "_reusable", "_download_bytes", "_download_sig", "_carry_caches", "_drop_leftovers", "_fragmented", "_rejoin", "_unfragment", "_join_line", "_file_size", "_join_progress", "_move_over", "kill_tree", "_ytdlp_module",
                "DownloadStalled", "PIPE_GRACE_S", "_lines", "_wait_ended",
                "_clean_ytdlp_error", "_download_chat", "_with_info", "_early_sound", "_hand_over",
                "_sidecar_chat", "load_chat", "_chat_games", "game_at", "_yt_chat", "_yt_emoji", "chat_times",
                # 6.45.0
                "RETRY_SLEEP", "TDL_CACHE", "TWITCH_PIECE_S", "_DISK_FULL", "_OUTDATED", "_SKIPPED", "_tree_size", "_update_ytdlp", "tdl_video_cmd", "_REFUSED", "tdl_heights",
                "tdl_listing", "tdl_quality", "_wrong_way_up", "wide_first"],
    "whisper": ["LOW_FIRST", "_wanted", "_caption_waiting", "_whisper_lock", "_whisper_used", "_whisper_busy", "_busy_lock", "WHISPER_IDLE", "WHISPER_KEEP",
                "whisper_cpu_threads", "release_whisper", "_release_timer", "_release_later",
                "whisper_available", "_load_whisper", "CARD_REST", "_card_rest", "_CARD_ERROR",
                "whisper_device", "FEW_WORDS", "CARD_GAIN", "REHEAR_FROM", "_HALLUCINATION", "transcribe",
                "_transcribe", "_transcribe_locked", "_hear", "extract_audio", "_whisper_cache", "_whisper_device",
                "_whisper_said", "SCAN_BEAM",
                # 6.44.0: long stretches heard in batches
                "BATCH_FREE_GB", "BATCH_FROM", "BATCH_SIZE", "_batch_size", "_batched", "_pipeline",
                # 5.23.1: whose turn it is on Whisper, so a job waiting for it says what for
                "_holder", "WAIT_POLL", "turn", "busy_with", "Unneeded"],
    "render": ["LOUD_KEYS", "_LOUD_JSON", "_Loudness", "_pre_filters", "_target", "loudnorm", "measure_loudness",  # 6.44.0
               "parse_loudness",
               "RenderOpts", "SHAPES", "out_size", "final_size", "audio_filter", "effective_layout", "CAM_LAYOUTS", "cam_shape", "_even",
               "MAX_FPS", "output_fps", "SPEEDS", "_num", "MAX_CAMS", "MAX_ZOOM", "MIN_CAM_PX", "crop_filter",
               "PUNCH_ZOOM", "PUNCH_MAX", "PUNCH_GAP", "PUNCH_EDGE", "punch_beats", "punch_filter",
               "build_filter", "_ass_color", "_ass_time", "_ass_escape", "FONTS", "FONT_SCALE",
               "CAPTION_STYLES", "TITLE_STYLES", "TITLE_YELLOW", "MAX_TEXT_SIZE", "FONT_GLYPH", "TITLE_GROW",
               "FIT_MIN", "CAP_NEAR", "FIT_FLOOR", "TITLE_LINES", "TITLE_LEAST", "text_width", "EMOTE_AT", "EMOTE_H", "EMOTE_KEYS", "emote_marks", "_emote_room", "_emote_gaps", "emote_places",
               "fit_text", "caption_size", "wrapped_lines", "fonts_dir", "_font", "fonts_for", "CAPTION_MOTIONS",
               "FILLER_WORDS", "EMPH_WORDS", "caption_words", "motion_of", "_emphasised", "LINE_LEADS",
               "LINE_LEADS_SOFT", "_line_cost", "_balance", "_chunks", "WM_POSITIONS", "marks_of", "_mpos",
               "mark_anchor", "watermark_anchor", "mark_window", "watermark_window", "_mark_fs",
               "_mark_dialogue", "_wm_alpha", "_shifted", "_join_lines", "title_border", "TITLE_DEFAULT_Y",
               "TITLE_TOP", "title_top", "build_ass", "_encoder_cache", "_encoder_choice", "_encoder_probe_lock", "RENDER_THREADS", "RESPONSIVE_CPU_THREADS", "RENDER_PRIORITY", "ENDING_MAX", "STALL_MAX",
               "_HW", "_HW_HEVC", "CPU_ENCODERS", "HW_SLOTS", "HW_SLOT_WAIT", "_hw_slots", "_hw_fails", "_HW_BUSY", "HW_DECODE",
               "hw_failed", "hw_worked", "_rate_args", "video_encoder", "_probe_hw", "_with_rate", "write_srt",
               "DARK_LUMA", "SEEN_LUMA", "SEEN_SHARE", "BLUR_SHARP", "picture_check", "audio_peak",
               "read_through", "_crop_failed", "_graph_failed", "LOOKS", "look_filter", "look_values", "LAYOUT_NAMES", "_first_reason", "_frame_luma",
               "_start_lumas", "black_start", "_ffmpeg_reason", "SPANS_INLINE", "mute_commands", "mute_graph", "without_voice", "_payoff_graph",
               "render_clip", "W", "H", "PUNCH_IN", "PUNCH_HOLD", "PUNCH_OUT", "WM_TOP", "WM_BOTTOM",
               "_AMF_SPEED", "_HW_Q", "_QSV_SPEED",
               "_graphs_chain", "captions_apart", "text_layers", "sound_apart"],      # 6.70.0, 6.73.2
    "analysis": ["HYPE", "_TOKEN", "REACT", "STRETCHED", "REACT_PHRASES", "LAUGH_TEXT", "_STRETCH",
                 "TOKEN_REPEAT", "_react_points", "CONFUSED", "CRINGE", "CONFUSED_PHRASES", "CRINGE_PHRASES",
                 "_UHH", "_HMM", "_CONFUSED_ASK", "KINDS", "_EMOTE_TOK", "_KIND_OF", "_awkward_points",
                 "GAME_REACT", "GAME_ALONE", "GAME_PHRASES", "_ONE_V", "_game_points",
                 "reaction_kind", "MOOD_LABEL", "MOOD_MIN", "chat_mood", "_awkward_word", "names_in", "chat_weight",
                 "is_reaction", "FINE_HZ", "measure_audio", "_rolling", "_robust_z", "_fit", "EVENT_WEIGHTS",
                 "AGREE_WEIGHT", "Analysis", "analyze", "ANALYSIS_VERSION", "_analysis_key", "_save_analysis",
                 "_load_analysis", "analyze_cached", "_finish", "chat_rate", "_audio_z", "score_signals",
                 "Clip", "estimate", "MAX_AUTO_CLIPS", "STANDOUT_GAP", "standout_bar", "_snap", "smart_bounds",
                 "fixed_bounds", "_ends_sentence", "refine_with_words", "clip_features", "moment_scores",
                 "NO_CHAT_JOIN", "NO_CHAT_SCALE", "strength", "grades", "WEAK_QUALITY", "NO_CHAT_WEAK", "NO_CHAT_CLOSE", "HELD_S", "HELD_FROM", "HELD_WEIGHT", "HELD_SCALE", "MIN_AUTO_CLIPS",
                 "pick_clips", "_reason", "make_thumb", "MIN_LEN", "MAX_LEN", "STRONG", "GOOD"],
}

# the same for server.py (hardening phase 5): the moved modules read server's shared state as S.<name>, never a copy
SERVER_MOVED = {
    "render_queue": ["queue_public", "queue_summary", "cancel_item", "RENDER_CANCEL_GIVEUP", "SCREEN_WAIT", "_screen_done", "_screen_jobs", "_look", "SOUND_LOG", "play_sound", "queue_add", "_render_projects",
                     "_render_project", "_render_projects_lock", "queue_busy", "_file_name", "MB_PER_SECOND",
                     "_check_space", "_check_output", "BrokenOutput", "_prehear", "_HearClock", "HEAR_STILL", "HOLDER_STILL", "_prehear_wake",
                     "_prehear_started", "_needs_captions", "_prehear_one", "_prehear_loop", "start_prehear",
                     "_wait_prehear", "_render_inputs", "FIX_NEAR", "_open_with_payoff", "_validate_render", "_render_item", "TEST_HOOKS",
                     "_UNMEASURED", "_check_sound", "_picture_soon", "_check_picture", "RETRYABLE", "RAM_SHORT",
                     "_CARD_WORDS", "classify_render_error", "friendly_render_error", "redact", "set_stage",
                     "HISTORY_KEEP", "_attempt_start", "_attempt_end", "_after_render", "MAX_WORKERS",
                     "apply_perf", "_workers", "background_priority", "_lowered", "_set_priority", "open_priority_gate", "hold_changed", "_priority_gate", "queue_eta", "queue_note", "MEM_RESERVE", "_mem_short", "queue_worker",
                     "youtube_opts"],
    "listening": ["START_GUESS", "note_start", "start_seconds", "_deep_model", "deep_status", "_covered", "_update_gems", "start_deep_scan", "_tx_file",
                  "_video_sig", "_load_transcripts", "_save_transcripts", "_tx", "_heard", "_vocab", "_without",
                  "ensure_words", "start_listening",
                  # 5.21.0: Deep scan's speed, ETA and limits
                  "SCAN_STEP", "SMALL_STEP", "LISTEN_WAIT", "STALL_AFTER", "SAVE_EVERY", "TOO_MUCH_BAD", "GUESS",
                  "_where", "_speed_file", "speed", "_remember", "_left", "fmt_left",
                  # 5.23.1: what a job waiting for Whisper says
                  "WHO", "waiting_text",
                  # 6.45.0
                  "_emotes_used", "_used_cache"],
    "live_glue": ["REPLAY_SPEEDS", "replay_source", "LIVE_ON", "live_active", "live_list", "buffers", "_same_source", "_known_title", "_titles", "sources_view", "on_hotkey",
                  "PriorityGate", "live_gate", "_live_prio", "live_on_moment", "_live_delay",
                  "LIVE_VOD_CHECK", "live_vod_setting", "_live_outcome", "start_live_session", "restore_recordings", "keep_place", "_newer_edits", "live_view",
                  "_session_ended",
                  # 6.52.0: streams that ended, back in Review after a restart
                  "restore_ended", "RESUME", "ENDED", "HOME_KEEPS", "KEEP_ENDED"],
    "previews": ["preview_path", "start_preview", "_framing_dir", "_warm_framing", "_auto_layout",
                 "_cams_for", "cams_view", "fix_framing", "faces_at", "follows",
                 "_framing_for", "PREVIEW_KEYS", "_preview_cache", "_preview_lock", "PREVIEW_CACHE_MAX",
                 "preview_extras", "_previews", "start_preview_render",
                 "sound_cues", "sounds_of", "tag_words", "who_talks", "_who_jobs", "_who_lock"],
}
# and for studio_auto.py (phase 6): YouTube Studio's upload, which uses studio_auto's browser plumbing at call time
STUDIO_MOVED = {
    "youtube_auto": ["YT_TITLE_MAX", "YT", "youtube_title", "_yt_tab", "_yt_put", "_upload_picker", "_dialog_control", "_radio_control", "upload_youtube",
                     "VISIBILITY", "_click", "_finish", "YT_DIALOG", "_picked", "_pick",
                     "YT_LINK", "LINK_WAIT", "video_link",   # 5.9.0: the video link from the dialog
                     "YT_SCHEDULE",                          # 5.13.0: the visibility step's Schedule
                     "NEXT_WAIT", "NEXT_EVERY",                # 5.14.0: Next pressed as soon as a step has gone by
                     "TITLE_BOX", "TITLE_SETTLE", "_keep_title",   # 5.19.0: the title typed in the title box and kept
                     "YT_CHECKS", "CHECKS_WAIT", "_out_or_anyway", "_submit", "_set_english", "_CHECKS_WORDS",    # 5.33.0: Publish anyway while YouTube still checks
                     "SENDING_BPS", "SENDING_MARGIN", "_sending", "OPEN_TRIES", "LANGUAGE_WAIT",
                     "_still_sending", "_mark_sending",
                     # 6.31.0: many uploads on one page
                     "DESC_BOX", "DETAILS_TRIES", "PRESS_AGAIN", "PRESSES", "PICKER", "SENT_QUIET", "SENT_STALL", "STALE", "_busy", "_used", "_ANY_SHOWN", "_CLOSE", "_CREATE", "_LIMIT", "_OVER", "_PROBLEM", "_SENDING",
                     "_UPLOAD_ITEM", "_again", "_create_menu", "_details", "_is_studio", "_no_language", "_refused", "_same_page", "sending", "wait_sent",
                     "YT_THUMB", "THUMB_WAIT", "THUMB_LEFT", "_put_thumbnail",    # 6.39.0: the thumbnail
                     # 6.52.0: the dialog the video is in, its questions, and a thumbnail that has to show
                     "WIZARD", "_IN", "_inner", "_ANYWAY", "_GOT_IT", "_GO_BACK", "_DIALOGS", "_OUT_DIALOGS", "_ASKED", "_SAYS", "_CHECKING", "GOT_IT_AFTER", "CHECKS_AGAIN", "CHECKS_GIVE", "THUMB_SHOW", "_THUMB_BOXES", "_THUMB_SHOWS", "_THUMB_DONE", "_thumbnail",
                     # 6.69.0: a Short's Related video
                     "YT_RELATED", "_RELATED_BOX", "_RELATED_DIALOG", "_RELATED_CARDS", "_RELATED_DONE", "_RELATED_CLOSE", "_RELATED_SHOWS", "_RELATED_HAS", "_RELATED_NOW", "HAS_WAIT", "EDIT_URL", "RELATED_OPEN", "RELATED_SAVE", "RELATED_WAIT",
                     "_pick_related", "_try_pick", "_edit_page", "_drop_tab", "_related_after", "check_related",
                     # 6.66.0: the day's upload limit, remembered for 24 hours
                     "LIMIT_FILE", "LIMIT_SECONDS", "_clock", "_limit_path", "clear_limit", "limit_until", "limit_wait", "note_limit"],
                        # 6.6.5: a tab still sending a video is left alone
}
HUBS = {"engine": MOVED, "server": SERVER_MOVED, "studio_auto": STUDIO_MOVED}

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


with open(os.path.join(ROOT, "src", "engine.py"), encoding="utf-8") as f:
    engine_src = f.read()
files = sorted(glob.glob(os.path.join(ROOT, "tests", "*.py")) + glob.glob(os.path.join(ROOT, "scripts", "*.py"))
               + glob.glob(os.path.join(ROOT, "src", "*.py")))
texts = {}
for p in files:
    with open(p, encoding="utf-8", errors="replace") as f:
        texts[os.path.relpath(p, ROOT)] = f.read()

def defined(module: str) -> set:
    """Every name the module defines at its top level: def, class, and assignments (plain, annotated, a, b = …)."""
    with open(os.path.join(ROOT, "src", module + ".py"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    out = set()
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.add(n.name)
        targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
        for t in targets:
            out |= {e.id for e in ast.walk(t) if isinstance(e, ast.Name)}
    return out


for hub, moved in HUBS.items():
    hub_mod = importlib.import_module(hub)
    with open(os.path.join(ROOT, "src", hub + ".py"), encoding="utf-8") as f:
        hub_src = f.read()
    for module, names in moved.items():
        mod = importlib.import_module(module)
        have = defined(module)
        check(f"the list for {module} has every name {module}.py defines (none left out of {hub}'s re-export)",
              have == set(names), {"not listed": sorted(have - set(names)), "not defined": sorted(set(names) - have)})
        missing = [n for n in names if not hasattr(mod, n)]
        check(f"{module}.py has every name it took", not missing, missing)
        not_same = [n for n in names if getattr(hub_mod, n, None) is not getattr(mod, n, object())]
        check(f"{hub} re-exports {module}'s names, the same objects", not not_same, not_same)
        still = [n for n in names if re.search(rf"^(def|class) {re.escape(n)}\b|^{re.escape(n)} *[:=]", hub_src, re.M)]
        check(f"{hub}.py doesn't define {module}'s names any more", not still, still)
        check(f"{hub}.py imports {module} at its top level (PyInstaller finds it)",
              re.search(rf"^(from {module} import|import {module}\b)", hub_src, re.M) is not None)
        # imported on its own (a script, a test), before the hub: the same module the hub re-exports, not a half-loaded copy
        alone = subprocess.run([sys.executable, "-c", f"import {module}, {hub}; "
                                f"assert all(getattr({hub}, n) is getattr({module}, n) for n in {names!r})"],
                               cwd=os.path.join(ROOT, "src"), capture_output=True, text=True, timeout=180)
        check(f"{module} imports on its own, before {hub}", alone.returncode == 0, alone.stderr[-600:])
        alt = "|".join(re.escape(n) for n in names)
        who = {"engine": "engine", "server": "(?:server|S)"}.get(hub, hub)
        patch = re.compile(rf"\b{who}\.({alt})\s*=(?!=)|setattr\(\s*{who}\s*,\s*['\"]({alt})['\"]")
        found = [f"{path}:{text.count(chr(10), 0, m.start()) + 1}: {m.group(0)}"
                 for path, text in texts.items() for m in patch.finditer(text)]
        check(f"nothing replaces one of {module}'s names through {hub} (patch {module}.<name> instead)", not found,
              "; ".join(found))
        if hub != "engine":
            copies = re.findall(rf"^\s*from {hub} import .*$", texts[os.path.join("src", module + ".py")], re.M)
            check(f"{module} reads {hub}'s names at call time, never a copy (from {hub} import ...)", not copies, copies)

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
