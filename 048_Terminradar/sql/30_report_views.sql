/* =============================================================================
   Terminradar · 30 · Report views (the Power BI contract)
   -----------------------------------------------------------------------------
   Power BI reads ONLY the report schema. Tables behind it can change without
   breaking the report, as long as these views keep their columns.
   Only RELEASED plan versions are visible to reporting.
============================================================================= */

/* ---------- dimensions ------------------------------------------------------ */
CREATE OR ALTER VIEW report.dim_version
AS
SELECT
    v.version_id,
    v.snapshot_date,
    v.iso_year,
    v.iso_week,
    CONCAT(v.iso_year, N'-KW', RIGHT(CONCAT(N'0', v.iso_week), 2))        AS version_label,
    CONVERT(INT, ROW_NUMBER() OVER (ORDER BY v.snapshot_date))              AS version_seq,
    LAG(v.version_id) OVER (ORDER BY v.snapshot_date)                       AS previous_version_id,
    v.is_baseline,
    CONVERT(BIT, CASE WHEN v.snapshot_date = MAX(v.snapshot_date) OVER () THEN 1 ELSE 0 END) AS is_latest,
    -- slicer column: "Aktueller Stand" always points to the newest week after each refresh,
    -- so the report never stays stuck on the week that was selected when it was published.
    CASE WHEN v.snapshot_date = MAX(v.snapshot_date) OVER () THEN N'Aktueller Stand'
         ELSE CONCAT(v.iso_year, N'-KW', RIGHT(CONCAT(N'0', v.iso_week), 2)) END  AS version_selector,
    v.rows_source,
    v.rows_accepted,
    v.rows_rejected,
    v.processed_at
FROM planning.plan_version AS v
WHERE v.release_status = 'RELEASED';
GO

CREATE OR ALTER VIEW report.dim_project
AS
SELECT
    p.project_id,
    p.project_name,
    CONCAT(p.project_id, N' · ', p.project_name) AS project_label,
    p.project_type,
    p.region,
    p.project_manager,
    p.budget_eur,
    p.priority_rank,
    p.predecessor_project_id,
    pre.project_name                            AS predecessor_name,
    p.is_active,
    p.valid_from                                AS master_changed_at
FROM ref.project AS p
LEFT JOIN ref.project AS pre ON pre.project_id = p.predecessor_project_id;
GO

CREATE OR ALTER VIEW report.dim_milestone
AS
SELECT milestone_code, milestone_name, sequence_no, is_commissioning
FROM ref.milestone;
GO

CREATE OR ALTER VIEW report.dim_date
AS
WITH bounds AS (
    SELECT DATEFROMPARTS(YEAR(MIN(planned_start)), 1, 1) AS d0,
           DATEFROMPARTS(YEAR(MAX(planned_end)), 12, 31) AS d1
    FROM planning.milestone_plan
),
n AS (   -- tally table, ~ 20 years of days
    SELECT TOP (7500) ROW_NUMBER() OVER (ORDER BY (SELECT NULL)) - 1 AS i
    FROM sys.all_objects AS a CROSS JOIN sys.all_objects AS b
)
SELECT
    d.[date],
    YEAR(d.[date])                                               AS [year],
    DATEPART(QUARTER, d.[date])                                  AS quarter_no,
    CONCAT(N'Q', DATEPART(QUARTER, d.[date]), N' ', YEAR(d.[date])) AS year_quarter,
    MONTH(d.[date])                                              AS month_no,
    CHOOSE(MONTH(d.[date]), N'Jan', N'Feb', N'Mär', N'Apr', N'Mai', N'Jun',
                            N'Jul', N'Aug', N'Sep', N'Okt', N'Nov', N'Dez') AS month_name,
    YEAR(d.[date]) * 100 + MONTH(d.[date])                       AS year_month_key,
    DATEPART(ISO_WEEK, d.[date])                                 AS iso_week
