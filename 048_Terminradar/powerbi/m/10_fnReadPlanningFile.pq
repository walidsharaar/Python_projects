// ============================================================================
// fnReadPlanningFile  –  the same robustness as the T-SQL path, in M
// ----------------------------------------------------------------------------
// When is this used?
//   * "Preview before archive": a business unit sends a new planning file and
//     you want to see within a minute whether it will load (and why not).
//   * Small teams without SQL Server: Power BI can read the folder directly.
// The production path stays SQL (history of plan versions, T-SQL comparison).
//
// Handles: title rows above the header, renamed columns (alias list), columns
// in any order, dates as real dates OR as text "dd.mm.yyyy", progress as
// 45 / "45%" / 0.45, extra sheets, extra columns.
// Errors are RAISED with a clear record, so the folder query can list them.
// ============================================================================
(content as binary, fileName as text) as table =>
let
    // --- alias list: keep in sync with ref.column_alias (entity PLANNING) ---
    Aliases = #table(type table [alias = text, target = text], {
        {"projekt-nr", "project_id"}, {"projektnummer", "project_id"}, {"projekt id", "project_id"},
        {"psp-element", "project_id"}, {"projektname", "project_name"}, {"bezeichnung", "project_name"},
        {"meilenstein", "milestone"}, {"phase", "milestone"}, {"vorgang", "milestone"},
        {"start geplant", "planned_start"}, {"plan-start", "planned_start"}, {"beginn geplant", "planned_start"},
        {"ende geplant", "planned_end"}, {"plan-ende", "planned_end"}, {"fertigstellung geplant", "planned_end"},
        {"fortschritt", "progress_pct"}, {"fortschritt in", "progress_pct"}, {"fertigstellungsgrad", "progress_pct"},
        {"status", "status"}, {"verantwortlich", "owner"}, {"owner", "owner"},
        {"kommentar", "comment"}, {"bemerkung", "comment"}
    }),
    Required = {"project_id", "milestone", "planned_start", "planned_end", "progress_pct"},

    // same rule as ref.fn_normalise_header: lower, drop % and ., collapse spaces
    Normalise = (value as any) as text =>
        let
            t = Text.Lower(Text.From(value ?? "")),
            cleaned = Text.Replace(Text.Replace(Text.Replace(t, "%", ""), ".", ""), "#(00A0)", " ")
        in
            Text.Combine(List.Select(Text.Split(Text.Trim(cleaned), " "), each _ <> ""), " "),

    // --- 1 · sheet -----------------------------------------------------------
    Workbook = Excel.Workbook(content, null, true),
    Sheets   = Table.SelectRows(Workbook, each [Kind] = "Sheet" and Text.StartsWith([Name], "Projektliste")),
    Sheet    = if Table.IsEmpty(Sheets)
               then error Error.Record("Terminradar.F01", "Kein Blatt 'Projektliste*' in " & fileName,
                                       Text.Combine(Workbook[Name], ", "))
               else Sheets{0}[Data],

    // --- 2 · header row: first of 15 rows with >= 4 known names --------------
    TopRows     = Table.ToRows(Table.FirstN(Sheet, 15)),
    Hits        = List.Transform(TopRows, (r) => List.Count(List.Intersect({List.Transform(r, Normalise), Aliases[alias]}))),
    HeaderIndex = List.PositionOf(List.Transform(Hits, each _ >= 4), true),
    Body        = if HeaderIndex < 0
                  then error Error.Record("Terminradar.F02", "Keine Kopfzeile gefunden in " & fileName)
                  else Table.Skip(Sheet, HeaderIndex),
    Promoted    = Table.PromoteHeaders(Body, [PromoteAllScalars = true]),

    // --- 3 · rename by alias, check required columns -------------------------
    RenamePairs = List.RemoveNulls(List.Transform(Table.ColumnNames(Promoted), (c) =>
                      let hit = Table.SelectRows(Aliases, each [alias] = Normalise(c))
                      in  if Table.IsEmpty(hit) then null else {c, hit{0}[target]})),
    Renamed     = Table.RenameColumns(Promoted, RenamePairs, MissingField.Ignore),
    Missing     = List.Difference(Required, Table.ColumnNames(Renamed)),
    Checked     = if List.IsEmpty(Missing) then Renamed
                  else error Error.Record("Terminradar.F03",
                         "Pflichtspalten fehlen in " & fileName & ": " & Text.Combine(Missing, ", ")),
    Known       = Table.SelectColumns(Checked,
                      List.Intersect({Table.ColumnNames(Checked), List.Distinct(Aliases[target])})),
    NonEmpty    = Table.SelectRows(Known, each [project_id] <> null or [milestone] <> null),

    // --- 4 · typing: tolerant, never fails a whole row -----------------------
    ToDate = (v as any) as nullable date =>
        if v = null then null
        else if v is date or v is datetime then Date.From(v)
        else try Date.FromText(Text.Trim(Text.From(v)), [Format = "dd.MM.yyyy", Culture = "de-DE"])
             otherwise try Date.FromText(Text.Trim(Text.From(v)), [Format = "yyyy-MM-dd"]) otherwise null,
    ToNumber = (v as any) as nullable number =>
        if v = null then null
        else if v is number then v
        else try Number.FromText(Text.Trim(Text.Replace(Text.From(v), "%", "")), "de-DE") otherwise null,
    ToText = (v as any) as nullable text => if v = null then null else Text.Trim(Text.From(v)),

    Typed = Table.TransformColumns(NonEmpty, {
        {"project_id", ToText, type nullable text}, {"project_name", ToText, type nullable text},
        {"milestone", ToText, type nullable text}, {"planned_start", ToDate, type nullable date},
        {"planned_end", ToDate, type nullable date}, {"progress_pct", ToNumber, type nullable number},
        {"status", ToText, type nullable text}, {"owner", ToText, type nullable text},
        {"comment", ToText, type nullable text}}, null, MissingField.Ignore),

    // progress delivered as fraction 0–1 for the whole file -> %
    MaxProgress = List.Max(Typed[progress_pct]),
    Scaled = if MaxProgress <> null and MaxProgress > 0 and MaxProgress <= 1
             then Table.TransformColumns(Typed, {{"progress_pct", each if _ = null then null else _ * 100, type nullable number}})
             else Typed,

    // --- 5 · lineage + row checks (same codes as ops.check_catalog) ----------
    WithRow  = Table.AddIndexColumn(Scaled, "excel_row_no", HeaderIndex + 2, 1, Int64.Type),
    WithFile = Table.AddColumn(WithRow, "source_file", each fileName, type text),
    WithIssue = Table.AddColumn(WithFile, "check_code", each
        if [project_id] = null then "C01"
        else if [planned_start] = null or [planned_end] = null then "C04"
        else if [planned_end] < [planned_start] then "C05"
        else if [progress_pct] = null or [progress_pct] < 0 or [progress_pct] > 100 then "C06"
        else null, type nullable text)
in
    WithIssue
