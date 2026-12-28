"""Field registry and presets for the inference-cost deal review.

First-screen fields are "bench". Everything else a scenario sets is on the Assumptions tab ("tab"). The
overage multiple is "derived": the first screen takes a dollar price and the model works in multiples.
"""

from __future__ import annotations

from typing import Any

from model import CohortAssumptions, CostInputs, DealTerms, GuardrailPolicy, Scenario
from model.search import DEFAULT_OVERAGE_CAP
from ui.state import Field

PRESETS: dict[str, str] = {
    "coding": "AI Coding: Seat + Compute",
    "vertical": "Applied AI: Vertical SaaS",
    "api": "Enterprise API Commit",
}
PRESET_LABELS: dict[str, str] = {"coding": "AI coding", "vertical": "Vertical SaaS", "api": "API commit"}
# The preset control shows these labels, and URL binding writes the label: ?p=API+commit
LABEL_TO_PRESET: dict[str, str] = {v: k for k, v in PRESET_LABELS.items()}
SEATED = ("coding", "vertical")
POOLED = ("api",)


FIELDS: list[Field] = [
    # First screen: deal terms
    Field(
        "seats",
        "Committed seats",
        "int",
        "Deal size and usage",
        "tab",
        0,
        100_000,
        10,
        help="Seats the buyer commits to for the term.",
        presets=SEATED,
    ),
    Field(
        "commit",
        "Platform commit, $K a month",
        "float",
        "Deal terms",
        "bench",
        0,
        10_000,
        5,
        "%.0f",
        "Monthly spend the buyer commits to, in thousands. The discount applies to it.",
        presets=POOLED,
    ),
    Field(
        "term",
        "Term, months",
        "select",
        "Deal terms",
        "bench",
        options=(12, 24, 36),
        help="Longer terms raise the discount limit and spread onboarding cost.",
    ),
    Field(
        "disc",
        "Discount, %",
        "int",
        "Deal terms",
        "bench",
        0,
        60,
        1,
        help="Off seats and the platform fee. Overage is not discounted.",
    ),
    Field(
        "incl",
        "Included tokens, M per seat a month",
        "float",
        "Deal terms",
        "bench",
        0,
        1_000,
        0.5,
        "%.1f",
        "Usage the price already covers. Past it, usage is billed as overage.",
        presets=SEATED,
    ),
    Field(
        "incl_pool",
        "Included tokens, M a month",
        "float",
        "Deal terms",
        "bench",
        0,
        10_000_000,
        1_000,
        "%.0f",
        "Usage the commit already covers. Past it, usage is billed as overage.",
        presets=POOLED,
    ),
    Field(
        "ovm",
        "Overage multiple",
        "float",
        "Deal terms",
        "derived",
        0.5,
        3.0,
        0.05,
        "%.2f",
        "Multiple of the list overage rate charged for usage past the included pool.",
    ),
    Field(
        "ovr",
        "Overage price, $ per M tokens",
        "float",
        "Deal terms",
        "bench",
        0.0,
        3_000.0,
        0.25,
        "%.2f",
        "Charged for each million tokens past the included amount.",
    ),
    # First screen: usage
    Field(
        "use",
        "Forecast usage, M tokens a month",
        "float",
        "Usage",
        "bench",
        0,
        100_000_000,
        100,
        "%.0f",
        "The buyer’s expected usage. The chart tests up to four times this.",
    ),
    # Assumptions tab: set for each example, editable there
    Field(
        "cache",
        "Cache hit, %",
        "int",
        "Deal size and usage",
        "tab",
        0,
        90,
        1,
        help="Share of input tokens served from the prompt cache, at the cached-token discount.",
    ),
    Field(
        "route",
        "Small-model share, %",
        "int",
        "Deal size and usage",
        "tab",
        0,
        95,
        1,
        help="Share of usage sent to the cheaper small model.",
    ),
    Field(
        "seatp",
        "List seat price, $ a month",
        "float",
        "Price book",
        "tab",
        0,
        5_000,
        1,
        "%.0f",
        help="Price per seat before the discount.",
        presets=SEATED,
    ),
    Field(
        "plat",
        "Platform fee, $ a month",
        "float",
        "Price book",
        "tab",
        0,
        10_000_000,
        500,
        "%.0f",
        help="Fixed monthly fee before the discount.",
        presets=SEATED,
    ),
    Field(
        "addon",
        "Enterprise add-ons, $ a month",
        "float",
        "Price book",
        "tab",
        0,
        1_000_000,
        500,
        "%.0f",
        help="SSO, audit logs and extra capacity. Not discounted.",
    ),
    Field(
        "ovp",
        "List overage rate, $ per M tokens",
        "float",
        "Price book",
        "tab",
        0.01,
        1_000,
        0.25,
        "%.2f",
        help="The price book’s rate. The overage price on the first screen can run from 0.5x to 3x of it.",
    ),
    Field(
        "dov",
        "Discount applies to overage",
        "bool",
        "Price book",
        "tab",
        help="When on, the contract discount also lowers the overage price.",
    ),
    Field(
        "inc",
        "Frontier model input, $ per M tokens",
        "float",
        "Serving cost",
        "tab",
        0,
        100,
        0.05,
        "%.2f",
        help="Serving cost per million input tokens on the main model. Sources are in the README.",
    ),
    Field(
        "outc",
        "Frontier model output, $ per M tokens",
        "float",
        "Serving cost",
        "tab",
        0,
        500,
        0.25,
        "%.2f",
        help="Output tokens cost several times more than input tokens.",
    ),
    Field(
        "ins",
        "Input share of tokens, %",
        "int",
        "Serving cost",
        "tab",
        50,
        99,
        1,
        help="Share of tokens that are prompts rather than model output.",
    ),
    Field(
        "cdisc",
        "Cache-read discount, %",
        "int",
        "Serving cost",
        "tab",
        0,
        100,
        1,
        help="Discount on cached input tokens.",
    ),
    Field(
        "sinc",
        "Small model input, $ per M tokens",
        "float",
        "Serving cost",
        "tab",
        0,
        50,
        0.05,
        "%.2f",
        help="Cost of the small model that simple work is routed to.",
    ),
    Field(
        "soutc",
        "Small model output, $ per M tokens",
        "float",
        "Serving cost",
        "tab",
        0,
        100,
        0.05,
        "%.2f",
        help="Output price of the same small model.",
    ),
    Field(
        "infra",
        "Fixed infrastructure, $ a month",
        "float",
        "Serving cost",
        "tab",
        0,
        10_000_000,
        500,
        "%.0f",
        help="Serving cost that does not grow with usage.",
    ),
    Field(
        "sup",
        "Support and solutions engineering, % of contract",
        "int",
        "Serving cost",
        "tab",
        0,
        30,
        1,
        help="Cost of supporting the account, as a share of what it pays.",
    ),
    Field(
        "onb",
        "Onboarding, one-time $K",
        "float",
        "Serving cost",
        "tab",
        0,
        10_000,
        5,
        "%.0f",
        help="In thousands. Spread evenly over the contract term.",
    ),
    Field(
        "tgm",
        "Margin target, %",
        "float",
        "Approval policy",
        "tab",
        50,
        95,
        1,
        "%.0f",
        help="At or above it the margin check passes.",
    ),
    Field(
        "fgm",
        "Margin floor, %",
        "float",
        "Approval policy",
        "tab",
        30,
        95,
        1,
        "%.0f",
        help="Below it the deal goes to VP Finance. Between floor and target, to the deal desk.",
    ),
    Field(
        "sdl",
        "Rep discount limit, %",
        "int",
        "Approval policy",
        "tab",
        0,
        60,
        1,
        help="Most a rep can give on a 12-month term. 24 and 36 months add 5 and 10 points.",
    ),
    Field(
        "edl",
        "Exception discount limit, %",
        "int",
        "Approval policy",
        "tab",
        0,
        60,
        1,
        help="Above the rep limit the deal desk signs off. Above this one, VP Finance.",
    ),
    Field(
        "pay",
        "Payback limit, months",
        "float",
        "Approval policy",
        "tab",
        1,
        24,
        1,
        "%.0f",
        help="CAC should be earned back within this many months. Past it the deal desk signs off, past 24 VP Finance.",
    ),
    Field(
        "cush",
        "Cushion above target, points",
        "float",
        "Approval policy",
        "tab",
        0,
        5,
        0.5,
        "%.1f",
        help="Extra margin the cheapest-terms search asks for, so rounding cannot tip a fix under target.",
    ),
    Field(
        "ovcap",
        "Overage cap, multiple of list",
        "float",
        "Approval policy",
        "tab",
        1.0,
        3.0,
        0.1,
        "%.1f",
        help="Highest overage price the cheapest-terms search may quote.",
    ),
    Field(
        "cac",
        "Customer acquisition cost (CAC), $K",
        "float",
        "Payback check",
        "tab",
        1,
        50_000,
        10,
        "%.0f",
        help="Sales and marketing cost to win this customer, in thousands. It drives the payback check.",
    ),
    Field(
        "sx",
        "Seat growth, % a year",
        "int",
        "Payback check",
        "tab",
        -20,
        100,
        1,
        help="Seats added each year by a customer that stays.",
        presets=SEATED,
    ),
    Field("ug", "Usage growth, % a year", "int", "Payback check", "tab", -20, 200, 1, help="Growth in tokens used each year."),
    Field(
        "ch",
        "Customer churn, % a year",
        "int",
        "Payback check",
        "tab",
        0,
        50,
        1,
        help="Chance the customer leaves in a given year.",
    ),
    Field(
        "up", "Price increase, % a year", "int", "Payback check", "tab", 0, 20, 1, help="Yearly rise in what the customer pays."
    ),
    Field(
        "defl",
        "Fall in inference cost, % a year",
        "int",
        "Payback check",
        "tab",
        0,
        80,
        1,
        help="How fast model prices drop. Growth, churn and these rates feed only the payback check.",
    ),
]
BY_KEY = {f.key: f for f in FIELDS}
DEAL_TERM_KEYS = ("seats", "commit", "term", "disc", "incl", "incl_pool", "ovm", "ovr", "plat")


