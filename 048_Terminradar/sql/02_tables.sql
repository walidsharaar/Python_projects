/* =============================================================================
   Terminradar · 02 · Tables
============================================================================= */

/* ---------- ops ------------------------------------------------------------ */
IF OBJECT_ID(N'ops.import_run', N'U') IS NULL
CREATE TABLE ops.import_run (
    run_id        INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_import_run PRIMARY KEY,
    started_at    DATETIME2(0)   NOT NULL CONSTRAINT DF_import_run_started DEFAULT SYSUTCDATETIME(),
    finished_at   DATETIME2(0)   NULL,
    status        VARCHAR(10)    NOT NULL
                  CONSTRAINT CK_import_run_status CHECK (status IN ('RUNNING', 'SUCCEEDED', 'FAILED')),
    files_new     INT            NULL,
    files_skipped INT            NULL,
    message       NVARCHAR(4000) NULL
);
GO

IF OBJECT_ID(N'ops.check_catalog', N'U') IS NULL
CREATE TABLE ops.check_catalog (
    check_code  VARCHAR(5)     NOT NULL CONSTRAINT PK_check_catalog PRIMARY KEY,
    check_name  NVARCHAR(100)  NOT NULL,
    severity    VARCHAR(6)     NOT NULL CONSTRAINT CK_check_catalog_sev CHECK (severity IN ('REJECT', 'WARN')),
    scope       VARCHAR(7)     NOT NULL CONSTRAINT CK_check_catalog_scope CHECK (scope IN ('FILE', 'ROW', 'VERSION')),
    description NVARCHAR(500)  NOT NULL,   -- German, shown as tooltip in Power BI
    action_hint NVARCHAR(500)  NOT NULL    -- what the business unit should do
);
GO

/* ---------- landing --------------------------------------------------------- */
IF OBJECT_ID(N'landing.source_file', N'U') IS NULL
CREATE TABLE landing.source_file (
    file_id          INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_source_file PRIMARY KEY,
    run_id           INT            NOT NULL CONSTRAINT FK_source_file_run REFERENCES ops.import_run (run_id),
    file_name        NVARCHAR(260)  NOT NULL,
    file_hash        CHAR(64)       NOT NULL,
    size_bytes       BIGINT         NOT NULL,
    file_modified_at DATETIME2(0)   NOT NULL,
    landed_at        DATETIME2(0)   NOT NULL CONSTRAINT DF_source_file_landed DEFAULT SYSUTCDATETIME(),
    file_kind        VARCHAR(10)    NULL
                     CONSTRAINT CK_source_file_kind CHECK (file_kind IN ('MASTER', 'PLANNING', 'UNKNOWN')),
    process_status   VARCHAR(10)    NOT NULL CONSTRAINT DF_source_file_status DEFAULT 'PENDING'
                     CONSTRAINT CK_source_file_status CHECK (process_status IN ('PENDING', 'PROCESSED', 'REJECTED', 'IGNORED')),
    processed_at     DATETIME2(0)   NULL,
    message          NVARCHAR(4000) NULL
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_source_file_hash')
    CREATE INDEX IX_source_file_hash ON landing.source_file (file_hash);
GO

IF OBJECT_ID(N'landing.sheet_row', N'U') IS NULL
CREATE TABLE landing.sheet_row (
    file_id    INT           NOT NULL CONSTRAINT FK_sheet_row_file REFERENCES landing.source_file (file_id),
    sheet_name NVARCHAR(128) NOT NULL,
    row_no     INT           NOT NULL,       -- same row number the user sees in Excel
    cells      NVARCHAR(MAX) NOT NULL CONSTRAINT CK_sheet_row_json CHECK (ISJSON(cells) = 1),
    CONSTRAINT PK_sheet_row PRIMARY KEY (file_id, sheet_name, row_no)
);
GO

/* ---------- ref -------------------------------------------------------------- */
IF OBJECT_ID(N'ref.setting', N'U') IS NULL
CREATE TABLE ref.setting (
    setting_key   VARCHAR(50)   NOT NULL CONSTRAINT PK_setting PRIMARY KEY,
    setting_value NVARCHAR(200) NOT NULL,
    description   NVARCHAR(400) NOT NULL
);
GO

IF OBJECT_ID(N'ref.target_column', N'U') IS NULL
CREATE TABLE ref.target_column (
    entity        VARCHAR(10) NOT NULL CONSTRAINT CK_target_column_entity CHECK (entity IN ('PLANNING', 'MASTER')),
    target_column VARCHAR(40) NOT NULL,
    is_required   BIT         NOT NULL,
    CONSTRAINT PK_target_column PRIMARY KEY (entity, target_column)
);
GO

/* Header normalisation: '  Fortschritt  % ' -> 'fortschritt', 'Projekt-Nr.' -> 'projekt-nr'.
   Used on BOTH sides (alias table and Excel header), so they always agree. */
CREATE OR ALTER FUNCTION ref.fn_normalise_header (@value NVARCHAR(400))
RETURNS NVARCHAR(400)
WITH SCHEMABINDING
AS
BEGIN
    RETURN LTRIM(RTRIM(
        REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(LOWER(@value),
            N'%', N''), N'.', N''), NCHAR(160), N' '), N'  ', N' '), N'  ', N' ')
    ));
