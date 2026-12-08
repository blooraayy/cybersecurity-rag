from __future__ import annotations

from pathlib import Path

import psycopg

from .config import PROJECT_ROOT, setting


SCHEMA_NAME = "cybersecurity_rag"


def connect() -> psycopg.Connection:
    url = setting("DATABASE_URL", required=True)
    conn = psycopg.connect(url, connect_timeout=10)
    conn.execute(f"SET search_path TO {SCHEMA_NAME}, public")
    conn.commit()
    return conn


def install_schema(schema_file: Path | None = None) -> None:
    path = schema_file or PROJECT_ROOT / "sql" / "schema.sql"
    sql = path.read_text(encoding="utf-8")
    with connect() as conn:
        for statement in sql.split(";"):
            statement = statement.strip()
            if statement:
                conn.execute(statement)


def vector_literal(values) -> str:
    return "[" + ",".join(f"{float(value):.8g}" for value in values) + "]"
