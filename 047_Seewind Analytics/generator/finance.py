"""Source 7: finance department, delivered as an Excel workbook (one sheet per year).

Monthly donation revenue per general-ledger account, as exported from the accounting
system and then edited by hand: title rows above the header, a total row at the bottom.
This is the "official" number that analytics must reconcile against.
"""

from __future__ import annotations

import random
from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font

from .bank import Entry
from .common import DefectLog, Settings, money, month_starts

ACCOUNTS = {
    4100: "Spenden Lastschrift",
    4110: "Spenden Online (PayFlow)",
    4120: "Spenden Überweisung",
    4130: "Spenden bar (Infostände)",
}
INFLATED = (date(2025, 9, 1), 4100, Decimal("1.031"))


def build(
    cfg: Settings,
    rng: random.Random,
    entries: list[Entry],
    donations: list[dict],
    defects: DefectLog,
) -> dict[tuple[date, int], Decimal]:
    totals: dict[tuple[date, int], Decimal] = defaultdict(Decimal)

    def month(d: date) -> date:
        return date(d.year, d.month, 1)

    for e in entries:
        if e.kind == "dd":
            totals[(month(e.booking_date), 4100)] += e.amount
        elif e.kind == "dd_return":
            totals[(month(e.booking_date), 4100)] -= e.amount
        elif e.kind == "transfer":
            totals[(month(e.booking_date), 4120)] += e.amount
    for d in donations:
        if d["status"] not in ("succeeded", "refunded"):
            continue
        amount = money(d["amount"])
        created = datetime.fromisoformat(d["created_at"].replace("Z", "+00:00")).astimezone(UTC)
        totals[(month(created.date()), 4110)] += amount
        if d["status"] == "refunded":
            refunded = datetime.fromisoformat(d["updated_at"].replace("Z", "+00:00"))
            totals[(month(refunded.date()), 4110)] -= amount
    for m in month_starts(cfg.start, cfg.end):
        summer = 1.8 if m.month in (5, 6, 7, 8, 9) else 1.0
        totals[(m, 4130)] += money(rng.uniform(300, 1400) * summer)

    key = (INFLATED[0], INFLATED[1])
    if key in totals:
        before = totals[key]
        totals[key] = money(before * INFLATED[2])
        defects.add(
            "finance",
            f"{INFLATED[0]:%Y-%m} account 4100 is {totals[key] - before} EUR "
            "(+3.1 %) higher than the bank statement: a manual correction was "
            "booked twice. The reconciliation test should flag this month.",
        )
    defects.add(
        "finance",
        "Account 4130 (cash at info stands) has no source system: it can never "
        "be reconciled and must be shown as a known gap.",
    )
    defects.add(
        "finance",
        "PayFlow revenue is booked by donation date in UTC; a donation at "
        "23:30 on the last day of a month (German time) can fall into the "
        "next month.",
    )
    defects.add(
        "finance",
        "Header row is row 4 (title rows above). The 2024 sheet calls the "
        "amount column 'Betrag', later sheets 'Betrag (EUR)'. The last row "
        "of each sheet is a 'Summe' total that must not be loaded as data.",
    )
    return dict(totals)


def write(cfg: Settings, totals: dict[tuple[date, int], Decimal]) -> Path:
    path = cfg.out_dir / "finance" / "Erloese_Spenden_Konten.xlsx"
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    wb.remove(wb.active)
    fixed = datetime(cfg.end.year, cfg.end.month, cfg.end.day, 8, 0)
    wb.properties.creator = "Buchhaltung Seewind e.V."
    wb.properties.created = fixed
    wb.properties.modified = fixed

    for year in sorted({m.year for m, _ in totals}):
        ws = wb.create_sheet(str(year))
        ws["A1"] = f"Seewind e.V. – Spendenerlöse nach Sachkonto {year}"
        ws["A1"].font = Font(bold=True, size=13)
        ws["A2"] = f"Quelle: Finanzbuchhaltung, Export vom {cfg.end:%d.%m.%Y}. Alle Beträge in EUR."
        amount_header = "Betrag" if year == 2024 else "Betrag (EUR)"
        ws.append([])
        ws.append(["Monat", "Konto", "Kontobezeichnung", amount_header])
        for cell in ws[4]:
            cell.font = Font(bold=True)
        total = Decimal(0)
        for (m, account), value in sorted(totals.items()):
            if m.year != year:
                continue
            ws.append([m, account, ACCOUNTS[account], float(value)])
            ws.cell(ws.max_row, 1).number_format = "mmm yyyy"
            ws.cell(ws.max_row, 4).number_format = "#,##0.00"
            total += value
        ws.append(["Summe", None, None, float(total)])
        ws.cell(ws.max_row, 1).font = Font(bold=True)
        ws.cell(ws.max_row, 4).number_format = "#,##0.00"
        ws.column_dimensions["A"].width = 12
        ws.column_dimensions["C"].width = 28
        ws.column_dimensions["D"].width = 16
    wb.save(path)
    return path
