"""Quality & validation engine. Generic gates for every product + builder-specific gates.
A product is accepted only if every CRITICAL gate passes and the weighted score meets
policy.min_product_quality."""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

from .factory import REQUIRED_MANIFEST, GateResult
from .factory.licenses import LICENSES, license_text

STDLIB = set(sys.stdlib_module_names)

SECRET_PATTERNS = {
    "aws_key": r"AKIA[0-9A-Z]{16}",
    "private_key_block": r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----",
    "openai_like_key": r"\bsk-[A-Za-z0-9]{32,}",
    "github_token": r"\bgh[pousr]_[A-Za-z0-9]{36,}",  # nosec B105 - detection regex, not a credential
    "anthropic_key": r"\bsk-ant-[A-Za-z0-9\-_]{20,}",
    "hex_private_key_assignment": r"(?i)(private[_ ]?key|secret|seed)\s*[=:]\s*['\"](0x)?[0-9a-f]{64}['\"]",
    "mnemonic_assignment": r"(?i)(mnemonic|seed[_ ]?phrase)\s*[=:]\s*['\"](\w+\s+){11,23}\w+['\"]",
}
TROJAN_SOURCE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]")
OVERCLAIM = re.compile(r"(?i)\b(100% (secure|accurate|safe)|guaranteed (profit|returns|income)|never fails|"
                       r"unhackable|bulletproof|risk[- ]free)\b")


def security_scan(root: Path) -> list[str]:
    """Static checks: dangerous calls, shell injection, unsafe deserialisation, hardcoded secrets,
    plaintext HTTP endpoints."""
    issues = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or "__pycache__" in p.parts or p.suffix in (".zip", ".png", ".glb"):
            continue
        try:
            text = p.read_text(errors="replace")
        except OSError:
            continue
        rel = str(p.relative_to(root))
        if TROJAN_SOURCE.search(text):
            issues.append(f"{rel}: invisible/bidirectional control characters (Trojan Source risk)")
        for name, pat in SECRET_PATTERNS.items():
            if re.search(pat, text):
                issues.append(f"{rel}: possible hardcoded secret ({name})")
        if p.suffix != ".py" or "/tests/" in f"/{rel}" or rel.startswith("tests/"):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError as e:
            issues.append(f"{rel}: syntax error {e}")
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                fn = node.func
                name = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
                base = fn.value.id if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) else ""
                if name in ("eval", "exec") and isinstance(fn, ast.Name):
                    issues.append(f"{rel}:{node.lineno}: use of {name}()")
                if base == "os" and name in ("system", "popen"):
                    issues.append(f"{rel}:{node.lineno}: os.{name}()")
                if base == "pickle" and name in ("loads", "load"):
                    issues.append(f"{rel}:{node.lineno}: unsafe pickle deserialisation")
                if base == "yaml" and name == "load":
                    issues.append(f"{rel}:{node.lineno}: yaml.load without SafeLoader")
                for kw in node.keywords:
                    if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                        issues.append(f"{rel}:{node.lineno}: subprocess with shell=True")
                    if kw.arg == "verify" and isinstance(kw.value, ast.Constant) and kw.value.value is False:
                        issues.append(f"{rel}:{node.lineno}: TLS verification disabled")
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and \
                    re.match(r"^http://(?!127\.0\.0\.1|localhost)", node.value):
                issues.append(f"{rel}:{node.lineno}: plaintext http URL {node.value[:60]}")
    return issues


def undeclared_imports(src: Path, own_module: str, declared: list[str]) -> list[str]:
    declared_norm = {d.split("[")[0].split("=")[0].split("<")[0].split(">")[0].strip().replace("-", "_").lower()
                     for d in declared}
    missing = set()
    for p in src.rglob("*.py"):
        try:
            tree = ast.parse(p.read_text())
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                mods = [node.module]
            for m in mods:
                top = m.split(".")[0]
                if top in STDLIB or top == own_module or top.lower() in declared_norm or top == "__future__":
                    continue
                missing.add(top)
    return sorted(missing)


