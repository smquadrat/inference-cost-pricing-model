"""Checks on randomly drawn deals, so the evidence does not rest on the three presets.

These are implementation and property checks, not validation against real deals. They show the
model behaves as its formulas and bounds say for any input in wide ranges:

1. Overage floor. At the floor rate, each added unit of usage earns exactly the target margin.
   Checked on every deal whose floor rate is quotable (0.5x to 3x list) and that has overage.
2. Usage direction. Each added unit earns 1 - support - unit cost / overage rate, so as usage
   grows margin moves steadily toward that incremental margin and never crosses it.
3. Search. Every package the search returns passes all four checks, keeps list prices and the
   platform fee, stays within the overage cap and costs no less than the analytic minimum.
   When it returns none, the deal's most profitable terms inside the bounds (no discount, no
   included pool, overage at the cap, each term) are tested and must fail too.
   Each package's margin, discount limit, overage floor and cap are also recomputed
   independently from its terms, without the model's pricing or approval functions.

Deals are drawn two ways: independently, and with correlation through a latent deal size
(bigger deals get more seats, deeper discounts, longer terms and higher CAC).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from model.economics import (
    CohortAssumptions,
    CostInputs,
    DealStatus,
    GuardrailPolicy,
    compute_unit_economics,
    evaluate_guardrails,
    overage_floor,
)
from model.search import DEFAULT_CUSHION, DEFAULT_OVERAGE_CAP, search_compliant_terms
from model.tiers import DealTerms

TERM_CHOICES = (12, 24, 36)


@dataclass(frozen=True)
class RobustnessSummary:
    deals: int
    correlated: bool
    cushion: float
    overage_cap: float
    floor_identity_checked: int
    floor_identity_max_error: float
    usage_direction_checked: int
    usage_direction_violations: int
    flagged: int
    search_found: int
    packages_failing_checks: int
    packages_changing_list_or_fee: int
    packages_above_cap: int
    packages_below_analytic: int
    independent_recompute_mismatches: int
    longer_term_cheapest: int
    within_one_pct_of_analytic: float
    none_floor_above_cap: int
    none_payback: int
    none_margin: int
    none_confirmed: int  # no-package cases where the most a deal can earn inside the bounds also fails


def draw_deal(rng: np.random.Generator, correlated: bool = False) -> tuple[DealTerms, CostInputs, CohortAssumptions]:
    size = rng.uniform(0, 1)  # latent deal size, used only when correlated

    def mix(lo: float, hi: float) -> float:
        u = rng.uniform(0, 1)
        if correlated:
            u = 0.6 * size + 0.4 * u
        return lo + (hi - lo) * u

    seats = int(round(mix(10, 2_000)))
    pool = float(round(rng.uniform(0.5, 10.0), 1))
    if correlated:
        term = 36 if size > 0.66 else (24 if size > 0.33 else 12)
    else:
        term = int(rng.choice(TERM_CHOICES))
    terms = DealTerms(
        base_platform_fee_monthly=float(round(rng.uniform(0, 20_000), -2)),
        committed_seats=seats,
        list_seat_price_monthly=float(round(rng.uniform(20, 200))),
        included_monthly_units=pool,
        included_units_basis="per_seat",
        actual_monthly_units=float(round(seats * pool * rng.uniform(0.3, 5.0))),
        overage_unit_price=float(round(rng.uniform(1, 20), 2)),
        overage_multiplier=float(round(rng.uniform(0.5, 3.0), 2)),
        enterprise_addon_monthly=float(round(rng.uniform(0, 10_000), -2)),
        contract_discount_pct=float(round(mix(0, 0.40), 2)),
        discount_applies_to_overage=bool(rng.uniform() < 0.2),
        contract_term_months=term,
    )
    in_share = float(round(rng.uniform(0.6, 0.95), 2))
    costs = CostInputs(
        input_token_share=in_share,
        output_token_share=round(1 - in_share, 6),
        input_cost_per_unit=float(round(rng.uniform(0.5, 6), 2)),
        output_cost_per_unit=float(round(rng.uniform(2, 30), 2)),
        prompt_cache_hit_rate=float(round(rng.uniform(0, 0.9), 2)),
        cache_discount_pct=float(round(rng.uniform(0.5, 0.95), 2)),
        fixed_infra_overhead_monthly=float(round(rng.uniform(0, 20_000), -2)),
        support_and_se_pct_of_acv=float(round(rng.uniform(0, 0.10), 3)),
        onboarding_cost_one_time=float(round(rng.uniform(0, 100_000), -3)),
        small_model_route_pct=float(round(rng.uniform(0, 0.9), 2)),
        small_input_cost_per_unit=float(round(rng.uniform(0.05, 0.5), 2)),
        small_output_cost_per_unit=float(round(rng.uniform(0.2, 2.0), 2)),
    )
    cohort = CohortAssumptions(cac=float(round(mix(20_000, 600_000), -3)), annual_usage_growth_pct=0.3)
    return terms, costs, cohort


def independent_check(t: DealTerms, c: CostInputs, policy: GuardrailPolicy, target: float, cap: float) -> bool:
    """Recompute margin, discount limit, overage floor and cap from a package's terms with plain arithmetic."""
    d = t.contract_discount_pct
    pool = t.included_monthly_units * t.committed_seats if t.included_units_basis == "per_seat" else t.included_monthly_units
    over_units = max(0.0, t.actual_monthly_units - pool)
    rate = t.overage_unit_price * t.overage_multiplier * ((1 - d) if t.discount_applies_to_overage else 1.0)
    addons = t.enterprise_addon_monthly * ((1 - d) if t.discount_applies_to_addons else 1.0)
    base = (t.base_platform_fee_monthly + t.committed_seats * t.list_seat_price_monthly) * (1 - d)
    revenue = 12 * (base + addons + over_units * rate)
    cache = 1 - c.prompt_cache_hit_rate * c.cache_discount_pct
    frontier = c.input_token_share * c.input_cost_per_unit * cache + c.output_token_share * c.output_cost_per_unit
    small = c.input_token_share * c.small_input_cost_per_unit * cache + c.output_token_share * c.small_output_cost_per_unit
    unit = (1 - c.small_model_route_pct) * frontier + c.small_model_route_pct * small
    cost = 12 * (t.actual_monthly_units * unit + c.fixed_infra_overhead_monthly) + c.support_and_se_pct_of_acv * revenue
    cost += c.onboarding_cost_one_time * 12 / t.contract_term_months
    margin = 1 - cost / revenue
    floor = unit / (1 - c.support_and_se_pct_of_acv - policy.target_gm_pct)
    limit = policy.max_standard_discount_pct + policy.term_discount_bonus_pct.get(t.contract_term_months, 0.0)
    ok = margin >= target - 1e-9 and d <= limit + 1e-9 and t.overage_multiplier <= cap + 1e-9
    if over_units > 0:
        ok = ok and rate >= floor - 1e-9
    return ok


