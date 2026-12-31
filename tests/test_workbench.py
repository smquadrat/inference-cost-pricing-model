"""The workbench: compliant-terms search, generated copy, field registry and a headless app run.

Generated copy is checked number by number against the model, so the first screen cannot
drift from what the model computes.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from model import DealStatus, compute_unit_economics, evaluate_guardrails, load_scenarios, overage_floor
from model.narrative import APPROVER_SHORT, SEARCH_EVIDENCE, deal_memo, flip_line, money, pct0, pct1, result_line
from model.search import (
    DEFAULT_CUSHION,
    DEFAULT_OVERAGE_CAP,
    overage_needed,
    search_compliant_terms,
    single_lever_tests,
)

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = load_scenarios(ROOT / "scenarios")
CODING = SCENARIOS["AI Coding: Seat + Compute"]
VERTICAL = SCENARIOS["Applied AI: Vertical SaaS"]
API = SCENARIOS["Enterprise API Commit"]


def _copy(s, terms=None, policy=None, cohort=None, cushion=DEFAULT_CUSHION):
    terms = terms or s.deal
    policy = policy or s.policy
    cohort = cohort or s.cohort
    r = evaluate_guardrails(terms, s.costs, policy, cohort)
    sr = search_compliant_terms(terms, s.costs, policy, cohort, cushion=cushion)
    lv = single_lever_tests(terms, s.costs, policy, cohort, cushion=cushion)
    return r, sr, lv, result_line(terms, r, sr, policy), flip_line(terms, s.costs, r, sr, policy, lv, cohort)


# ---------------------------------------------------------------- search


@pytest.mark.parametrize("s", list(SCENARIOS.values()), ids=list(SCENARIOS))
def test_search_candidates_clear_policy_and_keep_list_prices(s):
    sr = search_compliant_terms(s.deal, s.costs, s.policy, s.cohort)
    for term, cand in sr.by_term.items():
        assert cand is not None
        assert cand.result.status is DealStatus.COMPLIANT
        assert cand.gross_margin_pct >= s.policy.target_gm_pct + DEFAULT_CUSHION - 1e-9
        assert cand.terms.contract_term_months == term
        assert cand.terms.list_seat_price_monthly == s.deal.list_seat_price_monthly
        assert cand.terms.overage_unit_price == s.deal.overage_unit_price
        assert cand.terms.base_platform_fee_monthly == s.deal.base_platform_fee_monthly
        assert cand.terms.overage_multiplier <= DEFAULT_OVERAGE_CAP + 1e-9
        # The grid can't beat the closed form, and lands close to it.
        assert cand.net_acv >= sr.analytic_min[term] - 0.01
        assert cand.net_acv <= sr.analytic_min[term] * 1.01


def test_coding_preset_cheapest_terms_by_term():
    # Hand check: required net ACV = volume COGS / (1 - 4% support - 75.5%).
    # 12 months: (51,928 inference + 18,000 infra + 15,000 onboarding) / 0.205 = $414,284.
    sr = search_compliant_terms(CODING.deal, CODING.costs, CODING.policy, CODING.cohort)
    assert sr.analytic_min[12] == pytest.approx(414_284, abs=1)
    assert sr.by_term[12].net_acv == pytest.approx(414_300, abs=1)
    assert sr.by_term[24].net_acv == pytest.approx(377_820, abs=1)
    assert sr.by_term[36].net_acv == pytest.approx(366_420, abs=1)
    assert sr.cheapest is sr.by_term[36]
    assert sr.rise_pct(sr.cheapest) == pytest.approx(0.0647, abs=1e-3)
    # Totals and the gap to the closed form are reported per term.
    c36 = sr.by_term[36]
    assert c36.total_contract_value == pytest.approx(c36.net_acv * 3)
    assert c36.gap_to_analytic == pytest.approx(c36.net_acv - sr.analytic_min[36])
    assert c36.total_gross_profit == pytest.approx(c36.result.economics.gross_profit * 3)
    assert c36.binding.startswith("Quotable steps")


@pytest.mark.parametrize("cap", [1.5, 2.0, 3.0])
def test_search_never_quotes_overage_above_the_cap(cap):
    for s in SCENARIOS.values():
        sr = search_compliant_terms(s.deal, s.costs, s.policy, s.cohort, overage_cap=cap)
        assert sr.overage_cap == cap
        for cand in sr.candidates:
            assert cand.terms.overage_multiplier <= cap + 1e-9
        for lv in single_lever_tests(s.deal, s.costs, s.policy, s.cohort, overage_cap=cap):
            assert lv.terms.overage_multiplier <= max(cap, s.deal.overage_multiplier) + 1e-9


def test_search_reports_why_it_found_nothing():
    # Overage list rate cut to a level where the floor is above 2x list: a price-book problem.
    terms = CODING.deal.model_copy(update={"overage_unit_price": 3.0})
    sr = search_compliant_terms(terms, CODING.costs, CODING.policy, CODING.cohort)
    assert sr.cheapest is None and sr.reason_none == "floor"
    r = evaluate_guardrails(terms, CODING.costs, CODING.policy, CODING.cohort)
    line = result_line(terms, r, sr, CODING.policy)
    assert "at or below 2x list" in line.sentence and "price book" in line.sentence
    # The same deal clears with a 3x cap, and the package stays within it.
    sr3 = search_compliant_terms(terms, CODING.costs, CODING.policy, CODING.cohort, overage_cap=3.0)
    assert sr3.cheapest is not None and sr3.cheapest.terms.overage_multiplier <= 3.0 + 1e-9


def test_zero_overage_rate_is_reported_as_a_price_book_gap():
    # The seat-only stress test: usage past the pool is free, so only a price-book change clears the floor.
    terms = VERTICAL.deal.model_copy(update={"overage_unit_price": 0.0})
    sr = search_compliant_terms(terms, VERTICAL.costs, VERTICAL.policy, VERTICAL.cohort)
    assert sr.cheapest is None and sr.reason_none == "no_rate"
    r = evaluate_guardrails(terms, VERTICAL.costs, VERTICAL.policy, VERTICAL.cohort)
    assert [c.code for c in r.checks if c.status is not DealStatus.COMPLIANT] == ["OVG-01"]
    line = result_line(terms, r, sr, VERTICAL.policy)
    assert "$0 list overage rate" in line.sentence and "target margin" not in line.sentence


def test_zero_overage_rate_wins_over_other_reasons():
    # Few seats: seat revenue alone also misses the bar, but the reported reason is still the free overage.
    terms = VERTICAL.deal.model_copy(update={"overage_unit_price": 0.0, "committed_seats": 20})
    sr = search_compliant_terms(terms, VERTICAL.costs, VERTICAL.policy, VERTICAL.cohort)
    assert sr.cheapest is None and sr.reason_none == "no_rate"


def test_compliant_flip_names_the_exact_discount_threshold():
    # On random compliant deals, the flip names a discount that still passes, and the next point fails.
    import numpy as np

    from model.economics import GuardrailPolicy
    from model.narrative import discount_flip
    from model.robustness import draw_deal

    rng = np.random.default_rng(5)
    policy = GuardrailPolicy()
    checked = 0
    while checked < 40:
        terms, costs, cohort = draw_deal(rng)
        r = evaluate_guardrails(terms, costs, policy, cohort)
        if r.status is not DealStatus.COMPLIANT:
            continue
        checked += 1
        flip = discount_flip(terms, costs, policy, cohort)
        assert flip is not None  # a 100% discount always breaks margin or the limit
        room, codes = flip
        at = evaluate_guardrails(terms.model_copy(update={"contract_discount_pct": room / 100}), costs, policy, cohort)
        past = evaluate_guardrails(terms.model_copy(update={"contract_discount_pct": (room + 1) / 100}), costs, policy, cohort)
        assert at.status is DealStatus.COMPLIANT and past.status is not DealStatus.COMPLIANT
        assert codes == [c.code for c in past.checks if c.status is not DealStatus.COMPLIANT]
        sr = search_compliant_terms(terms, costs, policy, cohort)
        text = flip_line(terms, costs, r, sr, policy, [], cohort)
        assert f"{room}%" in text and "no discount" not in text


def test_memo_says_whether_the_discount_reaches_overage():
    r, sr, lv, line, flip = _copy(CODING)
    memo = deal_memo("AI coding", CODING.deal, r, line, flip, sr, lv, CODING.unit_label)
    assert "Contract discount: 22% (does not apply to overage)" in memo
    assert "overage at list" not in memo


def test_changes_say_per_seat_on_seated_presets():
    from model.search import describe_changes

    after = CODING.deal.model_copy(update={"included_monthly_units": 1.5})
    assert "units a month per seat" in describe_changes(CODING.deal, after)[0]


def test_payback_can_bind_and_the_search_says_so():
    cohort = CODING.cohort.model_copy(update={"cac": 400_000.0})
    terms = CODING.deal.model_copy(update={"contract_term_months": 36, "contract_discount_pct": 0.29, "overage_multiplier": 1.6})
    sr = search_compliant_terms(terms, CODING.costs, CODING.policy, cohort)
    best = sr.cheapest
    assert best is not None and best.binding == "CAC payback"
    assert best.result.status is DealStatus.COMPLIANT
    assert best.result.cac_payback_months <= CODING.policy.max_payback_months + 1e-9


def test_floor_identity_marginal_overage_earns_target():
    # At the floor rate, each added unit of overage earns exactly the target margin after support.
    costs, policy = CODING.costs, CODING.policy
    floor = overage_floor(costs, policy.target_gm_pct)
    t = CODING.deal.model_copy(update={"overage_multiplier": floor / CODING.deal.overage_unit_price})
    e1 = compute_unit_economics(t, costs)
    e2 = compute_unit_economics(t.model_copy(update={"actual_monthly_units": t.actual_monthly_units + 1_000}), costs)
    marginal_gp = e2.gross_profit - e1.gross_profit
    marginal_rev = e2.net_acv - e1.net_acv
    assert marginal_gp / marginal_rev == pytest.approx(policy.target_gm_pct)


# ---------------------------------------------------------------- generated copy


def test_result_line_numbers_match_the_model_for_the_coding_preset():
    r, sr, _, line, _ = _copy(CODING)
    e = r.economics
    # The badge names who signs. The sentence gives the conclusion: the first screen shows each check in its own row
    # and the cheapest terms in their own box. The memo carries the reasons and the cheapest terms in the detail.
    assert line.chip == "Deal desk sign-off"
    assert line.sentence == "Three of four checks fail."
    for expected in (
        pct1(e.gross_margin_pct),
        pct0(CODING.deal.contract_discount_pct),
        "$6.25",
        f"${r.adjustments.overage_floor:.2f}",
        money(sr.cheapest.net_acv),
        pct1(sr.rise_pct(sr.cheapest)),
        f"{sr.cheapest.term}-month term",
    ):
        assert expected in line.detail, expected
    assert line.detail.endswith(f"Keeping 12 months needs about {money(sr.by_term[12].net_acv)} a year.")
    assert "payback" not in line.detail  # PAY-01 passes, so it is not named


def test_result_line_names_only_failing_checks_and_counts_them():
    for s in SCENARIOS.values():
        r, _, _, line, _ = _copy(s)
        failing = [c.code for c in r.checks if c.status is not DealStatus.COMPLIANT]
        if not failing:
            assert line.chip == "Rep can sign"
            continue
        reasons = line.detail.split(" The cheapest")[0]
        assert ("discount is over" in reasons) == ("DSC-01" in failing)
        assert ("floor" in reasons) == ("OVG-01" in failing or r.economics.gross_margin_pct < s.policy.floor_gm_pct)


def test_edge_case_inside_the_cushion():
    # 24 months, 22% discount, 1.5x overage: margin 75.14%, between the target and target plus cushion.
    terms = CODING.deal.model_copy(update={"contract_term_months": 24, "contract_discount_pct": 0.22, "overage_multiplier": 1.5})
    r = evaluate_guardrails(terms, CODING.costs, CODING.policy, CODING.cohort)
    assert r.status is DealStatus.COMPLIANT
    assert 0.75 <= r.economics.gross_margin_pct < 0.755
    _, _, _, line, _ = _copy(CODING, terms=terms)
    assert line.tone == "edge"
    assert "Gross margin is only 0.1 points above the 75% target" in line.sentence
    assert "send it to the deal desk" in line.sentence


def test_payback_only_breach_is_named():
    cohort = CODING.cohort.model_copy(update={"cac": 900_000.0})
    terms = CODING.deal.model_copy(update={"contract_term_months": 36, "contract_discount_pct": 0.29, "overage_multiplier": 1.6})
    r, _, _, line, _ = _copy(CODING, terms=terms, cohort=cohort)
    failing = [c.code for c in r.checks if c.status is not DealStatus.COMPLIANT]
    assert failing == ["PAY-01"]
    assert line.sentence.startswith("One of four checks fails.") and line.detail.startswith("CAC payback")
    assert line.chip == "VP Finance sign-off"  # 26.9 months is past the 24-month VP Finance line
    assert "miss payback" in line.sentence and "exception" in line.sentence


def test_flip_line_is_true():
    # Coding: no single lever clears every check at the cushion.
    _, _, levers, _, flip = _copy(CODING)
    assert not any(lv.clears for lv in levers)
    assert flip.startswith("What would change the result: no single change clears all three failing checks.")
    assert "$9.50 per unit (1.90x list)" in flip
    over = next(lv for lv in levers if lv.lever == "overage")
    assert over.failing == ["DSC-01"]
    assert "22% discount over its 12-month limit of 20%" in flip
    assert "A 24-month term raises that limit to 25%" in flip
    assert CODING.policy.standard_discount_limit(24) == pytest.approx(0.25)
    # API commit: nothing clears margin alone within the cap, and the flip gives the multiple it would need.
    _, sr, levers, _, flip = _copy(API)
    assert not any(lv.clears for lv in levers)
    need = overage_needed(API.deal, API.costs, API.policy, DEFAULT_CUSHION)
    assert need is not None and need > DEFAULT_OVERAGE_CAP
    assert f"({need:.2f}x list), above the 2x cap" in flip
    assert "A 36-month term leaves it short" in flip


def test_generated_copy_follows_voice_rules():
    for s in SCENARIOS.values():
        r, sr, _, line, flip = _copy(s)
        for text in (line.sentence, line.detail, flip):
            assert "—" not in text and ";" not in text
            assert ", and " not in text and ", or " not in text
            assert "?" not in text
            assert "'" not in text  # typographic apostrophes only


def test_search_evidence_constants_are_rounded_model_figures():
    assert SEARCH_EVIDENCE["deals"] == 2430
    assert 0 < SEARCH_EVIDENCE["search_rise"] < SEARCH_EVIDENCE["fix_rise"]


def test_memo_is_built_from_the_first_screen_objects():
    for s in SCENARIOS.values():
        r, sr, lv, line, flip = _copy(s)
        memo = deal_memo(s.name, s.deal, r, line, flip, sr, lv, s.unit_label)
        # The memo says the usage unit where the first screen says "per unit".
        per = "per M" if s.unit_label.startswith("M ") else f"per {s.unit_label}"
        assert line.full.replace("per unit", per) in memo and flip.replace("per unit", per) in memo
        assert "per unit" not in memo
        assert f"Status: {line.chip}" in memo and line.chip == APPROVER_SHORT[r.status]
        assert "NRR" not in memo and "seat price to" not in memo
        assert "Cheapest terms that pass, by contract term" in memo and "compliant" not in memo.lower()
        words = {"Passes", "Fails: deal desk signs off", "Fails: VP Finance signs off"}
        block = memo.split("Policy checks\n", 1)[1].split("\n\n", 1)[0].splitlines()
        checks = [ln.split(": ", 1)[1].split(". ", 1)[0] for ln in block]
        assert len(checks) == 4 and set(checks) <= words
        assert "REVIEW" not in memo and "BLOCKED" not in memo and "->" not in memo
        assert "0.5-point cushion" in memo and "at most 2x list" in memo
        for term, cand in sr.by_term.items():
            if cand is not None:
                assert f"{term} months: {money(cand.net_acv)} a year, {money(cand.total_contract_value)} in total" in memo
        if sr.cheapest is not None and r.status is not DealStatus.COMPLIANT:
            for change in sr.cheapest.changes:
                assert change.replace("per unit", "per M") in memo
        for lever in lv:
            assert lever.description[1:].replace("per unit", "per M") in memo


# ---------------------------------------------------------------- registry and app


def test_registry_round_trips_every_preset():
    from ui.deal_fields import PRESETS, build_inputs, defaults_for

    for key, name in PRESETS.items():
        s = SCENARIOS[name]
        terms, costs, cohort, policy, cushion = build_inputs(s, key, defaults_for(s, DEFAULT_CUSHION))
        assert terms == s.deal
        assert costs == s.costs
        assert cohort == s.cohort
        assert policy == s.policy
        assert cushion == DEFAULT_CUSHION


def _html(at) -> str:
    return " ".join(h.proto.body for h in at.html)


def _text(at) -> str:
    return " ".join([h.proto.body for h in at.html] + [m.proto.body for m in at.markdown] + [c.proto.body for c in at.caption])


def test_rounding_drift_is_not_a_changed_assumption():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    at.session_state["v_ovp"] = 5.0 + 1e-12  # the AI coding list overage rate after + then - on a 0.25 step
    at.run()
    assert not at.exception and "assumption changed" not in _html(at)
    at.session_state["v_ovp"] = 5.25
    at.run()
    assert "1 assumption changed" in _html(at)


def test_app_runs_headless_on_every_preset_and_loads_terms():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    assert not at.exception
    first = _html(at)
    assert "Deal desk sign-off" in first and "How a deal is approved" in first
    text = _text(at)
    # The question, the preset in words, payback beside its CAC and the discount bridge.
    assert "can this AI deal be approved as written? If not, what is the cheapest fix?" in text
    assert "AI coding: a coding assistant sold per seat" in text
    # Each check in its own row, with this deal's value and its limit. The cheapest terms in their own box.
    assert "12.1 months · limit 14 · <b>passes</b>" in first and "71.3% · target 75% · <b>fails</b>" in first
    assert "Cheapest terms that pass" in first and "$366K" in first
    assert "takes $48,840 a year off $222,000 of seats and the platform fee at list" in text
    assert "earns the same 71.3% as the deal, so margin stays level" in text
    # Every first-screen control carries its explanation. The fixed values point to the Assumptions tab.
    assert "Off seats and the platform fee. Overage and add-ons are not discounted." in text
    assert "Set for this example: 400 seats at $40 list" in text and "on the Assumptions tab" in text
    # Margin chart twice (wide screens and phones, CSS shows one) plus the list-to-gross-profit waterfall.
    assert len(at.get("plotly_chart")) == 3 and "These terms: 71.3% at 4x" in first
    assert "Overage not charged: −19.1% at 4x" in first
    assert "From list price to gross profit, a year" in text and "Each bar adds to or takes from the running total" in text
    # Synthetic is said once, in the header. Plain check names, never the internal codes.
    assert text.lower().count("synthetic") == 1
    assert "GM-01" not in text and "OVG-01" not in text
    assert "Overage $6.25 to $7.75 per M (1.25x to 1.55x list)" in text
    # Loading the 36-month terms passes every check.
    next(b for b in at.button if b.label == "Load the 36-month terms").click().run()
    assert not at.exception and "Rep can sign" in _html(at)
    # Reset returns to the first load exactly.
    next(b for b in at.button if b.label == "Reset").click().run()
    assert _html(at) == first
    at.segmented_control(key="p").set_value("Vertical SaaS").run()
    assert not at.exception and "Rep can sign" in _html(at)
    # A deal that already passes still shows how low the price can go and pass, as the table below does.
    assert "$364K" in _html(at) and "a year, 36-month term, −8.3% vs these terms" in _html(at)
    assert "Lowest price that still passes" in _html(at) and "Cheapest terms that pass" not in _text(at)
    assert "36 months, lowest price" in _html(at)
    assert "M tokens a month per seat" in _text(at) and "units a month" not in _text(at)
    at.segmented_control(key="p").set_value("API commit").run()
    assert not at.exception and "One of four checks fails" in _html(at)
    assert "Off the platform commit." in _text(at) and "of the platform commit at list" in _text(at)


def test_assumptions_tab_changes_the_verdict_and_resets():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    at.session_state["tab"] = "Assumptions"
    at.run()
    assert not at.exception
    text = _text(at)
    for heading in ("Deal size and usage", "Price book", "Serving cost", "Approval policy", "Payback check"):
        assert heading in text
    # CAC moved here. A higher CAC fails payback. The settings line counts the change.
    at.number_input(key="tab_cac").set_value(900.0).run()  # $K
    assert not at.exception
    assert "All four checks fail" in _html(at) and "28.8 months · limit 14 · <b>fails</b>" in _html(at)
    assert "1 assumption changed" in _html(at)
    # Lowering the margin target leaves only the discount check failing.
    at.number_input(key="tab_tgm").set_value(70.0).run()
    next(b for b in at.button if b.label == "Reset these assumptions").click().run()
    at.number_input(key="tab_tgm").set_value(70.0).run()
    assert "One of four checks fails." in _html(at) and "22% · limit 20% · <b>fails</b>" in _html(at)
    next(b for b in at.button if b.label == "Reset these assumptions").click().run()
    assert "assumption changed" not in _html(at) and "Three of four checks fail" in _html(at)


def test_overage_price_stays_inside_the_range_the_model_accepts():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    # A higher list rate raises the floor of the dollar control to 0.5x of it, without an error.
    at.session_state["v_ovp"] = 20.0
    at.run()
    assert not at.exception and at.number_input(key="ovr").value == pytest.approx(10.0)
    # A lower list rate pulls a stored price down to 3x of it.
    at.number_input(key="ovr").set_value(12.0).run()
    at.session_state["v_ovp"] = 1.0
    at.run()
    assert not at.exception and at.number_input(key="ovr").value == pytest.approx(3.0)


def test_discount_explanation_follows_the_assumptions_tab():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    at.session_state["v_dov"] = True
    at.run()
    assert not at.exception and "Off seats and the platform fee. Add-ons are not discounted." in _text(at)


def test_method_renders():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    at.session_state["tab"] = "Method"
    at.run()
    text = _text(at)
    assert not at.exception and "How the numbers are built" in text and "Choices built in" in text
    assert "Stainless" not in text and "Fixed for this example" not in text


def test_method_bands_name_their_boundaries():
    # A discount right at the rep's limit must fall in exactly one column.
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    at.session_state["tab"] = "Method"
    at.run()
    page = _text(at) + _html(at)
    assert "Discount up to 20%" in page and "Discount over 20%, up to 35%" in page and "Discount over 35%" in page
    assert "Margin 65% to under 75%" in page


def test_no_tab_is_blank_when_inputs_cannot_be_priced():
    from streamlit.testing.v1 import AppTest

    for tab in ("Deal check", "Assumptions", "Method"):
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
        at.session_state["v_sup"] = 30
        at.session_state["tab"] = tab
        at.run()
        html = _html(at)
        assert not at.exception and "Check the inputs" in html, tab
        assert "come back as soon as" in html or "shows once the inputs" in html, tab
        if tab == "Assumptions":
            # The reader is already on that tab, so the message does not send them there, and it repeats by Reset.
            # The Deal check copy keeps "on the Assumptions tab". The two on that tab drop it.
            assert html.count("Lower one of them on the Assumptions tab.") == 1
            assert html.count("Lower one of them.") == 2


def test_seat_growth_only_on_seated_deals():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    at.session_state["p"] = "API commit"
    at.session_state["tab"] = "Assumptions"
    at.run()
    assert not at.exception and "Seat growth" not in _text(at)


def test_end_labels_use_a_true_minus():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    texts = [a.get("text", "") for c in at.get("plotly_chart") for a in json.loads(c.proto.spec)["layout"].get("annotations", [])]
    assert any("−19.1% overage not charged" in t for t in texts) and not any("-19" in t for t in texts)


def test_robustness_on_random_deals_matches_quoted_figures():
    from model.narrative import ROBUSTNESS_EVIDENCE
    from model.robustness import run_checks

    r = run_checks()
    assert r.cushion == DEFAULT_CUSHION and r.overage_cap == DEFAULT_OVERAGE_CAP
    _assert_properties(r)
    assert r.deals == ROBUSTNESS_EVIDENCE["deals"]
    assert r.floor_identity_checked == ROBUSTNESS_EVIDENCE["floor_checked"]
    assert r.usage_direction_checked == ROBUSTNESS_EVIDENCE["direction_checked"]
    assert r.flagged == ROBUSTNESS_EVIDENCE["flagged"]
    assert r.search_found == ROBUSTNESS_EVIDENCE["found"]
    assert r.flagged - r.search_found == ROBUSTNESS_EVIDENCE["none"]
    assert r.none_floor_above_cap == ROBUSTNESS_EVIDENCE["none_floor"]
    assert r.longer_term_cheapest == ROBUSTNESS_EVIDENCE["longer_term"]
    assert round(r.within_one_pct_of_analytic, 3) == ROBUSTNESS_EVIDENCE["within_one_pct"]
    c = run_checks(correlated=True)
    _assert_properties(c)
    assert c.flagged == ROBUSTNESS_EVIDENCE["corr_flagged"]
    assert c.search_found == ROBUSTNESS_EVIDENCE["corr_found"]


def _assert_properties(r) -> None:
    assert r.floor_identity_max_error < 1e-9
    assert r.usage_direction_violations == 0
    assert r.packages_failing_checks == 0
    assert r.packages_changing_list_or_fee == 0
    assert r.packages_above_cap == 0
    assert r.packages_below_analytic == 0
    assert r.independent_recompute_mismatches == 0
    assert r.none_confirmed == r.flagged - r.search_found


@pytest.mark.parametrize("cap", [1.5, 3.0])
def test_cap_sensitivity_matches_quoted_figures(cap):
    from model.narrative import CAP_SENSITIVITY
    from model.robustness import run_checks

    r = run_checks(overage_cap=cap)
    _assert_properties(r)
    assert r.search_found == CAP_SENSITIVITY[cap]


def test_term_bonus_sweep_matches_quoted_figures():
    from model.economics import GuardrailPolicy
    from model.narrative import TERM_BONUS_SWEEP
    from model.robustness import BONUS_SETTINGS, run_checks

    labels = {"none": "No term bonus", "default": "Default (+5 / +10 points)", "double": "Double (+10 / +20 points)"}
    for key, label in labels.items():
        r = run_checks(n=300, seed=11, policy=GuardrailPolicy(term_discount_bonus_pct=BONUS_SETTINGS[label]))
        assert round(r.longer_term_cheapest / r.search_found, 3) == TERM_BONUS_SWEEP[key]


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_robustness_holds_for_other_seeds(seed):
    # The properties are not a feature of one random draw.
    from model.robustness import run_checks

    _assert_properties(run_checks(n=300, seed=seed))
    _assert_properties(run_checks(n=300, seed=seed, correlated=True))
