"""T-SQL script handling (no database driver needed, so it is unit-testable)."""

from __future__ import annotations

import re
from pathlib import Path

from .config import PROJECT_ROOT

SQL_DIR = PROJECT_ROOT / "sql"
_GO = re.compile(r"^\s*GO\s*$", re.IGNORECASE | re.MULTILINE)


def split_batches(script: str) -> list[str]:
    """Split a T-SQL script on GO lines, like sqlcmd/SSMS do."""
    return [b.strip() for b in _GO.split(script) if b.strip()]


def deployment_scripts() -> list[Path]:
    """Numbered scripts (01_..., 02_...) in deployment order."""
    return sorted(p for p in SQL_DIR.glob("*.sql") if p.name[:2].isdigit())
