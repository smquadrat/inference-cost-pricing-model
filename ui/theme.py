"""Shared look for the model workbenches: colours, page CSS and small HTML builders.

The same file is copied into each model repo, so every app matches the website.
Red is reserved for a policy breach or a failure line.
"""

from __future__ import annotations

from collections.abc import Sequence
from html import escape
from typing import Any

import plotly.graph_objects as go

INK = "#121417"
MUTED = "#5a6069"
GREY = "#8a9099"
LIGHT = "#c3c7cc"
RULE = "#d9dce0"
SOFT = "#eceef0"
RED = "#b1221a"
WHITE = "#ffffff"
SANS = "Inter, -apple-system, Segoe UI, sans-serif"
SERIF = "Newsreader, Georgia, serif"

CSS = f"""
<style>
/* Streamlit's own header sits over the top 60 px. On Community Cloud it is opaque and hid the byline. */
header[data-testid="stHeader"] {{ display: none; }}
/* Segmented controls wrap instead of truncating a label at narrow widths. */
[data-testid="stButtonGroup"] {{ flex-wrap: wrap; }}
/* Below 1,100 px the example picker gets its own row, so its last option never runs off the page. */
@media (max-width: 1100px) {{
  [data-testid="stHorizontalBlock"]:has(.st-key-p) {{ flex-direction: column; align-items: flex-start; }}
  [data-testid="stHorizontalBlock"]:has(.st-key-p) > [data-testid="stColumn"] {{ width: 100%; flex: none; }}
}}
[data-testid="stButtonGroup"] button p {{ white-space: nowrap; overflow: visible; text-overflow: clip; }}
.stMainBlockContainer {{ padding: 1.25rem 2.5rem 3rem; max-width: 1240px; }}
.stMainBlockContainer [data-testid="stVerticalBlock"] {{ gap: 0.6rem; }}
button[kind="tertiary"] p {{ text-decoration: underline; text-underline-offset: 3px; font-size: 14px; }}
button[kind="tertiary"] {{ min-height: 0; padding: 0; }}
h1, h2, h3, h4 {{ color: {INK}; letter-spacing: -0.005em; }}
h2, h3, h4 {{ margin-top: 0.4rem; }}
.wb-hdr {{ display: flex; justify-content: space-between; gap: 16px; flex-wrap: wrap; font-size: 13px; color: {MUTED};
          border-bottom: 1px solid {RULE}; padding-bottom: 8px; }}
.wb-hdr b {{ color: {INK}; font-weight: 600; }}
.wb-hdr a, .wb-foot a {{ color: {INK}; }}
.wb-title {{ font-family: {SERIF}; font-weight: 600; font-size: 28px; line-height: 1.2; color: {INK}; margin: 4px 0 4px; }}
.wb-sub {{ font-size: 15px; color: {MUTED}; margin: 0 0 4px; max-width: 800px; }}
.wb-res {{ border-left: 3px solid {RED}; padding: 2px 0 2px 12px; margin: 6px 0 0; font-size: 15.5px; line-height: 1.5;
          max-width: 1000px; color: {INK}; }}
.wb-res.ok {{ border-left-color: {INK}; }}
.wb-res.edge {{ border-left-color: {GREY}; }}
.wb-lab {{ display: flex; gap: 14px; flex-wrap: wrap; align-items: baseline; font: 600 11.5px/1.4 {SANS};
          letter-spacing: .05em; text-transform: uppercase; color: {MUTED}; margin-bottom: 4px; }}
.wb-lab span {{ text-transform: none; letter-spacing: 0; font-weight: 500; color: {MUTED}; }}
.wb-chip {{ display: inline-block; border: 1px solid {RED}; color: {RED}; border-radius: 3px; padding: 0 6px; font-size: 13px;
           font-weight: 600; margin-right: 6px; line-height: 1.6; }}
.wb-chip.ok, .wb-chip.edge {{ border-color: {INK}; color: {INK}; }}
.wb-lab .wb-set-short {{ display: none; }}
.wb-flip {{ display: block; font-size: 13.5px; color: {MUTED}; margin-top: 4px; }}
.wb-how {{ border-top: 1px solid {RULE}; border-bottom: 1px solid {RULE}; padding: 6px 0 8px; margin: 2px 0 8px;
          font-size: 13.5px; line-height: 1.5; color: {INK}; }}
.wb-how .wb-how-t {{ font: 600 11.5px/1.4 {SANS}; letter-spacing: .05em; text-transform: uppercase; color: {MUTED};
                    margin-right: 4px; }}
.wb-how p {{ margin: 0 0 2px; font-size: 13.5px; line-height: 1.5; }}
details.wb-how {{ display: none; }}
details.wb-how summary {{ cursor: pointer; font: 600 12px/1.6 {SANS}; letter-spacing: .05em; text-transform: uppercase;
                         color: {MUTED}; }}
.wb-checks {{ display: flex; flex-wrap: wrap; gap: 8px 10px; margin: 10px 0 2px; }}
.wb-check {{ flex: 1 1 170px; padding: 3px 0 3px 10px; border-left: 3px solid {INK}; }}
.wb-check.fail {{ border-left-color: {RED}; }}
.wb-check .k {{ font-size: 12.5px; color: {MUTED}; }}
.wb-check .v {{ font-size: 15px; color: {INK}; font-variant-numeric: tabular-nums; }}
.wb-check.fail .v {{ color: {RED}; }}
.wb-kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); border-top: 1px solid {RULE}; border-bottom: 1px solid {RULE};
           margin: 10px 0 4px; }}
.wb-kpis.n3 {{ grid-template-columns: repeat(3, 1fr); }}
.wb-kpi {{ padding: 8px 14px; border-left: 1px solid {RULE}; }}
.wb-kpi:first-child {{ border-left: 0; padding-left: 0; }}
.wb-k {{ font-size: 13px; color: {MUTED}; }}
.wb-v {{ font-size: 26px; font-variant-numeric: tabular-nums; color: {INK}; line-height: 1.25; }}
.wb-v.breach {{ color: {RED}; }}
.wb-d {{ font-size: 12.5px; color: {MUTED}; }}
.wb-grp {{ font: 600 12px/1 {SANS}; letter-spacing: .05em; text-transform: uppercase; color: {MUTED}; margin: 6px 0 2px; }}
.wb-grp em {{ font-style: normal; font-weight: 400; }}
.wb-derived {{ font-size: 12.5px; color: {MUTED}; margin: 0 0 6px; }}
.wb-ct {{ font-size: 15px; font-weight: 600; color: {INK}; margin: 0; }}
.wb-cs {{ font-size: 13px; color: {MUTED}; margin: 2px 0 0; }}
.wb-strip h4 {{ font: 600 12px/1 {SANS}; letter-spacing: .05em; text-transform: uppercase; color: {MUTED}; margin: 0 0 10px; }}
.wb-strip ul {{ margin: 0; padding-left: 16px; font-size: 13.5px; line-height: 1.5; color: {INK}; }}
.wb-strip li {{ margin-bottom: 6px; }}
.wb-steps {{ margin: 0; padding-left: 20px; font-size: 13.5px; line-height: 1.5; color: {INK}; }}
.wb-steps li::marker {{ color: {MUTED}; }}
.wb-flow {{ display: flex; flex-wrap: wrap; gap: 6px; align-items: center; font-size: 13px; color: {INK}; }}
.wb-flow span {{ border: 1px solid {RULE}; border-radius: 3px; padding: 4px 8px; }}
.wb-flow i {{ color: {MUTED}; font-style: normal; }}
.wb-prod {{ font-size: 13.5px; margin: 12px 0 0; color: {INK}; }}
.wb-foot {{ border-top: 1px solid {RULE}; margin-top: 24px; padding-top: 10px; font-size: 12.5px; color: {MUTED}; }}
.wb-note {{ font-size: 13px; color: {MUTED}; margin: 2px 0 8px; }}
.wb-hr {{ border-top: 1px solid {RULE}; margin: 18px 0 14px; }}
.wb-tbl {{ width: 100%; border-collapse: collapse; font-size: 14px; color: {INK}; margin: 4px 0 8px; }}
.wb-tbl th {{ text-align: left; font-weight: 500; color: {MUTED}; padding: 8px; vertical-align: bottom; }}
.wb-tbl th {{ border-bottom: 1px solid {RULE}; }}
.wb-tbl td {{ border-bottom: 1px solid {SOFT}; padding: 8px; vertical-align: top; }}
.wb-tbl td:first-child {{ color: {MUTED}; white-space: nowrap; }}
.wb-cards {{ display: none; }}
.wb-card {{ border-top: 1px solid {RULE}; padding: 10px 0; font-size: 14px; color: {INK}; }}
.wb-card h5 {{ font: 600 14px/1.3 {SANS}; margin: 0 0 6px; color: {INK}; }}
.wb-card dl {{ display: grid; grid-template-columns: auto 1fr; gap: 2px 12px; margin: 0; padding: 0; }}
.wb-card dt {{ color: {MUTED}; margin: 0; padding: 0; }}
.wb-card dd {{ margin: 0; }}
.wb-key {{ display: flex; flex-wrap: wrap; gap: 4px 16px; font-size: 12.5px; color: {MUTED}; margin: 0 0 6px; }}
.wb-key span {{ display: inline-flex; align-items: center; gap: 6px; }}
.wb-key i {{ display: inline-block; width: 14px; height: 0; border-top: 2.5px solid; }}
.wb-key i.dash {{ border-top-style: dashed; }}
/* Charts with labels at the line ends come in two versions: labels in the plot on wide screens, a key under it on phones. */
[class*="st-key-phone_"] {{ display: none; }}
@media (max-width: 640px) {{
  /* Where the key numbers and chart sit beside the inputs, show them first on a phone. */
  [data-testid="stHorizontalBlock"]:has(.wb-kpis) {{ flex-direction: column-reverse; }}
  .wb-tbl {{ display: none; }}
  .wb-cards {{ display: block; }}
  .stMainBlockContainer {{ padding: 0.75rem 1rem 2rem; }}
  .wb-hdr .wb-links, .wb-hdr .wb-app {{ display: none; }}
  .wb-title {{ font-size: 21px; }}
  .wb-sub {{ font-size: 13.5px; }}
  .wb-res {{ font-size: 14px; line-height: 1.45; }}
  .wb-lab .wb-set, .wb-detail {{ display: none; }}
  .wb-lab .wb-set-short {{ display: inline; }}
  .wb-flip {{ font-size: 12.5px; }}
  .wb-kpis {{ grid-template-columns: 1fr 1fr; }}
  .wb-kpi:nth-child(3) {{ border-left: 0; padding-left: 0; }}
  .wb-kpi:nth-child(n+3) {{ border-top: 1px solid {RULE}; }}
  .wb-v {{ font-size: 22px; }}
  [class*="st-key-desk_"] {{ display: none; }}
  div.wb-how {{ display: none; }}
  details.wb-how {{ display: block; }}
  .wb-kpis.n3 {{ grid-template-columns: 1fr 1fr; }}
  .wb-kpis.n3 .wb-kpi:nth-child(3) {{ grid-column: 1 / -1; }}
  .wb-check {{ flex: 1 1 100%; }}
  .wb-check .v {{ font-size: 14px; }}
  [class*="st-key-phone_"] {{ display: block; }}
}}
</style>
"""


