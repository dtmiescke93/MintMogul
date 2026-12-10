"""Goldloop free-first brain: one LLM router for the whole system (MIDAS, MintMogul, the video learner).

Default routes prioritize free tiers and self-hosted models. Optional metered providers are
strictly opt-in and must never be described as free. DeepSeek API is metered; local DeepSeek
models can instead be served through the existing Ollama provider without API token charges.
  gemini      Google AI Studio free tier (Flash / Flash-Lite / Gemma). Also reads video, images, audio.
  groq        free plan (gpt-oss-120b, llama...), plus free Whisper speech-to-text
  cerebras    free tier (~1M tokens/day)
  mistral     free experiment tier
  openrouter  ONLY models priced $0 (":free"), list read live because it rotates
  cloudflare  Workers AI daily free allowance
  ollama      your own machine, if you run one
Model names change every few months, so each provider's model list is discovered at runtime from its own
/models endpoint (cached 12h) and only falls back to the defaults below.

Smart routing: task="fast" (short replies), "smart" (planning, writing), "long" (big transcripts),
"vision" (pictures/video). Each provider has a daily budget and a circuit breaker; a rate-limited provider is
skipped and the next one answers. Nothing ever raises: if every free tier is used up, the caller gets None.
Keys come from the environment (or ~/.config/goldloop/.env); they are never logged or returned.
"""
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.request
from pathlib import Path

STATE = Path(os.environ.get("GOLDLOOP_BRAIN_STATE", Path(os.environ.get("MINTMOGUL_DATA", "/tmp")) / "freebrain.json"))
_ctx = ssl.create_default_context()

