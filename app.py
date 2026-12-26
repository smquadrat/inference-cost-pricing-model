"""Inference-cost deal review: a workbench for testing AI deal terms against an approval policy.

All numbers come from model/. ui/ holds the look, the field registry and session state.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from pydantic import ValidationError

from model import (
    CommitTerms,
    DealStatus,
    RampTerms,
    Scenario,
    approval_matrix,
    build_ramp_schedule,
    evaluate_guardrails,
    format_compact_currency,
    format_currency,
    format_pct,
    load_scenarios,
    matrix_cell,
    memo_to_markdown,
    packaging_table,
    ramp_summary,
    simulate_cohort_nrr,
    simulate_commit_drawdown,
)
from model.benchmarks import load_benchmarks, model_api_table, seat_product_table
from model.narrative import (
    APPROVER_SHORT,
    CAP_SENSITIVITY,
    ROBUSTNESS_EVIDENCE,
    SEARCH_EVIDENCE,
    TERM_BONUS_SWEEP,
    deal_memo,
    flip_line,
    money,
    pct0,
    pct1,
    result_line,
    try_this,
)
from model.search import DEFAULT_CUSHION, search_compliant_terms, single_lever_tests
from model.search import DEFAULT_OVERAGE_CAP as DEFAULT_CAP
from model.sensitivity import (
    breakeven_discount_table,
    cache_overage_matrix,
    discount_usage_matrix,
    margin_compression_curve,
)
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
from ui.state import current, load_values, render, share_url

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


def scenario_for(preset: str) -> Scenario:
    return SCENARIOS[PRESETS[preset]]


def defaults(preset: str) -> dict[str, Any]:
    return defaults_for(scenario_for(preset), DEFAULT_CUSHION)


def preset_now() -> str:
    return LABEL_TO_PRESET.get(str(st.session_state.get("p")), "coding")


# --------------------------------------------------------------------------
# Callbacks: every programmatic change runs here, before widgets are drawn
# --------------------------------------------------------------------------


def on_preset() -> None:
    st.session_state.pop("undo_ovp", None)
    load_values(FIELDS, defaults(preset_now()))


def on_reset() -> None:
    st.session_state.pop("undo_ovp", None)
    load_values(FIELDS, defaults(preset_now()))


def on_load_terms(values: dict[str, Any]) -> None:
    load_values([BY_KEY[k] for k in values], values)


def on_seat_only(current_rate: float) -> None:
    st.session_state["undo_ovp"] = current_rate
    load_values([BY_KEY["ovp"]], {"ovp": 0.0})


def on_undo_seat_only() -> None:
    load_values([BY_KEY["ovp"]], {"ovp": st.session_state.pop("undo_ovp")})


# --------------------------------------------------------------------------
# Page
# --------------------------------------------------------------------------

st.html(T.header(APP_NAME, LINKS))
tabs = st.tabs(["Deal check", "Margin drivers", "Compliant terms", "Contract options", "Approval memo", "Method"])

with tabs[0]:
    head_l, head_r = st.columns([2, 1], vertical_alignment="bottom")
    head_l.html(
        T.title(
            APP_NAME,
            "For a deal desk deciding whether an AI deal can be approved as written. Set the terms, usage and model "
            "costs. The model prices the deal, tests margin as usage grows and applies the approval policy.",
        )
    )
    head_r.segmented_control(
        "Preset",
        list(PRESET_LABELS.values()),
        default=PRESET_LABELS["coding"],
        key="p",
        bind="query-params",
        on_change=on_preset,
        label_visibility="collapsed",
    )
    preset = preset_now()
    scen = scenario_for(preset)
    dflt = defaults(preset)
    result_area = st.container()
    left, right = st.columns([1, 2], gap="medium")

    with left, st.container(border=True):
        bench = [f for f in FIELDS if f.where == "bench" and f.applies(preset)]
        values: dict[str, Any] = {}
        for group, tag in (("Deal terms", ""), ("Usage and cost", "assumptions")):
            st.html(T.group_label(group, tag))
            fs = [f for f in bench if f.group == group]
            for i in range(0, len(fs), 2):
                cols = st.columns(2)
                for col, f in zip(cols, fs[i : i + 2]):
                    values[f.key] = render(f, dflt, col)
        b1, b2 = st.columns(2)
        open_dialog = b1.button("All assumptions", width="stretch")
        b2.button("Reset", on_click=on_reset, width="stretch")
        derived_slot = st.empty()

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
    stress = try_this(result, search)
    cohort_result = simulate_cohort_nrr(terms, costs, cohort)
    floor_rate = result.adjustments.overage_floor
    limit = policy.standard_discount_limit(terms.contract_term_months)
    failing = {c.code for c in result.checks if c.status is not DealStatus.COMPLIANT}

    bonus24 = policy.term_discount_bonus_pct.get(24, 0) * 100
    bonus36 = policy.term_discount_bonus_pct.get(36, 0) * 100
    settings = (
        f"Policy: {pct0(policy.target_gm_pct)} margin target · {pct0(policy.max_standard_discount_pct)} discount limit "
        f"(+{bonus24:.0f} points at 24 months, +{bonus36:.0f} at 36) · {cushion * 100:g}-point cushion · "
        f"overage cap {cap:g}x list"
    )
    settings_short = (
        f"{pct0(policy.target_gm_pct)} target · {pct0(limit)} limit at {terms.contract_term_months} mo · "
        f"{cushion * 100:g}-pt cushion"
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
        undo_rate = st.session_state.get("undo_ovp")
        if undo_rate is not None and terms.overage_unit_price == 0:
            u1, u2 = st.columns([4, 1], vertical_alignment="center")
            seat_curve = margin_compression_curve(terms, costs, np.array([1.0, 4.0]))["With Overage Pricing"].tolist()
            u1.html(
                T.note(
                    f"Overage is set to zero for this test (it was {format_currency(undo_rate, 2)} per M at list). "
                    f"Margin is {pct1(seat_curve[0])} at forecast usage and {pct1(seat_curve[1])} at four times forecast, "
                    "because usage past the pool earns nothing. Share links do not carry this change."
                )
            )
            u2.button("Undo", on_click=on_undo_seat_only, type="tertiary")
        elif stress.seat_only:
            st.button(
                stress.label,
                on_click=on_seat_only,
                args=(float(terms.overage_unit_price),),
                help=stress.explains,
                type="tertiary",
            )
        elif stress.terms is not None:
            st.button(
                stress.label,
                on_click=on_load_terms,
                args=(values_from_terms(stress.terms, preset),),
                help=stress.explains,
                type="tertiary",
            )
        st.html(
            T.note_with_detail(
                f"Checked on {ROBUSTNESS_EVIDENCE['deals']:,.0f} random deals and a {SEARCH_EVIDENCE['deals']:,.0f}-deal grid.",
                "The Method tab has the audit.",
            )
        )
        addon_note = f", including {money(pricing.addon_arr)} add-ons" if pricing.addon_arr else ""
        if terms.overage_units > 0:
            ovg_kpi = (
                "Overage rate vs floor",
                format_currency(terms.net_overage_rate, 2),
                f"floor {format_currency(floor_rate, 2)} for the {pct0(policy.target_gm_pct)} target",
                "OVG-01" in failing,
            )
        else:
            ovg_kpi = ("Overage rate vs floor", "No overage", "forecast sits inside the pool", False)
        st.html(
            T.kpi_grid(
                [
                    ("Net contract value a year", money(pricing.net_acv), f"list {money(pricing.list_acv)}{addon_note}", False),
                    (
                        "Gross margin",
                        pct1(econ.gross_margin_pct),
                        f"target {pct0(policy.target_gm_pct)}, floor {pct0(policy.floor_gm_pct)}",
                        "GM-01" in failing,
                    ),
                    ovg_kpi,
                    (
                        "Approval route",
                        APPROVER_SHORT[result.status],
                        f"AE limit: {pct0(limit)} discount, {pct0(policy.target_gm_pct)} margin",
                        False,
                    ),
                ]
            )
        )

    with right:
        view = st.segmented_control(
            "Chart",
            ["Margin as usage grows", "List price to gross profit"],
            default="Margin as usage grows",
            key="view",
            label_visibility="collapsed",
        )
        compact = 250
        if view == "List price to gross profit":
            st.html(
                T.chart_title("List price to gross profit, for these terms", "Annual figures. Support is costed on billed value.")
            )
            steps = [
                ("List value", pricing.list_acv, "absolute"),
                ("Contract discount", -pricing.discount_annual, "relative"),
                ("Net contract value", pricing.net_acv, "total"),
                ("Inference cost", -econ.inference_cogs, "relative"),
                ("Fixed infrastructure", -econ.infra_cogs, "relative"),
                ("Support and SE", -econ.support_se_cogs, "relative"),
                ("Onboarding, amortized", -econ.onboarding_amortized, "relative"),
                ("Gross profit", econ.gross_profit, "total"),
            ]
            fig = go.Figure(
                go.Waterfall(
                    orientation="h",
                    y=[s[0] for s in steps],
                    x=[s[1] for s in steps],
                    measure=[s[2] for s in steps],
                    text=[format_compact_currency(s[1]) for s in steps],
                    textposition="outside",
                    textfont=dict(color=T.INK),
                    connector=dict(line=dict(color=T.RULE, width=1)),
                    increasing=dict(marker=dict(color=T.GREY)),
                    decreasing=dict(marker=dict(color=T.LIGHT)),
                    totals=dict(marker=dict(color=T.INK)),
                    hovertemplate="%{y}: %{x:$,.0f}<extra></extra>",
                    cliponaxis=False,
                )
            )
            T.base_layout(fig, height=compact, showlegend=False)
            fig.update_yaxes(autorange="reversed", showgrid=False)
            fig.update_xaxes(tickprefix="$", tickformat="~s", range=[0, pricing.list_acv * 1.25])
            st.plotly_chart(fig, config=T.PLOT_CONFIG, width="stretch")
            table = pd.DataFrame({"Line": [s[0] for s in steps], "Annual": [format_currency(s[1]) for s in steps]})
            chart_note = "Annual figures for these terms. Support is costed on billed value."
        else:
            mults = [0.5, 1.0, 1.5, 2.0, 3.0, 4.0]
            if terms.actual_monthly_units and 0 < pool / terms.actual_monthly_units < 4:
                mults.append(round(pool / terms.actual_monthly_units, 4))
            curve = margin_compression_curve(terms, costs, np.array(sorted(set(mults))))
            fig = go.Figure()
            no_overage_charged = terms.net_overage_rate <= 0
            plotted = (
                [("With Overage Pricing", "These terms, no overage charged", T.RED)]
                if no_overage_charged
                else [
                    ("With Overage Pricing", "These terms, with overage", T.INK),
                    ("Seat Only (No Overage)", "Same deal without overage", T.RED),
                ]
            )
            for series, name, color in plotted:
                fig.add_trace(
                    go.Scatter(
                        x=curve["Usage Multiplier"],
                        y=curve[series] * 100,
                        mode="lines+markers",
                        name=name,
                        showlegend=True,
                        line=dict(color=color, width=2.5),
                        marker=dict(size=7),
                        hovertemplate=name + "<br>%{x:.2f}x forecast<br>%{y:.1f}%<extra></extra>",
                    )
                )
            fig.add_hline(
                y=policy.target_gm_pct * 100,
                line=dict(color=T.MUTED, width=1.2, dash="dash"),
                annotation_text=f"{pct0(policy.target_gm_pct)} target",
                annotation_position="top right",
                annotation_font=dict(color=T.MUTED, size=12),
            )
            if pool and terms.actual_monthly_units and pool / terms.actual_monthly_units < 4:
                fig.add_vline(x=pool / terms.actual_monthly_units, line=dict(color=T.LIGHT, width=1, dash="dot"))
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
            T.base_layout(fig, height=compact, legend=dict(orientation="h", y=-0.22, x=0, font=dict(size=12)))
            fig.update_xaxes(title=None, ticksuffix="x", tickvals=[0.5, 1, 1.5, 2, 3, 4])
            fig.update_yaxes(title=None, ticksuffix="%", dtick=20)
            st.plotly_chart(fig, config=T.PLOT_CONFIG, width="stretch")
            columns = {
                "Usage, x forecast": [f"{m:.2f}x" for m in curve["Usage Multiplier"]],
                "Gross margin, these terms": [pct1(v) for v in curve["With Overage Pricing"]],
            }
            if not no_overage_charged:
                columns["Gross margin, no overage"] = [pct1(v) for v in curve["Seat Only (No Overage)"]]
            table = pd.DataFrame(columns)
            chart_note = (
                "Gross margin for these terms, from half of forecast usage to four times forecast. "
                "Support is costed on billed value."
            )
        st.html(T.note(chart_note))
        with st.expander("Show as table"):
            st.dataframe(table, hide_index=True, width="stretch")

    st.html('<div class="wb-hr"></div>')
    s1, s2, s3 = st.columns([1.2, 1, 1], gap="large")
    s1.html(
        T.strip_flow(
            [
                "Deal terms",
                "Revenue: seats, platform fee, add-ons, overage",
                "Usage × model prices, less caching and routing",
                "Margin at each usage level",
                "Approval policy",
                "Route and memo",
            ]
        )
    )
    ev = SEARCH_EVIDENCE
    rb = ROBUSTNESS_EVIDENCE
    s2.html(
        T.strip_list(
            "How it is checked",
            [
                f"The overage floor is an identity: at {format_currency(floor_rate, 2)}, each extra million tokens "
                f"earns exactly the {pct0(policy.target_gm_pct)} target after "
                f"{pct0(costs.support_and_se_pct_of_acv)} support. It held on all {rb['floor_checked']:,.0f} random "
                "deals where the floor was quotable.",
                f"Not tuned to these presets: on {rb['deals']:,.0f} random deals, every package the search returned "
                f"({rb['found']:,.0f} for {rb['flagged']:,.0f} deals outside policy) passed all four checks within the "
                f"{DEFAULT_CAP:g}x cap, list prices unchanged. In {rb['none_floor']:,.0f} of the rest, the overage floor is "
                f"above {DEFAULT_CAP:g}x list, so no negotiable term fixes the deal without repricing usage.",
                f"On a {ev['deals']:,.0f}-deal grid, the search clears every breach at a median price rise of "
                f"{pct1(ev['search_rise'])} while holding the cushion. A fixed sequence of fixes, aiming at the bare target "
                f"and free to raise list seat price, clears {pct1(ev['fix_clears'])} at a median {pct1(ev['fix_rise'])} on "
                f"the deals it clears. Pulling the discount back alone clears {pct1(ev['cap_clears'])}.",
            ],
        )
    )
    s3.html(
        T.strip_list(
            "Choices built in",
            [
                "Discount applies to seats and the platform fee, not to overage, so usage risk stays priced at the margin.",
                "Approval is tested at forecast usage, not inside the included pool, where every deal looks healthy.",
                "List price and the platform fee are price-book inputs, not deal terms. The search moves only terms a "
                "buyer negotiates: term, discount, overage multiple (up to the cap) and included pool.",
            ],
        )
    )
    st.html(
        T.production_line(
            "tenant-level token telemetry to replace the forecast, price-erosion history by model and win and loss by "
            "discount band to test the 20% limit."
        )
    )

if open_dialog:

    @st.dialog("All assumptions", width="large", on_dismiss="rerun")
    def assumptions_dialog() -> None:
        bench_now = [f for f in FIELDS if f.where == "bench" and f.applies(preset)]
        st.markdown("**Set on the workbench**")
        st.dataframe(
            pd.DataFrame(
                {
                    "Input": [f.label for f in bench_now],
                    "Value": [f"{values[f.key]:,.10g}" for f in bench_now],
                }
            ),
            hide_index=True,
            width="stretch",
        )
        for group in ("Price book", "Serving cost", "Policy"):
            st.markdown(f"**{group}**")
            fs = [f for f in FIELDS if f.where == "dialog" and f.group == group and f.applies(preset)]
            for i in range(0, len(fs), 3):
                cols = st.columns(3)
                for col, f in zip(cols, fs[i : i + 3]):
                    render(f, dflt, col)
        st.caption("Cohort assumptions, including CAC, are on the Contract options tab.")
        st.markdown("**Link to these inputs**")
        st.code(share_url(), language=None)
        st.caption("The link carries the preset and workbench inputs. Inputs set here are not in the link.")
        if st.button("Done", type="primary"):
            st.rerun()

    assumptions_dialog()

# --------------------------------------------------------------------------
# Margin drivers
# --------------------------------------------------------------------------


def add_threshold_contours(fig: go.Figure, x: Any, y: Any, z_pct: Any) -> None:
    for level, color, name in [(policy.floor_gm_pct * 100, T.RED, "Floor"), (policy.target_gm_pct * 100, T.INK, "Target")]:
        fig.add_trace(
            go.Contour(
                x=x,
                y=y,
                z=z_pct,
                contours=dict(start=level, end=level, size=1, coloring="lines", showlabels=False),
                line=dict(color=color, width=2.5),
                colorscale=[[0, color], [1, color]],
                showscale=False,
                hoverinfo="skip",
                name=f"{name} {level:.0f}%",
                showlegend=True,
            )
        )


GREY_SCALE = [[0.0, "#f7f8f9"], [0.4, "#d9dce0"], [0.75, "#8a9099"], [1.0, "#3a3f46"]]

with tabs[1]:
    st.markdown("#### Margin by discount and usage")
    st.html(
        T.note(
            "Gross margin across contract discounts and usage levels, with the policy target and floor drawn. "
            "Cells are on a grid, so the ring sits at the deal’s own discount and shows its exact margin."
        )
    )
    gm_a, _ = discount_usage_matrix(terms, costs)
    x = (gm_a.columns.to_numpy() * 100).round(1)
    usage_levels = gm_a.index.to_numpy()
    y = list(range(len(usage_levels)))
    usage_labels = [f"{m:g}x" for m in usage_levels]
    z = gm_a.to_numpy() * 100
    fig = go.Figure(
        go.Heatmap(
            x=x,
            y=y,
            z=z,
            colorscale=GREY_SCALE,
            zmin=40,
            zmax=90,
            texttemplate="%{z:.1f}%",
            customdata=[[lbl] * len(x) for lbl in usage_labels],
            hovertemplate="Discount %{x:.0f}%<br>Usage %{customdata}<br>Margin %{z:.1f}%<extra></extra>",
            colorbar=dict(title="Margin", ticksuffix="%", outlinewidth=0),
        )
    )
    add_threshold_contours(fig, x, y, z)
    fig.add_trace(
        go.Scatter(
            x=[terms.contract_discount_pct * 100],
            y=[list(usage_levels).index(1.0)],
            mode="markers+text",
            name="This deal",
            text=[f"This deal: {pct1(econ.gross_margin_pct)}"],
            textposition="top center",
            textfont=dict(color=T.INK, size=12),
            marker=dict(symbol="circle-open", size=16, color=T.INK, line=dict(width=3)),
            hovertemplate=f"This deal: {terms.contract_discount_pct * 100:.0f}% discount, forecast usage, "
            f"margin {pct1(econ.gross_margin_pct)}<extra></extra>",
        )
    )
    T.base_layout(fig, height=440, legend=dict(orientation="h", y=1.08, x=0))
    fig.update_xaxes(title="Contract discount", ticksuffix="%", dtick=5, showgrid=False)
    fig.update_yaxes(title="Usage, x forecast", tickmode="array", tickvals=y, ticktext=usage_labels, showgrid=False)
    st.plotly_chart(fig, config=T.PLOT_CONFIG, width="stretch")
    eff = pricing.blended_discount_pct
    st.caption(
        f"Effective discount on total spend: {pct1(eff)} ({format_currency(pricing.discount_annual)} off a list value of "
        f"{format_currency(pricing.list_acv)}). It is lower than the {pct0(terms.contract_discount_pct)} contract discount "
        "because overage and add-ons are not discounted."
    )

    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.markdown("#### Caching and overage rate")
        st.html(T.note("Gross margin by prompt-cache hit rate and list overage rate."))
        gm_b = cache_overage_matrix(terms, costs)
        bx = (gm_b.columns.to_numpy() * 100).round(0)
        rate_levels = gm_b.index.to_numpy()
        by = list(range(len(rate_levels)))
        rate_labels = [format_currency(r, 2) for r in rate_levels]
        bz = gm_b.to_numpy() * 100
        fig = go.Figure(
            go.Heatmap(
                x=bx,
                y=by,
                z=bz,
                colorscale=GREY_SCALE,
                zmin=40,
                zmax=90,
                texttemplate="%{z:.0f}",
                customdata=[[lbl] * len(bx) for lbl in rate_labels],
                hovertemplate="Cache hit %{x:.0f}%<br>Overage %{customdata}<br>Margin %{z:.1f}%<extra></extra>",
                colorbar=dict(title="Margin", ticksuffix="%", outlinewidth=0),
            )
        )
        add_threshold_contours(fig, bx, by, bz)
        T.base_layout(fig, height=360, legend=dict(orientation="h", y=1.12, x=0))
        fig.update_xaxes(title="Prompt-cache hit rate", ticksuffix="%", dtick=10, showgrid=False)
        fig.update_yaxes(title="List overage rate $ / M", tickmode="array", tickvals=by, ticktext=rate_labels, showgrid=False)
        st.plotly_chart(fig, config=T.PLOT_CONFIG, width="stretch")
        if terms.overage_units == 0:
            st.caption("Forecast usage sits inside the included pool, so the overage rate has no effect at this volume.")
    with c2:
        st.markdown("#### Highest discount that keeps the target")
        st.html(T.note("At each usage level, the most discount the deal can carry and still clear the target or floor."))
        be = breakeven_discount_table(terms, costs, policy.target_gm_pct, policy.floor_gm_pct)

        def _disc(v: float | None) -> str:
            if v is None or (isinstance(v, float) and math.isnan(v)):
                return "Not reachable"
            return "60.0% (cap)" if v >= 0.60 else format_pct(v)

        st.dataframe(
            pd.DataFrame(
                {
                    "Usage": [f"{m:.2f}x" for m in be["Usage Multiplier"]],
                    "Margin now": [format_pct(v) for v in be["GM at Current Discount"]],
                    f"Max discount at {pct0(policy.target_gm_pct)}": [_disc(v) for v in be["Max Discount at Target"]],
                    f"Max discount at {pct0(policy.floor_gm_pct)}": [_disc(v) for v in be["Max Discount at Floor"]],
                }
            ),
            hide_index=True,
            width="stretch",
        )

    st.markdown("#### Packaging ladder and price fences")
    st.html(T.note("Included usage per tier against the usage each price can carry at the target margin."))
    pk = packaging_table(scen.packaging, costs, policy.target_gm_pct, terms.contract_discount_pct)

    def _units(v: float) -> str:
        return "Unlimited" if math.isinf(v) else f"{v:,.1f}"

    st.dataframe(
        pd.DataFrame(
            {
                "Tier": pk["Tier"],
                "Net price a month": [
                    f"{format_currency(p)} {'per seat' if b == 'Per seat' else 'per contract'}" if p > 0 else "Usage only"
                    for p, b in zip(pk["Net Price / Month"], pk["Basis"])
                ],
                "Included M": pk["Included Units"].map(_units),
                "M the price carries": [
                    _units(v) if p > 0 else "Not applicable" for v, p in zip(pk["Margin-Safe Units"], pk["Net Price / Month"])
                ],
                "Margin at full pool": pk["GM at Full Pool"].map(
                    lambda v: "Not applicable" if v is None or pd.isna(v) else format_pct(v)
                ),
                "Overage rate": pk["Overage Rate"].map(lambda v: format_currency(v, 2)),
                "Fence": pk["Fence"],
            }
        ),
        hide_index=True,
        width="stretch",
    )

# --------------------------------------------------------------------------
# Compliant terms
# --------------------------------------------------------------------------

STATUS_WORD = {DealStatus.COMPLIANT: "Passes", DealStatus.REVIEW: "Review", DealStatus.BLOCKED: "Blocked"}

with tabs[2]:
    st.markdown("#### Where this deal stands")
    show_table(
        pd.DataFrame(
            {
                "Check": [c.code for c in result.checks],
                "Result": [STATUS_WORD[c.status] for c in result.checks],
                "Detail": [c.citation for c in result.checks],
            }
        ).set_index("Check")
    )
    st.markdown("#### Cheapest compliant terms by contract term")
    st.html(
        T.note(
            f"The search keeps list prices and the platform fee fixed and moves term, discount, overage multiple (up to "
            f"{cap:g}x list) and included pool. Margin must clear {pct1(search.target_gm_pct)}: the "
            f"{pct0(policy.target_gm_pct)} target plus the {cushion * 100:g}-point cushion. The analytic minimum is the "
            "lowest annual value that can reach that margin at each term."
        )
    )
    rows = []
    for term_m in (12, 24, 36):
        cand = search.by_term[term_m]
        analytic = search.analytic_min[term_m]
        gap = (
            f"{money(cand.gap_to_analytic)} ({cand.gap_to_analytic / analytic * 100:.2f}%)"
            if cand and math.isfinite(analytic)
            else ""
        )
        rows.append(
            {
                "Term": f"{term_m} months",
                "Annual value": format_currency(cand.net_acv) if cand else "None found",
                "Total contract value": format_currency(cand.total_contract_value) if cand else "",
                "Gross profit over term": format_currency(cand.total_gross_profit) if cand else "",
                "Margin": pct1(cand.gross_margin_pct) if cand else "",
                "Annual vs these terms": (f"{search.rise_pct(cand) * 100:+.1f}%" if cand else ""),
                "Above analytic minimum": gap,
                "What stops it going lower": cand.binding if cand else "",
                "Changes": " · ".join(cand.changes) if cand else "",
            }
        )
    st.html(T.table_and_cards(rows, ["Annual value", "Total contract value", "Margin", "Annual vs these terms", "Changes"]))
    if search.cheapest is None:
        reason = {
            "no_rate": "usage past the pool is free at a $0 list overage rate, so the price book needs an overage rate",
            "floor": f"the overage floor is above {cap:g}x the list rate, so the price book needs fixing first",
            "payback": "packages that clear margin still miss payback at this CAC",
            "margin": "no discount, pool or overage within the bounds reaches the margin bar at these list prices",
        }.get(search.reason_none, "no package clears every check")
        st.html(T.note(f"No compliant terms within the bounds: {reason}."))
    st.caption(
        "Totals are undiscounted and hold year-one usage and cost flat for every year. The cheapest annual value often "
        "comes with the longest term, because onboarding is spread over more months and the discount limit rises. "
        "A longer term also locks in today’s price while serving cost and usage move, so compare the totals as well as "
        "the annual figure."
    )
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
    st.caption("Loading writes the term, discount, overage multiple and included pool. Reset returns to the preset.")

    st.markdown("#### Approval matrix")
    st.html(T.note(f"Approver by margin band and discount band for a {terms.contract_term_months}-month term."))
    matrix = approval_matrix(policy, terms.contract_term_months)
    m_row, m_col = matrix_cell(policy, terms, econ.gross_margin_pct)
    approver_short = {s.approver: APPROVER_SHORT[s] for s in DealStatus}
    shown = matrix.apply(lambda c: c.map(approver_short))
    shown.iat[m_row, m_col] = f"▶ {shown.iat[m_row, m_col]}"
    show_table(shown)
    st.caption("▶ marks this deal. The payback and overage checks can escalate a deal beyond its cell.")

# --------------------------------------------------------------------------
# Contract options
# --------------------------------------------------------------------------

with tabs[3]:
    st.markdown("#### Three-year view")
    st.html(T.note("Year-3 ARR as a share of Year-1, CAC payback and lifetime gross profit, from the assumptions below."))
    cohort_fields = [f for f in FIELDS if f.where == "tab"]
    ccols = st.columns(len(cohort_fields))
    for col, f in zip(ccols, cohort_fields):
        render(f, dflt, col)
    tbl = cohort_result.table
    money_cols = ["Retained Seat ARR", "Expansion & Usage ARR", "Total ARR", "COGS", "Gross Profit", "Cumulative Gross Profit"]
    view_df = pd.DataFrame(index=tbl.index)
    for col_name in tbl.columns:
        if col_name in money_cols:
            view_df[col_name] = tbl[col_name].map(format_currency)
        elif col_name == "CAC Payback (Months)":
            view_df[col_name] = tbl[col_name].map(
                lambda m: "" if m is None or math.isnan(m) else ("Not recovered" if math.isinf(m) else f"{m:.1f} months")
            )
        elif col_name == "LTV:CAC (Cumulative)":
            view_df[col_name] = tbl[col_name].map(lambda v: f"{v:.1f}x")
        elif col_name == "Cumulative NRR %":
            view_df[col_name] = tbl[col_name].map(lambda v: format_pct(v, 0))
        else:
            view_df[col_name] = tbl[col_name].map(format_pct)
    view_df = view_df.rename(columns={"Cumulative NRR %": "ARR as a share of Year 1"})
    st.dataframe(view_df.T, width="stretch")
    payback = cohort_result.cac_payback_months
    st.caption(
        f"CAC {format_currency(cohort_result.cac)} is an assumption, not a build-up. Payback "
        f"{'not recovered' if math.isinf(payback) else f'{payback:.1f} months'}. Three-year LTV:CAC "
        f"{cohort_result.ltv_to_cac:.1f}x on undiscounted gross profit. Year-3 ARR reaches "
        f"{format_pct(cohort_result.year3_nrr, 0)} of Year 1 because seat expansion, usage growth and price uplift "
        f"{'outpace' if cohort_result.year3_nrr >= 1 else 'fall short of'} churn. Falling inference cost raises gross "
        "profit and leaves ARR unchanged."
    )
    st.markdown("##### How much of this rests on growth assumptions")
    variants = [
        ("As entered", {}),
        ("Half the usage growth", {"annual_usage_growth_pct": cohort.annual_usage_growth_pct / 2}),
        ("No usage growth", {"annual_usage_growth_pct": 0.0}),
        ("No cost deflation", {"inference_cost_deflation_pct": 0.0}),
        ("No usage growth or deflation", {"annual_usage_growth_pct": 0.0, "inference_cost_deflation_pct": 0.0}),
    ]
    sens_rows = []
    for label, change in variants:
        cr_v = simulate_cohort_nrr(terms, costs, cohort.model_copy(update=change))
        pb = cr_v.cac_payback_months
        sens_rows.append(
            {
                "Case": label,
                "Year-3 ARR as a share of Year 1": format_pct(cr_v.year3_nrr, 0),
                "3-year LTV:CAC": f"{cr_v.ltv_to_cac:.1f}x",
                "CAC payback": "Not recovered" if math.isinf(pb) else f"{pb:.1f} months",
            }
        )
    show_table(pd.DataFrame(sens_rows).set_index("Case"))
    st.caption(
        "The three-year figures move most with usage growth, which is a forecast. The margin, discount and overage checks "
        "use year-one economics and do not depend on these assumptions. The payback check follows the cohort path, so "
        "it moves with them."
    )

    st.markdown("#### Standalone prepaid-commit example")
    st.html(
        T.note(
            "A separate example of a prepaid usage commitment, using this preset’s commit terms. "
            "It does not change the deal above."
        )
    )
    pc = scen.commit
    cc = st.columns(6)
    commit_amt = cc[0].number_input(
        "Annual commit $", 1_000.0, 100_000_000.0, float(pc.annual_commit), step=10_000.0, key=f"c-amt-{preset}"
    )
    commit_disc = (
        cc[1].number_input("Commit discount %", 0, 60, int(round(pc.commit_discount_pct * 100)), key=f"c-disc-{preset}") / 100
    )
    start_units = cc[2].number_input(
        "Starting M / mo", 0.0, 100_000_000.0, float(pc.starting_monthly_units), step=100.0, key=f"c-start-{preset}"
    )
    growth = (
        cc[3].number_input("Monthly growth %", -10, 20, int(round(pc.monthly_usage_growth_pct * 100)), key=f"c-g-{preset}") / 100
    )
    rollover = cc[4].number_input("Rollover %", 0, 100, int(round(pc.rollover_pct * 100)), key=f"c-roll-{preset}") / 100
    trueup = cc[5].selectbox(
        "True-up rate", ["list", "commit"], index=["list", "commit"].index(pc.true_up_rate), key=f"c-tu-{preset}"
    )
    commit_terms = CommitTerms(
        **{
            **pc.model_dump(),
            "annual_commit": commit_amt,
            "commit_discount_pct": commit_disc,
            "starting_monthly_units": start_units,
            "monthly_usage_growth_pct": growth,
            "rollover_pct": rollover,
            "true_up_rate": trueup,
        }
    )
    cr = simulate_commit_drawdown(commit_terms, costs.blended_cost_per_unit)
    st.html(
        T.kpi_grid(
            [
                ("Credits used", format_pct(cr.utilization_pct), "of the annual commit", False),
                ("Unused at year end", format_currency(cr.breakage), "kept by the seller", False),
                ("True-up billed", format_currency(cr.true_up), f"at the {commit_terms.true_up_rate} rate", False),
                ("Buyer saving vs pay-as-you-go", format_pct(cr.customer_savings_pct), "after breakage and true-up", False),
            ]
        )
    )
    st.caption(
        "Unused credits are revenue with no serving cost to the seller and a loss to the buyer, so a commit sized well above "
        "forecast usage costs the buyer more than pay-as-you-go."
    )

    st.markdown("#### Ramped multi-year deal")
    pr = scen.ramp
    rc = st.columns(3)
    lock = rc[0].checkbox("Lock year-1 prices for the term", pr.price_lock, key=f"r-lock-{preset}")
    ramp_uplift = (
        rc[1].number_input("Annual list increase %", 0, 20, int(round(pr.list_price_uplift_pct * 100)), key=f"r-up-{preset}")
        / 100
    )
    ramp = RampTerms(seat_ramp_pct=pr.seat_ramp_pct, list_price_uplift_pct=ramp_uplift, price_lock=lock)
    sched = build_ramp_schedule(terms, costs, ramp)
    summ = ramp_summary(sched)
    st.dataframe(
        pd.DataFrame(
            {
                "Seats": sched["Seats"].map(lambda v: f"{v:,}"),
                "M a month": sched["Monthly Units"].map(lambda v: f"{v:,.0f}"),
                "List value": sched["List ACV"].map(format_currency),
                "Net value": sched["Net ACV"].map(format_currency),
                "Effective discount": sched["Effective Discount %"].map(format_pct),
                "Gross margin": sched["Gross Margin %"].map(format_pct),
            },
            index=sched.index,
        ),
        width="stretch",
    )
    st.caption(
        f"The ramp reaches the committed {'seats' if terms.committed_seats else 'spend'} in the final year, so final-year net "
        f"value equals the deal as entered. Total contract value {format_currency(summ['TCV'])} against "
        f"{format_currency(summ['List TCV'])} at list."
    )

# --------------------------------------------------------------------------
# Approval memo
# --------------------------------------------------------------------------

with tabs[4]:
    memo = deal_memo(PRESET_LABELS[preset], terms, result, line, flip, search, levers, scen.unit_label)
    st.markdown("#### Approval memo for these inputs")
    st.html(
        T.note("Built from the same result, search and single-change tests as the Deal check tab, ready for a deal-desk ticket.")
    )
    st.code(memo, language=None, wrap_lines=True)
    st.download_button("Download memo (.md)", memo_to_markdown(memo), file_name=f"deal_memo_{preset}.md", mime="text/markdown")

# --------------------------------------------------------------------------
# Method
# --------------------------------------------------------------------------

with tabs[5]:
    rb_m = ROBUSTNESS_EVIDENCE
    ev_m = SEARCH_EVIDENCE
    st.markdown("#### What the checks show, and what they do not")
    st.markdown(
        "These are implementation and property checks on synthetic inputs. They show the code does what its formulas and "
        "bounds say for any deal in wide ranges, so no result depends on the three presets. They are not validation "
        "against real deals, which would need the production data listed below."
    )
    show_table(
        pd.DataFrame(
            {
                "Claim": [
                    "Overage floor",
                    "Usage direction",
                    "Search packages pass every check",
                    "Search stays inside its bounds",
                    "Independent recomputation",
                    "No package, and the best quotable terms fail too",
                    "Search lands near the analytic minimum",
                    "Search against a fixed sequence of fixes",
                ],
                "Kind": [
                    "Identity",
                    "Identity",
                    "Search property",
                    "Search property",
                    "Search property",
                    "Search property",
                    "Scenario result",
                    "Scenario result",
                ],
                "Tested on": [
                    f"{rb_m['floor_checked']:,.0f} of {rb_m['deals']:,.0f} random deals (those with overage and a floor "
                    "between 0.5x and 3x list)",
                    f"{rb_m['direction_checked']:,.0f} of {rb_m['deals']:,.0f} random deals (those with overage)",
                    f"{rb_m['found']:,.0f} packages found for {rb_m['flagged']:,.0f} random deals outside policy",
                    f"The same {rb_m['found']:,.0f} packages",
                    f"The same {rb_m['found']:,.0f} packages, margin, discount limit, floor and cap recomputed in plain "
                    "arithmetic",
                    f"The {rb_m['none']:,.0f} deals with no package: no discount, no pool and overage at the cap, each term",
                    f"{rb_m['found']:,.0f} packages",
                    f"{ev_m['flagged']:,.0f} breaches on a {ev_m['deals']:,.0f}-deal grid: three presets, nine discounts, "
                    "six usage levels, five overage rates, three terms",
                ],
                "Result": [
                    "Added usage at the floor rate earns the target to rounding error",
                    "Margin moves toward its incremental level and never crosses it",
                    "All pass",
                    f"List prices and platform fee unchanged, overage at most {DEFAULT_CAP:g}x list, none below "
                    "the analytic minimum",
                    "All agree. Payback is not recomputed, because it needs the cohort path",
                    "All fail a check too. This covers pool cuts and quotable steps only, so it is strong evidence that "
                    "no package exists, short of a proof",
                    f"{pct1(rb_m['within_one_pct'])} within 1%. Whole-percent discounts, 0.05x overage steps or "
                    "payback keep the rest above it",
                    f"Search clears {pct0(ev_m['search_clears'])} at a median {pct1(ev_m['search_rise'])} price rise, "
                    f"holding the cushion. Fixed sequence clears {pct1(ev_m['fix_clears'])} at a median "
                    f"{pct1(ev_m['fix_rise'])} on the deals it clears, aiming at the bare target and free to raise "
                    "list seat price",
                ],
            }
        ).set_index("Claim")
    )
    st.caption(
        f"Random deals draw seats, prices, discounts, terms, usage from 0.3x to 5x the pool, token costs, caching, "
        f"routing, support and CAC from wide ranges (model/robustness.py, seed 7). The search uses the app’s "
        f"{DEFAULT_CUSHION * 100:g}-point cushion and {DEFAULT_CAP:g}x cap. Of the {rb_m['none']:,.0f} deals with no "
        f"package, {rb_m['none_floor']:,.0f} have an overage floor above {DEFAULT_CAP:g}x list: their price book charges "
        "less for usage than it costs to serve, which no deal term can fix. The same checks pass when deal size drives "
        f"seats, discount, term and CAC together ({rb_m['corr_found']:,.0f} packages for {rb_m['corr_flagged']:,.0f} "
        "flagged deals). The grid comparison holds the search to the cushion and the fixed sequence to the bare target."
    )
    st.markdown("#### How policy design changes the answer")
    show_table(
        pd.DataFrame(
            {
                "Overage cap": [f"{c:g}x list" for c in CAP_SENSITIVITY],
                f"Packages found for the {rb_m['flagged']:,.0f} flagged random deals": [
                    f"{n:,}" for n in CAP_SENSITIVITY.values()
                ],
            }
        ).set_index("Overage cap")
    )
    st.caption(
        f"A longer term is the cheapest fix in {pct0(TERM_BONUS_SWEEP['default'])} of found packages under the default "
        f"term bonus, {pct0(TERM_BONUS_SWEEP['double'])} with the bonus doubled and {pct0(TERM_BONUS_SWEEP['none'])} with "
        "no bonus at all, because onboarding is spread over the term (300 random deals, seed 11). The cap is in All "
        "assumptions."
    )
    st.markdown(
        """
