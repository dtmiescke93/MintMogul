"""Free alternatives to Flashloop: voice, sound, music, stock footage and AI video clips, each a chain of free services.

Every chain tries the best free option first and falls through to the next when one has no key, is out of its
daily quota, or fails; the last link is always local (no network), so a video never fails for lack of a service.

  voice   cloudflare (MeloTTS / Deepgram Aura, 10k free neurons a day) > pollinations (openai-audio, no key)
          > kokoro (Kokoro-82M, Apache-2.0 open weights, local CPU, best free voice) > piper (local, MIT)
          > espeak-ng (local, always installed)
  images  see forge.chain: vercel credit > cloudflare FLUX > together > pollinations > drawn fallback
  stock   pexels (free key) > pixabay (free key) > openverse (no key, CC licences) > nasa (public domain, no key)
  sounds  freesound (free key, CC0 only) > openverse audio (CC0/CC-BY) > local synth
  video   pexels / pixabay stock clips (free) > pollinations video (only with your free key, if its tier allows)
  free GPU gpu_kaggle (Kaggle's free weekly GPU: FLUX.1-schnell pictures, Wan2.1 clips, real-product composites)
  premium flashloop (connected in your Claude app; needs credits bought from real revenue: docs/flashloop.md)

Rules: family-safe, never real named people, brands or copyrighted characters; every stock item keeps its
licence and credit line so descriptions can attribute it.
"""
import json
import os
import re
import shutil
import subprocess
import time
import urllib.parse
from pathlib import Path

from .media import setting, _get

DATA = Path(os.environ.get("MIDAS_DATA", Path(__file__).resolve().parents[2] / "data"))
QUOTA_FILE = DATA / "freemedia_quota.json"

# name: (kind, needs key, daily soft cap, quality 1-5, what it is)
SERVICES = {
    "cloudflare_tts": ("voice", "CLOUDFLARE_API_TOKEN", 300, 4, "Cloudflare Workers AI MeloTTS / Deepgram Aura voices"),
    "pollinations_tts": ("voice", None, 200, 4, "Pollinations openai-audio voices (no key)"),
    "kokoro": ("voice", None, 10 ** 6, 4, "Kokoro-82M local TTS (Apache-2.0; same engine as the Kokoro TTS MCP servers)"),
    "piper": ("voice", None, 10 ** 6, 3, "Piper open-source local TTS"),
    "espeak": ("voice", None, 10 ** 6, 1, "espeak-ng local TTS"),
    "pexels": ("stock", "PEXELS_API_KEY", 180, 5, "Pexels free photos and videos"),
    "pixabay": ("stock", "PIXABAY_API_KEY", 900, 4, "Pixabay free photos, videos, illustrations"),
    "openverse": ("stock", None, 200, 3, "Openverse CC-licensed images and audio (no key)"),
    "nasa": ("stock", None, 500, 3, "NASA image and video library (public domain, no key)"),
    "freesound": ("sound", "FREESOUND_API_KEY", 500, 5, "Freesound CC0 sound effects and loops"),
    "openverse_audio": ("sound", None, 200, 3, "Openverse CC0/CC-BY audio (no key)"),
    "pollinations_video": ("video", "POLLINATIONS_TOKEN", 5, 3, "Pollinations video (your free key; tier decides)"),
}
SAFE_LICENSES = {"cc0", "pdm", "by", "pexels", "pixabay", "public domain"}
BLOCK = re.compile(r"\b(disney|marvel|pixar|nintendo|pokemon|barbie|lego|nike|coca|trump|biden|taylor swift|elon)\b", re.I)


# ------------------------------------------------------------------------------------------------ quota
def _quota():
    try:
        q = json.loads(QUOTA_FILE.read_text())
    except Exception:
        q = {}
    if q.get("day") != time.strftime("%Y-%m-%d"):
        q = {"day": time.strftime("%Y-%m-%d"), "used": {}}
    return q


def _use(name):
    q = _quota()
    q["used"][name] = q["used"].get(name, 0) + 1
    QUOTA_FILE.parent.mkdir(parents=True, exist_ok=True)
    QUOTA_FILE.write_text(json.dumps(q))


def available(name):
    kind, key, cap, _, _ = SERVICES[name]
    if key and not setting(key):
        return False
    if name == "cloudflare_tts" and not setting("CLOUDFLARE_ACCOUNT_ID"):
        return False
    if name == "piper" and not (shutil.which("piper") and setting("PIPER_VOICE")):
        return False
    if name == "kokoro":
        try:
            import importlib.util
            if not importlib.util.find_spec("kokoro"):
                return False
        except Exception:
            return False
    if name == "espeak" and not (shutil.which("espeak-ng") or shutil.which("espeak")):
        return False
    return _quota()["used"].get(name, 0) < cap


def chain(kind):
    names = [n for n, s in SERVICES.items() if s[0] == kind and available(n)]
    return sorted(names, key=lambda n: -SERVICES[n][3])


