"""Aplica as migrações SQL do Truco Paulista a um arquivo SQLite."""

import argparse
from contextlib import closing
from pathlib import Path
import re
import sqlite3
import sys


MIGRATIONS = Path(__file__).resolve().parent / "migrations"


def statements(script):
    # complete_statement reconhece comentários, strings e blocos de triggers.
    start = 0
    for end, char in enumerate(script, 1):
        if char == ";" and sqlite3.complete_statement(script[start:end]):
            yield script[start:end]
            start = end
    if script[start:].strip():
        # Executa o trecho restante, ou deixa o SQLite reportar SQL inválido.
        yield script[start:]


def migration_authorizer(action, *_):
    if action in (sqlite3.SQLITE_TRANSACTION, sqlite3.SQLITE_SAVEPOINT):
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def migrate(path, directory=MIGRATIONS):
    migrations = {}
    for file in sorted(directory.glob("*.sql")):
        match = re.fullmatch(r"([0-9]{3})_.+\.sql", file.name)
        if not match or int(match[1]) == 0 or int(match[1]) in migrations:
            raise ValueError(f"Nome ou versão de migração inválida: {file.name}")
        migrations[int(match[1])] = file
    if not migrations:
        raise ValueError(f"Nenhuma migração encontrada em {directory}")

    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        if db.execute("PRAGMA foreign_keys").fetchone() != (1,):
            raise RuntimeError("Não foi possível ativar as chaves estrangeiras")
        db.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                filename TEXT NOT NULL
            )
        """)
        applied = False
        for version, file in sorted(migrations.items()):
            try:
                # Confere a versão depois de adquirir o lock de escrita.
                db.execute("BEGIN IMMEDIATE")
                exists = db.execute(
                    "SELECT 1 FROM schema_migrations WHERE version = ?", (version,)
                ).fetchone()
                if not exists:
                    db.set_authorizer(migration_authorizer)
                    try:
                        for statement in statements(file.read_text(encoding="utf-8")):
                            db.execute(statement)
                    finally:
                        db.set_authorizer(None)
                    db.execute(
                        "INSERT INTO schema_migrations (version, filename) VALUES (?, ?)",
                        (version, file.name),
                    )
                db.commit()
            except (OSError, UnicodeError, sqlite3.Error) as exc:
                db.rollback()
                raise RuntimeError(f"Migração {file.name} falhou: {exc}") from exc
            if not exists:
                applied = True
                print(f"Aplicada: {file.name}")
        if not applied:
            print("Nenhuma migração pendente.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("banco", type=Path, help="Caminho do arquivo SQLite")
    args = parser.parse_args()
    try:
        migrate(args.banco)
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