class QA:
    def __init__(self, policy):
        self.policy = policy

    def run(self, spec, builder, work: Path, ctx: dict) -> list[GateResult]:
        res: list[GateResult] = []
        files = [p for p in work.rglob("*") if p.is_file()]
        res.append(GateResult("exists", len(files) >= 3, True, f"{len(files)} files"))
        missing = [f for f in ("README.md", "LICENSE", "manifest.json") if not (work / f).exists()]
        res.append(GateResult("package_complete", not missing, True, f"missing: {missing}" if missing else "ok"))
        try:
            man = json.loads((work / "manifest.json").read_text())
            mf = [k for k in REQUIRED_MANIFEST if k not in man and k != "validation"]
            empty = [k for k in ("description", "buyer_problem", "usage") if not man.get(k)]
        except (OSError, json.JSONDecodeError) as e:
            man, mf, empty = {}, [f"unreadable: {e}"], []
        res.append(GateResult("manifest_complete", not mf and not empty, True,
                              f"missing {mf} empty {empty}" if (mf or empty) else "ok"))
        # docs accuracy: README must document usage, limitations, and every declared delivery format
        readme = (work / "README.md").read_text() if (work / "README.md").exists() else ""
        doc_problems = []
        if "limitation" not in readme.lower():
            doc_problems.append("README lacks known limitations")
        if len(readme) < 400:
            doc_problems.append("README too short to be useful")
        if spec.module and spec.module not in readme:
            doc_problems.append(f"README never mentions import name '{spec.module}'")
        if not spec.known_limitations:
            doc_problems.append("manifest has no known_limitations")
        res.append(GateResult("docs_accurate", not doc_problems, False, "; ".join(doc_problems) or "ok", 1.0))
        # dependencies
        if (work / "src").exists():
            und = undeclared_imports(work / "src", spec.module, spec.dependencies)
            res.append(GateResult("dependencies_declared", not und, True, f"undeclared: {und}" if und else "ok"))
        # security
        issues = security_scan(work)
        res.append(GateResult("security_scan", not issues, True, "; ".join(issues[:10]) or "no issues", 2.0))
        # licensing
        lic_ok = spec.license in LICENSES and (work / "LICENSE").exists() and \
            (work / "LICENSE").read_text().strip() == license_text(spec.license, spec.name).strip()
        copyleft = [str(p.relative_to(work)) for p in files if p.suffix in (".py", ".md", ".txt", ".json")
                    and p.name != "LICENSE" and "GNU General Public License" in p.read_text(errors="replace")]
        res.append(GateResult("licensing", lic_ok and not copyleft, True,
                              f"license_ok={lic_ok} copyleft_text={copyleft}", 1.5))
        # claims
        claim_text = " ".join([readme, spec.description, *spec.claims])
        over = OVERCLAIM.findall(claim_text)
        res.append(GateResult("claims_supported", not over, True, f"overclaims: {over}" if over else "ok", 1.5))
        # builder-specific (functional tests, data validation, source checks, ...)
        res += builder.validate(spec, work, ctx)
        return res

    def score(self, results: list[GateResult]) -> float:
        tot = sum(r.weight for r in results)
        return round(sum(r.weight for r in results if r.passed) / tot, 3) if tot else 0.0

    def accept(self, results: list[GateResult]) -> bool:
        return all(r.passed for r in results if r.critical) and \
            self.score(results) >= self.policy.commerce.get("min_product_quality", 0.8)

    def autofix(self, spec, builder, work: Path, results: list[GateResult]) -> bool:
        """Fix mechanical problems, return True if anything changed (caller retests)."""
        changed = False
        failed = {r.gate for r in results if not r.passed}
        if "licensing" in failed and spec.license in LICENSES:
            (work / "LICENSE").write_text(license_text(spec.license, spec.name))
            changed = True
        readme = work / "README.md"
        if "docs_accurate" in failed and readme.exists() and spec.known_limitations \
                and "limitation" not in readme.read_text().lower():
            readme.write_text(readme.read_text() + "\n\n## Known limitations\n" +
                              "\n".join(f"- {x}" for x in spec.known_limitations) + "\n")
            changed = True
        return changed
