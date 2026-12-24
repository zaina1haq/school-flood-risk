"""Create the project database, once per computer. Run it yourself, in your own terminal:

    .venv\\Scripts\\python scripts\\create_database.py

It asks for the password of the PostgreSQL administrator (`postgres`). The password is typed invisibly, used for this
one connection, and never stored or printed. What it does:

1. refuses to touch a database called school_flood_risk that this script did not create;
2. creates two roles: sfr_loader (writes during the import) and sfr_reader (can only read; used by the MCP server);
3. creates the empty database `school_flood_risk` (UTF-8) with the PostGIS extension;
4. gives both roles new random passwords and stores them only in YOUR personal password file of PostgreSQL
   (%APPDATA%\\postgresql\\pgpass.conf). Other lines of that file are kept. Nothing is written into the project.

Running it again is safe: it keeps the data, repeats the permissions and renews the two passwords.
"""
from __future__ import annotations

import getpass
import os
import secrets
import sys
from pathlib import Path

HOST, PORT, DB = os.environ.get("PGHOST", "localhost"), os.environ.get("PGPORT", "5432"), "school_flood_risk"
LOADER, READER = "sfr_loader", "sfr_reader"
MARK = "school-flood-risk project database (scripts/create_database.py)"


def pgpass_path() -> Path:
    if os.name == "nt":
        return Path(os.environ["APPDATA"]) / "postgresql" / "pgpass.conf"
    return Path.home() / ".pgpass"


def merge_pgpass(old: str, entries: dict[tuple, str]) -> str:
    """Replace or add `host:port:db:user:password` lines; every other line is kept as it is."""
    heads = {":".join(k) + ":" for k in entries}
    keep = [x for x in old.splitlines() if not any(x.startswith(h) for h in heads)]
    return "\n".join([":".join(k) + ":" + v for k, v in entries.items()] + keep) + "\n"


def main() -> int:
    import psycopg
    from psycopg import sql

    print(f"PostgreSQL server {HOST}:{PORT}. This creates the database {DB} and the roles {LOADER} and {READER}.")
    admin = getpass.getpass("Password of the PostgreSQL user 'postgres' (not shown, not stored): ")
    try:
        conn = psycopg.connect(host=HOST, port=PORT, dbname="postgres", user="postgres", password=admin,
                               autocommit=True, connect_timeout=5)
    except psycopg.OperationalError as exc:
        print("Could not connect:", str(exc).strip().splitlines()[-1])
        return 1
    with conn:
        if not conn.execute("SELECT 1 FROM pg_available_extensions WHERE name = 'postgis'").fetchone():
            print("PostGIS is not installed in this PostgreSQL. Install it with Application Stack Builder, then run this again.")
            return 1
        found = conn.execute("SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname = %s", (DB,)).fetchone()
        if found and found[0] != MARK:
            print(f"STOPPED: a database called {DB} already exists and was not made by this script. Nothing was changed.")
            return 1
        passwords = {}
        for role in (LOADER, READER):
            passwords[role] = secrets.token_urlsafe(24)
            # only the SCRAM hash is sent, so the password cannot appear in a server log
            hashed = conn.pgconn.encrypt_password(passwords[role].encode(), role.encode(), b"scram-sha-256").decode()
            verb = "ALTER" if conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone() else "CREATE"
            conn.execute(sql.SQL(verb + " ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD {}").format(
                sql.Identifier(role), sql.Literal(hashed)))
            print(f"  role {role}: {'created' if verb == 'CREATE' else 'exists, password renewed'}")
        conn.execute(sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(sql.Identifier(READER)))
        conn.execute(sql.SQL("ALTER ROLE {} SET statement_timeout = '5s'").format(sql.Identifier(READER)))
        if not found:
            conn.execute(sql.SQL("CREATE DATABASE {} ENCODING 'UTF8' TEMPLATE template0").format(sql.Identifier(DB)))
            conn.execute(sql.SQL("COMMENT ON DATABASE {} IS {}").format(sql.Identifier(DB), sql.Literal(MARK)))
        print(f"  database {DB}: {'exists, data kept' if found else 'created'}")
        for q in ("REVOKE ALL ON DATABASE {db} FROM PUBLIC", "GRANT CONNECT, CREATE, TEMPORARY ON DATABASE {db} TO {loader}",
                  "GRANT CONNECT ON DATABASE {db} TO {reader}"):
            conn.execute(sql.SQL(q).format(db=sql.Identifier(DB), loader=sql.Identifier(LOADER), reader=sql.Identifier(READER)))
    with psycopg.connect(host=HOST, port=PORT, dbname=DB, user="postgres", password=admin, autocommit=True) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS postgis")
        print("  PostGIS", conn.execute("SELECT postgis_lib_version()").fetchone()[0])
    del admin
    path = pgpass_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    path.write_text(merge_pgpass(old, {(HOST, PORT, DB, r): p for r, p in passwords.items()}), encoding="utf-8")
    if os.name != "nt":
        path.chmod(0o600)
    for role in (LOADER, READER):                                 # the stored passwords really work
        with psycopg.connect(host=HOST, port=PORT, dbname=DB, user=role, connect_timeout=5) as conn:
            print(f"  login as {conn.execute('SELECT current_user').fetchone()[0]}: ok")
    print("Done. Next step: .venv\\Scripts\\python scripts\\load_postgis.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