def header(app_name: str, links: list[tuple[str, str]]) -> str:
    link_html = " · ".join(f'<a href="{escape(u)}" target="_blank">{escape(t)}</a>' for t, u in links)
    return (
        f'<div class="wb-hdr"><div><span class="wb-app"><b>{escape(app_name)}</b> · </span>'
        "Synthetic data · by Sebastian Quadrat</div>"
        f'<div class="wb-links">{link_html}</div></div>'
    )


def title(text: str, sub: str) -> str:
    return f'<div class="wb-title">{escape(text)}</div><p class="wb-sub">{escape(sub)}</p>'


def result_block(
    chip: str,
    tone: str,
    sentence: str,
    flip: str,
    settings: str = "",
    detail: str = "",
    settings_short: str = "",
) -> str:
    """The result area. ``detail`` and the long settings line are hidden on phones; the short one shows there."""
    tone_cls = "" if tone == "breach" else f" {tone}"
    settings_html = f'<span class="wb-set">{escape(settings)}</span>' if settings else ""
    if settings_short:
        settings_html += f'<span class="wb-set-short">{escape(settings_short)}</span>'
    detail_html = f'<span class="wb-detail"> {escape(detail)}</span>' if detail else ""
    return (
        f'<div class="wb-res{tone_cls}"><div class="wb-lab">Result for these inputs {settings_html}</div>'
        f'<span class="wb-chip{tone_cls}">{escape(chip)}</span>{escape(sentence)}{detail_html}'
        f'<span class="wb-flip">{escape(flip)}</span></div>'
    )