# Every free LLM API we know of. name: (base URL, key env vars ("" = no key needed), daily budget, {task: fallback models})
# Live /models discovery wins over these fallbacks. No-key providers come last: free services may log prompts.
P = {
    "gemini":      ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY GOOGLE_API_KEY", 900,
                    {"smart": ["gemini-3.8-flash", "gemini-3.6-flash"], "fast": ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"],
                     "long": ["gemini-3.8-flash"], "vision": ["gemini-3.8-flash", "gemini-3.6-flash"]}),
    "groq":        ("https://api.groq.com/openai/v1", "GROQ_API_KEY", 900,
                    {"smart": ["openai/gpt-oss-120b", "llama-3.3-70b-versatile"], "fast": ["openai/gpt-oss-20b", "llama-3.1-8b-instant"]}),
    "cerebras":    ("https://api.cerebras.ai/v1", "CEREBRAS_API_KEY", 800, {"smart": ["gpt-oss-120b"], "fast": ["gpt-oss-120b"]}),
    "sambanova":   ("https://api.sambanova.ai/v1", "SAMBANOVA_API_KEY", 400,
                    {"smart": ["DeepSeek-V3.1", "Meta-Llama-3.3-70B-Instruct"], "fast": ["Meta-Llama-3.1-8B-Instruct"]}),
    "nvidia":      ("https://integrate.api.nvidia.com/v1", "NVIDIA_API_KEY", 400,
                    {"smart": ["openai/gpt-oss-120b", "deepseek-ai/deepseek-v3.1", "meta/llama-3.3-70b-instruct",
                               "thinkingmachines/inkling-2-small"],
                     "fast": ["meta/llama-3.1-8b-instruct"]}),
    "mistral":     ("https://api.mistral.ai/v1", "MISTRAL_API_KEY", 400,
                    {"smart": ["mistral-medium-latest", "mistral-small-latest"], "fast": ["mistral-small-latest"]}),
    # Optional metered DeepSeek API. Disabled unless DEEPSEEK_ENABLED=true; 5 requests/day by default.
    "deepseek":    ("https://api.deepseek.com", "DEEPSEEK_API_KEY", 5,
                    {"smart": ["deepseek-flash"], "fast": ["deepseek-flash"], "long": ["deepseek-v4-pro"]}),
    # OpenRouter ':free' models: 20/min and 50/day (1,000/day once $10 of credits was ever bought: set OPENROUTER_DAILY=950)
    "openrouter":  ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY FREE_LLM_API_KEY", int(os.environ.get("OPENROUTER_DAILY", "45")),
                    {"smart": ["openrouter/free"], "fast": ["openrouter/free"]}),   # live list of $0 models + the free router
    # OmniRoute (MIT, self-hosted): one OpenAI-compatible endpoint that itself falls back across 100+ free tiers you
    # connect in its dashboard. Used only when OMNIROUTE_URL points at your running OmniRoute (see docs/brain.md).
    "omniroute":   ("{OMNIROUTE_URL}/v1", "OMNIROUTE_API_KEY", 10 ** 6,
                    {"smart": [os.environ.get("OMNIROUTE_MODEL", "auto")], "fast": [os.environ.get("OMNIROUTE_MODEL_FAST", os.environ.get("OMNIROUTE_MODEL", "auto"))]}),
    "zai":         ("https://api.z.ai/api/paas/v4", "ZAI_API_KEY ZHIPU_API_KEY", 400, {"smart": ["glm-4.5-flash"], "fast": ["glm-4.5-flash"]}),
    "cohere":      ("https://api.cohere.ai/compatibility/v1", "COHERE_API_KEY", 30,
                    {"smart": ["command-a-03-2025"], "fast": ["command-r7b-12-2024"]}),
    "cloudflare":  ("https://api.cloudflare.com/client/v4/accounts/{CLOUDFLARE_ACCOUNT_ID}/ai/v1", "CLOUDFLARE_API_TOKEN", 300,
                    {"smart": ["@cf/openai/gpt-oss-120b", "@cf/meta/llama-3.3-70b-instruct-fp8-fast"], "fast": ["@cf/openai/gpt-oss-20b", "@cf/meta/llama-3.3-70b-instruct-fp8-fast"]}),
    "huggingface": ("https://router.huggingface.co/v1", "HF_TOKEN HUGGINGFACE_API_KEY", 100,
                    {"smart": ["openai/gpt-oss-120b", "deepseek-ai/DeepSeek-V3.1"], "fast": ["meta-llama/Llama-3.1-8B-Instruct"]}),
    "ollamacloud": ("https://ollama.com/v1", "OLLAMA_API_KEY", 200, {"smart": ["gpt-oss:120b", "deepseek-v3.1:671b"], "fast": ["gpt-oss:20b"]}),
    "longcat":     ("https://api.longcat.chat/openai/v1", "LONGCAT_API_KEY", 300, {"smart": ["LongCat-Flash-Chat"], "fast": ["LongCat-Flash-Chat"]}),
    "ollama":      ("{OLLAMA_URL}/v1", "OLLAMA_URL", 10 ** 6, {"smart": [os.environ.get("OLLAMA_MODEL", "qwen2.5:7b-instruct")]}),
    # no key at all (used last, never for private data: see PRIVATE below)
    "llm7":        ("https://api.llm7.io/v1", "", 300, {"smart": ["gpt-oss-120b", "deepseek-v3.1"], "fast": ["gpt-oss-20b"]}),
    "pollinations": ("https://text.pollinations.ai/openai", "", 200, {"smart": ["openai"], "fast": ["openai-fast"]}),
    "ovh":         ("https://oai.endpoints.kepler.ai.cloud.ovh.net/v1", "", 100, {"smart": ["gpt-oss-120b", "Meta-Llama-3_3-70B-Instruct"]}),
}
NO_KEY = {n for n, v in P.items() if not v[1]}
DEFAULTS = {n: v[3] for n, v in P.items()}
DAILY = {n: v[2] for n, v in P.items()}
_KEYED = [n for n in P if n not in NO_KEY]
# provider preference per task (best free quality first, then the most generous quotas, no-key last)
ROUTES = {
    "smart": ["gemini", "omniroute", "groq", "cerebras", "sambanova", "nvidia", "openrouter", "mistral", "zai", "huggingface", "deepseek",
              "ollamacloud", "longcat", "cloudflare", "cohere", "ollama", "llm7", "ovh", "pollinations"],
    "fast": ["groq", "omniroute", "cerebras", "sambanova", "gemini", "longcat", "zai", "cloudflare", "nvidia", "mistral", "deepseek",
             "openrouter", "ollamacloud", "huggingface", "cohere", "ollama", "llm7", "pollinations", "ovh"],
    "long": ["gemini", "omniroute", "mistral", "nvidia", "groq", "openrouter", "zai", "longcat", "huggingface", "ollamacloud", "ollama", "llm7", "deepseek"],
    "vision": ["gemini"],
}


