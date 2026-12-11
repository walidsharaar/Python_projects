# 05 · Architecture decisions (ADR)

Short records of *why*. In an interview, the why matters more than the what.

## ADR-001 · Python only ships raw cells; all rules live in T-SQL
**Context:** The ad asks for T-SQL and for robustness against changed source files.
**Decision:** The archiver stores every row as a JSON array without interpretation.
Header detection, column mapping, typing and checks run in stored procedures.
**Why:** One place for business rules, versioned with the database, readable by the next
analyst without Python. Any week can be reprocessed from `landing` without the business
unit resending the file.
**Trade-off:** T-SQL string handling is more verbose than pandas.

## ADR-002 · Column mapping by alias table, not by position or code
Renamed columns are the most frequent breakage. `ref.column_alias` turns a code change
into one `INSERT`. Column order becomes irrelevant.

## ADR-003 · Every week is an immutable plan version
A planning file is a *snapshot*. Storing one version per ISO week (instead of overwriting)
makes "what changed since last week / since baseline?" a query, not a manual comparison.
A re-delivered week replaces only that week (C13).

## ADR-004 · Reject vs. warn, plus a release gate
Rows that would produce wrong numbers are rejected and named by Excel row. Suspicious but
usable rows are warnings. If more than 10 % are rejected, the whole week is `BLOCKED`, so
management never sees a half-loaded week as "current".

## ADR-005 · Power BI reads only `report.*` views
The views are the contract. Tables can be refactored without touching the semantic model.
All logic needed by more than one visual (slip, RAG, ranks, chains) is computed in SQL;
DAX keeps what depends on slicer context (compare any two weeks, totals).

## ADR-006 · Temporal table for the project master
Priority, project manager and predecessor change over time. System versioning keeps that
history automatically and answers audit questions with `FOR SYSTEM_TIME`.

## ADR-007 · Dependency impact with a recursive CTE
Predecessor → successor chains can be any depth. The recursive CTE pushes a late
predecessor's end date down the chain and shows the cascaded impact on the commissioning order.

## ADR-008 · No Parquet / DuckDB / dbt
Not in the target stack. The client runs SQL Server + Power BI. Scaling path if needed:
the same landing → planning logic on Databricks (Delta tables, Spark SQL).
