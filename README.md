# Studio North monthly dashboard

Team16 · MQM 553Q · FAQ 4

## Open the tested version

Use Python 3.13. From a checkout of the submitted commit run:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

On Windows activate with `.venv\Scripts\activate`. Open the local URL printed by Streamlit (normally http://localhost:8501). The app reads the checked-in snapshots. Use **Previous**, **Next**, or the month menu to select January 2024 through December 2025. It opens in November 2025 for a one-click comparison with December. Select a campaign segment to see its contribution path and cost lines.

We chose Streamlit after comparing it with Dash. Both support linked inputs and charts. Streamlit gives us native session state, tables and a month selector in one Python entry point, which makes the month controls and clean-checkout launch simpler for this dashboard.

## Reading the dashboard

- **Observed retention:** first successful payment defines the acquisition cohort. Each cell divides retained members by original joiners. Payment 1 is the joining month, and future cells stay blank.
- **Observed segment mix and revenue:** new members are grouped by acquisition channel and stated need for the selected month. Net revenue is ledger payments less discounts and refunds. Contribution also subtracts recorded variable costs.
- **Historical CAC and tested iCAC:** historical CAC divides tracked acquisition spending by the acquired population at the corresponding grain. Credited CAC attributes all treated buyers to the campaign. iCAC divides incremental experiment spend by incremental buyers, using the contemporaneous control arm. The 95% interval inverts the course's approximate lift interval. Each segment uses its latest completed test.
- **Value and payback:** the acquisition benchmark uses the most recent common cohort with six observed payments in all four segments. The earliest five views use the January 2024 cohort and show its shorter observed history. First-year LTV values the first twelve monthly contributions with a 1% monthly discount beginning at payment one. Cash payback is the first undiscounted cumulative contribution crossing the relevant CAC. Earlier snapshots show observed contribution without extrapolation. December 2025 adds the course forecast for July 2025 joiners, with the projected portion shown separately.
- **Timing:** operating, attribution and profile records enter before the first day of the next month. A randomized test enters when follow-up closes, including at midnight on that cutoff. This matches the report's December test, which closes January 1, 2026. For example, the November tests that closed after midnight December 1 are unavailable in November.
- **Decision rule:** consider measured expansion of Search / build skill when available discounted contribution exceeds the upper 95% iCAC bound and the available path shows payback. This team-defined rule assumes incremental buyers follow the matched operating benchmark. Keep a randomized holdout and monitor renewal and early contribution. The forecast is the released full-history fit, so an earlier forecast-based decision is untested.

## Validation

The June 2024 and July 2025 snapshots are reconstructed independently from cutoff-filtered raw records in `verify_early.py`. The June replay matches all 21 retention cells and verifies that no experiment enters before follow-up is complete. The July replay matches 190 retention cells, 266 new customers, 2,286 retained members, $152,775.50 net revenue, $71,014.00 contribution, $79.84 historical CAC and all four eligible holdouts. Search / build skill had 49 incremental buyers and $224.49 iCAC. The replay checks that forecast values are absent.

December reproduces the Executive Report's Table 6 at its whole-dollar display precision and Figure 10 payback:

| Segment | 12-payment contribution | iCAC | Contribution less iCAC | iCAC payback |
| --- | ---: | ---: | ---: | --- |
| Search / build skill | $284 | $151 | $133 | Payment 6, observed benchmark path |
| Partner / build skill | $300 | $239 | $60 | Payment 9, forecast benchmark path |
| Search / save time | $187 | $256 | -$69 | Beyond 12 |
| Partner / save time | $215 | $297 | -$82 | Beyond 12 |

Differences are computed before rounding. The public reference estimate for Search / build skill is $284.0323 versus $284.04 in the report summary, a one-cent display difference. The dashboard retains the public fitted estimate. December iCAC is $150.68 with a $116–$215 interval. In November the latest completed Search / build skill test had $196 iCAC, and observed discounted value was about $133. **December 2025 is the first month that meets the implemented expansion rule.**

## Rebuild the snapshots

The public source is [Customer Economics Lab at the pinned revision](https://github.com/longxiutian/customer-economics-lab/tree/e57bbbec463a40942c7ad6dae4d04f18b0e16ad8). The course SQL is included with its MIT license. Only the aggregate snapshots are needed to run the app.

```sh
git clone https://github.com/longxiutian/customer-economics-lab.git ../customer-economics-lab
git -C ../customer-economics-lab checkout e57bbbec463a40942c7ad6dae4d04f18b0e16ad8
python -m pip install -r requirements-build.txt
python build_data.py ../customer-economics-lab
python verify_early.py ../customer-economics-lab
git diff --exit-code -- data/snapshots.json
```
