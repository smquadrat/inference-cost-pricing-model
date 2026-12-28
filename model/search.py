"""Search for the cheapest deal terms that clear every approval rule.

The fix sequence in ``recommend_fix`` follows a fixed negotiating order and can raise list
price. This search moves only terms a buyer negotiates: contract term, discount (up to the
term's limit), overage multiplier (from the floor-clearing level up to a cap, 2x list by
default) and the included pool. List prices and the platform fee never change. There is no
fallback beyond these bounds: if no package fits, the search says which bound stopped it.

For a given term, every cost except support scales with usage, not price, so the lowest
net ACV that reaches the margin bar has a closed form, ``required_net_acv`` at target plus
cushion. The search reports that analytic minimum next to the best package it finds on a grid
of quotable terms (whole-percent discounts, 0.05x overage steps, pool in 20% steps), so the two
can be compared, and names the constraint that keeps the package above the minimum.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from model.economics import (
    CohortAssumptions,
    CostInputs,
    DealStatus,
    GuardrailPolicy,
    GuardrailResult,
    compute_unit_economics,
    evaluate_guardrails,
    overage_floor,
    required_net_acv,
)
from model.tiers import MONTHS_PER_YEAR, DealTerms, format_currency, format_pct

TERMS: tuple[int, ...] = (12, 24, 36)
DEFAULT_CUSHION = 0.005
DEFAULT_OVERAGE_CAP = 2.0
POOL_FACTORS: tuple[float, ...] = (1.0, 0.8, 0.6, 0.4, 0.2, 0.0)
_EPS = 1e-9


@dataclass(frozen=True)
class Candidate:
    """One compliant package for one contract term."""

    terms: DealTerms
    result: GuardrailResult
    net_acv: float
    gross_margin_pct: float
    analytic_min_acv: float
    binding: str
    changes: list[str] = field(default_factory=list)

    @property
    def term(self) -> int:
        return self.terms.contract_term_months

    @property
    def total_contract_value(self) -> float:
        return self.net_acv * self.term / MONTHS_PER_YEAR

    @property
    def total_gross_profit(self) -> float:
        """Steady state over the term: no usage growth, price change or cost deflation."""
        return self.result.economics.gross_profit * self.term / MONTHS_PER_YEAR

    @property
    def gap_to_analytic(self) -> float:
        return self.net_acv - self.analytic_min_acv


@dataclass(frozen=True)
class SearchResult:
    """Cheapest compliant package per contract term, plus the analytic minimum."""

    base_acv: float
    target_gm_pct: float
    cushion: float
    overage_cap: float
    by_term: dict[int, Candidate | None]
    analytic_min: dict[int, float]
    reason_none: str  # why no package was found, "" when one was

    @property
    def candidates(self) -> list[Candidate]:
        return sorted((c for c in self.by_term.values() if c is not None), key=lambda c: c.net_acv)

    @property
    def cheapest(self) -> Candidate | None:
        found = self.candidates
        return found[0] if found else None

    def rise_pct(self, candidate: Candidate) -> float:
        return candidate.net_acv / self.base_acv - 1 if self.base_acv else 0.0


def _floor_to(x: float, step: float) -> float:
    return math.floor(round(x / step, 9)) * step


def _ceil_to(x: float, step: float) -> float:
    return math.ceil(round(x / step, 9)) * step


def describe_changes(before: DealTerms, after: DealTerms) -> list[str]:
    """Plain-language list of the terms that differ, in negotiating order."""
    out: list[str] = []
    if after.contract_term_months != before.contract_term_months:
        out.append(f"Contract term {before.contract_term_months} to {after.contract_term_months} months")
    if abs(after.contract_discount_pct - before.contract_discount_pct) > _EPS:
        out.append(f"Discount {format_pct(before.contract_discount_pct, 0)} to {format_pct(after.contract_discount_pct, 0)}")
    if abs(after.overage_multiplier - before.overage_multiplier) > _EPS:
        out.append(
            f"Overage {format_currency(before.list_overage_rate, 2)} to {format_currency(after.list_overage_rate, 2)} "
            f"per unit ({before.overage_multiplier:.2f}x to {after.overage_multiplier:.2f}x list)"
        )
    if abs(after.included_monthly_units - before.included_monthly_units) > _EPS:
        basis = " per seat" if after.included_units_basis == "per_seat" else ""
        out.append(
            f"Included usage {before.included_monthly_units:,.1f} to {after.included_monthly_units:,.1f} units a month{basis}"
        )
    return out


def _passes(result: GuardrailResult, target: float) -> bool:
    return result.status is DealStatus.COMPLIANT and result.economics.gross_margin_pct >= target - _EPS


def _floor_multiple(t: DealTerms, floor_rate: float, discount: float) -> float:
    """Lowest quotable overage multiple whose net rate clears the floor."""
    if t.overage_unit_price <= 0 or not math.isfinite(floor_rate):
        return math.inf
    disc_factor = (1 - discount) if t.discount_applies_to_overage else 1.0
    return max(0.5, _ceil_to(floor_rate / (t.overage_unit_price * max(_EPS, disc_factor)), 0.05))


def _binding(cand_terms: DealTerms, result: GuardrailResult, r_min: float, limit: float, floor_m: float, cap: float) -> str:
    """Name the constraint that keeps a package above the analytic minimum."""
    gap = result.economics.pricing.net_acv - r_min
    p = result.economics.pricing
    discount_step = (p.list_platform_monthly + p.list_seat_monthly) * MONTHS_PER_YEAR * 0.01
    overage_step = cand_terms.overage_units * cand_terms.overage_unit_price * MONTHS_PER_YEAR * 0.05
    step = max(discount_step, overage_step)
    if gap <= step + 0.01:
        return "Quotable steps (whole-percent discount, 0.05x overage)"
    if abs(cand_terms.contract_discount_pct - limit) < _EPS:
        return f"Discount limit ({format_pct(limit, 0)} at this term)"
    if abs(cand_terms.overage_multiplier - floor_m) < _EPS:
        return "Overage floor"
    if abs(cand_terms.overage_multiplier - cap) < _EPS:
        return f"Overage cap ({cap:g}x list)"
    if cand_terms.contract_discount_pct < _EPS:
        return "No discount left to give back"
    return "Payback or another check"


def _best_for_term(
    terms: DealTerms,
    costs: CostInputs,
    policy: GuardrailPolicy,
    cohort: CohortAssumptions | None,
    term: int,
    target: float,
    cap: float,
) -> tuple[Candidate | None, float, str]:
    """Best package for one term, the analytic minimum, and why none was found ("" if one was)."""
    base = terms.model_copy(update={"contract_term_months": term})
    econ = compute_unit_economics(base, costs)
    r_min = required_net_acv(econ, costs.support_and_se_pct_of_acv, target)
    if not math.isfinite(r_min):
        return None, r_min, "margin"

    limit = policy.standard_discount_limit(term)
    floor_rate = overage_floor(costs, policy.target_gm_pct)
    options: list[tuple[float, DealTerms, float]] = []
    floor_blocked = False

    pools = POOL_FACTORS if base.overage_unit_price > 0 else (1.0,)
    for factor in pools:
        pool = _floor_to(base.included_monthly_units * factor, 0.1 if base.included_units_basis == "per_seat" else 100.0)
        t_pool = base.model_copy(update={"included_monthly_units": pool})
        if t_pool.overage_units > 0 and t_pool.overage_unit_price > 0:
            # Lowest multiple that can clear the floor. When the discount reaches overage, that is at no
            # discount; each multiple below then caps the discount so the net rate stays at the floor.
            lo = _floor_multiple(t_pool, floor_rate, 0.0)
            if lo > cap + _EPS:
                floor_blocked = True
                continue
            steps = int(math.floor((cap - lo) / 0.05 + 1e-9)) + 1
            mults = [round(lo + 0.05 * i, 2) for i in range(max(0, steps))]
            if not mults or mults[-1] < cap - _EPS:
                mults.append(round(cap, 4))  # the cap itself, so a package at the cap is never missed
            mults = [min(m, cap) for m in mults]
        else:
            # No overage at this pool: the rate earns nothing, but the quote still stays within the cap.
            lo = math.inf
            mults = [min(t_pool.overage_multiplier, cap)]
        for m in mults:
            t_m = t_pool.model_copy(update={"overage_multiplier": m})
            p = compute_unit_economics(t_m.model_copy(update={"contract_discount_pct": 0.0}), costs).pricing
            discountable = (p.list_platform_monthly + p.list_seat_monthly) * MONTHS_PER_YEAR
            fixed = p.list_addon_monthly * MONTHS_PER_YEAR
            over = p.list_overage_monthly * MONTHS_PER_YEAR
            if t_m.discount_applies_to_overage:
                discountable += over
            else:
                fixed += over
            if t_m.discount_applies_to_addons:
                discountable += p.list_addon_monthly * MONTHS_PER_YEAR
                fixed -= p.list_addon_monthly * MONTHS_PER_YEAR
            if discountable > 0:
                d = min(limit, _floor_to(1 - (r_min - fixed) / discountable, 0.01))
            else:
                d = min(limit, base.contract_discount_pct)
            if t_m.discount_applies_to_overage and t_m.overage_units > 0 and t_m.list_overage_rate > 0:
                d = min(d, _floor_to(1 - floor_rate / t_m.list_overage_rate, 0.01))
            if d < 0:
                continue
            t_d = t_m.model_copy(update={"contract_discount_pct": round(d, 4)})
            acv = compute_unit_economics(t_d, costs).pricing.net_acv
            if acv >= r_min - 0.01:
                options.append((acv, t_d, lo))

    if base.overage_unit_price <= 0 and base.overage_units > 0 and floor_rate > 0:
        # Usage past the pool is free, so the overage check fails at any discount, pool cut or multiple.
        return None, r_min, "no_rate"
    if not options:
        return None, r_min, "floor" if floor_blocked else "margin"

    # Cheapest first; the first package that passes every check (payback included) wins.
    payback_skipped = False
    first: tuple[float, DealTerms, float] | None = None
    for opt in sorted(options, key=lambda o: o[0]):
        result = evaluate_guardrails(opt[1], costs, policy, cohort)
        if _passes(result, target):
            first = opt
            break
        payback_skipped = payback_skipped or any(
            c.code == "PAY-01" and c.status is not DealStatus.COMPLIANT for c in result.checks
        )

    picks: list[tuple[float, DealTerms, float]] = [first] if first is not None else []
    if payback_skipped:
        # Cheaper packages reach the margin bar but miss payback. Payback improves with gross
        # profit, so for each package find the smallest discount cut (whole percents) that clears it.
        # A discount cut only raises the price, so options already dearer than the best so far are skipped.
        best_acv = first[0] if first is not None else math.inf
        for acv0, cand_terms, lo in sorted(options, key=lambda o: o[0]):
            if acv0 >= best_acv:
                break
            hi_d = int(round(cand_terms.contract_discount_pct * 100))
            no_discount = cand_terms.model_copy(update={"contract_discount_pct": 0.0})
            if not _passes(evaluate_guardrails(no_discount, costs, policy, cohort), target):
                continue
            lo_d = 0  # passes at lo_d; find the largest passing discount below hi_d
            while hi_d - lo_d > 1:
                mid = (lo_d + hi_d) // 2
                t_mid = cand_terms.model_copy(update={"contract_discount_pct": mid / 100})
                if _passes(evaluate_guardrails(t_mid, costs, policy, cohort), target):
                    lo_d = mid
                else:
                    hi_d = mid
            t_fix = cand_terms.model_copy(update={"contract_discount_pct": lo_d / 100})
            acv_fix = compute_unit_economics(t_fix, costs).pricing.net_acv
            picks.append((acv_fix, t_fix, lo))
            best_acv = min(best_acv, acv_fix)
    if not picks:
        return None, r_min, "payback" if payback_skipped else "margin"

    _acv, cand_terms, lo = min(picks, key=lambda o: o[0])
    found = DealTerms.model_validate(cand_terms.model_dump())
    result = evaluate_guardrails(found, costs, policy, cohort)
    return (
        Candidate(
            terms=found,
            result=result,
            net_acv=result.economics.pricing.net_acv,
            gross_margin_pct=result.economics.gross_margin_pct,
            analytic_min_acv=r_min,
            binding="CAC payback" if payback_skipped else _binding(found, result, r_min, limit, lo, cap),
            changes=describe_changes(terms, found),
        ),
        r_min,
        "",
    )


REASON_ORDER = ("no_rate", "floor", "payback", "margin")


def search_compliant_terms(
    terms: DealTerms,
    costs: CostInputs,
    policy: GuardrailPolicy | None = None,
    cohort: CohortAssumptions | None = None,
    cushion: float = DEFAULT_CUSHION,
    overage_cap: float = DEFAULT_OVERAGE_CAP,
    term_options: tuple[int, ...] = TERMS,
) -> SearchResult:
    """Cheapest compliant package for each contract term, holding list prices and the platform fee fixed.

    When no term yields a package, ``reason_none`` names what stopped the search:
    "no_rate" (the list overage rate is zero while usage runs past the pool), "floor" (the
    overage floor needs more than the cap), "payback" (packages clear margin but
    not payback at this CAC) or "margin" (margin cannot reach the bar within the discount limit
    and the cap).
    """
    policy = policy or GuardrailPolicy()
    target = policy.target_gm_pct + cushion
    by_term: dict[int, Candidate | None] = {}
    analytic: dict[int, float] = {}
    reasons: list[str] = []
    for term in term_options:
        cand, r_min, why = _best_for_term(terms, costs, policy, cohort, term, target, overage_cap)
        by_term[term] = cand
        analytic[term] = r_min
        if why:
            reasons.append(why)
    base_acv = compute_unit_economics(terms, costs).pricing.net_acv
    found_any = any(c is not None for c in by_term.values())
    reason = "" if found_any else next((r for r in REASON_ORDER if r in reasons), "margin")
    return SearchResult(
        base_acv=base_acv,
        target_gm_pct=target,
        cushion=cushion,
        overage_cap=overage_cap,
        by_term=by_term,
        analytic_min=analytic,
        reason_none=reason,
    )


# --------------------------------------------------------------------------
# Single-lever changes, for the "nearest flip" line
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class LeverTest:
    """One deal term changed on its own, and the checks still failing after it."""

    lever: str
    description: str
    terms: DealTerms
    failing: list[str]
    clears: bool


def overage_needed(
    terms: DealTerms,
    costs: CostInputs,
    policy: GuardrailPolicy | None = None,
    cushion: float = DEFAULT_CUSHION,
) -> float | None:
    """Overage multiple (to 0.05x) that alone clears the floor and lifts margin to target plus cushion.

    None when the deal has no overage at current usage, so the overage rate cannot move margin.
    """
    policy = policy or GuardrailPolicy()
    if terms.overage_units <= 0 or terms.overage_unit_price <= 0:
        return None
    target = policy.target_gm_pct + cushion
    econ = compute_unit_economics(terms, costs)
    r_min = required_net_acv(econ, costs.support_and_se_pct_of_acv, target)
    p = econ.pricing
    disc_factor = (1 - terms.contract_discount_pct) if terms.discount_applies_to_overage else 1.0
    need_m = overage_floor(costs, policy.target_gm_pct) / (terms.overage_unit_price * disc_factor)
    if math.isfinite(r_min):
        per_mult = terms.overage_units * MONTHS_PER_YEAR * terms.overage_unit_price * disc_factor
        need_m = max(need_m, (r_min - (p.net_acv - p.overage_arr)) / per_mult)
    if not math.isfinite(need_m):
        return None  # no overage price earns the target (support share plus target reach 100%)
    return _ceil_to(need_m, 0.05)


def single_lever_tests(
    terms: DealTerms,
    costs: CostInputs,
    policy: GuardrailPolicy | None = None,
    cohort: CohortAssumptions | None = None,
    cushion: float = DEFAULT_CUSHION,
    overage_cap: float = DEFAULT_OVERAGE_CAP,
) -> list[LeverTest]:
    """Change each negotiable term alone, as far as needed or allowed, and re-test.

    Margin is held to target plus cushion and overage to the cap, the same bars as the search.
    """
    policy = policy or GuardrailPolicy()
    target = policy.target_gm_pct + cushion
    trials: list[tuple[str, str, DealTerms]] = []

    for term in TERMS:
        if term > terms.contract_term_months:
            trials.append(("term", f"a {term}-month term", terms.model_copy(update={"contract_term_months": term})))

    limit = policy.standard_discount_limit(terms.contract_term_months)
    if terms.contract_discount_pct > limit + _EPS:
        t = terms.model_copy(update={"contract_discount_pct": limit})
        trials.append(("discount", f"a {format_pct(limit, 0)} discount", t))

    m = overage_needed(terms, costs, policy, cushion)
    if m is not None and terms.overage_multiplier + _EPS < m <= overage_cap + _EPS:
        t = terms.model_copy(update={"overage_multiplier": m})
        trials.append(("overage", f"overage at {format_currency(t.list_overage_rate, 2)} per unit ({m:.2f}x list)", t))

    out: list[LeverTest] = []
    for lever, desc, t in trials:
        r = evaluate_guardrails(t, costs, policy, cohort)
        failing = [c.code for c in r.checks if c.status is not DealStatus.COMPLIANT]
        if r.economics.gross_margin_pct < target - _EPS and "GM-01" not in failing:
            failing = ["GM-01", *failing]
        out.append(LeverTest(lever=lever, description=desc, terms=t, failing=failing, clears=not failing))
    return out
