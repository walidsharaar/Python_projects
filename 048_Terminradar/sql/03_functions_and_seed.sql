/* =============================================================================
   Terminradar · 03 · Parsing functions + reference data
============================================================================= */

/* Accepts what people really put into planning files:
   '2027-03-15' (real Excel date, serialised by the archiver), '15.03.2027',
   '15.03.27' and Excel serial numbers ('46461'). Anything else -> NULL. */
CREATE OR ALTER FUNCTION ref.fn_parse_date (@value NVARCHAR(100))
RETURNS DATE
WITH SCHEMABINDING
AS
BEGIN
    DECLARE @v NVARCHAR(100) = LTRIM(RTRIM(@value));
    RETURN COALESCE(
        CASE WHEN @v LIKE N'[12][0-9][0-9][0-9]-[01][0-9]-[0-3][0-9]%' THEN TRY_CONVERT(DATE, LEFT(@v, 10), 23) END,
        CASE WHEN @v LIKE N'%[0-9].%[0-9].[12][0-9][0-9][0-9]'         THEN TRY_CONVERT(DATE, @v, 104) END,
        CASE WHEN @v LIKE N'%[0-9].%[0-9].[0-9][0-9]'                  THEN TRY_CONVERT(DATE, @v, 4) END,
        CASE WHEN TRY_CONVERT(INT, @v) BETWEEN 20000 AND 80000
             THEN DATEADD(DAY, TRY_CONVERT(INT, @v), CONVERT(DATE, '18991230', 112)) END
    );
END;
GO

/* '45' | '45.5' | '45%' | '45,5 %' | '48.500.000,00' -> DECIMAL. A comma means German format. */
CREATE OR ALTER FUNCTION ref.fn_parse_decimal (@value NVARCHAR(100))
RETURNS DECIMAL(18,4)
WITH SCHEMABINDING
AS
BEGIN
    DECLARE @v NVARCHAR(100) =
        REPLACE(REPLACE(REPLACE(LTRIM(RTRIM(@value)), N'%', N''), N' ', N''), NCHAR(160), N'');
    IF @v LIKE N'%,%'
        SET @v = REPLACE(REPLACE(@v, N'.', N''), N',', N'.');
    RETURN TRY_CONVERT(DECIMAL(18,4), @v);
END;
GO

/* Monday of an ISO-8601 week, independent of SET DATEFIRST / language.
   1900-01-01 was a Monday, so DATEDIFF(DAY, '19000101', d) % 7 = 0 for Mondays. */
CREATE OR ALTER FUNCTION ref.fn_iso_week_monday (@iso_year INT, @iso_week INT)
RETURNS DATE
WITH SCHEMABINDING
AS
BEGIN
    IF @iso_year NOT BETWEEN 2000 AND 2100 OR @iso_week NOT BETWEEN 1 AND 53 RETURN NULL;
    DECLARE @jan4 DATE = DATEFROMPARTS(@iso_year, 1, 4);
    DECLARE @week1_monday DATE =
        DATEADD(DAY, -(DATEDIFF(DAY, CONVERT(DATE, '19000101', 112), @jan4) % 7), @jan4);
    DECLARE @monday DATE = DATEADD(WEEK, @iso_week - 1, @week1_monday);
    -- week 53 only exists in some years
    RETURN CASE WHEN DATEPART(ISO_WEEK, @monday) = @iso_week THEN @monday END;
END;
GO

