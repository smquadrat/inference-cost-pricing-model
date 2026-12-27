"""Inference-cost deal review: can this AI deal be approved as written? If not, what is the cheapest fix?

One question on one screen, then a Method tab. Every number comes from model/. ui/ holds the
look, the field registry and session state. Audits and secondary analyses live in the README.
"""

from __future__ import annotations

import math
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
    build_inputs,
    defaults_for,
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
CHECK_NAME = {"GM-01": "Gross margin", "DSC-01": "Discount", "PAY-01": "CAC payback", "OVG-01": "Overage rate"}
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
    clear_all()


def on_load_terms(values: dict[str, Any]) -> None:
    load_values([BY_KEY[k] for k in values], values)


def discount_bridge(terms: Any, pricing: Any) -> str:
    """One line that reconciles the contract discount with the discount on the whole list value."""
    d = terms.contract_discount_pct
    parts = [("seats and the platform fee", pricing.list_platform_monthly + pricing.list_seat_monthly)]
    left_out: list[tuple[str, float]] = []
    for name, amount, applies in (
        ("overage", pricing.list_overage_monthly, terms.discount_applies_to_overage),
        ("add-ons", pricing.list_addon_monthly, terms.discount_applies_to_addons),
    ):
        if amount > 0:
            (parts if applies else left_out).append((name, amount))
    base = sum(a for _, a in parts) * 12
    on = " and ".join(n for n, _ in parts) if len(parts) < 3 else "seats, the platform fee, overage and add-ons"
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


# --------------------------------------------------------------------------
# Page
# --------------------------------------------------------------------------

st.html(T.header(APP_NAME, [LINKS[0], LINKS[2]]))
tabs = st.tabs(["Deal check", "Method"], key="tab", on_change="rerun")