def _p(x: float) -> int:
    return int(round(x * 100))


def defaults_for(s: Scenario, cushion: float) -> dict[str, Any]:
    d, c, h, pol = s.deal, s.costs, s.cohort, s.policy
    return {
        "seats": d.committed_seats,
        "commit": float(d.base_platform_fee_monthly) / 1000,  # shown in $K
        "term": d.contract_term_months,
        "disc": _p(d.contract_discount_pct),
        "incl": float(d.included_monthly_units),
        "incl_pool": float(d.included_monthly_units),
        "ovm": float(d.overage_multiplier),
        "ovr": round(float(d.overage_multiplier) * float(d.overage_unit_price), 2),
        "use": float(d.actual_monthly_units),
        "cache": _p(c.prompt_cache_hit_rate),
        "route": _p(c.small_model_route_pct),
        "seatp": float(d.list_seat_price_monthly),
        "plat": float(d.base_platform_fee_monthly),
        "addon": float(d.enterprise_addon_monthly),
        "ovp": float(d.overage_unit_price),
        "dov": bool(d.discount_applies_to_overage),
        "inc": float(c.input_cost_per_unit),
        "outc": float(c.output_cost_per_unit),
        "ins": _p(c.input_token_share),
        "cdisc": _p(c.cache_discount_pct),
        "sinc": float(c.small_input_cost_per_unit),
        "soutc": float(c.small_output_cost_per_unit),
        "infra": float(c.fixed_infra_overhead_monthly),
        "sup": _p(c.support_and_se_pct_of_acv),
        "onb": float(c.onboarding_cost_one_time) / 1000,  # shown in $K
        "tgm": float(round(pol.target_gm_pct * 100)),
        "fgm": float(round(pol.floor_gm_pct * 100)),
        "sdl": _p(pol.max_standard_discount_pct),
        "edl": _p(pol.max_exception_discount_pct),
        "pay": float(pol.max_payback_months),
        "cush": round(cushion * 100, 1),
        "ovcap": DEFAULT_OVERAGE_CAP,
        "cac": float(h.cac) / 1000,  # shown in $K
        "sx": _p(h.annual_seat_expansion_pct),
        "ug": _p(h.annual_usage_growth_pct),
        "ch": _p(h.annual_logo_churn_pct),
        "up": _p(h.annual_price_uplift_pct),
        "defl": _p(h.inference_cost_deflation_pct),
    }


