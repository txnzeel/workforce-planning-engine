"""SQL layer (DuckDB): diagnose the history with SQL, and export a star schema for Power BI."""
import glob
import os

import duckdb
import numpy as np
import pandas as pd

from config import *
from erlang_a import ErlangA

con = duckdb.connect()
hist = pd.read_csv(f"{DATA}/acd_history.csv")
# requirement for what actually arrived, so understaffing can be measured in SQL
tables = {q: ErlangA(p["aht"], p["patience"]) for q, p in QUEUES.items()}
hist["required_on_phone"] = 0
for q, t in tables.items():
    m = hist.queue == q
    hist.loc[m, "required_on_phone"] = t.required(hist.loc[m, "offered"].values)
con.register("acd_history", hist)
con.execute("create table roster as select * from read_csv_auto('../outputs/recommended_roster.csv')")

os.makedirs(f"{OUT}/sql", exist_ok=True)
for path in sorted(glob.glob("../sql/*.sql")):
    name = os.path.basename(path)[:-4]
    df = con.execute(open(path).read()).df()
    df.to_csv(f"{OUT}/sql/{name}.csv", index=False)
    print(f"\n-- {name}\n{df.head(12).to_string(index=False)}")

# Power BI star schema
os.makedirs("../powerbi", exist_ok=True)
fc = np.load(f"{DATA}/plan_forecast.npy")
cover = np.load(f"{DATA}/recommended_cover.npy")
plan = [dict(date=str(START_DATE + np.timedelta64((PLAN_WEEK - 1) * 7 + d, "D")), week=PLAN_WEEK,
             dow=DAY_NAMES[d], interval=slot_label(k), queue=q, forecast_calls=round(float(fc[qi, d, k]), 1),
             agents_scheduled=int(cover[qi, d, k]))
        for qi, q in enumerate(QUEUE_NAMES) for d in range(DAYS) for k in range(SLOTS)]
fact = pd.concat([hist.assign(source="actual"), pd.DataFrame(plan).assign(source="plan")])
fact["date_key"] = fact.date.str.replace("-", "").astype(int)
fact["queue_key"] = fact.queue.map({q: i + 1 for i, q in enumerate(QUEUE_NAMES)})
fact["time_key"] = fact.interval.map({slot_label(k): k for k in range(SLOTS)})
fact.drop(columns=["date", "dow", "interval", "queue"]).to_csv("../powerbi/fact_interval.csv", index=False)
dates = pd.date_range(str(START_DATE), periods=WEEKS * 7)
pd.DataFrame(dict(date_key=dates.strftime("%Y%m%d").astype(int), date=dates.date, week=(np.arange(len(dates)) // 7) + 1,
                  weekday=dates.strftime("%a"), is_weekend=dates.weekday >= 5)).to_csv("../powerbi/dim_date.csv", index=False)
pd.DataFrame([dict(queue_key=i + 1, queue=q, target_aht_s=p["aht"], avg_patience_s=p["patience"])
              for i, (q, p) in enumerate(QUEUES.items())]).to_csv("../powerbi/dim_queue.csv", index=False)
pd.DataFrame(dict(time_key=range(SLOTS), interval=[slot_label(k) for k in range(SLOTS)],
                  hour=[OPEN_HOUR + k // 2 for k in range(SLOTS)],
                  daypart=["Morning" if k < 8 else "Afternoon" if k < 18 else "Evening" for k in range(SLOTS)])
             ).to_csv("../powerbi/dim_time.csv", index=False)
print("\nPower BI tables:", sorted(os.listdir("../powerbi")))
