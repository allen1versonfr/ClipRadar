"""
A made-up stream whose camera is small in the bottom left, then twice the size in the top right from MOVE seconds on:
for test_framecams_video.py and test_framecams_render.py. Needs FFmpeg.
"""

from __future__ import annotations

import os
import subprocess

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
W, H, RATE, SECS, MOVE = 1280, 720, 15, 24, 11.4
img = np.load(os.path.join(HERE, "assets", "face96.npz"))["face"]
big = img.repeat(2, axis=0).repeat(2, axis=1)
rng = np.random.default_rng(4)
game = [rng.integers(30, 220, (H // 40, W // 40, 3), dtype=np.uint8).repeat(40, 0).repeat(40, 1) for _ in range(6)]


def cam(frame, x, y, w, h, f, tint, t=None):
    frame[y:y + h, x:x + w] = tint
    fy, fx = y + (h - f.shape[0]) // 2, x + (w - f.shape[1]) // 2
    if t is not None:                      # someone in front of a camera, not a photo of them (6.40.3)
        fx, fy = fx + round(6 * np.sin(1.7 * t)), fy + round(4 * np.sin(1.1 * t))
    frame[fy:fy + f.shape[0], fx:fx + f.shape[1]] = f


def stream(video):
    """Makes it at this path."""
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(RATE), "-i", "-",
                          "-f", "lavfi", "-i", "sine=f=300:r=48000", "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-g", str(RATE * 2),
                          "-pix_fmt", "yuv420p", "-c:a", "aac", video], stdin=subprocess.PIPE)
    RED, BLUE = (200, 40, 40), (40, 60, 210)
    for i in range(SECS * RATE):
        t = i / RATE
        fr = np.roll(game[int(t / 2) % 6], (i * 7) % W, axis=1).copy()
        if t < MOVE:
            cam(fr, 0, 500, 220, 220, img, RED, t)              # small, bottom left
        else:
            cam(fr, 840, 0, 440, 400, big, BLUE, t)             # twice the size, top right
        p.stdin.write(fr.tobytes())
    p.stdin.close()
    p.wait()
