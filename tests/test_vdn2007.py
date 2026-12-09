"""The published hexagonal-to-cluster construction (checks/_shared/vdn2007.py) and its check."""

from __future__ import annotations

import pytest

from checks._shared import vdn2007 as vdn
from checks.numerical import vdn2007_hexagonal as check


def test_the_rule_reproduces_every_vertex_of_figure_2c():
    ks, rs = vdn.FIGURE_WINDOW
    seen = 0
    for r in rs:
        for k in ks:
            if (k + r) % 2 == 0 or (k, r) in vdn.FIGURE_HIDDEN:
                continue
            marker = vdn.FIGURE_2C.get(r, {}).get(k)
            got = vdn.role(k, r)
            if marker is not None:
                assert got == vdn.ROLE_NAME[marker], (k, r)
            else:
                assert got in ("b", "out"), (k, r, got)       # unmarked: deleted in (b) or an output
            seen += 1
    assert seen == 92 and sum(len(v) for v in vdn.FIGURE_2C.values()) == 59


def test_each_output_cell_has_the_published_counts():
    counts = {}
    for k in range(0, 16):
        for r in range(0, 16):
            if (k + r) % 2 == 1:
                counts[vdn.role(k, r)] = counts.get(vdn.role(k, r), 0) + 1
    per_cell = {name: n / (128 / 8) for name, n in counts.items()}    # 128 vertices = 16 cells of 8
    assert per_cell == {"b": 2, "red": 2, "green": 2, "cyan": 1, "out": 1}


def test_the_check_passes_and_reports_the_counts():
    stim = pytest.importorskip("stim")  # noqa: F841
    r = check.run(None, {"max_side": 4, "stim_max_side": 2, "orders": 1}, None)
    assert r.outcome == "pass", r.summary
    per = {(row["a"], row["b"]): row["per_qubit"] for row in r.evidence["sizes"]}
    assert per[1, 1] == 19 and per[2, 2] == 17.25 and r.evidence["bulk_sites_per_qubit"] == 16


def test_a_misread_figure_fails(monkeypatch):
    keys = {name: set(v) for name, v in vdn._KEYS.items()}
    keys["green"].discard((3, 7))
    keys["out"].add((3, 7))                     # read one green square as unmarked
    monkeypatch.setattr(vdn, "_KEYS", keys)
    r = check.run(None, {"max_side": 3, "stim_max_side": 0, "orders": 0}, None)
    assert r.outcome == "fail" and "grid" in r.summary