/* ---------- settings: insert missing keys only (never overwrite ops changes) --- */
INSERT INTO ref.setting (setting_key, setting_value, description)
SELECT s.setting_key, s.setting_value, s.description
FROM (VALUES
    ('MASTER_FILE_PATTERN',    N'projekte_stamm%.csv',             N'LIKE-Muster für Projektstamm-Dateien'),
    ('PLANNING_FILE_PATTERN',  N'Projektplanung[_]____[_]KW%.xls%', N'LIKE-Muster für Planungsdateien (Jahr + KW im Namen)'),
    ('PLANNING_SHEET_PATTERN', N'Projektliste%',                   N'LIKE-Muster für das Tabellenblatt mit der Projektliste'),
    ('HEADER_SEARCH_ROWS',     N'15',                              N'Kopfzeile wird in den ersten N Zeilen gesucht'),
    ('HEADER_MIN_MATCHES',     N'4',                               N'Mindestanzahl erkannter Spalten, damit eine Zeile als Kopfzeile gilt'),
    ('MAX_REJECT_PCT',         N'10',                              N'Planungsstand wird gesperrt (BLOCKED), wenn mehr als X % der Zeilen abgewiesen werden'),
    ('SLIP_AMBER_DAYS',        N'1',                               N'Ampel gelb ab X Tagen Verzug der Inbetriebnahme ggü. Baseline'),
    ('SLIP_RED_DAYS',          N'15',                              N'Ampel rot ab X Tagen Verzug der Inbetriebnahme ggü. Baseline'),
    ('EARLY_WARNING_GAP_PCT',  N'15',                              N'Frühwarnung, wenn Ist-Fortschritt X Prozentpunkte hinter dem zeitlichen Soll liegt')
) AS s (setting_key, setting_value, description)
WHERE NOT EXISTS (SELECT 1 FROM ref.setting t WHERE t.setting_key = s.setting_key);
GO

/* ---------- milestones ------------------------------------------------------- */
MERGE ref.milestone AS t
USING (VALUES
    ('PLAN',  N'Planung',        1, 0),
    ('GEN',   N'Genehmigung',    2, 0),
    ('BESCH', N'Beschaffung',    3, 0),
    ('BAU',   N'Bau',            4, 0),
    ('IBN',   N'Inbetriebnahme', 5, 1)
) AS s (milestone_code, milestone_name, sequence_no, is_commissioning)
ON t.milestone_code = s.milestone_code
WHEN MATCHED THEN UPDATE SET milestone_name = s.milestone_name, sequence_no = s.sequence_no,
                             is_commissioning = s.is_commissioning
WHEN NOT MATCHED THEN INSERT (milestone_code, milestone_name, sequence_no, is_commissioning)
                      VALUES (s.milestone_code, s.milestone_name, s.sequence_no, s.is_commissioning);
GO

/* ---------- target columns --------------------------------------------------- */
MERGE ref.target_column AS t
USING (VALUES
    ('PLANNING', 'project_id', 1), ('PLANNING', 'project_name', 0), ('PLANNING', 'milestone', 1),
    ('PLANNING', 'planned_start', 1), ('PLANNING', 'planned_end', 1), ('PLANNING', 'progress_pct', 1),
    ('PLANNING', 'status', 0), ('PLANNING', 'owner', 0), ('PLANNING', 'comment', 0),
    ('MASTER', 'project_id', 1), ('MASTER', 'project_name', 1), ('MASTER', 'project_type', 0),
    ('MASTER', 'region', 0), ('MASTER', 'project_manager', 0), ('MASTER', 'budget_eur', 0),
    ('MASTER', 'priority_rank', 0), ('MASTER', 'predecessor_project_id', 0), ('MASTER', 'is_active', 0)
) AS s (entity, target_column, is_required)
ON t.entity = s.entity AND t.target_column = s.target_column
WHEN MATCHED THEN UPDATE SET is_required = s.is_required
WHEN NOT MATCHED THEN INSERT (entity, target_column, is_required) VALUES (s.entity, s.target_column, s.is_required);
GO

/* ---------- column aliases ---------------------------------------------------
   When a business unit renames a column: add one row here, re-run the import.
   No code change, no Python deployment.                                         */
