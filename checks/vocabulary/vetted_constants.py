"""
vocabulary/vetted_constants — every constant in the Lean statement comes from core Lean or a vetted node.

What it checks
    That the statement of the node's Lean theorem (its type, not its proof) uses only constants from core Lean
    (an Init.* module), from the trusted libraries of dag/suites/policy.yaml (vocabulary.trusted_modules:
    Mathlib, general mathematics), or from the Lean names of definition and assumption nodes. A statement that passes
    inherits most of its faithfulness from those definitions, which a person reviews once.

How it works
    1. Inspects the node's declaration (checks/_shared/lean.py) and lists the constants in its type.
    2. Skips those from Init.* modules and the trusted libraries' modules.
    3. Looks up the node that owns each remaining constant (longest matching Lean name or namespace), keeping
       only definition and assumption nodes.

Parameters
    own_definitions   true to accept definitions the theorem makes itself, in its own Lean namespace (or the
                      namespace of the theorem it is a stronger variant of). They are listed, and the check then
                      grants nothing: the statement's faithfulness stays "unreviewed" until a person vets them
                      (a review of the statement, or moving them into definition nodes).

Passes when
    Every constant is from core Lean or a definition or assumption node; the evidence lists which nodes. With
    own_definitions, constants from the theorem's own namespace are also accepted and listed under "own"; such a
    pass does not count as faithfulness evidence (dagtool/status.py).

Fails when
    The declaration is missing, or some constant belongs to no definition or assumption node (an unvetted
    word in the statement), and, with own_definitions, not to the theorem's own namespace either.

Grants
    tested (faithfulness): the statement is written in reviewed vocabulary. Nothing when it relied on the
    theorem's own definitions.

Example
    - test: vocabulary/vetted_constants
    - test: vocabulary/vetted_constants
      params: {own_definitions: true}
"""

from __future__ import annotations

from checks._framework import Result
from checks._shared.lean import LeanUnavailable, inspect, node_prefixes, owner

PARAMS = {"own_definitions": {"type": "boolean"}}
REQUIRED = []


def applies_to(node):
    return bool(node.lean_decl)


def run(node, params, ctx):
    try:
        info = inspect(ctx).get(node.lean_decl)
    except LeanUnavailable as e:
        return Result("error", summary=str(e))
    if info is None or info.get("missing"):
        return Result("fail", summary=f"{node.lean_decl} not found")
    prefixes = {p: nid for p, nid in node_prefixes(ctx.dag).items()
                if ctx.dag.nodes[nid].kind in ("definition", "assumption")}
    spaces = own_namespaces(node, ctx.dag) if params.get("own_definitions") else []
    used, unvetted, own = {}, [], []
    trusted = trusted_modules(ctx)
    for c in info["type_consts"]:
        if any(c["module"] == m or c["module"].startswith(m + ".") for m in trusted):
            continue
        nid = owner(c["name"], prefixes)
        if nid is not None:
            used.setdefault(nid, []).append(c["name"])
        elif any(c["name"].startswith(ns + ".") for ns in spaces):
            own.append(c["name"])
        else:
            unvetted.append(c["name"])
    ev = {"vetted_nodes": {k: sorted(v) for k, v in used.items()}, "unvetted": sorted(unvetted), "own": sorted(own)}
    if unvetted:
        return Result("fail", summary=f"statement uses unvetted constants: {', '.join(sorted(unvetted))}", evidence=ev)
    if own:
        return Result("pass", summary=f"statement uses {len(own)} definition(s) of its own that no one has vetted yet "
                                      f"({', '.join(n.rsplit('.', 1)[-1] for n in sorted(own))}): faithfulness not "
                                      f"tested", evidence=ev)
    return Result("pass", summary=f"statement uses only core Lean and {len(used)} vetted node(s): "
                                  f"{', '.join(sorted(used)) or 'none'}", evidence=ev)


def trusted_modules(ctx) -> tuple[str, ...]:
    """Module prefixes whose constants count as vocabulary as they are: Init always, plus the policy's list."""
    import yaml
    root = getattr(ctx, "root", None) or getattr(ctx.dag, "root", None)
    try:
        policy = yaml.safe_load((root / "dag" / "suites" / "policy.yaml").read_text(encoding="utf-8")) or {}
    except (OSError, TypeError, AttributeError):
        policy = {}
    return tuple(dict.fromkeys(["Init"] + list((policy.get("vocabulary") or {}).get("trusted_modules") or [])))


def own_namespaces(node, dag) -> list[str]:
    """The Lean namespaces whose definitions count as the theorem's own: its declaration's namespace and, for a
    stronger variant, the namespace of the theorem it is a variant of."""
    out = []
    for n in [node] + [dag.nodes[e.src] for e in dag.edges if e.dst == node.id and e.kind == "variant_of"
                       and e.src in dag.nodes]:
        if n.lean_decl and "." in n.lean_decl:
            out.append(n.lean_decl.rsplit(".", 1)[0])
    return out
