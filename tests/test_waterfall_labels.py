"""Waterfall labels a reader can add up: one unit per chart and totals that match the steps shown before them."""

from __future__ import annotations

import random
import re

import pytest

pytest.importorskip("plotly")  # the theme module draws charts; the model-only job runs without it
from ui.theme import waterfall_labels  # noqa: E402


def _num(label: str) -> float:
    t = label.replace("−", "-").replace("+", "").replace("$", "").replace(",", "")
    mult = 1e6 if t.endswith("M") else 1e3 if t.endswith("K") else 1.0
    return float(t.rstrip("MK")) * mult


def test_document_savings_add_up() -> None:
    # Keying 1,189,600, review -133,700, setup -6,600: in mixed units these showed $1.19M - $134K - $7K = $1.05M.
    labels = waterfall_labels([1_189_600, -133_700, -6_600, 1_049_300], ["relative", "relative", "relative", "total"])
    assert labels == ["$1,190K", "−$134K", "−$7K", "$1,049K"]


def test_random_waterfalls_always_add_up() -> None:
    rng = random.Random(7)
    for _ in range(2000):
        steps = [rng.uniform(-400_000, 900_000) for _ in range(rng.randint(2, 6))]
        start = rng.uniform(0, 3_000_000)
        values = [start, *steps, start + sum(steps)]
        measures = ["absolute", *["relative"] * len(steps), "total"]
        labels = waterfall_labels(values, measures)
        units = {re.sub(r"[^KM]", "", lab) for lab in labels}
        assert len(units) == 1  # one unit for the whole chart
        shown = [_num(lab) for lab in labels]
        assert abs(sum(shown[:-1]) - shown[-1]) < 1e-6 * max(1.0, abs(shown[-1]))


def test_subtotal_is_never_changed_by_a_later_segment() -> None:
    # From a round-4 review: the gross-profit reconciliation used to move net contract value from $80K to $81K.
    labels = waterfall_labels(
        [100_250, -19_760, 80_490, -9_900, -9_900, -9_900, -9_900, 40_890],
        ["absolute", "relative", "total", "relative", "relative", "relative", "relative", "total"],
    )
    shown = [_num(lab) for lab in labels]
    assert shown[0] + shown[1] == shown[2] == 80_000
    assert abs(shown[2] + sum(shown[3:7]) - shown[7]) < 1e-6


def test_random_waterfalls_with_a_subtotal_add_up() -> None:
    rng = random.Random(11)
    for _ in range(5000):
        start = rng.uniform(50_000, 2_000_000)
        cuts = [-rng.uniform(0, start * 0.3) for _ in range(rng.randint(1, 3))]
        sub = start + sum(cuts)
        costs = [-rng.uniform(0, sub * 0.3) for _ in range(rng.randint(1, 5))]
        values = [start, *cuts, sub, *costs, sub + sum(costs)]
        measures = ["absolute", *["relative"] * len(cuts), "total", *["relative"] * len(costs), "total"]
        shown = [_num(lab) for lab in waterfall_labels(values, measures)]
        k = 1 + len(cuts)
        assert abs(shown[0] + sum(shown[1:k]) - shown[k]) < 1e-6 * max(1.0, shown[k])
        assert abs(shown[k] + sum(shown[k + 1 : -1]) - shown[-1]) < 1e-6 * max(1.0, abs(shown[-1]))