END;
GO

IF OBJECT_ID(N'ref.column_alias', N'U') IS NULL
CREATE TABLE ref.column_alias (
    entity        VARCHAR(10)   NOT NULL,
    alias         NVARCHAR(100) NOT NULL,
    target_column VARCHAR(40)   NOT NULL,
    -- no computed/persisted key on purpose: it would lock ref.fn_normalise_header
    -- against CREATE OR ALTER and break idempotent re-deployment.
    CONSTRAINT PK_column_alias PRIMARY KEY (entity, alias),
    CONSTRAINT FK_column_alias_target FOREIGN KEY (entity, target_column)
        REFERENCES ref.target_column (entity, target_column)
);
GO

IF OBJECT_ID(N'ref.milestone', N'U') IS NULL
CREATE TABLE ref.milestone (
    milestone_code   VARCHAR(10)  NOT NULL CONSTRAINT PK_milestone PRIMARY KEY,
    milestone_name   NVARCHAR(50) NOT NULL CONSTRAINT UQ_milestone_name UNIQUE,
    sequence_no      TINYINT      NOT NULL CONSTRAINT UQ_milestone_seq UNIQUE,
    is_commissioning BIT          NOT NULL CONSTRAINT DF_milestone_ibn DEFAULT 0
);
GO

/* Project master as a SYSTEM-VERSIONED TEMPORAL TABLE: every change of priority,
   project manager or predecessor is kept automatically in ref.project_history.
   Question it answers: "Since when is P-2026-003 dependent on P-2026-002?" */
IF OBJECT_ID(N'ref.project', N'U') IS NULL
CREATE TABLE ref.project (
    project_id             VARCHAR(20)   NOT NULL CONSTRAINT PK_project PRIMARY KEY,
    project_name           NVARCHAR(200) NOT NULL,
    project_type           NVARCHAR(50)  NULL,
    region                 NVARCHAR(50)  NULL,
    project_manager        NVARCHAR(100) NULL,
    budget_eur             DECIMAL(18,2) NULL,
    priority_rank          INT           NULL,
    predecessor_project_id VARCHAR(20)   NULL,
    is_active              BIT           NOT NULL,
    source_file_id         INT           NULL,
    valid_from DATETIME2(0) GENERATED ALWAYS AS ROW START NOT NULL,
    valid_to   DATETIME2(0) GENERATED ALWAYS AS ROW END   NOT NULL,
    PERIOD FOR SYSTEM_TIME (valid_from, valid_to)
)
WITH (SYSTEM_VERSIONING = ON (HISTORY_TABLE = ref.project_history));
GO

