"""Frame-accurate cuts of a cleaned VOD, copying closed GOPs and encoding only their cut edges."""

from __future__ import annotations

import json
import math
import os
from fractions import Fraction
from pathlib import Path

import engine


def _streams(path, check):
    result = engine.run([engine.ffprobe(), "-v", "error", "-show_streams", "-show_data", "-of", "json", path],
                        timeout=60, check=check)
    return json.loads(result.stdout)["streams"]


def _bytes(dump):
    return bytes.fromhex(" ".join(line.split(":", 1)[1].split("  ", 1)[0].strip()
                                  for line in dump.splitlines() if ":" in line))


def _idr(data, codec, size):
    """A keyframe may be an open-GOP recovery point. Only an IDR can start and end a copied run safely."""
    at = 0
    while at + size < len(data):
        length = int.from_bytes(data[at:at + size], "big")
        at += size
        if not length or at + length > len(data):
            return False
        kind = data[at] & 31 if codec == "h264" else (data[at] >> 1) & 63
        if (codec == "h264" and kind == 5) or (codec == "hevc" and kind in (19, 20)):
            return True
        at += length
    return False


def _closed_keys(source, keys, fps, video_start, codec, size, check):
    closed = set()
    # Only ask for the first packet near a proposed join; an entire VOD need not be scanned or decoded.
    for offset in range(0, len(keys), 8):
        intervals = ",".join(f"{video_start + k / fps + 0.001:.6f}%+#1" for k in keys[offset:offset + 8])
        result = engine.run([engine.ffprobe(), "-v", "error", "-select_streams", "v:0", "-read_intervals", intervals,
                             "-show_packets", "-show_data", "-show_entries", "packet=pts_time,flags,data", "-of", "json", source],
                            timeout=60, check=check)
        for packet in json.loads(result.stdout).get("packets", []):
            if "K" in packet.get("flags", "") and _idr(_bytes(packet.get("data", "")), codec, size):
                closed.add(round((float(packet["pts_time"]) - video_start) * fps))
    return sorted(closed)


def plan(source, kept, keys, format_start, check):
    """Work in whole source frames for CFR MP4s. Each retained range has up to two encoded edges and a copied middle."""
    stream = next(s for s in _streams(source, check) if s["codec_type"] == "video")
    codec = stream.get("codec_name")
    pixel = stream.get("pix_fmt")
    fps = float(Fraction(stream.get("r_frame_rate", "0/1")))
    average = float(Fraction(stream.get("avg_frame_rate", "0/1")))
    frames = int(stream.get("nb_frames") or 0)
    duration = float(stream.get("duration") or 0)
    video_start = float(stream.get("start_time") or 0)
    offset = video_start - format_start
    extra = _bytes(stream.get("extradata", ""))
    length_offset = 4 if codec == "h264" else 21
    if (codec not in ("h264", "hevc") or pixel not in ("yuv420p", "yuv420p10le")
            or not 1 <= fps <= 120 or abs(average - fps) > fps * 0.0001 or not frames
            or abs(duration * fps - frames) > 0.5 or not -0.001 <= offset <= 0.15
            or stream.get("side_data_list") or len(extra) <= length_offset or extra[0] != 1):
        raise RuntimeError("This video's timing or format needs the regular exact-cut encoder.")
    spans = [(max(0, math.ceil((a - offset) * fps - 1e-6)), min(frames, math.ceil((b - offset) * fps - 1e-6))) for a, b in kept]
    if any(b <= a for a, b in spans):
        raise RuntimeError("A retained section is shorter than a source frame.")
    candidates = sorted({0, *(round((k - offset) * fps) for k in keys if 0 <= (k - offset) * fps < frames - 0.5)})
    # Probe only the closest candidate on each edge. If it is open-GOP, the short retained piece is encoded.
    nearest = set()
    for a, b in spans:
        left = next((k for k in candidates if k >= a), None)
        right = next((k for k in reversed(candidates) if k <= b), None)
        if left is not None and left < b:
            nearest.add(left)
        if right is not None and right > a and b < frames:
            nearest.add(right)
    closed = _closed_keys(source, sorted(nearest), fps, video_start, codec, (extra[length_offset] & 3) + 1, check)
    pieces = []
    for a, b in spans:
        left = next((k for k in closed if a <= k < b), b)
        right = b if b == frames else next((k for k in reversed(closed) if a < k <= b), a)
        if left >= right:
            pieces.append((a, b, False))
            continue
        if a < left:
            pieces.append((a, left, False))
        pieces.append((left, right, True))
        if right < b:
            pieces.append((right, b, False))
    if not any(copy for _, _, copy in pieces):
        raise RuntimeError("No independent picture groups could be copied at these cut points.")
    return stream, fps, offset, spans, pieces


def _concat(path, parts):
    # All paths are generated within this temporary directory. Explicit durations prevent rounding drift.
    Path(path).write_text("".join(f"file '{os.path.basename(name)}'\nduration {duration:.9f}\n"
                                  for name, duration in parts), encoding="utf-8")