def problem_block(message: str, after: str = "") -> str:
    """Shown where the result goes when the inputs cannot be priced. Inputs stay on screen to fix it. `after` says
    what comes back once they can."""
    note = f'<span class="wb-flip">{escape(after)}</span>' if after else ""
    return (
        f'<div class="wb-res"><div class="wb-lab">Result for these inputs</div>'
        f'<span class="wb-chip">Check the inputs</span>{escape(message)}{note}</div>'
    )


def axis_title(text: str) -> dict[str, Any]:
    """Axis title in the muted chart style. Every chart names both axes."""
    return dict(text=text, font=dict(size=12, color=MUTED), standoff=8)


def kpi_grid(items: list[tuple[str, str, str, bool]]) -> str:
    """(label, value, basis, is_breach) for three or four key numbers, one column each on wide screens."""
    cells = "".join(
        f'<div class="wb-kpi"><div class="wb-k">{escape(k)}</div>'
        f'<div class="wb-v{" breach" if bad else ""}">{escape(v)}</div><div class="wb-d">{escape(d)}</div></div>'
        for k, v, d, bad in items
    )
    return f'<div class="wb-kpis n{len(items)}">{cells}</div>'


def how_block(title: str, paragraphs: list[str]) -> tuple[str, str]:
    """The rule behind the verdict. Open above the verdict on wide screens, a closed section under it on phones.
    Paragraphs are trusted HTML built by the app (escaped text with <b> leads)."""
    body = "".join(f"<p>{p_}</p>" for p_ in paragraphs)
    # On wide screens the title runs into the first line, so the rule takes no extra line.
    run_in = f'<span class="wb-how-t">{escape(title)}</span> '
    desk_body = "".join(f"<p>{run_in if i == 0 else ''}{p_}</p>" for i, p_ in enumerate(paragraphs))
    desk = f'<div class="wb-how">{desk_body}</div>'
    phone = f'<details class="wb-how"><summary>{escape(title)}</summary>{body}</details>'
    return desk, phone


