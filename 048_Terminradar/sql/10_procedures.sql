/* =============================================================================
   Terminradar · 10 · Processing procedures
   -----------------------------------------------------------------------------
   ops.usp_reject_file              helper: file-level rejection
   ref.usp_process_master_file      CSV project master -> ref.project (temporal)
   planning.usp_process_planning_file  weekly Excel -> released plan version
   planning.usp_set_baseline        freeze an explicit baseline version
   ops.usp_process_pending          orchestrator, called after every import
============================================================================= */

CREATE OR ALTER PROCEDURE ops.usp_reject_file
    @file_id    INT,
    @check_code VARCHAR(5),
    @text       NVARCHAR(1000),
    @sheet_name NVARCHAR(128) = NULL
AS
BEGIN
    SET NOCOUNT ON;
    INSERT INTO ops.check_finding (file_id, check_code, sheet_name, finding_text)
    VALUES (@file_id, @check_code, @sheet_name, @text);

    UPDATE landing.source_file
       SET process_status = 'REJECTED', processed_at = SYSUTCDATETIME(), message = @text
     WHERE file_id = @file_id;
END;
GO

/* ============================================================================
   PROJECT MASTER
============================================================================ */
CREATE OR ALTER PROCEDURE ref.usp_process_master_file
    @file_id INT
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    DELETE FROM ops.check_finding WHERE file_id = @file_id;   -- re-processing is idempotent

    DECLARE @sheet NVARCHAR(128) =
        (SELECT TOP (1) sheet_name FROM landing.sheet_row WHERE file_id = @file_id ORDER BY sheet_name);
    DECLARE @header_row INT =
        (SELECT MIN(row_no) FROM landing.sheet_row WHERE file_id = @file_id AND sheet_name = @sheet);

    /* 1 · column positions -> target columns */
    DROP TABLE IF EXISTS #map;
    SELECT a.target_column, MIN(CONVERT(INT, h.[key])) AS col_pos
    INTO #map
    FROM landing.sheet_row AS r
    CROSS APPLY OPENJSON(r.cells) AS h
    JOIN ref.column_alias AS a
      ON a.entity = 'MASTER'
     AND ref.fn_normalise_header(a.alias) = ref.fn_normalise_header(h.[value])
    WHERE r.file_id = @file_id AND r.sheet_name = @sheet AND r.row_no = @header_row
    GROUP BY a.target_column;

    DECLARE @missing NVARCHAR(400) =
        (SELECT STRING_AGG(CONVERT(NVARCHAR(400), t.target_column), N', ')
           FROM ref.target_column AS t
          WHERE t.entity = 'MASTER' AND t.is_required = 1
            AND NOT EXISTS (SELECT 1 FROM #map AS m WHERE m.target_column = t.target_column));
    IF @missing IS NOT NULL
    BEGIN
        DECLARE @msg_missing NVARCHAR(1000) = CONCAT(N'Pflichtspalten fehlen: ', @missing);
        EXEC ops.usp_reject_file @file_id, 'F03', @msg_missing, @sheet;
        RETURN;
    END;

    /* 2 · un-pivot the JSON cells and pivot them back into named columns */
    DROP TABLE IF EXISTS #raw;
    SELECT r.row_no,
           MAX(CASE WHEN m.target_column = 'project_id'             THEN LEFT(NULLIF(LTRIM(RTRIM(c.[value])), N''), 20) END)  AS project_id,
           MAX(CASE WHEN m.target_column = 'project_name'           THEN LEFT(NULLIF(LTRIM(RTRIM(c.[value])), N''), 200) END) AS project_name,
           MAX(CASE WHEN m.target_column = 'project_type'           THEN LEFT(NULLIF(LTRIM(RTRIM(c.[value])), N''), 50) END)  AS project_type,
           MAX(CASE WHEN m.target_column = 'region'                 THEN LEFT(NULLIF(LTRIM(RTRIM(c.[value])), N''), 50) END)  AS region,
           MAX(CASE WHEN m.target_column = 'project_manager'        THEN LEFT(NULLIF(LTRIM(RTRIM(c.[value])), N''), 100) END) AS project_manager,
           MAX(CASE WHEN m.target_column = 'budget_eur'             THEN LEFT(c.[value], 100) END)                 AS budget_raw,
           MAX(CASE WHEN m.target_column = 'priority_rank'          THEN LEFT(c.[value], 100) END)                 AS priority_raw,
           MAX(CASE WHEN m.target_column = 'predecessor_project_id' THEN LEFT(NULLIF(LTRIM(RTRIM(c.[value])), N''), 20) END)  AS predecessor_project_id,
           MAX(CASE WHEN m.target_column = 'is_active'              THEN LEFT(LOWER(LTRIM(RTRIM(c.[value]))), 20) END) AS active_raw
    INTO #raw
    FROM landing.sheet_row AS r
    CROSS APPLY OPENJSON(r.cells) AS c
    JOIN #map AS m ON m.col_pos = CONVERT(INT, c.[key])
    WHERE r.file_id = @file_id AND r.sheet_name = @sheet AND r.row_no > @header_row
    GROUP BY r.row_no;

    /* 3 · checks */
    INSERT INTO ops.check_finding (file_id, check_code, sheet_name, row_no, project_id, finding_text)
    SELECT @file_id, 'M02', @sheet, row_no, NULL, CONCAT(N'Zeile ', row_no, N': Projekt-Nr fehlt')
    FROM #raw WHERE project_id IS NULL;

    DROP TABLE IF EXISTS #src;
    SELECT CONVERT(VARCHAR(20), project_id)                     AS project_id,
           COALESCE(project_name, project_id)                   AS project_name,
           project_type, region, project_manager,
           CONVERT(DECIMAL(18,2), ref.fn_parse_decimal(budget_raw)) AS budget_eur,
           CONVERT(INT, ref.fn_parse_decimal(priority_raw))     AS priority_rank,
           CONVERT(VARCHAR(20), predecessor_project_id)         AS predecessor_project_id,
           CONVERT(BIT, CASE WHEN active_raw IN (N'nein', N'n', N'no', N'0', N'false', N'inaktiv') THEN 0 ELSE 1 END) AS is_active,
           row_no,
           ROW_NUMBER() OVER (PARTITION BY project_id ORDER BY row_no) AS dup_rank
    INTO #src
    FROM #raw
    WHERE project_id IS NOT NULL;

    INSERT INTO ops.check_finding (file_id, check_code, sheet_name, row_no, project_id, finding_text)
    SELECT @file_id, 'M01', @sheet, row_no, project_id, CONCAT(N'Projekt ', project_id, N' mehrfach im Stamm')
    FROM #src WHERE dup_rank > 1
    UNION ALL
    SELECT @file_id, 'M03', @sheet, s.row_no, s.project_id,
           CONCAT(N'Vorgänger ', s.predecessor_project_id, N' existiert nicht')
    FROM #src AS s
    WHERE s.dup_rank = 1 AND s.predecessor_project_id IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM #src AS p WHERE p.project_id = s.predecessor_project_id);

    DELETE FROM #src WHERE dup_rank > 1;

    /* 4 · upsert. EXISTS(SELECT ... EXCEPT SELECT ...) = NULL-safe change detection,
           so the temporal history only gets a row when something really changed.  */
    BEGIN TRANSACTION;

    MERGE ref.project AS t
    USING #src AS s
       ON t.project_id = s.project_id
    WHEN MATCHED AND EXISTS (
            SELECT s.project_name, s.project_type, s.region, s.project_manager, s.budget_eur,
                   s.priority_rank, s.predecessor_project_id, s.is_active
            EXCEPT
            SELECT t.project_name, t.project_type, t.region, t.project_manager, t.budget_eur,
                   t.priority_rank, t.predecessor_project_id, t.is_active)
        THEN UPDATE SET project_name = s.project_name, project_type = s.project_type, region = s.region,
                        project_manager = s.project_manager, budget_eur = s.budget_eur,
                        priority_rank = s.priority_rank, predecessor_project_id = s.predecessor_project_id,
                        is_active = s.is_active, source_file_id = @file_id
    WHEN NOT MATCHED BY TARGET
        THEN INSERT (project_id, project_name, project_type, region, project_manager, budget_eur,
                     priority_rank, predecessor_project_id, is_active, source_file_id)
             VALUES (s.project_id, s.project_name, s.project_type, s.region, s.project_manager, s.budget_eur,
                     s.priority_rank, s.predecessor_project_id, s.is_active, @file_id)
    -- a project that disappears from the master is deactivated, never deleted:
    -- its history in old plan versions must stay reportable.
    WHEN NOT MATCHED BY SOURCE AND t.is_active = 1
        THEN UPDATE SET is_active = 0, source_file_id = @file_id;

    UPDATE landing.source_file
       SET process_status = 'PROCESSED', processed_at = SYSUTCDATETIME(),
           message = CONCAT((SELECT COUNT(*) FROM #src), N' Projekte im Stamm')
     WHERE file_id = @file_id;

    COMMIT TRANSACTION;
END;
GO

/* ============================================================================
   WEEKLY PLANNING FILE
============================================================================ */
CREATE OR ALTER PROCEDURE planning.usp_process_planning_file
    @file_id INT
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    DELETE FROM ops.check_finding WHERE file_id = @file_id;

    DECLARE @file_name      NVARCHAR(260) = (SELECT file_name FROM landing.source_file WHERE file_id = @file_id);
    DECLARE @sheet_pattern  NVARCHAR(200) = (SELECT setting_value FROM ref.setting WHERE setting_key = 'PLANNING_SHEET_PATTERN');
    DECLARE @search_rows    INT           = (SELECT TRY_CONVERT(INT, setting_value) FROM ref.setting WHERE setting_key = 'HEADER_SEARCH_ROWS');
    DECLARE @min_matches    INT           = (SELECT TRY_CONVERT(INT, setting_value) FROM ref.setting WHERE setting_key = 'HEADER_MIN_MATCHES');
    DECLARE @max_reject_pct DECIMAL(5,2)  = (SELECT TRY_CONVERT(DECIMAL(5,2), setting_value) FROM ref.setting WHERE setting_key = 'MAX_REJECT_PCT');
    DECLARE @msg NVARCHAR(1000);

    /* 1 · planning snapshot from the file name: ..._2026_KW48.xlsx -> Monday 23.11.2026 */
    DECLARE @pos INT = PATINDEX(N'%[_][12][0-9][0-9][0-9][_]KW[0-9]%', @file_name);
    DECLARE @iso_year INT, @iso_week INT, @snapshot DATE;
    IF @pos > 0
    BEGIN
        DECLARE @wk NVARCHAR(2) = SUBSTRING(@file_name, @pos + 8, 2);
        SET @iso_year = TRY_CONVERT(INT, SUBSTRING(@file_name, @pos + 1, 4));
        SET @iso_week = COALESCE(TRY_CONVERT(INT, @wk), TRY_CONVERT(INT, LEFT(@wk, 1)));
        SET @snapshot = ref.fn_iso_week_monday(@iso_year, @iso_week);
    END;
    IF @snapshot IS NULL
    BEGIN
        SET @msg = CONCAT(N'Kein Jahr/KW im Dateinamen "', @file_name, N'"');
        EXEC ops.usp_reject_file @file_id, 'F04', @msg;
        RETURN;
    END;

    /* 2 · sheet: first sheet matching the pattern ("Projektliste", "Projektliste KW49", ...) */
    DECLARE @sheet NVARCHAR(128) =
        (SELECT TOP (1) sheet_name FROM landing.sheet_row
          WHERE file_id = @file_id AND sheet_name LIKE @sheet_pattern
          GROUP BY sheet_name ORDER BY sheet_name);
    IF @sheet IS NULL
    BEGIN
        SET @msg = CONCAT(N'Kein Blatt wie "', @sheet_pattern, N'". Vorhanden: ',
                          (SELECT STRING_AGG(sheet_name, N', ')
                             FROM (SELECT DISTINCT sheet_name FROM landing.sheet_row WHERE file_id = @file_id) AS d));
        EXEC ops.usp_reject_file @file_id, 'F01', @msg;
        RETURN;
    END;

    /* 3 · header row: first row (within the search window) with enough known column names.
           Title rows, export notes and blank rows above the table are skipped automatically. */
    DECLARE @header_row INT;
    SELECT TOP (1) @header_row = r.row_no
    FROM landing.sheet_row AS r
    CROSS APPLY (
        SELECT COUNT(DISTINCT c.[key]) AS hits
        FROM OPENJSON(r.cells) AS c
        JOIN ref.column_alias AS a
          ON a.entity = 'PLANNING'
         AND ref.fn_normalise_header(a.alias) = ref.fn_normalise_header(c.[value])
    ) AS h
    WHERE r.file_id = @file_id AND r.sheet_name = @sheet
      AND r.row_no <= @search_rows AND h.hits >= @min_matches
    ORDER BY r.row_no;
    IF @header_row IS NULL
    BEGIN
        SET @msg = CONCAT(N'Keine Kopfzeile in den ersten ', @search_rows, N' Zeilen von "', @sheet, N'"');
        EXEC ops.usp_reject_file @file_id, 'F02', @msg, @sheet;
        RETURN;
    END;

    /* 4 · map header positions to target columns (column ORDER does not matter) */
    DROP TABLE IF EXISTS #header;
    SELECT CONVERT(INT, c.[key]) AS col_pos, c.[value] AS header_text,
           (SELECT TOP (1) a.target_column FROM ref.column_alias AS a
             WHERE a.entity = 'PLANNING'
               AND ref.fn_normalise_header(a.alias) = ref.fn_normalise_header(c.[value])) AS target_column
    INTO #header
    FROM landing.sheet_row AS r
    CROSS APPLY OPENJSON(r.cells) AS c
    WHERE r.file_id = @file_id AND r.sheet_name = @sheet AND r.row_no = @header_row;

    DROP TABLE IF EXISTS #map;
    SELECT target_column, MIN(col_pos) AS col_pos
    INTO #map FROM #header WHERE target_column IS NOT NULL GROUP BY target_column;

    INSERT INTO ops.check_finding (file_id, check_code, sheet_name, row_no, finding_text)
    SELECT @file_id, 'C11', @sheet, @header_row, LEFT(CONCAT(N'Spalte "', header_text, N'" wird ignoriert'), 1000)
    FROM #header WHERE target_column IS NULL AND NULLIF(LTRIM(RTRIM(header_text)), N'') IS NOT NULL;

    DECLARE @missing NVARCHAR(400) =
        (SELECT STRING_AGG(CONVERT(NVARCHAR(400), t.target_column), N', ') FROM ref.target_column AS t
          WHERE t.entity = 'PLANNING' AND t.is_required = 1
            AND NOT EXISTS (SELECT 1 FROM #map AS m WHERE m.target_column = t.target_column));
    IF @missing IS NOT NULL
    BEGIN
        SET @msg = CONCAT(N'Pflichtspalten nicht gefunden: ', @missing, N' (Kopfzeile ', @header_row, N')');
        EXEC ops.usp_reject_file @file_id, 'F03', @msg, @sheet;
        RETURN;
    END;

    /* 5 · rows -> named text columns */
    DROP TABLE IF EXISTS #raw;
    SELECT r.row_no,
           MAX(CASE WHEN m.target_column = 'project_id'    THEN LEFT(NULLIF(LTRIM(RTRIM(c.[value])), N''), 50) END) AS project_id,
           MAX(CASE WHEN m.target_column = 'project_name'  THEN LEFT(NULLIF(LTRIM(RTRIM(c.[value])), N''), 200) END) AS project_name,
           MAX(CASE WHEN m.target_column = 'milestone'     THEN LEFT(NULLIF(LTRIM(RTRIM(c.[value])), N''), 100) END) AS milestone,
           MAX(CASE WHEN m.target_column = 'planned_start' THEN LEFT(c.[value], 100) END)                 AS start_raw,
           MAX(CASE WHEN m.target_column = 'planned_end'   THEN LEFT(c.[value], 100) END)                 AS end_raw,
           MAX(CASE WHEN m.target_column = 'progress_pct'  THEN LEFT(c.[value], 100) END)                 AS progress_raw,
           MAX(CASE WHEN m.target_column = 'status'        THEN LEFT(NULLIF(LTRIM(RTRIM(c.[value])), N''), 50) END) AS status_text,
           MAX(CASE WHEN m.target_column = 'owner'         THEN LEFT(NULLIF(LTRIM(RTRIM(c.[value])), N''), 100) END) AS owner,
           MAX(CASE WHEN m.target_column = 'comment'       THEN LEFT(NULLIF(LTRIM(RTRIM(c.[value])), N''), 1000) END) AS comment
    INTO #raw
    FROM landing.sheet_row AS r
    CROSS APPLY OPENJSON(r.cells) AS c
    JOIN #map AS m ON m.col_pos = CONVERT(INT, c.[key])
    WHERE r.file_id = @file_id AND r.sheet_name = @sheet AND r.row_no > @header_row
    GROUP BY r.row_no;

    DELETE FROM #raw   -- rows that only contain ignored columns
     WHERE project_id IS NULL AND milestone IS NULL AND start_raw IS NULL AND end_raw IS NULL;

    /* 6 · typing */
    DROP TABLE IF EXISTS #typed;
    SELECT x.*,
           ms.milestone_code, ms.sequence_no,
           CONVERT(BIT, CASE WHEN p.project_id IS NULL THEN 0 ELSE 1 END) AS project_known,
           ROW_NUMBER() OVER (PARTITION BY x.project_id, COALESCE(ms.milestone_code, x.milestone)
                              ORDER BY x.row_no) AS dup_rank
    INTO #typed
    FROM (
        SELECT row_no, project_id, project_name, milestone, start_raw, end_raw, progress_raw,
               status_text, owner, comment,
               ref.fn_parse_date(start_raw)       AS planned_start,
               ref.fn_parse_date(end_raw)         AS planned_end,
               ref.fn_parse_decimal(progress_raw) AS progress
        FROM #raw
    ) AS x
    LEFT JOIN ref.milestone AS ms ON ms.milestone_name = x.milestone
    LEFT JOIN ref.project   AS p  ON p.project_id = x.project_id;

    /* progress delivered as a fraction (0–1) for the whole file -> scale to % */
    DECLARE @max_progress DECIMAL(18,4) = (SELECT MAX(progress) FROM #typed);
    IF @max_progress > 0 AND @max_progress <= 1
    BEGIN
        UPDATE #typed SET progress = progress * 100;
        INSERT INTO ops.check_finding (file_id, check_code, sheet_name, finding_text)
        VALUES (@file_id, 'C10', @sheet,
                CONCAT(N'Höchster Fortschritt war ', @max_progress, N' – Werte als Anteil interpretiert und ×100 umgerechnet'));
    END;

    /* 7 · row checks – one pass, one INSERT; each VALUES line is one rule */
    INSERT INTO ops.check_finding (file_id, check_code, sheet_name, row_no, project_id, milestone, finding_text)
    SELECT @file_id, v.check_code, @sheet, t.row_no, t.project_id, t.milestone, LEFT(v.finding_text, 1000)
    FROM #typed AS t
    CROSS APPLY (VALUES
        ('C01', CASE WHEN t.project_id IS NULL
                     THEN CONCAT(N'Excel-Zeile ', t.row_no, N': Projekt-Nr fehlt') END),
        ('C02', CASE WHEN t.project_id IS NOT NULL AND t.project_known = 0
                     THEN CONCAT(N'Projekt ', t.project_id, N' ist nicht im Projektstamm') END),
        ('C03', CASE WHEN t.milestone_code IS NULL
                     THEN CONCAT(N'Meilenstein "', t.milestone, N'" unbekannt') END),
        ('C04', CASE WHEN t.planned_start IS NULL OR t.planned_end IS NULL
                     THEN CONCAT(N'Datum unlesbar: Start="', t.start_raw, N'", Ende="', t.end_raw, N'"') END),
        ('C05', CASE WHEN t.planned_end < t.planned_start
                     THEN CONCAT(N'Ende ', CONVERT(CHAR(10), t.planned_end, 104), N' liegt vor Start ',
                                 CONVERT(CHAR(10), t.planned_start, 104)) END),
        ('C06', CASE WHEN t.progress IS NULL OR t.progress NOT BETWEEN 0 AND 100
                     THEN CONCAT(N'Fortschritt "', t.progress_raw, N'" ungültig') END),
        ('C07', CASE WHEN t.dup_rank > 1
                     THEN N'Dublette Projekt + Meilenstein – erste Zeile wird verwendet' END),
        ('C08', CASE WHEN (t.status_text = N'abgeschlossen' AND t.progress < 100)
                       OR (t.progress = 100 AND t.status_text IS NOT NULL AND t.status_text <> N'abgeschlossen')
                     THEN CONCAT(N'Status "', t.status_text, N'" bei Fortschritt ',
                                 CONVERT(DECIMAL(5,1), t.progress), N' %') END)
    ) AS v (check_code, finding_text)
    WHERE v.finding_text IS NOT NULL;

    /* accepted = no REJECT finding on that row, and first occurrence of a duplicate */
    DROP TABLE IF EXISTS #accepted;
    SELECT t.*
    INTO #accepted
    FROM #typed AS t
    WHERE t.dup_rank = 1
      AND NOT EXISTS (SELECT 1 FROM ops.check_finding AS f
                      JOIN ops.check_catalog AS k ON k.check_code = f.check_code
                      WHERE f.file_id = @file_id AND f.row_no = t.row_no AND k.severity = 'REJECT');

    /* C12 · milestone starts before the previous milestone ends (sequence logic) */
    INSERT INTO ops.check_finding (file_id, check_code, sheet_name, row_no, project_id, milestone, finding_text)
    SELECT @file_id, 'C12', @sheet, row_no, project_id, milestone,
           CONCAT(milestone, N' startet ', CONVERT(CHAR(10), planned_start, 104),
                  N', Vorgänger-Meilenstein endet erst ', CONVERT(CHAR(10), prev_end, 104))
    FROM (SELECT a.*, LAG(a.planned_end) OVER (PARTITION BY a.project_id ORDER BY a.sequence_no) AS prev_end
            FROM #accepted AS a) AS s
    WHERE s.planned_start < s.prev_end;

    /* C09 · completeness: an active project that was planned in the PREVIOUS version
           has disappeared (for the very first version: every active master project).
           Comparing with the previous week avoids false alarms for projects that are
           in today's master but were simply not planned yet in older weeks.          */
    DECLARE @prev_snapshot DATE =
        (SELECT MAX(snapshot_date) FROM planning.plan_version
          WHERE snapshot_date < @snapshot AND release_status = 'RELEASED');

    INSERT INTO ops.check_finding (file_id, check_code, sheet_name, project_id, finding_text)
    SELECT @file_id, 'C09', @sheet, p.project_id,
           CONCAT(N'Aktives Projekt ', p.project_id, N' (', p.project_name, N') fehlt im Planungsstand',
                  CASE WHEN @prev_snapshot IS NOT NULL
                       THEN CONCAT(N' – war am ', CONVERT(CHAR(10), @prev_snapshot, 104), N' noch enthalten') END)
    FROM ref.project AS p
    WHERE p.is_active = 1
      AND NOT EXISTS (SELECT 1 FROM #accepted AS a WHERE a.project_id = p.project_id)
      AND (   @prev_snapshot IS NULL
           OR EXISTS (SELECT 1 FROM planning.milestone_plan AS mp
                      JOIN planning.plan_version AS pv ON pv.version_id = mp.version_id
                      WHERE pv.snapshot_date = @prev_snapshot AND mp.project_id = p.project_id));

    /* 8 · release decision */
    DECLARE @rows_source   INT = (SELECT COUNT(*) FROM #typed);
    DECLARE @rows_accepted INT = (SELECT COUNT(*) FROM #accepted);
    DECLARE @rows_rejected INT =
        (SELECT COUNT(DISTINCT f.row_no) FROM ops.check_finding AS f
           JOIN ops.check_catalog AS k ON k.check_code = f.check_code
          WHERE f.file_id = @file_id AND k.severity = 'REJECT' AND f.row_no IS NOT NULL);
    DECLARE @release VARCHAR(10) =
        CASE WHEN @rows_accepted = 0
               OR @rows_rejected * 100.0 / NULLIF(@rows_source, 0) > @max_reject_pct
             THEN 'BLOCKED' ELSE 'RELEASED' END;

    /* 9 · write the version (a re-delivered file for the same week replaces it) */
    BEGIN TRANSACTION;

    DECLARE @version_id INT, @old_file_id INT;
    SELECT @version_id = version_id, @old_file_id = file_id
    FROM planning.plan_version WITH (UPDLOCK, HOLDLOCK)
    WHERE snapshot_date = @snapshot;

    IF @version_id IS NULL
    BEGIN
        INSERT INTO planning.plan_version
            (snapshot_date, iso_year, iso_week, file_id, release_status, rows_source, rows_accepted, rows_rejected)
        VALUES (@snapshot, @iso_year, @iso_week, @file_id, @release, @rows_source, @rows_accepted, @rows_rejected);
        SET @version_id = SCOPE_IDENTITY();
    END
    ELSE
    BEGIN
        DELETE FROM planning.milestone_plan WHERE version_id = @version_id;
        UPDATE planning.plan_version
           SET file_id = @file_id, release_status = @release, rows_source = @rows_source,
               rows_accepted = @rows_accepted, rows_rejected = @rows_rejected, processed_at = SYSUTCDATETIME()
         WHERE version_id = @version_id;
        INSERT INTO ops.check_finding (file_id, check_code, sheet_name, finding_text)
        VALUES (@file_id, 'C13', @sheet,
                CONCAT(N'KW', @iso_week, N'/', @iso_year, N' ersetzt Lieferung file_id ', @old_file_id));
    END;

    INSERT INTO planning.milestone_plan
        (version_id, project_id, milestone_code, planned_start, planned_end, progress_pct,
         status_text, owner, comment, source_sheet, source_row_no)
    SELECT @version_id, project_id, milestone_code, planned_start, planned_end, progress,
           status_text, owner, comment, @sheet, row_no
    FROM #accepted;

    -- the first released version becomes the baseline, unless one was frozen explicitly
    IF @release = 'RELEASED' AND NOT EXISTS (SELECT 1 FROM planning.plan_version WHERE is_baseline = 1)
        UPDATE planning.plan_version SET is_baseline = 1 WHERE version_id = @version_id;

    UPDATE landing.source_file
       SET process_status = 'PROCESSED', processed_at = SYSUTCDATETIME(),
           message = CONCAT(N'KW', @iso_week, N'/', @iso_year, N' ', @release, N': ',
                            @rows_accepted, N' von ', @rows_source, N' Zeilen übernommen')
     WHERE file_id = @file_id;

    COMMIT TRANSACTION;
END;
GO

/* ============================================================================
   BASELINE – management decides which plan version is "the" baseline
============================================================================ */
CREATE OR ALTER PROCEDURE planning.usp_set_baseline
    @snapshot_date DATE
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    IF NOT EXISTS (SELECT 1 FROM planning.plan_version
                    WHERE snapshot_date = @snapshot_date AND release_status = 'RELEASED')
        THROW 50001, N'Kein freigegebener Planungsstand zu diesem Datum.', 1;

    BEGIN TRANSACTION;
    UPDATE planning.plan_version SET is_baseline = 0 WHERE is_baseline = 1;
    UPDATE planning.plan_version SET is_baseline = 1 WHERE snapshot_date = @snapshot_date;
    COMMIT TRANSACTION;
END;
GO

/* ============================================================================
   ORCHESTRATOR
   A cursor is deliberate here: each file is processed in isolation, so one
   broken file is rejected and logged while all other files still go through.
============================================================================ */
CREATE OR ALTER PROCEDURE ops.usp_process_pending
    @run_id INT = NULL
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @master_pattern   NVARCHAR(200) = (SELECT setting_value FROM ref.setting WHERE setting_key = 'MASTER_FILE_PATTERN');
    DECLARE @planning_pattern NVARCHAR(200) = (SELECT setting_value FROM ref.setting WHERE setting_key = 'PLANNING_FILE_PATTERN');

    UPDATE landing.source_file
       SET file_kind = CASE WHEN file_name LIKE @master_pattern   THEN 'MASTER'
                            WHEN file_name LIKE @planning_pattern THEN 'PLANNING'
                            ELSE 'UNKNOWN' END
     WHERE process_status = 'PENDING';

    UPDATE landing.source_file
       SET process_status = 'IGNORED', processed_at = SYSUTCDATETIME(),
           message = N'Dateiname passt zu keinem Muster in ref.setting'
     WHERE process_status = 'PENDING' AND file_kind = 'UNKNOWN';

    DECLARE @file_id INT, @kind VARCHAR(10);
    DECLARE pending CURSOR LOCAL FAST_FORWARD FOR
        SELECT file_id, file_kind
        FROM landing.source_file
        WHERE process_status = 'PENDING'
        ORDER BY CASE file_kind WHEN 'MASTER' THEN 0 ELSE 1 END, file_name, file_id;

    OPEN pending;
    FETCH NEXT FROM pending INTO @file_id, @kind;
    WHILE @@FETCH_STATUS = 0
    BEGIN
        BEGIN TRY
            IF @kind = 'MASTER'
                EXEC ref.usp_process_master_file @file_id = @file_id;
            ELSE
                EXEC planning.usp_process_planning_file @file_id = @file_id;
        END TRY
        BEGIN CATCH
            IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
            UPDATE landing.source_file
               SET process_status = 'REJECTED', processed_at = SYSUTCDATETIME(),
                   message = LEFT(CONCAT(N'Technischer Fehler (Zeile ', ERROR_LINE(), N' in ',
                                         ERROR_PROCEDURE(), N'): ', ERROR_MESSAGE()), 4000)
             WHERE file_id = @file_id;
        END CATCH;
        FETCH NEXT FROM pending INTO @file_id, @kind;
    END;
    CLOSE pending;
    DEALLOCATE pending;
END;
GO

/* ============================================================================
   REPROCESS – after fixing the cause (e.g. a new alias in ref.column_alias),
   send rejected files through processing again. Raw cells are still in
   landing.sheet_row, so the business unit does NOT have to resend anything.
============================================================================ */
CREATE OR ALTER PROCEDURE ops.usp_reprocess
    @file_id INT = NULL   -- NULL = all REJECTED files
AS
BEGIN
    SET NOCOUNT ON;
    UPDATE landing.source_file
       SET process_status = 'PENDING', processed_at = NULL, message = NULL
     WHERE (@file_id IS NULL AND process_status = 'REJECTED')
        OR file_id = @file_id;

    EXEC ops.usp_process_pending;
END;
GO