#### How the numbers are built

- **Revenue.** Net contract value = (platform fee + seats × seat price) × (1 − discount) + add-ons + overage units × overage
  rate, all a month, times 12. Overage and add-ons are not discounted unless set in All assumptions.
- **Cost.** Inference cost = forecast tokens × blended unit cost. Blended unit cost mixes the frontier and small model by
  the routed share, with cached input reads billed at the cache-read discount. Fixed infrastructure, support (a share of
  billed value) and onboarding (spread over the term) complete the cost.
- **Overage floor.** Net overage rate at which added usage earns the target margin:
  unit cost ÷ (1 − support share − target).
- **Analytic minimum.** For a given term, every cost except support is fixed by usage, so the lowest contract value
  that reaches target plus cushion is volume cost ÷ (1 − support share − target − cushion).
- **Search.** For each term and each included pool from the quoted pool down to zero, overage multiples run from the
  floor-clearing level to the cap in 0.05x steps. Each gets the largest whole-percent discount within the term’s limit
  that still reaches the margin bar. The cheapest package that passes every check wins. List prices and the platform
  fee never move.
- **Approval.** Four checks: gross margin against target and floor, discount against the rep’s authority for the term,
  CAC payback and overage rate against its floor.

#### With production data I would add

- Tenant-level token telemetry to replace the forecast, including the input and output mix by workload.
- Price-erosion history by model, to set the deflation assumption from data.
- Win and loss by discount band, to test whether the 20% limit is where buyers actually push.
- Cache-write premiums, which this model leaves out.
"""
    )
    st.markdown((ROOT / "docs" / "ASSUMPTIONS.md").read_text())
    st.markdown("#### Public list-price benchmarks")
    st.dataframe(
        seat_product_table(BENCHMARKS),
        hide_index=True,
        width="stretch",
        column_config={
            "List $ / Month": st.column_config.NumberColumn(format="$%d"),
            "Source": st.column_config.LinkColumn(display_text="source"),
        },
    )
    st.dataframe(
        model_api_table(BENCHMARKS, costs),
        hide_index=True,
        width="stretch",
        column_config={
            "Input $/M": st.column_config.NumberColumn(format="$%.2f"),
            "Output $/M": st.column_config.NumberColumn(format="$%.2f"),
            "Blended $/M at Deal Mix": st.column_config.NumberColumn(format="$%.3f"),
            "Source": st.column_config.LinkColumn(display_text="source"),
        },
    )
    st.caption(
        f"Prices are per million tokens unless a row says credits. Credits are not tokens. List prices checked "
        f"{BENCHMARKS['checked_on']}."
    )

st.html(
    T.footer(
        "All deals are synthetic. Model token prices come from public list pages, checked December 6, 2026. Seat price, "
        "platform fee, add-ons, serving cost and policy limits are in All assumptions.",
        LINKS[:3],
    )
)
