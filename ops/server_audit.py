"""Read-only audit run INSIDE the live server (fly ssh console). Prints names and results only, never a value.

    python3 ops/server_audit.py
"""
import json
import os
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path("/app")
sys.path[:0] = [str(ROOT), str(ROOT / "midas")]


def section(t):
    print(f"\n== {t}", flush=True)


def _limited(fn, seconds=25):
    """Run fn in a helper thread; give up after `seconds` so one slow service can't hang the audit."""
    import threading
    box = {}
    t = threading.Thread(target=lambda: box.setdefault("r", fn()), daemon=True)
    t.start()
    t.join(seconds)
    if t.is_alive():
        raise TimeoutError(f"no answer in {seconds}s")
    return box.get("r")


def safe(name, fn):
    try:
        r = _limited(fn)
        print(f"{name}: {r}", flush=True)
        return r
    except Exception as e:
        print(f"{name}: ERROR {type(e).__name__}: {str(e)[:200]}", flush=True)
        traceback.print_exc(limit=2)


section("Keys present on the server (names only)")
KEYS = ["GEMINI_API_KEY", "OPENROUTER_API_KEY", "CEREBRAS_API_KEY", "MISTRAL_API_KEY", "SAMBANOVA_API_KEY", "GROQ_API_KEY",
        "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "NVIDIA_API_KEY", "OLLAMA_API_KEY", "KAGGLE_USERNAME",
        "KAGGLE_API_TOKEN", "GUMROAD_TOKEN", "PRINTIFY_TOKEN", "COMPOSIO_API_KEY", "COMPOSIO_CONNECT_KEY",
        "EBAY_CAMPAIGN_ID", "MINTMOGUL_OWNER_TOKEN", "MINTMOGUL_PAY_TO_EVM", "BUSINESS_ADDRESS", "PEXELS_API_KEY",
        "PIXABAY_API_KEY", "TAVILY_API_KEY", "SMTP_HOST", "FROM_EMAIL", "SITE_URL", "MINTMOGUL_PUBLIC_URL"]
print("set:", ", ".join(k for k in KEYS if os.environ.get(k)))
print("missing:", ", ".join(k for k in KEYS if not os.environ.get(k)))

section("AI brain (one tiny real call per working provider)")
from hq import freebrain  # noqa: E402
prov = safe("configured providers", lambda: freebrain.configured())
for p in prov or []:
    def one(p=p):
        t = time.time()
        r = freebrain.chat([{"role": "user", "content": "Reply with the single word: ok"}], task="fast", max_tokens=300,
                           providers=[p])
        txt, model = r if isinstance(r, tuple) else (r, "")
        return f"answered in {time.time() - t:.1f}s by {model}: {(txt or 'NO ANSWER').strip()[:20]!r}"
    safe(f"  {p}", one)

    def first_error(p=p):
        import itertools
        import urllib.error
        out = []
        for pp, m in itertools.islice(freebrain._candidates("fast", [p], False), 2):
            try:
                txt, fin = freebrain._one(pp, m, [{"role": "user", "content": "Say ok"}], 0.2, 300, False)
                out.append(f"{m}: ok ({fin}) {str(txt)[:15]!r}")
            except urllib.error.HTTPError as e:
                out.append(f"{m}: HTTP {e.code} {e.read()[:160]!r}")
            except Exception as e:
                out.append(f"{m}: {type(e).__name__} {str(e)[:160]}")
        return out
    safe(f"    direct test {p}", first_error)

st = freebrain._load()
safe("rested providers (seconds left, fails)", lambda: {p: (round(h.get("until", 0) - time.time()), h.get("fails"))
                                                        for p, h in st.get("health", {}).items() if h.get("until", 0) > time.time()})
safe("usage today", lambda: st.get("usage"))
safe("models with 5+ fails and no success", lambda: {p: [m for m, d in ms.items() if d.get("fail", 0) >= 5 and not d.get("ok")]
                                                     for p, ms in st.get("model_stats", {}).items()})
for p in ("gemini", "sambanova", "mistral", "groq", "cloudflare"):
    def raw(p=p):
        import urllib.error
        out = []
        for m in (freebrain.DEFAULTS[p].get("fast") or freebrain.DEFAULTS[p]["smart"])[:1] + freebrain.DEFAULTS[p]["smart"][:1]:
            try:
                txt, fin = freebrain._one(p, m, [{"role": "user", "content": "Say ok"}], 0.2, 300, False)
                out.append(f"{m}: ok {str(txt)[:12]!r}")
            except urllib.error.HTTPError as e:
                out.append(f"{m}: HTTP {e.code} {e.read()[:200]!r}")
            except Exception as e:
                out.append(f"{m}: {type(e).__name__} {str(e)[:160]}")
        return out
    if freebrain._key(p):
        safe(f"  raw call {p} (ignores rest)", raw)

section("MIDAS")
from midas import db as D  # noqa: E402
db = D.get_db()
for t in ("products", "builds", "opportunities", "ledger", "subscribers", "creatives", "events"):
    safe(f"rows in {t}", lambda t=t: db.one(f"SELECT COUNT(*) c FROM {t}")["c"])
safe("mode", lambda: __import__("midas.config", fromlist=["x"]).get(db, "mode"))
safe("last errors (24h)", lambda: [dict(r) for r in db.q(
    "SELECT ts, module, message FROM events WHERE level IN ('error','warn') AND ts > ? ORDER BY id DESC LIMIT 15",
    (time.time() - 86400,))])
from midas.studio import freemedia, gpu_kaggle  # noqa: E402
safe("free media chains", lambda: json.dumps(freemedia.status())[:600])
safe("free GPU (Kaggle)", lambda: gpu_kaggle.status(db))
safe("kaggle login", lambda: gpu_kaggle._kaggle("kernels", "list", "--mine", "--page-size", "1"))
safe("kaggle version", lambda: __import__("subprocess").run(["kaggle", "--version"], capture_output=True, text=True).stdout.strip())
from midas import site, webkit  # noqa: E402
safe("store pages", lambda: site.urls(db))
safe("store home lint", lambda: webkit.lint(site.render(db, "/books/")[1]))
from midas import janitor  # noqa: E402
safe("disk forecast", lambda: json.dumps(janitor.forecast(db))[:500])
safe("data dir", lambda: os.environ.get("MIDAS_DATA") or os.environ.get("MINTMOGUL_DATA"))

section("Recent MIDAS warnings/errors (all time, newest first)")
safe("events", lambda: [f"{time.strftime('%H:%M', time.gmtime(r['ts']))} {r['module']}: {r['message'][:160]}" for r in db.q(
    "SELECT ts, module, message FROM events WHERE level IN ('error','warn','heal') ORDER BY id DESC LIMIT 20")])

# re-audit after deploy
# re-audit 2026-12-06T04:50:35Z
