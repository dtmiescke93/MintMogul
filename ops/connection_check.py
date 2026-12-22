"""Which connections actually work: each key is tried with one harmless read-only call. Prints names and results only,
never a key or a value. Run by .github/workflows/secrets-check.yml.

  WORKS    the service accepted the key
  BAD KEY  the service refused it (401/403) -> replace that secret
  ERROR    the service answered something else (shown as the HTTP code)
  FORMAT   checked by shape only (no safe test call), shown with what was checked
  missing  not set (fine if you have not joined that service yet)
"""
import json
import os
import re
import urllib.error
import urllib.request


def env(k):
    return (os.environ.get(k) or "").strip()


def call(url, headers=None, data=None, method=None):
    req = urllib.request.Request(url, data=data, method=method or ("POST" if data else "GET"),
                                 headers={"User-Agent": "midas-check", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0


def verdict(code):
    if code in (200, 201):
        return "WORKS"
    if code in (401, 403):
        return f"BAD KEY ({code})"
    return f"ERROR ({code or 'no answer'})"


def bearer(k):
    return {"Authorization": f"Bearer {env(k)}"}


def kaggle_probe(name="KAGGLE_API_TOKEN"):
    """Lists your own notebooks with the kaggle CLI (read-only), trying the secret as a new-style token and as an
    old-style key. 200 = works, 401 = rejected. Prints which style worked (never the value)."""
    import shutil
    import subprocess
    if not shutil.which("kaggle"):
        return 0
    val = env(name)
    base = {k: v for k, v in os.environ.items() if k not in ("KAGGLE_API_TOKEN", "KAGGLE_KEY")}
    code = 401
    for style in ("KAGGLE_API_TOKEN", "KAGGLE_KEY"):
        r = subprocess.run(["kaggle", "kernels", "list", "--mine", "--page-size", "1"], capture_output=True, text=True,
                           timeout=60, env={**base, style: val})
        if r.returncode == 0:
            print(f"  ({name} works as {style})")
            return 200
        first = next((ln for ln in (r.stdout + r.stderr).splitlines() if ln.strip()), "")[:160]
        print(f"  ({name} as {style}: {first.replace(val, '***') if val else first})")
    return code


def chat_probe(url, k, model):
    if os.environ.get("CHECK_DEBUG"):
        print(f"  (probing {model})")
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": "Say ok"}], "max_tokens": 2}).encode()
    return call(url, {**bearer(k), "Content-Type": "application/json"}, body)


TESTS = {
    # AI brains
    "GEMINI_API_KEY": lambda: call("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1&key=" + env("GEMINI_API_KEY")),
    "OPENROUTER_API_KEY": lambda: call("https://openrouter.ai/api/v1/key", bearer("OPENROUTER_API_KEY")),
    "CEREBRAS_API_KEY": lambda: call("https://api.cerebras.ai/v1/models", bearer("CEREBRAS_API_KEY")),
    "NVIDIA_API_KEY": lambda: chat_probe("https://integrate.api.nvidia.com/v1/chat/completions", "NVIDIA_API_KEY",
                                         "openai/gpt-oss-120b"),
    "MISTRAL_API_KEY": lambda: chat_probe("https://api.mistral.ai/v1/chat/completions", "MISTRAL_API_KEY", "mistral-small-latest"),
    "SAMBANOVA_API_KEY": lambda: call("https://api.sambanova.ai/v1/models", bearer("SAMBANOVA_API_KEY")),
    "GROQ_API_KEY": lambda: call("https://api.groq.com/openai/v1/models", bearer("GROQ_API_KEY")),
    "OLLAMA_API_KEY": lambda: chat_probe("https://ollama.com/v1/chat/completions", "OLLAMA_API_KEY", "gpt-oss:20b"),
    "CLOUDFLARE_API_TOKEN": lambda: call(
        f"https://api.cloudflare.com/client/v4/accounts/{env('CLOUDFLARE_ACCOUNT_ID')}/ai/run/@cf/meta/llama-3.1-8b-instruct",
        {**bearer("CLOUDFLARE_API_TOKEN"), "Content-Type": "application/json"},
        json.dumps({"messages": [{"role": "user", "content": "Say ok"}], "max_tokens": 2}).encode()),
    # selling + printing
    "GUMROAD_TOKEN": lambda: call("https://api.gumroad.com/v2/user?access_token=" + env("GUMROAD_TOKEN")),
    "PRINTIFY_TOKEN": lambda: call("https://api.printify.com/v1/shops.json", bearer("PRINTIFY_TOKEN")),
    # free GPU (ad pictures + clips)
    "KAGGLE_API_TOKEN": kaggle_probe,
    "KAGGLE_KEY": lambda: kaggle_probe("KAGGLE_KEY"),
    # hosting
    "FLY_API_TOKEN": lambda: call("https://api.machines.dev/v1/apps?org_slug=personal", bearer("FLY_API_TOKEN")),
}

FORMAT = {
    "EBAY_CAMPAIGN_ID": (r"^\d{10}$", "10 digits"),
    "MINTMOGUL_PAY_TO_EVM": (r"^0x[0-9a-fA-F]{40}$", "0x wallet address"),
    "MINTMOGUL_OWNER_TOKEN": (r"^.{12,}$", "12+ characters"),
    "BUSINESS_ADDRESS": (r",\s*[A-Z]{2}\s+\d{5}", "ends like 'City, ST 12345'"),
    "RE_PHONE": (r"\d{3}\D*\d{3}\D*\d{4}", "10-digit phone"),
}

GROUPS = [
    ("AI brains", ["GEMINI_API_KEY", "OPENROUTER_API_KEY", "CEREBRAS_API_KEY", "NVIDIA_API_KEY", "MISTRAL_API_KEY",
                   "SAMBANOVA_API_KEY", "GROQ_API_KEY", "OLLAMA_API_KEY",
                   "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN"]),
    ("Selling + printing", ["GUMROAD_TOKEN", "PRINTIFY_TOKEN", "COMPOSIO_CONNECT_KEY"]),
    ("Amazon + eBay", ["AMAZON_ASSOC_TAG", "EBAY_CAMPAIGN_ID", "EBAY_CLIENT_ID", "EBAY_CLIENT_SECRET", "EBAY_RUNAME"]),
    ("Affiliate networks", ["CLICKBANK_KEY", "IMPACT_ACCOUNT_SID", "IMPACT_AUTH_TOKEN", "CJ_TOKEN", "AWIN_TOKEN",
                            "DIGISTORE24_API_KEY"]),
    ("Free GPU (Kaggle)", ["KAGGLE_USERNAME", "KAGGLE_API_TOKEN", "KAGGLE_KEY"]),
    ("Hosting + owner", ["FLY_API_TOKEN", "MINTMOGUL_OWNER_TOKEN", "MINTMOGUL_PAY_TO_EVM", "BUSINESS_ADDRESS",
                         "RE_PHONE"]),
]
FORMAT["CLOUDFLARE_ACCOUNT_ID"] = (r"^[0-9a-f]{32}$", "32 letters/numbers")
FORMAT["KAGGLE_USERNAME"] = (r"^[a-z0-9-]{3,}$", "your Kaggle handle, lowercase")
NOTES = {"AMAZON_ASSOC_TAG": "built into MIDAS settings (northvalesupp-20), no secret needed"}


def main():
    for title, keys in GROUPS:
        print(f"\n== {title}")
        for k in keys:
            if not env(k):
                print(f"{k}: {NOTES.get(k, 'missing')}")
            elif k in TESTS:
                print(f"{k}: {verdict(TESTS[k]())}")
            elif k in FORMAT:
                rx, what = FORMAT[k]
                print(f"{k}: FORMAT {'ok' if re.search(rx, env(k)) else 'WRONG'} ({what})")
            else:
                print(f"{k}: set (no safe test call; checked when MIDAS first uses it)")


if __name__ == "__main__":
    main()
