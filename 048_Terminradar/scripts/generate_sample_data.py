"""Generate realistic sample data for Terminradar.

Creates
  data/raw/master/projekte_stamm.csv          -> project master ("SAP PS export")
  data/raw/planning/Projektplanung_2026_KWxx.xlsx  -> weekly planning snapshots

The weekly files deliberately drift in structure, just like real planning files
maintained by hand in a business unit:

  KW45  clean baseline
  KW46  title + blank rows above the header
  KW47  renamed columns, progress as text ("45%"), one duplicated row
  KW48  dates as text, missing project id, end < start, unknown project,
        extra column, "abgeschlossen" with progress < 100
  KW49  sheet renamed, column order changed, progress as fraction (0-1),
        new project P-2026-019 appears, P-2026-016 is missing (forgotten)

Plus the *legacy* manual management report (data/raw/legacy/...) that the
business unit builds by hand every Monday – the starting point of Step 1.

Run:  python scripts/generate_sample_data.py
The output is deterministic (fixed seed), so tests and screenshots are stable.
"""

from __future__ import annotations

import csv
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

ROOT = Path(__file__).resolve().parents[1]
MASTER_DIR = ROOT / "data" / "raw" / "master"
LEGACY_DIR = ROOT / "data" / "raw" / "legacy"
PLANNING_DIR = ROOT / "data" / "raw" / "planning"

SEED = 48
YEAR = 2026
WEEKS = [45, 46, 47, 48, 49]

MILESTONES = [  # (label, min_days, max_days)
    ("Planung", 60, 120),
    ("Genehmigung", 90, 180),
    ("Beschaffung", 60, 150),
    ("Bau", 120, 300),
    ("Inbetriebnahme", 20, 45),
]

MANAGERS = ["M. Petersen", "A. Yilmaz", "K. Hansen", "S. Nowak", "J. Becker", "L. Schröder"]

# id, name, type, region, budget (EUR), predecessor, active
PROJECTS = [
    ("P-2026-001", "UW Hamburg-Ost Erweiterung 380 kV", "Umspannwerk", "Hamburg", 48_500_000, None, True),
    ("P-2026-002", "UW Heide-West Netzanschluss", "Netzanschluss", "Schleswig-Holstein", 31_200_000, None, True),
    ("P-2026-003", "Windpark Dithmarschen Repowering", "Windpark Onshore", "Schleswig-Holstein", 96_000_000, "P-2026-002", True),
    ("P-2026-004", "Solarpark Lüneburger Heide", "Solarpark", "Niedersachsen", 22_750_000, None, True),
    ("P-2026-005", "Batteriespeicher Brunsbüttel 50 MW", "Batteriespeicher", "Schleswig-Holstein", 38_400_000, "P-2026-002", True),
    ("P-2026-006", "Kabeltrasse Elbquerung Stade", "Netzanschluss", "Niedersachsen", 57_300_000, None, True),
    ("P-2026-007", "Windpark Stader Geest", "Windpark Onshore", "Niedersachsen", 74_900_000, "P-2026-006", True),
    ("P-2026-008", "UW Rostock-Süd Modernisierung", "Umspannwerk", "Mecklenburg-Vorpommern", 27_600_000, None, True),
    ("P-2026-009", "Solarpark Güstrow Agri-PV", "Solarpark", "Mecklenburg-Vorpommern", 18_900_000, "P-2026-008", True),
    ("P-2026-010", "Elektrolyseur Hafen Hamburg 25 MW", "Wasserstoff", "Hamburg", 64_000_000, "P-2026-001", True),
    ("P-2026-011", "Windpark Nordfriesland Nord", "Windpark Onshore", "Schleswig-Holstein", 88_200_000, None, True),
    ("P-2026-012", "Batteriespeicher Lübeck 30 MW", "Batteriespeicher", "Schleswig-Holstein", 24_300_000, None, True),
    ("P-2026-013", "Ladepark Logistikzentrum Allermöhe", "E-Mobilität", "Hamburg", 6_800_000, "P-2026-001", True),
    ("P-2026-014", "Solarpark Uelzen Ost", "Solarpark", "Niedersachsen", 15_400_000, None, True),
    ("P-2026-015", "UW Schwerin Nord Neubau", "Umspannwerk", "Mecklenburg-Vorpommern", 41_700_000, None, True),
    ("P-2026-016", "Fernwärme Wärmepumpe Wilhelmsburg", "Wärme", "Hamburg", 33_100_000, None, True),
    ("P-2026-017", "Windpark Ostholstein Repowering", "Windpark Onshore", "Schleswig-Holstein", 69_500_000, None, True),
    ("P-2026-018", "Solarpark Parchim (pausiert)", "Solarpark", "Mecklenburg-Vorpommern", 12_200_000, None, False),
    ("P-2026-019", "UW Itzehoe Netzverstärkung", "Umspannwerk", "Schleswig-Holstein", 29_800_000, None, True),
]
NEW_IN_WEEK = {"P-2026-019": 49}      # project first planned in this week
MISSING_IN_WEEK = {"P-2026-016": 49}  # row block forgotten in this week's file

