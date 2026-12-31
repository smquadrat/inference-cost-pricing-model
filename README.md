# Pricing inference cost into AI deals before approval

**[Interactive demo](https://inference-cost-pricing.streamlit.app/)** · [Pricing memo for a CFO](docs/pricing_memo.md) · [Sample approval memo (PDF)](docs/sample_approval_memo.pdf) · [Essay: Cheap tokens change who wins](https://sebastianquadrat.com/writing/cheap-tokens-change-who-wins/)

[![CI](https://github.com/smquadrat/inference-cost-pricing-model/actions/workflows/ci.yml/badge.svg)](https://github.com/smquadrat/inference-cost-pricing-model/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-0F172A.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.12%20%7C%203.13-475569.svg)

I built a deal-desk pricing model in Python that adds inference cost to AI software deals before
they go for approval. It works out gross margin at forecast usage and at up to four times forecast,
tests the deal against four approval rules (gross margin, discount authority, CAC payback and a
minimum overage price, the overage floor) and routes it to the sales rep, the deal desk or finance. When a deal fails,
it searches for the cheapest terms a buyer would negotiate that clear every rule, with list prices fixed.

I compared it with a discount-authority rule: approve if the discount is within the rep’s
authority and fix an over-limit deal by pulling the discount back. On 2,430 synthetic deals:

- **43.7% of the deals the discount rule approved missed the 75% margin target** (29.6% to 57.2%
  across the three deal types), rising to 50.8% when usage doubled.
- **Capping the discount fixed 11.6% of the deals outside policy. The model’s changes fixed
  83.3%.** Every deal the model left open was a CAC payback breach, which its changes do not target.
- The discount rule rarely approved a deal below the 65% margin floor: 0.6% (2.7% when usage
  doubled).
- The model’s changes raised the median net price by 13.4% across all 1,768 deals outside policy
  (9.3% to 19.4% by deal type). I did not model the effect on win rate.
- **A search over negotiable terms, contract term included, cleared every deal outside policy at a
  median price rise of 10.5%,** holding margin 0.5 points above target and overage at or below 2x
  list. The fixed sequence above needed a median 16.3% on the 83.3% of deals it cleared, aiming at
  the bare target and free to raise list seat price. A
  longer term is often the cheapest fix: onboarding cost spreads over the term and the policy grants
  more discount authority for 24 and 36 months.

The deals and policy thresholds are synthetic. Model and product prices come from public list pages,
checked on December 27, 2026. See [Limitations](#limitations) before reading anything into the figures.

The deal-desk example in my essay [Cheap tokens change who wins](https://sebastianquadrat.com/writing/cheap-tokens-change-who-wins/)
comes from this model. [A short summary of the model](https://sebastianquadrat.com/work/#pricing) is on my website.

![Overview: deal terms and usage go in, the model prices and tests the deal and each deal leaves with an approver and proposed changes](docs/diagrams/overview.png)

## The app

[![The app’s first screen: how a deal is approved, the verdict, the four checks, three numbers and the margin chart beside the deal controls](docs/app_first_screen.png)](https://inference-cost-pricing.streamlit.app/)

The top of the [interactive demo](https://inference-cost-pricing.streamlit.app/) at default settings, on
synthetic data. The demo runs the model on one deal at a time. The comparisons across many deals below run from the
command line. The demo may take a minute to wake if nobody has opened it recently.

**What it aims to show.** A deal desk can approve an AI deal on discount alone and still lose margin as usage grows,
because every token costs money to serve. The app makes that visible for one deal at a time and turns a failed check
into terms a buyer could sign.

**How to read it.** The page opens with how a deal is approved: four checks (gross margin, discount, CAC payback and
the overage floor) and who signs when one fails. The badge on the verdict names that person: Rep can sign, Deal desk
sign-off or VP Finance sign-off. The example deal earns 71.3% at forecast usage against a 75% target. At default
settings three of the four checks fail, so the deal desk signs off. The row under the verdict shows each check against its limit. The three numbers are net contract value, gross profit and the
cheapest terms that pass every check (about $366K a year on a 36-month term, 6.5% above the terms as written). Beside
the deal controls, one chart shows margin as usage grows from the included pool to four times forecast and a waterfall
walks from list price to gross profit. **Cheapest terms that pass** gives the fix at 12, 24 and 36 months, each with
a Load button. On a deal that already passes, the box and table read **Lowest price that still passes** and show how far
the price could fall.

**Try this.** Lower the overage price to $5.00, the list rate. Margin is 69.2% at forecast usage and falls to 66.7% at
four times forecast. Raise it to $9.50 and the margin and overage checks pass, leaving only the discount.
Load the 36-month terms and the badge turns to Rep can sign. Switch to Vertical SaaS or API commit for a different
deal shape.

The **Assumptions** tab holds every other value the example sets (seats, price book, serving cost, approval policy
and the payback check), each explained and editable, with the verdict on top. Lower the margin target to 70% there
and only the discount check still fails. Values that cannot be priced together, such as a margin floor above the
target, get one plain sentence in place of the result while every input stays on screen. The Method tab holds the
formulas, the four checks, the approval matrix and where the model stops. The full approval memo downloads from the
first screen. Reset returns to the first load.

The analyses that used to sit in the app now live in the code and this README: margin heatmaps by
discount and usage and by cache hit rate and overage rate (`model/sensitivity.py`), the packaging
ladder and its fences (`model/packaging.py`), prepaid-commit drawdown (`model/commit.py`), ramped
multi-year deals (`model/ramp.py`), the three-year cohort with its growth cases
(`simulate_cohort_nrr` in `model/economics.py`), the robustness audit above and the public price
table (`data/benchmarks.json`, sources in [ASSUMPTIONS.md](docs/ASSUMPTIONS.md)).

## What it does

- Prices seat, usage-based, prepaid commitment and hybrid deals, including ramps and price locks.
- Costs inference from the input and output token mix, prompt caching and the share of traffic
  sent to a smaller model, using public Anthropic and OpenAI list prices. The API commit example
  uses an assumed serving cost instead.
- **Finds the overage floor.** Below it, extra usage earns less than the target, so margin ends up under
  target however much the customer grows. A bigger or smaller discount does not change that. The
  overage price or the seat price has to move.
- Writes an approval memo for the deal desk ticket, with the approver and the proposed changes.
- It does not know your win rates, your real serving cost or how usage spreads across seats.

## How the comparison works

The grid crosses the three sample deals with nine discounts (0% to 40%), six usage levels (0.5x to
4x the included allowance), five overage prices (0.6x to 1.5x the floor) and three terms. Each deal
is scored twice, once under the discount rule and once under the model. Both outcomes are judged
by the same four rules. `python scripts/compare_rules.py` prints the table and
`tests/test_comparison.py` pins the figures quoted above.

The grid is deliberately harsh: 73% of its deals fall outside policy. The percentages describe this
grid and say nothing about a real pipeline.

## Checks that do not depend on the sample deals

These are implementation and property checks. They do not validate the model against real deals. They show the
code does what its formulas and bounds say for random inputs drawn from wide ranges, so no result
rests on the three presets. `model/robustness.py` draws 1,000 deals at random: seats, prices, discounts, terms,
usage from 0.3x to 5x the included pool, token costs, caching, routing, support load and CAC, each
from a wide range. The search runs with the app’s settings: a 0.5-point cushion and a 2x overage cap.

| Claim | Kind | Result on 1,000 random deals |
|---|---|---|
| Usage priced at the overage floor earns exactly the target margin | Identity | Holds to rounding error on all 446 deals with a quotable floor |
| As usage grows, margin moves toward 1 - support - unit cost / overage rate and never crosses it | Identity | No exceptions in 843 deals with overage |
| Every package the search returns passes all four rules | Search property | 348 of 348 |
| Packages keep list prices and the platform fee, stay within the cap and never cost less than the analytic minimum | Search property | 348 of 348 |
| Margin, discount limit, overage floor and cap recomputed from each package in plain arithmetic agree. Payback is not recomputed, because it needs the cohort path | Search property | 348 of 348 |
| When the search finds nothing, the most profitable quotable terms (no discount, no included pool, overage at the cap, each term) also fail. This covers pool cuts and quotable steps only, so it is strong evidence that no package exists, short of a proof | Search property | 403 of 403 |
| Packages within 1% of the analytic minimum | Scenario result | 72.7%. Whole-percent discounts, 0.05x overage steps or payback keep the rest above it |

751 of the 1,000 deals fall outside policy. In 329 of the 403 with no package, the overage floor is
above 2x list: the price book charges less for usage than it costs to serve, which no deal term can
fix. The app says so instead of proposing terms. The same properties hold on three other seeds
and when deal size drives seats, discount, term and CAC together (329 packages for 686 flagged
deals).

Policy design changes how often a package exists. With the overage cap at 1.5x, 2x and 3x list, the
search finds packages for 266, 348 and 481 of the 751 flagged deals. A longer term is the cheapest
fix in 74% of found packages under the default term bonus, 76% with the bonus doubled and 47% with
no bonus at all, because onboarding is spread over the term (300 deals, seed 11). Every figure in
this section is recomputed in `tests/test_workbench.py`.

## How it works

![How a deal is routed for approval](docs/diagrams/decision_flow.png)

The overage floor is inference cost per unit divided by (1 - support cost share - target margin).
At a 75% target and 4% support cost, a unit that costs $1.546 to serve has to sell for at least
$7.36.

A few decisions behind the design:

- **Four rules.** Margin and discount are the baseline checks. I added CAC payback
  because a margin-compliant deal can still take years to earn back what it cost to win. I added
  the overage floor because it catches a margin problem that a discount change cannot fix.
- **A search, not a fixed sequence.** For each contract term, the cheapest compliant contract value
  has a closed form, because every cost except support is set by usage. The search
  (`model/search.py`) moves only terms a buyer negotiates: term, discount, overage multiple up to a
  cap (2x list by default, set in the app) and included pool. List prices and the platform fee never
  move. Margin must clear the target plus a 0.5-point cushion. Candidates are tried cheapest first
  until one passes all four rules. When payback binds, the search cuts the discount by whole percents
  until payback clears. When nothing passes, it says why: the floor is above the cap, payback cannot
  be met or margin cannot reach the bar at these list prices. Version 3 used a fixed sequence in negotiating order that could raise list
  seat price. It stays in the code for the comparison.
- **Left out on purpose.** Payment terms, list-price uplifts and multi-year prepayment are not
  levers. CAC has no lever, so a deal can stay open on payback alone.

The first version of the margin chart started from the coding deal as quoted, where usage was
already well past the included allowance. The two overage lines sat flat a few points apart and
the chart did not show why they differ. The chart now starts all three options at the same margin
on the day the deal is signed:

![Gross margin as usage grows under three ways to price usage](docs/diagrams/margin_vs_usage.png)

Formulas are in [METHODOLOGY.md](docs/METHODOLOGY.md) and sources in
[ASSUMPTIONS.md](docs/ASSUMPTIONS.md). A one-page [pricing memo for a CFO](docs/pricing_memo.md)
turns the method into four policy recommendations. A
[sample approval memo](docs/sample_approval_memo.pdf) shows what the deal desk receives for one
synthetic deal.

## Build history

![Build history: v1 measure, v2 decide and fix, v3 explain and compare](docs/diagrams/build_progression.png)

| Version | What it added | Gap it left |
|---|---|---|
| v1: Measure | Inference cost on the quote, margin from 0.5x to 4x usage, four approval rules, three-year retention and payback | Flagged deals but named no approver and proposed no changes |
| v2: Decide and fix | Approval routing, proposed changes in negotiating order, prepaid commitments, ramps, packaging, public price benchmarks | No evidence that the approach beat the rule teams already use |
| v3: Explain and compare | The discount-rule comparison, a re-test of the proposed changes against all four rules, recovery checks, the CFO memo and diagrams | The fixed sequence of fixes could raise list price. Evidence rested on the sample deals |
| v4: Search and test | The compliant-terms search with contract term and an overage cap. A workbench app with a generated result line, the nearest flip and a memo built from the same objects. Checks on 1,000 random deals | Still synthetic (see Limitations) |

Details are in [CHANGELOG.md](CHANGELOG.md).

## Limitations

What I left out and what would break first with real data:

1. **Usage spread across seats.** Usage is a flat monthly average per deal. Margin risk concentrates
   in the heaviest users, so pricing to P90 and P99 usage would change the margin figures. I would
   fix this first.
2. **Serving cost.** Costs come from list prices. Actual cost by model, cache hit rate and region
   would replace them.
3. **Win rate.** Nothing here knows what a price increase does to close rates. Win rate and sales
   cycle against discount by segment would show where extra discount stops winning deals.
4. **CRM.** The rules run on one deal at a time in the app and are not connected to live Salesforce quotes.

Also simplified: one input and output mix and cache hit rate per deal, churn as an expected value
with no variance, undiscounted lifetime value, single-lever breakevens in the memo and no revenue
recognition timing for prepaid commitments.

## Recovery check

`tests/test_recovery.py` plants cases with known answers. Margin at very high usage converges to
the ceiling formula. Usage priced exactly at the floor earns exactly target margin. The maximum
discount for 75% margin lands on 75%. A hand-built deal with no caching costs what the arithmetic
says. Passing shows the formulas are wired correctly, nothing more.

## Running it

**Release checks.** `pytest` also runs `tests/test_limits.py`, which sets every input to its lowest and highest
allowed value in every example and fails on a crash, an internal field name on screen or a page left without a result.
`RUN_BROWSER_TESTS=1 pytest tests/browser` drives the app in Chromium: both Reset buttons, an example switched after
edits, no sideways scroll at 390 px, a title on every chart axis and waterfall labels that add up. CI runs both.
`python scripts/check_screens.py` captures every tab at 1280 and 390 px and lists any screen that changed against the
approved images.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q                          # unit, app and limit tests
python scripts/compare_rules.py    # the discount-rule comparison
streamlit run app.py               # the app
```

`python scripts/build_diagrams.py --png` rebuilds the diagrams from the model.

## What is in the repo

```
app.py                  Streamlit workbench (display only)
ui/                     Page style, field registry and session state for the app
static/                 Inter and Newsreader fonts (SIL Open Font License)
model/tiers.py          Deal terms and pricing
model/economics.py      Inference cost, gross margin, approval rules, fixed sequence of fixes, cohort, memo
model/search.py         Cheapest terms that pass, by contract term, plus single-lever tests
model/narrative.py      The app's generated result line, nearest flip and stress test
model/robustness.py     Property checks on randomly drawn deals
model/comparison.py     Comparison with a discount-only approval rule and with the search
model/commit.py         Prepaid commitments: drawdown, breakage, true-up
model/ramp.py           Multi-year ramps and price locks
model/packaging.py      Tiers, price fences, usage a seat price can support
model/sensitivity.py    Discount, usage and caching grids
model/benchmarks.py     Public list prices at the deal's usage mix
scenarios/              Three synthetic sample deals
data/benchmarks.json    Public list prices with sources and the date checked
docs/                   Pricing memo, methodology, assumptions, architecture, sample approval memo
scripts/                Comparison and diagram scripts
tests/                  Tests by module: recovery checks, random-deal checks, generated copy and a headless run of the app
```

Author: Sebastian Quadrat. License: MIT.
