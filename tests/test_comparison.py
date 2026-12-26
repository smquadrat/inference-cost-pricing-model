"""The comparison with a discount-only approval rule is reproducible and internally consistent."""

from __future__ import annotations

from pathlib import Path

import pytest

from model import load_scenarios
from model.comparison import deal_grid, search_grid, summarize, summarize_search
from model.narrative import SEARCH_EVIDENCE

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def summary():
    return summarize(deal_grid(load_scenarios(ROOT / "scenarios")))


def test_grid_size(summary):
    # 3 presets x 9 discounts x 6 usage levels x 5 overage prices x 3 terms
    assert summary.deals == 2_430
    assert summary.rule_approved_pct == pytest.approx(2 / 3)


def test_published_figures(summary):
    # Figures quoted in the README. Update the README in the same commit if these move.
    assert round(summary.rule_approved_below_target_pct, 3) == 0.437
    assert round(summary.rule_approved_below_target_at_2x_pct, 3) == 0.508
    assert round(summary.rule_approved_below_floor_pct, 3) == 0.006
    assert round(summary.rule_approved_below_floor_at_2x_pct, 3) == 0.027
    assert round(summary.rule_fix_clears_pct, 3) == 0.116
    assert round(summary.engine_fix_clears_pct, 3) == 0.833
    assert round(summary.engine_fix_median_price_change_pct, 3) == 0.134


def test_every_deal_the_engine_fix_leaves_open_is_a_payback_breach(summary):
    # The fix has no lever for CAC payback; everything else it is aimed at, it clears.
    assert summary.engine_fix_clears_pct + summary.engine_fix_left_payback_pct == pytest.approx(1.0)


@pytest.fixture(scope="module")
def search_summary():
    return summarize_search(search_grid(load_scenarios(ROOT / "scenarios")))


def test_search_against_fixed_sequence(search_summary, summary):
    # Figures quoted in the app's evidence strip and the README. Update model/narrative.py too if these move.
    assert search_summary.flagged == summary.flagged
    assert search_summary.flagged == SEARCH_EVIDENCE["flagged"]
    assert round(search_summary.search_clears_pct, 3) == SEARCH_EVIDENCE["search_clears"]
    assert round(search_summary.search_median_price_change_pct, 3) == SEARCH_EVIDENCE["search_rise"]
    assert round(search_summary.fix_median_price_change_pct, 3) == SEARCH_EVIDENCE["fix_rise"]
    assert round(summary.rule_fix_clears_pct, 3) == SEARCH_EVIDENCE["cap_clears"]
    assert search_summary.fix_clears_pct == pytest.approx(summary.engine_fix_clears_pct)
    assert round(search_summary.fix_clears_pct, 3) == SEARCH_EVIDENCE["fix_clears"]