FROM bounds
CROSS JOIN n
CROSS APPLY (SELECT DATEADD(DAY, n.i, bounds.d0) AS [date]) AS d
WHERE d.[date] <= bounds.d1;
GO

/* ---------- facts ----------------------------------------------------------- */

/* One row per released version × project × milestone, with baseline, previous
   version and an EARLY WARNING (progress behind the time already elapsed). */
CREATE OR ALTER VIEW report.fact_milestone_plan
AS
WITH p AS (
    SELECT mp.version_id, v.snapshot_date, v.is_baseline, mp.project_id, mp.milestone_code,
           mp.planned_start, mp.planned_end, mp.progress_pct, mp.status_text, mp.owner, mp.comment,
           mp.source_sheet, mp.source_row_no
    FROM planning.milestone_plan AS mp
    JOIN planning.plan_version   AS v ON v.version_id = mp.version_id
    WHERE v.release_status = 'RELEASED'
),
baseline AS (   -- official baseline; for projects added later: the first version they appear in
    SELECT project_id, milestone_code, planned_start AS baseline_start, planned_end AS baseline_end
    FROM (SELECT p.*, ROW_NUMBER() OVER (PARTITION BY project_id, milestone_code
                                         ORDER BY is_baseline DESC, snapshot_date) AS rn
            FROM p) AS x
    WHERE rn = 1
),
calc AS (
    SELECT p.*,
           b.baseline_start, b.baseline_end,
           LAG(p.planned_end) OVER (PARTITION BY p.project_id, p.milestone_code ORDER BY p.snapshot_date) AS previous_end,
           DATEDIFF(DAY, p.planned_start, p.planned_end) + 1 AS duration_days,
           -- time-based target progress at the snapshot date, 0–100
           CONVERT(DECIMAL(5,2),
               CASE WHEN p.snapshot_date <= p.planned_start THEN 0
                    WHEN p.snapshot_date >= p.planned_end   THEN 100
                    ELSE 100.0 * DATEDIFF(DAY, p.planned_start, p.snapshot_date)
                               / NULLIF(DATEDIFF(DAY, p.planned_start, p.planned_end), 0)
               END) AS expected_progress_pct
    FROM p
    JOIN baseline AS b ON b.project_id = p.project_id AND b.milestone_code = p.milestone_code
)
SELECT
    c.version_id, c.project_id, c.milestone_code, c.planned_start, c.planned_end, c.duration_days,
    c.progress_pct, c.expected_progress_pct,
    CONVERT(DECIMAL(6,2), c.expected_progress_pct - c.progress_pct)        AS progress_gap_pct,
    c.status_text, c.owner, c.comment,
    c.baseline_start, c.baseline_end, c.previous_end,
    DATEDIFF(DAY, c.baseline_end, c.planned_end)                            AS slip_vs_baseline_days,
    DATEDIFF(DAY, c.previous_end, c.planned_end)                            AS slip_vs_previous_days,
    CONVERT(BIT, CASE WHEN c.planned_end < c.snapshot_date AND c.progress_pct < 100 THEN 1 ELSE 0 END) AS is_overdue,
    CONVERT(BIT, CASE WHEN c.progress_pct < 100
                       AND c.expected_progress_pct - c.progress_pct >= s.gap THEN 1 ELSE 0 END)     AS is_early_warning,
    c.source_sheet, c.source_row_no
FROM calc AS c
CROSS JOIN (SELECT TRY_CONVERT(DECIMAL(5,2), setting_value) AS gap
              FROM ref.setting WHERE setting_key = 'EARLY_WARNING_GAP_PCT') AS s;
GO

/* One row per released version × project: commissioning date (IBN), slip, RAG,
   and the project's position in the commissioning ORDER – baseline vs. now. */
