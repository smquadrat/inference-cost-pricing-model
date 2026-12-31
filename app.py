"""Inference-cost deal review: can this AI deal be approved as written? If not, what is the cheapest fix?

One question on one screen, then a Method tab. Every number comes from model/. ui/ holds the
look, the field registry and session state. Audits and secondary analyses live in the README.
"""

from __future__ import annotations

import math
import re
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from pydantic import ValidationError

from model import (
    DealStatus,
    Scenario,
    approval_matrix,
    evaluate_guardrails,
    format_currency,
    load_scenarios,
    matrix_cell,
    memo_to_markdown,
    simulate_cohort_nrr,
)
from model.benchmarks import load_benchmarks
from model.narrative import (
    APPROVER_SHORT,
    ROBUSTNESS_EVIDENCE,
    deal_memo,
    flip_line,
    money,
    pct0,
    pct1,
    pctr,
    result_line,
)
from model.search import DEFAULT_CUSHION, search_compliant_terms, single_lever_tests
from model.sensitivity import margin_compression_curve
from ui import theme as T
from ui.deal_fields import (
    BY_KEY,
    FIELDS,
    LABEL_TO_PRESET,
    PRESET_LABELS,
    PRESETS,
    SEATED,
    build_inputs,
    defaults_for,
    input_problem,
    overage_cap,
    values_from_terms,
)
from ui.state import clear_all, current, load_values, render

ROOT = Path(__file__).parent
APP_NAME = "Inference-cost deal review"
SITE = "https://sebastianquadrat.com"
LINKS = [
    ("Model page", f"{SITE}/work/#pricing"),
    ("Essay", f"{SITE}/writing/cheap-tokens-change-who-wins/"),
    ("Code on GitHub", "https://github.com/smquadrat/inference-cost-pricing-model"),
    ("Unit pricing", "https://unit-pricing-model.streamlit.app/?ref=deal-app"),
    ("Sales capacity", "https://sales-capacity-planning.streamlit.app/?ref=deal-app"),
]


def differs(a: Any, b: Any) -> bool:
    """True when an assumption has moved off its default. Floats compare with a tolerance, so clicking + then -
    on a 0.01 step never reports a change."""
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) > 1e-9
    return bool(a != b)


def show_table(df: pd.DataFrame) -> None:
    """A table on wide screens and one card per row on phones, so nothing clips at 390 px."""
    flat = df.reset_index()
    rows = [{str(k): str(v) for k, v in r.items()} for r in flat.to_dict("records")]
    st.html(T.table_and_cards(rows, [str(c) for c in flat.columns[1:]]))


st.set_page_config(page_title=APP_NAME, layout="wide")
st.html(T.CSS)


@st.cache_data
def _scenario_payloads() -> dict[str, dict[str, Any]]:
    return {name: s.model_dump() for name, s in load_scenarios(ROOT / "scenarios").items()}


SCENARIOS: dict[str, Scenario] = {name: Scenario.model_validate(p) for name, p in _scenario_payloads().items()}
BENCHMARKS = load_benchmarks(ROOT / "data" / "benchmarks.json")
CHECKED_ON = date.fromisoformat(BENCHMARKS["checked_on"])
README = "https://github.com/smquadrat/inference-cost-pricing-model#readme"


def scenario_for(preset: str) -> Scenario:
    return SCENARIOS[PRESETS[preset]]


def defaults(preset: str) -> dict[str, Any]:
    return defaults_for(scenario_for(preset), DEFAULT_CUSHION)


PRESET_BLURB = {
    "coding": "AI coding: a coding assistant sold per seat with a token allowance per seat. Agents push usage well "
    "past the allowance. Inference is bought from model APIs at list price.",
    "vertical": "Vertical SaaS: a legal and finance workflow product on premium seats. Usage is moderate and steady. "
    "Inference runs on a top-tier model, with some requests routed to a small one.",
    "api": "API commit: a model provider sells a monthly spend commitment with a pooled token allowance and bills "
    "usage past the pool as overage. Serving cost is its own GPU cost.",
}
CHECK_NAME = {"GM-01": "Gross margin", "DSC-01": "Discount", "PAY-01": "CAC payback", "OVG-01": "Overage price"}
NEXT_STEP = (
    "With real deals, I would first replace forecast usage with tenant-level token telemetry, then test the discount "
    "limit against win and loss by discount band."
)


def preset_now() -> str:
    return LABEL_TO_PRESET.get(str(st.session_state.get("p")), "coding")


# --------------------------------------------------------------------------
# Callbacks: every programmatic change runs here, before widgets are drawn
# --------------------------------------------------------------------------


def on_preset() -> None:
    load_values(FIELDS, defaults(preset_now()))


def on_reset() -> None:
    """Back to the first load: the default example and its values, written into every input so none keeps an edit."""
    clear_all()
    st.session_state["p"] = PRESET_LABELS["coding"]
    load_values(FIELDS, defaults("coding"))


def on_reset_assumptions() -> None:
    load_values([f for f in FIELDS if f.where == "tab"], defaults(preset_now()))


