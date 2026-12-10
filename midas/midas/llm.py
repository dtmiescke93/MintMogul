"""LLM router: free / open-source first, automatic failover.

Order tried:  Ollama (local, fully open source)  ->  OpenRouter free models
               ->  any OpenAI-compatible server (LM Studio, vLLM, llama.cpp, Groq...)
               ->  Gemini  ->  built-in offline brain (templates, never fails).
"""
import json
import re
import ssl
import time
import urllib.request

from . import config

DEFAULT_OPENROUTER_MODELS = [
    "meta-llama/llama-3.3-70b-instruct:free",
    "deepseek/deepseek-chat-v3-0324:free",
    "qwen/qwen-2.5-72b-instruct:free",
    "mistralai/mistral-7b-instruct:free",
]

_ctx = ssl.create_default_context()
_health = {}   # provider -> {"fails": n, "until": ts}


def _post(url, payload, headers, timeout=90):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "midas/1.0", **headers})  # Groq blocks the default
    with urllib.request.urlopen(req, timeout=timeout, context=_ctx) as r:
        return json.loads(r.read().decode())


def _openai_style(url, key, model, messages, temperature, max_tokens, extra_headers=None):
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    headers.update(extra_headers or {})
    out = _post(url, {"model": model, "messages": messages, "temperature": temperature,
                      "max_tokens": max_tokens}, headers)
    return out["choices"][0]["message"]["content"]


def _try_ollama(messages, temperature, max_tokens):
    base = config.secret("OLLAMA_URL", "http://localhost:11434")
    model = config.secret("OLLAMA_MODEL", "llama3.1")
    out = _post(f"{base.rstrip('/')}/api/chat",
                {"model": model, "messages": messages, "stream": False,
                 "options": {"temperature": temperature, "num_predict": max_tokens}}, {}, timeout=180)
    return out["message"]["content"]


def _try_openrouter(messages, temperature, max_tokens):
    key = config.secret("OPENROUTER_API_KEY")
    if not key:
        raise RuntimeError("no key")
    models = [config.secret("OPENROUTER_MODEL")] if config.secret("OPENROUTER_MODEL") else []
    last = None
    for m in models + DEFAULT_OPENROUTER_MODELS:
        try:
            return _openai_style("https://openrouter.ai/api/v1/chat/completions", key, m, messages,
                                 temperature, max_tokens,
                                 {"HTTP-Referer": "http://localhost", "X-Title": "MIDAS"})
        except Exception as e:  # try next free model
            last = e
    raise last or RuntimeError("openrouter failed")


def _try_compat(messages, temperature, max_tokens):
    url = config.secret("OPENAI_COMPAT_URL")
    if not url and config.secret("GROQ_API_KEY"):
        return _openai_style("https://api.groq.com/openai/v1/chat/completions",
                             config.secret("GROQ_API_KEY"), "llama-3.3-70b-versatile",
                             messages, temperature, max_tokens)
    if not url:
        raise RuntimeError("not configured")
    return _openai_style(url.rstrip("/") + "/chat/completions", config.secret("OPENAI_COMPAT_KEY"),
                         config.secret("OPENAI_COMPAT_MODEL", "local-model"), messages,
                         temperature, max_tokens)


