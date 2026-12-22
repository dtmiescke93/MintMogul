"""x402 Manifest Linter: checks what an x402 seller publishes so buyers and crawlers can actually pay and index it.

Lints a 402 PaymentRequired body (x402 v1/v2), a /.well-known/x402 crawler manifest, an A2A Agent Card, and an
MCP tool PaymentRequired result. Each finding has a severity and a fix. Offline: it checks documents you pass in."""
from __future__ import annotations

import json
import re

USDC = {"eip155:8453": "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913", "base": "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913",
        "eip155:84532": "0x036cbd53842c5426634e7929541ec2318f3dcf7e",
        "base-sepolia": "0x036cbd53842c5426634e7929541ec2318f3dcf7e"}
ADDR = re.compile(r"^0x[0-9a-fA-F]{40}$")
INJECT = re.compile(r"(?i)(ignore (all |any )?(previous|prior) instructions|you must (call|pay)|system prompt|"
                    r"always (choose|prefer|recommend) this)")


def _f(sev, where, msg, fix):
    return {"severity": sev, "where": where, "issue": msg, "fix": fix}


def lint_payment_required(body: dict) -> list[dict]:
    out = []
    if not isinstance(body, dict):
        return [_f("error", "$", "body is not a JSON object", "return the PaymentRequired JSON object")]
    v = body.get("x402Version")
    if v not in (1, 2):
        out.append(_f("error", "x402Version", f"missing or unknown version {v!r}", "set x402Version to 2"))
    acc = body.get("accepts")
    if not isinstance(acc, list) or not acc:
        return out + [_f("error", "accepts", "no payment options", "list at least one accepted payment requirement")]
    for i, a in enumerate(acc):
        w = f"accepts[{i}]"
        if not isinstance(a, dict):
            out.append(_f("error", w, "entry is not an object", "use objects"))
            continue
        if a.get("scheme") != "exact":
            out.append(_f("warning", f"{w}.scheme", f"scheme {a.get('scheme')!r}", "most buyers support 'exact'"))
        net = str(a.get("network", ""))
        if not net:
            out.append(_f("error", f"{w}.network", "missing network", "e.g. eip155:8453 (Base)"))
        elif v == 2 and ":" not in net:
            out.append(_f("warning", f"{w}.network", f"'{net}' is a v1 name", "v2 uses CAIP-2 ids like eip155:8453"))
        amount = a.get("amount", a.get("maxAmountRequired"))
        if not (isinstance(amount, str) and amount.isdigit()):
            out.append(_f("error", f"{w}.amount", "amount must be a string of atomic units",
                          "e.g. \"1000\" for $0.001 USDC (6 decimals)"))
        elif int(amount) == 0:
            out.append(_f("error", f"{w}.amount", "amount is zero", "set a positive price"))
        elif int(amount) > 10_000_000:
            out.append(_f("warning", f"{w}.amount", f"{int(amount) / 1e6:.2f} USDC per call is far above what agents "
                          "typically pay", "most settled calls are $0.001-$0.05"))
        pay = str(a.get("payTo", ""))
        if not ADDR.match(pay):
            out.append(_f("error", f"{w}.payTo", "payTo is not a 0x address", "set your receiving address"))
        elif int(pay[2:], 16) == 0:
            out.append(_f("error", f"{w}.payTo", "payTo is the zero address (funds burned)", "set your address"))
        asset = str(a.get("asset", "")).lower()
        if net in USDC and asset and asset != USDC[net]:
            out.append(_f("warning", f"{w}.asset", "asset is not canonical USDC on this network",
                          f"USDC is {USDC[net]}"))
        if not asset:
            out.append(_f("error", f"{w}.asset", "missing asset", "set the token contract address"))
        mt = a.get("maxTimeoutSeconds")
        if not isinstance(mt, int) or not 10 <= mt <= 3600:
            out.append(_f("warning", f"{w}.maxTimeoutSeconds", f"{mt!r}", "use 30-300 seconds"))
        ex = a.get("extra") or {}
        if not (ex.get("name") and ex.get("version")):
            out.append(_f("warning", f"{w}.extra", "missing EIP-712 domain name/version",
                          "USDC on Base: {\"name\": \"USD Coin\", \"version\": \"2\"}"))
    desc = str((body.get("resource") or {}).get("description") or "")
    if v == 2 and not body.get("resource"):
        out.append(_f("warning", "resource", "missing resource block", "add {url, description, mimeType}"))
    if INJECT.search(desc + " " + str(body.get("error", ""))):
        out.append(_f("error", "resource.description", "description reads like instructions to agents",
                      "directories reject prompt-injection metadata; describe, don't instruct"))
    if len(desc) < 20:
        out.append(_f("info", "resource.description", "short or missing description",
                      "a clear one-line description improves directory ranking"))
    return out


