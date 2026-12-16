"""Free GPU pictures and clips for ads, made on Kaggle's free weekly GPU (no card, no per-image fee).

    queue(db, "product_clip", prompt, product_image=cover.png)   -> job id   (real product cut out onto an AI scene,
                                                                              slow camera push; the label is untouched)
    queue(db, "product_image" | "image" | "clip", prompt)        -> job id   (FLUX.1-schnell picture / Wan2.1 b-roll)
    tick(db)       daily: collect a finished batch, then send the next one (one batch at a time)
    ready(db, key) -> path of a finished file for that key, or None

The batch runs tools/gpu-kaggle/runner.py as a private Kaggle notebook on the owner's one Kaggle account (free:
about 30 GPU hours a week). It stops at GPU_HOURS_WEEK (default 25) to stay inside the free allowance, and never
uses more than one account. Needs KAGGLE_USERNAME (your Kaggle handle, as in kaggle.com/<handle>) and the token from
kaggle.com/settings > API: KAGGLE_API_TOKEN (new single token) or KAGGLE_KEY (old kaggle.json key); either works.
Without them everything here is a no-op and the existing chains (forge / freemedia / Open Higgsfield) carry on.
"""
import base64
import json
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from .media import setting

ROOT = Path(__file__).resolve().parents[3]
RUNNER = ROOT / "tools" / "gpu-kaggle" / "runner.py"
DATA = Path(os.environ.get("MIDAS_DATA", ROOT / "data"))
STATE = DATA / "gpu_kaggle.json"
OUT = DATA / "gpu_media"
SLUG = "northvale-gpu-media"
KINDS = ("image", "product_image", "product_clip", "clip")
BATCH = 12                      # jobs per notebook run (about 1-2 GPU hours)
MAX_PRODUCT_BYTES = 1_500_000   # product photo is sent inside the notebook text


def _load():
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {"jobs": {}, "batch": None, "used": []}


def _save(s):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(s))


KAGGLE_VENV = "/opt/kaggle/bin/kaggle"    # own install (Dockerfile): its libraries can't clash with the app's


def _cli():
    return KAGGLE_VENV if os.path.exists(KAGGLE_VENV) else shutil.which("kaggle")


def configured():
    return bool(setting("KAGGLE_USERNAME") and (setting("KAGGLE_API_TOKEN") or setting("KAGGLE_KEY")) and _cli())


def _env():
    e = {**os.environ, "KAGGLE_USERNAME": setting("KAGGLE_USERNAME") or ""}
    tok, key = setting("KAGGLE_API_TOKEN"), setting("KAGGLE_KEY")
    if tok or (key and key.startswith("KGAT_")):       # new-style single token (also accepted if saved as KAGGLE_KEY)
        e["KAGGLE_API_TOKEN"] = tok or key
    elif key:
        e["KAGGLE_KEY"] = key
    return e


def _kaggle(*args, timeout=300):
    e = _env()
    e.setdefault("KAGGLE_CONFIG_DIR", str(DATA / ".kaggle"))       # writable for the app user
    Path(e["KAGGLE_CONFIG_DIR"]).mkdir(parents=True, exist_ok=True)
    r = subprocess.run([_cli(), *args], capture_output=True, text=True, timeout=timeout, env=e)
    return r.returncode, (r.stdout + r.stderr)[-2000:]


def hours_this_week(s=None):
    s = s or _load()
    week = time.time() - 7 * 86400
    return round(sum(m for t, m in s.get("used", []) if t > week) / 60, 2)


def queue(db, kind, prompt, product_image=None, key="", aspect="9:16", seconds=5, seed=1):
    """Add a job; same key + kind is queued once. -> job id"""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    s = _load()
    for jid, j in s["jobs"].items():
        if key and j.get("key") == key and j["kind"] == kind and j["status"] in ("queued", "sent", "done"):
            return jid
    job = {"kind": kind, "prompt": str(prompt)[:600], "aspect": aspect, "seconds": seconds, "seed": seed, "key": key,
           "status": "queued", "ts": time.time()}
    if kind.startswith("product_"):
        raw = Path(product_image).read_bytes() if product_image else b""
        if not raw:
            raise ValueError("product jobs need the real product photo")
        if len(raw) > MAX_PRODUCT_BYTES:
            from PIL import Image
            import io
            im = Image.open(io.BytesIO(raw)).convert("RGB")
            im.thumbnail((1400, 1400))
            b = io.BytesIO()
            im.save(b, "JPEG", quality=88)
            raw = b.getvalue()
        job["product_b64"] = base64.b64encode(raw).decode()
    jid = "g" + uuid.uuid4().hex[:10]
    s["jobs"][jid] = job
    _save(s)
    return jid


def _script(jobs):
    code = RUNNER.read_text()
    return code.replace("JOBS = []  # filled in by gpu_kaggle.py", "JOBS = " + json.dumps(jobs))


