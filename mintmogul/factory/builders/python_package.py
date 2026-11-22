"""Software products (libraries, CLIs, JSON APIs, MCP-style tools) from engineered source in
catalog/<slug>/. The builder packages them as pip-installable projects and runs the product's own
test-suite, its documented usage example, and its API contract in an isolated subprocess."""
from __future__ import annotations

import json
import os
import shutil
import subprocess  # noqa: S404  # nosec B404 - fixed argv, no shell
import sys
from pathlib import Path

from .. import Builder, GateResult, ProductSpec


_SANDBOX: list[str] | None = None


def sandbox_prefix() -> list[str]:
    """Run product code with NO network (user+net namespace via `unshare -rn`) when the host allows
    it, so generated or third-party code cannot exfiltrate data or call out during validation."""
    global _SANDBOX
    if _SANDBOX is None:
        _SANDBOX = []
        exe = shutil.which("unshare")
        if exe and os.environ.get("MINTMOGUL_SANDBOX", "1") != "0":
            try:
                ok = subprocess.run([exe, "-rn", sys.executable, "-c", "print(1)"], capture_output=True,  # noqa: S603  # nosec B603
                                    timeout=20).returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                ok = False
            if ok:
                _SANDBOX = [exe, "-rn"]
    return _SANDBOX


def _run(args: list[str], cwd: Path, timeout: int = 180) -> tuple[int, str]:
    env = {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": str(cwd / "src"), "PYTHONDONTWRITEBYTECODE": "1",
           "HOME": str(cwd)}  # no secrets/env leak into product code
    try:
        p = subprocess.run(sandbox_prefix() + args, cwd=cwd, env=env, capture_output=True, text=True,  # noqa: S603  # nosec B603
                           timeout=timeout)
        return p.returncode, (p.stdout + p.stderr)[-3000:]
    except subprocess.TimeoutExpired:
        return 124, "timeout"


class PythonPackageBuilder(Builder):
    product_type = "python_package"
    keywords = frozenset({"library", "sdk", "python", "tool", "cli", "script"})
    unit_cost_usd = 0.001
    build_cost_usd = 0.0
    support_burden = 0.3
    default_price = 5.0
    automatic = False  # needs engineered source (human- or LLM-written) in catalog/

    def build(self, spec: ProductSpec, out: Path, ctx: dict) -> None:
        src = Path(spec.source_dir)
        for d in ("src", "tests"):
            if (src / d).exists():
                shutil.copytree(src / d, out / d, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        shutil.copyfile(src / "README.md", out / "README.md")
        deps = ", ".join(json.dumps(d) for d in spec.dependencies)
        (out / "pyproject.toml").write_text(f"""[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "{spec.slug}"
version = "{spec.version}"
description = {json.dumps(spec.description[:200])}
requires-python = ">=3.10"
dependencies = [{deps}]
license = {{ file = "LICENSE" }}

[tool.setuptools.packages.find]
where = ["src"]
""")

    def validate(self, spec: ProductSpec, out: Path, ctx: dict) -> list[GateResult]:
        res = []
        if (out / "tests").exists():
            code, log = _run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"], out)
            res.append(GateResult("functional_tests", code == 0, True, log.strip().splitlines()[-1] if log else "", 3.0))
        else:
            res.append(GateResult("functional_tests", False, True, "no tests shipped", 3.0))
        if spec.usage_example.strip():
            code, log = _run([sys.executable, "-c", spec.usage_example], out, 60)
            res.append(GateResult("usage_example_runs", code == 0 and "OK" in log, True, log.strip()[-300:], 2.0))
        else:
            res.append(GateResult("usage_example_runs", False, True, "no usage example", 2.0))
        if spec.api_handler:
            mod, fn = spec.api_handler.split(":")
            probe = (f"import json,{mod} as m\nh=getattr(m,{fn!r})\n"
                     f"r=h(json.loads({json.dumps(json.dumps(spec.api_example or {}))}))\njson.dumps(r)\n"
                     "e=h({})\njson.dumps(e)\nprint('OK')")
            code, log = _run([sys.executable, "-c", probe], out, 60)
            res.append(GateResult("api_contract", code == 0 and "OK" in log, True,
                                  "handler returns JSON for example and empty input" if code == 0 else log[-300:], 1.5))
        return res