CREATE OR ALTER VIEW report.fact_project_version
AS
WITH agg AS (
    SELECT
        f.version_id, f.project_id,
        MIN(f.planned_start)                                                     AS project_start,
        MAX(CASE WHEN m.is_commissioning = 1 THEN f.planned_start END)           AS commissioning_start,
        MAX(CASE WHEN m.is_commissioning = 1 THEN f.planned_end END)             AS commissioning_end,
        MAX(CASE WHEN m.is_commissioning = 1 THEN f.baseline_end END)            AS baseline_commissioning_end,
        MAX(CASE WHEN m.is_commissioning = 1 THEN f.previous_end END)            AS previous_commissioning_end,
        CONVERT(DECIMAL(5,2), SUM(f.progress_pct * f.duration_days) / NULLIF(SUM(f.duration_days), 0)) AS progress_weighted_pct,
        SUM(CONVERT(INT, f.is_overdue))                                          AS overdue_milestones,
        SUM(CONVERT(INT, f.is_early_warning))                                    AS early_warning_milestones,
        -- current phase = first milestone that is not finished yet
        (SELECT TOP (1) m2.milestone_name
           FROM report.fact_milestone_plan AS f2
           JOIN ref.milestone AS m2 ON m2.milestone_code = f2.milestone_code
          WHERE f2.version_id = f.version_id AND f2.project_id = f.project_id AND f2.progress_pct < 100
          ORDER BY m2.sequence_no)                                               AS current_phase
    FROM report.fact_milestone_plan AS f
    JOIN ref.milestone AS m ON m.milestone_code = f.milestone_code
    GROUP BY f.version_id, f.project_id
),
thresholds AS (
    SELECT MAX(CASE WHEN setting_key = 'SLIP_AMBER_DAYS' THEN TRY_CONVERT(INT, setting_value) END) AS amber,
           MAX(CASE WHEN setting_key = 'SLIP_RED_DAYS'   THEN TRY_CONVERT(INT, setting_value) END) AS red
    FROM ref.setting
),
slip AS (
    SELECT a.*,
           DATEDIFF(DAY, a.baseline_commissioning_end, a.commissioning_end) AS slip_vs_baseline_days,
           DATEDIFF(DAY, a.previous_commissioning_end, a.commissioning_end) AS slip_vs_previous_days
    FROM agg AS a
)
SELECT
    s.*,
    CASE WHEN s.slip_vs_baseline_days >= t.red   THEN N'rot'
         WHEN s.slip_vs_baseline_days >= t.amber THEN N'gelb'
         WHEN s.slip_vs_baseline_days IS NULL    THEN N'unbekannt'
         ELSE N'grün' END                                                         AS rag_status,
    CASE WHEN s.slip_vs_baseline_days >= t.red   THEN 3
         WHEN s.slip_vs_baseline_days >= t.amber THEN 2
         WHEN s.slip_vs_baseline_days IS NULL    THEN 0
         ELSE 1 END                                                               AS rag_sort,
    CONVERT(INT, ROW_NUMBER() OVER (PARTITION BY s.version_id
                                    ORDER BY s.commissioning_end, s.project_id))  AS commissioning_rank,
    CONVERT(INT, ROW_NUMBER() OVER (PARTITION BY s.version_id
                                    ORDER BY s.baseline_commissioning_end, s.project_id)) AS baseline_rank
FROM slip AS s
CROSS JOIN thresholds AS t;
GO

/* Dependency chains (predecessor -> successor) per version, walked with a
   RECURSIVE CTE. A late predecessor pushes its successor; the push cascades
   down the chain. impact_days = how much later a project really can commission. */
