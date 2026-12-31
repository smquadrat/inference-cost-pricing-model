# Changelog

![Build progression](docs/diagrams/build_progression.png)

## v4.3.3: Picker, pointers and one-page memo

- Clicking the example that is already selected keeps it selected. Before, the highlight cleared while the result stayed.
- Below 1,100 px the example picker gets its own row, so its last option no longer runs off the page.
- The Method tab points to docs/METHODOLOGY.md for the step rules and to `model/packaging.py` for the packaging limit. The README never held either.
- The revenue formula covers the platform commit. End labels on the margin chart sit further apart.
- The sample approval memo fits on one page and says “per M” throughout.
- The pricing memo adds the compliant-terms search. The README and ASSUMPTIONS.md say where the API commit example differs.

## v4.3.2: Chart note

- The note under the margin chart says overage below the floor earns less than the target. It no longer says each token dilutes margin, which the flat line at default settings contradicted.
- The README adds a Try this step where margin falls (overage at $5.00) and drops the test count.

## v4.3.1: Review fixes

- The waterfall labels now add up on both totals. Rounding gross profit could move net contract value by $1K.
- The first screen fits at 1280 by 900: the rule runs as one tighter paragraph and the margin chart is shorter.
- End labels on the margin chart sit beside their own lines and use a true minus. Ticks scale to any range.
- Waterfall ticks use the same unit as the bar labels.
- When inputs cannot be priced, the Method tab says so instead of staying blank. On the Assumptions tab the message also sits by Reset.
- Seat growth shows only on seated deals. Seats at a $0 price count as nothing to price.
- Method names which side owns each band boundary (“over 25%, up to 40%”).

## v4.3.0: The rule up front and a badge that names who signs

- A short block under the title defines the four checks and who signs off, before the result. On a phone it folds under the result.
- The badge names the approver: Rep can sign, Deal desk sign-off or VP Finance sign-off. A row under the result shows each check with its value, its limit and whether it passes.
- The three boxes show net contract value, gross profit and the cheapest terms that pass. On a deal that already passes, that box reads Lowest price that still passes. The waterfall from list price to gross profit sits beside the inputs.
- Every chart has a titled value axis. The margin chart has ticks every 25 points, a labeled 75% target and end labels that never overlap.
- Platform commit, onboarding and CAC are entered in $K. Steps are whole numbers for percentages.
- A limit test drives every input to both ends of its range on all three examples. A browser smoke test and a screenshot comparison script run before release.

## v4.2.1: Reset works and inputs that cannot be priced get a plain message

- Reset and Reset these assumptions now restore every input on screen. Before, they reran the app but the inputs kept their edits.
- Inputs that cannot be priced together get one plain sentence where the result goes, naming the inputs by their labels. The inputs and the Assumptions tab stay on screen so the change can be undone. Before, the app showed an error with internal field names or a traceback. The Assumptions tab went blank too.
- Support share plus the margin target reaching 100% no longer crashes the overage search. The payback limit stops at the 24-month VP Finance line.

## v4.2.0: Explained controls and an Assumptions tab

- The first screen keeps five controls (six for API commit): term, discount, included tokens, the overage price in dollars per million tokens and forecast usage. Each prints a one-line explanation under it. The discount explanation follows the example's terms and the Assumptions tab.
- The All assumptions pop-up is replaced by an Assumptions tab. Every other value the example sets is there, grouped and explained, with the verdict on top. The settings line counts changed assumptions and the tab has its own reset.
- New waterfall in the deal check, from list price to gross profit. The page reads verdict, then where the money goes, then the cheapest terms that pass. The on-screen memo summary is gone. The memo still downloads.
- Overage copy leads with dollars ("$9.50 per M (1.90x list)"). The overage control keeps to the 0.5x to 3x of the live list rate that the model accepts.
- Synthetic is said once, in the header. The random-deal audit line moved to Method. "All four checks fail" replaces "All four of four".

## v4.1.0: One question, one screen

- The app answers one question on one screen: whether this deal can be approved as written and what the cheapest fix is. Tabs cut from six to two (Deal check, Method).
- First screen: the preset described in one sentence, the verdict and nearest flip, an evidence line that says what the random-deal checks do and do not show, four numbers with CAC payback beside the approval route, the margin chart with three directly labeled lines (these terms, overage at its floor, no overage) and a note on why the line has its shape, the cheapest passing terms by term with Load buttons and a three-line memo summary with the discount bridge.
- CAC is now a first-screen input, so the payback check never depends on a hidden input. Growth and churn sit in All assumptions under Payback.
- Removed from the app: Try this and Undo, the share link and page-address state, heatmaps, packaging ladder, prepaid-commit and ramp examples, cohort tables, the robustness audit table and the price table. Each stays in the code and the README.
- Plain check names on screen. Policy thresholds show one decimal when they are not whole.
- Reset returns to the first load. Tab fields survive tab switches.

## v4.0.0: Search and test

- Compliant-terms search by contract term (`model/search.py`): moves only negotiable terms, keeps list prices and the platform fee, caps overage (2x list by default, an input), requires target plus a 0.5-point cushion and tries candidates cheapest first until one passes all four rules. It reports total contract value, the gap to the analytic minimum, the binding constraint and why it found nothing when it does. On the 2,430-deal grid it clears every breach at a median 10.5% price rise.
- Checks on 1,000 random deals (`model/robustness.py`), independent and correlated: overage floor identity, usage direction, search validity, an independent recomputation of each package (payback excluded) and a check that the best quotable terms fail too for every no-package case. Cap and term-bonus sensitivity. Three more seeds in tests.
- Workbench app: inputs on the first screen, a generated result line, the nearest flip, a one-click stress test, All assumptions dialog and links that carry the inputs.
- The approval memo is built from the same result, search and single-change tests as the first screen.
- Generated copy is tested number by number against the model.

## v3.0.0: Explain and compare

- Comparison with a discount-only approval rule on 2,430 synthetic deals (`model/comparison.py`, `scripts/compare_rules.py`).
- The recommended fix is re-tested against all four rules. A payback breach it cannot fix is reported as unresolved.
- A usage commit whose pool is cut now has any new overage priced at the overage floor.
- Recovery checks with planted answers (`tests/test_recovery.py`).
- Tests split by module: 60 tests.
- Overview, decision flow, margin, architecture and build progression diagrams, generated from the model by script.
- One-page CFO pricing memo.

## v2.0.0: Decide and fix

- Recommended fix: a fixed sequence of standard changes in negotiating order. The app applies it in one click.
- Approval memo with Markdown download and an approval matrix by margin and discount band.
- Prepaid commit against pay-as-you-go: drawdown, breakage, rollover and true-up.
- Multi-year ramps with price locks. Discount authority that grows with term.
- Small-model routing. Packaging tiers with price fences and the usage a seat price can carry.
- Public list-price benchmarks with sources and an assumptions page.
- 52 tests, pinned versions, ruff and mypy in CI.

## v1.0.0: Measure

- Hybrid pricing: platform fee, seats, pooled usage, overage, add-ons, discount and term.
- Inference cost with input and output mix and prompt caching.
- Four approval rules with single-lever breakevens to 75% gross margin.
- Discount-by-usage and cache-by-overage sensitivity grids.
- Three-year cohort NRR, CAC payback and LTV:CAC.
- Three synthetic presets, 33 tests and a Streamlit app.
