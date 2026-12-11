/* =============================================================================
   Terminradar · demo queries for the Fachgespräch
   Not deployed (sub-folder). Open in VS Code (mssql extension) and run block by block.
============================================================================= */

-- 1 · Which weeks are loaded, and how clean were they?
SELECT file_name, process_status, release_status, rows_source, rows_accepted, rows_rejected,
       findings_reject, findings_warn, message
FROM report.import_log ORDER BY file_id;

-- 2 · Why was a row rejected? (business unit gets row number + action hint)
SELECT file_name, check_code, check_name, severity, row_no, project_id, finding_text, action_hint
FROM report.fact_check_finding
WHERE file_name LIKE '%KW48%'
ORDER BY severity, row_no;

-- 3 · Compare ANY two plan versions: baseline (KW45) vs. latest
DECLARE @base INT = (SELECT version_id FROM report.dim_version WHERE is_baseline = 1);
DECLARE @last INT = (SELECT version_id FROM report.dim_version WHERE is_latest = 1);
SELECT d.project_id, p.project_name, m.milestone_name, d.change_type,
       d.from_end, d.to_end, d.end_shift_days
FROM planning.fn_compare_versions(@base, @last) AS d
JOIN ref.project   AS p ON p.project_id = d.project_id
JOIN ref.milestone AS m ON m.milestone_code = d.milestone_code
WHERE d.change_type <> 'UNCHANGED'
ORDER BY d.end_shift_days DESC;

-- 4 · Commissioning slip and traffic light, latest week
SELECT f.project_id, p.project_name, f.current_phase, f.baseline_commissioning_end,
       f.commissioning_end, f.slip_vs_baseline_days, f.slip_vs_previous_days, f.rag_status,
       f.baseline_rank, f.commissioning_rank, f.baseline_rank - f.commissioning_rank AS rank_change
FROM report.fact_project_version AS f
JOIN report.dim_version AS v ON v.version_id = f.version_id AND v.is_latest = 1
JOIN ref.project AS p ON p.project_id = f.project_id
ORDER BY f.slip_vs_baseline_days DESC;

-- 5 · Impact on the project ORDER: dependency chains (recursive CTE in the view)
SELECT s.chain_path, s.commissioning_start, s.predecessor_projected_end,
       s.projected_commissioning_end, s.impact_days, s.has_conflict
FROM report.fact_sequence_impact AS s
JOIN report.dim_version AS v ON v.version_id = s.version_id AND v.is_latest = 1
WHERE s.chain_level > 0
ORDER BY s.impact_days DESC;

-- 6 · Early warning: progress behind the elapsed time, before any date has moved
SELECT f.project_id, m.milestone_name, f.planned_start, f.planned_end,
       f.expected_progress_pct, f.progress_pct, f.progress_gap_pct
FROM report.fact_milestone_plan AS f
JOIN report.dim_version AS v ON v.version_id = f.version_id AND v.is_latest = 1
JOIN ref.milestone AS m ON m.milestone_code = f.milestone_code
WHERE f.is_early_warning = 1
ORDER BY f.progress_gap_pct DESC;

-- 7 · Slip trend per week (what the management line chart shows)
SELECT v.version_label, AVG(CAST(f.slip_vs_baseline_days AS DECIMAL(9,1))) AS avg_slip_days,
       SUM(CASE WHEN f.rag_status = N'rot' THEN 1 ELSE 0 END) AS projects_red
FROM report.fact_project_version AS f
JOIN report.dim_version AS v ON v.version_id = f.version_id
GROUP BY v.version_label, v.version_seq
ORDER BY v.version_seq;

-- 8 · Audit: history of the project master (temporal table)
SELECT project_id, priority_rank, project_manager, predecessor_project_id, is_active, valid_from, valid_to
FROM ref.project FOR SYSTEM_TIME ALL
WHERE project_id = 'P-2026-003'
ORDER BY valid_from;
