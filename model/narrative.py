"""Generated copy for the app: the result line, the nearest flip, Try this and the approval memo.

Every number in these strings comes from the model results passed in. The memo is built from the
same objects as the first screen, so the two cannot disagree. Tests check that each figure matches
the model and that the copy changes with the inputs.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from model.economics import (
    CohortAssumptions,
    CostInputs,
    DealStatus,
    GuardrailPolicy,
    GuardrailResult,
    evaluate_guardrails,
)
from model.search import LeverTest, SearchResult, overage_needed
from model.tiers import DealTerms, format_currency, format_pct

CHECK_NAMES = {
    "GM-01": "gross margin",
    "DSC-01": "the discount",
    "PAY-01": "CAC payback",
    "OVG-01": "the overage floor",
}
COUNT_WORDS = {1: "One", 2: "Two", 3: "Three", 4: "All four"}
# Short approver labels, shared by the first screen, the approval matrix and the memo.
APPROVER_SHORT = {
    DealStatus.COMPLIANT: "AE self-approves",
    DealStatus.REVIEW: "Deal desk",
    DealStatus.BLOCKED: "VP Finance",
}


def money(x: float) -> str:
    """$414K, $1.90M: rounded for the first screen."""
    sign = "-" if x < 0 else ""
    v = abs(x)
    if v >= 1_000_000:
        return f"{sign}${v / 1_000_000:.2f}M"
    if v >= 1_000:
        return f"{sign}${v / 1_000:,.0f}K"
    return f"{sign}${v:,.0f}"


def pct1(x: float) -> str:
    return f"{x * 100:.1f}%"


def pct0(x: float) -> str:
    return f"{x * 100:.0f}%"


def pctr(x: float) -> str:
    """A policy threshold: whole percent, or one decimal when it is not whole, so 75.5% never reads as 76%."""
    v = round(x * 100, 6)
    return f"{v:.0f}%" if v == int(v) else f"{v:.1f}%"


def join_and(items: list[str]) -> str:
    """a, b and c (no comma before 'and')."""
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


@dataclass(frozen=True)
class ResultLine:
    chip: str
    tone: str  # "breach", "ok" or "edge"
    sentence: str
    detail: str = ""  # a further sentence shown on wider screens and in the memo

    @property
    def full(self) -> str:
        return f"{self.sentence} {self.detail}".strip()


def _check_phrase(code: str, terms: DealTerms, result: GuardrailResult, policy: GuardrailPolicy) -> str:
    e = result.economics
    if code == "GM-01":
        gm = e.gross_margin_pct
        if gm < policy.floor_gm_pct:
            return f"gross margin is {pct1(gm)}, under the {pctr(policy.floor_gm_pct)} floor"
        return f"gross margin is {pct1(gm)} against a {pctr(policy.target_gm_pct)} target"
    if code == "DSC-01":
        limit = policy.standard_discount_limit(terms.contract_term_months)
        term = terms.contract_term_months
        return f"the {pct0(terms.contract_discount_pct)} discount is over the {pctr(limit)} limit for a {term}-month term"
    if code == "PAY-01":
        return f"CAC payback is {result.cac_payback_months:.1f} months against {policy.max_payback_months:.0f} allowed"
    if code == "OVG-01":
        return (
            f"overage at {format_currency(terms.net_overage_rate, 2)} is below the "
            f"{format_currency(result.adjustments.overage_floor, 2)} floor"
        )
    return code


def failing_codes(result: GuardrailResult) -> list[str]:
    return [c.code for c in result.checks if c.status is not DealStatus.COMPLIANT]


def result_line(
    terms: DealTerms,
    result: GuardrailResult,
    search: SearchResult,
    policy: GuardrailPolicy,
) -> ResultLine:
    """The first-screen sentence for the current inputs."""
    e = result.economics
    gm = e.gross_margin_pct
    cushion_pts = search.cushion * 100
    failing = failing_codes(result)

    if not failing:
        headroom = gm - policy.target_gm_pct
        if gm < search.target_gm_pct:
            return ResultLine(
                chip="Auto-approves",
                tone="edge",
                sentence=(
                    f"Every check passes, but gross margin is {pct1(gm)}, only {headroom * 100:.1f} points above the "
                    f"{pctr(policy.target_gm_pct)} target and inside the {cushion_pts:g}-point margin cushion, so a small cost "
                    "change would send it to review."
                ),
            )
        return ResultLine(
            chip="Auto-approves",
            tone="ok",
            sentence=(
                f"Every check passes. Gross margin is {pct1(gm)}, {headroom * 100:.1f} points above the "
                f"{pctr(policy.target_gm_pct)} target and the discount is within the rep’s authority."
            ),
        )

    chip = "Blocked" if result.status is DealStatus.BLOCKED else "Needs sign-off"
    n = len(failing)
    lead = f"{COUNT_WORDS[n]} of four checks fail" if n > 1 else "One of four checks fails"
    phrases = [_check_phrase(code, terms, result, policy) for code in failing]
    sentence = f"{lead}: {join_and(phrases)}."

    best = search.cheapest
    if best is None:
        cap = search.overage_cap
        if search.reason_none == "no_rate":
            sentence += (
                " Usage past the pool is free at a $0 list overage rate, so no deal term can clear the floor. "
                "The price book needs an overage rate first."
            )
        elif search.reason_none == "floor":
            sentence += (
                f" No package clears every check with overage at or below {cap:g}x list: the "
                f"{format_currency(result.adjustments.overage_floor, 2)} floor is more than {cap:g}x the "
                f"{format_currency(terms.overage_unit_price, 2)} list rate, so the price book needs fixing first."
            )
        elif search.reason_none == "payback":
            sentence += " Packages that clear margin still miss payback at this CAC, so the deal needs an exception."
        else:
            sentence += (
                f" No package within the discount limits and a {cap:g}x overage cap reaches target margin at these "
                "list prices, so the deal needs an exception or a price book change."
            )
        return ResultLine(chip=chip, tone="breach", sentence=sentence)

    rise = search.rise_pct(best)
    direction = "above" if rise >= 0 else "below"
    sentence += (
        f" Allowing a {cushion_pts:g}-point margin cushion, the cheapest compliant terms cost about {money(best.net_acv)} a year "
        f"({money(best.total_contract_value)} over {best.term} months), {pct1(abs(rise))} {direction} these terms."
    )
    detail = ""
    same = search.by_term.get(terms.contract_term_months)
    if best.term != terms.contract_term_months and same is not None:
        detail = f"Keeping {terms.contract_term_months} months needs about {money(same.net_acv)} a year"
        detail += f" ({money(same.total_contract_value)} in total)." if same.term != 12 else "."
    return ResultLine(chip=chip, tone="breach", sentence=sentence, detail=detail)


def flip_line(
    terms: DealTerms,
    costs: CostInputs,
    result: GuardrailResult,
    search: SearchResult,
    policy: GuardrailPolicy,
    levers: list[LeverTest],
    cohort: CohortAssumptions | None = None,
) -> str:
    """Where the conclusion changes.

    For a deal outside policy, the single-change tests use the same cushion as the search. For a
    compliant deal, the flip is where policy itself is first broken, without the cushion: a deal
    inside the cushion still auto-approves until it breaks a rule.
    """
    failing = failing_codes(result)
    if not failing:
        # A compliant deal flips when a whole-percent discount rise first fails any check.
        flip = discount_flip(terms, costs, policy, cohort)
        if flip is None:
            return "Nearest flip: no discount within 0% to 100% moves this deal out of policy."
        room, codes = flip
        if room <= int(round(terms.contract_discount_pct * 100)):
            return f"Nearest flip: any discount above {room}% sends this deal to sign-off: {_flip_reasons(codes, terms, policy)}."
        return (
            f"Nearest flip: the discount can rise from {pct0(terms.contract_discount_pct)} to {room}% before the deal "
            f"needs sign-off. At {room + 1}%, {_flip_reasons(codes, terms, policy)}."
        )

    clearing = [lv for lv in levers if lv.clears]
    if clearing:
        return f"Nearest flip: {clearing[0].description} alone would auto-approve this deal."
    n = len(failing)
    count = {2: "both", 3: "all three", 4: "all four"}.get(n, "the")
    names = join_and([CHECK_NAMES[c] for c in failing])
    target = f"{count} failing checks" if n > 1 else names
    text = f"Nearest flip: no single change clears {target}."
    best = min(levers, key=lambda lv: len(lv.failing)) if levers else None
    fixed = [CHECK_NAMES[c] for c in failing if best is not None and c not in best.failing]
    if best is not None and fixed:
        left = [_left_phrase(c, terms, policy) for c in best.failing]
        text += f" {_cap(best.description)} fixes {join_and(fixed)} but leaves {join_and(left)}."
        if best.failing == ["DSC-01"]:
            d = terms.contract_discount_pct
            longer = next(
                (t for t in (24, 36) if t > terms.contract_term_months and policy.standard_discount_limit(t) >= d - 1e-9),
                None,
            )
            if longer is not None:
                text += f" A {longer}-month term raises that limit to {pctr(policy.standard_discount_limit(longer))}."
            return text
        complement = next((lv for lv in levers if lv is not best and not (set(lv.failing) & set(best.failing))), None)
        if complement is not None:
            text += f" {_cap(complement.description)} fixes {join_and(left)} on its own."
        return text
    tried = [lv.description for lv in levers]
    if tried:
        text += f" {_cap(join_and(tried))} {'leaves' if len(tried) == 1 else 'each leave'} {'it' if n == 1 else 'them'} short."
    need = overage_needed(terms, costs, policy, search.cushion)
    if need is not None and need > search.overage_cap + 1e-9:
        text += f" Overage alone would need {need:.2f}x list, above the {search.overage_cap:g}x cap."
    return text


def _cap(text: str) -> str:
    return text[0].upper() + text[1:] if text else text


def discount_flip(
    terms: DealTerms, costs: CostInputs, policy: GuardrailPolicy, cohort: CohortAssumptions | None
) -> tuple[int, list[str]] | None:
    """Highest whole-percent discount that keeps a compliant deal compliant, and the checks the next point fails."""
    current = int(round(terms.contract_discount_pct * 100))
    for p in range(current + 1, 101):
        r = evaluate_guardrails(terms.model_copy(update={"contract_discount_pct": p / 100}), costs, policy, cohort)
        codes = failing_codes(r)
        if codes:
            return p - 1, codes
    return None


def _flip_reasons(codes: list[str], terms: DealTerms, policy: GuardrailPolicy) -> str:
    limit = pctr(policy.standard_discount_limit(terms.contract_term_months))
    phrase = {
        "GM-01": f"gross margin drops below the {pctr(policy.target_gm_pct)} target",
        "DSC-01": f"the discount exceeds the rep’s {limit} limit for this term",
        "PAY-01": f"CAC payback runs past {policy.max_payback_months:.0f} months",
        "OVG-01": "the overage rate falls below its floor",
    }
    return join_and([phrase[c] for c in codes])


def _left_phrase(code: str, terms: DealTerms, policy: GuardrailPolicy) -> str:
    if code == "DSC-01":
        limit = policy.standard_discount_limit(terms.contract_term_months)
        return (
            f"the {pct0(terms.contract_discount_pct)} discount over its {terms.contract_term_months}-month limit of {pctr(limit)}"
        )
    return CHECK_NAMES[code]


@dataclass(frozen=True)
class TryThis:
    label: str
    explains: str
    terms: DealTerms | None  # terms to load, or None to load the seat-only variant
    seat_only: bool = False


def try_this(result: GuardrailResult, search: SearchResult) -> TryThis:
    """One scenario per state that shows where the model pushes back."""
    if failing_codes(result) and search.cheapest is not None:
        c = search.cheapest
        return TryThis(
            label="Try this: load the cheapest compliant terms",
            explains=(
                f"Loads a {c.term}-month package at about {money(c.net_acv)} a year "
                f"({money(c.total_contract_value)} in total) and re-tests it."
            ),
            terms=c.terms,
        )
    return TryThis(
        label="Try this: price the same deal with no overage",
        explains="Sets the overage rate to zero, so usage past the pool is free. Watch margin fall as usage grows.",
        terms=None,
        seat_only=True,
    )


def _payback_line(payback: float | None) -> str:
    if payback is None:
        return "  CAC payback: not computed (no CAC given)"
    return f"  CAC payback: {payback:.1f} months" if math.isfinite(payback) else "  CAC payback: not reached"


def deal_memo(
    deal_name: str,
    terms: DealTerms,
    result: GuardrailResult,
    line: ResultLine,
    flip: str,
    search: SearchResult,
    levers: list[LeverTest],
    unit_label: str,
) -> str:
    """Plain-text approval memo built from the same objects as the first screen."""
    e = result.economics
    p = e.pricing
    unit = unit_label.rstrip("s")
    seats = (
        f"  Seats: {terms.committed_seats:,} at {format_currency(terms.list_seat_price_monthly)} list per month"
        if terms.committed_seats
        else "  Seats: none (usage commit)"
    )
    payback = result.cac_payback_months
    lines = [
        f"DEAL DESK APPROVAL MEMO: {deal_name} (synthetic deal)",
        f"Status: {line.chip} -> {APPROVER_SHORT[result.status]}",
        f"  {line.full}",
        f"  {flip}",
        "",
        "Terms as entered",
        f"  Term: {terms.contract_term_months} months",
        f"  Platform fee: {format_currency(terms.base_platform_fee_monthly)} per month",
        seats,
        f"  Included usage: {terms.total_included_units:,.0f} {unit_label} per month",
        f"  Forecast usage: {terms.actual_monthly_units:,.0f} {unit_label} per month",
        f"  Overage: {terms.overage_multiplier:.2f}x list, {format_currency(terms.net_overage_rate, 2)} per {unit} net",
        f"  Contract discount: {format_pct(terms.contract_discount_pct, 0)}"
        + (" (applies to overage)" if terms.discount_applies_to_overage else " (does not apply to overage)"),
        "",
        "Economics",
        f"  Annual contract value: {format_currency(p.net_acv)}",
        f"  Total contract value: {format_currency(p.net_acv * terms.contract_term_months / 12)} over "
        f"{terms.contract_term_months} months",
        f"  Gross margin: {pct1(e.gross_margin_pct)} (target {pctr(result.policy.target_gm_pct)})",
        _payback_line(payback),
        "",
        "Policy checks",
    ]
    status_word = {DealStatus.COMPLIANT: "Passes", DealStatus.REVIEW: "Review", DealStatus.BLOCKED: "Blocked"}
    label = {"GM-01": "Gross margin", "DSC-01": "Discount", "PAY-01": "CAC payback", "OVG-01": "Overage rate"}
    lines += [f"  {label.get(c.code, c.code)}: {status_word[c.status]}. {c.citation}" for c in result.checks]
    lines += [
        "",
        f"Cheapest compliant terms by contract term ({search.cushion * 100:g}-point cushion, "
        f"overage at most {search.overage_cap:g}x list, list prices and platform fee unchanged)",
    ]
    for term, cand in search.by_term.items():
        if cand is None:
            lines.append(f"  {term} months: none found")
            continue
        lines.append(
            f"  {term} months: {money(cand.net_acv)} a year, {money(cand.total_contract_value)} in total, "
            f"margin {pct1(cand.gross_margin_pct)}, {search.rise_pct(cand) * 100:+.1f}% against these terms. "
            f"Binding: {cand.binding}"
        )
    best = search.cheapest
    if best is not None and failing_codes(result):
        retest = f"{'auto-approves' if best.result.status is DealStatus.COMPLIANT else best.result.status.value} -> "
        retest += APPROVER_SHORT[best.result.status]
        lines += ["", f"Recommended package ({best.term} months, re-tested: {retest})"]
        lines += [f"  - {c}" for c in best.changes]
    if levers:
        lines += ["", "Single changes tested"]
        for lv in levers:
            outcome = "clears every check" if lv.clears else "leaves " + join_and([CHECK_NAMES[c] for c in lv.failing])
            lines.append(f"  - {lv.description[0].upper()}{lv.description[1:]}: {outcome}")
    return "\n".join(lines)


# Figures from model.comparison (2,430-deal grid) and model.robustness (1,000 random deals, seed 7),
# quoted in the app and README. Both use the app's 0.5-point cushion and 2x overage cap.
# Tests recompute every figure here; update this block and the README together if they move.
SEARCH_EVIDENCE: dict[str, float] = {
    "deals": 2430,
    "flagged": 1768,
    "search_clears": 1.0,
    "search_rise": 0.105,
    "fix_clears": 0.833,
    "fix_rise": 0.163,
    "cap_clears": 0.116,
}
ROBUSTNESS_EVIDENCE: dict[str, float] = {
    "deals": 1000,
    "floor_checked": 446,
    "direction_checked": 843,
    "flagged": 751,
    "found": 348,
    "none": 403,
    "none_floor": 329,
    "within_one_pct": 0.727,
    "longer_term": 236,
    "corr_flagged": 686,
    "corr_found": 329,
}
# Packages found on the same 751 flagged deals at three overage caps.
CAP_SENSITIVITY: dict[float, int] = {1.5: 266, 2.0: 348, 3.0: 481}
# Share of found packages whose cheapest term is longer than the deal as drawn, by term bonus
# (300 random deals, seed 11, 2x cap). Longer terms win even with no bonus because onboarding
# is spread over the term.
TERM_BONUS_SWEEP: dict[str, float] = {"none": 0.468, "default": 0.74, "double": 0.763}
