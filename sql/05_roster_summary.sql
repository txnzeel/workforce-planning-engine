-- Recommended roster: headcount and paid hours by queue and contract
select queue, contract,
       sum(agents)                                                      as agents,
       sum(agents * case when contract like 'Full%' then 45 else 22.5 end) as paid_hours_week,
       count(distinct start)                                            as distinct_start_times
from roster
group by queue, contract
order by queue, contract;
