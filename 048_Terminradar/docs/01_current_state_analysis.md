# 01 · Current-state analysis: the manual Monday report

**Input:** `data/raw/legacy/Management_Report_2026_KW49_manuell.xlsx` and the five
weekly planning files `data/raw/planning/Projektplanung_2026_KW45 … KW49.xlsx`.
**Goal:** understand the process *before* automating it.

## 1. Process and cost

| # | Manual step | min/week |
|---|---|---|
| 1 | Open the central planning file on the share drive, find the sheet | 10 |
| 2 | Copy the project list, remove title/blank rows | 20 |
| 3 | Fix dates typed as text, unify progress values | 30 |
| 4 | Pull commissioning (IBN) dates from last week's file with SVERWEIS | 40 |
| 5 | Calculate delay, set the traffic light, add comments | 45 |
| 6 | Visual plausibility check, create PDF, send by email | 35 |
| | **Total** | **180 = 3 h/week ≈ 138 h/year** (46 weeks) |

- **Riskiest step: 4.** A VLOOKUP into the wrong row, or a value not updated, produces
  a wrong date, and nobody notices, because the only check (step 6) is a visual check
  by the same person.
- **Single point of failure:** one person knows the process. If they are absent,
  management gets no report on Monday.
- **No history:** last week's numbers are overwritten, so "what changed since last
  week?" can only be answered by opening two files side by side.

## 2. Structure drift KW45 → KW49

| Week | Change in the source file | What breaks in a naive import |
|---|---|---|
| KW46 | Title row, export note and blank row above the table: header in row 4 instead of row 1 | "First row as header" loads garbage |
| KW47 | Column renamed `Ende geplant` → `Plan-Ende` | Column not found, end date missing |
| KW47 | Column renamed `Fortschritt %` → `Fortschritt` | Column not found |
| KW47 | Progress typed as text `"45%"` instead of number 45 | Type conversion fails |
| KW47 | One row duplicated (same project + milestone twice) | Double counting |
| KW48 | Every 4th row: dates typed as text `15.03.2027` | Mixed types in one column; US locale reads 03/15 wrong |
| KW48 | Extra column `Bemerkung intern` | Usually harmless, but must be ignored explicitly |
| KW48 | Test project `P-2026-099` ("bitte löschen") not in master data | Phantom project in management report |
| KW49 | Sheet renamed `Projektliste` → `Projektliste KW49` | Sheet not found |
| KW49 | Column order changed | Position-based import maps wrong columns |
| KW49 | Progress as fraction `0.45` instead of `45` | 0.45 % instead of 45 %: every project looks stalled |
| KW49 | New project `P-2026-019`; project `P-2026-016` forgotten | Completeness: silent gap |

**Conclusion:** the file will change again. The solution must find the sheet and
header itself, map columns **by name via an alias list** (not by position), accept
several date and number formats, and say clearly *why* a file could not be loaded.

## 3. Errors in the KW49 management report

Compared with `Projektplanung_2026_KW49.xlsx`:

| Project | Report says | Planning file says | Cause |
|---|---|---|---|
| P-2026-006 Kabeltrasse Elbquerung Stade | IBN end 13.03.2028, delay 10 days, **gelb** | IBN end 12.04.2028, delay **40** days, should be **rot** | Value copied from last week's file (step 4: stale VLOOKUP) |
| P-2026-011 Windpark Nordfriesland Nord | delay 28 days, **grün** | delay 28 days, should be **rot** (> 14 days) | Traffic light overwritten by hand (step 5) |

Also: P-2026-019 (new) is missing from the report, and P-2026-016 is still reported
although it is missing from the KW49 planning file. The report used last month's
project list.

**Impact:** management sees two red projects as green or amber; the most important
signal of the report is wrong.

## 4. Required checks

| Code | Check | Reject row or warn? |
|---|---|---|
| F01–F04 | Sheet / header / required columns / week not found | **Reject file**, with reason |
| C01 | Project ID missing | Reject |
| C02 | Project not in master data | Reject |
| C03 | Unknown milestone | Reject |
| C04 | Date missing or unreadable | Reject |
| C05 | End before start | Reject |
| C06 | Progress missing or outside 0–100 % | Reject |
| C07 | Duplicate project + milestone | Warn (first row is used) |
| C08 | Status does not match progress (e.g. "abgeschlossen" at 90 %) | Warn |
| C09 | Active project missing compared with last week (completeness) | Warn |
| C10 | Progress delivered as fraction 0–1 | Warn (rescaled × 100) |
| C11 | Unknown column | Warn (ignored) |
| C12 | Milestone starts before the previous one ends | Warn |
| C13 | Same week delivered twice | Warn (new file replaces old) |
| Gate | More than 10 % of rows rejected | Whole week **BLOCKED** from reporting |

Rule of thumb: **reject** what would produce a wrong number; **warn** about what is
suspicious but still usable. Every finding names the Excel row, so the business unit
can fix it at the source.

## 5. Open questions for the business unit

1. Who owns the central planning file, and who may change its structure?
2. Which version is the official **baseline**? (Default here: first loaded week.)
3. From how many days of delay is a project amber or red? (Default: 1 / 15 days.)
4. Are dependencies between projects (e.g. grid connection before wind farm) maintained
   anywhere centrally?
5. When must the report be ready on Monday, and who receives it?
