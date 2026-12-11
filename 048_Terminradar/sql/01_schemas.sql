/* =============================================================================
   Terminradar · 01 · Schemas
   -----------------------------------------------------------------------------
   landing   raw cells of every delivered file, exactly as found (JSON per row)
   ref       reference data: settings, column aliases, milestones, project master
             (system-versioned temporal table)
   planning  released plan versions (one per calendar week) + milestone plans
   report    read-only views – the ONLY objects Power BI is allowed to read
   ops       import runs, check catalogue and check findings
   All scripts are idempotent: deploy them as often as you like.
============================================================================= */
IF SCHEMA_ID(N'landing')  IS NULL EXEC (N'CREATE SCHEMA landing AUTHORIZATION dbo;');
IF SCHEMA_ID(N'ref')      IS NULL EXEC (N'CREATE SCHEMA ref AUTHORIZATION dbo;');
IF SCHEMA_ID(N'planning') IS NULL EXEC (N'CREATE SCHEMA planning AUTHORIZATION dbo;');
IF SCHEMA_ID(N'report')   IS NULL EXEC (N'CREATE SCHEMA report AUTHORIZATION dbo;');
IF SCHEMA_ID(N'ops')      IS NULL EXEC (N'CREATE SCHEMA ops AUTHORIZATION dbo;');
GO
