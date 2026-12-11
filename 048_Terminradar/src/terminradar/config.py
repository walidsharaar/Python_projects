"""Central settings. Values come from environment variables / .env, never from code."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    sql_server: str
    sql_database: str
    sql_auth: str  # "windows" | "sql"
    sql_user: str | None
    sql_password: str | None
    odbc_driver: str
    trust_server_certificate: bool
    inbox_dirs: tuple[Path, ...]
    log_level: str

    def odbc_string(self, database: str | None = None) -> str:
        parts = [
            f"DRIVER={{{self.odbc_driver}}}",
            f"SERVER={self.sql_server}",
            f"DATABASE={database or self.sql_database}",
            f"TrustServerCertificate={'yes' if self.trust_server_certificate else 'no'}",
        ]
        if self.sql_auth == "windows":
            parts.append("Trusted_Connection=yes")
        else:
            parts += [f"UID={self.sql_user}", f"PWD={self.sql_password}"]
        return ";".join(parts) + ";"



def _path(env_key: str, default: str) -> Path:
    value = Path(os.getenv(env_key, default))
    return value if value.is_absolute() else PROJECT_ROOT / value


@lru_cache
def get_settings() -> Settings:
    load_dotenv(PROJECT_ROOT / ".env")
    auth = os.getenv("SQL_AUTH", "sql").lower()
    if auth not in {"windows", "sql"}:
        raise ValueError("SQL_AUTH must be 'windows' or 'sql'")
    return Settings(
        sql_server=os.getenv("SQL_SERVER", "localhost,1433"),
        sql_database=os.getenv("SQL_DATABASE", "Terminradar"),
        sql_auth=auth,
        sql_user=os.getenv("SQL_USER"),
        sql_password=os.getenv("SQL_PASSWORD"),
        odbc_driver=os.getenv("ODBC_DRIVER", "ODBC Driver 18 for SQL Server"),
        trust_server_certificate=os.getenv("SQL_TRUST_CERT", "yes").lower() == "yes",
        inbox_dirs=(_path("MASTER_DIR", "data/raw/master"), _path("PLANNING_DIR", "data/raw/planning")),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
    )