def make(source, kept, keys, format_start, info, tmp, final, run, movflags, progress, check, step):
    stream, fps, offset, spans, pieces = plan(source, kept, keys, format_start, check)
    codec = stream["codec_name"]
    total = sum(b - a for a, b in spans)
    length = total / fps
    encoded = sum(b - a for a, b, copy in pieces if not copy)
    extension = "mp4" if codec == "h264" else "ts"  # HEVC needs in-band parameter sets at each join.
    base = [engine.ffmpeg(), "-v", "error", "-y", "-nostdin", "-progress", "pipe:1", "-nostats"]
    threads = min(4, os.cpu_count() or 2)
    video_parts, audio_parts, joins = [], [], []
    elapsed = 0
    for i, (a, b, copy) in enumerate(pieces):
        check()
        duration = (b - a) / fps
        part = os.path.join(tmp, f"video_{i:03d}.{extension}")
        step(f"{'Copying picture' if copy else 'Encoding cut edge'} · part {i + 1} of {len(pieces)}")
        if copy:
            encoder = ["-c:v", "copy"]
        else:
            encoder = ["-c:v", "libx264" if codec == "h264" else "libx265", "-preset", "veryfast", "-crf", "12",
                       "-threads", str(threads), "-pix_fmt", stream["pix_fmt"], "-bf", str(stream.get("has_b_frames") or 0),
                       "-fps_mode", "passthrough"]
            if codec == "hevc":
                encoder += ["-x265-params", f"open-gop=0:repeat-headers=1:pools={threads}:log-level=error"]
            else:
                profile = {"Constrained Baseline": "baseline", "Baseline": "baseline", "Main": "main", "High": "high",
                           "High 10": "high10"}.get(stream.get("profile"))
                if profile:
                    encoder += ["-profile:v", profile]
            for field, option in (("color_range", "-color_range"), ("color_space", "-colorspace"),
                                  ("color_transfer", "-color_trc"), ("color_primaries", "-color_primaries")):
                if stream.get(field) not in (None, "unknown", "unspecified"):
                    encoder += [option, stream[field]]
        if codec == "h264":
            encoder += ["-video_track_timescale", str(Fraction(stream["time_base"]).denominator)]
        run(base + ["-ss", f"{max(0, offset + a / fps):.6f}", "-i", source, "-map", "0:v:0", "-frames:v", str(b - a),
                    *encoder, "-an", part], tmp, duration, lambda f, at=elapsed, n=b-a: progress(0.65 * (at + f*n) / total), check)
        if elapsed:
            joins.append(elapsed / fps)
        elapsed += b - a
        video_parts.append((part, duration))
    video_list = os.path.join(tmp, "video.txt")
    _concat(video_list, video_parts)
    if info.get("has_audio"):
        elapsed = 0
        for i, (a, b) in enumerate(spans):
            check()
            duration = (b - a) / fps
            part = os.path.join(tmp, f"audio_{i:03d}.flac")
            step(f"Keeping cleaned sound · part {i + 1} of {len(spans)}")
            run(base + ["-ss", f"{max(0, offset + a / fps):.6f}", "-i", source, "-t", f"{duration:.6f}", "-map", "0:a:0",
                        "-vn", "-c:a", "flac", "-compression_level", "0", part], tmp, duration,
                lambda f, at=elapsed, n=b-a: progress(0.65 + 0.15 * (at + f*n) / total), check)
            elapsed += b - a
            audio_parts.append((part, duration))
    audio = []
    if audio_parts:
        audio_list = os.path.join(tmp, "audio.txt")
        _concat(audio_list, audio_parts)
        audio = ["-f", "concat", "-safe", "0", "-i", audio_list, "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "256k"]
    step("Joining copied picture and cut edges")
    run(base + ["-f", "concat", "-safe", "0", "-i", video_list, *audio, "-c:v", "copy",
                "-tag:v", "avc3" if codec == "h264" else "hev1", *movflags(length), final], tmp, length,
        lambda f: progress(0.8 + f * 0.17), check)
    output = next(s for s in _streams(final, check) if s["codec_type"] == "video")
    if (int(output.get("nb_frames") or 0) != total or abs(float(output.get("duration") or 0) - length) > 1 / fps
            or abs(float(output.get("start_time") or 0)) > 1 / fps):
        raise RuntimeError("The copied and encoded picture groups did not join at the expected frames.")
    # Decode the joins, rather than rereading the entire encoded VOD. A failed seam goes through the regular path.
    step("Checking playback around the cut points")
    for i, at in enumerate(joins):
        check()
        engine.run([engine.ffmpeg(), "-v", "error", "-xerror", "-ss", f"{max(0, at - 0.1):.6f}", "-threads", "2",
                    "-i", final, "-t", "0.3", "-map", "0:v:0", "-an", "-f", "null", "-"], timeout=60, check=check)
        progress(0.97 + 0.03 * (i + 1) / len(joins))
    return encoded / fps, (total - encoded) / fps
