# 04 · Runbook (operations & handover)

For whoever runs Terminradar after handover. No Python knowledge needed for daily work.

## Weekly schedule

| When (Monday) | What | How |
|---|---|---|
| until 06:00 | Business unit saves `Projektplanung_JJJJ_KWnn.xlsx` to the inbox folder | — |
| 06:30 | Import job | Windows Task Scheduler: `powershell -File C:\terminradar\run.ps1 import` |
| 07:30 | Power BI scheduled refresh | Power BI Service, via gateway |
| 08:00 | Check page 5 "Datenqualität" | Analyst |

Task Scheduler: run whether the user is logged on or not; "stop if runs longer than 30 min";
the job exits with code 1 on failure, so the task shows "Last Run Result: 0x1".

## Daily checks (2 minutes)

```sql
SELECT TOP (10) * FROM report.import_log ORDER BY file_id DESC;
SELECT check_code, check_name, COUNT(*) FROM report.fact_check_finding
 WHERE file_id = (SELECT MAX(file_id) FROM landing.source_file)
 GROUP BY check_code, check_name;
```

## Typical incidents

| Symptom | Cause | Fix |
|---|---|---|
| File `REJECTED`, F03 "Pflichtspalten nicht gefunden: planned_end" | Business unit renamed a column | `INSERT INTO ref.column_alias (entity, alias, target_column) VALUES ('PLANNING', N'<new name>', 'planned_end');` then `python -m terminradar reprocess`. No code change. |
| F01 "Kein Blatt wie Projektliste%" | Sheet renamed | Ask the business unit, or change `PLANNING_SHEET_PATTERN` in `ref.setting`, then reprocess |
| F02 header not found | Header moved below row 15 or many columns renamed | Raise `HEADER_SEARCH_ROWS` or add aliases, then reprocess |
| F04 week unknown | File name without `_JJJJ_KWnn` | Rename the file, run import again |
| Version `BLOCKED` | > 10 % of rows rejected | Send the C-findings (row numbers + action hints) to the business unit; after the corrected file arrives, run import again (replaces the week, C13) |
| Report still shows last week | Refresh ran before the import, or gateway offline | Check Task Scheduler result and refresh history; refresh manually |
| `import` exit code 1 | Technical error (DB down, driver) | `ops.import_run.message` contains the exception; fix and rerun (idempotent) |
| A corrected file for an old week | Normal | Just drop it in the inbox; the same week is replaced, history of other weeks unchanged |

## Change baseline

```sql
EXEC planning.usp_set_baseline @snapshot_date = '2026-11-02';  -- Monday of the week
```

## Change thresholds

```sql
UPDATE ref.setting SET setting_value = N'10' WHERE setting_key = 'SLIP_RED_DAYS';
```
Effective at the next Power BI refresh (views read settings live).

## Audit questions

```sql
-- since when does P-2026-003 depend on P-2026-002? (temporal table)
SELECT project_id, predecessor_project_id, valid_from, valid_to
FROM ref.project FOR SYSTEM_TIME ALL WHERE project_id = 'P-2026-003' ORDER BY valid_from;

-- which Excel row produced this number?
SELECT source_sheet, source_row_no FROM planning.milestone_plan
WHERE project_id = 'P-2026-002' AND milestone_code = 'IBN';
```

## Deploying changes

All SQL scripts are idempotent: `python -m terminradar deploy-db` (or `.\run.ps1 deploy`)
can be run any number of times. Settings and aliases changed by ops are **never**
overwritten (seed inserts missing keys only).
