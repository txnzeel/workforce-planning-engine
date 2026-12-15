"""Shared settings for the Workforce Planning Engine."""
import numpy as np

INTERVAL_S = 1800          # half-hour intervals
OPEN_HOUR = 8              # centre open 08:00-22:00
SLOTS = 28                 # half-hours per day
DAYS = 7
WEEKS = 17                 # weeks 1-16 = history, week 17 = the week being planned
PLAN_WEEK = 17
BACKTEST_WEEKS = [13, 14, 15, 16]
START_DATE = np.datetime64("2026-07-06")   # a Monday

SL_TARGET = 0.80           # 80% of calls answered...
SL_SECONDS = 20            # ...within 20 seconds
PLANNED_SHRINK = 0.22      # breaks, coaching, training, meetings
ABSENT_MEAN = 0.10         # unplanned absence (random by day)
TOTAL_SHRINK = 1 - (1 - PLANNED_SHRINK) * (1 - ABSENT_MEAN)   # ~29.8%

FT_SLOTS = 18              # 9h paid full-time shift
PT_SLOTS = 9               # 4.5h paid part-time shift
MAX_PT_SHARE = 0.35        # part-time hours capped at 35% of paid hours
COST_PER_HOUR = 160        # INR per paid agent-hour (assumption)
WEEKS_PER_MONTH = 52 / 12

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

# peaks: (hour, amplitude, width in hours); day: Mon..Sun relative volume
QUEUES = {
    "Billing": dict(weekly=9000, aht=300, patience=150, trend=0.005,
                    peaks=[(10.5, 1.0, 1.4), (17.0, 0.8, 1.6)],
                    day=[1.25, 1.10, 1.00, 0.98, 0.95, 0.92, 0.80]),
    "Tech Support": dict(weekly=5500, aht=540, patience=240, trend=0.015,
                         peaks=[(12.0, 1.0, 2.4), (19.5, 0.5, 1.5)],
                         day=[1.15, 1.08, 1.02, 1.00, 0.98, 0.92, 0.85]),
    "Sales": dict(weekly=3200, aht=270, patience=90, trend=0.005,
                  peaks=[(13.0, 0.5, 1.5), (19.0, 1.0, 1.4)],
                  day=[0.85, 0.88, 0.90, 0.95, 1.05, 1.20, 1.17]),
}
QUEUE_NAMES = list(QUEUES)
HOLIDAY = (12, 2)            # week 12, Wednesday: public holiday
CAMPAIGN = dict(queue="Sales", weeks={9, 10}, lift=1.40)

DATA = "../data"
OUT = "../outputs"


def slot_label(k):
    h = OPEN_HOUR + k // 2
    return f"{h:02d}:{'30' if k % 2 else '00'}"
