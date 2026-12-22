-- One row per learner per week, using only what was known on the last day of that week.
-- Values starting with $ come from config.yml. $horizon is how many days ahead a withdrawal counts, $first_week and $last_week are the weeks we decide in.

create or replace table weeks as
select course, intake, length_days, unnest(range(1, cast(length_days / 7 as integer) + 1)) as week
from courses;

-- Learners who are on the course at the end of each week. People who left before day 0 never started.
create or replace table roster as
select l.course, l.intake, l.learner_id, w.week, w.week * 7 - 1 as as_of_day,
       l.registered_day, l.withdrew_day, l.previous_attempts, l.credits,
       l.withdrew_day is not null and l.withdrew_day <= w.week * 7 - 1 + $horizon as leaves_soon
from learners l
join weeks w using (course, intake)
where l.registered_day <= w.week * 7 - 1
  and (l.withdrew_day is null or l.withdrew_day > w.week * 7 - 1);

create or replace table activity as
select r.course, r.intake, r.learner_id, r.week, coalesce(a.clicks, 0) as clicks,
       coalesce(a.active_days, 0) as active_days, a.last_day
from roster r
left join weekly_activity a using (course, intake, learner_id, week);

create or replace table activity_windows as
select *,
       sum(clicks) over recent as clicks_2w,
       sum(active_days) over recent as days_2w,
       coalesce(avg(clicks) over before, clicks) as clicks_before,
       max(last_day) over so_far as last_seen
from activity
window recent as (partition by course, intake, learner_id order by week rows between 1 preceding and current row),
       before as (partition by course, intake, learner_id order by week rows between 5 preceding and 2 preceding),
       so_far as (partition by course, intake, learner_id order by week rows unbounded preceding);

-- Some pieces are marked 1 for "handed in", not out of 100. Their scores say nothing about how a learner is doing.
create or replace table completion_marked as
select assessment_id, count(*) as submissions, avg((score <= 1)::integer) as share_0_or_1
from submissions group by all having share_0_or_1 > $completion_share;

-- A due day only means something if learners treat it as one. For some quizzes almost nobody hands in by the
-- listed day but most do later, so "missed" would be true for the whole class. Those pieces are left out.
-- This uses only what was known on the due day itself.
create or replace table real_deadlines as
select a.course, a.intake, a.assessment_id, a.due_day, count(s.learner_id) / count(*) as on_time_share
from assessments a
join learners l on l.course = a.course and l.intake = a.intake and l.registered_day <= a.due_day
               and (l.withdrew_day is null or l.withdrew_day > a.due_day)
left join submissions s on s.assessment_id = a.assessment_id and s.learner_id = l.learner_id
                       and s.submitted_day <= a.due_day
where a.kind <> 'Exam'
group by all having on_time_share >= $real_deadline_share;

-- Coursework only. Final exams are left out because they come after the decision weeks.
create or replace table coursework as
select r.course, r.intake, r.learner_id, r.week,
       count(*) as due,
       count(*) filter (s.learner_id is null) as missed,
       max_by(s.learner_id is null, a.due_day * 100000 + a.assessment_id % 100000) as missed_latest,
       avg(s.score) filter (m.assessment_id is null) as mean_score,
       count(*) filter (s.submitted_day > a.due_day and not s.is_banked) as late
from roster r
join real_deadlines a on a.course = r.course and a.intake = r.intake and a.due_day <= r.as_of_day
                     and a.due_day >= r.registered_day
left join submissions s on s.assessment_id = a.assessment_id and s.learner_id = r.learner_id
                       and s.submitted_day <= r.as_of_day
left join completion_marked m on m.assessment_id = a.assessment_id
group by all;

create or replace table features as
select r.course, r.intake, r.learner_id, r.week, r.as_of_day, r.leaves_soon, r.withdrew_day,
       least(28, r.as_of_day - coalesce(a.last_seen, -100)) as days_since_seen,
       a.days_2w as active_days_2w,
       percent_rank() over (partition by r.course, r.intake, r.week order by a.clicks_2w) as activity_rank,
       least(1.0, a.clicks_2w / 2.0 / greatest(1, a.clicks_before)) as pace_vs_before,
       coalesce(c.missed, 0) / greatest(1, coalesce(c.due, 0)) as missed_share,
       coalesce(c.missed_latest, false)::integer as missed_latest,
       coalesce(c.late, 0) / greatest(1, coalesce(c.due, 0)) as late_share,
       greatest(0, 60 - coalesce(c.mean_score, 60)) as score_below_60,
       least(3, r.previous_attempts) as previous_attempts,
       least(240, r.credits) as credits,
       coalesce(c.due, 0) as coursework_due, coalesce(c.missed, 0) as coursework_missed,
       a.clicks_2w, a.clicks, c.mean_score
from roster r
join activity_windows a using (course, intake, learner_id, week)
left join coursework c using (course, intake, learner_id, week);