def _env(k, d=""):
    v = os.environ.get(k)
    if v:
        return v
    f = Path.home() / ".config" / "goldloop" / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            if line.strip().startswith(k + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return d


def _base(p):
    url = P[p][0]
    for var in re.findall(r"{(\w+)}", url):
        url = url.replace("{%s}" % var, _env(var, "http://127.0.0.1:11434" if var == "OLLAMA_URL" else "").rstrip("/"))
    return url


def _skipped():
    """Providers turned off on purpose (BRAIN_SKIP, comma list). Default: ollamacloud (free tier gone, HTTP 402) and
    mistral and sambanova (they now want a card: never run up paid usage; owner turns them on).
    BRAIN_SKIP=none to use all."""
    v = _env("BRAIN_SKIP", "ollamacloud,mistral,sambanova").lower()
    return set() if v in ("none", "off", "") else {x.strip() for x in v.split(",") if x.strip()}


def _key(p):
    """The key for p, 'nokey' for keyless providers (unless switched off), '' when not set up."""
    if p in _skipped():
        return ""
    if p == "deepseek" and _env("DEEPSEEK_ENABLED", "false").lower() not in ("1", "true", "yes", "on"):
        return ""
    if p in NO_KEY:
        return "nokey" if _env("BRAIN_NO_KEY_PROVIDERS", "on").lower() not in ("0", "off", "false") else ""
    if p == "cloudflare" and not _env("CLOUDFLARE_ACCOUNT_ID"):
        return ""
    if p == "ollama":
        return "local" if _env("OLLAMA_URL") else ""
    if p == "omniroute":
        return (_env("OMNIROUTE_API_KEY") or "local") if _env("OMNIROUTE_URL") else ""
    for k in P[p][1].split():
        if _env(k):
            return _env(k)
    return ""


def configured(include_no_key=False):
    return [p for p in P if _key(p) and (include_no_key or p not in NO_KEY)]


# ------------------------------------------------------------------------------------------------ state
def _load():
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {}


def _save(s):
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(s))
    except Exception:
        pass


def _day():
    return time.strftime("%Y-%m-%d", time.gmtime())


def _http(method, url, key=None, body=None, timeout=120, headers=None):
    h = {"Content-Type": "application/json", "User-Agent": "goldloop-brain/1.0", **(headers or {})}  # Groq's firewall rejects Python's default name (error 1010)
    if key and key not in ("local", "nokey"):
        h["Authorization"] = f"Bearer {key}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    with urllib.request.urlopen(req, timeout=timeout, context=_ctx) as r:   # noqa: S310 fixed https provider URLs
        return json.loads(r.read().decode() or "{}")


# -------------------------------------------------------------------------------------- live model lists
def _rank(p, ids, task):
    ids = [i.removeprefix("models/") for i in ids]
    if p == "gemini":
        ids = [i for i in ids if re.match(r"gemini-\d|gemma-\d", i) and not re.search(r"image|tts|live|embed|audio|argon|pro|omni", i)]
        lite = task == "fast"
        def score(i):
            v = re.search(r"(\d+(?:\.\d+)?)", i)
            ver = float(v.group(1)) if v else 0
            return (("lite" in i) == lite, "preview" not in i and "exp" not in i, ver)
        return sorted(ids, key=score, reverse=True)
    if p == "nvidia":                                   # NVIDIA hosts hundreds of models: keep the chat ones only
        ids = [i for i in ids if not NOT_CHAT.search(i)]
    return _learned_order(p, ids)


NOT_CHAT = re.compile(r"embed|rerank|retriev|guard|safety|reward|vision|vila|clip|parse|ocr|asr|tts|whisper|riva|"
                      r"fastpitch|cosmos|flux|sdxl|stable-diffusion|diffusion|bio|esm|molmim|diffdock|fold|genmol|evo2|"
                      r"proteinmpnn|deplot|kosmos|paligemma|neva|fuyu|grounding|segment|detect|cuopt|usdcode|nv-embed|"
                      r"bge|e5-|audio|speech|image|video|vlm|-vl\b|cosmos|trellis|bevformer|sparsedrive|maisi|vista|calibration|ising",
                      re.I)


def _learned_order(p, ids):
    """Models this provider answered well with first (success rate, then speed); untried ones get a fair chance."""
    st = _load().get("model_stats", {}).get(p, {})

    def score(i):
        m = st.get(i)
        if not m:
            return (0.5, 0.0)
        rate = (m.get("ok", 0) + 1) / (m.get("ok", 0) + m.get("fail", 0) + 2)
        return (round(rate - min(m.get("ms", 0) / 120000, .4), 3), -m.get("ms", 0))   # slow answers cost points
    return sorted(ids, key=score, reverse=True)


