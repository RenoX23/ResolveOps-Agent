import os
import sys
from pathlib import Path

import psycopg


def migrate(dsn: str, scripts: Path) -> None:
    migrations = sorted(scripts.glob("[0-9][0-9][0-9]_*.sql"))
    if not migrations:
        raise ValueError("No ResolveOps database migrations found")
    with psycopg.connect(dsn, autocommit=True, connect_timeout=5) as connection:
        connection.execute("SET statement_timeout = '60s'")
        connection.execute("SELECT pg_advisory_lock(19826, 2)")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS resolveops_schema_migrations (
                name text PRIMARY KEY,
                applied_at timestamptz NOT NULL DEFAULT now()
            )
            """
        )
        for script in migrations:
            lines = script.read_text(encoding="utf-8").strip().splitlines()
            if not lines or lines[0] != "BEGIN;" or lines[-1] != "COMMIT;":
                raise ValueError(f"Expected transaction wrapper in {script.name}")
            applied = connection.execute(
                "SELECT 1 FROM resolveops_schema_migrations WHERE name = %s",
                (script.name,),
            ).fetchone()
            if applied is None:
                with connection.transaction():
                    connection.execute("\n".join(lines[1:-1]), prepare=False)
                    connection.execute(
                        "INSERT INTO resolveops_schema_migrations (name) VALUES (%s)",
                        (script.name,),
                    )


if __name__ == "__main__":
    migrate(os.environ["RESOLVEOPS_DSN"], Path(sys.argv[1]))