CREATE OR ALTER VIEW report.fact_sequence_impact
AS
WITH pv AS (
    SELECT f.version_id, f.project_id, p.predecessor_project_id,
           f.commissioning_start, f.commissioning_end
    FROM report.fact_project_version AS f
    JOIN ref.project AS p ON p.project_id = f.project_id
),
chain AS (
    -- anchor: chain roots = no predecessor, or predecessor not planned in this version
    SELECT pv.version_id, pv.project_id, pv.predecessor_project_id,
           pv.project_id                                AS root_project_id,
           0                                            AS chain_level,
           CONVERT(NVARCHAR(400), pv.project_id)        AS chain_path,
           pv.commissioning_start, pv.commissioning_end,
           CONVERT(DATE, NULL)                          AS predecessor_projected_end,
           pv.commissioning_end                         AS projected_end
    FROM pv
    WHERE pv.predecessor_project_id IS NULL
       OR NOT EXISTS (SELECT 1 FROM pv AS x
                      WHERE x.version_id = pv.version_id AND x.project_id = pv.predecessor_project_id)
    UNION ALL
    -- recursive step: successor can only commission after its predecessor is finished
    SELECT s.version_id, s.project_id, s.predecessor_project_id,
           c.root_project_id,
           c.chain_level + 1,
           CONVERT(NVARCHAR(400), CONCAT(c.chain_path, N' → ', s.project_id)),
           s.commissioning_start, s.commissioning_end,
           c.projected_end,
           CASE WHEN c.projected_end >= s.commissioning_start
                THEN DATEADD(DAY, DATEDIFF(DAY, s.commissioning_start, c.projected_end) + 1, s.commissioning_end)
                ELSE s.commissioning_end END
    FROM chain AS c
    JOIN pv AS s
      ON s.version_id = c.version_id
     AND s.predecessor_project_id = c.project_id
)
SELECT
    version_id, project_id, predecessor_project_id, root_project_id, chain_level, chain_path,
    commissioning_start, commissioning_end, predecessor_projected_end,
    projected_end                                             AS projected_commissioning_end,
    DATEDIFF(DAY, commissioning_end, projected_end)           AS impact_days,
    CONVERT(BIT, CASE WHEN predecessor_projected_end >= commissioning_start THEN 1 ELSE 0 END) AS has_conflict
FROM chain;
GO

/* Week-over-week change log: every released version vs. its previous one. */
CREATE OR ALTER VIEW report.fact_version_diff
AS
SELECT d.*
FROM report.dim_version AS v
CROSS APPLY planning.fn_compare_versions(v.previous_version_id, v.version_id) AS d
WHERE v.previous_version_id IS NOT NULL;
GO

/* ---------- data quality & operations -------------------------------------- */
CREATE OR ALTER VIEW report.fact_check_finding
AS
SELECT
    f.finding_id, f.file_id, sf.file_name, pv.version_id,
    f.check_code, k.check_name, k.severity, k.scope, k.description, k.action_hint,
    f.sheet_name, f.row_no, f.project_id, f.milestone, f.finding_text, f.found_at
FROM ops.check_finding     AS f
JOIN ops.check_catalog     AS k  ON k.check_code = f.check_code
JOIN landing.source_file   AS sf ON sf.file_id = f.file_id
LEFT JOIN planning.plan_version AS pv ON pv.file_id = f.file_id;
GO

CREATE OR ALTER VIEW report.import_log
AS
SELECT
    sf.file_id, sf.run_id, sf.file_name, sf.file_kind, sf.process_status,
    sf.landed_at, sf.processed_at, sf.message,
    pv.version_id, pv.release_status, pv.rows_source, pv.rows_accepted, pv.rows_rejected,
    (SELECT COUNT(*) FROM ops.check_finding AS f JOIN ops.check_catalog AS k ON k.check_code = f.check_code
      WHERE f.file_id = sf.file_id AND k.severity = 'REJECT') AS findings_reject,
    (SELECT COUNT(*) FROM ops.check_finding AS f JOIN ops.check_catalog AS k ON k.check_code = f.check_code
      WHERE f.file_id = sf.file_id AND k.severity = 'WARN')   AS findings_warn
FROM landing.source_file AS sf
LEFT JOIN planning.plan_version AS pv ON pv.file_id = sf.file_id;
GO
