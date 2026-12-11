/* =============================================================================
   Terminradar · 20 · Compare ANY two plan versions
   -----------------------------------------------------------------------------
   Inline table-valued function: SQL Server expands it into the calling query
   like a parameterised view, so it is as fast as a view.

   Example – what changed between KW45 and KW49?
       SELECT * FROM planning.fn_compare_versions(1, 5)
        WHERE change_type <> 'UNCHANGED'
        ORDER BY ABS(end_shift_days) DESC;
============================================================================= */
CREATE OR ALTER FUNCTION planning.fn_compare_versions
(
    @from_version_id INT,
    @to_version_id   INT
)
RETURNS TABLE
AS
RETURN
    WITH f AS (
        SELECT project_id, milestone_code, planned_start, planned_end, progress_pct, status_text
        FROM planning.milestone_plan WHERE version_id = @from_version_id
    ),
    t AS (
        SELECT project_id, milestone_code, planned_start, planned_end, progress_pct, status_text
        FROM planning.milestone_plan WHERE version_id = @to_version_id
    )
    SELECT
        @from_version_id                         AS from_version_id,
        @to_version_id                           AS to_version_id,
        COALESCE(t.project_id, f.project_id)     AS project_id,
        COALESCE(t.milestone_code, f.milestone_code) AS milestone_code,
        CASE
            WHEN f.project_id IS NULL THEN 'ADDED'
            WHEN t.project_id IS NULL THEN 'REMOVED'
            WHEN f.planned_start <> t.planned_start
              OR f.planned_end   <> t.planned_end THEN 'RESCHEDULED'
            WHEN f.progress_pct <> t.progress_pct
              OR ISNULL(f.status_text, N'') <> ISNULL(t.status_text, N'') THEN 'PROGRESSED'
            ELSE 'UNCHANGED'
        END                                      AS change_type,
        f.planned_start                          AS from_start,
        t.planned_start                          AS to_start,
        f.planned_end                            AS from_end,
        t.planned_end                            AS to_end,
        DATEDIFF(DAY, f.planned_start, t.planned_start) AS start_shift_days,
        DATEDIFF(DAY, f.planned_end,   t.planned_end)   AS end_shift_days,
        f.progress_pct                           AS from_progress_pct,
        t.progress_pct                           AS to_progress_pct,
        f.status_text                            AS from_status,
        t.status_text                            AS to_status
    FROM f
    FULL OUTER JOIN t
      ON t.project_id = f.project_id
     AND t.milestone_code = f.milestone_code;
GO