def most_profitable_fails(
    terms: DealTerms, costs: CostInputs, policy: GuardrailPolicy, cohort: CohortAssumptions, target: float, cap: float
) -> bool:
    """True when the most a deal can earn inside the search bounds still fails a check at every term."""
    for term in TERM_CHOICES:
        best = terms.model_copy(
            update={
                "contract_term_months": term,
                "contract_discount_pct": 0.0,
                "included_monthly_units": 0.0,
                "overage_multiplier": cap if terms.overage_unit_price > 0 else terms.overage_multiplier,
            }
        )
        r = evaluate_guardrails(best, costs, policy, cohort)
        if r.status is DealStatus.COMPLIANT and r.economics.gross_margin_pct >= target - 1e-9:
            return False
    return True


def run_checks(
    n: int = 1_000,
    seed: int = 7,
    policy: GuardrailPolicy | None = None,
    correlated: bool = False,
    cushion: float = DEFAULT_CUSHION,
    overage_cap: float = DEFAULT_OVERAGE_CAP,
) -> RobustnessSummary:
    policy = policy or GuardrailPolicy()
    target = policy.target_gm_pct + cushion
    rng = np.random.default_rng(seed)
    floor_n = 0
    floor_err = 0.0
    dir_n = dir_bad = 0
    flagged = found = failing = changed = above_cap = below = mismatch = longer = 0
    none_floor = none_pay = none_margin = none_ok = 0
    gaps: list[float] = []
    for _ in range(n):
        terms, costs, cohort = draw_deal(rng, correlated)

        floor = overage_floor(costs, policy.target_gm_pct)
        if math.isfinite(floor) and terms.overage_unit_price > 0 and not terms.discount_applies_to_overage:
            m = floor / terms.overage_unit_price
            at_floor = terms.model_copy(update={"overage_multiplier": m}) if 0.5 <= m <= 3.0 else None
            if at_floor is not None and at_floor.overage_units > 0:
                floor_n += 1
                e1 = compute_unit_economics(at_floor, costs)
                more = at_floor.model_copy(update={"actual_monthly_units": at_floor.actual_monthly_units * 1.5})
                e2 = compute_unit_economics(more, costs)
                marginal = (e2.gross_profit - e1.gross_profit) / (e2.net_acv - e1.net_acv)
                floor_err = max(floor_err, abs(marginal - policy.target_gm_pct))

        if terms.overage_units > 0 and terms.net_overage_rate > 0:
            dir_n += 1
            margins = [
                compute_unit_economics(
                    terms.model_copy(update={"actual_monthly_units": terms.actual_monthly_units * k}), costs
                ).gross_margin_pct
                for k in (1.0, 1.5, 2.0, 3.0, 5.0)
            ]
            incremental = 1 - costs.support_and_se_pct_of_acv - costs.blended_cost_per_unit / terms.net_overage_rate
            steps = np.diff(margins)
            toward = steps <= 1e-12 if margins[0] >= incremental else steps >= -1e-12
            crossed = any((x - incremental) * (margins[0] - incremental) < -1e-12 for x in margins)
            if not toward.all() or crossed:
                dir_bad += 1

        result = evaluate_guardrails(terms, costs, policy, cohort)
        if result.status is DealStatus.COMPLIANT:
            continue
        flagged += 1
        sr = search_compliant_terms(terms, costs, policy, cohort, cushion=cushion, overage_cap=overage_cap)
        cand = sr.cheapest
        if cand is None:
            if most_profitable_fails(terms, costs, policy, cohort, target, overage_cap):
                none_ok += 1
            if sr.reason_none == "floor":
                none_floor += 1
            elif sr.reason_none == "payback":
                none_pay += 1
            else:
                none_margin += 1
            continue
        found += 1
        if cand.term > terms.contract_term_months:
            longer += 1
        if cand.result.status is not DealStatus.COMPLIANT:
            failing += 1
        t = cand.terms
        if (
            t.list_seat_price_monthly != terms.list_seat_price_monthly
            or t.overage_unit_price != terms.overage_unit_price
            or t.base_platform_fee_monthly != terms.base_platform_fee_monthly
        ):
            changed += 1
        if t.overage_multiplier > overage_cap + 1e-9:
            above_cap += 1
        if cand.net_acv < cand.analytic_min_acv - 0.01:
            below += 1
        if not independent_check(t, costs, policy, target, overage_cap):
            mismatch += 1
        gaps.append(cand.net_acv / cand.analytic_min_acv - 1)
    return RobustnessSummary(
        deals=n,
        correlated=correlated,
        cushion=cushion,
        overage_cap=overage_cap,
        floor_identity_checked=floor_n,
        floor_identity_max_error=floor_err,
        usage_direction_checked=dir_n,
        usage_direction_violations=dir_bad,
        flagged=flagged,
        search_found=found,
        packages_failing_checks=failing,
        packages_changing_list_or_fee=changed,
        packages_above_cap=above_cap,
        packages_below_analytic=below,
        independent_recompute_mismatches=mismatch,
        longer_term_cheapest=longer,
        within_one_pct_of_analytic=float(np.mean(np.array(gaps) <= 0.01)) if gaps else 0.0,
        none_floor_above_cap=none_floor,
        none_payback=none_pay,
        none_margin=none_margin,
        none_confirmed=none_ok,
    )


