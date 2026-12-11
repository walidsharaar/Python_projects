"""Create the live-demo file Projektplanung_2026_KW50.xlsx.

Simulates a typical Monday morning: the business unit renamed the column
"Ende geplant" to "Termin Ende" and P-2026-003 slipped by another 20 days.

Demo flow (docs/06_demo_script.md):
  1. python scripts/make_demo_file.py      -> new file in data/raw/planning
  2. python -m terminradar import            -> KW50 REJECTED, F03 "planned_end" missing
  3. add alias in SQL (one INSERT)          -> no code change, no deployment
  4. python -m terminradar reprocess        -> KW50 RELEASED, Power BI refresh shows the slip
  5. python scripts/make_demo_file.py --remove  (clean up after the demo)
"""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "raw" / "planning" / "Projektplanung_2026_KW49.xlsx"
TARGET = ROOT / "data" / "raw" / "planning" / "Projektplanung_2026_KW50.xlsx"


def main() -> None:
    if "--remove" in sys.argv:
        TARGET.unlink(missing_ok=True)
        print(f"removed {TARGET.name}")
        return

    wb = load_workbook(SOURCE)
    ws = wb.worksheets[0]
    ws.title = "Projektliste KW50"
    header = [c.value for c in ws[1]]
    pid, ms = header.index("Projekt-Nr") + 1, header.index("Meilenstein") + 1
    start, end = header.index("Start geplant") + 1, header.index("Ende geplant") + 1

    ws.cell(row=1, column=end, value="Termin Ende")  # the rename that breaks a naive import
    for row in range(2, ws.max_row + 1):
        if ws.cell(row, pid).value == "P-2026-003" and ws.cell(row, ms).value in {"Bau", "Inbetriebnahme"}:
            for col in (start, end) if ws.cell(row, ms).value == "Inbetriebnahme" else (end,):
                value = ws.cell(row, col).value
                if isinstance(value, date):  # datetime is a subclass of date
                    ws.cell(row, col, value + timedelta(days=20))
    wb.save(TARGET)
    print(f"created {TARGET.relative_to(ROOT)}  (column renamed: 'Ende geplant' -> 'Termin Ende')")


if __name__ == "__main__":
    main()