def check_row(items: list[tuple[str, str, bool]]) -> str:
    """(check name, this deal against its limit, passes) for each check, red where it fails."""
    cells = "".join(
        f'<div class="wb-check{"" if ok else " fail"}"><div class="k">{escape(name)}</div>'
        f'<div class="v">{escape(value)} · <b>{"passes" if ok else "fails"}</b></div></div>'
        for name, value, ok in items
    )
    return f'<div class="wb-checks">{cells}</div>'


def line_key(items: list[tuple[str, str, bool]]) -> str:
    """A key of (label, colour, dashed) line swatches, in HTML so it wraps on a phone."""
    spans = "".join(
        f'<span><i class="{"dash" if dashed else ""}" style="border-color:{c}"></i>{escape(t)}</span>' for t, c, dashed in items
    )
    return f'<div class="wb-key">{spans}</div>'


def group_label(text: str, tag: str = "") -> str:
    tag_html = f" <em>· {escape(tag)}</em>" if tag else ""
    return f'<div class="wb-grp">{escape(text)}{tag_html}</div>'


def derived(text: str) -> str:
    return f'<p class="wb-derived">{escape(text)}</p>'


def chart_title(text: str, sub: str) -> str:
    return f'<p class="wb-ct">{escape(text)}</p><p class="wb-cs">{escape(sub)}</p>'


def note(text: str) -> str:
    return f'<p class="wb-note">{escape(text)}</p>'


def table_and_cards(rows: list[dict[str, str]], card_keys: list[str]) -> str:
    """A table on wide screens and one card per row on phones. The first key names each row."""
    keys = list(rows[0])
    head = "".join(f"<th>{escape(k)}</th>" for k in keys)
    body = "".join("<tr>" + "".join(f"<td>{escape(r[k])}</td>" for k in keys) + "</tr>" for r in rows)
    cards = "".join(
        f'<div class="wb-card"><h5>{escape(r[keys[0]])}</h5><dl>'
        + "".join(f"<dt>{escape(k)}</dt><dd>{escape(r[k])}</dd>" for k in card_keys if r.get(k))
        + "</dl></div>"
        for r in rows
    )
    return f'<table class="wb-tbl"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table><div class="wb-cards">{cards}</div>'


def note_with_detail(text: str, detail: str) -> str:
    """A note whose second sentence is hidden on phones."""
    return f'<p class="wb-note">{escape(text)}<span class="wb-detail"> {escape(detail)}</span></p>'


def strip_flow(steps: list[str]) -> str:
    lis = "".join(f"<li>{escape(s)}</li>" for s in steps)
    return f'<div class="wb-strip"><h4>How the model works</h4><ol class="wb-steps">{lis}</ol></div>'


