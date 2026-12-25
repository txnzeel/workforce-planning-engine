# Business case: contact-centre workforce plan

> All data in this project is synthetic. The figures show the method, not results at a real company.

## Problem
Three queues cost about ₹48.4L a month in agent time and still miss 80/20 (80% of calls answered in 20 seconds) at peaks. Most half-hours are overstaffed while a few, such as Billing at 17:00, are short.

## Stakeholders

| Who | What they care about | What they decide |
| --- | --- | --- |
| Operations manager | Service level, abandonment | Whether to pilot the roster |
| Workforce planner | Forecast accuracy, a roster they can run | How to plan each week |
| Finance | Cost per month | Whether the saving is real |
| Team leads and agents | Shift times, days off | Whether the roster is workable |

## Process and system design
See [diagrams](diagrams.md).

## Requirements and testing
Written after the analysis was built. See [traceability.csv](traceability.csv); each row is checked by `python dashboard/build.py`.

## Cost and benefit

| | Current | Recommended |
| --- | --- | --- |
| Agent cost per month | ₹48.4L | ₹38.5L |
| Chance of a clean week | 85.8% | 95.5% |
| Half-hours below 80/20 | 7.4% | 3.3% |

The difference is about ₹9.9L a month, or ₹1.19 crore a year if every month looks the same. It assumes ₹160 per paid agent-hour. Rollout costs (hiring part-time staff, training, change management) are **not** estimated here.

## Risks

| Risk | Response |
| --- | --- |
| Agents reject new shift times | Pilot one queue and collect feedback |
| Part-time hiring is slow | Phase the roster in |
| Real call patterns differ from synthetic data | Rerun on a real export before any decision |

## User acceptance test for the pilot
Proposed, not run. The pilot passes if, over four weeks, every queue meets 80/20 on at least as many days as before, abandonment does not rise, and paid hours fall.