def on_load_terms(values: dict[str, Any]) -> None:
    load_values([BY_KEY[k] for k in values], values)


def disc_help(scen: Scenario, seats: int, on_overage: bool) -> str:
    """The discount explanation, written from what these terms actually discount, including Assumptions-tab changes."""
    base = "Off seats and the platform fee." if seats else "Off the platform commit."
    left_out = [x for x, on in (("overage", on_overage), ("add-ons", scen.deal.discount_applies_to_addons)) if not on]
    if not left_out:
        return base[:-1] + ", overage and add-ons."
    tail = " and ".join(left_out)
    verb = "is" if left_out == ["overage"] else "are"
    return f"{base} {tail[0].upper() + tail[1:]} {verb} not discounted."


def bench_field(f: Any, scen: Scenario, dflt: dict[str, Any]) -> tuple[Any, dict[str, Any]]:
    """Per-example wording and bounds for the first-screen controls that need them, with the defaults to draw them."""
    if f.key == "disc":
        seats = int(current(BY_KEY["seats"], dflt)) if preset_now() in SEATED else 0
        return replace(f, help=disc_help(scen, seats, bool(current(BY_KEY["dov"], dflt)))), dflt
    if f.key == "ovr":
        # The model accepts 0.5x to 3x the list overage rate, so the dollar control keeps to that range. The list rate
        # can change on the Assumptions tab, so read the live value and pull the price back inside the range.
        rate = float(current(BY_KEY["ovp"], dflt))
        lo, hi = round(rate * 0.5, 2), round(rate * 3.0, 2)

        def clamp(x: float) -> float:
            return min(max(float(x), lo), hi)

        if "ovr" in st.session_state:
            st.session_state["ovr"] = clamp(st.session_state["ovr"])
        return replace(f, lo=lo, hi=hi), {**dflt, "ovr": clamp(dflt["ovr"])}
    return f, dflt


def discount_bridge(terms: Any, pricing: Any) -> str:
    """One line that reconciles the contract discount with the discount on the whole list value."""
    d = terms.contract_discount_pct
    first = "seats and the platform fee" if terms.committed_seats else "the platform commit"
    parts = [(first, pricing.list_platform_monthly + pricing.list_seat_monthly)]
    left_out: list[tuple[str, float]] = []
    for name, amount, applies in (
        ("overage", pricing.list_overage_monthly, terms.discount_applies_to_overage),
        ("add-ons", pricing.list_addon_monthly, terms.discount_applies_to_addons),
    ):
        if amount > 0:
            (parts if applies else left_out).append((name, amount))
    base = sum(a for _, a in parts) * 12
    on = " and ".join(n for n, _ in parts) if len(parts) < 3 else f"{first}, overage and add-ons"
    if d == 0:
        return "No contract discount on these terms."
    if not left_out or pricing.list_acv <= 0:
        return f"The {pct0(d)} contract discount takes {format_currency(pricing.discount_annual)} a year off {on}."
    out = " and ".join(n for n, _ in left_out)
    verb = "is" if len(left_out) == 1 and out != "add-ons" else "are"
    return (
        f"The {pct0(d)} contract discount takes {format_currency(pricing.discount_annual)} a year off "
        f"{format_currency(base)} of {on} at list. {out[0].upper() + out[1:]} "
        f"({format_currency(sum(a for _, a in left_out) * 12)} at list) {verb} not discounted, so the discount is "
        f"{pct1(pricing.blended_discount_pct)} of the full {format_currency(pricing.list_acv)} list value."
    )


def assumptions_tab(top_html: str, preset: str, dflt: dict[str, Any], end_html: str = "") -> None:
    """Every value the example sets, editable, under the verdict or the message that replaces it. `end_html` repeats a
    message just above Reset, where a change near the bottom of the tab is made."""
    with tabs[1]:
        if not tabs[1].open:
            return
        st.html(top_html)
        st.html(
            T.note(
                "Each example deal sets these values. Change any of them and the verdict above updates. The first "
                "screen keeps the terms a buyer and a deal desk negotiate and the usage forecast."
            )
        )
        for group in dict.fromkeys(f.group for f in FIELDS if f.where == "tab" and f.applies(preset)):
            st.markdown(f"##### {group}")
            fs = [f for f in FIELDS if f.where == "tab" and f.group == group and f.applies(preset)]
            for i in range(0, len(fs), 3):
                for col, f in zip(st.columns(3), fs[i : i + 3]):
                    render(f, dflt, col)
        if end_html:
            st.html(end_html)
        st.button("Reset these assumptions", on_click=on_reset_assumptions, key="reset_assumptions")


AFTER_FIX = "The verdict, numbers and charts come back as soon as these inputs can be priced together."