BONUS_SETTINGS: dict[str, dict[int, float]] = {
    "No term bonus": {12: 0.0, 24: 0.0, 36: 0.0},
    "Default (+5 / +10 points)": {12: 0.0, 24: 0.05, 36: 0.10},
    "Double (+10 / +20 points)": {12: 0.0, 24: 0.10, 36: 0.20},
}


def policy_sweep(n: int = 300, seed: int = 11) -> list[dict[str, float | str]]:
    """How the search's outcomes depend on policy design: the term bonus and the overage cap.

    For each setting, on the same random deals: deals outside policy, the share for which a
    package is found, and the share of found packages that use a longer term than the deal as drawn.
    """
    rows: list[dict[str, float | str]] = []
    for label, bonus in BONUS_SETTINGS.items():
        for cap in (1.5, 2.0, 3.0):
            s = run_checks(n=n, seed=seed, policy=GuardrailPolicy(term_discount_bonus_pct=bonus), overage_cap=cap)
            rows.append(
                {
                    "bonus": label,
                    "cap": cap,
                    "flagged": s.flagged,
                    "found_pct": s.search_found / s.flagged if s.flagged else 0.0,
                    "longer_term_pct": s.longer_term_cheapest / s.search_found if s.search_found else 0.0,
                }
            )
    return rows