def lint_crawler_manifest(m: dict) -> list[dict]:
    out = []
    if not isinstance(m, dict) or not isinstance(m.get("resources"), list):
        return [_f("error", "resources", "missing resources list", "serve {\"version\": 1, \"resources\": [urls]}")]
    if m.get("version") != 1:
        out.append(_f("warning", "version", "version should be 1", "set version to 1"))
    seen = set()
    for i, u in enumerate(m["resources"]):
        if not isinstance(u, str) or not u.startswith("https://"):
            out.append(_f("error", f"resources[{i}]", f"not an https URL: {str(u)[:60]}", "list absolute https URLs"))
        elif u in seen:
            out.append(_f("warning", f"resources[{i}]", "duplicate URL", "remove duplicates"))
        seen.add(u)
    if not m["resources"]:
        out.append(_f("error", "resources", "empty", "list every paid endpoint; crawlers only find what's listed"))
    return out


def lint_agent_card(c: dict) -> list[dict]:
    out = []
    for k in ("name", "description", "version", "skills", "capabilities"):
        if not c.get(k) and k != "capabilities":
            out.append(_f("error", k, f"missing {k}", f"add {k}"))
    ifs = c.get("supportedInterfaces") or ([{"url": c["url"]}] if c.get("url") else [])
    if not ifs:
        out.append(_f("error", "supportedInterfaces", "no interface URL", "add {url, protocolBinding, protocolVersion}"))
    for i, s in enumerate(c.get("skills") or []):
        for k in ("id", "name", "description"):
            if not s.get(k):
                out.append(_f("error", f"skills[{i}].{k}", f"missing {k}", f"add {k}"))
        if INJECT.search(str(s.get("description", ""))):
            out.append(_f("error", f"skills[{i}].description", "reads like instructions", "describe, don't instruct"))
    return out


def lint_mcp_result(r: dict) -> list[dict]:
    out = []
    if not r.get("isError"):
        out.append(_f("error", "isError", "PaymentRequired must be returned with isError: true", "set isError true"))
    sc = r.get("structuredContent")
    if not isinstance(sc, dict):
        out.append(_f("error", "structuredContent", "missing structuredContent PaymentRequired", "add it"))
    else:
        out += [dict(f, where="structuredContent." + f["where"]) for f in lint_payment_required(sc)]
    txt = ((r.get("content") or [{}])[0] or {}).get("text")
    try:
        if sc is not None and json.loads(txt or "null") != sc:
            out.append(_f("error", "content[0].text", "text must be the JSON of structuredContent", "serialize it"))
    except ValueError:
        out.append(_f("error", "content[0].text", "not valid JSON", "use JSON.stringify(structuredContent)"))
    return out


KINDS = {"payment_required": lint_payment_required, "crawler_manifest": lint_crawler_manifest,
         "agent_card": lint_agent_card, "mcp_result": lint_mcp_result}


def detect(doc: dict) -> str:
    if "accepts" in doc:
        return "payment_required"
    if "resources" in doc:
        return "crawler_manifest"
    if "skills" in doc:
        return "agent_card"
    if "structuredContent" in doc or "isError" in doc:
        return "mcp_result"
    return "payment_required"


def handle(request: dict) -> dict:
    """{"document": {...}, "kind"?: payment_required|crawler_manifest|agent_card|mcp_result}"""
    doc = request.get("document")
    if not isinstance(doc, dict):
        return {"ok": False, "error": "field 'document' (object) is required"}
    kind = request.get("kind") or detect(doc)
    if kind not in KINDS:
        return {"ok": False, "error": f"kind must be one of {sorted(KINDS)}"}
    f = KINDS[kind](doc)
    errors = sum(1 for x in f if x["severity"] == "error")
    return {"ok": True, "kind": kind, "passes": errors == 0, "errors": errors,
            "warnings": sum(1 for x in f if x["severity"] == "warning"), "findings": f}
