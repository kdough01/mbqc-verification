"""
_formal.py — run the formal/ Lean project (Lean 4.35, Mathlib, Physlib, DeepMind's comparator) for lean/comparator.

formal/ is a separate Lake project from lean/: its toolchain, Mathlib and the formal-quantum-computation package
(which provides `lake comparator`) are pinned in formal/lean-toolchain, formal/lakefile.toml and
formal/lake-manifest.json. Builds are cached per run in ctx.cache, like checks/_shared/lean.py does for lean/.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from checks._shared.lean import STANDARD_AXIOMS, lake

AXIOMS_LINE = re.compile(r"'([^']+)' depends on axioms: \[([^\]]*)\]")
NO_AXIOMS_LINE = re.compile(r"'([^']+)' does not depend on any axioms")
OKAY = "Your solution is okay"


def _run(args: list[str], cwd: Path, timeout: int = 3600) -> subprocess.CompletedProcess:
    env = dict(os.environ, ELAN_NO_OVERRIDE_NOTICE="1")
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env)


def project_dir(ctx, project: str) -> Path:
    root = (ctx.root / project).resolve()
    if not (root / "lakefile.toml").exists() and not (root / "lakefile.lean").exists():
        raise FileNotFoundError(f"{project}/ is not a Lake project (no lakefile)")
    return root


def read_config(root: Path, config: str) -> dict:
    cfg = json.loads((root / config).read_text(encoding="utf-8"))
    for key in ("challenge_module", "solution_module", "theorem_names", "permitted_axioms", "allow_disproofs"):
        if key not in cfg:
            raise ValueError(f"{config} has no `{key}`")
    return cfg


def config_problems(cfg: dict) -> list[str]:
    """Settings under which a comparator pass would not mean 'proved from standard axioms'."""
    out = []
    extra = sorted(set(cfg["permitted_axioms"]) - STANDARD_AXIOMS)
    if extra:
        out.append("the configuration permits non-standard axioms: " + ", ".join(extra))
    if cfg["allow_disproofs"]:
        out.append("the configuration allows disproofs (a hole could be filled with a bad definition)")
    if not cfg["theorem_names"]:
        out.append("the configuration lists no theorems")
    if cfg["solution_module"] == cfg["challenge_module"]:
        out.append("the solution module is the challenge module itself (no solution yet)")
    return out


def build(ctx, root: Path, target: str) -> dict:
    """`lake build <target>` in the project, cached for the run."""
    key = ("formal_build", str(root), target)
    if key not in ctx.cache:
        p = _run([lake(), "build", target], root)
        ctx.cache[key] = {"ok": p.returncode == 0, "log": (p.stdout + p.stderr)[-4000:]}
    return ctx.cache[key]


def print_axioms(root: Path, module: str, names: list[str]) -> dict[str, list[str] | None]:
    """{theorem: the axioms `#print axioms` lists for it, or None if Lean printed nothing for it}."""
    src = "\n".join([f"import {module}"] + [f"#print axioms {n}" for n in names]) + "\n"
    with tempfile.NamedTemporaryFile("w", suffix=".lean", dir=root, delete=False, encoding="utf-8") as f:
        f.write(src)
        tmp = Path(f.name)
    try:
        p = _run([lake(), "env", "lean", tmp.name], root, timeout=1800)
    finally:
        tmp.unlink(missing_ok=True)
    out = p.stdout + p.stderr
    if p.returncode != 0:
        raise RuntimeError("#print axioms failed:\n" + out[-3000:])
    found: dict[str, list[str] | None] = {n: None for n in names}
    for line in out.splitlines():
        if m := AXIOMS_LINE.search(line):
            found[m.group(1)] = sorted(a.strip() for a in m.group(2).split(",") if a.strip())
        elif m := NO_AXIOMS_LINE.search(line):
            found[m.group(1)] = []
    return found


def check_facts(root: Path, module: str, facts: list[str]) -> list[str]:
    """The facts that do not hold by `intros; rfl` with `module` imported (each in its own file)."""
    wrong = []
    for fact in facts:
        src = f"import {module}\n\nexample : {fact} := by\n  intros\n  rfl\n"
        with tempfile.NamedTemporaryFile("w", suffix=".lean", dir=root, delete=False, encoding="utf-8") as f:
            f.write(src)
            tmp = Path(f.name)
        try:
            p = _run([lake(), "env", "lean", tmp.name], root, timeout=1800)
        finally:
            tmp.unlink(missing_ok=True)
        if p.returncode != 0 or ": error" in (p.stdout + p.stderr):
            wrong.append(fact)
    return wrong


def sandbox_works() -> bool:
    """Whether bubblewrap can start a sandbox here (some CI kernels forbid unprivileged user namespaces)."""
    if os.environ.get("MBQC_COMPARATOR_SANDBOX", "auto") == "off" or not shutil.which("bwrap"):
        return False
    try:
        return subprocess.run(["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "true"],
                              capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def comparator(root: Path, config: str, solution: str | None = None) -> tuple[bool, bool, str]:
    """(passed, sandboxed, output) of `lake comparator --config <config>`, with the configuration's solution module
    replaced by `solution` when given (a further proof of the same frozen statement; the copy is removed after)."""
    sandboxed = sandbox_works()
    cfg_path, tmp = root / config, None
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    if solution and solution != cfg["solution_module"]:
        tmp = cfg_path.with_name(f".{cfg_path.stem}.{solution.rsplit('.', 1)[-1]}.json")
        tmp.write_text(json.dumps(cfg | {"solution_module": solution}, indent=2), encoding="utf-8")
        config = tmp.relative_to(root).as_posix()
    try:
        args = [lake(), "comparator", "--config", config] + ([] if sandboxed else ["--inadvisably-no-sandbox"])
        p = _run(args, root)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    out = p.stdout + p.stderr
    return p.returncode == 0 and OKAY in out, sandboxed, out


def module_file(root: Path, project: str, module: str) -> str | None:
    """The repository path of a module's file in the project, if it exists."""
    rel = Path(*module.split(".")).with_suffix(".lean")
    return f"{project}/{rel.as_posix()}" if (root / rel).exists() else None


def pins(root: Path) -> dict:
    """The toolchain and the pinned revisions of the packages, for the evidence."""
    out = {"toolchain": (root / "lean-toolchain").read_text(encoding="utf-8").strip()}
    manifest = root / "lake-manifest.json"
    if manifest.exists():
        for pkg in json.loads(manifest.read_text(encoding="utf-8")).get("packages", []):
            name = str(pkg.get("name", "")).strip("«»")
            if name in ("formal-quantum-computation", "mathlib", "physlib"):
                out[name] = pkg.get("rev")
    return out
