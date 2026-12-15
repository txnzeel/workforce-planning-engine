-- Which weekday x half-hour slots miss 80/20 most often (normal weeks only)
with iv as (
  select queue, dow, interval,
         answered_within_20s::double / nullif(offered, 0) as sl
  from acd_history
  where is_holiday = 0 and is_campaign = 0 and offered > 0
)
select queue, dow, interval,
       count(*)                                         as weeks_observed,
       round(100.0 * avg((sl < 0.80)::int), 0)          as pct_weeks_missed,
       round(100.0 * avg(sl), 1)                        as avg_sl_pct
from iv
group by queue, dow, interval
qualify row_number() over (partition by queue order by avg((sl < 0.80)::int) desc, avg(sl)) <= 5
order by queue, pct_weeks_missed desc;