/* ---------- planning ------------------------------------------------------- */
IF OBJECT_ID(N'planning.plan_version', N'U') IS NULL
CREATE TABLE planning.plan_version (
    version_id     INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_plan_version PRIMARY KEY,
    snapshot_date  DATE          NOT NULL CONSTRAINT UQ_plan_version_snapshot UNIQUE,
    iso_year       SMALLINT      NOT NULL,
    iso_week       TINYINT       NOT NULL,
    file_id        INT           NOT NULL CONSTRAINT FK_plan_version_file REFERENCES landing.source_file (file_id),
    release_status VARCHAR(10)   NOT NULL
                   CONSTRAINT CK_plan_version_release CHECK (release_status IN ('RELEASED', 'BLOCKED')),
    is_baseline    BIT           NOT NULL CONSTRAINT DF_plan_version_baseline DEFAULT 0,
    rows_source    INT           NOT NULL,
    rows_accepted  INT           NOT NULL,
    rows_rejected  INT           NOT NULL,
    processed_at   DATETIME2(0)  NOT NULL CONSTRAINT DF_plan_version_processed DEFAULT SYSUTCDATETIME()
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UX_plan_version_one_baseline')
    CREATE UNIQUE INDEX UX_plan_version_one_baseline ON planning.plan_version (is_baseline) WHERE is_baseline = 1;
GO

IF OBJECT_ID(N'planning.milestone_plan', N'U') IS NULL
CREATE TABLE planning.milestone_plan (
    version_id     INT            NOT NULL CONSTRAINT FK_milestone_plan_version REFERENCES planning.plan_version (version_id),
    project_id     VARCHAR(20)    NOT NULL CONSTRAINT FK_milestone_plan_project REFERENCES ref.project (project_id),
    milestone_code VARCHAR(10)    NOT NULL CONSTRAINT FK_milestone_plan_milestone REFERENCES ref.milestone (milestone_code),
    planned_start  DATE           NOT NULL,
    planned_end    DATE           NOT NULL,
    progress_pct   DECIMAL(5,2)   NOT NULL,
    status_text    NVARCHAR(50)   NULL,
    owner          NVARCHAR(100)  NULL,
    comment        NVARCHAR(1000) NULL,
    source_sheet   NVARCHAR(128)  NOT NULL,
    source_row_no  INT            NOT NULL,   -- traceability back to the Excel row
    CONSTRAINT PK_milestone_plan PRIMARY KEY (version_id, project_id, milestone_code),
    CONSTRAINT CK_milestone_plan_dates CHECK (planned_end >= planned_start),
    CONSTRAINT CK_milestone_plan_progress CHECK (progress_pct BETWEEN 0 AND 100)
);
GO

/* ---------- ops findings (after landing exists) ---------------------------- */
IF OBJECT_ID(N'ops.check_finding', N'U') IS NULL
CREATE TABLE ops.check_finding (
    finding_id   BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_check_finding PRIMARY KEY,
    file_id      INT            NOT NULL CONSTRAINT FK_check_finding_file REFERENCES landing.source_file (file_id),
    check_code   VARCHAR(5)     NOT NULL CONSTRAINT FK_check_finding_check REFERENCES ops.check_catalog (check_code),
    sheet_name   NVARCHAR(128)  NULL,
    row_no       INT            NULL,
    project_id   NVARCHAR(50)   NULL,
    milestone    NVARCHAR(100)  NULL,
    finding_text NVARCHAR(1000) NOT NULL,
    found_at     DATETIME2(0)   NOT NULL CONSTRAINT DF_check_finding_found DEFAULT SYSUTCDATETIME()
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_check_finding_file')
    CREATE INDEX IX_check_finding_file ON ops.check_finding (file_id, check_code);
GO