PER_MODEL_QUOTA = {"gemini", "groq", "openrouter", "cloudflare", "nvidia", "huggingface"}


def _rest_model(p, m, seconds):
    try:
        s = _load()
        r = s.setdefault("model_rest", {})
        r[f"{p}/{m}"] = time.time() + seconds
        s["model_rest"] = {k: v for k, v in r.items() if v > time.time()}
        _save(s)
    except Exception:
        pass


def _model_stat(p, m, ok, ms=0.0, gone=False):
    try:
        s = _load()
        d = s.setdefault("model_stats", {}).setdefault(p, {}).setdefault(m, {"ok": 0, "fail": 0, "ms": 0.0})
        if gone:                                                  # retired by the provider: out for good
            d["fail"], d["ok"] = max(d["fail"], 5), 0
        d["ok" if ok else "fail"] += 1
        if ok and ms:
            d["ms"] = round(0.8 * d.get("ms", 0) + 0.2 * ms, 1) if d.get("ms") else round(ms, 1)
        _save(s)
    except Exception:
        pass


def models(p, task="smart", refresh=False):
    """Current free models for a provider (live list, cached 12h; falls back to known-good defaults)."""
    s = _load()
    cache = s.setdefault("models", {}).get(p)
    if not refresh and cache and time.time() - cache["t"] < 43200:
        live = cache["ids"]
    else:
        live = []
        try:
            k = _key(p)
            if p == "openrouter":
                data = _http("GET", "https://openrouter.ai/api/v1/models", None, timeout=30)["data"]
                live = [m["id"] for m in data if str(m["id"]).endswith(":free")
                        and all(float(m.get("pricing", {}).get(x, 0) or 0) == 0 for x in ("prompt", "completion"))]
                live.sort(key=lambda i: (not re.search(r"(gpt-oss|deepseek|qwen3|llama-3\.3|gemma)", i), i))
                live = ["openrouter/free"] + live                    # OpenRouter's own free-model router first
            elif p == "gemini" and k:
                data = _http("GET", f"https://generativelanguage.googleapis.com/v1beta/models?key={k}&pageSize=200", None, timeout=30)
                live = [m["name"] for m in data.get("models", []) if "generateContent" in m.get("supportedGenerationMethods", [])]
            elif k and p not in ("cloudflare", "ollama", "pollinations"):
                live = [m["id"] for m in _http("GET", _base(p) + "/models", k, timeout=30).get("data", [])]
                live = [i for i in live if not re.search(r"whisper|tts|guard|embed|ocr|moderation", i)]
        except Exception:
            live = []
        s["models"][p] = {"t": time.time(), "ids": live}
        _save(s)
    want = DEFAULTS[p].get(task) or DEFAULTS[p].get("smart") or []
    if not live:
        return want
    ranked = _rank(p, live, task)
    first = [m for m in want if m in ranked or p in ("omniroute", "openrouter")]   # gateways: our pick (combo/router) first
    bad = {m for m, d in _load().get("model_stats", {}).get(p, {}).items() if d.get("fail", 0) >= 5 and not d.get("ok")}
    first = [m for m in first if m not in bad]                                    # a pick that never works steps aside
    cap = int(_env(f"BRAIN_MODELS_{p.upper()}", "8" if p == "nvidia" else "4"))
    return (first + [m for m in ranked if m not in first and m not in bad])[:cap]


# ----------------------------------------------------------------------------------------------- chat
def _gate(p):
    s = _load()
    h = s.setdefault("health", {}).get(p, {})
    if h.get("until", 0) > time.time():
        return False
    u = s.setdefault("usage", {}).setdefault(_day(), {})
    return u.get(p, 0) < int(_env(f"BRAIN_DAILY_{p.upper()}", DAILY[p]))


def _mark(p, ok, retry_after=None):
    s = _load()
    if ok:
        u = s.setdefault("usage", {}).setdefault(_day(), {})
        u[p] = u.get(p, 0) + 1
        s["usage"] = {_day(): u}                                  # keep today only
        s.setdefault("health", {})[p] = {"fails": 0, "until": 0}
    else:
        h = s.setdefault("health", {}).get(p, {"fails": 0})
        h["fails"] = h.get("fails", 0) + 1
        h["until"] = time.time() + (retry_after or min(1800, 20 * 2 ** min(h["fails"], 6)))
        s["health"][p] = h
    _save(s)


