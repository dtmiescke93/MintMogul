"""Open Higgsfield AI integration (github.com/Anil-matcha/Open-Higgsfield-AI).

Open Higgsfield is an open-source studio whose generation runs on the Muapi.ai API.
MIDAS calls the same API directly, so anything you can make in Open Higgsfield the
engine can make on its own:
  - line_art(): black-and-white coloring pages for themes it can't draw procedurally (dinosaurs, unicorns...)
  - animate():  short image-to-video clips (e.g. the book cover coming to life) for ad videos

API (as used by Open Higgsfield's packages/studio/src/muapi.js):
  POST https://api.muapi.ai/api/v1/{endpoint}         header x-api-key  -> {request_id}
  GET  https://api.muapi.ai/api/v1/predictions/{id}/result               -> outputs[0] | url | output.url
  POST https://api.muapi.ai/api/v1/upload_file  (multipart)              -> url
Model endpoints are settings so you can switch to any model you like in Open Higgsfield's model list.
Generation is pay-per-use: in bootstrap mode every call is paid from the ad wallet, never before sales.
"""
import json
import ssl
import time
import urllib.request
import uuid
from pathlib import Path

from .. import config

BASE = "https://api.muapi.ai/api/v1"
_ctx = ssl.create_default_context()
DEFAULTS = {"MUAPI_IMAGE_ENDPOINT": "flux-schnell-image", "MUAPI_VIDEO_ENDPOINT": "seedance-lite-i2v",
            "MUAPI_COST_IMAGE": "0.01", "MUAPI_COST_VIDEO": "0.20"}   # cost per call (USD, estimates you can edit)


def setting(k):
    return config.secret(k) or DEFAULTS.get(k)


def available():
    return bool(config.secret("MUAPI_API_KEY"))


def _req(method, url, body=None, headers=None, timeout=60):
    h = {"x-api-key": config.secret("MUAPI_API_KEY") or ""}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    with urllib.request.urlopen(req, timeout=timeout, context=_ctx) as r:
        return json.loads(r.read().decode() or "{}")


def upload(path):
    boundary = uuid.uuid4().hex
    data = Path(path).read_bytes()
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{Path(path).name}\"\r\n"
            f"Content-Type: application/octet-stream\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(f"{BASE}/upload_file", data=body, method="POST",
                                 headers={"x-api-key": config.secret("MUAPI_API_KEY") or "",
                                          "Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=120, context=_ctx) as r:
        d = json.loads(r.read().decode() or "{}")
    return d.get("url") or d.get("file_url") or (d.get("data") or {}).get("url")


def run(endpoint, payload, max_wait=600, interval=3):
    sub = _req("POST", f"{BASE}/{endpoint}", payload)
    rid = sub.get("request_id") or sub.get("id")
    if not rid:
        return _out(sub)
    t0 = time.time()
    while time.time() - t0 < max_wait:
        time.sleep(interval)
        r = _req("GET", f"{BASE}/predictions/{rid}/result")
        st = str(r.get("status", "")).lower()
        if st in ("failed", "error"):
            raise RuntimeError(f"Muapi generation failed: {r.get('error') or r}")
        url = _out(r)
        if url and st in ("completed", "succeeded", "success", ""):
            return url
    raise TimeoutError("Muapi generation timed out")


def _out(r):
    outs = r.get("outputs")
    if isinstance(outs, list) and outs:
        return outs[0] if isinstance(outs[0], str) else outs[0].get("url")
    return r.get("url") or (r.get("output") or {}).get("url")


def download(url, path):
    req = urllib.request.Request(url, headers={"User-Agent": "MIDAS"})
    with urllib.request.urlopen(req, timeout=180, context=_ctx) as r:
        Path(path).write_bytes(r.read())
    return path


def line_art(subject, out_path, width=1024, height=1344):
    prompt = (f"children's coloring book page, {subject}, cute simple cartoon, thick clean black outlines, "
              "pure white background, no shading, no gray, no text, no color, large shapes, original character")
    url = run(setting("MUAPI_IMAGE_ENDPOINT"), {"prompt": prompt, "width": width, "height": height, "num_images": 1}, max_wait=180)
    return download(url, out_path)


def animate(image_path, prompt, out_path, duration=5):
    img_url = upload(image_path)
    url = run(setting("MUAPI_VIDEO_ENDPOINT"), {"prompt": prompt, "image_url": img_url, "duration": duration,
                                                "resolution": "480p", "camera_fixed": False}, max_wait=900)
    return download(url, out_path)


def cost(kind):
    try:
        return float(setting("MUAPI_COST_VIDEO" if kind == "video" else "MUAPI_COST_IMAGE"))
    except (TypeError, ValueError):
        return 0.0