INSERT INTO ref.column_alias (entity, alias, target_column)
SELECT s.entity, s.alias, s.target_column
FROM (VALUES
    ('PLANNING', N'Projekt-Nr',             'project_id'),
    ('PLANNING', N'Projektnummer',          'project_id'),
    ('PLANNING', N'Projekt ID',             'project_id'),
    ('PLANNING', N'PSP-Element',            'project_id'),
    ('PLANNING', N'Projektname',            'project_name'),
    ('PLANNING', N'Bezeichnung',            'project_name'),
    ('PLANNING', N'Meilenstein',            'milestone'),
    ('PLANNING', N'Phase',                  'milestone'),
    ('PLANNING', N'Vorgang',                'milestone'),
    ('PLANNING', N'Start geplant',          'planned_start'),
    ('PLANNING', N'Plan-Start',             'planned_start'),
    ('PLANNING', N'Beginn geplant',         'planned_start'),
    ('PLANNING', N'Ende geplant',           'planned_end'),
    ('PLANNING', N'Plan-Ende',              'planned_end'),
    ('PLANNING', N'Fertigstellung geplant', 'planned_end'),
    ('PLANNING', N'Fortschritt %',          'progress_pct'),
    ('PLANNING', N'Fortschritt in %',       'progress_pct'),
    ('PLANNING', N'Fertigstellungsgrad',    'progress_pct'),
    ('PLANNING', N'Status',                 'status'),
    ('PLANNING', N'Verantwortlich',         'owner'),
    ('PLANNING', N'Owner',                  'owner'),
    ('PLANNING', N'Kommentar',              'comment'),
    ('PLANNING', N'Bemerkung',              'comment'),
    ('MASTER',   N'Projekt-Nr',             'project_id'),
    ('MASTER',   N'Projektnummer',          'project_id'),
    ('MASTER',   N'Projektname',            'project_name'),
    ('MASTER',   N'Projekttyp',             'project_type'),
    ('MASTER',   N'Region',                 'region'),
    ('MASTER',   N'Projektleitung',         'project_manager'),
    ('MASTER',   N'Budget EUR',             'budget_eur'),
    ('MASTER',   N'Budget',                 'budget_eur'),
    ('MASTER',   N'Priorität',              'priority_rank'),
    ('MASTER',   N'Prioritaet',             'priority_rank'),
    ('MASTER',   N'Vorgänger-Projekt',      'predecessor_project_id'),
    ('MASTER',   N'Vorgaenger-Projekt',     'predecessor_project_id'),
    ('MASTER',   N'Aktiv',                  'is_active')
) AS s (entity, alias, target_column)
WHERE NOT EXISTS (SELECT 1 FROM ref.column_alias t WHERE t.entity = s.entity AND t.alias = s.alias);
GO

