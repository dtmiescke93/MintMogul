"""JSON Diff & Schema: compare two JSON documents as an RFC 6902 JSON Patch, apply patches, and infer a JSON
Schema from example documents, so agents can detect API changes and validate what they receive."""
from __future__ import annotations

import copy


def _esc(k) -> str:
    return str(k).replace("~", "~0").replace("/", "~1")


def diff(a, b, path: str = "") -> list[dict]:
    if type(a) is not type(b) and not (isinstance(a, (int, float)) and isinstance(b, (int, float))
                                       and not isinstance(a, bool) and not isinstance(b, bool)):
        return [{"op": "replace", "path": path, "value": b}]
    if isinstance(a, dict):
        ops = []
        for k in a:
            if k not in b:
                ops.append({"op": "remove", "path": f"{path}/{_esc(k)}"})
        for k in b:
            if k in a:
                ops += diff(a[k], b[k], f"{path}/{_esc(k)}")
            else:
                ops.append({"op": "add", "path": f"{path}/{_esc(k)}", "value": b[k]})
        return ops
    if isinstance(a, list):
        ops = []
        for i in range(min(len(a), len(b))):
            ops += diff(a[i], b[i], f"{path}/{i}")
        for i in range(len(a) - 1, len(b) - 1, -1):
            ops.append({"op": "remove", "path": f"{path}/{i}"})
        for i in range(len(a), len(b)):
            ops.append({"op": "add", "path": f"{path}/{i}", "value": b[i]})
        return ops
    return [] if a == b else [{"op": "replace", "path": path, "value": b}]


def _parts(path: str):
    if path == "":
        return []
    if not path.startswith("/"):
        raise ValueError(f"invalid JSON pointer: {path}")
    return [p.replace("~1", "/").replace("~0", "~") for p in path[1:].split("/")]


def apply(doc, patch: list[dict]):
    doc = copy.deepcopy(doc)
    for op in patch:
        parts = _parts(op.get("path", ""))
        kind = op.get("op")
        if not parts:
            if kind in ("add", "replace"):
                doc = copy.deepcopy(op["value"])
                continue
            raise ValueError("cannot remove the document root")
        parent = doc
        for p in parts[:-1]:
            parent = parent[int(p)] if isinstance(parent, list) else parent[p]
        last = parts[-1]
        if isinstance(parent, list):
            i = len(parent) if last == "-" else int(last)
            if kind == "add":
                parent.insert(i, copy.deepcopy(op["value"]))
            elif kind == "remove":
                parent.pop(i)
            elif kind == "replace":
                parent[i] = copy.deepcopy(op["value"])
            else:
                raise ValueError(f"unsupported op {kind}")
        else:
            if kind in ("add", "replace"):
                if kind == "replace" and last not in parent:
                    raise ValueError(f"replace of missing key {last}")
                parent[last] = copy.deepcopy(op["value"])
            elif kind == "remove":
                del parent[last]
            else:
                raise ValueError(f"unsupported op {kind}")
    return doc


def _type(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, int):
        return "integer"
    if isinstance(v, float):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, list):
        return "array"
    return "object"


def infer(examples: list) -> dict:
    """Schema that every example satisfies; keys present in all object examples are required."""
    types = {_type(e) for e in examples}
    if types == {"integer", "number"}:
        types = {"number"}
    if len(types) > 1:
        return {"type": sorted(types)}
    t = types.pop() if types else "null"
    s = {"type": t}
    if t == "object":
        keys = set().union(*[e.keys() for e in examples])
        s["properties"] = {k: infer([e[k] for e in examples if k in e]) for k in sorted(keys)}
        req = sorted(k for k in keys if all(k in e for e in examples))
        if req:
            s["required"] = req
    elif t == "array":
        items = [x for e in examples for x in e]
        if items:
            s["items"] = infer(items)
    return s


def handle(request: dict) -> dict:
    """{"op": "diff", "a", "b"} | {"op": "apply", "doc", "patch"} | {"op": "infer", "examples": [...]}"""
    op = request.get("op", "diff")
    try:
        if op == "diff":
            if "a" not in request or "b" not in request:
                raise ValueError("'a' and 'b' required")
            p = diff(request["a"], request["b"])
            return {"ok": True, "patch": p, "changes": len(p), "equal": not p}
        if op == "apply":
            if not isinstance(request.get("patch"), list):
                raise ValueError("'patch' (list) required")
            return {"ok": True, "doc": apply(request.get("doc"), request["patch"])}
        if op == "infer":
            ex = request.get("examples")
            if not isinstance(ex, list) or not ex or len(ex) > 1000:
                raise ValueError("'examples' (1-1000 JSON values) required")
            return {"ok": True, "schema": {"$schema": "https://json-schema.org/draft/2020-12/schema", **infer(ex)}}
    except (ValueError, KeyError, IndexError, TypeError) as e:
        return {"ok": False, "error": str(e)[:200]}
    return {"ok": False, "error": "op must be diff, apply or infer"}