def status():
    return [{"service": n, "kind": s[0], "ready": available(n), "key": s[1] or "none needed",
             "used_today": _quota()["used"].get(n, 0), "cap": s[2], "what": s[4]} for n, s in SERVICES.items()]


def _clean(text):
    if BLOCK.search(text or ""):
        raise ValueError("brand, character or real person named")
    return re.sub(r"\s+", " ", text or "").strip()


# ------------------------------------------------------------------------------------------------ voice
def _cloudflare_tts(text, voice):
    acct, tok = setting("CLOUDFLARE_ACCOUNT_ID"), setting("CLOUDFLARE_API_TOKEN")
    model = setting("CF_TTS_MODEL", "@cf/myshell-ai/melotts")
    url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{model}"
    body = {"prompt": text, "lang": "en"} if "melotts" in model else {"text": text, "speaker": voice or "asteria"}
    data, ct = _get(url, {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}, 120, json.dumps(body).encode())
    if "json" in ct:
        r = json.loads(data)
        audio = (r.get("result") or {}).get("audio")
        if not audio:
            raise RuntimeError(f"cloudflare tts: {str(r.get('errors') or r)[:160]}")
        import base64
        return base64.b64decode(audio), "mp3"
    return data, "mp3"


def _pollinations_tts(text, voice):
    q = {"model": "openai-audio", "voice": voice or "nova"}
    tok = setting("POLLINATIONS_TOKEN")
    url = f"https://text.pollinations.ai/{urllib.parse.quote('Say exactly this, nothing else: ' + text)}?{urllib.parse.urlencode(q)}"
    data, ct = _get(url, {"Authorization": f"Bearer {tok}"} if tok else None, 120)
    if "audio" not in ct and len(data) < 2000:
        raise RuntimeError(f"pollinations tts: {data[:120]!r}")
    return data, "mp3"


def _local_tts(name, text, out_wav):
    if name == "kokoro":
        import numpy as np
        import soundfile as sf
        from kokoro import KPipeline
        pipe = KPipeline(lang_code="a")
        audio = [a for _, _, a in pipe(text, voice=setting("KOKORO_VOICE", "af_heart"))]
        sf.write(str(out_wav), np.concatenate(audio), 24000)
        return
    if name == "piper":
        subprocess.run(["piper", "--model", setting("PIPER_VOICE"), "--output_file", str(out_wav)],  # noqa: S603
                       input=text.encode(), check=True, timeout=300, capture_output=True)
    else:
        exe = shutil.which("espeak-ng") or shutil.which("espeak")
        subprocess.run([exe, "-s", "150", "-w", str(out_wav), text], check=True, timeout=300, capture_output=True)  # noqa: S603


def speak(text, out_path, voice=None):
    """Narration for a video. Writes out_path (.wav or .mp3 as the service gives) and returns (path, service) or (None, None)."""
    text = _clean(text)[:3500]
    out = Path(out_path)
    for name in chain("voice"):
        try:
            if name in ("kokoro", "piper", "espeak"):
                p = out.with_suffix(".wav")
                _local_tts(name, text, p)
            else:
                raw, ext = (_cloudflare_tts if name == "cloudflare_tts" else _pollinations_tts)(text, voice)
                p = out.with_suffix("." + ext)
                p.write_bytes(raw)
            if p.exists() and p.stat().st_size > 1000:
                _use(name)
                return str(p), name
        except Exception:
            continue
    return None, None


# ------------------------------------------------------------------------------------------------ stock
def _json(url, headers=None):
    return json.loads(_get(url, headers, 60)[0])


def _pexels(q, kind):
    h = {"Authorization": setting("PEXELS_API_KEY")}
    if kind == "video":
        r = _json(f"https://api.pexels.com/videos/search?{urllib.parse.urlencode({'query': q, 'per_page': 8})}", h)
        out = []
        for v in r.get("videos", []):
            f = sorted((x for x in v.get("video_files", []) if x.get("link")), key=lambda x: abs((x.get("height") or 0) - 1080))
            if f:
                out.append({"url": f[0]["link"], "credit": f"Video by {v.get('user', {}).get('name', 'Pexels creator')} on Pexels",
                            "license": "pexels", "page": v.get("url")})
        return out
    r = _json(f"https://api.pexels.com/v1/search?{urllib.parse.urlencode({'query': q, 'per_page': 8})}", h)
    return [{"url": p["src"]["large2x"], "credit": f"Photo by {p.get('photographer', 'Pexels creator')} on Pexels",
             "license": "pexels", "page": p.get("url")} for p in r.get("photos", [])]


