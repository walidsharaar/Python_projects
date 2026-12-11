// ============================================================================
// Power Query parameters  (Home > Manage Parameters > New Parameter)
// Create each as a parameter of type Text, "Required" ticked.
// Changing them in Power BI Service (Dataset settings > Parameters) switches
// the report between DEV / PROD databases without editing any query.
// ============================================================================

// SqlServer      -> e.g.  localhost,1433     (Docker)   or  .\SQLEXPRESS
"localhost,1433" meta [IsParameterQuery = true, Type = "Text", IsParameterQueryRequired = true]

// SqlDatabase    -> Terminradar
// "Terminradar" meta [IsParameterQuery = true, Type = "Text", IsParameterQueryRequired = true]

// PlanningFolder -> only needed for the direct-Excel path (10_fnReadPlanningFile)
// "C:\dev\048_terminradar\data\raw\planning" meta [IsParameterQuery = true, Type = "Text", IsParameterQueryRequired = true]
