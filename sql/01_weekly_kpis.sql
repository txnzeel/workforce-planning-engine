-- Weekly service KPIs by queue
select queue, week,
       sum(offered)                                               as offered,
       round(100.0 * sum(answered_within_20s) / sum(offered), 1)  as service_level_pct,
       round(100.0 * sum(abandoned) / sum(offered), 1)            as abandon_pct,
       round(sum(aht_s * answered) / sum(answered))               as aht_s,
       round(sum(agents_scheduled) / 2.0)                         as scheduled_hours
from acd_history
group by queue, week
order by queue, week;
