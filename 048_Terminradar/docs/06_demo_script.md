# 06 · Demo-Skript für das Fachgespräch (10 Minuten)

Ziel: In 10 Minuten zeigen, dass ich die Aufgaben aus der Stellenanzeige schon einmal
end-to-end gelöst habe. Reihenfolge = Reihenfolge der Anzeige.

## Vorbereitung (vor dem Termin)
- `.\run.ps1 sql-up`, `.\run.ps1 all` → alle 5 KW geladen
- Power BI Desktop mit `Terminradar.pbip` offen, Seite 1
- VS Code mit `sql/demo/demo_queries.sql` offen, Verbindung aktiv
- Explorer mit `data/raw/planning` offen

## 1 · Ausgangslage (1 Min.)
> „Ich habe ein Szenario nachgebaut, das Ihrer Anzeige entspricht: Eine Fachabteilung pflegt
> wöchentlich eine Planungsdatei für Netzausbau-Projekte – Umspannwerke, Windparks,
> Batteriespeicher. Daraus wurde jeden Montag manuell ein Management-Report gebaut:
> drei Stunden pro Woche, rund 140 Stunden im Jahr – und im KW49-Report waren trotzdem
> zwei rote Projekte als gelb bzw. grün markiert."

Zeigen: `docs/01_current_state_analysis.md`, Abschnitt 3.

## 2 · Geänderte Quelldateien (2 Min.)
> „Die Dateien ändern sich jede Woche: Titelzeilen, umbenannte Spalten, Datum als Text,
> Fortschritt mal als 45, mal als ‚45 %', mal als 0,45. Deshalb werden Spalten bei mir
> über eine Alias-Tabelle zugeordnet, nicht über die Position."

Live: `.\run.ps1 demo`
1. Neue KW50-Datei, Spalte „Ende geplant" heißt jetzt „Termin Ende" → Import lehnt ab,
   mit klarer Meldung F03.
2. Ein `INSERT` in `ref.column_alias` – keine Codeänderung.
3. `reprocess` → KW50 freigegeben, ohne dass die Fachabteilung die Datei neu schicken muss.

## 3 · Vollständigkeit & Plausibilität (1 Min.)
Query 2 aus `demo_queries.sql`: KW48 – fehlende Projekt-Nr, Ende vor Start, unbekanntes
Testprojekt, „abgeschlossen" bei 90 %.
> „Jede Meldung nennt die Excel-Zeile und eine Handlungsempfehlung. Abweisen, wenn eine
> falsche Zahl entstehen würde; warnen, wenn es nur verdächtig ist. Und wenn mehr als
> 10 % der Zeilen fehlerhaft sind, wird die ganze Woche gesperrt."

## 4 · Planungsstände vergleichen – T-SQL (2 Min.)
Query 3: `planning.fn_compare_versions(Baseline, aktuell)`.
> „Jede KW ist ein eigener Planungsstand. Der Vergleich ist ein FULL OUTER JOIN: neu,
> entfallen, verschoben. Als Inline-Table-Valued-Function ist er so schnell wie eine View
> und für zwei beliebige Stände nutzbar."

## 5 · Terminabweichungen früh erkennen (1 Min.)
Query 6: Frühwarnung.
> „Ein Termin verschiebt sich oft erst, wenn es zu spät ist. Deshalb vergleiche ich den
> Ist-Fortschritt mit dem zeitlichen Soll – liegt ein Meilenstein 15 Prozentpunkte zurück,
> wird er markiert, bevor sich das Datum bewegt."

## 6 · Auswirkung auf die Projektreihenfolge (1 Min.)
Query 5 bzw. Power BI Seite 4.
> „P-2026-002, ein Netzanschluss, ist um 84 Tage gerutscht. Windpark und Batteriespeicher
> hängen daran. Eine rekursive CTE schiebt die Verzögerung durch die Kette – so sieht das
> Team sofort, welche Projekte in der Reihenfolge nach hinten rutschen."

## 7 · Power BI & Betrieb (2 Min.)
- Seite 1: KPIs, Ampel, Trend; Slicer „Aktueller Stand" springt nach jedem Refresh automatisch auf die neueste KW.
- Seite 3: Vergleich mit beliebiger KW über eine nicht verbundene Tabelle + `TREATAS`.
- Seite 5: Datenqualität – Fachabteilung sieht selbst, was abgelehnt wurde.
- Betrieb: Import 06:30 per Aufgabenplanung, Refresh 07:30 über Gateway, Runbook in `docs/04_runbook.md`.
> „Ziel war, dass die Lösung nach der Übergabe ohne mich läuft – deshalb Alias-Tabelle,
> Einstellungen in SQL statt im Code und ein Runbook für die typischen Störungen."

## Wahrscheinliche Rückfragen

| Frage | Kurze Antwort |
|---|---|
| Warum nicht alles in Power Query? | Für die Historie der Planungsstände und den Vergleich brauche ich eine Datenbank; Power Query lädt immer neu. Die gleiche Robustheit gibt es trotzdem in M (`fnReadPlanningFile`) – für die schnelle Vorschau einer neuen Datei. |
| Warum Python, wenn die Logik in SQL ist? | Nur als dünner Transport von Excel nach SQL. Alternativen: SSIS, Azure Data Factory, Power Automate – die Logik in SQL bliebe gleich. |
| Wie würde das mit Databricks aussehen? | Dieselben Schichten als Delta-Tabellen, Logik in Spark SQL; Power BI per Databricks-Connector. |
| Und mit SAP? | Projektstamm (PSP-Elemente) käme aus SAP PS statt aus CSV; der Alias `PSP-Element` ist schon vorgesehen. |
| Performance bei großen Datenmengen? | Set-basiert, keine Zeilenschleifen (Cursor nur pro Datei); Indizes auf Schlüsseln; bei Wachstum inkrementeller Refresh in Power BI über `snapshot_date`. |
| Wie testen Sie? | Unit-Tests für den Import, Integrationstests gegen einen echten SQL Server – auch in GitHub Actions mit SQL-Server-Container. |
