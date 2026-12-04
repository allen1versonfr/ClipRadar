"""
A made-up stream VOD for testing Suggest segments (5.22.0): the activities a streamer goes through, each drawn the way it
looks on a real stream, with the variety inside it that must NOT split it.

  - chatting:  the streamer's room filling the screen, the streamer moving about
  - react:     a browser with a video playing in it (cuts every 20 s), the facecam in a corner
  - browse:    the browser's home page, thumbnails, while the next video is picked
  - tiktok:    the phone app: a tall video in the middle, black either side, swiped every 12 to 20 s
  - game:      a game filling the screen, a minimap and a bar at the bottom, the facecam
  - lobby:     the game's menus between matches, dark with cards

  make(path, [("chatting", 240), ("react", 480, "a"), ...], width=320, height=180) -> path

Each activity is rendered by FFmpeg from its test sources, so it takes seconds, and the result is one video with a
keyframe every 2 s, like a Twitch VOD. The noise is seeded, so a stream comes out the same every time.

  python tests/fake_stream.py out.mp4      (the 40-minute stream the README's walkthrough uses)
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

FPS = 10

# (kind, seconds, variant): the 40-minute stream: the streamer chats, reacts to two videos, scrolls TikTok, plays a game
STREAM = [("chatting", 240), ("react", 480, "a"), ("browse", 40), ("react", 420, "b"), ("tiktok", 480),
         ("game", 330), ("lobby", 90), ("game", 320)]
# the next day: other videos, other TikToks, another match, in another order
STREAM_2 = [("game", 420, "b"), ("lobby", 60), ("game", 300, "b"), ("chatting", 300, "b"), ("tiktok", 360, "b"),
           ("react", 420, "c")]


def _cam(w: int, h: int) -> str:
    """The facecam: a person-coloured box moving a little on a brown wall (a lavfi source)."""
    return (f"color=c=0x5a4032:s={w}x{h}:r={FPS},"
            f"drawbox=x='{w}*0.3+{w}*0.08*sin(t*0.9)':y='{h}*0.25+{h}*0.05*sin(t*1.3)':w={w}*0.4:h={h}*0.6:c=0xe0ac90:t=fill,"
            f"noise=alls=10:allf=t:all_seed=1")


def _graph(kind: str, dur: float, variant: str, W: int, H: int) -> tuple:
    """(inputs, filter_complex) drawing one activity: inputs are lavfi sources, the graph ends in [v]."""
    src = []

    def add(s: str) -> str:
        src.append(s)
        return f"[{len(src) - 1}:v]"
    cw, ch = W // 4 // 2 * 2, H // 4 // 2 * 2
    if kind == "chatting":
        bg = add(f"color=c=0x6b4f3a:s={W}x{H}:r={FPS}")
        g = (f"{bg}drawbox=x=0:y={H * 2 // 3}:w={W}:h={H // 3}:c=0x3b5f8a:t=fill,"
             f"drawbox=x={W // 12}:y={H // 8}:w={W // 5}:h={H // 3}:c=0xd9c7a1:t=fill,"
             f"drawbox=x='{W}*{0.55 if variant else 0.4}+{W}*0.06*sin(t*0.7)':y='{H}*0.2+{H}*0.03*sin(t*1.1)':w={W}*0.25:h={H}*0.7:c=0xe0ac90:t=fill,"
             f"noise=alls=12:allf=t:all_seed=2[v]")
    elif kind in ("react", "browse"):
        bg = add(f"color=c=0xf1f1f1:s={W}x{H}:r={FPS}")
        cam = add(_cam(cw, ch))
        g = f"{bg}drawbox=x=0:y=0:w={W}:h={H // 12}:c=0x303030:t=fill[b0];"
        if kind == "react":
            vw, vh = W * 62 // 100 // 2 * 2, H * 62 // 100 // 2 * 2
            if variant == "a":
                vid = add(f"testsrc2=s={vw}x{vh}:r={FPS}")
            elif variant == "c":
                vid = add(f"mandelbrot=s={vw}x{vh}:r={FPS}:start_scale=2:end_scale=0.02")
            else:
                vid = add(f"life=s={vw // 2}x{vh // 2}:r={FPS}:ratio=0.2:mold=8:life_color=0x30c060:death_color=0x802020:seed=7")
            g += (f"{vid}scale={vw}:{vh},hue=h='floor(t/20)*67':s='1+0.5*mod(floor(t/20),2)'[vid];"
                  f"[b0][vid]overlay=x={W // 20}:y={H // 8}[b1];"
                  + "".join(f"[b{i + 1}]drawbox=x={W * 72 // 100}:y={H // 8 + i * H // 6}:w={W // 5}:h={H // 8}:c=0xb0b0b0:t=fill[b{i + 2}];" for i in range(3))
                  + f"[b4]{cam}overlay=x={W - cw - 4}:y={H - ch - 4},noise=alls=4:allf=t:all_seed=3[v]")
        else:
            boxes = "".join(f"drawbox=x={W // 20 + (i % 4) * W // 4}:y={H // 6 + (i // 4) * H // 4}:w={W // 5}:h={H // 6}"
                            f":c=0x{(0x3050a0 + i * 0x203010) & 0xffffff:06x}:t=fill," for i in range(12))
            g += (f"[b0]{boxes}drawbox=x='{W}*0.5+{W}*0.3*sin(t*0.6)':y='{H}*0.5+{H}*0.3*cos(t*0.5)':w=6:h=6:c=black:t=fill[b1];"
                  f"[b1]{cam}overlay=x={W - cw - 4}:y={H - ch - 4},noise=alls=4:allf=t:all_seed=4[v]")
    elif kind == "tiktok":
        bg = add(f"color=c=black:s={W}x{H}:r={FPS}")
        tw = H * 9 // 16 // 2 * 2
        # the colours given: FFmpeg's gradients picks them at random each run whatever the seed, and a TikTok unlike
        # the day before's now and then didn't take the name you gave it (test_segscan failed 1 run in 3 or so)
        c0, c1 = ("0x40c0a0", "0xd8a030") if variant else ("0xe0407a", "0x3a8fd8")
        clip = add(f"gradients=s={tw}x{H}:r={FPS}:c0={c0}:c1={c1}:speed=0.02:seed={9 if variant else 3}")
        cam = add(_cam(cw, ch))
        # swiped to a new video every 12 to 20 s: a different picture (hue) and a different speed of motion
        g = (f"{clip}hue=h='floor(t/16)*83':s='0.6+0.8*mod(floor(t/16),2)',noise=alls=20:allf=t:all_seed=5[c];"
             f"{bg}[c]overlay=x={(W - tw) // 2}:y=0[b1];[b1]{cam}overlay=x={W - cw - 4}:y={H - ch - 4}[v]")
    elif kind == "game":
        # a shooter: sky over the map, the ground and walls moving as the player turns, a minimap and a health bar
        sky = add(f"gradients=s={W}x{H * 2 // 5}:r={FPS}:c0=0x8ec5f0:c1=0xd8e8f8:speed=0.01:seed={17 if variant else 5}")
        ground = add(f"life=s={W // 4}x{(H - H * 2 // 5) // 4}:r={FPS}:ratio={0.5 if variant else 0.35}:mold=4:life_color=0xc8a070"
                     f":death_color=0x7a6a50:seed={23 if variant else 11}")
        cam = add(_cam(cw, ch))
        g = (f"{ground}scale={W}:{H - H * 2 // 5},hue=h='15*sin(t/20)'[gr];{sky}[gr]vstack,"
             f"drawbox=x={W // 2 - 2}:y={H // 2 - 2}:w=4:h=4:c=white:t=fill,"
             f"drawbox=x=4:y=4:w={W // 6}:h={W // 6}:c=0x202020@0.8:t=fill,"
             f"drawbox=x={W // 3}:y={H - H // 10}:w={W // 3}:h={H // 14}:c=0x101010@0.8:t=fill,"
             f"drawbox=x={W // 3 + 4}:y={H - H // 10 + 2}:w={W // 5}:h={H // 28}:c=0x40e060:t=fill[g];"
             f"[g]{cam}overlay=x={W - cw - 4}:y={H - ch - 4}[v]")
    elif kind == "lobby":
        bg = add(f"color=c=0x0f1923:s={W}x{H}:r={FPS}")
        cards = "".join(f"drawbox=x={W // 12 + i * W // 6}:y={H // 4}:w={W // 8}:h={H // 2}:c=0x{0x8a3040 + i * 0x101820:06x}:t=fill,"
                        for i in range(5))
        g = f"{bg}{cards}drawbox=x='{W}*0.1+{W}*0.7*(0.5+0.5*sin(t*0.4))':y={H * 4 // 5}:w={W // 8}:h=4:c=white:t=fill,noise=alls=3:allf=t:all_seed=6[v]"
    else:
        raise ValueError(kind)
    inputs = []
    for s in src:
        inputs += ["-f", "lavfi", "-t", f"{dur:.2f}", "-i", s]
    return inputs, g


def make(path: str, plan: list = STREAM, width: int = 320, height: int = 180, ffmpeg: str = "ffmpeg") -> str:
    """The stream as one video at path: each (kind, seconds[, variant]) in turn, silent sound, a keyframe every 2 s."""
    tmp = tempfile.mkdtemp(prefix="fakestream_")
    try:
        parts = []
        for i, row in enumerate(plan):
            kind, dur, variant = row[0], float(row[1]), (row[2] if len(row) > 2 else "")
            inputs, graph = _graph(kind, dur, variant, width, height)
            out = os.path.join(tmp, f"{i:02d}.mp4")
            subprocess.run([ffmpeg, "-v", "error", "-y", *inputs, "-f", "lavfi", "-t", f"{dur:.2f}", "-i", "anullsrc=r=16000:cl=mono",
                            "-filter_complex", graph, "-map", "[v]", "-map", f"{len(inputs) // 6}:a", "-t", f"{dur:.2f}",
                            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", str(FPS * 2),
                            "-keyint_min", str(FPS * 2), "-sc_threshold", "0", "-c:a", "aac", "-b:a", "32k", out], check=True)
            parts.append(out)
        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w", encoding="utf-8") as f:
            f.writelines(f"file '{p}'\n" for p in parts)
        subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", path], check=True)
        return path
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def edges(plan: list = STREAM) -> list:
    """Where each activity starts, in seconds: [0, 240, 720, ...]."""
    out, t = [], 0.0
    for row in plan:
        out.append(t)
        t += float(row[1])
    return out


if __name__ == "__main__":
    print(make(sys.argv[1] if len(sys.argv) > 1 else "fake_stream.mp4"))