with tabs[0]:
    head_l, head_r = st.columns([2, 1], vertical_alignment="bottom")
    head_l.html(T.title(APP_NAME, "For a deal desk: can this AI deal be approved as written? If not, what is the cheapest fix?"))
    head_r.segmented_control(
        "Preset",
        list(PRESET_LABELS.values()),
        default=PRESET_LABELS["coding"],
        key="p",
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
        for group, tag in (("Deal terms", ""), ("Usage and cost", "assumptions"), ("Payback", "assumption")):
            st.html(T.group_label(group, tag))
            fs = [f for f in bench if f.group == group]
            for i in range(0, len(fs), 2):
                cols = st.columns(2)
                for col, f in zip(cols, fs[i : i + 2]):
                    values[f.key] = render(f, dflt, col)
        b1, b2 = st.columns(2)
        open_dialog = b1.button("All assumptions", width="stretch")
        b2.button("Reset", on_click=on_reset, width="stretch")

    for f in FIELDS:
        if f.key not in values:
            values[f.key] = current(f, dflt)

    try:
        terms, costs, cohort, policy, cushion = build_inputs(scen, preset, values)
    except ValidationError as exc:
        st.error("Inputs failed validation. " + "; ".join(e["msg"] for e in exc.errors()))
        st.stop()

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
    flip = flip.replace("per unit", per)
    cohort_result = simulate_cohort_nrr(terms, costs, cohort)
    payback = cohort_result.cac_payback_months
    floor_rate = result.adjustments.overage_floor
    limit = policy.standard_discount_limit(terms.contract_term_months)
    failing = {c.code for c in result.checks if c.status is not DealStatus.COMPLIANT}

    changed = [f for f in FIELDS if f.where != "bench" and f.key in dflt and differs(values.get(f.key), dflt[f.key])]
    settings = (
        f"Policy: {pctr(policy.target_gm_pct)} margin target, {cushion * 100:g}-pt cushion for fixes · "
        f"{pctr(limit)} discount limit at {terms.contract_term_months} months · payback within "
        f"{policy.max_payback_months:g} months · overage cap {cap:g}x"
        + (f" · {len(changed)} other assumption{'s' if len(changed) > 1 else ''} changed" if changed else "")
    )
    settings_short = f"{pctr(policy.target_gm_pct)} target · {pctr(limit)} limit at {terms.contract_term_months} mo" + (
        f" · {len(changed)} changed" if changed else ""
    )

    pool = terms.total_included_units
    per_seat = f"{terms.actual_monthly_units / terms.committed_seats:,.1f}M per seat, " if terms.committed_seats else ""
    pool_x = f"{terms.actual_monthly_units / pool:.1f}x the pool" if pool else "no included pool"
    after_discount = ", after discount" if terms.discount_applies_to_overage else ""
    derived_slot.html(
        T.derived(
            f"Overage {format_currency(terms.net_overage_rate, 2)} per M ({terms.overage_multiplier:.2f}x the "
            f"{format_currency(terms.overage_unit_price, 2)} list rate{after_discount}). "
            f"Forecast {per_seat}{pool_x}. Blended unit cost {format_currency(costs.blended_cost_per_unit, 2)} per M "
            "after caching and routing."
        )
    )

    with result_area:
        st.html(T.result_block(line.chip, line.tone, line.sentence, flip, settings, line.detail, settings_short))
        st.html(
            T.note(
                f"Synthetic deal. All {ROBUSTNESS_EVIDENCE['found']:,.0f} packages found across "
                f"{ROBUSTNESS_EVIDENCE['deals']:,.0f} random synthetic deals passed every check. That tests the code, "
                "not whether the policy fits a real company."
            )
        )

    with right:
        if terms.overage_units > 0:
            ovg_kpi = (
                "Overage rate vs floor",
                format_currency(terms.net_overage_rate, 2),
                f"floor {format_currency(floor_rate, 2)}",
                "OVG-01" in failing,
            )
        else:
            ovg_kpi = ("Overage rate vs floor", "No overage", "forecast sits inside the pool", False)
        payback_txt = "not recovered" if math.isinf(payback) else f"{payback:.1f} months"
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
                        "Gross margin",
                        pct1(econ.gross_margin_pct),
                        f"target {pctr(policy.target_gm_pct)}, floor {pctr(policy.floor_gm_pct)}",
                        "GM-01" in failing,
                    ),
                    ovg_kpi,
                    (
                        "Approval route",
                        APPROVER_SHORT[result.status],
                        f"payback {payback_txt.replace(' months', ' mo')}, limit {policy.max_payback_months:g}",
                        "PAY-01" in failing,
                    ),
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
                ("Seat Only (No Overage)", "no overage", T.RED, "solid"),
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
            inside = f"Each extra million tokens earns {pct1(inc)} at {format_currency(rate, 2)}" + (
                ", the same as the deal, so the line is flat." if flat else ", so margin moves toward it."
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
            # Direct labels at the right end, spread so lines that finish close together never collide.
            ends = sorted(((curve[s_].iloc[-1] * 100, n_, c_) for s_, n_, c_, _ in plotted), key=lambda t: t[0])
            lo_y = min(float((curve[s_] * 100).min()) for s_, _, _, _ in plotted)
            hi_y = max(float((curve[s_] * 100).max()) for s_, _, _, _ in plotted)
            y_lo, y_hi = min(0.0, lo_y - 8), max(policy.target_gm_pct * 100 + 12, hi_y + 8)
            gap = (y_hi - y_lo) * 0.1
            last = -1e9
            for yv, name, color in [] if phone else ends:
                ypos = max(yv, last + gap)
                fig.add_annotation(
                    x=4, y=ypos, text=f" {yv:.1f}% {name}", showarrow=False, xanchor="left", font=dict(color=color, size=12)
                )
                last = ypos
            fig.add_hline(
                y=policy.target_gm_pct * 100,
                line=dict(color=T.MUTED, width=1.2, dash="dash"),
                annotation_text=f"{pctr(policy.target_gm_pct)} target",
                annotation_position="top left",
                annotation_font=dict(color=T.MUTED, size=12),
            )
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
            T.base_layout(fig, height=205, showlegend=False)
            fig.update_layout(margin=dict(l=10, r=14 if phone else 118, t=10, b=10))
            fig.update_xaxes(
                title=None, ticksuffix="x forecast", tickvals=[0.5, 1, 2, 3, 4], ticktext=["0.5x", "1x", "2x", "3x", "4x"]
            )
            fig.update_yaxes(title=None, ticksuffix="%", range=[y_lo, y_hi])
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
            note += " Price overage below it and every extra token dilutes margin."
        st.html(T.note(note))
        columns = {"Usage, x forecast": [f"{m:.2f}x" for m in curve["Usage Multiplier"]]}
        for series, name, _, _ in plotted:
            columns[name[0].upper() + name[1:]] = [pct1(v) for v in curve[series]]
        with st.expander("Show as table"):
            st.dataframe(pd.DataFrame(columns), hide_index=True, width="stretch")

    # ---------------------------------------------------------------- the fix
    st.html('<div class="wb-hr"></div>')
    st.markdown("#### Cheapest terms that pass")
    st.html(
        T.note(
            f"List prices stay fixed. The search moves only what a buyer negotiates: term, discount, overage multiple "
            f"(up to {cap:g}x list) and included pool. Margin must clear {pct1(search.target_gm_pct)}, the "
            f"{pctr(policy.target_gm_pct)} target plus a {cushion * 100:g}-point cushion so rounding cannot tip a "
            "loaded deal back under it."
        )
    )
    rows = []
    for term_m in (12, 24, 36):
        cand = search.by_term[term_m]
        rows.append(
            {
                "Term": f"{term_m} months",
                "Annual value": format_currency(cand.net_acv) if cand else "None found",
                "Total contract value": format_currency(cand.total_contract_value) if cand else "",
                "Margin": pct1(cand.gross_margin_pct) if cand else "",
                "Annual vs these terms": (f"{search.rise_pct(cand) * 100:+.1f}%" if cand else ""),
                "Changes": " · ".join(cand.changes).replace("per unit", per) if cand else "",
            }
        )
    st.html(T.table_and_cards(rows, ["Annual value", "Total contract value", "Margin", "Annual vs these terms", "Changes"]))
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
    if search.cheapest is not None and math.isfinite(search.analytic_min.get(12, math.inf)):
        st.html(
            T.note(
                "At a fixed forecast, a lower discount and a higher overage rate are two ways to charge the same "
                "revenue, so every mix that reaches the margin bar costs about the same. The search keeps the mix that "
                f"lands closest to the lowest possible annual value ({format_currency(search.analytic_min[12])} at 12 "
                "months) in whole-percent and 0.05x steps. That is why a row can cut the discount further than the "
                "limit requires."
            )
        )
    st.html(
        T.note(
            "Totals hold year-one usage and cost flat. The cheapest annual value often comes with the longest term, "
            "because onboarding is spread over more months and the discount limit rises. A longer term also locks in "
            "today’s price while serving cost and usage move, so compare the totals as well as the annual figure."
        )
    )

    # ---------------------------------------------------------------- memo
    st.markdown("#### Approval memo")
    memo = deal_memo(PRESET_LABELS[preset], terms, result, line, flip, search, levers, scen.unit_label)
    fails = [CHECK_NAME.get(c.code, c.code).lower() for c in result.checks if c.status is not DealStatus.COMPLIANT]
    if fails:
        ask = f"**Ask:** {APPROVER_SHORT[result.status].lower()} sign-off on the terms as written."
        why = f"**Fails:** {', '.join(fails[:-1]) + ' and ' + fails[-1] if len(fails) > 1 else fails[0]}."
    else:
        ask = "**Ask:** none. The AE can approve these terms."
        why = "**Passes** all four checks."
    best = search.cheapest
    fix = (
        f"**Cheapest compliant alternative:** {best.terms.contract_term_months} months at "
        f"{format_currency(best.net_acv)} a year ({search.rise_pct(best) * 100:+.1f}% against these terms)."
        if best is not None and fails
        else ""
    )
    st.markdown("  \n".join(x for x in (ask, why, fix) if x))
    st.html(T.note(discount_bridge(terms, pricing)))
    st.download_button(
        "Download the full memo (.md)", memo_to_markdown(memo), file_name=f"deal_memo_{preset}.md", mime="text/markdown"
    )
    st.html(T.note(NEXT_STEP))

if open_dialog:

    @st.dialog("All assumptions", width="large", on_dismiss="rerun")
    def assumptions_dialog() -> None:
        for group in ("Price book", "Serving cost", "Policy", "Payback"):
            fs = [f for f in FIELDS if f.where == "dialog" and f.group == group and f.applies(preset)]
            if not fs:
                continue
            st.markdown(f"**{group}**" + (" (the CAC input is on the first screen)" if group == "Payback" else ""))
            for i in range(0, len(fs), 3):
                cols = st.columns(3)
                for col, f in zip(cols, fs[i : i + 3]):
                    render(f, dflt, col)
        st.caption("Any change here shows on the first screen as another assumption changed.")
        if st.button("Done", type="primary"):
            st.rerun()

    assumptions_dialog()

# --------------------------------------------------------------------------
# Method: rendered only when open
# --------------------------------------------------------------------------

with tabs[1]:
    if tabs[1].open:
        rb = ROBUSTNESS_EVIDENCE
        st.markdown("#### How the numbers are built")
        st.markdown(
            "- **Revenue.** Net contract value = (platform fee + seats × seat price) × (1 − discount) + add-ons + "
            "overage units × overage rate, a month, times 12.\n"
            "- **Cost.** Forecast tokens × blended unit cost, which mixes the frontier and small model by the routed "
            "share and bills cached input at the cache-read discount. Fixed infrastructure, support (a share of billed "
            "value) and onboarding (spread over the term) complete the cost.\n"
            "- **Overage floor.** The net overage rate at which added usage earns the target margin: "
            "unit cost ÷ (1 − support share − target).\n"
            "- **CAC payback.** Months of gross profit, following the customer through churn, seat expansion and usage "
            "growth, until the CAC is recovered.\n"
            "- **Search.** For each term it tries the negotiable terms (discount, overage multiple and included pool) "
            "in quotable steps and keeps the cheapest package that passes every check. The step rules are in the "
            "README."
        )
        st.markdown("#### The four checks")
        rule_for = {
            "GM-01": f"At least {pctr(policy.target_gm_pct)}. Below {pctr(policy.floor_gm_pct)} needs finance.",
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
                        {DealStatus.COMPLIANT: "Passes", DealStatus.REVIEW: "Review", DealStatus.BLOCKED: "Blocked"}[c.status]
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
            return (
                label.replace("GM >= ", "Margin at least ")
                .replace("GM < ", "Margin below ")
                .replace("GM ", "Margin ")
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
                "margin. This is the default and can be changed in All assumptions.\n"
            )
            + "- Approval is tested at forecast usage. Inside the included pool every deal looks healthy.\n"
            "- List prices and the platform fee are price-book decisions, so the search never moves them. A deal desk "
            "negotiates terms. It does not reprice the product one deal at a time.\n"
            "- A packaging tier should include no more usage than its price carries at the target margin. The README "
            "checks each preset’s tiers and fences against that rule."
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
        "All deals are synthetic. Seat price, platform fee, add-ons, serving cost and policy limits are assumptions and "
        "can be changed in All assumptions.",
        LINKS,
    )
)
