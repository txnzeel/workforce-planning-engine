"""Build the five dashboard pages from the pipeline outputs.  Run: python dashboard/build.py

Charts are inline SVG, so the pages work offline. Diagrams come from docs/diagrams/*.svg.
"""
import csv, html, json, re
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
OUT, PBI, DIA, DASH = ROOT / "outputs", ROOT / "powerbi", ROOT / "docs" / "diagrams", ROOT / "dashboard"
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
SLOTS = [f"{8 + k // 2:02d}:{'30' if k % 2 else '00'}" for k in range(28)]
BLUE, ORANGE, AQUA, RED = "var(--s1)", "var(--s2)", "var(--s3)", "var(--bad)"

h = json.loads((OUT / "headline.json").read_text())
cur, rec = h["current"], h["recommended"]
plans = pd.read_csv(OUT / "plan_comparison.csv")
breaks = pd.read_csv(OUT / "sql" / "02_where_service_breaks.csv")
weekly = pd.read_csv(OUT / "sql" / "01_weekly_kpis.csv")
gap = pd.read_csv(OUT / "sql" / "03_staffing_gap.csv")
events = pd.read_csv(OUT / "sql" / "04_event_impact.csv")
roster = pd.read_csv(OUT / "recommended_roster.csv")
back = pd.read_csv(OUT / "forecast_backtest.csv")
valid = pd.read_csv(OUT / "erlang_a_vs_simulation.csv")
risk = pd.read_csv(OUT / "risk_grid.csv")
fact = (pd.read_csv(PBI / "fact_interval.csv").merge(pd.read_csv(PBI / "dim_date.csv")[["date_key", "weekday"]])
        .merge(pd.read_csv(PBI / "dim_queue.csv")[["queue_key", "queue"]])
        .merge(pd.read_csv(PBI / "dim_time.csv")[["time_key", "interval"]]))
actual, planned = fact[fact.source == "actual"], fact[fact.source == "plan"]
QUEUES = ["Billing", "Tech Support", "Sales"]
e = html.escape


def svg(w, ht, body, label):
    return f'<div class="scroll"><svg viewBox="0 0 {w} {ht}" role="img" aria-label="{e(label)}" style="min-width:{min(w, 620)}px">{body}</svg></div>'


def text(x, y, s, anchor="start", cls=""):
    return f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" class="{cls}">{e(str(s))}</text>'


def line_chart(series, xlabels, label, every=4, fmt="{:,.0f}", zero=True):
    """series: list of (name, colour, values)."""
    w, ht, l, b = 900, 250, 52, 26
    vals = [v for _, _, vs in series for v in vs]
    lo, hi = (0 if zero else min(vals) - 1), max(vals) * (1.08 if zero else 1.0) + (0 if zero else 1)
    X = lambda i: l + i * (w - l - 10) / (len(xlabels) - 1)
    Y = lambda v: 8 + (hi - v) / (hi - lo) * (ht - b - 8)
    s = ""
    for k in range(5):
        v = lo + (hi - lo) * k / 4
        s += f'<line x1="{l}" x2="{w-10}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" class="grid"/>' + text(l - 6, Y(v) + 4, fmt.format(v), "end")
    for i, x in enumerate(xlabels):
        if i % every == 0:
            s += text(X(i), ht - 6, x, "middle")
    for name, col, vs in series:
        s += f'<polyline fill="none" style="stroke:{col}" stroke-width="2" points="{" ".join(f"{X(i):.1f},{Y(v):.1f}" for i, v in enumerate(vs))}"/>'
        s += "".join(f'<circle cx="{X(i):.1f}" cy="{Y(v):.1f}" r="6" fill="transparent"><title>{e(name)}, {xlabels[i]}: {fmt.format(v)}</title></circle>' for i, v in enumerate(vs))
    legend = "" if len(series) < 2 else '<p class="legend">' + "".join(f'<span><i style="background:{c}"></i>{e(n)}</span>' for n, c, _ in series) + "</p>"
    return legend + svg(w, ht, s, label)


def bars(rows, top, fmt):
    return "".join(f'<div class="row{" hi" if hi else ""}"><span>{e(n)}</span><div class="track"><i style="width:{max(v / top, 0):.1%}"></i></div><em>{fmt(v)}</em></div>'
                   for n, v, hi in rows)


