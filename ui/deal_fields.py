"""Field registry and presets for the inference-cost deal review."""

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
    # Workbench: deal terms
    Field("seats", "Committed seats", "int", "Deal terms", "bench", 0, 100_000, 10, presets=SEATED),
    Field(
        "commit",
        "Platform commit $ / mo",
        "float",
        "Deal terms",
        "bench",
        0,
        10_000_000,
        5_000,
        "%.0f",
        "Monthly spend commitment, discounted with the contract.",
        presets=POOLED,
    ),
    Field("term", "Term, months", "select", "Deal terms", "bench", options=(12, 24, 36)),
    Field("disc", "Discount %", "int", "Deal terms", "bench", 0, 60, 1, help="Applies to seats and the platform fee."),
    Field("incl", "Included M / seat", "float", "Deal terms", "bench", 0, 1_000, 0.5, "%.1f", presets=SEATED),
    Field("incl_pool", "Included M / mo", "float", "Deal terms", "bench", 0, 10_000_000, 1_000, "%.0f", presets=POOLED),
    Field(
        "ovm",
        "Overage multiple",
        "float",
        "Deal terms",
        "bench",
        0.5,
        3.0,
        0.05,
        "%.2f",
        "Multiple of the list overage rate charged for usage past the included pool.",
    ),
    # Workbench: usage and cost
    Field(
        "use", "Forecast M / mo", "float", "Usage and cost", "bench", 0, 100_000_000, 100, "%.0f", "Tokens a month, in millions."
    ),
    Field(
        "cache",
        "Cache hit %",
        "int",
        "Usage and cost",
        "bench",
        0,
        90,
        5,
        help="Share of input tokens read from the prompt cache.",
    ),
    Field("route", "Small-model %", "int", "Usage and cost", "bench", 0, 95, 5, help="Share of usage served by a small model."),
    # Dialog: price book
    Field("seatp", "List seat price $ / mo", "float", "Price book", "dialog", 0, 5_000, 1, "%.0f", presets=SEATED),
    Field("plat", "Platform fee $ / mo", "float", "Price book", "dialog", 0, 10_000_000, 500, "%.0f", presets=SEATED),
    Field(
        "addon",
        "Enterprise add-ons $ / mo",
        "float",
        "Price book",
        "dialog",
        0,
        1_000_000,
        500,
        "%.0f",
        "SSO, audit logs, capacity.",
    ),
    Field("ovp", "List overage rate $ / M", "float", "Price book", "dialog", 0, 1_000, 0.25, "%.2f"),
    Field("dov", "Discount applies to overage", "bool", "Price book", "dialog"),
    # Dialog: serving cost
    Field("inc", "Frontier input $ / M", "float", "Serving cost", "dialog", 0, 100, 0.05, "%.2f"),
    Field("outc", "Frontier output $ / M", "float", "Serving cost", "dialog", 0, 500, 0.25, "%.2f"),
    Field("ins", "Input token share %", "int", "Serving cost", "dialog", 50, 99, 1),
    Field("cdisc", "Cache-read discount %", "int", "Serving cost", "dialog", 0, 100, 5),
    Field("sinc", "Small-model input $ / M", "float", "Serving cost", "dialog", 0, 50, 0.05, "%.2f"),
    Field("soutc", "Small-model output $ / M", "float", "Serving cost", "dialog", 0, 100, 0.05, "%.2f"),
    Field("infra", "Fixed infrastructure $ / mo", "float", "Serving cost", "dialog", 0, 10_000_000, 500, "%.0f"),
    Field("sup", "Support and SE % of contract", "int", "Serving cost", "dialog", 0, 30, 1),
    Field("onb", "Onboarding, one time $", "float", "Serving cost", "dialog", 0, 10_000_000, 5_000, "%.0f"),
    # Dialog: policy
    Field("tgm", "Margin target %", "float", "Policy", "dialog", 50, 95, 0.5, "%.1f"),
    Field("fgm", "Margin floor %", "float", "Policy", "dialog", 30, 95, 0.5, "%.1f"),
    Field("sdl", "AE discount limit %", "int", "Policy", "dialog", 0, 60, 1, help="12-month limit. Longer terms add the bonus."),
    Field("edl", "Exception discount limit %", "int", "Policy", "dialog", 0, 60, 1),
    Field("pay", "Payback limit, months", "float", "Policy", "dialog", 1, 60, 1, "%.0f"),
    Field("cush", "Cushion above target, points", "float", "Policy", "dialog", 0, 5, 0.5, "%.1f"),
    Field(
        "ovcap",
        "Overage cap, x list",
        "float",
        "Policy",
        "dialog",
        1.0,
        3.0,
        0.25,
        "%.2f",
        "Highest overage multiple the search and the single-change tests may quote.",
    ),
    # Payback: CAC on the first screen, growth and churn in All assumptions
    Field(
        "cac",
        "CAC $",
        "float",
        "Payback",
        "bench",
        1_000,
        50_000_000,
        5_000,
        "%.0f",
        "Cost to acquire this customer. An assumption. It drives the payback check.",
    ),
    Field("sx", "Seat expansion % a year", "int", "Payback", "dialog", -20, 100, 1),
    Field("ug", "Usage growth % a year", "int", "Payback", "dialog", -20, 200, 5),
    Field("ch", "Logo churn % a year", "int", "Payback", "dialog", 0, 50, 1),
    Field("up", "Price uplift % a year", "int", "Payback", "dialog", 0, 20, 1),
    Field("defl", "Inference cost deflation % a year", "int", "Payback", "dialog", 0, 80, 5),
]
BY_KEY = {f.key: f for f in FIELDS}
DEAL_TERM_KEYS = ("seats", "commit", "term", "disc", "incl", "incl_pool", "ovm", "plat")


