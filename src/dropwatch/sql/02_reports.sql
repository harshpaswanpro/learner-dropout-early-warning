-- Where each intake loses people, from enrolling to finishing.
create or replace table funnel as
with first_work as (
    select course, intake, min(due_day) as due_day from assessments where kind = 'TMA' group by all
), submitted as (
    select distinct s.course, s.intake, s.learner_id
    from submissions s join assessments a using (assessment_id) join first_work f on f.course = a.course and f.intake = a.intake
    where a.due_day = f.due_day and a.kind = 'TMA'
)
select l.course, l.intake, count(*) as enrolled,
       count(*) filter (l.withdrew_day is null or l.withdrew_day > 0) as there_on_day_1,
       count(*) filter ((l.withdrew_day is null or l.withdrew_day > 0) and s.learner_id is not null) as first_coursework,
       count(*) filter ((l.withdrew_day is null or l.withdrew_day > c.length_days / 2) and s.learner_id is not null) as halfway,
       count(*) filter (l.final_result in ('Pass', 'Distinction') and s.learner_id is not null) as passed
from learners l join courses c using (course, intake) left join submitted s using (course, intake, learner_id)
group by all order by 1, 2;

-- Share of day-1 learners still enrolled at the end of each week.
create or replace table retention as
select l.course, l.intake, w.week,
       count(*) as started,
       count(*) filter (l.withdrew_day is null or l.withdrew_day > w.week * 7 - 1) / count(*) as still_enrolled
from learners l join weeks w using (course, intake)
where l.withdrew_day is null or l.withdrew_day > 0
group by all order by 1, 2, 3;

-- Year on year, for the same start month. Only learners still enrolled after week 2 count, because
-- some intakes removed non-starters in bulk before that and others did not.
create or replace table intake_change as
with kept as (
    select course, intake, count(*) as after_week_2,
           count(*) filter (withdrew_day is null or withdrew_day > 83) / count(*) as still_there_week_12
    from learners where withdrew_day is null or withdrew_day > 13
    group by all
)
select course, intake, after_week_2, still_there_week_12, lag(intake) over w as compared_with,
       still_there_week_12 - lag(still_there_week_12) over w as change
from kept
window w as (partition by course, right(intake, 1) order by intake)
order by course, intake;

-- How often people leave within the horizon, by what they were doing at the time.
create or replace table warning_signs as
select sign, count(*) as learner_weeks, avg(leaves_soon::integer) as leave_rate
from (select leaves_soon, unnest([
        case when missed_latest = 1 then 'Missed the latest coursework' end,
        case when coursework_due > 0 and coursework_missed = 0 then 'Handed in everything so far' end,
        case when days_since_seen <= 3 then 'Seen in the last 3 days' end,
        case when days_since_seen between 8 and 27 then 'Quiet for 8 to 27 days' end,
        case when days_since_seen >= 28 then 'Quiet for 28 days or more' end,
        case when activity_rank < 0.1 then 'Bottom 10% of the class for activity' end]) as sign
      from features where week between 3 and 28)
where sign is not null group by all order by leave_rate desc;
