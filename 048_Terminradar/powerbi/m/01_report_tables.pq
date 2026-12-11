// ============================================================================
// One query per report view. Create a Blank Query per table, open the
// Advanced Editor and paste the block; rename the query to the name in the
// header. All queries FOLD to SQL (right-click a step > "View Native Query").
//
// Rule of the project: Power BI reads ONLY the report schema.
// ============================================================================

// ---- dim_version ----------------------------------------------------------
let
    Source = Sql.Database(SqlServer, SqlDatabase),
    Data   = Source{[Schema = "report", Item = "dim_version"]}[Data],
    Typed  = Table.TransformColumnTypes(Data, {
        {"version_id", Int64.Type}, {"snapshot_date", type date}, {"version_label", type text},
        {"version_selector", type text}, {"version_seq", Int64.Type}, {"is_baseline", type logical},
        {"is_latest", type logical}})
in
    Typed

// ---- compare_version  (SAME view, loaded a second time, NO relationship) ---
// Disconnected table: drives the "compare with ..." slicer.
let
    Source = Sql.Database(SqlServer, SqlDatabase),
    Data   = Source{[Schema = "report", Item = "dim_version"]}[Data],
    Keep   = Table.SelectColumns(Data, {"version_id", "version_label", "version_seq", "is_baseline"}),
    Typed  = Table.TransformColumnTypes(Keep, {{"version_id", Int64.Type}, {"version_seq", Int64.Type}})
in
    Typed

// ---- dim_project / dim_milestone / dim_date --------------------------------
let
    Source = Sql.Database(SqlServer, SqlDatabase),
    Data   = Source{[Schema = "report", Item = "dim_project"]}[Data]
in
    Data

let
    Source = Sql.Database(SqlServer, SqlDatabase),
    Data   = Source{[Schema = "report", Item = "dim_milestone"]}[Data]
in
    Data

let
    Source = Sql.Database(SqlServer, SqlDatabase),
    Data   = Source{[Schema = "report", Item = "dim_date"]}[Data],
    Typed  = Table.TransformColumnTypes(Data, {{"date", type date}})
in
    Typed

// ---- facts ----------------------------------------------------------------
// fact_milestone_plan, fact_project_version, fact_sequence_impact,
// fact_version_diff, fact_check_finding, import_log: same pattern, e.g.
let
    Source = Sql.Database(SqlServer, SqlDatabase),
    Data   = Source{[Schema = "report", Item = "fact_project_version"]}[Data],
    Typed  = Table.TransformColumnTypes(Data, {
        {"commissioning_start", type date}, {"commissioning_end", type date},
        {"baseline_commissioning_end", type date}, {"previous_commissioning_end", type date},
        {"progress_weighted_pct", type number}})
in
    Typed
