-- Holiday and campaign impact vs the same weekday in normal weeks
with daily as (
  select queue, week, dow, max(is_holiday) as hol, max(is_campaign) as camp,
         sum(offered) as calls,
         sum(answered_within_20s)::double / sum(offered) as sl
  from acd_history group by queue, week, dow
), base as (
  select queue, dow, avg(calls) as normal_calls, avg(sl) as normal_sl
  from daily where hol = 0 and camp = 0 group by queue, dow
)
select d.queue, d.week, d.dow,
       case when d.hol = 1 then 'Public holiday' else 'Sales campaign' end as event,
       d.calls, round(b.normal_calls)                                     as normal_calls,
       round(100.0 * (d.calls / b.normal_calls - 1), 0)                   as volume_change_pct,
       round(100.0 * d.sl, 1) as sl_pct, round(100.0 * b.normal_sl, 1)    as normal_sl_pct
from daily d join base b using (queue, dow)
where d.hol = 1 or d.camp = 1
order by event, d.queue, d.week, d.dow;