# Projects that slip in a given week: {week: [(project_id, milestone_index, days)]}
# Scripted so the demo always shows the same story (incl. a dependency conflict).
SCRIPTED_SLIPS = {
    46: [("P-2026-002", 3, 21), ("P-2026-011", 1, 14)],
    47: [("P-2026-002", 3, 28), ("P-2026-006", 2, 10), ("P-2026-016", 3, 7)],
    48: [("P-2026-002", 3, 35), ("P-2026-008", 1, 21), ("P-2026-011", 2, 14)],
    49: [("P-2026-006", 3, 30), ("P-2026-001", 3, 14), ("P-2026-015", 1, 28)],
}


@dataclass
class Milestone:
    label: str
    start: date
    end: date
    slipped: bool = False


@dataclass
class Project:
    project_id: str
    name: str
    manager: str
    milestones: list[Milestone] = field(default_factory=list)

    def shift_from(self, index: int, days: int) -> None:
        """Extend milestone `index` and push every later milestone by `days`."""
        delta = timedelta(days=days)
        self.milestones[index].end += delta
        self.milestones[index].slipped = True
        for ms in self.milestones[index + 1 :]:
            ms.start += delta
            ms.end += delta
            ms.slipped = True


def monday_of(week: int) -> date:
    return date.fromisocalendar(YEAR, week, 1)


def build_projects(rng: random.Random) -> dict[str, Project]:
    projects: dict[str, Project] = {}
    for pid, name, *_ in PROJECTS:
        start = date(2025, 9, 1) + timedelta(days=rng.randint(0, 330))
        project = Project(pid, name, rng.choice(MANAGERS))
        cursor = start
        for label, lo, hi in MILESTONES:
            end = cursor + timedelta(days=rng.randint(lo, hi))
            project.milestones.append(Milestone(label, cursor, end))
            cursor = end + timedelta(days=1)
        projects[pid] = project

    # Make dependent projects start commissioning shortly after their predecessor
    # finishes, so a predecessor slip creates a visible sequencing conflict.
    for pid, *_rest, predecessor, _active in PROJECTS:
        if not predecessor:
            continue
        pred_end = projects[predecessor].milestones[-1].end
        ibn = projects[pid].milestones[-1]
        if ibn.start <= pred_end:
            gap = (pred_end - ibn.start).days + rng.randint(5, 20)
            projects[pid].shift_from(3, gap)
            for ms in projects[pid].milestones:
                ms.slipped = False  # baseline adjustment, not a slip
    return projects


def progress_and_status(ms: Milestone, snapshot: date) -> tuple[int, str]:
    if snapshot >= ms.end:
        return 100, "abgeschlossen"
    if snapshot <= ms.start:
        return 0, "verzögert" if ms.slipped else "geplant"
    total = (ms.end - ms.start).days or 1
    done = (snapshot - ms.start).days
    pct = int(round(done / total * 100 / 5) * 5)
    pct = min(max(pct, 5), 95)
    return pct, "verzögert" if ms.slipped else "in Arbeit"