def _order(route):
    """Spread the load: keep the quality order, but providers past 75% of today's budget move to the back so no
    single free tier becomes the bottleneck (and every tier still has room left late in the day)."""
    s = _load()
    used = s.get("usage", {}).get(_day(), {})
    slow_ms = float(_env("BRAIN_SLOW_MS", "25000"))
    stats = s.get("model_stats", {})

    def slow(p):        # every proven model of this provider takes 25 s+: ask it after the quick ones
        proven = [d.get("ms", 0) for d in stats.get(p, {}).values() if d.get("ok", 0) >= 3]
        return bool(proven) and min(proven) > slow_ms
    fresh = [p for p in route if used.get(p, 0) < DAILY[p] * .75]
    ordered = fresh + [p for p in route if p not in fresh]
    return [p for p in ordered if not slow(p)] + [p for p in ordered if slow(p)]


_CALL_TIMEOUT = {"s": None}     # set for one interactive call (chat with the owner): give up on a slow model sooner


def _one(p, m, messages, temperature, max_tokens, json_mode):
    """One call. Returns (text, finish_reason) or raises."""
    body = {"model": m, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
    if p == "deepseek":
        # DeepSeek thinking mode ignores temperature; omit it rather than sending a misleading setting.
        body.pop("temperature", None)
        body["thinking"] = {"type": "enabled"}
        body["reasoning_effort"] = "high"
    if json_mode and p in ("gemini", "groq", "cerebras", "mistral", "openrouter", "sambanova", "nvidia", "deepseek"):
        body["response_format"] = {"type": "json_object"}
    kw = {"timeout": _CALL_TIMEOUT["s"]} if _CALL_TIMEOUT["s"] else {}
    out = _http("POST", _base(p) + "/chat/completions", _key(p), body, **kw,
                headers={"HTTP-Referer": "https://github.com/dtmiescke93/MintMogul", "X-Title": "Goldloop"}
                if p == "openrouter" else None)
    ch = (out.get("choices") or [{}])[0]
    return (ch.get("message", {}).get("content") or "").strip(), ch.get("finish_reason")


def _candidates(task, providers, private):
    for p in _order(providers or ROUTES.get(task, ROUTES["smart"])):
        if (private and p in NO_KEY) or not _key(p) or not _gate(p):
            continue
        rest = _load().get("model_rest", {})
        for m in models(p, task):
            if rest.get(f"{p}/{m}", 0) <= time.time():
                yield p, m


def _attempt(cands, messages, temperature, max_tokens, json_mode, skip=()):
    """Walk the candidates until one answers. Returns (text, finish, p, m) or None."""
    dead = set(skip)
    for p, m in cands:
        if p in dead:
            continue
        t0 = time.time()
        try:
            txt, fin = _one(p, m, messages, temperature, max_tokens, json_mode)
            if txt:
                _mark(p, True)
                _model_stat(p, m, True, (time.time() - t0) * 1000)
                return txt, fin, p, m
            _model_stat(p, m, False)
        except urllib.error.HTTPError as e:
            if e.code == 429:                                     # free quota hit
                ra = e.headers.get("retry-after")
                wait = float(ra) if ra and ra.replace(".", "").isdigit() else 900
                if p in PER_MODEL_QUOTA:                          # quota is per model here: rest only this model
                    _rest_model(p, m, wait)
                else:                                             # quota is per account: rest the provider
                    _mark(p, False, wait)
                    dead.add(p)
            elif e.code in (404, 410):                            # model retired: never pick it again
                _model_stat(p, m, False, gone=True)
            elif e.code in (401, 403, 402):                       # bad key, or the model is not free: skip provider
                _mark(p, False, 3600)
                dead.add(p)
            else:                                                 # 404/400/5xx: that model is gone or busy
                _model_stat(p, m, False)
        except Exception:
            _model_stat(p, m, False)
    return None


CONTINUE = ("Your previous answer was cut off. Continue EXACTLY where it stopped: no repetition, no preamble, "
            "same format. If it ended mid-word or mid-line, finish that word or line first.")


def chat(messages, task="smart", temperature=0.6, max_tokens=1500, json_mode=False, providers=None, private=False,
         max_handoffs=6, race=False, timeout=None):
    """Returns (text, 'provider/model[+...]') or (None, None) when no eligible provider answers. Never raises.

    Seamless handoff: if an answer is cut off (token limit) or its provider dies mid-task, the partial answer is
    handed to the next free model, which continues from the exact spot. The pieces are joined into one answer.
    race=True asks two providers at once and keeps the first answer (for quick calls where speed matters).
    private=True keeps the request off the no-key public services (customer data, sales, anything personal)."""
    if isinstance(messages, str):
        messages = [{"role": "user", "content": messages}]
    try:                                    # project-wide: every call gets its skills + the learned brief
        from hq import skillmesh
        messages = skillmesh.enrich(messages, json_mode=json_mode)
    except Exception:
        pass
    _t0 = time.time()
    _ck = None
    try:                                    # tokensaver answer cache: same request recently -> no model call
        from hq import tokensaver
        if tokensaver.cacheable(messages, temperature, private):
            _ck = tokensaver.cache_key(messages, task=task, json_mode=json_mode, max_tokens=max_tokens,
                                        providers=sorted(providers) if providers else None)
            hit = tokensaver.cached(_ck)
            if hit:
                return hit
    except Exception:
        _ck = None
    budget = int(_env("BRAIN_MAX_INPUT_CHARS", "60000"))
    if sum(len(m["content"]) for m in messages if isinstance(m.get("content"), str)) > budget:
        messages = [dict(m, content=compact(m["content"], budget // max(1, len(messages))))
                    if isinstance(m.get("content"), str) else m for m in messages]
    _CALL_TIMEOUT["s"] = timeout
    try:
        if race:
            r = _race(messages, task, temperature, max_tokens, json_mode, providers, private, timeout or 120)
            if r:
                return r
        got = _attempt(_candidates(task, providers, private), messages, temperature, max_tokens, json_mode)
    finally:
        _CALL_TIMEOUT["s"] = None
    try:
        from hq import skillmesh
        skillmesh.observe("model", f"{got[2]}/{got[3]}" if got else "none", bool(got), (time.time() - _t0) * 1000,
                          variant=task)
    except Exception:
        pass
    if not got:
        return None, None
    text, fin, p, m = got
    used = [f"{p}/{m}"]
    for _ in range(max_handoffs):
        if fin != "length":
            break
        convo = messages + [{"role": "assistant", "content": text}, {"role": "user", "content": CONTINUE}]
        # prefer the same model (it knows its own style); any other free model takes over if it is busy
        nxt = _attempt(iter([(p, m)]), convo, temperature, max_tokens, False) or \
            _attempt(_candidates(task, providers, private), convo, temperature, max_tokens, False, skip=(p,))
        if not nxt:
            break
        more, fin, p, m = nxt
        text = _join(text, more)
        if f"{p}/{m}" != used[-1]:
            used.append(f"{p}/{m}")
    if _ck:
        try:
            from hq import tokensaver
            tokensaver.remember(_ck, text, "+".join(used))
        except Exception:
            pass
    return text, "+".join(used)


def _join(a, b):
    """Glue a continuation onto the text before it, dropping any words the next model repeated."""
    b = b.lstrip("\n") if a.endswith("\n") else b
    aw, bw = a.split(), b.split()
    for k in range(min(len(aw), len(bw), 40), 2, -1):           # 3+ repeated words at the seam: drop them
        if aw[-k:] == bw[:k]:
            rest = b.split(None, k)
            return a + ((" " + rest[k]) if len(rest) > k else "")
    if a and b and a[-1].isalnum() and b[0].isalnum():
        last = aw[-1] if aw else ""
        return a + ("" if len(last) < 4 or b[0].islower() and not a.endswith(" ") and len(last) < 6 else " ") + b
    sep = "" if (not a or a[-1].isspace() or b[:1] in (".", ",", ";", ":", "!", "?", ")", "]", "}", "\n")) else " "
    return a + sep + b


def _race(messages, task, temperature, max_tokens, json_mode, providers, private, wait=120):
    import concurrent.futures as cf
    picks, seen = [], set()
    for p, m in _candidates(task, providers, private):
        if p not in seen:
            picks.append((p, m))
            seen.add(p)
        if len(picks) == 2:
            break
    if len(picks) < 2:
        return None
    ex = cf.ThreadPoolExecutor(2)
    futs = {ex.submit(_attempt, iter([pm]), messages, temperature, max_tokens, json_mode): pm for pm in picks}
    try:
        for f in cf.as_completed(futs, timeout=wait):
            r = f.result()
            if r and r[1] != "length":
                return r[0], f"{r[2]}/{r[3]}"
    except Exception:
        pass
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    return None


class Session:
    """A conversation any free model can carry on: the full history is kept (and saved), so when one provider is
    used up the next one continues the same conversation mid-task with complete context."""

    def __init__(self, system=None, path=None, task="smart", private=False, keep_chars=60000):
        self.path = Path(path) if path else None
        self.task, self.private, self.keep = task, private, keep_chars
        self.messages = [{"role": "system", "content": system}] if system else []
        if self.path and self.path.exists():
            try:
                self.messages = json.loads(self.path.read_text())
            except Exception:
                pass
        self.log = []

    def _trim(self):
        sysm = [m for m in self.messages if m["role"] == "system"]
        rest = [m for m in self.messages if m["role"] != "system"]
        while rest and sum(len(m["content"]) for m in rest) > self.keep and len(rest) > 2:
            rest.pop(0)
        self.messages = sysm + rest

    def say(self, text, **kw):
        self.messages.append({"role": "user", "content": text})
        self._trim()
        out, who = chat(self.messages, task=kw.pop("task", self.task), private=self.private, **kw)
        if out is None:
            self.messages.pop()                                   # nothing answered: the turn can be retried later
            return None
        self.messages.append({"role": "assistant", "content": out})
        self.log.append(who)
        if self.path:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps(self.messages))
            except Exception:
                pass
        return out


IMPORTANT = re.compile(r"error|fail|warn|exception|traceback|\$|\d{2,}|http|total|summary|^#|price|sale", re.I)


def compact(text, limit=8000):
    """Token diet (RTK idea): drop exact and near-duplicate lines, keep errors/numbers/links/headings first,
    then the start and end; notes how much was cut. Free quotas last much longer."""
    text = text or ""
    if len(text) <= limit:
        return text
    seen, lines = set(), []
    for ln in text.splitlines():
        key = re.sub(r"\d+", "#", ln.strip().lower())[:120]
        if key and key not in seen:
            seen.add(key)
            lines.append(ln.rstrip())
    out = "\n".join(lines)
    if len(out) <= limit:
        return out
    keep = [ln for ln in lines if IMPORTANT.search(ln)]
    head, tail = "\n".join(lines[:40]), "\n".join(lines[-40:])
    body = "\n".join(keep)
    room = max(0, limit - len(head) - len(tail) - 80)
    return f"{head[:limit // 3]}\n[... trimmed {len(text) - limit} chars; key lines follow ...]\n{body[:room]}\n[...]\n{tail[-limit // 3:]}"


def ask(prompt, system=None, task="smart", **kw):
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    return chat(msgs, task=task, **kw)[0]


def ask_json(prompt, system="Answer with one JSON object only.", task="smart", default=None, **kw):
    txt = ask(prompt, system=system, task=task, json_mode=True, temperature=kw.pop("temperature", .3), **kw)
    return extract_json(txt, default)


def extract_json(txt, default=None):
    if not txt:
        return default
    m = re.search(r"```(?:json)?\s*(.*?)```", txt, re.S)
    if m:
        txt = m.group(1)
    for a, b in (("{", "}"), ("[", "]")):
        i, j = txt.find(a), txt.rfind(b)
        if i != -1 and j > i:
            try:
                return json.loads(txt[i:j + 1])
            except Exception:
                pass
    return default


# --------------------------------------------------------------------------------- media (free tiers)
def transcribe(path):
    """Speech -> text with free Whisper on Groq (whisper-large-v3-turbo). Returns text or None."""
    k = _key("groq")
    if not k or not Path(path).exists():
        return None
    import uuid
    bnd = uuid.uuid4().hex
    data = Path(path).read_bytes()
    parts = []
    for name, val in (("model", "whisper-large-v3-turbo"), ("response_format", "verbose_json")):
        parts.append(f'--{bnd}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{val}\r\n'.encode())
    parts.append(f'--{bnd}\r\nContent-Disposition: form-data; name="file"; filename="{Path(path).name}"\r\n'
                 f'Content-Type: application/octet-stream\r\n\r\n'.encode() + data + b"\r\n")
    parts.append(f"--{bnd}--\r\n".encode())
    req = urllib.request.Request("https://api.groq.com/openai/v1/audio/transcriptions", data=b"".join(parts),
                                 method="POST", headers={"Authorization": f"Bearer {k}",
                                                         "Content-Type": f"multipart/form-data; boundary={bnd}"})
    try:
        with urllib.request.urlopen(req, timeout=300, context=_ctx) as r:   # noqa: S310
            out = json.loads(r.read().decode())
        segs = out.get("segments") or []
        if segs:
            return "\n".join(f"[{int(s['start']) // 60}:{int(s['start']) % 60:02d}] {s['text'].strip()}" for s in segs)
        return out.get("text")
    except Exception:
        return None


def gemini_image(prompt, image_path):
    """Free Gemini looks at one picture (art QA, matching words to pictures). Returns text or None."""
    import base64
    k = _key("gemini")
    if not k or not Path(image_path).exists():
        return None
    mime = "image/png" if str(image_path).lower().endswith(".png") else "image/jpeg"
    part = {"inline_data": {"mime_type": mime, "data": base64.b64encode(Path(image_path).read_bytes()).decode()}}
    root = "https://generativelanguage.googleapis.com"
    for m in models("gemini", "vision"):
        try:
            out = _http("POST", f"{root}/v1beta/models/{m}:generateContent?key={k}", None,
                        {"contents": [{"parts": [part, {"text": prompt}]}],
                         "generationConfig": {"temperature": .2, "maxOutputTokens": 2000}}, timeout=180)
            txt = "".join(p.get("text", "") for p in out["candidates"][0]["content"]["parts"])
            if txt:
                _mark("gemini", True)
                return txt
        except urllib.error.HTTPError as e:
            if e.code == 429:
                _mark("gemini", False, 900)
                return None
        except Exception:
            continue
    return None


def gemini_video(prompt, youtube_url=None, file_path=None):
    """Free Gemini watches a whole video (picture + sound): a YouTube URL directly, or an uploaded file.
    Returns text or None. Uploaded files are deleted right after the answer."""
    k = _key("gemini")
    if not k:
        return None
    root = "https://generativelanguage.googleapis.com"
    uploaded = None
    try:
        if youtube_url:
            part = {"file_data": {"file_uri": youtube_url}}
        else:
            data = Path(file_path).read_bytes()
            mime = "video/mp4"
            req = urllib.request.Request(f"{root}/upload/v1beta/files?key={k}", data=data, method="POST",
                                         headers={"X-Goog-Upload-Protocol": "raw", "Content-Type": mime})
            with urllib.request.urlopen(req, timeout=600, context=_ctx) as r:   # noqa: S310
                uploaded = json.loads(r.read().decode())["file"]
            for _ in range(60):                                   # wait until Google finishes processing
                if uploaded.get("state") == "ACTIVE":
                    break
                time.sleep(5)
                uploaded = _http("GET", f"{root}/v1beta/{uploaded['name']}?key={k}", None)
            part = {"file_data": {"mime_type": mime, "file_uri": uploaded["uri"]}}
        for m in models("gemini", "vision"):
            try:
                out = _http("POST", f"{root}/v1beta/models/{m}:generateContent?key={k}", None,
                            {"contents": [{"parts": [part, {"text": prompt}]}],
                             "generationConfig": {"temperature": .3, "maxOutputTokens": 8000}}, timeout=600)
                txt = "".join(p.get("text", "") for p in out["candidates"][0]["content"]["parts"])
                if txt:
                    _mark("gemini", True)
                    return txt
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    _mark("gemini", False, 900)
                    return None
        return None
    except Exception:
        return None
    finally:
        if uploaded:
            try:
                urllib.request.urlopen(urllib.request.Request(f"{root}/v1beta/{uploaded['name']}?key={k}",   # noqa: S310
                                                              method="DELETE"), timeout=30, context=_ctx)
            except Exception:
                pass


def status():
    s = _load()
    return {"configured": configured(), "no_key_ready": [p for p in NO_KEY if _key(p)], "used_today": s.get("usage", {}).get(_day(), {}),
            "resting": {p: round(h["until"] - time.time()) for p, h in s.get("health", {}).items() if h.get("until", 0) > time.time()}}