def stop_with(message: str, result_area: Any, preset: str, dflt: dict[str, Any]) -> None:
    """Inputs that cannot be priced: say why where the result goes, keep every input on screen, then stop.
    Every tab says the same, so none is left blank."""
    with result_area:
        st.html(T.problem_block(message, AFTER_FIX))
    # On the Assumptions tab itself, "on the Assumptions tab" would point to where the reader already is.
    here = T.problem_block(message.replace(" on the Assumptions tab", ""), AFTER_FIX)
    assumptions_tab(here, preset, dflt, end_html=here)
    with tabs[2]:
        if tabs[2].open:
            st.html(T.problem_block(message, "The method for this deal shows once the inputs can be priced together."))
    st.html(T.footer("", LINKS))
    st.stop()


# --------------------------------------------------------------------------
# Page
# --------------------------------------------------------------------------

st.html(T.header(APP_NAME, [LINKS[0], LINKS[2]]))
tabs = st.tabs(["Deal check", "Assumptions", "Method"], key="tab", on_change="rerun")

with tabs[0]:
    head_l, head_r = st.columns([2, 1], vertical_alignment="bottom")
    head_l.html(T.title(APP_NAME, "For a deal desk: can this AI deal be approved as written? If not, what is the cheapest fix?"))
    head_r.segmented_control(
        "Preset",
        list(PRESET_LABELS.values()),
        default=PRESET_LABELS["coding"],
        key="p",
        required=True,
        on_change=on_preset,
        label_visibility="collapsed",
    )
    preset = preset_now()
    st.html(T.note(PRESET_BLURB[preset]))
    scen = scenario_for(preset)
    dflt = defaults(preset)
    result_area = st.container()
    left, right = st.columns([1, 2], gap="medium")

    with left, st.container(border=True):
        derived_slot = st.empty()
        bench = [f for f in FIELDS if f.where == "bench" and f.applies(preset)]
        values: dict[str, Any] = {}
        for group, tag in (("Deal terms", ""), ("Usage", "assumption")):
            fs = [f for f in bench if f.group == group]
            if not fs:
                continue
            st.html(T.group_label(group, tag))
            for f in fs:
                bf, bd = bench_field(f, scen, dflt)
                values[f.key] = render(bf, bd)
        fixed_slot = st.empty()
        st.button("Reset", on_click=on_reset, width="stretch")

    for f in FIELDS:
        if f.key not in values:
            values[f.key] = current(f, dflt)

    problem = input_problem(preset, values)
    if problem:
        stop_with(problem, result_area, preset, dflt)
    try:
        terms, costs, cohort, policy, cushion = build_inputs(scen, preset, values)
    except ValidationError:
        stop_with("These inputs cannot be priced together. Undo the last change or press Reset.", result_area, preset, dflt)

    fixed_bits = []
    if terms.committed_seats:
        fixed_bits.append(
            f"{terms.committed_seats:,} seats at {format_currency(terms.list_seat_price_monthly, 0)} list, a "
            f"{format_currency(terms.base_platform_fee_monthly, 0)} platform fee and "
            f"{format_currency(terms.enterprise_addon_monthly, 0)} in add-ons a month"
        )
    else:
        fixed_bits.append(f"{format_currency(terms.enterprise_addon_monthly, 0)} in add-ons a month")
    fixed_bits.append(f"cache hit {costs.prompt_cache_hit_rate:.0%}")
    fixed_bits.append(
        f"small-model share {costs.small_model_route_pct:.0%}" if costs.small_model_route_pct else "no small-model routing"
    )
    fixed_bits.append(f"customer acquisition cost (CAC) {money(cohort.cac)}")
    fixed_slot.html(T.note("Set for this example: " + ", ".join(fixed_bits) + ". Change these and more on the Assumptions tab."))

    result = evaluate_guardrails(terms, costs, policy, cohort)
    econ = result.economics
    pricing = econ.pricing
    cap = overage_cap(values)
    search = search_compliant_terms(terms, costs, policy, cohort, cushion=cushion, overage_cap=cap)
    levers = single_lever_tests(terms, costs, policy, cohort, cushion=cushion, overage_cap=cap)
    line = result_line(terms, result, search, policy)
    flip = flip_line(terms, costs, result, search, policy, levers, cohort)
    # Generated copy says "per unit" so it works for any preset. Name the unit where it is a million tokens.
    per = "per M" if scen.unit_label.startswith("M ") else "per unit"

    def tokens(text: str) -> str:
        """Name the unit in generated copy where it is a million tokens."""
        if not scen.unit_label.startswith("M "):
            return text
        return text.replace("per unit", "per M").replace("units a month", "M tokens a month")

    flip = tokens(flip)
    cohort_result = simulate_cohort_nrr(terms, costs, cohort)
    payback = cohort_result.cac_payback_months
    floor_rate = result.adjustments.overage_floor
    limit = policy.standard_discount_limit(terms.contract_term_months)
    failing = {c.code for c in result.checks if c.status is not DealStatus.COMPLIANT}

    changed = [f for f in FIELDS if f.where == "tab" and f.key in dflt and differs(values.get(f.key), dflt[f.key])]
    # The rule is spelled out above the verdict, so the label line only says when the example has been changed.
    settings = f"{len(changed)} assumption{'s' if len(changed) > 1 else ''} changed" if changed else ""
    settings_short = settings

    pool = terms.total_included_units
    per_seat = f"{terms.actual_monthly_units / terms.committed_seats:,.1f}M per seat, " if terms.committed_seats else ""
    pool_x = f"{terms.actual_monthly_units / pool:.1f}x the pool" if pool else "no included pool"
    after_discount = ", after discount" if terms.discount_applies_to_overage else ""
    derived_slot.html(
        T.derived(
            f"Overage {format_currency(terms.net_overage_rate, 2)} per M ({terms.overage_multiplier:.2f}x the "
            f"{format_currency(terms.overage_unit_price, 2)} list rate{after_discount}). "
            f"Forecast {per_seat}{pool_x}. Serving cost {format_currency(costs.blended_cost_per_unit, 2)} per million "
            "tokens, after cheaper cached and small-model tokens."
        )
    )

    # The rule behind the verdict, in the numbers this deal uses, so the verdict never needs the Method tab.
    def _lim(months: int, kind: str) -> str:
        f_ = policy.standard_discount_limit if kind == "rep" else policy.exception_discount_limit
        return pctr(f_(months))

    how_desk, how_phone = T.how_block(
        "How a deal is approved",
        [
            f"Four checks: gross margin of at least {pctr(policy.target_gm_pct)}, a discount within the rep’s limit "
            f"({_lim(12, 'rep')}, {_lim(24, 'rep')} or {_lim(36, 'rep')} for 12, 24 or 36 months), customer acquisition "
            f"cost (CAC) payback within {policy.max_payback_months:g} months and overage at or above its floor, the "
            f"price at which extra usage still earns {pctr(policy.target_gm_pct)} gross margin. <b>All four pass:</b> "
            "the rep can sign. <b>Any fails:</b> the deal desk signs off. "
            f"<b>Margin under {pctr(policy.floor_gm_pct)}, a discount over {_lim(12, 'exc')}, {_lim(24, 'exc')} or "
            f"{_lim(36, 'exc')} by term or payback over {policy.blocked_payback_months:g} months:</b> VP Finance signs "
            "off.",
        ],
    )
    payback_txt = "not recovered" if math.isinf(payback) else f"{payback:.1f} months"
    if terms.overage_units > 0:
        ovg_check = f"{format_currency(terms.net_overage_rate, 2)} · floor {format_currency(floor_rate, 2)}"
    else:
        ovg_check = "inside the included pool"
    check_vals = {
        "GM-01": ("Gross margin", f"{pct1(econ.gross_margin_pct)} · target {pctr(policy.target_gm_pct)}"),
        "DSC-01": ("Discount", f"{pct0(terms.contract_discount_pct)} · limit {pctr(limit)}"),
        "PAY-01": ("CAC payback", f"{payback_txt} · limit {policy.max_payback_months:g}"),
        "OVG-01": ("Overage price", ovg_check),
    }
    checks_html = T.check_row(
        [(*check_vals[c.code], c.status is DealStatus.COMPLIANT) for c in result.checks if c.code in check_vals]
    )
    with result_area:
        # One element, so the page adds no gap between the parts (the phone copy of the rule is hidden on desktop).
        st.html(
            how_desk
            + T.result_block(line.chip, line.tone, line.sentence, flip, settings, "", settings_short)
            + how_phone
            + checks_html
        )

    with right:
        # The checks and the approver sit above, so the boxes carry the money: what the deal brings in, what it keeps
        # and the cheapest terms that would pass.
        best = search.cheapest
        # A deal that passes shows how far its price could fall and still pass. A failing deal shows its cheapest fix.
        fix_label = "Cheapest terms that pass" if failing else "Lowest price that still passes"
        if best is None and not failing:
            cheapest_kpi = (fix_label, "As written", "every check passes", False)
        elif best is None:
            cheapest_kpi = (fix_label, "None found", "see the reason above", True)
        else:
            rise = search.rise_pct(best)
            cheapest_kpi = (
                fix_label,
                money(best.net_acv),
                f"a year, {best.term}-month term, {'+' if rise >= 0 else '−'}{abs(rise) * 100:.1f}% vs these terms",
                False,
            )
        st.html(
            T.kpi_grid(
                [
                    (
                        "Net contract value a year",
                        money(pricing.net_acv),
                        f"list {money(pricing.list_acv)}, {pct1(pricing.blended_discount_pct)} off overall",
                        False,
                    ),
                    (
                        "Gross profit a year",
                        money(econ.gross_profit),
                        "after serving, support and onboarding",
                        False,  # the check row above already marks the margin
                    ),
                    cheapest_kpi,
                ]
            )
        )
        mults = [0.5, 1.0, 1.5, 2.0, 3.0, 4.0]
        if terms.actual_monthly_units and 0 < pool / terms.actual_monthly_units < 4:
            mults.append(round(pool / terms.actual_monthly_units, 4))
        grid = np.array(sorted(set(mults)))
        curve = margin_compression_curve(terms, costs, grid)
        no_overage_charged = terms.net_overage_rate <= 0
        plotted = (
            [("With Overage Pricing", "these terms", T.RED, "solid")]
            if no_overage_charged
            else [
                ("With Overage Pricing", "these terms", T.INK, "solid"),
                ("Seat Only (No Overage)", "overage not charged", T.RED, "solid"),
            ]
        )
        # When overage is priced below its floor, show the same deal with overage at the floor: the fix the floor implies.
        disc_factor = (1 - terms.contract_discount_pct) if terms.discount_applies_to_overage else 1.0
        has_floor_line = False
        if not no_overage_charged and 0 < terms.net_overage_rate < floor_rate - 0.005:
            m_floor = floor_rate / (terms.overage_unit_price * disc_factor)
            if 0.5 <= m_floor <= 3.0:
                floor_terms = terms.model_copy(update={"overage_multiplier": m_floor})
                curve["At floor"] = margin_compression_curve(floor_terms, costs, grid)["With Overage Pricing"]
                plotted.insert(1, ("At floor", "at the floor", T.GREY, "dash"))
                has_floor_line = True

        unit_cost = costs.blended_cost_per_unit
        if no_overage_charged:
            inside = "No overage is charged, so usage past the pool adds cost and no revenue."
        else:
            rate = terms.net_overage_rate
            inc = (rate * (1 - costs.support_and_se_pct_of_acv) - unit_cost) / rate
            flat = pct1(inc) == pct1(econ.gross_margin_pct)
            inside = (
                f"At {format_currency(rate, 2)} each extra million tokens earns the same {pct1(inc)} as the deal, so "
                "margin stays level as usage grows."
                if flat
                else f"At {format_currency(rate, 2)} each extra million tokens earns {pct1(inc)}, so margin moves toward "
                "it as usage grows."
            )
        st.html(T.chart_title("Gross margin as usage grows", inside))

        def margin_figure(phone: bool) -> go.Figure:
            """Wide screens label each line at its end. Phones get the plot at full width and a key under it."""
            fig = go.Figure()
            for series, name, color, dash in plotted:
                fig.add_trace(
                    go.Scatter(
                        x=curve["Usage Multiplier"],
                        y=curve[series] * 100,
                        mode="lines+markers",
                        name=name,
                        showlegend=False,
                        line=dict(color=color, width=2.5, dash=dash),
                        marker=dict(size=6),
                        hovertemplate=name + "<br>%{x:.2f}x forecast<br>%{y:.1f}%<extra></extra>",
                    )
                )
            # Direct labels at the right end, highest first. Labels that finish close together spread evenly around
            # their lines, so each stays as near its own line as the spacing allows and the order never changes.
            ends = sorted(((curve[s_].iloc[-1] * 100, n_, c_) for s_, n_, c_, _ in plotted), key=lambda t: -t[0])
            lo_y = min(float((curve[s_] * 100).min()) for s_, _, _, _ in plotted)
            hi_y = max(float((curve[s_] * 100).max()) for s_, _, _, _ in plotted)
            target = policy.target_gm_pct * 100
            # A round tick step that keeps the axis to about six ticks, even when extreme inputs send margin far below 0.
            raw = max(25.0, (max(target, hi_y) - min(0.0, lo_y)) / 6)
            mag = 10 ** math.floor(math.log10(raw))
            step = int(next(m_ * mag for m_ in (1, 2.5, 5, 10) if m_ * mag >= raw))
            y_lo = step * math.floor((min(0.0, lo_y) - 6) / step)
            y_hi = step * math.ceil((max(target, hi_y) + 6) / step)
            gap = (y_hi - y_lo) * 0.1  # one label's height in axis units
            pos = [e[0] for e in ends]
            for _ in range(len(pos)):  # settle clusters: each one centred on its lines, labels a gap apart
                groups: list[list[int]] = [[0]] if pos else []
                for i in range(1, len(pos)):
                    if pos[groups[-1][-1]] - pos[i] < gap - 1e-9:
                        groups[-1].append(i)
                    else:
                        groups.append([i])
                for g in groups:
                    mid = sum(ends[i][0] for i in g) / len(g) + gap * (len(g) - 1) / 2
                    for k, i in enumerate(g):
                        pos[i] = mid - k * gap
            for (yv, name, color), ypos in zip([] if phone else ends, pos, strict=False):
                fig.add_annotation(
                    x=4,
                    y=ypos,
                    text=f" {yv:.1f}% {name}".replace("-", "−"),
                    showarrow=False,
                    xanchor="left",
                    font=dict(color=color, size=12),
                )
            # The target is named on the axis, so its label can never sit on a line.
            # Drawn only across the data, so it never runs through the end labels.
            fig.add_shape(
                type="line",
                x0=float(curve["Usage Multiplier"].iloc[0]),
                x1=4,
                y0=target,
                y1=target,
                line=dict(color=T.MUTED, width=1.2, dash="dash"),
            )
            ticks: list[float] = [float(t_) for t_ in range(int(y_lo), int(y_hi) + 1, step) if abs(t_ - target) >= 6]
            ticks = sorted([*ticks, target])
            tick_text = [
                (f"{pctr(policy.target_gm_pct)} target" if t_ == target else f"{t_:.0f}%").replace("-", "−") for t_ in ticks
            ]
            if pool and terms.actual_monthly_units and pool / terms.actual_monthly_units < 4:
                fig.add_vline(x=pool / terms.actual_monthly_units, line=dict(color=T.LIGHT, width=1, dash="dot"))
            if pool and terms.actual_monthly_units and pool / terms.actual_monthly_units < 4 and not phone:
                fig.add_annotation(
                    x=pool / terms.actual_monthly_units,
                    y=0,
                    yref="paper",
                    text=" Included pool",
                    showarrow=False,
                    font=dict(color=T.MUTED, size=11),
                    xanchor="left",
                    yanchor="bottom",
                )
            T.base_layout(fig, height=230, showlegend=False)
            fig.update_layout(margin=dict(l=10, r=14 if phone else 150, t=10, b=10))
            fig.update_xaxes(
                title=T.axis_title("Usage, multiple of forecast"),
                tickvals=[0.5, 1, 2, 3, 4],
                ticktext=["0.5x", "1x", "2x", "3x", "4x"],
            )
            fig.update_yaxes(title=T.axis_title("Gross margin"), range=[y_lo, y_hi], tickvals=ticks, ticktext=tick_text)
            return fig

        ends_text = [
            (f"{n_[0].upper() + n_[1:]}: {curve[s_].iloc[-1] * 100:.1f}% at 4x".replace("-", "−"), c_, d_ == "dash")
            for s_, n_, c_, d_ in plotted
        ]
        with st.container(key="desk_margin"):
            st.plotly_chart(margin_figure(False), config=T.PLOT_CONFIG, width="stretch", key="margin_desk")
        with st.container(key="phone_margin"):
            st.plotly_chart(margin_figure(True), config=T.PLOT_CONFIG, width="stretch", key="margin_phone")
            st.html(T.line_key(ends_text))
        start = "half of forecast usage" if grid[0] >= 0.5 else f"the included pool ({grid[0]:.2f}x forecast)"
        note = (
            f"From {start} to four times forecast. The {format_currency(floor_rate, 2)} overage floor is "
            f"the rate at which added usage earns the {pctr(policy.target_gm_pct)} target after serving and support cost."
        )
        if has_floor_line or no_overage_charged:
            note += f" Price overage below it and each extra token earns less than the {pctr(policy.target_gm_pct)} target."
        st.html(T.note(note))
        columns = {"Usage, x forecast": [f"{m:.2f}x" for m in curve["Usage Multiplier"]]}
        for series, name, _, _ in plotted:
            columns[name[0].upper() + name[1:]] = [pct1(v) for v in curve[series]]
        with st.expander("Show as table"):
            st.dataframe(pd.DataFrame(columns), hide_index=True, width="stretch")

    # ---------------------------------------------------------------- where the money goes, beside the inputs
    with right:
        st.html('<div class="wb-hr"></div>')
        # Waterfall from list price to gross profit: where the contract value goes, a year.
        flow = [
            ("List price", pricing.list_acv, "absolute"),
            ("Discount", -pricing.discount_annual, "relative"),
            ("Net contract value", pricing.net_acv, "total"),
            ("Inference", -econ.inference_cogs, "relative"),
            ("Infrastructure", -econ.infra_cogs, "relative"),
            ("Support and SE", -econ.support_se_cogs, "relative"),
            ("Onboarding", -econ.onboarding_amortized, "relative"),
            ("Gross profit", econ.gross_profit, "total"),
        ]
        flow = [x for x in flow if x[2] != "relative" or abs(x[1]) >= 0.5]
        st.html(
            T.chart_title(
                "From list price to gross profit, a year",
                "Each bar adds to or takes from the running total. Onboarding is spread over the "
                f"{terms.contract_term_months}-month term.",
            )
        )
        wf = go.Figure(
            go.Waterfall(
                orientation="h",
                y=[x[0] for x in flow],
                x=[x[1] for x in flow],
                measure=[x[2] for x in flow],
                text=(flow_labels := T.waterfall_labels([x[1] for x in flow], [x[2] for x in flow])),
                textposition="outside",
                textfont=dict(color=T.INK),
                connector=dict(line=dict(color=T.RULE, width=1)),
                increasing=dict(marker=dict(color=T.GREY)),
                decreasing=dict(marker=dict(color=T.LIGHT)),
                totals=dict(marker=dict(color=T.INK)),
                cliponaxis=False,
                hovertemplate="%{y}: %{x:$,.0f}<extra></extra>",
            )
        )
        T.base_layout(wf, height=300, showlegend=False)
        wf.update_layout(margin=dict(l=10, r=10, t=10, b=10))
        wf.update_yaxes(autorange="reversed", showgrid=False)
        levels = [0.0]
        for _, amount, kind in flow:
            levels.append(amount if kind != "relative" else levels[-1] + amount)
        # Room for the value labels outside the bars on both ends, sized to the whole range so a phone never clips them.
        low, high = min(0.0, min(levels)), max(levels)
        pad = (high - low) * 0.3
        x_lo = low - pad if low < 0 else 0.0
        x_top = high + pad
        span = x_top - x_lo  # the whole axis, so a deep loss still gets four or five ticks
        x_step = 10 ** math.floor(math.log10(span / 2)) if span > 0 else 1
        while span / x_step > 4:
            x_step *= 2
        x_ticks = [i * x_step for i in range(math.floor(x_lo / x_step), int(x_top // x_step) + 1)]
        wf.update_xaxes(
            range=[x_lo, x_top],
            tickvals=x_ticks,
            ticktext=T.tick_labels(x_ticks, flow_labels),
            tickangle=0,
            title=T.axis_title("Dollars a year"),
        )
        st.plotly_chart(wf, config=T.PLOT_CONFIG, width="stretch")
        st.html(T.note(discount_bridge(terms, pricing)))

    # ---------------------------------------------------------------- the fix
    st.html('<div class="wb-hr"></div>')
    st.markdown("#### Cheapest terms that pass" if failing else "#### Lowest price that still passes")
    st.html(
        T.note(
            f"List prices stay fixed. The search changes only term, discount, overage price (up to {cap:g}x list) and "
            f"included pool. Margin must clear {pct1(search.target_gm_pct)}: the {pctr(policy.target_gm_pct)} target "
            f"plus a {cushion * 100:g}-point cushion."
        )
    )
    rows = []
    marker = ", cheapest" if failing else ", lowest price"
    for term_m in (12, 24, 36):
        cand = search.by_term[term_m]
        rows.append(
            {
                "Term": f"{term_m} months" + (marker if cand is not None and cand is search.cheapest else ""),
                "Annual value": format_currency(cand.net_acv) if cand else "None found",
                "Total contract value": format_currency(cand.total_contract_value) if cand else "",
                "Margin": pct1(cand.gross_margin_pct) if cand else "",
                "Change in annual price": (f"{search.rise_pct(cand) * 100:+.1f}%".replace("-", "−") if cand else ""),
                "Changes": tokens(" · ".join(cand.changes)) if cand else "",
            }
        )
    st.html(T.table_and_cards(rows, ["Annual value", "Total contract value", "Margin", "Change in annual price", "Changes"]))
    btns = st.columns(3)
    for col, term_m in zip(btns, (12, 24, 36)):
        cand = search.by_term[term_m]
        col.button(
            f"Load the {term_m}-month terms",
            disabled=cand is None,
            on_click=on_load_terms,
            args=(values_from_terms(cand.terms, preset) if cand else {},),
            key=f"load-{term_m}",
            width="stretch",
        )
    if search.cheapest is None:
        reason = {
            "no_rate": "usage past the pool is free at a $0 list overage rate, so the price book needs an overage rate",
            "floor": f"the overage floor is above {cap:g}x the list rate, so the price book needs fixing first",
            "payback": "packages that clear margin still miss payback at this CAC",
            "margin": "no discount, pool or overage within the bounds reaches the margin bar at these list prices",
        }.get(search.reason_none, "no package clears every check")
        st.html(T.note(f"No compliant terms within the bounds: {reason}."))
    if search.cheapest is not None:
        st.html(
            T.note(
                "Totals hold year-one usage and cost flat. Discount and overage trade off at a fixed forecast, so a row "
                "can cut the discount further than the limit requires. Longer terms are often cheaper a year because "
                "onboarding spreads over more months and the discount limit rises."
            )
        )

    memo = deal_memo(PRESET_LABELS[preset], terms, result, line, flip, search, levers, scen.unit_label)
    st.download_button(
        "Download the approval memo (.md)",
        tokens(memo_to_markdown(memo)),
        file_name=f"deal_memo_{preset}.md",
        mime="text/markdown",
    )
    st.html(T.note(NEXT_STEP))

# --------------------------------------------------------------------------
# Assumptions: every value set for the example, editable, with the verdict on top
# --------------------------------------------------------------------------

assumptions_tab(T.result_block(line.chip, line.tone, line.sentence, "", settings, "", settings_short), preset, dflt)

# --------------------------------------------------------------------------
# Method: rendered only when open
# --------------------------------------------------------------------------

with tabs[2]:
    if tabs[2].open:
        rb = ROBUSTNESS_EVIDENCE
        st.markdown("#### How the numbers are built")
        st.markdown(
            "- **Revenue.** Net contract value = (platform fee or commit + seats × seat price) × (1 − discount) + add-ons + "
            "overage units × overage rate, a month, times 12.\n"
            "- **Cost.** Forecast tokens × blended unit cost, which mixes the frontier and small model by the routed "
            "share and bills cached input at the cache-read discount. Fixed infrastructure, support (a share of billed "
            "value) and onboarding (spread over the term) complete the cost.\n"
            "- **Overage floor.** The net overage rate at which added usage earns the target margin: "
            "unit cost ÷ (1 − support share − target).\n"
            "- **CAC payback.** Months of gross profit, following the customer through churn, seat expansion and usage "
            "growth, until the CAC is recovered.\n"
            "- **Search.** For each term it tries the negotiable terms (discount, overage price and included pool) "
            "in quotable steps and keeps the cheapest package that passes every check. The step rules are in "
            "docs/METHODOLOGY.md."
        )
        st.markdown("#### The four checks")
        rule_for = {
            "GM-01": f"At least {pctr(policy.target_gm_pct)}. Below {pctr(policy.floor_gm_pct)}, VP Finance signs off.",
            "DSC-01": f"Within {pctr(limit)} for a {terms.contract_term_months}-month term.",
            "PAY-01": f"Within {policy.max_payback_months:g} months.",
            "OVG-01": "At or above the overage floor.",
        }
        show_table(
            pd.DataFrame(
                {
                    "Check": [CHECK_NAME.get(c.code, c.code) for c in result.checks],
                    "Rule": [rule_for.get(c.code, "") for c in result.checks],
                    "This deal": [
                        {
                            DealStatus.COMPLIANT: "Passes",
                            DealStatus.REVIEW: "Fails: deal desk signs off",
                            DealStatus.BLOCKED: "Fails: VP Finance signs off",
                        }[c.status]
                        for c in result.checks
                    ],
                }
            ).set_index("Check")
        )
        matrix = approval_matrix(policy, terms.contract_term_months)
        m_row, m_col = matrix_cell(policy, terms, econ.gross_margin_pct)
        approver_short = {s_.approver: APPROVER_SHORT[s_] for s_ in DealStatus}
        shown = matrix.apply(lambda c: c.map(approver_short))

        def plain(label: str) -> str:
            # Middle bands name which side owns each boundary: a 25% discount is "up to 25%", never "25% to 40%".
            label = re.sub(r"^GM (\S+) to (\S+)$", r"Margin \1 to under \2", label)
            label = re.sub(r"^Discount (\S+) to (\S+)$", r"Discount over \1, up to \2", label)
            return (
                label.replace("GM >= ", "Margin at least ")
                .replace("GM < ", "Margin below ")
                .replace("Discount <= ", "Discount up to ")
                .replace("Discount > ", "Discount over ")
            )

        shown.index = [plain(str(i)) for i in shown.index]
        shown.index.name = "Gross margin"
        shown.columns = [plain(str(c)) for c in shown.columns]
        shown.iat[m_row, m_col] = f"▶ {shown.iat[m_row, m_col]}"
        st.markdown(f"**Who approves, by margin and discount, for a {terms.contract_term_months}-month term**")
        show_table(shown)
        st.caption(
            f"▶ marks this deal. Two checks can send a deal past its cell: payback over {policy.max_payback_months:g} "
            f"months goes to the deal desk and over {policy.blocked_payback_months:g} months to VP Finance. Overage "
            "below its floor also goes to the deal desk."
        )

        st.markdown("#### Choices built in")
        st.markdown(
            (
                "- On these terms the discount also applies to overage, so usage is priced below list. The default "
                "applies it to seats and the platform fee only, so usage risk stays priced at the margin.\n"
                if terms.discount_applies_to_overage
                else "- The discount applies to seats and the platform fee only, so usage risk stays priced at the "
                "margin. This is the default.\n"
            )
            + "- Approval is tested at forecast usage. Inside the included pool every deal looks healthy.\n"
            "- List prices and the platform fee are price-book decisions, so the search never moves them. A deal desk "
            "negotiates terms. It does not reprice the product one deal at a time.\n"
            "- A packaging tier should include no more usage than its price carries at the target margin. In this "
            "repository, model/packaging.py computes that usage limit for each tier."
        )
        st.markdown("#### What the checks show and what they do not")
        st.markdown(
            f"On {rb['deals']:,.0f} random synthetic deals drawn from wide ranges, the overage floor held as an identity, "
            f"every one of the {rb['found']:,.0f} packages the search returned passed all four checks and none fell below "
            "the lowest value that can reach the margin bar. That shows the code does what its formulas say. It does not "
            "show the policy is right for a real company, which needs real deals. The full audit is in the "
            f"[README]({README})."
        )
        st.markdown("#### Where the model stops")
        st.markdown(
            "- Forecast usage is an input. Real deals miss forecasts, which is why margin is tested up to four times "
            "forecast.\n"
            "- Serving cost and usage are held flat over the term. A 36-month deal locks in today’s price while both move.\n"
            "- Cache-write premiums and multi-model mixes beyond two models are left out.\n"
            f"- {NEXT_STEP}"
        )
        st.caption(
            f"Model token prices come from public list pages, checked {CHECKED_ON:%B} {CHECKED_ON.day}, "
            f"{CHECKED_ON.year}. The price table and every assumption are in the [README]({README})."
        )

st.html(
    T.footer(
        "",
        LINKS,
    )
)