def snapshot_rows(projects: dict[str, Project], snapshot: date, week: int) -> list[dict]:
    rows = []
    for pid, _name, _type, _region, _budget, _pred, active in PROJECTS:
        if not active or NEW_IN_WEEK.get(pid, 0) > week or MISSING_IN_WEEK.get(pid) == week:
            continue
        p = projects[pid]
        for ms in p.milestones:
            pct, status = progress_and_status(ms, snapshot)
            rows.append(
                {
                    "Projekt-Nr": p.project_id,
                    "Projektname": p.name,
                    "Meilenstein": ms.label,
                    "Start geplant": ms.start,
                    "Ende geplant": ms.end,
                    "Fortschritt %": pct,
                    "Status": status,
                    "Verantwortlich": p.manager,
                    "Kommentar": "Terminverschiebung gemeldet" if ms.slipped and pct < 100 else "",
                }
            )
    return rows


def write_master(projects: dict[str, Project]) -> Path:
    MASTER_DIR.mkdir(parents=True, exist_ok=True)
    path = MASTER_DIR / "projekte_stamm.csv"
    header = ["Projekt-Nr", "Projektname", "Projekttyp", "Region", "Projektleitung",
              "Budget EUR", "Priorität", "Vorgänger-Projekt", "Aktiv"]
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh, delimiter=";")
        writer.writerow(header)
        for rank, (pid, name, ptype, region, budget, pred, active) in enumerate(PROJECTS, start=1):
            writer.writerow([pid, name, ptype, region, projects[pid].manager,
                             f"{budget:,.2f}".replace(",", "X").replace(".", ",").replace("X", "."),
                             rank, pred or "", "ja" if active else "nein"])
    return path


def _style_header(ws, row: int, ncols: int) -> None:
    for col in range(1, ncols + 1):
        cell = ws.cell(row=row, column=col)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F6E43")


def write_planning_file(week: int, rows: list[dict]) -> Path:
    PLANNING_DIR.mkdir(parents=True, exist_ok=True)
    path = PLANNING_DIR / f"Projektplanung_{YEAR}_KW{week:02d}.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Projektliste"
    rows = [dict(r) for r in rows]
    columns = list(rows[0].keys())
    first_data_row_offset = 0

    if week == 46:
        ws.append([f"Projektplanung Netzausbau – Stand KW{week} {YEAR}"])
        ws["A1"].font = Font(bold=True, size=14)
        ws.append([f"Exportiert am {monday_of(week):%d.%m.%Y} aus zentraler Planungsdatei"])
        ws.append([])
        first_data_row_offset = 3

    if week == 47:
        rename = {"Ende geplant": "Plan-Ende", "Fortschritt %": "Fortschritt"}
        rows = [{rename.get(k, k): v for k, v in r.items()} for r in rows]
        for r in rows:
            r["Fortschritt"] = f"{r['Fortschritt']}%"
        rows.insert(7, dict(rows[6]))  # duplicate row
        columns = list(rows[0].keys())

    if week == 48:
        for i, r in enumerate(rows):
            if i % 4 == 0:  # every 4th row: dates typed as text
                r["Start geplant"] = r["Start geplant"].strftime("%d.%m.%Y")
                r["Ende geplant"] = r["Ende geplant"].strftime("%d.%m.%Y")
            r["Bemerkung intern"] = ""
        rows[3]["Projekt-Nr"] = None  # missing id
        rows[10]["Ende geplant"] = rows[10]["Start geplant"] - timedelta(days=30)  # end < start
        rows[20]["Status"], rows[20]["Fortschritt %"] = "abgeschlossen", 90  # implausible
        rows.append({**rows[0], "Projekt-Nr": "P-2026-099", "Projektname": "Testprojekt (bitte löschen)",
                     "Bemerkung intern": "nicht freigegeben"})
        columns = list(rows[0].keys())

    if week == 49:
        ws.title = f"Projektliste KW{week}"
        columns = ["Projekt-Nr", "Meilenstein", "Projektname", "Status", "Start geplant",
                   "Ende geplant", "Fortschritt %", "Verantwortlich", "Kommentar"]
        for r in rows:
            r["Fortschritt %"] = round(r["Fortschritt %"] / 100, 2)

    ws.append(columns)
    _style_header(ws, first_data_row_offset + 1, len(columns))
    for r in rows:
        ws.append([r.get(c) for c in columns])

    for row in ws.iter_rows(min_row=first_data_row_offset + 2):
        for cell in row:
            if isinstance(cell.value, date):  # datetime is a subclass of date
                cell.number_format = "DD.MM.YYYY"
    for col, width in zip("ABCDEFGHIJ", [13, 38, 16, 14, 14, 13, 14, 16, 30, 18], strict=True):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = ws.cell(row=first_data_row_offset + 2, column=1)

    # A second sheet, as real planning files have one (must be ignored).
    info = wb.create_sheet("Legende")
    info.append(["Status", "Bedeutung"])
    for s, d in [("geplant", "noch nicht begonnen"), ("in Arbeit", "läuft"),
                 ("verzögert", "Termin verschoben"), ("abgeschlossen", "fertig")]:
        info.append([s, d])

    wb.save(path)
    return path


