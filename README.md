# Workforce Planning Engine

**A contact centre with three queues spends ₹48L a month on agents, yet still misses its 80/20 service level at peak hours. This project rebuilds the planning chain end to end and finds a roster that costs 20% less (₹9.9L a month) *and* is more reliable.**

| | Current method | Recommended roster |
|---|---|---|
| Paid agent-hours / week | 6,984 | **5,558** (−20.4%) |
| Agent cost / month* | ₹48.4L | **₹38.5L** |
| Chance every queue hits 80/20 on every day of the week | 85.8% | **95.5%** |
| Service level on the actual plan week | 93.3% | **95.8%** |
| Half-hours below 80/20 (simulated) | 7.4% | **3.3%** |

\*₹160 per paid agent-hour, an assumption. The percentages don't depend on it.

## Explore it

| Page | What is in it |
| --- | --- |
| [Overview](dashboard/index.html) | The decision, KPIs, options compared, weekly trend |
| [Operations](dashboard/operations.html) | Demand curves, staffing heatmaps, shift timelines, forecast error |
| [Process](dashboard/process.html) | As-is and to-be, sequence, roster lifecycle, RACI |
| [Data and system](dashboard/system.html) | Context, data flow and data model |
| [Delivery](dashboard/delivery.html) | Traceability, acceptance checks, fit-gap, risks, roadmap |

Download the repository and open `dashboard/index.html`, or rebuild with `python dashboard/build.py`.
Also: [business case](docs/business_case.md) and [all diagrams](docs/diagrams.md).

![Overview](docs/img/index.png)

![Operations](docs/img/operations.png)

**Staffing calculator:** [txnzeel.github.io/demos/workforce-planner](https://txnzeel.github.io/demos/workforce-planner/) (source in `planner/index.html`).

The plan week (week 17) was held out. Every number above comes from 1,000 simulated weeks of demand and absence, plus the week that actually happened.

![Cost vs risk](outputs/cost_vs_risk.png)

## The pipeline

```
ACD history ─► SQL diagnosis ─► forecast (3 models, backtested) ─► Erlang A requirement
     ─► integer-programming roster ─► Monte Carlo risk test ─► Power BI tables
```

| Stage | What it does | File |
|---|---|---|
| Data | 17 weeks × 3 queues × 7 days × 28 half-hours (≈300k calls). It includes a public holiday, a Sales campaign and the performance the legacy roster delivered. The data is synthetic; see Limitations. | `src/generate_data.py` |
| Diagnosis | Five DuckDB SQL queries: weekly KPIs, the slots where service breaks, staffing gap vs requirement, holiday and campaign impact, roster summary | `sql/*.sql` |
| Forecast | Last-week, 4-week median profile and Poisson gradient boosting, backtested on 4 rolling held-out weeks. The best model is chosen per queue. | `src/forecast.py` |
| Requirement | **Erlang A** (callers abandon), solved exactly from the queue's Markov chain, compared against Erlang C | `src/erlang_a.py` |
| Roster | Tour scheduling as an integer programme (SciPy/HiGHS): shift start, 9h or 4.5h shifts, 2 consecutive days off, part-time ≤ 35% of hours | `src/roster.py` |
| Risk | 1,000 simulated weeks with forecast error (day-level and interval-level) and random daily absence, scored with Erlang A | `src/risk.py` |
| Validation | A discrete-event simulation of the queue checks the Erlang A maths | `src/risk.py` |
| BI | Star schema for Power BI: `fact_interval`, `dim_date`, `dim_queue`, `dim_time` | `powerbi/` |

## What the analysis found

**1. The legacy roster is mostly overstaffed and still breaks at the shift handover.** Measured against what actually arrived, 81–86% of half-hours had at least 2 spare agents, about 2,100 idle agent-hours a week. Meanwhile the 2–5% of half-hours that were short delivered only about 65% service level. Billing misses 80/20 at 17:00 in 50–67% of weeks, which is exactly when the 08:00 shift goes home during the evening peak (`outputs/sql/02_where_service_breaks.csv`, `03_staffing_gap.csv`).

**2. Trailing averages can't see events coming.** During the Sales campaign, volume ran 28–52% above normal and daily service level fell as low as 73.5% (`04_event_impact.csv`).

**3. Forecast accuracy varies by queue, so the model is chosen per queue.** Half-hourly WAPE was 13.9% for Billing (4-week median profile), 17.2% for Tech Support and 21.3% for Sales (gradient boosting). Daily error was 4.5–8.5% MAPE.

![Forecast backtest](outputs/forecast_backtest.png)

**4. Erlang C overstaffs.** It assumes no caller ever hangs up, so it asks for **9.5% more** agent-intervals than Erlang A at the same forecast. My Erlang A implementation matches a discrete-event simulation to within **0.45 percentage points** of service level in all nine test cases (mean gap 0.08 pp).

![Erlang C vs A](outputs/erlang_c_vs_a.png)

**5. Shift design is the biggest lever.** Two fixed shifts force agents to sit through the afternoon lull. Staggered starts plus 4.5-hour part-time shifts follow the curve.

![Monday roster](outputs/monday_roster.png)

**6. Choose the safety margin deliberately rather than as a habit.** I tested 12 plans (forecast at P50, P75 or P90 × interval target of 65–80%). At roughly the same budget (₹35L), a cautious forecast with a slightly lower interval target beats a median forecast at 80%: 67% vs 46% chance of a clean week. The cheapest plan with at least a 90% chance of a clean week was **P90 forecast at an 80% interval target**, which is the recommendation (`outputs/risk_grid.csv`).

## Recommendation

1. Move to the staggered full-time + part-time roster in `outputs/recommended_roster.csv`: 166 agents, 81 full-time and 85 part-time, with 5–8 start times per queue.
2. Plan to the P90 forecast with Erlang A, and drop the flat buffers and Erlang C.
3. Pre-load campaign uplift into the forecast instead of waiting for trailing averages to catch up.
4. Report service level by queue and day, not as a weekly blend that hides 17:00 failures.

## How this was built

Built with AI coding assistance (Claude).

## Limitations

- The data is synthetic but built to behave like a real ACD export (same columns). Swap in a real export and rerun.
- Erlang A assumes exponential handle and patience times and one skill per agent. Multi-skill routing and real handle-time distributions are the next step and would be tested with the simulator.
- Break placement within shifts is covered by the 22% planned shrinkage, not scheduled explicitly.

## Run it

```bash
pip install -r requirements.txt
cd src
python generate_data.py   # data/
python run_all.py         # forecast, requirement, rosters, risk test, charts -> outputs/  (~1 min)
python sql_layer.py       # SQL diagnosis -> outputs/sql/, Power BI tables -> powerbi/
cd .. && pytest -q        # 5 tests: Erlang A vs Erlang C and simulation, roster coverage
```
