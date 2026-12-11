# 02 · Architecture

```mermaid
flowchart LR
    subgraph Business unit
        X[Weekly planning file<br/>Projektplanung_JJJJ_KWnn.xlsx]
        M[Project master<br/>projekte_stamm.csv]
    end
    subgraph Python - thin
        A[archiver<br/>every cell as JSON,<br/>no cleaning]
    end
    subgraph SQL Server - business logic
        L[(landing<br/>source_file, sheet_row)]
        R[(ref<br/>settings, aliases,<br/>milestones, project ⏱ temporal)]
        P[(planning<br/>plan_version,<br/>milestone_plan)]
        O[(ops<br/>runs, check catalogue,<br/>findings)]
        V[[report views<br/>the Power BI contract]]
    end
    subgraph Power BI
        D[Semantic model + DAX]
        S[Power BI Service<br/>scheduled refresh via gateway]
    end
    X --> A
    M --> A
    A --> L
    L -->|usp_process_pending| P
    L --> R
    R --> P
    P --> O
    P --> V
    O --> V
    V --> D --> S
```

## Layers

| Schema | Holds | Who writes |
|---|---|---|
| `landing` | Every row of every sheet of every file, as a JSON array of cell values. Files identified by SHA-256 hash. | Python archiver |
| `ref` | Settings, column aliases, target columns, milestones, project master (system-versioned temporal table + history) | Seed scripts, master-file procedure, ops (aliases/settings) |
| `planning` | One `plan_version` per calendar week (release status, baseline flag) and its `milestone_plan` rows | `planning.usp_process_planning_file` |
| `ops` | Import runs, check catalogue, check findings | Python + procedures |
| `report` | Read-only views; Power BI reads nothing else | — |

## Processing of one planning file (`planning.usp_process_planning_file`)

1. Derive the planning week from the file name (`_2026_KW48` → Monday 23.11.2026, ISO week, language-independent).
2. Find the sheet by pattern (`Projektliste%`).
3. Find the header row: first row in the first 15 with ≥ 4 known column names.
4. Map header positions to target columns via `ref.column_alias`, so column order does not matter.
5. Pivot JSON cells into named text columns, then type them (`ref.fn_parse_date`, `ref.fn_parse_decimal`).
6. Detect progress delivered as a fraction (0–1) for the whole file and rescale it.
7. Run row checks C01–C08 in one set-based pass, then C12 (sequence) and C09 (completeness vs. previous week).
8. Release gate: > `MAX_REJECT_PCT` rejected rows → version `BLOCKED` (invisible to reporting).
9. Write the version in one transaction. A re-delivered week replaces the old one (C13).

## Report views

| View | Grain | Key columns |
|---|---|---|
| `dim_version` | released week | `version_selector` ("Aktueller Stand"), `is_baseline`, `previous_version_id` |
| `dim_project`, `dim_milestone`, `dim_date` | — | predecessor, budget, region |
| `fact_milestone_plan` | week × project × milestone | slip vs baseline/previous, `expected_progress_pct`, `progress_gap_pct`, `is_overdue`, `is_early_warning` |
| `fact_project_version` | week × project | commissioning (IBN) date, slip, RAG, `commissioning_rank` vs `baseline_rank` |
| `fact_sequence_impact` | week × project in a dependency chain | `chain_path`, `projected_commissioning_end`, `impact_days`, `has_conflict` (recursive CTE) |
| `fact_version_diff` | week × project × milestone vs previous week | `change_type` ADDED / REMOVED / RESCHEDULED / PROGRESSED / UNCHANGED |
| `fact_check_finding`, `import_log` | finding / file | severity, action hint, rows accepted/rejected |

`planning.fn_compare_versions(@from, @to)` compares **any** two weeks (inline TVF).

## Power BI model

Star schema. Relationships (single direction, dimension → fact):

- `dim_version[version_id]` → `fact_milestone_plan`, `fact_project_version`, `fact_sequence_impact`, `fact_version_diff[to_version_id]`
- `dim_project[project_id]` → all four facts
- `dim_milestone[milestone_code]` → `fact_milestone_plan`, `fact_version_diff`
- `dim_date[date]` → `fact_milestone_plan[planned_end]`
- `import_log[file_id]` → `fact_check_finding[file_id]`
- `compare_version`: **no relationship** (disconnected slicer for "compare with any week")