def heat(queue):
    m = actual[actual.queue == queue].assign(g=lambda d: d.agents_on_phone - d.required_on_phone).groupby(["weekday", "interval"]).g.mean()
    top = max(abs(m.min()), abs(m.max()))
    cw, ch, l = 29, 22, 44
    s = "".join(text(l + i * cw + 1, 12, SLOTS[i][:2]) for i in range(0, 28, 2))
    for r, d in enumerate(DAYS):
        s += text(0, 34 + r * ch, d)
        for i, t in enumerate(SLOTS):
            v = m[(d, t)]
            s += (f'<rect x="{l+i*cw}" y="{18+r*ch}" width="{cw-2}" height="{ch-2}" rx="3" class="cell"/>'
                  f'<rect x="{l+i*cw}" y="{18+r*ch}" width="{cw-2}" height="{ch-2}" rx="3" style="fill:{BLUE if v >= 0 else RED}" fill-opacity="{min(abs(v)/top, 1):.2f}">'
                  f'<title>{queue} {d} {t}: {v:+.1f} agents against need</title></rect>')
    return svg(l + 28 * cw, 20 + 7 * ch, s, f"Average spare or short agents, {queue}")


def coverage(queue, day):
    q = roster[roster.queue == queue]
    q = q[~q.days_off.str.contains(day)]
    return [int(q[(q.start <= t) & (q.end > t)].agents.sum()) for t in SLOTS]


def shifts(queue):
    q = roster[roster.queue == queue].groupby(["contract", "start", "end"]).agents.sum().reset_index().sort_values(["start", "end"])
    X = lambda t: 150 + (int(t[:2]) + int(t[3:]) / 60 - 8) * 52
    s = "".join(text(X(f"{hh:02d}:00"), 12, f"{hh:02d}", "middle") for hh in range(8, 23, 2))
    for k, r in enumerate(q.itertuples()):
        y = 20 + k * 20
        s += text(0, y + 12, f"{r.start}–{r.end}  ×{r.agents}")
        s += f'<rect x="{X(r.start):.0f}" y="{y}" width="{X(r.end)-X(r.start):.0f}" height="15" rx="4" style="fill:{BLUE if r.contract.startswith("Full") else ORANGE}"><title>{r.agents} {r.contract}, {r.start} to {r.end}</title></rect>'
    return ('<p class="legend"><span><i style="background:var(--s1)"></i>Full-time</span><span><i style="background:var(--s2)"></i>Part-time</span></p>'
            + svg(900, 26 + len(q) * 20, s, f"Shift timeline, {queue}"))