def _try_gemini(messages, temperature, max_tokens):
    key = config.secret("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("no key")
    sys_txt = "\n".join(m["content"] for m in messages if m["role"] == "system")
    contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                for m in messages if m["role"] != "system"]
    body = {"contents": contents, "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens}}
    if sys_txt:
        body["systemInstruction"] = {"parts": [{"text": sys_txt}]}
    out = _post(f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent?key={key}",
                body, {})
    return out["candidates"][0]["content"]["parts"][0]["text"]


# For a live chat with the owner speed matters most: the fastest capable free providers first, two asked at once
# (the first good answer wins), and a slow model is dropped after FAST_TIMEOUT seconds instead of two minutes.
FAST_ROUTE = ["cerebras", "groq", "sambanova", "gemini", "nvidia", "mistral", "omniroute", "openrouter", "cloudflare",
              "zai", "longcat", "deepseek", "huggingface", "ollamacloud", "cohere", "ollama"]
FAST_TIMEOUT = 25
_mode = {"interactive": False}


def _try_goldloop(messages, temperature, max_tokens):
    """The shared Goldloop free brain (Gemini / Groq / Cerebras / Mistral / OpenRouter-free / Cloudflare)."""
    fb = _freebrain()
    if not fb or not fb.configured():
        raise RuntimeError("no free brain keys")
    task = "long" if sum(len(m["content"]) for m in messages) > 24000 else "smart"
    if _mode["interactive"] and task == "smart":
        txt, _ = fb.chat(messages, task="smart", temperature=temperature, max_tokens=max_tokens,
                         providers=FAST_ROUTE, private=True, race=True, timeout=FAST_TIMEOUT)
        if txt:
            return txt
    txt, _ = fb.chat(messages, task=task, temperature=temperature, max_tokens=max_tokens)
    if not txt:
        raise RuntimeError("all free tiers busy")
    return txt


def _freebrain():
    try:
        from hq import freebrain
        return freebrain
    except ImportError:
        import sys
        from pathlib import Path
        root = str(Path(__file__).resolve().parents[2])
        if root not in sys.path:
            sys.path.append(root)
        try:
            from hq import freebrain
            return freebrain
        except ImportError:
            return None


PROVIDERS = [("goldloop", _try_goldloop), ("ollama", _try_ollama), ("openrouter", _try_openrouter),
             ("openai_compat", _try_compat), ("gemini", _try_gemini)]

last_provider = {"name": "offline"}


def _observe(provider, ok, t0, note=""):
    try:
        from hq import skillmesh
        skillmesh.observe("model", f"midas:{provider}", ok, (time.time() - t0) * 1000, note=note)
    except Exception:
        pass


def chat(messages, temperature=0.7, max_tokens=1500, interactive=False):
    """Returns (text, provider_name). Never raises. interactive=True: the owner is waiting, answer as fast as possible."""
    _mode["interactive"] = interactive
    try:
        return _chat(messages, temperature, max_tokens)
    finally:
        _mode["interactive"] = False


def _chat(messages, temperature=0.7, max_tokens=1500):
    try:                                    # project-wide skills + learned brief (skipped if already added)
        _freebrain()
        from hq import skillmesh
        messages = skillmesh.enrich(messages)
    except Exception:
        pass
    ck = None
    try:                                    # tokensaver answer cache (low-temperature calls only)
        from hq import tokensaver
        if tokensaver.cacheable(messages, temperature):
            ck = tokensaver.cache_key(messages, max_tokens=max_tokens, door="midas")
            hit = tokensaver.cached(ck)
            if hit:
                return hit[0], "cache"
    except Exception:
        ck = None
    now = time.time()
    for name, fn in PROVIDERS:
        h = _health.get(name, {"fails": 0, "until": 0})
        if h["until"] > now:
            continue  # circuit open: skip for a while (self-healing backoff)
        t0 = time.time()
        try:
            txt = fn(messages, temperature, max_tokens)
            _health[name] = {"fails": 0, "until": 0}
            last_provider["name"] = name
            _observe(name, True, t0)
            if ck and txt:
                try:
                    from hq import tokensaver
                    tokensaver.remember(ck, txt, name)
                except Exception:
                    pass
            return txt, name
        except Exception as e:
            _observe(name, False, t0, str(e))
            h["fails"] += 1
            h["until"] = now + min(600, 15 * (2 ** min(h["fails"], 5)))
            _health[name] = h
    last_provider["name"] = "offline"
    return offline_brain(messages), "offline"


JOB_OF_TOPIC = {"ads": "ad", "social": "social", "email": "email", "seo": "seo_page", "store": "design",
                "art": "design", "video": "video", "agents": "growth"}


def ask(prompt, system="You are MIDAS, an elite autonomous e-commerce operator.", topic=None, job=None, **kw):
    """topic (ads, marketing, social, art, store, agents...) adds the owner's video lessons for it to the prompt.
    job (listing, ad, social, video, email, cold_email, seo_page, landing, pricing, launch, design...) adds the
    matching expert skills (Corey Haines' marketingskills, Remotion, Apple design, impeccable) - see hq.playbooks.JOBS."""
    t = topic or _guess_topic(prompt)
    lessons = _lessons(t)
    if lessons:
        system = f"{system}\n\n{lessons}"
    if True:                                            # expert playbooks for every task (all skill repos)
        try:
            _freebrain()
            from hq import playbooks
            j = job or JOB_OF_TOPIC.get(t) or playbooks.guess_job(prompt)
            _load_weights(playbooks)
            from hq import skillmesh
            pb = skillmesh.addition(prompt, j) if j else playbooks.advice(prompt[:400], chars=1800)
            if j and pb:
                _sense_skills(j, playbooks.LAST.get(j, []))
            if pb:
                system = f"{system}\n\n{pb}"
        except Exception:
            pass
    return chat([{"role": "system", "content": system}, {"role": "user", "content": prompt}], **kw)[0]


_W = {"at": 0}


def _load_weights(playbooks):
    """Learned skill weights (toolsense) into the playbook picker, refreshed hourly."""
    if time.time() - _W["at"] < 3600:
        return
    _W["at"] = time.time()
    try:
        from .db import get_db
        playbooks.WEIGHTS.update(get_db().get_setting("toolsense_skill_weights") or {})
    except Exception:
        pass


def _sense_skills(job, names):
    try:
        from . import toolsense
        from .db import get_db
        db = get_db()
        for n in names:
            toolsense.record(db, "skill", n, True, 0, 0, variant=job)
    except Exception:
        pass


def _guess_topic(text):
    t = (text or "").lower()
    for topic, words in (("ads", ("ad ", "ads", "campaign", "creative")), ("video", ("video", "remotion", "shorts")),
                         ("social", ("post", "caption", "tiktok", "reel")),
                         ("email", ("email", "newsletter")), ("seo", ("keyword", "seo", "listing")),
                         ("agents", ("agent", "workflow", "automation"))):
        if any(w in t for w in words):
            return topic
    return None


def _lessons(topic):
    if not topic or str(config.secret("GOLDLOOP_LESSONS", "on")).lower() in ("0", "off", "false"):
        return ""
    try:
        _freebrain()                                     # puts the project root on the path
        from hq import learn
        return learn.context(topic, limit=3, chars=1800)
    except Exception:
        return ""


def ask_json(prompt, system="Respond ONLY with valid JSON. No prose.", default=None, **kw):
    txt = ask(prompt, system=system, temperature=kw.pop("temperature", 0.4), **kw)
    return extract_json(txt, default)


def extract_json(txt, default=None):
    if txt is None:
        return default
    m = re.search(r"```(?:json)?\s*(.*?)```", txt, re.S)
    if m:
        txt = m.group(1)
    for opener, closer in (("{", "}"), ("[", "]")):
        s, e = txt.find(opener), txt.rfind(closer)
        if s != -1 and e > s:
            try:
                return json.loads(txt[s:e + 1])
            except Exception:
                continue
    return default


def status():
    now = time.time()
    return {"active": last_provider["name"],
            "providers": {n: ("cooldown" if _health.get(n, {}).get("until", 0) > now else "ready")
                          for n, _ in PROVIDERS}}


# ---------------------------------------------------------------------------
# Offline brain: deterministic fallback so the system never stalls when no LLM
# is reachable. It answers the structured prompts the engine uses.
# ---------------------------------------------------------------------------
def offline_brain(messages):
    user = messages[-1]["content"] if messages else ""
    low = user.lower()
    if "ad_creatives" in low:
        return json.dumps({"creatives": []})
    if "skill_code" in low:
        return json.dumps({})
    if "diagnose" in low:
        return json.dumps({"cause": "unknown (offline)", "fix": "retry with backoff", "action": "retry"})
    return ("I'm running in offline mode (no LLM reachable). Connect a free model on the Settings tab: "
            "install Ollama and run `ollama pull llama3.1`, or paste an OpenRouter key to use its free models. "
            "Meanwhile I can still run tools: try `/status`, `/products`, `/scan`, or `/pipeline`.")
