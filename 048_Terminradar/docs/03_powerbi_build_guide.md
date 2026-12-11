# 03 · Power BI build guide

Build it once by hand: in the Fachgespräch you must be able to explain every step.
Time: about 2–3 hours. Save as **Power BI Project (`.pbip`)**: File → Save as → *.pbip*.
That stores the model as text (TMDL) and the report as JSON, so git shows real diffs.
(Enable it once under Options → Preview features → "Power BI Project (.pbip) save option".)

## 1. Parameters and queries (Power Query)

1. Home → Transform data → Manage Parameters → New: `SqlServer` (`localhost,1433`),
   `SqlDatabase` (`Terminradar`). Both Text, Required.
2. For each view in `powerbi/m/01_report_tables.pq`: New Source → Blank Query →
   Advanced Editor → paste → rename the query to the view name.
   Tables: `dim_version`, `compare_version`, `dim_project`, `dim_milestone`, `dim_date`,
   `fact_milestone_plan`, `fact_project_version`, `fact_sequence_impact`,
   `fact_version_diff`, `fact_check_finding`, `import_log`.
3. Check query folding: right-click the last step → *View Native Query* must be active.
4. Optional (direct Excel path): `PlanningFolder` parameter, then `fnReadPlanningFile`
   and the two queries from `11_PlanningFolder.pq`. Don't load the rows table (right-click →
   uncheck *Enable load*); load `PlanningFolder_FileErrors` for the data-quality page.

## 2. Model

1. Relationships as in `docs/02_architecture.md`, all **single direction, many-to-one**.
   Delete anything Power BI auto-detected for `compare_version`.
2. Mark `dim_date` as date table (Table tools → Mark as date table → `date`).
3. Sort `dim_version[version_label]` by `version_seq`; `dim_milestone[milestone_name]` by `sequence_no`;
   `dim_date[month_name]` by `month_no`.
4. Hide all ID/key columns in facts (`version_id`, `project_id`, `file_id`, ...).
5. Create an empty table `_Measures` (Enter data → OK) and add the measures from
   `powerbi/dax/measures.dax`, with the display folders noted there.
6. Format: dates `dd.MM.yyyy`, percentages `0 %`, budget `#,0 €`.

## 3. Report pages

**Slicers on every page (sync slicers):** `dim_version[version_selector]` (single select,
select "Aktueller Stand") and `compare_version[version_label]` (single select, optional).

| Page | Audience | Visuals |
|---|---|---|
| **1 Management-Übersicht** | Management | Title card `[Report Title]`; KPI cards `[Projects]`, `[Projects Red]`, `[On Schedule %]`, `[Budget at Risk (EUR)]`, `[Sequence Conflicts]`; table project × `[Commissioning Date]`, `[Baseline Commissioning Date]`, `[Shift vs Compare (days)]` with `[RAG Color]` as background; line chart *Avg slip per week* (x = `dim_version[version_label]`, **Edit interactions: slicer → none** so all weeks show); `[Data As Of]` footer |
| **2 Terminabweichungen** | Project control | Matrix rows `dim_project[project_label]` → `dim_milestone[milestone_name]`, values planned start/end, progress, `[Progress Gap (pp)]`; conditional icons on `is_early_warning`; table of overdue milestones; drill-through target "Projektdetail" by `project_id` |
| **3 Planungsstände vergleichen** | Project control | Slicer for compare version; table project, `[Commissioning Date (Compare)]`, `[Commissioning Date]`, `[Shift vs Compare (days)]` with `[Shift Color]`; cards `[Milestones Rescheduled]`, `[Milestones Added]`, `[Milestones Removed]`; table from `fact_version_diff` filtered to change_type ≠ UNCHANGED |
| **4 Projektreihenfolge** | Management + planning | Slope chart (line chart: x = "Baseline"/"Aktuell" via two measures, or table with `[Baseline Rank]`, `[Commissioning Rank]`, `[Rank Change]`); table `fact_sequence_impact[chain_path]`, `commissioning_start`, `predecessor_projected_end`, `[Max Cascade Impact (days)]`, filtered `has_conflict = True` |
| **5 Datenqualität & Betrieb** | Analyst / ops | Cards `[Findings Reject]`, `[Findings Warn]`, `[Rows Accepted %]`, `[Files Rejected]`; table `import_log`; table `fact_check_finding` with `check_name`, `row_no`, `finding_text`, `action_hint`; `PlanningFolder_FileErrors` if loaded |

Design: one accent colour, RAG colours only for status, titles as statements
("5 Projekte im Konflikt mit ihrem Vorgänger"), no 3D, no pie charts for > 4 slices.

## 4. Power BI Service

1. Publish to a workspace (e.g. `Terminradar [DEV]`).
2. **On-premises data gateway** (standard mode) on a machine that reaches SQL Server;
   add the data source (server + database, SQL or Windows auth) and map the semantic model to it.
3. Semantic model settings → **Parameters** (`SqlServer`, `SqlDatabase`) per environment.
4. **Scheduled refresh** Monday 07:30, *after* the import job (06:30, see runbook);
   failure notification to the owner + a team mailbox.
5. Publish an **App** for management; analysts get workspace Contributor, viewers only the app.
6. Optional: row-level security by `dim_project[region]`; endorsement "Certified" once
   the business unit signs off the KPI definitions.