def strip_list(heading: str, items: list[str]) -> str:
    lis = "".join(f"<li>{escape(i)}</li>" for i in items)
    return f'<div class="wb-strip"><h4>{escape(heading)}</h4><ul>{lis}</ul></div>'


def production_line(text: str) -> str:
    return f'<p class="wb-prod"><b>With production data:</b> {escape(text)}</p>'


def footer(text: str, links: list[tuple[str, str]]) -> str:
    link_html = " · ".join(f'<a href="{escape(u)}" target="_blank">{escape(t)}</a>' for t, u in links)
    lead = f"{escape(text)}<br>" if text else ""
    return f'<div class="wb-foot">{lead}{link_html}</div>'


def base_layout(fig: go.Figure, height: int = 300, **kwargs: Any) -> go.Figure:
    fig.update_layout(
        template="simple_white",
        height=height,
        margin=dict(l=10, r=10, t=10, b=10),
        font=dict(family=SANS, color=INK, size=13),
        paper_bgcolor=WHITE,
        plot_bgcolor=WHITE,
        hoverlabel=dict(bgcolor=WHITE, bordercolor=RULE, font_color=INK),
        **kwargs,
    )
    fig.update_xaxes(linecolor=RULE, tickcolor=RULE, gridcolor=SOFT, tickfont=dict(color=MUTED, size=12))
    fig.update_yaxes(linecolor=RULE, tickcolor=RULE, gridcolor=SOFT, tickfont=dict(color=MUTED, size=12))
    return fig


def waterfall_labels(values: list[float], measures: list[str], signed: bool = False, exact: bool = False) -> list[str]:
    """Labels for a waterfall that a reader can add up: one unit for the whole chart and rounding reconciled so the
    steps shown before each total add up to the total shown.

    The unit is thousands when any bar is under $100K and millions otherwise (exact dollars when asked). Each label is
    rounded on its own first. Where the steps then miss a total, the step with the largest rounding error in that
    direction takes the difference (largest-remainder rounding).
    """
    nonzero = [abs(v) for v in values if abs(v) >= 0.5]
    if exact:
        div, places, suffix = 1.0, 0, ""
    elif nonzero and min(nonzero) < 100_000:
        div, places, suffix = 1e3, 0, "K"
    else:
        div, places, suffix = 1e6, 2, "M"
    grain = 10.0**-places
    true = [v / div for v in values]
    shown = [round(t_, places) for t_ in true]
    seg: list[int] = []
    run = 0.0
    for i, kind in enumerate(measures):
        if kind == "absolute":
            run, seg = shown[i], [i]
        elif kind == "relative":
            run = round(run + shown[i], places)
            seg.append(i)
        else:  # a total: the steps since the last one must reach it
            diff = round(shown[i] - run, places)
            sign = 1.0 if diff > 0 else -1.0
            order = sorted(seg, key=lambda j: sign * (true[j] - shown[j]), reverse=True)
            k = 0
            while abs(diff) > grain / 2 and order:
                j = order[k % len(order)]
                shown[j] = round(shown[j] + sign * grain, places)
                diff = round(diff - sign * grain, places)
                k += 1
            # A total is settled once shown. The next segment starts from it but never adjusts it.
            run, seg = shown[i], []

    def fmt(x: float, kind: str) -> str:
        sign = "−" if x < 0 else ("+" if signed and kind == "relative" and x > 0 else "")
        body = f"{abs(x):,.{places}f}"
        return f"{sign}${body}{suffix}"

    return [fmt(x, k) for x, k in zip(shown, measures, strict=False)]


def tick_labels(ticks: Sequence[float], bar_labels: Sequence[str]) -> list[str]:
    """Axis ticks in the same unit as a waterfall's bar labels, so the chart reads in one unit throughout. Bars in
    exact dollars get ticks in $K, which stay short enough not to collide on a phone."""
    unit = next((lab[-1] for lab in bar_labels if lab and lab[-1] in "KM"), "K")

    def one(t_: float) -> str:
        if t_ == 0:
            return "$0"
        sign = "−" if t_ < 0 else ""
        if unit == "K":
            return f"{sign}${abs(t_) / 1e3:,.0f}K"
        return f"{sign}${abs(t_) / 1e6:,.1f}M"

    return [one(t_) for t_ in ticks]


PLOT_CONFIG = {"displayModeBar": False, "responsive": True}