def write_legacy_report(projects: dict[str, Project], baseline_ibn: dict[str, date], week: int) -> Path:
    """The manual Monday report: built by copy-paste + SVERWEIS, with typical errors."""
    LEGACY_DIR.mkdir(parents=True, exist_ok=True)
    path = LEGACY_DIR / f"Management_Report_{YEAR}_KW{week:02d}_manuell.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Management"
    ws.append([f"Projektstatus Management – KW{week} {YEAR} (manuell erstellt)"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([])
    header = ["Projekt-Nr", "Projekt", "Projektleitung", "IBN Ende Baseline",
              "IBN Ende aktuell", "Verzug (Tage)", "Ampel"]
    ws.append(header)
    _style_header(ws, 3, len(header))
    for pid, *_r, active in PROJECTS:
        if not active or pid in NEW_IN_WEEK:
            continue  # manual report still uses last month's project list
        p = projects[pid]
        current = p.milestones[-1].end
        if pid == "P-2026-006":  # stale value: copied from last week's file
            current = current - timedelta(days=30)
        delay = (current - baseline_ibn[pid]).days
        ampel = "rot" if delay > 14 else ("gelb" if delay > 0 else "grün")
        if pid == "P-2026-011":  # SVERWEIS hit the wrong row: hard-coded overwrite
            ampel = "grün"
        ws.append([pid, p.name, p.manager, baseline_ibn[pid], current, delay, ampel])
    for row in ws.iter_rows(min_row=4, min_col=4, max_col=5):
        for cell in row:
            cell.number_format = "DD.MM.YYYY"
    for col, width in zip("ABCDEFG", [13, 38, 16, 18, 18, 14, 10], strict=True):
        ws.column_dimensions[col].width = width

    steps = wb.create_sheet("Ablauf manuell")
    steps.append(["Schritt", "Tätigkeit", "Dauer (min)"])
    for i, (task, minutes) in enumerate([
        ("Zentrale Planungsdatei vom Laufwerk öffnen, Tabellenblatt suchen", 10),
        ("Projektliste kopieren, Kopfzeilen/Leerzeilen entfernen", 20),
        ("Datumsangaben als Text korrigieren, Fortschritt vereinheitlichen", 30),
        ("IBN-Termine per SVERWEIS aus Vorwochen-Datei holen", 40),
        ("Verzug berechnen, Ampel setzen, Kommentare einpflegen", 45),
        ("Plausibilität per Sichtprüfung, PDF erzeugen, per Mail verteilen", 35),
    ], start=1):
        steps.append([i, task, minutes])
    steps.append(["", "Summe pro Woche", "=SUM(C2:C7)"])
    steps.column_dimensions["B"].width = 70
    wb.save(path)
    return path


def main() -> None:
    rng = random.Random(SEED)
    projects = build_projects(rng)
    baseline_ibn = {pid: p.milestones[-1].end for pid, p in projects.items()}
    print(f"master   -> {write_master(projects).relative_to(ROOT)}")
    for week in WEEKS:
        for pid, ms_index, days in SCRIPTED_SLIPS.get(week, []):
            projects[pid].shift_from(ms_index, days)
        rows = snapshot_rows(projects, monday_of(week), week)
        print(f"planning -> {write_planning_file(week, rows).relative_to(ROOT)}  ({len(rows)} rows)")
    print(f"legacy   -> {write_legacy_report(projects, baseline_ibn, WEEKS[-1]).relative_to(ROOT)}")


if __name__ == "__main__":
    main()