def submit(db):
    """Send queued jobs as one private GPU notebook run. -> number sent"""
    s = _load()
    if s.get("batch") or not configured():
        return 0
    budget = float(setting("GPU_HOURS_WEEK", "25"))
    if hours_this_week(s) >= budget:
        db.log("info", "gpu", f"free Kaggle GPU budget used this week ({budget} h); next batch waits")
        return 0
    todo = [(jid, j) for jid, j in s["jobs"].items() if j["status"] == "queued"][:BATCH]
    if not todo:
        return 0
    user = setting("KAGGLE_USERNAME")
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "run.py").write_text(_script([{**j, "id": jid} for jid, j in todo]))
        (Path(d) / "kernel-metadata.json").write_text(json.dumps({
            "id": f"{user}/{SLUG}", "title": SLUG, "code_file": "run.py", "language": "python", "kernel_type": "script",
            "is_private": True, "enable_gpu": True, "enable_internet": True, "dataset_sources": [], "competition_sources": [],
            "kernel_sources": []}))
        code, out = _kaggle("kernels", "push", "-p", d)
    if code != 0:
        db.log("warn", "gpu", f"Kaggle push failed: {out[-300:]}")
        _sense(db, False, note=out[-150:])
        return 0
    for jid, _ in todo:
        s["jobs"][jid]["status"] = "sent"
    s["batch"] = {"ts": time.time(), "ids": [jid for jid, _ in todo]}
    _save(s)
    db.log("info", "gpu", f"sent {len(todo)} picture/clip jobs to the free Kaggle GPU")
    return len(todo)


def collect(db):
    """Fetch a finished batch. -> number of files ready"""
    s = _load()
    b = s.get("batch")
    if not b or not configured():
        return 0
    user = setting("KAGGLE_USERNAME")
    code, out = _kaggle("kernels", "status", f"{user}/{SLUG}")
    low = out.lower()
    if "complete" not in low and "error" not in low and "cancel" not in low:
        if time.time() - b["ts"] > 12 * 3600:          # Kaggle stops a run after 12 hours: treat as failed
            low = "error"
        else:
            return 0
    ok = 0
    with tempfile.TemporaryDirectory() as d:
        if "complete" in low:
            _kaggle("kernels", "output", f"{user}/{SLUG}", "-p", d, timeout=900)
        rep = {}
        try:
            rep = json.loads((Path(d) / "report.json").read_text())
        except Exception:
            pass
        mins = float(rep.get("gpu_minutes") or (time.time() - b["ts"]) / 60)
        s.setdefault("used", []).append([time.time(), min(mins, 720)])
        OUT.mkdir(parents=True, exist_ok=True)
        for jid in b["ids"]:
            j = s["jobs"].get(jid)
            if not j:
                continue
            files = sorted(Path(d).glob(f"{jid}.*"))
            for f in files:
                shutil.move(str(f), OUT / f.name)
            if files:
                j["status"], j["files"] = "done", [f.name for f in files]
                j.pop("product_b64", None)
                ok += 1
            else:
                j["tries"] = j.get("tries", 0) + 1
                j["status"] = "queued" if j["tries"] < 2 else "failed"
    s["batch"] = None
    s["used"] = s["used"][-200:]
    _save(s)
    _sense(db, ok > 0, yield_=ok, ms=mins * 60000)
    db.log("info", "gpu", f"free GPU batch finished: {ok}/{len(b['ids'])} files ready, {mins:.0f} GPU min")
    return ok


def tick(db):
    if not RUNNER.exists():                 # the runner was removed with the studio: nothing to send (was failing nightly)
        return {"skipped": "no GPU runner in this build"}
    got = collect(db)
    return {"collected": got, "sent": submit(db), "gpu_hours_week": hours_this_week()}


def ready(db, key, kind=None, ext=None):
    """Finished file path for a key (e.g. "cover:<build_id>"), or None."""
    for j in _load()["jobs"].values():
        if j.get("key") == key and j["status"] == "done" and (kind is None or j["kind"] == kind):
            for name in j.get("files", []):
                p = OUT / name
                if p.exists() and (ext is None or p.suffix == ext):
                    return p
    return None


def status(db=None):
    s = _load()
    counts = {}
    for j in s["jobs"].values():
        counts[j["status"]] = counts.get(j["status"], 0) + 1
    return {"configured": configured(), "jobs": counts, "batch_running": bool(s.get("batch")),
            "gpu_hours_week": hours_this_week(s), "budget_hours": float(setting("GPU_HOURS_WEEK", "25"))}


def _sense(db, ok, yield_=0.0, ms=0.0, note=""):
    try:
        from .. import toolsense
        toolsense.record(db, "media", "kaggle_gpu", ok=ok, ms=ms, yield_=yield_, note=note)
    except Exception:
        pass
