-- Was each interval under- or over-staffed against what actually arrived?
with gap as (
  select queue, interval, offered, answered_within_20s,
         agents_on_phone - required_on_phone as gap
  from acd_history where offered > 0
)
select queue,
       case when gap < -1 then 'Under-staffed (2+ short)'
            when gap <= 1 then 'About right (+/-1)'
            else 'Over-staffed (2+ spare)' end                    as staffing,
       count(*)                                                    as intervals,
       round(100.0 * count(*) / sum(count(*)) over (partition by queue), 1) as pct_of_intervals,
       round(100.0 * sum(answered_within_20s) / sum(offered), 1)  as service_level_pct,
       round(sum(greatest(gap, 0)) / 2.0)                          as idle_agent_hours
from gap
group by queue, staffing
order by queue, staffing;