def _p(x: float) -> int:
    return int(round(x * 100))


def defaults_for(s: Scenario, cushion: float) -> dict[str, Any]:
    d, c, h, pol = s.deal, s.costs, s.cohort, s.policy
    return {
        "seats": d.committed_seats,
        "commit": float(d.base_platform_fee_monthly),
        "term": d.contract_term_months,
        "disc": _p(d.contract_discount_pct),
        "incl": float(d.included_monthly_units),
        "incl_pool": float(d.included_monthly_units),
        "ovm": float(d.overage_multiplier),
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
        "onb": float(c.onboarding_cost_one_time),
        "tgm": round(pol.target_gm_pct * 100, 1),
        "fgm": round(pol.floor_gm_pct * 100, 1),
        "sdl": _p(pol.max_standard_discount_pct),
        "edl": _p(pol.max_exception_discount_pct),
        "pay": float(pol.max_payback_months),
        "cush": round(cushion * 100, 1),
        "ovcap": DEFAULT_OVERAGE_CAP,
        "cac": float(h.cac),
        "sx": _p(h.annual_seat_expansion_pct),
        "ug": _p(h.annual_usage_growth_pct),
        "ch": _p(h.annual_logo_churn_pct),
        "up": _p(h.annual_price_uplift_pct),
        "defl": _p(h.inference_cost_deflation_pct),
    }


def build_inputs(
    s: Scenario, preset: str, v: dict[str, Any]
) -> tuple[DealTerms, CostInputs, CohortAssumptions, GuardrailPolicy, float]:
    """Model inputs from the current field values. Raises pydantic.ValidationError on bad input."""
    seated = preset in SEATED
    terms = DealTerms(
        base_platform_fee_monthly=float(v["plat"] if seated else v["commit"]),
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
            "onboarding_cost_one_time": float(v["onb"]),
        }
    )
    cohort = CohortAssumptions(
        cac=float(v["cac"]),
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
    """Field values for a set of deal terms (Load these terms, Try this)."""
    out: dict[str, Any] = {
        "term": t.contract_term_months,
        "disc": int(round(t.contract_discount_pct * 100)),
        "ovm": float(t.overage_multiplier),
    }
    if preset in SEATED:
        out["incl"] = float(t.included_monthly_units)
        out["plat"] = float(t.base_platform_fee_monthly)
    else:
        out["incl_pool"] = float(t.included_monthly_units)
        out["commit"] = float(t.base_platform_fee_monthly)
    return out