/* ---------- check catalogue -------------------------------------------------- */
MERGE ops.check_catalog AS t
USING (VALUES
    ('F01', N'Tabellenblatt fehlt',          'REJECT', 'FILE',    N'Kein Tabellenblatt passt zu PLANNING_SHEET_PATTERN.',                       N'Blattnamen prüfen oder Muster in ref.setting anpassen.'),
    ('F02', N'Kopfzeile nicht gefunden',     'REJECT', 'FILE',    N'In den ersten Zeilen wurde keine Zeile mit genügend bekannten Spalten gefunden.', N'Spaltennamen prüfen; ggf. Alias in ref.column_alias ergänzen.'),
    ('F03', N'Pflichtspalte fehlt',          'REJECT', 'FILE',    N'Mindestens eine Pflichtspalte konnte keinem Alias zugeordnet werden.',      N'Umbenannte Spalte als Alias in ref.column_alias ergänzen.'),
    ('F04', N'Planungsstand unklar',         'REJECT', 'FILE',    N'Aus dem Dateinamen lässt sich kein Jahr/KW ableiten.',                       N'Datei nach Muster Projektplanung_JJJJ_KWnn.xlsx benennen.'),
    ('C01', N'Projekt-Nr fehlt',             'REJECT', 'ROW',     N'Zeile ohne Projekt-Nr.',                                                      N'Projekt-Nr in der Planungsdatei ergänzen.'),
    ('C02', N'Projekt unbekannt',            'REJECT', 'ROW',     N'Projekt-Nr ist nicht im Projektstamm.',                                       N'Projekt im Stamm anlegen oder Tippfehler korrigieren.'),
    ('C03', N'Meilenstein unbekannt',        'REJECT', 'ROW',     N'Meilenstein ist nicht in ref.milestone.',                                     N'Standard-Meilensteine verwenden.'),
    ('C04', N'Datum fehlt/unlesbar',         'REJECT', 'ROW',     N'Start oder Ende fehlt oder ist kein gültiges Datum.',                         N'Datum als TT.MM.JJJJ eintragen.'),
    ('C05', N'Ende vor Start',               'REJECT', 'ROW',     N'Geplantes Ende liegt vor dem geplanten Start.',                               N'Termine in der Planungsdatei korrigieren.'),
    ('C06', N'Fortschritt ungültig',         'REJECT', 'ROW',     N'Fortschritt fehlt oder liegt außerhalb 0–100 %.',                             N'Fortschritt in % eintragen.'),
    ('C07', N'Doppelte Zeile',               'WARN',   'ROW',     N'Projekt + Meilenstein mehrfach vorhanden; die erste Zeile wird verwendet.',   N'Dublette in der Planungsdatei löschen.'),
    ('C08', N'Status/Fortschritt',           'WARN',   'ROW',     N'Status passt nicht zum Fortschritt (z. B. abgeschlossen bei < 100 %).',       N'Status oder Fortschritt korrigieren.'),
    ('C09', N'Projekt fehlt im Stand',       'WARN',   'VERSION', N'Aktives Projekt aus dem Stamm fehlt im Planungsstand (Vollständigkeit).',     N'Fehlende Projektzeilen in der Planungsdatei ergänzen.'),
    ('C10', N'Fortschritt als Anteil',       'WARN',   'VERSION', N'Fortschritt kam als Anteil 0–1 und wurde mit 100 multipliziert.',            N'Spaltenformat in der Planungsdatei vereinheitlichen.'),
    ('C11', N'Unbekannte Spalte',            'WARN',   'FILE',    N'Spalte konnte keinem Ziel zugeordnet werden und wird ignoriert.',             N'Bei Bedarf Alias ergänzen, sonst ignorieren.'),
    ('C12', N'Meilenstein-Überlappung',      'WARN',   'ROW',     N'Meilenstein beginnt, bevor der vorherige Meilenstein endet.',                  N'Terminlogik mit der Projektleitung klären.'),
    ('C13', N'Planungsstand ersetzt',        'WARN',   'VERSION', N'Für diese KW gab es bereits einen Stand; er wurde durch diese Datei ersetzt.', N'Nur prüfen, ob die Neulieferung gewollt war.'),
    ('M01', N'Stamm: Dublette',              'WARN',   'ROW',     N'Projekt-Nr im Projektstamm mehrfach; die erste Zeile wird verwendet.',       N'Dublette im Stamm bereinigen.'),
    ('M02', N'Stamm: Projekt-Nr fehlt',      'REJECT', 'ROW',     N'Zeile im Projektstamm ohne Projekt-Nr.',                                      N'Projekt-Nr ergänzen.'),
    ('M03', N'Stamm: Vorgänger unbekannt',   'WARN',   'ROW',     N'Vorgänger-Projekt existiert nicht im Stamm.',                                N'Abhängigkeit prüfen.')
) AS s (check_code, check_name, severity, scope, description, action_hint)
ON t.check_code = s.check_code
WHEN MATCHED THEN UPDATE SET check_name = s.check_name, severity = s.severity, scope = s.scope,
                             description = s.description, action_hint = s.action_hint
WHEN NOT MATCHED THEN INSERT (check_code, check_name, severity, scope, description, action_hint)
                      VALUES (s.check_code, s.check_name, s.severity, s.scope, s.description, s.action_hint);
GO