def input_problem(preset: str, v: dict[str, Any]) -> str | None:
    """A plain sentence when inputs cannot be priced together, naming the inputs by their labels. None when they can."""
    seated = preset in SEATED
    sup, tgm, fgm = int(v["sup"]), float(v["tgm"]), float(v["fgm"])
    if sup + tgm >= 100:
        return (
            f"Support and solutions engineering ({sup}% of contract) plus the margin target ({tgm:g}%) reach 100%, so "
            "no price can earn the target. Lower one of them on the Assumptions tab."
        )
    if fgm > tgm:
        return (
            f"The margin floor ({fgm:g}%) is above the margin target ({tgm:g}%). Set the floor at or below the target "
            "on the Assumptions tab."
        )
    if int(v["sdl"]) > int(v["edl"]):
        return (
            f"The rep discount limit ({int(v['sdl'])}%) is above the exception discount limit ({int(v['edl'])}%). Set the "
            "rep limit at or below the exception limit on the Assumptions tab."
        )
    fee = float(v["plat"] if seated else v["commit"])
    # Seats at a $0 list price bring in nothing, so they do not count as something to price.
    seats = int(v["seats"]) if seated and float(v["seatp"]) > 0 else 0
    if fee <= 0 and seats <= 0 and float(v["addon"]) <= 0:
        what = "a platform fee, priced seats or add-ons" if seated else "a platform commit or add-ons"
        return f"This deal has nothing to price. Set {what}."
    return None


