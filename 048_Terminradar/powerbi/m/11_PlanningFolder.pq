// ============================================================================
// Two queries on top of fnReadPlanningFile
// ============================================================================

// ---- PlanningFolder_Rows : every readable file, combined ------------------
let
    Source  = Folder.Files(PlanningFolder),
    Files   = Table.SelectRows(Source, each [Extension] = ".xlsx"
                  and Text.StartsWith([Name], "Projektplanung_")
                  and not Text.StartsWith([Name], "~$")),          // Excel lock files
    Read    = Table.AddColumn(Files, "Result", each try fnReadPlanningFile([Content], [Name])),
    Ok      = Table.SelectRows(Read, each not [Result][HasError]),
    Tables  = List.Transform(Ok[Result], each [Value]),
    Combined = if List.IsEmpty(Tables) then #table({}, {}) else Table.Combine(Tables)
in
    Combined

// ---- PlanningFolder_FileErrors : which file broke, and why ----------------
// Put this on a "Datenqualität" page: when a business unit renames a column,
// the report shows it instead of silently dropping the file.
let
    Source  = Folder.Files(PlanningFolder),
    Files   = Table.SelectRows(Source, each [Extension] = ".xlsx" and not Text.StartsWith([Name], "~$")),
    Read    = Table.AddColumn(Files, "Result", each try fnReadPlanningFile([Content], [Name])),
    Failed  = Table.SelectRows(Read, each [Result][HasError]),
    Details = Table.AddColumn(Failed, "Error", each [Result][Error]),
    Expand  = Table.ExpandRecordColumn(Details, "Error", {"Reason", "Message", "Detail"},
                                       {"error_code", "error_message", "error_detail"}),
    Result  = Table.SelectColumns(Expand, {"Name", "Date modified", "error_code", "error_message", "error_detail"})
in
    Result