def table(cols, rows):
    return ('<div class="scroll"><table><tr>' + "".join(f"<th>{e(c)}</th>" for c in cols) + "</tr>"
            + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</table></div>")


def card(label, value, note):
    return f'<div class="card"><span>{label}</span><b>{value}</b><small>{note}</small></div>'


def sec(title, body, note=""):
    return f'<section><h2>{title}</h2>{f"<p>{note}</p>" if note else ""}{body}</section>'


def diagram(name, title, note=""):
    s = (DIA / f"{name}.svg").read_text()
    wide = float(re.search(r'viewBox="([^"]+)"', s).group(1).split()[2])
    return sec(title, f'<div class="scroll diagram"><div style="min-width:{min(wide, 640):.0f}px;max-width:{wide:.0f}px;margin:auto">{s}</div></div>', note)


def tabs(items):
    return "".join(f"<details{' open' if i == 0 else ''}><summary>{e(n)}</summary>{b}</details>" for i, (n, b) in enumerate(items))


# ---------- acceptance checks, run against the real output files ----------
def consecutive(off):
    a, b = (DAYS.index(x) for x in off.split("+"))
    return (a - b) % 7 in (1, 6)


hours = roster.assign(h=roster.agents * roster.contract.str.startswith("Full").map({True: 45.0, False: 22.5}))
pt_share = hours[~hours.contract.str.startswith("Full")].h.sum() / hours.h.sum()
reqs = [
    ("R1", "Must", "Forecast each queue with a tested model", "A backtest result exists for every queue", "Forecasting", set(back.queue) == set(QUEUES), "forecast_backtest.csv"),
    ("R2", "Must", "Show where service breaks", "Misses listed by queue, day and half-hour", "SQL layer", {"queue", "dow", "interval"} <= set(breaks.columns), "sql/02_where_service_breaks.csv"),
    ("R3", "Must", "Give two consecutive days off", "Every roster line passes", "Roster optimiser", bool(roster.days_off.map(consecutive).all()), "recommended_roster.csv"),
    ("R4", "Must", "Cap part-time hours at 35%", f"Actual share {pt_share:.1%}", "Roster optimiser", bool(pt_share <= 0.35 + 1e-9), "recommended_roster.csv"),
    ("R5", "Must", "Staffing maths agrees with simulation", f"Largest gap {valid.gap_pp.abs().max():.2f} points (limit 1)", "Erlang A", bool(valid.gap_pp.abs().max() <= 1), "erlang_a_vs_simulation.csv"),
    ("R6", "Should", "Cost less than today without more risk", "Lower cost and clean-week chance not lower", "Risk test", rec["monthly_cost_lakh"] < cur["monthly_cost_lakh"] and rec["p_clean_week"] >= cur["p_clean_week"], "headline.json"),
    ("R7", "Should", "Hold up on the unseen week", "No queue-day below 80/20 in week 17", "Risk test", rec["week17_queue_days_missed"] == 0, "headline.json"),
]
passed = sum(r[5] for r in reqs)

# ---------- pages ----------
PAGES = [("index", "Overview"), ("operations", "Operations"), ("process", "Process"), ("system", "Data and system"), ("delivery", "Delivery")]
CSS = """
:root{--bg:#f9f9f9;--card:#fff;--ink:#191919;--muted:#666;--line:#e6e6e6;--s1:#257de0;--s2:#f47230;--s3:#00b894;--bad:#ec4647;--bar:#bbb}
@media(prefers-color-scheme:dark){:root{--bg:#0b0b0b;--card:#191919;--ink:#efefef;--muted:#9c9c9c;--line:#333;--s1:#338ced;--s2:#e76624;--s3:#00a888;--bad:#eb6263;--bar:#555}}
*{box-sizing:border-box;margin:0}body{font:15px/1.5 system-ui,sans-serif;background:var(--bg);color:var(--ink);padding:16px}
main{max-width:1000px;margin:auto;display:grid;gap:16px;grid-template-columns:minmax(0,1fr)}h1{font-size:24px;line-height:1.25}h2{font-size:16px;margin-bottom:8px}
nav{display:flex;flex-wrap:wrap;gap:6px}nav a{padding:6px 12px;border:1px solid var(--line);border-radius:99px;color:var(--ink);text-decoration:none;background:var(--card)}
nav a.on{background:var(--s1);border-color:var(--s1);color:#fff}p,small,footer{color:var(--muted)}p{margin-bottom:8px}
section,.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px;min-width:0}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}.card span{display:block;color:var(--muted);font-size:13px}.card b{display:block;font-size:26px}
.scroll{overflow-x:auto}svg{width:100%;height:auto;display:block}svg text{font-size:11px;fill:var(--muted)}.grid{stroke:var(--line)}.cell{fill:var(--line)}
.diagram{background:#fff;border-radius:8px;padding:8px}.diagram svg{margin:auto}.diagram svg text{fill:#191919;font-size:revert-layer}
.row{display:grid;grid-template-columns:minmax(100px,220px) 1fr 62px;gap:8px;align-items:center;margin:7px 0;font-size:13px}.track{height:14px}
.track i{display:block;height:100%;background:var(--bar);border-radius:4px}.hi i{background:var(--s1)}.hi{font-weight:600}em{font-style:normal;text-align:right}
table{width:100%;border-collapse:collapse;font-size:13px}td,th{padding:6px 8px 6px 0;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
.legend{display:flex;gap:16px;font-size:12px}.legend i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:5px}
details{border-top:1px solid var(--line);padding:8px 0}summary{cursor:pointer;font-weight:600;margin-bottom:6px}
.grid2{display:grid;grid-template-columns:repeat(3,1fr);gap:6px}.grid2 div{border:1px solid var(--line);border-radius:8px;padding:10px;font-size:13px}
.r3{background:color-mix(in srgb,var(--bad) 35%,transparent)}.r2{background:color-mix(in srgb,var(--s2) 30%,transparent)}.r1{background:color-mix(in srgb,var(--s3) 25%,transparent)}
"""


def page(key, title, sub, body):
    nav = "".join(f'<a class="{"on" if k == key else ""}" href="{k}.html">{n}</a>' for k, n in PAGES)
    (DASH / f"{key}.html").write_text(
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>'
        f'<style>{CSS}</style></head><body><main><nav>{nav}</nav><header><h1>{title}</h1><p>{sub}</p></header>{body}'
        f'<footer>All data is synthetic. Costs assume ₹160 per paid agent-hour.</footer></main></body></html>', encoding="utf-8")


# overview
wk = weekly.pivot(index="week", columns="queue", values="service_level_pct")
is_rec = lambda p: p.startswith("Recommended")
page("index", f"Staggered roster: save ₹{h['monthly_saving_lakh']:.1f}L a month with fewer misses", "Contact-centre workforce plan for three queues",
     '<div class="cards">' + card("Agent cost per month", f"₹{rec['monthly_cost_lakh']:.1f}L", f"Today ₹{cur['monthly_cost_lakh']:.1f}L")
     + card("Paid hours per week", f"{rec['paid_hours_week']:,.0f}", f"Today {cur['paid_hours_week']:,.0f}")
     + card("Chance of a clean week", f"{rec['p_clean_week']:.1%}", f"Today {cur['p_clean_week']:.1%}")
     + card("Half-hours below 80/20", f"{rec['intervals_below_80']:.1%}", f"Today {cur['intervals_below_80']:.1%}")
     + card("Abandoned calls", f"{rec['abandon_rate']:.1%}", f"Today {cur['abandon_rate']:.1%}")
     + card("Acceptance checks", f"{passed} of {len(reqs)}", "Run against the outputs") + "</div>"
     + sec("Monthly agent cost by option", bars([(r.plan, r.monthly_cost_lakh, is_rec(r.plan)) for r in plans.itertuples()], plans.monthly_cost_lakh.max(), lambda v: f"₹{v:.1f}L"))
     + sec("Chance of a clean week by option", bars([(r.plan, r.p_clean_week, is_rec(r.plan)) for r in plans.itertuples()], 1, lambda v: f"{v:.0%}"),
           "A clean week means every queue meets 80% answered in 20 seconds on every day.")
     + sec("Weekly service level so far (%)", line_chart([(q, c, wk[q].tolist()) for q, c in zip(QUEUES, [BLUE, ORANGE, AQUA])],
           [f"W{w}" for w in wk.index], "Weekly service level by queue", every=1, zero=False), "Weekly averages look healthy and hide the peaks.")
     + sec("Decision needed", "<p>Approve a pilot on one queue. Judge it on service level by queue and day, abandonment and paid hours.</p>"))

# operations
prof = actual.groupby(["queue", "interval", "weekday", "week"]).offered.sum().groupby(["queue", "interval"]).mean()
demand = line_chart([(q, c, [prof[(q, t)] for t in SLOTS]) for q, c in zip(QUEUES, [BLUE, ORANGE, AQUA])], SLOTS, "Average calls per half-hour")
week17 = tabs([(q, line_chart([("Forecast calls", BLUE, [planned[(planned.queue == q) & (planned.weekday == "Mon") & (planned.interval == t)].forecast_calls.sum() for t in SLOTS]),
                               ("Agents rostered", ORANGE, coverage(q, "Mon"))], SLOTS, f"{q} Monday of week 17")) for q in QUEUES])
page("operations", "Operations: demand, staffing and roster", "Where the current plan has too many or too few people",
     sec("When calls arrive", demand, "Average calls in each half-hour of a day, by queue.")
     + sec("Current plan: spare or short agents", tabs([(q, heat(q)) for q in QUEUES]) +
           '<p class="legend"><span><i style="background:var(--s1)"></i>More than needed</span><span><i style="background:var(--bad)"></i>Fewer than needed</span></p>',
           "Average over past weeks. Stronger colour means a bigger gap. Grey is close to need.")
     + sec("Share of half-hours by staffing level", table(["Queue", "Staffing", "Share", "Service level", "Idle agent-hours"],
           [(r.queue, r.staffing, f"{r.pct_of_intervals}%", f"{r.service_level_pct}%", f"{r.idle_agent_hours:,.0f}") for r in gap.itertuples()]))
     + sec("Worst half-hours today", table(["Queue", "When", "Weeks missed", "Service level"],
           [(r.queue, f"{r.dow} {r.interval}", f"{r.pct_weeks_missed:.0f}%", f"{r.avg_sl_pct}%") for r in breaks.head(10).itertuples()]))
     + sec("Week 17 Monday: forecast and new roster", week17, "Both lines are counts: calls expected and agents rostered in each half-hour.")
     + sec("Recommended shifts", tabs([(q, shifts(q)) for q in QUEUES]), "Agents on each start and end time across the week.")
     + sec("Forecast error by model (lower is better)", tabs([(q, bars([(r.model, r.interval_wape, r.model == h["chosen_models"][q]) for r in back[back.queue == q].itertuples()],
           back.interval_wape.max(), lambda v: f"{v:.1%}")) for q in QUEUES]), "Half-hour error on four held-out weeks. The blue bar is the chosen model.")
     + sec("Holidays and campaigns", table(["Queue", "Week, day", "Event", "Volume change", "Service level", "Normal"],
           [(r.queue, f"{r.week}, {r.dow}", r.event, f"{r.volume_change_pct:+.0f}%", f"{r.sl_pct}%", f"{r.normal_sl_pct}%") for r in events.itertuples()])))

# process
raci = [("Load and check data", "R", "A", "", ""), ("Forecast and staff", "R", "A", "I", ""), ("Approve roster", "C", "A, R", "C", "I"),
        ("Change shift times", "C", "A", "I", "C"), ("Review results", "R", "A", "I", "I")]
page("process", "Process: how planning works today and how it should", "Before and after, who does what, and the roster lifecycle",
     diagram("02_as_is", "As-is", "Blue is the planner, orange the manager.") + diagram("03_to_be", "To-be", "Blue is the planner, green the engine, orange the manager.") + diagram("06_sequence", "Weekly planning, step by step") + diagram("07_states", "Roster lifecycle")
     + sec("Who does what (RACI, proposed)", table(["Activity", "Planner", "Ops manager", "Finance", "Team leads"], raci), "R does it, A answers for it, C is consulted, I is informed."))

# system
page("system", "Data and system design", "What feeds the engine, how data moves and how it is stored",
     diagram("01_context", "System context", "Live integrations are proposed. Today the engine reads CSV files.")
     + diagram("04_dfd", "Data flow") + diagram("05_erd", "Data model", "The star schema exported for Power BI."))

# delivery
stake = [("Keep satisfied<br><b>Finance</b>", "r2"), ("Manage closely<br><b>Operations manager</b>", "r3"), ("Manage closely<br><b>Workforce planner</b>", "r3"),
         ("Monitor<br><b>IT and data owners</b>", "r1"), ("Keep informed<br><b>Team leads</b>", "r1"), ("Keep informed<br><b>Agents</b>", "r1")]
fit = [("Forecast by queue", "Trailing average", "Model chosen per queue", "Met in prototype"), ("Staffing requirement", "Flat buffer", "Erlang A", "Met in prototype"),
       ("Shift design", "Two fixed shifts", "Staggered full and part-time", "Met in prototype"), ("Risk view", "None", "1,000 simulated weeks", "Met in prototype"),
       ("Live data feed", "Manual files", "Automatic load", "Gap"), ("Shift swaps and leave", "Not covered", "Agent self-service", "Gap")]
risks = [("Agents reject new shifts", "Medium", "High", "Pilot one queue and collect feedback", "r3"), ("Part-time hiring is slow", "Medium", "Medium", "Phase the roster in", "r2"),
         ("Real calls differ from synthetic data", "High", "High", "Rerun on a real export first", "r3"), ("Data arrives late or duplicated", "Low", "Medium", "Check row counts and keys on load", "r1")]
page("delivery", "Delivery: requirements, testing and rollout", "From the need to a tested result and a proposed pilot",
     sec("Requirements traceability and acceptance", table(["ID", "Priority", "Requirement", "Accepted when", "Built in", "Evidence", "Result"],
         [(i, p, r, c, m, f"<code>{ev}</code>", "✅ Pass" if ok else "❌ Fail") for i, p, r, c, m, ok, ev in reqs]),
         "Requirements were written after the analysis was built. The results are checked by code each time this page is built.")
     + sec("Fit-gap analysis", table(["Capability", "Today", "Needed", "Status"], fit))
     + sec("Stakeholder map (proposed)", '<div class="grid2">' + "".join(f'<div class="{c}">{t}</div>' for t, c in stake[:3] + stake[3:]) + "</div>")
     + sec("Risk register", table(["Risk", "Likelihood", "Impact", "Rating", "Response"], [(a, b, c, f'<span class="{k}">{dict(r3="High", r2="Medium", r1="Low")[k]}</span>', d) for a, b, c, d, k in risks]))
     + diagram("08_roadmap", "Pilot roadmap", "A proposal. Nothing here has been run with real users."))

with open(ROOT / "docs" / "traceability.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["id", "priority", "requirement", "accepted_when", "built_in", "result", "evidence"])
    w.writerows([(i, p, r, c, m, "Pass" if ok else "Fail", ev) for i, p, r, c, m, ok, ev in reqs])
print(f"built {len(PAGES)} pages; acceptance checks {passed}/{len(reqs)}")