def _pixabay(q, kind):
    k = setting("PIXABAY_API_KEY")
    base = "https://pixabay.com/api/videos/" if kind == "video" else "https://pixabay.com/api/"
    r = _json(f"{base}?{urllib.parse.urlencode({'key': k, 'q': q[:100], 'safesearch': 'true', 'per_page': 8})}")
    out = []
    for h in r.get("hits", []):
        url = (h.get("videos", {}).get("large", {}) or h.get("videos", {}).get("medium", {})).get("url") if kind == "video" \
            else h.get("largeImageURL")
        if url:
            out.append({"url": url, "credit": f"by {h.get('user', 'Pixabay creator')} on Pixabay", "license": "pixabay",
                        "page": h.get("pageURL")})
    return out


def _openverse(q, kind):
    path = "audio" if kind == "sound" else "images"
    r = _json(f"https://api.openverse.org/v1/{path}/?{urllib.parse.urlencode({'q': q, 'license': 'cc0,pdm,by', 'mature': 'false', 'page_size': 8})}")
    return [{"url": x["url"], "credit": x.get("attribution") or f"{x.get('title')} by {x.get('creator')} ({x.get('license')})",
             "license": x.get("license", ""), "page": x.get("foreign_landing_url")} for x in r.get("results", []) if x.get("url")]


def _nasa(q, kind):
    r = _json(f"https://images-api.nasa.gov/search?{urllib.parse.urlencode({'q': q, 'media_type': 'video' if kind == 'video' else 'image'})}")
    out = []
    for it in r.get("collection", {}).get("items", [])[:8]:
        links = [l["href"] for l in it.get("links", []) if l.get("href")]
        if links and kind != "video":
            out.append({"url": links[0], "credit": "Courtesy NASA (public domain)", "license": "public domain",
                        "page": f"https://images.nasa.gov/details/{it.get('data', [{}])[0].get('nasa_id', '')}"})
    return out


def _freesound(q, kind):
    r = _json(f"https://freesound.org/apiv2/search/text/?{urllib.parse.urlencode({'query': q, 'filter': 'license:\"Creative Commons 0\"', 'fields': 'name,username,previews,url', 'token': setting('FREESOUND_API_KEY')})}")
    return [{"url": x["previews"]["preview-hq-mp3"], "credit": f"{x['name']} by {x['username']} (CC0, Freesound)", "license": "cc0",
             "page": x.get("url")} for x in r.get("results", [])[:8] if x.get("previews")]


FINDERS = {"pexels": _pexels, "pixabay": _pixabay, "openverse": _openverse, "nasa": _nasa,
           "freesound": _freesound, "openverse_audio": lambda q, k: _openverse(q, "sound")}


def find(query, kind="photo"):
    """Search free libraries. kind: photo | video | sound. Returns items with url, credit, licence and source page."""
    query = _clean(query)
    group = "sound" if kind == "sound" else "stock"
    for name in chain(group):
        if kind == "video" and name in ("openverse", "nasa"):
            continue
        try:
            items = [dict(i, service=name) for i in FINDERS[name](query, kind)
                     if str(i.get("license", "")).lower().strip() in SAFE_LICENSES]
            _use(name)
            if items:
                return items
        except Exception:
            continue
    return []


def fetch(query, out_path, kind="photo", pick=0):
    """Download one free item; writes <out>.credit.txt beside it. Returns the item (with 'file') or None."""
    items = find(query, kind)
    if not items:
        return None
    it = items[min(pick, len(items) - 1)]
    raw = _get(it["url"], timeout=180)[0]
    p = Path(out_path)
    p.write_bytes(raw)
    p.with_suffix(p.suffix + ".credit.txt").write_text(f"{it['credit']}\n{it.get('page') or ''}\n")
    return dict(it, file=str(p))


def ai_clip(prompt, out_path, seconds=5):
    """A short AI video clip, free only through your own Pollinations key (if its tier includes video). Else None."""
    if not available("pollinations_video"):
        return None
    prompt = _clean(prompt) + ". Family-safe, no real people, no logos."
    q = {"model": setting("POLLINATIONS_VIDEO_MODEL", "seedance"), "duration": seconds, "aspectRatio": "9:16"}
    try:
        data, ct = _get(f"https://gen.pollinations.ai/image/{urllib.parse.quote(prompt)}?{urllib.parse.urlencode(q)}",
                        {"Authorization": f"Bearer {setting('POLLINATIONS_TOKEN')}"}, 600)
        if "video" in ct and len(data) > 20000:
            Path(out_path).write_bytes(data)
            _use("pollinations_video")
            return str(out_path)
    except Exception:
        pass
    return None


def mix_voice(ff, video, voice, out, music_gain=0.25):
    """Lay narration over a finished video, ducking its music under the voice."""
    subprocess.run([ff, "-y", "-loglevel", "error", "-i", str(video), "-i", str(voice), "-filter_complex",  # noqa: S603
                    f"[0:a]volume={music_gain}[m];[m][1:a]amix=inputs=2:duration=first:dropout_transition=2[a]",
                    "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-movflags", "+faststart", str(out)],
                   check=True, timeout=600)
    return str(out)