def build_inputs(
    s: Scenario, preset: str, v: dict[str, Any]
) -> tuple[DealTerms, CostInputs, CohortAssumptions, GuardrailPolicy, float]:
    """Model inputs from the current field values. Raises pydantic.ValidationError on bad input."""
    seated = preset in SEATED
    v = dict(v)
    if float(v["ovp"]) > 0:
        # The first screen takes overage as a dollar price. The model works in multiples of list.
        v["ovm"] = float(v["ovr"]) / float(v["ovp"])
    terms = DealTerms(
        base_platform_fee_monthly=float(v["plat"]) if seated else float(v["commit"]) * 1000,
        committed_seats=int(v["seats"]) if seated else 0,
        list_seat_price_monthly=float(v["seatp"]) if seated else 0.0,
        included_monthly_units=float(v["incl"] if seated else v["incl_pool"]),
        included_units_basis=s.deal.included_units_basis if (not seated or int(v["seats"]) > 0) else "pooled",
        actual_monthly_units=float(v["use"]),
        overage_unit_price=float(v["ovp"]),
        overage_multiplier=float(v["ovm"]),
        enterprise_addon_monthly=float(v["addon"]),
        contract_discount_pct=int(v["disc"]) / 100,
        discount_applies_to_overage=bool(v["dov"]),
        discount_applies_to_addons=s.deal.discount_applies_to_addons,
        contract_term_months=int(v["term"]),
    )
    ins = int(v["ins"]) / 100
    costs = CostInputs(
        **{
            **s.costs.model_dump(),
            "input_cost_per_unit": float(v["inc"]),
            "output_cost_per_unit": float(v["outc"]),
            "input_token_share": ins,
            "output_token_share": round(1 - ins, 6),
            "prompt_cache_hit_rate": int(v["cache"]) / 100,
            "cache_discount_pct": int(v["cdisc"]) / 100,
            "small_model_route_pct": int(v["route"]) / 100,
            "small_input_cost_per_unit": float(v["sinc"]),
            "small_output_cost_per_unit": float(v["soutc"]),
            "fixed_infra_overhead_monthly": float(v["infra"]),
            "support_and_se_pct_of_acv": int(v["sup"]) / 100,
            "onboarding_cost_one_time": float(v["onb"]) * 1000,
        }
    )
    cohort = CohortAssumptions(
        cac=float(v["cac"]) * 1000,
        annual_seat_expansion_pct=int(v["sx"]) / 100,
        annual_usage_growth_pct=int(v["ug"]) / 100,
        annual_logo_churn_pct=int(v["ch"]) / 100,
        annual_price_uplift_pct=int(v["up"]) / 100,
        inference_cost_deflation_pct=int(v["defl"]) / 100,
    )
    policy = GuardrailPolicy(
        **{
            **s.policy.model_dump(),
            "target_gm_pct": float(v["tgm"]) / 100,
            "floor_gm_pct": float(v["fgm"]) / 100,
            "max_standard_discount_pct": int(v["sdl"]) / 100,
            "max_exception_discount_pct": int(v["edl"]) / 100,
            "max_payback_months": float(v["pay"]),
        }
    )
    return terms, costs, cohort, policy, float(v["cush"]) / 100


def overage_cap(v: dict[str, Any]) -> float:
    """The search's overage cap from the current field values."""
    return float(v["ovcap"])


def values_from_terms(t: DealTerms, preset: str) -> dict[str, Any]:
    """Field values for a set of deal terms (Load these terms)."""
    out: dict[str, Any] = {
        "term": t.contract_term_months,
        "disc": int(round(t.contract_discount_pct * 100)),
        "ovm": float(t.overage_multiplier),
        "ovr": round(float(t.overage_multiplier) * float(t.overage_unit_price), 2),
    }
    if preset in SEATED:
        out["incl"] = float(t.included_monthly_units)
        out["plat"] = float(t.base_platform_fee_monthly)
    else:
        out["incl_pool"] = float(t.included_monthly_units)
        out["commit"] = float(t.base_platform_fee_monthly) / 1000
    return out
