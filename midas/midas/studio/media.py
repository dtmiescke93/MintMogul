"""Small shared media helpers (ffmpeg, a synthesized music loop, settings and HTTP) for the channel studio and
free media chains. No book or design code lives here."""
import math
import os
import shutil
import ssl
import struct
import subprocess
import urllib.request
import wave

from .. import config

_ctx = ssl.create_default_context()
UA = {"User-Agent": "MIDAS-Studio/1.0"}


def setting(k, default=None):
    return config.secret(k) or os.environ.get(k) or default


def _get(url, headers=None, timeout=120, data=None):
    req = urllib.request.Request(url, data=data, headers={**UA, **(headers or {})}, method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=timeout, context=_ctx) as r:
        return r.read(), r.headers.get("content-type", "")


def ffmpeg_path():
    return shutil.which("ffmpeg")


def _encoder(ff):
    try:
        out = subprocess.run([ff, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=20).stdout
        return "libx264" if "libx264" in out else "mpeg4"
    except Exception:
        return "mpeg4"



def synth_music(path, seconds, sr=22050, seed=0):
    """Upbeat, royalty-free background loop (C-G-Am-F), synthesized from scratch."""
    bpm = 112
    beat = 60 / bpm
    chords = [[261.63, 329.63, 392.0], [196.0, 246.94, 293.66], [220.0, 261.63, 329.63], [174.61, 220.0, 261.63]]
    n = int(seconds * sr)
    buf = [0.0] * n
    bar = beat * 4
    for i in range(n):
        t = i / sr
        ch = chords[int(t / bar) % 4]
        pad = sum(math.sin(2 * math.pi * f * t) for f in ch) / 3 * 0.18
        bt = t % beat
        note = ch[int(t / (beat / 2)) % 3] * 2
        pl = math.sin(2 * math.pi * note * t) * math.exp(-bt * 9) * 0.28
        kick = math.sin(2 * math.pi * (60 + 80 * math.exp(-bt * 30)) * bt) * math.exp(-bt * 12) * 0.35
        buf[i] = pad + pl + kick
    fade = int(sr * 0.6)
    for i in range(fade):
        buf[i] *= i / fade
        buf[-1 - i] *= i / fade
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, s)) * 26000)) for s in buf))
    return path

