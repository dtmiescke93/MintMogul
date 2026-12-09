"""json-repair-guard: turn the almost-JSON that LLMs emit into valid JSON, then check it against
a JSON Schema subset, with precise error paths an agent can feed back into a retry.

    from json_repair_guard import repair, validate, parse_and_validate
    obj = repair('```json\\n{name: "a", tags: ["x",], ok: True,}\\n```')
    errors = validate(obj, {"type": "object", "required": ["name"], "properties": {"name": {"type": "string"}}})
"""
from __future__ import annotations

import json
import re

__version__ = "1.0.0"


class RepairError(ValueError):
    pass


_FENCE = re.compile(r"```(?:json|JSON|javascript|js)?\s*([\s\S]*?)```")


def _extract(text: str) -> str:
    m = _FENCE.search(text)
    if m:
        return m.group(1)
    starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
    return text[min(starts):] if starts else text


def _tokenize_fix(s: str) -> str:
    """Single pass state machine: converts single-quoted strings, strips comments, quotes bare keys,
    maps Python/JS literals, removes trailing commas, escapes raw newlines in strings."""
    out = []
    i, n = 0, len(s)
    stack: list[str] = []
    while i < n:
        c = s[i]
        if c in "\"'":
            q = c
            i += 1
            buf = []
            while i < n:
                ch = s[i]
                if ch == q:
                    if q == "'" and i + 1 < n and s[i + 1] == "'":  # SQL-style doubled quote
                        buf.append("'")
                        i += 2
                        continue
                    break
                if ch == "\\" and i + 1 < n:
                    nxt = s[i + 1]
                    buf.append("'" if (q == "'" and nxt == "'") else "\\" + nxt)
                    i += 2
                    continue
                if ch == '"' and q == "'":
                    buf.append('\\"')
                elif ch == "\n":
                    buf.append("\\n")
                elif ch == "\t":
                    buf.append("\\t")
                else:
                    buf.append(ch)
                i += 1
            i += 1  # closing quote (or EOF: auto-closed)
            out.append('"' + "".join(buf) + '"')
            continue
        if c == "/" and i + 1 < n and s[i + 1] == "/":
            while i < n and s[i] != "\n":
                i += 1
            continue
        if c == "/" and i + 1 < n and s[i + 1] == "*":
            j = s.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        if c == "#":
            while i < n and s[i] != "\n":
                i += 1
            continue
        if c in "{[":
            stack.append("}" if c == "{" else "]")
            out.append(c)
            i += 1
            continue
        if c in "}]":
            while out and out[-1].strip() in ("", ","):
                if out[-1].strip() == ",":
                    out.pop()
                    break
                out.pop()
            if stack:
                stack.pop()
            out.append(c)
            i += 1
            continue
        m = re.match(r"[A-Za-z_$][\w$\-]*", s[i:])
        if m:
            word = m.group(0)
            rest = s[i + len(word):].lstrip()
            if rest.startswith(":") and stack and stack[-1] == "}":
                out.append(json.dumps(word))
            else:
                out.append({"True": "true", "False": "false", "None": "null", "undefined": "null",
                            "NaN": "null", "Infinity": "null", "nil": "null"}.get(word, word))
            i += len(word)
            continue
        out.append(c)
        i += 1
    res = "".join(out).rstrip()
    while res.endswith(","):
        res = res[:-1].rstrip()
    # truncated output: close open structures (drop a dangling key/colon first)
    res = re.sub(r",\s*\"[^\"]*\"\s*:?\s*$", "", res) if stack else res
    res = re.sub(r":\s*$", ": null", res)
    return res + "".join(reversed(stack))


def repair(text: str, max_len: int = 2_000_000):
    """Return the parsed Python object. Raises RepairError if the text cannot be recovered."""
    if not isinstance(text, str):
        raise RepairError("input must be a string")
    if len(text) > max_len:
        raise RepairError("input too large")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    candidate = _extract(text).strip()
    for attempt in (candidate, _tokenize_fix(candidate)):
        try:
            return json.loads(attempt)
        except json.JSONDecodeError:
            continue
    raise RepairError("could not repair input into valid JSON")


TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "object": dict,
         "array": list, "null": type(None)}


def validate(obj, schema: dict, path: str = "$") -> list[str]:
    """Validate against a practical JSON Schema subset: type (incl. lists), required, properties,
    additionalProperties=false, items, enum, const, minimum/maximum, minLength/maxLength, minItems/maxItems,
    pattern. Returns human/agent-readable error strings with JSONPath-like locations."""
    errs: list[str] = []
    t = schema.get("type")
    if t:
        ts = t if isinstance(t, list) else [t]
        ok = any(isinstance(obj, TYPES[x]) and not (x in ("integer", "number") and isinstance(obj, bool)) for x in ts)
        if not ok:
            return [f"{path}: expected {'/'.join(ts)}, got {type(obj).__name__}"]
    if "const" in schema and obj != schema["const"]:
        errs.append(f"{path}: must equal {schema['const']!r}")
    if "enum" in schema and obj not in schema["enum"]:
        errs.append(f"{path}: must be one of {schema['enum']!r}")
    if isinstance(obj, (int, float)) and not isinstance(obj, bool):
        if "minimum" in schema and obj < schema["minimum"]:
            errs.append(f"{path}: {obj} < minimum {schema['minimum']}")
        if "maximum" in schema and obj > schema["maximum"]:
            errs.append(f"{path}: {obj} > maximum {schema['maximum']}")
    if isinstance(obj, str):
        if "minLength" in schema and len(obj) < schema["minLength"]:
            errs.append(f"{path}: shorter than {schema['minLength']}")
        if "maxLength" in schema and len(obj) > schema["maxLength"]:
            errs.append(f"{path}: longer than {schema['maxLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], obj):
            errs.append(f"{path}: does not match pattern {schema['pattern']!r}")
    if isinstance(obj, dict):
        for k in schema.get("required", []):
            if k not in obj:
                errs.append(f"{path}: missing required property '{k}'")
        props = schema.get("properties", {})
        for k, v in obj.items():
            if k in props:
                errs += validate(v, props[k], f"{path}.{k}")
            elif schema.get("additionalProperties") is False:
                errs.append(f"{path}: unexpected property '{k}'")
    if isinstance(obj, list):
        if "minItems" in schema and len(obj) < schema["minItems"]:
            errs.append(f"{path}: fewer than {schema['minItems']} items")
        if "maxItems" in schema and len(obj) > schema["maxItems"]:
            errs.append(f"{path}: more than {schema['maxItems']} items")
        if isinstance(schema.get("items"), dict):
            for i, v in enumerate(obj):
                errs += validate(v, schema["items"], f"{path}[{i}]")
    return errs


def parse_and_validate(text: str, schema: dict | None = None) -> dict:
    try:
        obj = repair(text)
    except RepairError as e:
        return {"ok": False, "stage": "repair", "errors": [str(e)], "value": None}
    errs = validate(obj, schema) if schema else []
    return {"ok": not errs, "stage": "validate" if errs else "done", "errors": errs, "value": obj,
            "retry_hint": ("Your previous JSON had these problems: " + "; ".join(errs[:10])) if errs else None}


def handle(request: dict) -> dict:
    """JSON API entrypoint: {"text": str, "schema"?: object}."""
    if not isinstance(request.get("text"), str):
        return {"ok": False, "errors": ["field 'text' (string) is required"]}
    schema = request.get("schema")
    if schema is not None and not isinstance(schema, dict):
        return {"ok": False, "errors": ["'schema' must be an object"]}
    return parse_and_validate(request["text"], schema)
